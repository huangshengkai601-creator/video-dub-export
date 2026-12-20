"""Speech to timed segments, local and offline-friendly."""
from __future__ import annotations

import os
from pathlib import Path

from . import common

# Models are pulled from the HF mirror by default: huggingface.co is not reachable in CN.
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

MODELS = ["tiny", "base", "small", "medium", "large-v3"]


def transcribe(
    video,
    workdir,
    model: str = "small",
    language: str | None = None,
    device: str = "cpu",
    compute_type: str = "int8",
    vad: bool = True,
):
    """Return [{start, end, text}] plus detected language."""
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except Exception as exc:  # pragma: no cover
        raise SystemExit(
            "faster-whisper is required for transcription.\n"
            "  pip install faster-whisper\n"
            "Or skip ASR by passing --script script.json\n"
            "Original error: %s" % exc
        )

    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    wav = workdir / "asr_input.wav"
    if not wav.exists():
        common.to_wav(video, wav, sr=16000)

    data = common.read_wav(wav, sr=16000)
    audio = np.asarray(data, dtype=np.float32)

    m = WhisperModel(model, device=device, compute_type=compute_type)
    segments, info = m.transcribe(
        audio,
        language=language,
        vad_filter=vad,
        vad_parameters={"min_silence_duration_ms": 350},
        beam_size=5,
        condition_on_previous_text=False,
    )

    out = []
    for s in segments:
        text = (s.text or "").strip()
        if not text:
            continue
        out.append({"start": round(float(s.start), 3), "end": round(float(s.end), 3), "text": text})

    return {"language": getattr(info, "language", language), "segments": out}


def merge_short(segments, max_chars: int = 40, max_dur: float = 9.0):
    """Glue tiny fragments so each subtitle line stays readable."""
    if not segments:
        return []
    merged = [dict(segments[0])]
    for seg in segments[1:]:
        last = merged[-1]
        gap = seg["start"] - last["end"]
        combined = last["text"] + seg["text"]
        if gap < 0.35 and len(combined) <= max_chars and (seg["end"] - last["start"]) <= max_dur:
            last["text"] = combined
            last["end"] = seg["end"]
        else:
            merged.append(dict(seg))
    return merged


def split_long(segments, max_chars: int = 32):
    """Split a long line at punctuation, distributing time by character count."""
    out = []
    for seg in segments:
        text = seg["text"]
        if len(text) <= max_chars:
            out.append(seg)
            continue
        parts = _chunk(text, max_chars)
        total = sum(len(p) for p in parts) or 1
        span = seg["end"] - seg["start"]
        cursor = seg["start"]
        for p in parts:
            d = span * len(p) / total
            out.append({"start": round(cursor, 3), "end": round(cursor + d, 3), "text": p})
            cursor += d
    return out


def _chunk(text: str, max_chars: int):
    seps = "。！？!?；;，,、 "
    parts, buf = [], ""
    for ch in text:
        buf += ch
        if len(buf) >= max_chars and ch in seps:
            parts.append(buf.strip())
            buf = ""
    if buf.strip():
        parts.append(buf.strip())
    final = []
    for p in parts:
        while len(p) > max_chars * 1.6:
            cut = max_chars
            final.append(p[:cut])
            p = p[cut:]
        if p:
            final.append(p)
    return final or [text]
