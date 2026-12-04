"""
A IA lê a transcrição (e alguns frames do vídeo) e devolve os cortes:
  [{inicio, fim, titulo, legenda, hashtags[]}]

Provedores (config "criacao.ia"):
  "anthropic" -> Claude pela API (precisa da variável ANTHROPIC_API_KEY)
  "ollama"    -> modelo local (http://localhost:11434), grátis mas lento
  "nenhum"    -> sem IA: divide pelas frases e usa título/hashtags padrão
"""
import base64
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path


def _mmss(s):
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


# ---------- utilidades de trechos ----------
def ajustar(segs, inicio, fim, alvo):
    """Encosta início/fim nas frases e garante a duração entre 50% e 150% do alvo."""
    ini_i = min(range(len(segs)), key=lambda i: abs(segs[i]["inicio"] - inicio))
    fim_i = min(range(ini_i, len(segs)), key=lambda i: abs(segs[i]["fim"] - fim))
    while segs[fim_i]["fim"] - segs[ini_i]["inicio"] < alvo * 0.5 and fim_i + 1 < len(segs):
        fim_i += 1
    while segs[fim_i]["fim"] - segs[ini_i]["inicio"] > alvo * 1.5 and fim_i > ini_i:
        fim_i -= 1
    return segs[ini_i]["inicio"], segs[fim_i]["fim"]


def candidatos(segs, alvo):
    """Janelas sem sobreposição, sempre começando e terminando em frase."""
    out, i = [], 0
    while i < len(segs):
        j = i
        while j + 1 < len(segs) and segs[j]["fim"] - segs[i]["inicio"] < alvo * 0.9:
            j += 1
        dur = segs[j]["fim"] - segs[i]["inicio"]
        if dur >= alvo * 0.5:
            texto = " ".join(s["texto"] for s in segs[i:j + 1])
            out.append({"inicio": segs[i]["inicio"], "fim": segs[j]["fim"], "texto": texto})
        i = j + 1
    return out


def _tags(lista, padrao, maximo=7):
    vistas, out = set(), []
    for t in list(lista) + padrao.split():
        t = "#" + re.sub(r"[^\w]", "", t.lstrip("#"), flags=re.UNICODE).lower()
        if len(t) > 2 and t not in vistas:
            vistas.add(t)
            out.append(t)
    return out[:maximo]


# ---------- sem IA ----------
def sem_ia(segs, qtd, alvo, cfg):
    cands = candidatos(segs, alvo)
    if not cands:
        return []
    passo = max(1, len(cands) // qtd)
    escolhidos = cands[::passo][:qtd]
    out = []
    for c in escolhidos:
        palavras = c["texto"].split()
        out.append({"inicio": c["inicio"], "fim": c["fim"],
                    "titulo": " ".join(palavras[:8]).upper(),
                    "legenda": " ".join(palavras[:14]) + "...",
                    "hashtags": _tags([], cfg["hashtags_padrao"])})
    return out


# ---------- com IA ----------
PROMPT = """Você edita cortes curtos (Kwai/TikTok) de filmes e vídeos em português do Brasil.
Conta: {conta}. Vídeo de origem: "{titulo}".

Abaixo está a transcrição com tempos (segundos). Escolha os {qtd} MELHORES trechos para virar cortes
de cerca de {alvo} segundos cada (mínimo {minimo}s, máximo {maximo}s). Prefira: tensão, reviravolta,
humor, frase de impacto, cena que se entende sozinha. Não sobreponha trechos. Comece e termine em
frases completas.

Para cada corte escreva:
- "titulo": vai na barra branca em cima do vídeo. CAIXA ALTA, até 60 caracteres, gancho forte,
  sem emoji, sem dar spoiler do final. Ex.: "ELE NÃO SABIA COM QUEM ESTAVA MEXENDO"
- "legenda": descrição do post, até 120 caracteres, com 1 ou 2 emojis e de preferência uma pergunta
  para gerar comentário.
- "hashtags": 3 a 5 hashtags específicas do conteúdo (gênero, tema), sem repetir estas padrão:
  {padrao}

Responda SOMENTE com JSON, sem texto antes ou depois:
{{"cortes": [{{"inicio": 12.5, "fim": 71.0, "titulo": "...", "legenda": "...", "hashtags": ["#..."]}}]}}

TRANSCRIÇÃO:
{transcricao}"""


def _frames(video: Path, duracao, n=6):
    imgs = []
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(n):
            t = duracao * (k + 0.5) / n
            f = Path(tmp) / f"{k}.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.1f}", "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "5", str(f)])
            if f.exists():
                imgs.append(base64.b64encode(f.read_bytes()).decode())
    return imgs


def _json(texto):
    m = re.search(r"\{.*\}", texto, re.S)
    if not m:
        raise ValueError("IA não devolveu JSON")
    return json.loads(m.group(0))["cortes"]


def tokens_saida(cfg):
    """Cada corte pede ~120 tokens de resposta: 60 cortes precisam de mais que o padrão."""
    return max(cfg["orcamento"]["max_tokens_saida_por_video"], cfg["criacao"]["quantidade"] * 120)


def _anthropic(prompt, imgs, cfg):
    import anthropic
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("Falta a variável ANTHROPIC_API_KEY")
    conteudo = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}}
                for b in imgs]
    conteudo.append({"type": "text", "text": prompt})
    r = anthropic.Anthropic().messages.create(
        model=cfg["criacao"]["modelo_ia"], max_tokens=tokens_saida(cfg),
        messages=[{"role": "user", "content": conteudo}])
    return r.content[0].text, r.usage.input_tokens, r.usage.output_tokens


def _ollama(prompt, imgs, cfg):
    import urllib.request
    corpo = json.dumps({"model": cfg["criacao"].get("modelo_ollama", "llama3.1"), "stream": False,
                        "format": "json", "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("http://localhost:11434/api/chat", corpo,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())["message"]["content"]


def escolher_cortes(video: Path, titulo, segs, duracao_video, cfg):
    c = cfg["criacao"]
    qtd, alvo = c["quantidade"], c["duracao_corte"]
    if not segs:
        return []
    if c["ia"] == "nenhum":
        return sem_ia(segs, qtd, alvo, cfg)

    import gastos
    orc = cfg["orcamento"]
    n_frames = orc.get("frames_por_video", 6)

    def montar(passo):
        linhas = [f"[{s['inicio']:.0f}-{s['fim']:.0f}] {s['texto']}" for s in segs[::passo]]
        return PROMPT.format(conta=cfg["conta"], titulo=titulo, qtd=qtd, alvo=alvo,
                             minimo=int(alvo * 0.5), maximo=int(alvo * 1.5),
                             padrao=cfg["hashtags_padrao"], transcricao="\n".join(linhas))

    # 1) cabe no limite por vídeo? se não, tira os frames e depois "afina" a transcrição
    passo, prompt = 1, montar(1)
    if c["ia"] == "anthropic":
        while gastos.estimar_tokens(prompt, n_frames) > orc["max_tokens_entrada_por_video"]:
            if n_frames:
                n_frames = 0
            elif passo < 6:
                passo += 1
                prompt = montar(passo)
            else:
                print("Vídeo grande demais para o limite de tokens. Usando divisão sem IA.", flush=True)
                return sem_ia(segs, qtd, alvo, cfg)
        previsto_tok = gastos.estimar_tokens(prompt, n_frames)
        previsto = gastos.custo_usd(previsto_tok, tokens_saida(cfg), cfg)
        print(f"Estimativa: ~{previsto_tok:,} tokens de entrada, até US$ {previsto:.4f} "
              f"(frames: {n_frames}, transcrição 1 a cada {passo} frase(s)).", flush=True)
        # 2) cabe no limite do mês?
        if not gastos.pode_gastar(previsto, cfg):
            print(f"Limite mensal de US$ {orc['limite_mensal_usd']:.2f} atingido "
                  f"(gasto: US$ {gastos.gasto_mes_usd():.4f}). Usando divisão sem IA.", flush=True)
            return sem_ia(segs, qtd, alvo, cfg)
    try:
        if c["ia"] == "anthropic":
            imgs = _frames(video, duracao_video, n_frames) if n_frames else []
            resp, t_in, t_out = _anthropic(prompt, imgs, cfg)
            r = gastos.registrar(video.name, c["modelo_ia"], t_in, t_out, qtd, cfg)
            print(f"Gasto real: {t_in:,} + {t_out:,} tokens = US$ {r['usd']:.4f} "
                  f"(R$ {r['brl']:.3f}). No mês: US$ {gastos.gasto_mes_usd():.4f}", flush=True)
        else:
            resp = _ollama(prompt, [], cfg)
        brutos = _json(resp)
    except Exception as e:
        print(f"IA falhou ({e}). Usando divisão automática sem IA.", flush=True)
        return sem_ia(segs, qtd, alvo, cfg)

    out, usados = [], []
    for b in brutos[:qtd]:
        try:
            ini, fim = ajustar(segs, float(b["inicio"]), float(b["fim"]), alvo)
        except (KeyError, ValueError, TypeError):
            continue
        if any(ini < u_f and fim > u_i for u_i, u_f in usados):
            continue  # sobreposto
        usados.append((ini, fim))
        out.append({"inicio": ini, "fim": fim,
                    "titulo": re.sub(r"[^\w\s!?.,'\-]", "", str(b.get("titulo", "")), flags=re.UNICODE).strip().upper()[:70],
                    "legenda": str(b.get("legenda", ""))[:150],
                    "hashtags": _tags(b.get("hashtags", []), cfg["hashtags_padrao"])})
    return sorted(out, key=lambda x: x["inicio"])
