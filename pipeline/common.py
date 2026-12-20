"""Shared helpers: ffmpeg discovery, probing, wav io, timing."""
from __future__ import annotations

import json
import os
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 44100


def ffmpeg_exe() -> str:
    p = os.environ.get("DUB_FFMPEG")
    if p and Path(p).exists():
        return p
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def run(cmd, cwd=None, timeout=7200):
    proc = subprocess.run(
        [str(c) for c in cmd],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-1500:]
        raise RuntimeError("command failed: %s\n%s" % (" ".join(map(str, cmd)), tail))
    return proc


def probe(path) -> dict:
    """Parse `ffmpeg -i` output. No ffprobe dependency."""
    proc = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    info = proc.stderr or ""
    out = {"duration": 0.0, "width": 0, "height": 0, "sample_rate": 0, "channels": 0, "has_audio": False}
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", info)
    if m:
        out["duration"] = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Video:.*?[, ](\d{2,5})x(\d{2,5})", info)
    if m:
        out["width"], out["height"] = int(m.group(1)), int(m.group(2))
    if "Audio:" in info:
        out["has_audio"] = True
        m = re.search(r"Audio:.*?(\d+)\s*Hz", info)
        if m:
            out["sample_rate"] = int(m.group(1))
        out["channels"] = 1 if re.search(r"Audio:.*?mono", info) else 2
    return out


def to_wav(src, dst, sr: int = SR, mono: bool = True, start=None, dur=None):
    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", "%.3f" % start]
    cmd += ["-i", str(src)]
    if dur is not None:
        cmd += ["-t", "%.3f" % dur]
    cmd += ["-vn", "-ac", "1" if mono else "2", "-ar", str(sr), "-c:a", "pcm_s16le", str(dst)]
    run(cmd)
    return Path(dst)


def read_wav(path, sr: int = SR) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        ch = w.getnchannels()
        sw = w.getsampwidth()
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise RuntimeError("unexpected sample width %s" % sw)
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if rate != sr:
        data = resample_linear(data, rate, sr)
    return data


def write_wav(path, data: np.ndarray, sr: int = SR):
    pcm = np.clip(data, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return Path(path)


def resample_linear(data: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    if sr_from == sr_to or len(data) == 0:
        return data
    n_to = int(round(len(data) * sr_to / sr_from))
    if n_to <= 0:
        return data
    x_old = np.arange(len(data), dtype=np.float64)
    x_new = np.linspace(0, len(data) - 1, n_to, dtype=np.float64)
    return np.interp(x_new, x_old, data).astype(np.float32)


def duration_of(path) -> float:
    return float(probe(path)["duration"])


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    return Path(path)


def srt_time(t: float) -> str:
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t - h * 3600 - m * 60
    return "%02d:%02d:%02d,%03d" % (h, m, int(s), int(round((s - int(s)) * 1000)) % 1000)


def ass_time(t: float) -> str:
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t - h * 3600 - m * 60
    cs = int(round((s - int(s)) * 100))
    if cs >= 100:
        cs = 99
    return "%d:%02d:%02d.%02d" % (h, m, int(s), cs)
