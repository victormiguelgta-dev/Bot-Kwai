"""Transcreve o áudio com faster-whisper (com o tempo de cada palavra).
O resultado fica salvo ao lado do vídeo (.json) para não transcrever 2x."""
import json
import subprocess
import wave
from pathlib import Path

import numpy as np


def _audio(video: Path) -> np.ndarray:
    wav = video.with_suffix(".wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
                    "-ar", "16000", str(wav)], check=True)
    with wave.open(str(wav)) as w:
        dados = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    wav.unlink(missing_ok=True)
    return dados.astype(np.float32) / 32768


def idioma_de(video: Path):
    arq = video.with_suffix(".idioma.json")
    return json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else None


def transcrever(video: Path, modelo="base", idioma="pt"):
    cache = video.with_suffix(".transcricao.json")
    if cache.exists():
        print("Transcrição já existe, reaproveitando.", flush=True)
        return json.loads(cache.read_text(encoding="utf-8"))

    from faster_whisper import WhisperModel
    print(f"Transcrevendo (modelo {modelo}). Num PC antigo isso demora...", flush=True)
    m = WhisperModel(modelo, device="cpu", compute_type="int8")
    audio = _audio(video)
    # descobre o idioma com 30 s do meio do vídeo (evita abertura/créditos)
    meio = max(0, len(audio) // 2 - 16000 * 15)
    _, info = m.transcribe(audio[meio:meio + 16000 * 30], language=None)
    video.with_suffix(".idioma.json").write_text(
        json.dumps({"idioma": info.language, "certeza": round(info.language_probability, 2)}),
        encoding="utf-8")
    print(f"Idioma detectado: {info.language} ({info.language_probability:.0%})", flush=True)
    segs, _ = m.transcribe(audio, language=idioma, word_timestamps=True, vad_filter=True)
    out = []
    for s in segs:
        out.append({
            "inicio": round(s.start, 2), "fim": round(s.end, 2), "texto": s.text.strip(),
            "palavras": [{"i": round(w.start, 2), "f": round(w.end, 2), "p": w.word.strip()}
                         for w in (s.words or [])],
        })
        print(f"  {s.start:7.1f}s  {s.text.strip()[:70]}", flush=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
