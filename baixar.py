"""Baixa um vídeo por link (yt-dlp) ou usa um arquivo local."""
import re
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent
BAIXADOS = BASE / "videos" / "baixados"
BAIXADOS.mkdir(parents=True, exist_ok=True)


def slug(texto, maximo=40):
    import unicodedata
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r"[^\w\s-]", "", t).strip().lower()
    return re.sub(r"[\s_-]+", "-", t)[:maximo].strip("-") or "video"


def obter(origem: str):
    """Retorna (caminho_do_video, titulo_original)."""
    p = Path(origem).expanduser()
    if p.exists():
        destino = BAIXADOS / p.name
        if destino.resolve() != p.resolve():
            shutil.copy2(p, destino)
        return destino, p.stem

    import yt_dlp
    opcoes = {
        "format": "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(BAIXADOS / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    print(f"Baixando {origem} ...", flush=True)
    with yt_dlp.YoutubeDL(opcoes) as ydl:
        info = ydl.extract_info(origem, download=True)
        caminho = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
    return caminho, info.get("title", caminho.stem)
