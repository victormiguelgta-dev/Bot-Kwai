"""
Template "Cine" (1080x1920), ajustado pelas dicas da agência:
  - a cena ocupa a maior parte da tela (recorte quadrado por padrão, largura toda)
  - as tarjas pretas do filme são detectadas e removidas antes de recortar
  - barra branca com TÍTULO logo acima da cena
  - legenda amarela abaixo da cena, logo + @ embaixo
  - o pouco fundo que sobra é a própria cena desfocada (nunca preto)
config "criacao.proporcao_cena": "1:1" (padrão), "4:5" (cena maior) ou "4:3"
"""
import json
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
CORES_ASS = {"amarelo": "&H0000C4FF", "branco": "&H00FFFFFF", "verde": "&H0072E04F"}


def info_video(video: Path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:format=duration", "-of", "json", str(video)],
                       capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    return j["streams"][0]["width"], j["streams"][0]["height"], float(j["format"]["duration"])


def fonte(caminho_cfg, tamanho):
    candidatos = [caminho_cfg] if caminho_cfg else []
    try:
        candidatos.append(subprocess.run(["fc-match", "-f", "%{file}", "sans-serif:bold"],
                                         capture_output=True, text=True).stdout.strip())
    except FileNotFoundError:
        pass
    candidatos += ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
    for c in candidatos:
        if c and Path(c).exists():
            return ImageFont.truetype(c, tamanho)
    return ImageFont.load_default()


PROPORCOES = {"1:1": 1.0, "4:5": 1.25, "4:3": 0.75}


def detectar_tarjas(video: Path, ini, dur):
    """Acha a área útil do filme (sem as tarjas pretas). Retorna (w, h, x, y) ou None."""
    vw, vh, _ = info_video(video)
    caixas = []
    for frac in (0.15, 0.5, 0.85):  # amostras no começo, meio e fim do corte
        t0 = ini + max(0, dur * frac - 1)
        r = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{t0:.2f}", "-t", "2", "-i", str(video),
                            "-vf", "cropdetect=limit=10:round=2:reset=1", "-f", "null", "-"],
                           capture_output=True, text=True)
        caixas += [tuple(map(int, m)) for m in re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr)]
    if not caixas:
        return None
    # união de todas as amostras: só corta o que é preto em TODAS (cena escura não vira tarja)
    x0 = min(c[2] for c in caixas)
    y0 = min(c[3] for c in caixas)
    x1 = max(c[2] + c[0] for c in caixas)
    y1 = max(c[3] + c[1] for c in caixas)
    w, h = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2
    # segurança: tarja de verdade é em cima/embaixo OU nas laterais, e a área útil é grande
    if w * h < 0.45 * vw * vh or (w < 0.9 * vw and h < 0.9 * vh):
        return None
    return (w, h, x0, y0)


def layout(cfg):
    """Cena com a largura toda e altura pela proporção; título em cima, legenda e logo embaixo."""
    fator = PROPORCOES.get(cfg["criacao"].get("proporcao_cena", "1:1"), 1.0)
    fh = int(W * fator) // 2 * 2
    fy = 380 if fh <= 1080 else 300
    return W, fh, 0, fy


def posicoes(fy, fh):
    """(y da legenda, tamanho da logo, topo da logo) conforme o espaço que sobra embaixo da cena."""
    base = fy + fh
    if H - base < 400:  # cena 4:5 (sobra pouco espaço)
        return base + 55, 90, base + 110
    return base + 75, 130, min(base + 165, H - 130 - 70)


def _quebrar(draw, texto, fnt, largura):
    linhas, atual = [], ""
    for p in texto.split():
        teste = f"{atual} {p}".strip()
        if draw.textlength(teste, font=fnt) <= largura:
            atual = teste
        else:
            if atual:
                linhas.append(atual)
            atual = p
    if atual:
        linhas.append(atual)
    return linhas


EMOJI_FONTES = ["/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
                "/usr/share/fonts/noto/NotoColorEmoji.ttf"]


def imagem_emoji(emoji, altura):
    """Desenha o emoji colorido (Noto Color Emoji só funciona no tamanho 109) e redimensiona."""
    if not emoji:
        return None
    caminho = next((f for f in EMOJI_FONTES if Path(f).exists()), None)
    if not caminho:
        try:
            caminho = subprocess.run(["fc-match", "-f", "%{file}", "emoji:color"],
                                     capture_output=True, text=True).stdout.strip()
        except FileNotFoundError:
            caminho = ""
    if not caminho or "moji" not in caminho.lower():
        print("Aviso: fonte de emoji não encontrada (sudo apt install fonts-noto-color-emoji). "
              "O título sai sem emoji.", flush=True)
        return None
    try:
        fnt = ImageFont.truetype(caminho, 109)
        img = Image.new("RGBA", (160 * max(1, len(emoji)), 160), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((10, 10), emoji, font=fnt, embedded_color=True)
        caixa = img.getbbox()
        if not caixa:
            return None
        img = img.crop(caixa)
        return img.resize((max(1, int(img.width * altura / img.height)), altura), Image.LANCZOS)
    except Exception as e:
        print(f"Aviso: não consegui desenhar o emoji ({e}).", flush=True)
        return None


def moldura(titulo, fy, fh, cfg, saida: Path, emoji=""):
    c = cfg["criacao"]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    titulo = re.sub(r"\s+", " ", titulo).strip().upper()
    espaco = fy - 26  # a barra não pode invadir a cena

    for tam in range(80, 40, -4):  # maior fonte que caiba em até 3 linhas e acima da cena
        fnt = fonte(c.get("fonte_titulo"), tam)
        em = imagem_emoji(emoji, int(tam * 0.95))
        reserva = (em.width + int(tam * 0.25)) if em else 0
        linhas = _quebrar(d, titulo, fnt, W - 90)
        if linhas and em and d.textlength(linhas[-1], font=fnt) + reserva > W - 90:
            linhas.append("")  # emoji não cabe na última linha: vai sozinho para a próxima
        alt_linha = int(tam * 1.08)
        barra_h = alt_linha * len(linhas) + 60
        if len(linhas) <= 3 and barra_h <= espaco:
            break
    barra_top = max(20, fy - barra_h - 6)
    d.rectangle([0, barra_top, W, barra_top + barra_h], fill=(255, 255, 255, 255))
    y = barra_top + 30
    for i, l in enumerate(linhas):
        ultima = i == len(linhas) - 1
        if ultima and em:
            gap = int(tam * 0.25) if l else 0
            total = d.textlength(l, font=fnt) + gap + em.width
            x0 = (W - total) / 2
            if l:
                d.text((x0, y), l, font=fnt, fill=(17, 17, 20, 255), anchor="la")
            ey = y + (alt_linha - em.height) // 2 - int(tam * 0.06)
            img.alpha_composite(em, (int(x0 + d.textlength(l, font=fnt) + gap), max(0, ey)))
        else:
            d.text((W / 2, y), l, font=fnt, fill=(17, 17, 20, 255), anchor="ma")
        y += alt_linha

    _, tam_logo, topo_logo = posicoes(fy, fh)
    logo = Path(c.get("logo", ""))
    if logo.is_file():
        lg = Image.open(logo).convert("RGBA").resize((tam_logo, tam_logo))
        mask = Image.new("L", (tam_logo, tam_logo), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, tam_logo - 1, tam_logo - 1], fill=255)
        img.paste(lg, ((W - tam_logo) // 2, topo_logo), mask)
        topo_arroba = topo_logo + tam_logo + 8
    else:
        topo_arroba = topo_logo + 60
    if c.get("arroba"):
        f2 = fonte(c.get("fonte_titulo"), 40)
        d.text((W / 2, topo_arroba), c["arroba"], font=f2, fill=(255, 255, 255, 255), anchor="ma",
               stroke_width=3, stroke_fill=(0, 0, 0, 255))
    img.save(saida)


def _ts(t):
    t = max(0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def legenda_ass(segs, ini, fim, y_centro, cfg, saida: Path):
    c = cfg["criacao"]
    cor = CORES_ASS.get(c.get("cor_legenda", "amarelo"), CORES_ASS["amarelo"])
    palavras = [w for s in segs for w in s.get("palavras", []) if w["i"] >= ini - 0.05 and w["f"] <= fim + 0.05]
    ev = []
    for k in range(0, len(palavras), 3):
        grupo = palavras[k:k + 3]
        a = grupo[0]["i"] - ini
        e = (palavras[k + 3]["i"] if k + 3 < len(palavras) else grupo[-1]["f"] + 0.3) - ini
        txt = " ".join(w["p"] for w in grupo).upper().replace("{", "").replace("}", "")
        ev.append(f"Dialogue: 0,{_ts(a)},{_ts(e)},Cap,,0,0,0,,{{\\pos(540,{y_centro})}}{txt}")
    saida.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{c.get('fonte_legenda', 'DejaVu Sans')},78,{cor},&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n", encoding="utf-8")


def renderizar(video: Path, segs, corte, cfg, saida: Path, tmp: Path):
    vw, vh, _ = info_video(video)
    fw, fh, fx, fy = layout(cfg)
    ini, fim = corte["inicio"], corte["fim"]
    png, ass = tmp / "moldura.png", tmp / "legenda.ass"
    moldura(corte["titulo"], fy, fh, cfg, png, corte.get("emoji", ""))
    y_leg = posicoes(fy, fh)[0]
    legenda_ass(segs, ini, fim, y_leg, cfg, ass)
    # 1) tira as tarjas pretas do filme  2) recorta o centro na proporção da cena
    t = detectar_tarjas(video, ini, fim - ini)
    sem_tarja = f"crop={t[0]}:{t[1]}:{t[2]}:{t[3]}," if t and (t[0] < vw - 8 or t[1] < vh - 8) else ""
    filtro = (f"[0:v]{sem_tarja}split[a][b];"
              f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2,eq=brightness=-0.15[bg];"
              f"[b]scale={fw}:{fh}:force_original_aspect_ratio=increase,crop={fw}:{fh}[fg];"
              f"[bg][fg]overlay={fx}:{fy}[v1];"
              f"[v1][1:v]overlay=0:0,ass='{ass.as_posix()}',fps=30,format=yuv420p[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{ini:.2f}", "-t", f"{fim - ini:.2f}",
                    "-i", str(video), "-i", str(png), "-filter_complex", filtro,
                    "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "21", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                    str(saida)], check=True)
