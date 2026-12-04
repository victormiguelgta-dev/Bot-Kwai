"""
Fila de vídeos.

videos/prontos/   -> vídeos esperando (ordem alfabética: use 001_, 002_ ...)
  001_crocodilo.mp4
  001_crocodilo.txt   (opcional)
      linha 1   = legenda
      linhas 2+ = hashtags (se faltar, usa hashtags_padrao do config)
videos/postados/  -> já publicados (com .txt junto)
videos/erro/      -> falharam várias vezes
historico.json    -> registro de cada tentativa
"""
import json
import shutil
from datetime import datetime, date
from pathlib import Path

BASE = Path(__file__).resolve().parent
PRONTOS = BASE / "videos" / "prontos"
POSTADOS = BASE / "videos" / "postados"
ERRO = BASE / "videos" / "erro"
HISTORICO = BASE / "historico.json"
EXTENSOES = {".mp4", ".mov", ".m4v"}

for p in (PRONTOS, POSTADOS, ERRO):
    p.mkdir(parents=True, exist_ok=True)


def carregar_config():
    cfg = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    # valores novos para quem atualizou de uma versão antiga
    cfg.setdefault("criacao", {}).setdefault("proporcao_cena", "4:5")
    cfg["criacao"].setdefault("apagar_original_depois", True)
    cfg.setdefault("hashtags_por_genero", {})
    return cfg


def _hist():
    if HISTORICO.exists():
        return json.loads(HISTORICO.read_text(encoding="utf-8"))
    return []


def _salvar_hist(h):
    HISTORICO.write_text(json.dumps(h, ensure_ascii=False, indent=2), encoding="utf-8")


def registrar(video: Path, status: str, detalhe: str = ""):
    h = _hist()
    h.append({"quando": datetime.now().isoformat(timespec="seconds"),
              "video": video.name, "status": status, "detalhe": detalhe})
    _salvar_hist(h)


def tentativas(video: Path) -> int:
    return sum(1 for r in _hist() if r["video"] == video.name and r["status"] == "falhou")


def postados_hoje() -> int:
    hoje = date.today().isoformat()
    return sum(1 for r in _hist() if r["status"] == "postado" and r["quando"].startswith(hoje))


def proximo():
    videos = sorted(p for p in PRONTOS.iterdir() if p.suffix.lower() in EXTENSOES)
    return videos[0] if videos else None


def restantes() -> int:
    return sum(1 for p in PRONTOS.iterdir() if p.suffix.lower() in EXTENSOES)


def legenda_de(video: Path, cfg) -> str:
    txt = video.with_suffix(".txt")
    linhas = []
    if txt.exists():
        linhas = [l.strip() for l in txt.read_text(encoding="utf-8").splitlines() if l.strip()]
    legenda = linhas[0] if linhas else ""
    tags = " ".join(linhas[1:]) if len(linhas) > 1 else cfg.get("hashtags_padrao", "")
    return f"{legenda} {tags}".strip()


def _mover(video: Path, destino: Path):
    for arq in (video, video.with_suffix(".txt")):
        if arq.exists():
            shutil.move(str(arq), destino / arq.name)


def marcar_postado(video: Path):
    registrar(video, "postado")
    _mover(video, POSTADOS)


def marcar_falha(video: Path, motivo: str, limite: int):
    registrar(video, "falhou", motivo)
    if tentativas(video) >= limite:
        _mover(video, ERRO)
        return True  # foi para erro/
    return False
