"""
Gêneros, hashtags e descrição do post (sem IA).

As hashtags de cada gênero ficam no config.json ("hashtags_por_genero") e podem ser
editadas na aba Ajustes. As fixas da conta ficam em "hashtags_padrao".
"""
import re

GENEROS = [
    "terror", "suspense", "ação", "comédia", "drama", "romance", "aventura", "ficção científica",
    "fantasia", "animação", "policial", "guerra", "faroeste", "mistério", "família", "musical",
    "documentário", "esporte",
]

HASHTAGS_SUGERIDAS = {
    "terror": "#terror #filmedeterror #medo #sustos",
    "suspense": "#suspense #filmedesuspense #tensao #misterio",
    "ação": "#acao #filmedeacao #luta #adrenalina",
    "comédia": "#comedia #filmedecomedia #engracado #rir",
    "drama": "#drama #filmededrama #emocionante #chorei",
    "romance": "#romance #filmederomance #amor #casal",
    "aventura": "#aventura #filmedeaventura #jornada",
    "ficção científica": "#ficcaocientifica #scifi #futuro",
    "fantasia": "#fantasia #filmedefantasia #magia",
    "animação": "#animacao #desenho #filmeanimado",
    "policial": "#policial #crime #investigacao",
    "guerra": "#guerra #filmedeguerra #soldado",
    "faroeste": "#faroeste #velhooeste #western",
    "mistério": "#misterio #enigma #reviravolta",
    "família": "#familia #filmedefamilia #sessaodatarde",
    "musical": "#musical #musica #filmemusical",
    "documentário": "#documentario #historiareal #curiosidades",
    "esporte": "#esporte #filmedeesporte #superacao",
}

DESCRICAO = {
    "terror": "Você teria coragem? 😨",
    "suspense": "Você descobriu antes do final? 👀",
    "ação": "Essa cena é pura adrenalina 🔥",
    "comédia": "Não tem como não rir 😂",
    "drama": "Essa cena mexe com qualquer um 💔",
    "romance": "Quem nunca viveu algo assim? ❤️",
    "policial": "Quem você acha que foi? 🕵️",
    "mistério": "Quem você acha que foi? 🕵️",
}


def normalizar(texto):
    """'#Terror, filmes  medo' -> ['#terror', '#filmes', '#medo']"""
    out = []
    for t in re.split(r"[\s,;]+", texto or ""):
        t = re.sub(r"[^\w]", "", t.lstrip("#"), flags=re.UNICODE).lower()
        if len(t) > 1 and "#" + t not in out:
            out.append("#" + t)
    return out


def completar(do_usuario, genero, cfg, total=6):
    """As suas hashtags primeiro; se forem menos que 'total', completa com as do gênero e as fixas."""
    tags = normalizar(do_usuario)
    if len(tags) >= total:
        return tags
    por_genero = cfg.get("hashtags_por_genero") or HASHTAGS_SUGERIDAS
    for t in normalizar(por_genero.get(genero, "")) + normalizar(cfg.get("hashtags_padrao", "")):
        if len(tags) >= total:
            break
        if t not in tags:
            tags.append(t)
    return tags


def descricao_padrao(genero, parte=None, total=None):
    base = DESCRICAO.get(genero, "Assiste até o final 🎬")
    if parte:
        return f"Parte {parte}/{total} 🎬 {base} Segue pra não perder a próxima!"
    return base
