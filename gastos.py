"""
Controle de gastos com a IA.

  python gastos.py          # relatório no terminal
  python gastos.py --painel # gera painel.html e abre no navegador

Cada chamada à IA fica registrada em gastos.jsonl (tokens reais devolvidos pela API).
"""
import json
import sys
import webbrowser
from collections import defaultdict
from datetime import datetime, date
from pathlib import Path

BASE = Path(__file__).resolve().parent
ARQ = BASE / "gastos.jsonl"


def _orc(cfg):
    return cfg["orcamento"]


def custo_usd(entrada, saida, cfg):
    o = _orc(cfg)
    return entrada / 1e6 * o["preco_entrada_por_milhao"] + saida / 1e6 * o["preco_saida_por_milhao"]


def estimar_tokens(texto, n_imagens=0):
    # estimativa conservadora: ~3 caracteres por token em PT + ~200 tokens por frame 480px
    return int(len(texto) / 2.2) + n_imagens * 250 + 300


def registros():
    if not ARQ.exists():
        return []
    return [json.loads(l) for l in ARQ.read_text(encoding="utf-8").splitlines() if l.strip()]


def registrar(video, modelo, entrada, saida, cortes, cfg):
    usd = custo_usd(entrada, saida, cfg)
    r = {"quando": datetime.now().isoformat(timespec="seconds"), "video": video, "modelo": modelo,
         "tokens_entrada": entrada, "tokens_saida": saida, "cortes": cortes,
         "usd": round(usd, 6), "brl": round(usd * _orc(cfg)["dolar_em_reais"], 4)}
    with ARQ.open("a", encoding="utf-8") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return r


def gasto_mes_usd():
    mes = date.today().strftime("%Y-%m")
    return sum(r["usd"] for r in registros() if r["quando"].startswith(mes))


def pode_gastar(previsto_usd, cfg):
    limite = _orc(cfg)["limite_mensal_usd"]
    return gasto_mes_usd() + previsto_usd <= limite


def resumo(cfg):
    regs = registros()
    hoje, mes = date.today().isoformat(), date.today().strftime("%Y-%m")
    dolar = _orc(cfg)["dolar_em_reais"]
    def soma(f):
        sel = [r for r in regs if f(r)]
        return {"chamadas": len(sel), "cortes": sum(r["cortes"] for r in sel),
                "entrada": sum(r["tokens_entrada"] for r in sel), "saida": sum(r["tokens_saida"] for r in sel),
                "usd": sum(r["usd"] for r in sel)}
    h, m, t = soma(lambda r: r["quando"].startswith(hoje)), soma(lambda r: r["quando"].startswith(mes)), soma(lambda r: True)
    por_dia = defaultdict(float)
    for r in regs:
        if r["quando"].startswith(mes):
            por_dia[r["quando"][:10]] += r["usd"]
    limite = _orc(cfg)["limite_mensal_usd"]
    return {"hoje": h, "mes": m, "total": t, "dolar": dolar, "limite_usd": limite,
            "restante_usd": max(0, limite - m["usd"]), "por_dia": dict(sorted(por_dia.items())),
            "ultimos": regs[-15:][::-1]}


def _brl(usd, dolar):
    v = usd * dolar
    return (f"R$ {v:.2f}" if v >= 0.10 or v == 0 else f"R$ {v:.4f}").replace(".", ",")


def relatorio(cfg):
    s, d = resumo(cfg), resumo(cfg)["dolar"]
    print(f"\n=== Gastos com IA (limite do mês: US$ {s['limite_usd']:.2f} = {_brl(s['limite_usd'], d)}) ===")
    for nome, k in (("Hoje", "hoje"), ("Este mês", "mes"), ("Total", "total")):
        x = s[k]
        media = x["usd"] / x["cortes"] if x["cortes"] else 0
        print(f"{nome:9} {x['chamadas']:3} vídeo(s) | {x['cortes']:4} cortes | "
              f"{x['entrada']:>9,} entrada + {x['saida']:>7,} saída tokens | "
              f"US$ {x['usd']:.4f} ({_brl(x['usd'], d)}) | {_brl(media, d)}/corte")
    print(f"Restante no mês: US$ {s['restante_usd']:.4f} ({_brl(s['restante_usd'], d)})")
    if s["ultimos"]:
        print("\nÚltimos vídeos:")
        for r in s["ultimos"][:8]:
            print(f"  {r['quando'][5:16]}  {r['video'][:35]:35}  {r['tokens_entrada']:>7,}+{r['tokens_saida']:>5,} tok  {_brl(r['usd'], d)}")


def painel(cfg):
    s, d = resumo(cfg), resumo(cfg)["dolar"]
    usado = s["mes"]["usd"] / s["limite_usd"] * 100 if s["limite_usd"] else 0
    maior = max(s["por_dia"].values(), default=0) or 1
    barras = "".join(
        f'<div class="b"><span style="height:{v / maior * 100:.0f}%"></span><small>{k[8:]}</small></div>'
        for k, v in s["por_dia"].items())
    linhas = "".join(
        f"<tr><td>{r['quando'][5:16].replace('T', ' ')}</td><td>{r['video']}</td><td>{r['cortes']}</td>"
        f"<td>{r['tokens_entrada']:,}</td><td>{r['tokens_saida']:,}</td><td>{_brl(r['usd'], d)}</td></tr>"
        for r in s["ultimos"])
    def card(t, x):
        return (f'<div class="c"><h3>{t}</h3><b>{_brl(x["usd"], d)}</b>'
                f'<p>{x["chamadas"]} vídeo(s) · {x["cortes"]} cortes<br>{x["entrada"] + x["saida"]:,} tokens</p></div>')
    html = f"""<!doctype html><meta charset="utf-8"><title>Gastos da IA</title>
<style>
body{{font-family:system-ui,sans-serif;background:#12151b;color:#e9ecf1;margin:0;padding:24px}}
h1{{margin:0 0 4px}} .sub{{color:#9aa3b2;margin:0 0 20px}}
.g{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}}
.c{{background:#1a1f28;border:1px solid #2f3645;border-radius:10px;padding:14px}}
.c h3{{margin:0;font-size:13px;color:#9aa3b2;text-transform:uppercase;letter-spacing:.05em}}
.c b{{font-size:28px;display:block;margin:6px 0}} .c p{{margin:0;color:#9aa3b2;font-size:13px}}
.bar{{height:12px;background:#2f3645;border-radius:6px;overflow:hidden;margin:20px 0 6px}}
.bar i{{display:block;height:100%;width:{min(usado, 100):.0f}%;background:{'#ef5a48' if usado > 80 else '#f2b236'}}}
.ch{{display:flex;align-items:flex-end;gap:6px;height:140px;margin:16px 0;padding:8px;background:#1a1f28;border-radius:10px}}
.b{{flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:center;height:100%}}
.b span{{width:100%;background:#f2b236;border-radius:3px 3px 0 0;min-height:2px}} .b small{{color:#9aa3b2;font-size:11px}}
table{{width:100%;border-collapse:collapse;font-size:14px}} td,th{{padding:8px;border-bottom:1px solid #2f3645;text-align:left}}
th{{color:#9aa3b2;font-size:12px;text-transform:uppercase}}
</style>
<h1>Gastos da IA</h1><p class="sub">Atualizado em {datetime.now():%d/%m/%Y %H:%M} · dólar a R$ {d:.2f}</p>
<div class="g">{card("Hoje", s["hoje"])}{card("Este mês", s["mes"])}{card("Total", s["total"])}
<div class="c"><h3>Restante no mês</h3><b>{_brl(s["restante_usd"], d)}</b><p>limite {_brl(s["limite_usd"], d)}</p></div></div>
<div class="bar"><i></i></div><p class="sub">{usado:.1f}% do limite mensal usado</p>
<h3>Gasto por dia (este mês)</h3><div class="ch">{barras or '<p class="sub">Sem gastos ainda</p>'}</div>
<h3>Últimos vídeos</h3><table><tr><th>Quando</th><th>Vídeo</th><th>Cortes</th><th>Entrada</th><th>Saída</th><th>Custo</th></tr>{linhas}</table>"""
    saida = BASE / "painel.html"
    saida.write_text(html, encoding="utf-8")
    return saida


if __name__ == "__main__":
    sys.path.insert(0, str(BASE))
    import fila
    cfg = fila.carregar_config()
    relatorio(cfg)
    if "--painel" in sys.argv:
        p = painel(cfg)
        print(f"\nPainel: {p}")
        webbrowser.open(p.as_uri())
