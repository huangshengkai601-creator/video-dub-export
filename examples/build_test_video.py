# -*- coding: utf-8 -*-
"""Build a throwaway test clip: solid background + real Chinese speech."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import edge_tts
import numpy as np

sys.path.insert(0, r"C:\Users\Administrator\Doubao\chats\2026-12-20\new-chat-1\video-dub-export")
from pipeline import common  # noqa: E402

OUT = Path(os.environ["TEMP"]) / "dubtest"
OUT.mkdir(parents=True, exist_ok=True)

LINES = [
    "你只看见他站在云上。",
    "可你见过他从泥里爬出来的样子吗。",
    "这一次，换我护着他。",
]
VOICE = "zh-CN-XiaoxiaoNeural"


async def synth_all():
    paths = []
    for i, text in enumerate(LINES):
        p = OUT / ("zh_%d.mp3" % i)
        await edge_tts.Communicate(text, VOICE).save(str(p))
        paths.append(p)
    return paths


def main():
    mp3s = asyncio.run(synth_all())
    total = 0.0
    clips = []
    for i, p in enumerate(mp3s):
        wav = OUT / ("zh_%d.wav" % i)
        common.to_wav(p, wav, sr=common.SR)
        d = common.duration_of(wav)
        clips.append((total, wav, d))
        print("line %d  %.2fs  %s" % (i, d, LINES[i]))
        total += d + 0.55

    bed = np.zeros(int((total + 1.0) * common.SR), dtype=np.float32)
    for start, wav, d in clips:
        data = common.read_wav(wav, sr=common.SR)
        i = int(start * common.SR)
        bed[i:i + len(data)] += data
    peak = float(np.abs(bed).max())
    if peak > 0.95:
        bed *= 0.95 / peak
    voice = OUT / "bed.wav"
    common.write_wav(voice, bed, sr=common.SR)
    print("bed duration %.2fs" % (len(bed) / common.SR))

    dur = len(bed) / common.SR
    video = OUT / "test.mp4"
    cmd = [
        common.ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=0x1b2a3a:s=720x1280:d=%.2f:r=25" % dur,
        "-i", str(voice),
        "-map", "0:v", "-map", "1:a",
        "-vf", "drawbox=x=0:y=0:w=720:h=1280:color=0x1b2a3a@1:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "24", "-preset", "veryfast",
        "-c:a", "aac", "-b:a", "160k", "-shortest", str(video),
    ]
    subprocess.run(cmd, check=True)
    print("video ->", video, "%.1f KB" % (video.stat().st_size / 1024))
    print("expected segments:")
    for start, wav, d in clips:
        print("  %.2f - %.2f" % (start, start + d))


if __name__ == "__main__":
    main()
