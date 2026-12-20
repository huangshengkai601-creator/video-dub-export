"""Batch synthesis: fire all lines at once, then fit each into its slot."""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from . import common

VOICES = {
    "en": ["en-US-AriaNeural", "en-US-GuyNeural", "en-GB-SoniaNeural"],
    "es": ["es-ES-ElviraNeural", "es-MX-DaliaNeural", "es-AR-ElenaNeural"],
    "ar": ["ar-EG-SalmaNeural", "ar-SA-ZariyahNeural", "ar-AE-FatimaNeural"],
    "ja": ["ja-JP-NanamiNeural", "ja-JP-KeitaNeural"],
    "ko": ["ko-KR-SunHiNeural", "ko-KR-InJoonNeural"],
    "pt": ["pt-BR-FranciscaNeural", "pt-PT-RaquelNeural"],
    "ru": ["ru-RU-SvetlanaNeural", "ru-RU-DmitryNeural"],
    "fr": ["fr-FR-DeniseNeural", "fr-FR-HenriNeural"],
    "de": ["de-DE-KatjaNeural", "de-DE-ConradNeural"],
    "th": ["th-TH-PremwadeeNeural", "th-TH-NiwatNeural"],
    "vi": ["vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"],
    "id": ["id-ID-GadisNeural", "id-ID-ArdiNeural"],
    "zh": ["zh-CN-XiaoxiaoNeural", "zh-CN-YunxiNeural"],
}

SEM = asyncio.Semaphore(6)


def voice_for(lang: str, index: int = 0) -> str:
    pool = VOICES.get(lang) or VOICES["en"]
    return pool[min(index, len(pool) - 1)]


async def _synth_async(text: str, voice: str, path: Path, rate: str = "+0%"):
    import edge_tts

    async with SEM:
        for attempt in range(3):
            try:
                comm = edge_tts.Communicate(text, voice, rate=rate)
                await comm.save(str(path))
                if path.exists() and path.stat().st_size > 800:
                    return
                raise RuntimeError("empty audio")
            except Exception:
                if attempt == 2:
                    raise
                await asyncio.sleep(1.5 * (attempt + 1))


def synth(text: str, voice: str, out_mp3, rate: str = "+0%"):
    out_mp3 = Path(out_mp3)
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    asyncio.run(_synth_async(text, voice, out_mp3, rate))
    return out_mp3


def synth_batch(texts, voice: str, workdir, prefix: str = "seg"):
    workdir = Path(workdir)
    wd = workdir / "tts"
    wd.mkdir(parents=True, exist_ok=True)
    paths = [wd / ("%s_%03d.mp3" % (prefix, i)) for i in range(len(texts))]

    async def runner():
        await asyncio.gather(*[_synth_async(t, voice, p) for t, p in zip(texts, paths)])

    asyncio.run(runner())
    return paths


def fit(mp3_path, slot: float, workdir, tag: str, max_speed: float = 1.55):
    """Squeeze one clip into `slot` seconds by time-stretching, never below real pitch."""
    mp3_path = Path(mp3_path)
    wd = Path(workdir) / "fit"
    wd.mkdir(parents=True, exist_ok=True)
    raw = wd / ("%s.raw.wav" % tag)
    out = wd / ("%s.wav" % tag)

    common.to_wav(mp3_path, raw, sr=common.SR)
    dur = common.duration_of(raw)

    if slot <= 0 or dur <= slot + 0.08:
        shutil.copyfile(raw, out)
        return out, dur

    target = max(0.3, slot - 0.05)
    ratio = min(max(dur / target, 1.0), max_speed)
    cmd = [common.ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw)]
    cmd += ["-filter:a", "atempo=%.4f" % ratio, "-ac", "1", "-ar", str(common.SR), "-c:a", "pcm_s16le", str(out)]
    common.run(cmd)
    return out, common.duration_of(out)
