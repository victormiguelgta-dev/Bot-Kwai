"""
Cria cortes em duas etapas (sem gastar nada com IA):

  1) PREPARAR: baixa, transcreve e escolhe os trechos -> rascunho para revisar
     python criar.py LINK --quantidade 10 --duracao 60 --genero terror --emoji 😱 --hashtags "#zumbi" [--serie]

  2) REVISAR na tela do Cortei (título, emoji, hashtags, descrição)

  3) MONTAR: renderiza os cortes aprovados e coloca na fila
     python criar.py --montar ID_DO_RASCUNHO

  Tudo de uma vez, sem revisão:  python criar.py LINK ... --direto
"""
import argparse
import json
import re
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import fila
import generos
from baixar import obter, slug
from ia import candidatos, escolher_cortes
from render import info_video, renderizar
from transcrever import idioma_de, transcrever

RASCUNHOS = fila.BASE / "videos" / "rascunhos"
RASCUNHOS.mkdir(parents=True, exist_ok=True)


def segundos(t):
    if t in (None, ""):
        return None
    s = 0
    for p in str(t).split(":"):
        s = s * 60 + float(p)
    return s


def proximo_numero():
    nums = [int(m.group(1)) for pasta in (fila.PRONTOS, fila.POSTADOS, fila.ERRO)
            for p in pasta.iterdir() if (m := re.match(r"(\d{3,})_", p.name))]
    return max(nums, default=0) + 1


def sugestao_titulo(texto):
    """Sem IA: as primeiras palavras da fala, só como ponto de partida para você reescrever."""
    return " ".join(texto.split()[:9]).upper().rstrip(".,!?")


def titulo_final(rasc, corte):
    if rasc["serie"]:
        return f"PARTE {corte['parte']} · {rasc['titulo_serie'] or corte['sugestao']}"
    return corte["titulo"] or corte["sugestao"]


# ---------------- 1) preparar ----------------
def preparar(a, cfg):
    video, titulo_video = obter(a.origem)
    _, _, dur = info_video(video)
    print(f"Vídeo: {titulo_video} ({dur / 60:.1f} min)", flush=True)

    segs = transcrever(video, cfg["criacao"]["whisper_modelo"])
    idi = idioma_de(video)
    if idi and idi["idioma"] != "pt" and idi["certeza"] >= 0.6 and not a.qualquer_idioma:
        raise SystemExit(f"PAROU: o vídeo parece estar em '{idi['idioma']}' ({idi['certeza']:.0%}). "
                         "Use filmes dublados em português. (Para ignorar: --qualquer-idioma)")

    de, ate = segundos(a.de), segundos(a.ate)
    if de is not None or ate is not None:
        segs = [s for s in segs if s["inicio"] >= (de or 0) and s["fim"] <= (ate or 1e9)]
    if not segs:
        raise SystemExit("Nenhuma fala encontrada nesse trecho.")

    qtd, alvo = cfg["criacao"]["quantidade"], cfg["criacao"]["duracao_corte"]
    print("Escolhendo os cortes...", flush=True)
    if a.serie:  # partes em sequência, do começo para o fim
        escolhidos = candidatos(segs, alvo)[:qtd]
    else:
        escolhidos = escolher_cortes(video, titulo_video, segs, dur, cfg)
    if not escolhidos:
        raise SystemExit("Não achei trechos com fala suficiente para cortar.")

    genero = a.genero or "drama"
    tags = generos.completar(a.hashtags, genero, cfg)
    total = len(escolhidos)
    cortes = []
    for i, c in enumerate(escolhidos, 1):
        texto = c.get("texto") or " ".join(s["texto"] for s in segs if c["inicio"] <= s["inicio"] < c["fim"])
        cortes.append({
            "n": i, "inicio": round(c["inicio"], 2), "fim": round(c["fim"], 2),
            "fala": texto[:300], "sugestao": sugestao_titulo(texto),
            "titulo": "" if a.serie else (c.get("titulo") if cfg["criacao"]["ia"] != "nenhum" else ""),
            "emoji": a.emoji or "", "hashtags": " ".join(tags),
            "descricao": generos.descricao_padrao(genero, i if a.serie else None, total),
            "parte": i if a.serie else None, "incluir": True,
        })

    rid = datetime.now().strftime("%Y%m%d-%H%M%S")
    rasc = {"id": rid, "criado": datetime.now().isoformat(timespec="seconds"), "status": "revisar",
            "origem": a.origem, "video": str(video), "titulo_video": titulo_video,
            "genero": genero, "emoji": a.emoji or "", "serie": bool(a.serie), "titulo_serie": "",
            "cortes": cortes}
    (RASCUNHOS / f"{rid}.json").write_text(json.dumps(rasc, ensure_ascii=False, indent=2), encoding="utf-8")
    for c in cortes:
        print(f" {c['n']:2}. {c['inicio'] / 60:5.1f}min {c['fim'] - c['inicio']:4.0f}s  {c['sugestao']}")
    print(f"\n{len(cortes)} corte(s) prontos para revisar.\nRASCUNHO: {rid}", flush=True)
    return rid


# ---------------- 3) montar ----------------
def montar(rid, cfg):
    arq = RASCUNHOS / f"{rid}.json"
    rasc = json.loads(arq.read_text(encoding="utf-8"))
    video = Path(rasc["video"])
    if not video.exists():
        raise SystemExit(f"O vídeo de origem não existe mais: {video}")
    segs = transcrever(video, cfg["criacao"]["whisper_modelo"])
    cortes = [c for c in rasc["cortes"] if c.get("incluir", True)]
    if not cortes:
        raise SystemExit("Nenhum corte marcado para montar.")

    num = proximo_numero()
    with tempfile.TemporaryDirectory() as tmp:
        for i, c in enumerate(cortes, 1):
            titulo = titulo_final(rasc, c)
            corte = {"inicio": c["inicio"], "fim": c["fim"], "titulo": titulo, "emoji": c.get("emoji", "")}
            nome = f"{num:03d}_{slug(titulo)}"
            saida = fila.PRONTOS / f"{nome}.mp4"
            print(f"[{i}/{len(cortes)}] Renderizando {saida.name} ...", flush=True)
            parcial = Path(tmp) / "render.mp4"
            renderizar(video, segs, corte, cfg, parcial, Path(tmp))
            tags = " ".join(generos.normalizar(c.get("hashtags", "")))
            saida.with_suffix(".txt").write_text(f"{c.get('descricao', '').strip()}\n{tags}\n", encoding="utf-8")
            shutil.move(str(parcial), saida)  # só entra na fila quando está pronto
            with (fila.BASE / "videos" / "cortes.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"arquivo": saida.name, "rascunho": rid, "titulo": titulo, **c},
                                   ensure_ascii=False) + "\n")
            num += 1
    rasc["status"] = "montado"
    rasc["montado_em"] = datetime.now().isoformat(timespec="seconds")
    arq.write_text(json.dumps(rasc, ensure_ascii=False, indent=2), encoding="utf-8")
    if cfg["criacao"].get("apagar_original_depois", True) and video.parent == fila.BASE / "videos" / "baixados":
        pendentes = [r for r in RASCUNHOS.glob("*.json")
                     if json.loads(r.read_text(encoding="utf-8")).get("status") == "revisar"
                     and json.loads(r.read_text(encoding="utf-8")).get("video") == str(video)]
        if not pendentes:
            video.unlink(missing_ok=True)
            print("Vídeo original apagado para liberar espaço (a transcrição fica guardada).", flush=True)
    print(f"\nPronto! {len(cortes)} vídeo(s) em videos/prontos/. Fila total: {fila.restantes()}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("origem", nargs="?", help="link ou caminho de um arquivo")
    ap.add_argument("--quantidade", type=int)
    ap.add_argument("--duracao", type=int)
    ap.add_argument("--de")
    ap.add_argument("--ate")
    ap.add_argument("--genero", default="")
    ap.add_argument("--emoji", default="")
    ap.add_argument("--hashtags", default="")
    ap.add_argument("--serie", action="store_true")
    ap.add_argument("--sem-ia", action="store_true")
    ap.add_argument("--qualquer-idioma", action="store_true")
    ap.add_argument("--montar", metavar="ID")
    ap.add_argument("--direto", action="store_true", help="prepara e monta sem revisão")
    a = ap.parse_args()

    cfg = fila.carregar_config()
    if a.sem_ia:
        cfg["criacao"]["ia"] = "nenhum"
    if a.quantidade:
        cfg["criacao"]["quantidade"] = a.quantidade
    if a.duracao:
        cfg["criacao"]["duracao_corte"] = a.duracao

    if a.montar:
        montar(a.montar, cfg)
        return
    if not a.origem:
        ap.error("informe o link/arquivo ou --montar ID")
    rid = preparar(a, cfg)
    if a.direto:
        montar(rid, cfg)


if __name__ == "__main__":
    main()
