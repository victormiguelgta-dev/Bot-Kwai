"""
Servidor local do Cortei: a tela (web/index.html) conversa com o bot por aqui.
Abra com o atalho "Cortei" ou:  bash iniciar.sh
"""
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

import fila
import gastos
import generos

BASE = Path(__file__).resolve().parent
PY = sys.executable
PASTAS = {"prontos": fila.PRONTOS, "postados": fila.POSTADOS, "erro": fila.ERRO}
THUMBS = BASE / "videos" / ".thumbs"
THUMBS.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Cortei")
_jobs = {}
_trava = threading.Lock()   # um trabalho pesado por vez (criar ou postar)
_auto = {"proc": None, "inicio": None}


# ---------------- trabalhos em segundo plano ----------------
def _rodar_job(jid, args):
    job = _jobs[jid]
    with _trava:
        job["status"] = "rodando"
        job["inicio"] = datetime.now().isoformat(timespec="seconds")
        proc = subprocess.Popen([PY, "-u", *args], cwd=BASE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
        job["pid"] = proc.pid
        for linha in proc.stdout:
            job["log"].append(linha.rstrip())
            job["log"] = job["log"][-400:]
        proc.wait()
        job["status"] = "ok" if proc.returncode == 0 else "erro"
        job["fim"] = datetime.now().isoformat(timespec="seconds")


def _novo_job(tipo, args):
    jid = uuid.uuid4().hex[:8]
    _jobs[jid] = {"id": jid, "tipo": tipo, "status": "na fila", "log": [], "args": args}
    threading.Thread(target=_rodar_job, args=(jid, args), daemon=True).start()
    return jid


def _nome_ok(nome):
    if not re.fullmatch(r"[\w.\-]+", nome):
        raise HTTPException(400, "nome inválido")
    return nome


def _celular():
    try:
        out = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=8).stdout
    except Exception:
        return {"conectado": False, "detalhe": "adb não encontrado"}
    linhas = [l.split() for l in out.splitlines()[1:] if l.strip()]
    for l in linhas:
        if len(l) >= 2 and l[1] == "device":
            return {"conectado": True, "serial": l[0]}
    if any(len(l) >= 2 and l[1] == "unauthorized" for l in linhas):
        return {"conectado": False, "detalhe": "autorize a depuração USB no celular"}
    return {"conectado": False, "detalhe": "nenhum celular no cabo"}


# ---------------- páginas ----------------
@app.get("/", response_class=HTMLResponse)
def index():
    return (BASE / "web" / "index.html").read_text(encoding="utf-8")


@app.get("/api/status")
def status():
    cfg = fila.carregar_config()
    rodando = [j for j in _jobs.values() if j["status"] in ("rodando", "na fila")]
    auto = _auto["proc"] is not None and _auto["proc"].poll() is None
    return {"celular": _celular(), "automatico": auto, "automatico_desde": _auto["inicio"] if auto else None,
            "fila": {k: sum(1 for p in v.iterdir() if p.suffix.lower() in fila.EXTENSOES) for k, v in PASTAS.items()},
            "postados_hoje": fila.postados_hoje(), "posts_por_dia": cfg["posts_por_dia"],
            "privacidade": cfg["privacidade"], "conta": cfg["conta"],
            "trabalho": rodando[0]["id"] if rodando else None}


# ---------------- criar ----------------
class Criar(BaseModel):
    origem: str
    quantidade: int = 5
    duracao: int = 60
    sem_ia: bool = True
    de: str | None = None
    ate: str | None = None
    genero: str = ""
    emoji: str = ""
    hashtags: str = ""
    serie: bool = False
    qualquer_idioma: bool = False


@app.post("/api/criar")
def criar(c: Criar):
    """Etapa 1: prepara um rascunho para revisar (não renderiza nada ainda)."""
    if not c.origem.strip():
        raise HTTPException(400, "Cole um link ou envie um arquivo.")
    args = ["criar.py", c.origem.strip(), "--quantidade", str(c.quantidade), "--duracao", str(c.duracao),
            "--genero", c.genero, "--emoji", c.emoji, "--hashtags", c.hashtags]
    if c.sem_ia:
        args.append("--sem-ia")
    if c.serie:
        args.append("--serie")
    if c.qualquer_idioma:
        args.append("--qualquer-idioma")
    if c.de:
        args += ["--de", c.de]
    if c.ate:
        args += ["--ate", c.ate]
    return {"job": _novo_job("preparar", args)}


# ---------------- rascunhos (revisão antes de montar) ----------------
def _rasc_arq(rid):
    if not re.fullmatch(r"[\w\-]+", rid):
        raise HTTPException(400, "id inválido")
    arq = fila.BASE / "videos" / "rascunhos" / f"{rid}.json"
    if not arq.exists():
        raise HTTPException(404, "Rascunho não encontrado")
    return arq


@app.get("/api/rascunhos")
def rascunhos():
    pasta = fila.BASE / "videos" / "rascunhos"
    pasta.mkdir(parents=True, exist_ok=True)
    out = []
    for arq in sorted(pasta.glob("*.json"), reverse=True):
        r = json.loads(arq.read_text(encoding="utf-8"))
        out.append({k: r.get(k) for k in ("id", "criado", "status", "titulo_video", "genero", "serie")}
                   | {"cortes": len(r.get("cortes", []))})
    return out


@app.get("/api/rascunhos/{rid}")
def rascunho(rid: str):
    return json.loads(_rasc_arq(rid).read_text(encoding="utf-8"))


@app.put("/api/rascunhos/{rid}")
def salvar_rascunho(rid: str, novo: dict):
    arq = _rasc_arq(rid)
    r = json.loads(arq.read_text(encoding="utf-8"))
    for k in ("titulo_serie", "genero", "emoji"):
        if k in novo:
            r[k] = novo[k]
    por_n = {c["n"]: c for c in r["cortes"]}
    for c in novo.get("cortes", []):
        alvo = por_n.get(c.get("n"))
        if alvo:
            for k in ("titulo", "emoji", "hashtags", "descricao", "incluir"):
                if k in c:
                    alvo[k] = c[k]
    arq.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True}


@app.post("/api/rascunhos/{rid}/montar")
def montar_rascunho(rid: str):
    _rasc_arq(rid)
    return {"job": _novo_job("montar", ["criar.py", "--montar", rid])}


@app.delete("/api/rascunhos/{rid}")
def apagar_rascunho(rid: str):
    _rasc_arq(rid).unlink()
    return {"ok": True}


@app.get("/api/rascunhos/{rid}/frame/{n}")
def frame_rascunho(rid: str, n: int):
    r = json.loads(_rasc_arq(rid).read_text(encoding="utf-8"))
    c = next((c for c in r["cortes"] if c["n"] == n), None)
    if not c or not Path(r["video"]).exists():
        raise HTTPException(404)
    t = THUMBS / f"r{rid}-{n}.jpg"
    if not t.exists():
        meio = c["inicio"] + (c["fim"] - c["inicio"]) * 0.3
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{meio:.2f}", "-i", r["video"],
                        "-frames:v", "1", "-vf", "scale=360:-2", str(t)])
    if not t.exists():
        raise HTTPException(404)
    return FileResponse(t)


@app.get("/api/generos")
def lista_generos():
    cfg = fila.carregar_config()
    tabela = generos.HASHTAGS_SUGERIDAS | (cfg.get("hashtags_por_genero") or {})
    return {"generos": generos.GENEROS, "hashtags": tabela, "fixas": cfg.get("hashtags_padrao", "")}


@app.post("/api/hashtags/completar")
def completar_tags(dados: dict):
    cfg = fila.carregar_config()
    return {"hashtags": " ".join(generos.completar(dados.get("hashtags", ""), dados.get("genero", ""), cfg))}


@app.post("/api/upload")
async def upload(arquivo: UploadFile = File(...)):
    nome = re.sub(r"[^\w.\-]", "_", arquivo.filename or "video.mp4")
    destino = fila.BASE / "videos" / "baixados" / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("wb") as f:
        shutil.copyfileobj(arquivo.file, f)
    return {"caminho": str(destino), "nome": nome}


@app.get("/api/jobs/{jid}")
def job(jid: str):
    if jid not in _jobs:
        raise HTTPException(404)
    j = _jobs[jid]
    return {k: j.get(k) for k in ("id", "tipo", "status", "inicio", "fim")} | {"log": j["log"][-200:]}


# ---------------- vídeos ----------------
def _info(p: Path):
    txt = p.with_suffix(".txt")
    linhas = txt.read_text(encoding="utf-8").splitlines() if txt.exists() else []
    return {"nome": p.name, "legenda": linhas[0] if linhas else "",
            "hashtags": " ".join(linhas[1:]).strip(),
            "mb": round(p.stat().st_size / 1e6, 1),
            "criado": datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="minutes")}


@app.get("/api/videos/{pasta}")
def videos(pasta: str):
    if pasta not in PASTAS:
        raise HTTPException(404)
    vids = sorted(p for p in PASTAS[pasta].iterdir() if p.suffix.lower() in fila.EXTENSOES)
    if pasta != "prontos":
        vids = vids[::-1][:60]
    return [_info(p) for p in vids]


@app.get("/media/{pasta}/{nome}")
def media(pasta: str, nome: str):
    p = PASTAS.get(pasta, Path("/nada")) / _nome_ok(nome)
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


@app.get("/thumb/{pasta}/{nome}")
def thumb(pasta: str, nome: str):
    p = PASTAS.get(pasta, Path("/nada")) / _nome_ok(nome)
    if not p.exists():
        raise HTTPException(404)
    t = THUMBS / f"{p.stem}.jpg"
    if not t.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "3", "-i", str(p), "-frames:v", "1",
                        "-vf", "scale=270:-2", str(t)])
    if not t.exists():
        raise HTTPException(404)
    return FileResponse(t)


class Legenda(BaseModel):
    legenda: str
    hashtags: str = ""


@app.put("/api/videos/prontos/{nome}")
def salvar_legenda(nome: str, l: Legenda):
    p = fila.PRONTOS / _nome_ok(nome)
    if not p.exists():
        raise HTTPException(404)
    p.with_suffix(".txt").write_text(f"{l.legenda.strip()}\n{l.hashtags.strip()}\n", encoding="utf-8")
    return {"ok": True}


@app.delete("/api/videos/{pasta}/{nome}")
def apagar(pasta: str, nome: str):
    p = PASTAS.get(pasta, Path("/nada")) / _nome_ok(nome)
    for arq in (p, p.with_suffix(".txt"), THUMBS / f"{p.stem}.jpg"):
        arq.unlink(missing_ok=True)
    return {"ok": True}


@app.post("/api/videos/{pasta}/{nome}/voltar")
def voltar_para_fila(pasta: str, nome: str):
    p = PASTAS.get(pasta, Path("/nada")) / _nome_ok(nome)
    for arq in (p, p.with_suffix(".txt")):
        if arq.exists():
            shutil.move(str(arq), fila.PRONTOS / arq.name)
    return {"ok": True}


# ---------------- postar ----------------
class Postar(BaseModel):
    ensaio: bool = True


@app.post("/api/postar")
def postar(p: Postar):
    if _auto["proc"] is not None and _auto["proc"].poll() is None:
        raise HTTPException(409, "Pare o modo automático antes de postar manualmente.")
    if not _celular()["conectado"]:
        raise HTTPException(409, "Celular não conectado.")
    if not fila.proximo():
        raise HTTPException(409, "A fila está vazia.")
    return {"job": _novo_job("ensaio" if p.ensaio else "postar", ["postar.py"] + (["--ensaio"] if p.ensaio else []))}


@app.post("/api/automatico/{acao}")
def automatico(acao: str):
    rodando = _auto["proc"] is not None and _auto["proc"].poll() is None
    if acao == "iniciar":
        if rodando:
            return {"ok": True}
        if not _celular()["conectado"]:
            raise HTTPException(409, "Celular não conectado.")
        _auto["proc"] = subprocess.Popen([PY, "-u", "rodar.py"], cwd=BASE,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _auto["inicio"] = datetime.now().isoformat(timespec="seconds")
    elif acao == "parar" and rodando:
        _auto["proc"].terminate()
        try:
            _auto["proc"].wait(15)
        except subprocess.TimeoutExpired:
            _auto["proc"].kill()
    return {"ok": True}


@app.get("/api/log")
def log(linhas: int = 120):
    arq = BASE / "logs" / "bot.log"
    if not arq.exists():
        return {"linhas": []}
    return {"linhas": arq.read_text(encoding="utf-8", errors="replace").splitlines()[-linhas:]}


@app.get("/logs/{nome}")
def log_img(nome: str):
    p = BASE / "logs" / _nome_ok(nome)
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p)


# ---------------- config e gastos ----------------
@app.get("/api/config")
def ler_config():
    return fila.carregar_config()


@app.put("/api/config")
def salvar_config(novo: dict):
    cfg = fila.carregar_config()
    for k, v in novo.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        elif k in cfg or k in ("modo_postagem", "intervalo_sequencia_seg", "hashtags_por_genero"):
            cfg[k] = v
    (BASE / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


@app.post("/api/logo")
async def logo(arquivo: UploadFile = File(...)):
    destino = BASE / "assets" / "logo.png"
    destino.parent.mkdir(exist_ok=True)
    from PIL import Image
    Image.open(arquivo.file).convert("RGBA").save(destino)
    return {"ok": True}


@app.get("/assets/logo.png")
def ver_logo():
    return FileResponse(BASE / "assets" / "logo.png")


@app.get("/api/gastos")
def ver_gastos():
    return gastos.resumo(fila.carregar_config())
