"""
Posta o PRÓXIMO vídeo da fila (videos/prontos/).

  python postar.py --ensaio   # faz tudo e para antes de publicar
  python postar.py            # publica 1 vídeo
  python postar.py --ver      # só mostra a fila e a legenda que seria usada
"""
import argparse
import sys

import fila
from kwai import Kwai, ErroBot, log


def postar_um(k: Kwai, cfg, ensaio=False) -> bool:
    video = fila.proximo()
    if not video:
        log("Fila vazia: coloque vídeos em videos/prontos/")
        return False
    legenda = fila.legenda_de(video, cfg)
    log(f"=== {video.name} | {'ENSAIO' if ensaio else 'POST'} | conta {cfg['conta']} ===")
    try:
        k.postar(video, legenda, ensaio=ensaio)
    except ErroBot as e:
        log(f"FALHOU: {e}")
        if not ensaio:
            if fila.marcar_falha(video, str(e)[:300], cfg["tentativas_por_video"]):
                log(f"{video.name} movido para videos/erro/ (tentativas esgotadas)")
        try:
            k.ir_para_feed()
        except ErroBot:
            pass
        return False
    if not ensaio:
        fila.marcar_postado(video)
        log(f"OK! Restam {fila.restantes()} na fila. Postados hoje: {fila.postados_hoje()}")
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ensaio", action="store_true")
    p.add_argument("--ver", action="store_true")
    a = p.parse_args()
    cfg = fila.carregar_config()

    if a.ver:
        from fila import PRONTOS, EXTENSOES
        vids = sorted(v for v in PRONTOS.iterdir() if v.suffix.lower() in EXTENSOES)
        print(f"{len(vids)} vídeo(s) na fila | privacidade: {cfg['privacidade']}")
        for v in vids:
            print(f" - {v.name}\n     legenda: {fila.legenda_de(v, cfg)}")
        return

    ok = postar_um(Kwai(cfg), cfg, ensaio=a.ensaio)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
