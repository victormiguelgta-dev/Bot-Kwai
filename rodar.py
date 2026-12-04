"""
Modo automático: deixa rodando e ele posta a fila sozinho,
respeitando janela de horário, limite por dia e intervalos sorteados.

  python rodar.py
Para parar: Ctrl+C
"""
import random
import time
from datetime import datetime, timedelta

import fila
from kwai import Kwai, ErroBot, log
from postar import postar_um


def hm(texto):
    h, m = map(int, texto.split(":"))
    return h, m


def limite_atingido(cfg):
    limite = cfg.get("posts_por_dia", 0)
    return limite > 0 and fila.postados_hoje() >= limite


def amanha(agora):
    return (agora + timedelta(days=1)).replace(hour=0, minute=1, second=0, microsecond=0)


def proxima_janela(cfg, agora):
    """None = pode postar agora; senão, quando voltar."""
    if cfg.get("modo_postagem") == "sequencia":
        return amanha(agora) if limite_atingido(cfg) else None
    hi, mi = hm(cfg["janela_inicio"])
    hf, mf = hm(cfg["janela_fim"])
    ini = agora.replace(hour=hi, minute=mi, second=0, microsecond=0)
    fim = agora.replace(hour=hf, minute=mf, second=0, microsecond=0)
    if agora < ini:
        return ini
    if agora >= fim or limite_atingido(cfg):
        return ini + timedelta(days=1)
    return None  # pode postar agora


def espera_segundos(cfg):
    """Quanto esperar depois de um post que deu certo."""
    if cfg.get("modo_postagem") == "sequencia":
        base = int(cfg.get("intervalo_sequencia_seg", 60))
        return max(30, base + random.randint(0, max(5, base // 4)))  # pequena variação
    return intervalo(cfg) * 60


def intervalo(cfg):
    hi, mi = hm(cfg["janela_inicio"])
    hf, mf = hm(cfg["janela_fim"])
    janela = (hf * 60 + mf) - (hi * 60 + mi)
    base = max(cfg["intervalo_minimo_min"], janela // max(cfg["posts_por_dia"], 1))
    return max(5, base + random.randint(-cfg["variacao_min"], cfg["variacao_min"]))


def main():
    cfg = fila.carregar_config()
    limite = cfg.get("posts_por_dia", 0) or "sem limite"
    if cfg.get("modo_postagem") == "sequencia":
        modo = f"um atrás do outro (~{cfg.get('intervalo_sequencia_seg', 60)}s entre posts)"
    else:
        modo = f"horários {cfg['janela_inicio']}-{cfg['janela_fim']}"
    log(f"Bot iniciado | conta {cfg['conta']} | {modo} | limite {limite}/dia | "
        f"privacidade {cfg['privacidade']}")
    k = Kwai(cfg)
    while True:
        cfg = fila.carregar_config()  # dá para editar o config com o bot rodando
        agora = datetime.now()
        espera_ate = proxima_janela(cfg, agora)
        if espera_ate:
            motivo = "Limite do dia atingido" if limite_atingido(cfg) else "Fora do horário"
            log(f"{motivo}. Volto às {espera_ate:%d/%m %H:%M}.")
            dormir(min((espera_ate - agora).total_seconds(), 600))  # reconfere a cada 10 min
            continue
        if not fila.proximo():
            log("Fila vazia. Confiro de novo em 5 min.")
            dormir(300)
            continue
        try:
            ok = postar_um(k, cfg)
        except Exception as e:  # celular desconectado etc.
            log(f"Erro inesperado: {e!r}. Reconectando em 2 min.")
            time.sleep(120)
            try:
                k = Kwai(cfg)
            except Exception as e2:
                log(f"Sem celular: {e2!r}")
            continue
        seg = espera_segundos(cfg) if ok else 120
        proximo = datetime.now() + timedelta(seconds=seg)
        log(f"Próximo post às {proximo:%H:%M:%S} (em {seg // 60} min {seg % 60} s).")
        dormir(seg)


def dormir(seg):
    """Espera em pedaços: se o config mudar (ex.: trocou o modo), o bot percebe logo."""
    fim = time.time() + max(1, seg)
    antes = (fila.BASE / "config.json").stat().st_mtime
    while time.time() < fim:
        time.sleep(min(15, fim - time.time()))
        if (fila.BASE / "config.json").stat().st_mtime != antes:
            log("Configuração mudou, recalculando.")
            return


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Bot parado pelo usuário.")
