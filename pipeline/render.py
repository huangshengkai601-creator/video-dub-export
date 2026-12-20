"""Subtitle files, voice track assembly, final render."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import common

FONTS = {"zh": "Microsoft YaHei", "ar": "Arial", "ja": "Yu Gothic", "ko": "Malgun Gothic"}
CJK = {"zh", "ja", "ko"}


def build_srt(lines, path):
    chunks = []
    for i, line in enumerate(lines, 1):
        text = line["text"].strip()
        chunks.append("%d\n%s --> %s\n%s\n" % (i, common.srt_time(line["start"]), common.srt_time(line["end"]), text))
    Path(path).write_text("\n".join(chunks), encoding="utf-8")
    return Path(path)


def per_line_chars(width: int, size: int, lang: str) -> int:
    """How many characters fit on one line at this font size."""
    char_w = 1.02 if lang in CJK else 0.54
    return max(6, int(width * 0.86 / (size * char_w)))


def split_for_display(lines, cap: int, lang: str):
    """Break a subtitle that would overflow into consecutive events.

    Times are redistributed by character count, so text and voice stay in sync.
    """
    out = []
    for line in lines:
        text = line["text"].strip()
        if len(text) <= cap:
            out.append(dict(line))
            continue
        parts = _chunk(text, cap, lang)
        total = sum(len(p) for p in parts) or 1
        span = max(0.4, line["end"] - line["start"])
        cursor = line["start"]
        for p in parts:
            d = span * len(p) / total
            out.append({"start": round(cursor, 3), "end": round(cursor + d, 3), "text": p})
            cursor += d
    return out


def _chunk(text: str, cap: int, lang: str):
    if lang in CJK:
        seps = "。！？!?；;，,、 "
        parts, buf = [], ""
        for ch in text:
            buf += ch
            if len(buf) >= cap and ch in seps:
                parts.append(buf.strip())
                buf = ""
        if buf.strip():
            parts.append(buf.strip())
        final = []
        for p in parts:
            while len(p) > cap * 1.5:
                final.append(p[:cap])
                p = p[cap:]
            if p:
                final.append(p)
        return final or [text]

    words = _split_at_punct(text)
    parts, buf = [], ""
    for w in words:
        cand = (buf + " " + w).strip()
        if len(cand) <= cap or not buf:
            buf = cand
        else:
            parts.append(buf)
            buf = w
    if buf:
        parts.append(buf)

    # a single clause longer than cap still needs a hard break
    final = []
    for p in parts:
        if len(p) <= cap:
            final.append(p)
            continue
        line, cur = [], ""
        for w in p.split():
            cand = (cur + " " + w).strip()
            if len(cand) <= cap or not cur:
                cur = cand
            else:
                line.append(cur)
                cur = w
        if cur:
            line.append(cur)
        final.extend(line)
    return final or [text]


def _split_at_punct(text: str):
    """Group words into clauses ending at , . ! ? ; :"""
    out, buf = [], ""
    for w in text.split():
        buf = (buf + " " + w).strip()
        if buf.endswith((",", ".", "!", "?", ";", ":")):
            out.append(buf)
            buf = ""
    if buf:
        out.append(buf)
    return out


def build_ass(lines, path, width: int, height: int, lang: str, secondary=None, primary_lang: str = "zh", max_rows: int = 2):
    font = FONTS.get(lang, "Arial")
    size = max(24, int(round(min(width or 1080, height or 1920) * 0.062)))
    outline = max(2, int(round(height * 0.0032)))
    margin_v = max(40, int(round(height * 0.09)))

    per_line = per_line_chars(width, size, lang)
    if secondary is None:
        lines = split_for_display(lines, per_line * max_rows, lang)
    else:
        longest = max((len(l["text"]) for l in lines), default=0)
        est_rows = -(-longest // per_line)
        if est_rows > max_rows:
            size = max(20, int(round(size * max_rows / est_rows)))
            per_line = per_line_chars(width, size, lang)

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,{font},{size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{outline},1,2,60,60,{mv},1
Style: Second,{font},{size2},&H00D0D0D0,&H000000FF,&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,{outline},0,2,60,60,{mv2},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""".format(w=width, h=height, font=font, size=size, size2=max(24, int(size * 0.8)), outline=outline, mv=margin_v, mv2=max(24, int(margin_v * 0.55)))

    rows = []
    for i, line in enumerate(lines):
        start = common.ass_time(line["start"])
        end = common.ass_time(max(line["end"], line["start"] + 0.4))
        text = _esc(line["text"].strip())
        if secondary and i < len(secondary):
            sub = _esc(secondary[i].strip())
            # two lines in one event: translation on top, source below
            rows.append("Dialogue: 0,%s,%s,Main,,0,0,0,,%s\\N{\\rSecond}%s" % (start, end, sub, text))
        else:
            rows.append("Dialogue: 0,%s,%s,Main,,0,0,0,,%s" % (start, end, text))

    Path(path).write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
    return Path(path)


def _esc(text: str) -> str:
    text = text.replace("\\", "／").replace("{", "(").replace("}", ")")
    return text.replace("\n", " ").strip()


def assemble_voice(clips, total: float, out_wav):
    """Lay every dubbed line onto a silent bed at its own start time."""
    sr = common.SR
    n = int(round(total * sr)) + sr // 2
    buf = np.zeros(n, dtype=np.float32)
    for start, path in clips:
        data = common.read_wav(path, sr=sr)
        if len(data) == 0:
            continue
        i = max(0, int(round(start * sr)))
        j = min(n, i + len(data))
        if j > i:
            buf[i:j] += data[: j - i]
    peak = float(np.abs(buf).max()) if len(buf) else 0.0
    if peak > 0.99:
        buf *= 0.99 / peak
    common.write_wav(out_wav, buf, sr=sr)
    return Path(out_wav)


def compose(video, voice_wav, ass_file, out_mp4, workdir, burn: bool = True, crf: int = 20, preset: str = "veryfast"):
    """Mux new audio over the original picture, optionally burning subtitles."""
    workdir = Path(workdir)
    cmd = [common.ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error"]
    cmd += ["-i", str(Path(video).resolve()), "-i", str(Path(voice_wav).resolve())]
    if burn and ass_file:
        cmd += ["-vf", "ass=%s" % Path(ass_file).name]
    cmd += ["-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-crf", str(crf), "-preset", preset]
    cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(Path(out_mp4).resolve())]
    common.run(cmd, cwd=workdir)
    return Path(out_mp4)
