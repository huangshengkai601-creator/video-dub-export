#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""video-dub-export: one command turns a finished video into multi-language dubbed versions.

    python dub.py run input.mp4 --to en,es,ar

Pipeline: transcribe -> translate -> synthesize -> fit to shot -> burn subtitles -> mux.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline import asr, common, dub_tts, render, translate  # noqa: E402

SUPPORTED = sorted(dub_tts.VOICES.keys())


def log(msg: str):
    print(msg, flush=True)


def _mmss(sec: float) -> str:
    sec = max(0.0, sec)
    return "%d:%02d" % (int(sec // 60), int(sec % 60))


# ---------------------------------------------------------------- probe


def cmd_probe(args):
    info = common.probe(args.video)
    log("file      : %s" % Path(args.video).name)
    log("duration  : %s (%.2fs)" % (_mmss(info["duration"]), info["duration"]))
    log("resolution: %sx%s" % (info["width"], info["height"]))
    log("audio     : %s" % ("yes, %s Hz %s" % (info["sample_rate"], "mono" if info["channels"] == 1 else "stereo") if info["has_audio"] else "none"))
    return info


# ---------------------------------------------------------------- transcribe


def cmd_transcribe(args):
    video = Path(args.video).resolve()
    work = Path(args.work or (video.parent / ("_dub_" + video.stem)))
    work.mkdir(parents=True, exist_ok=True)
    log("[asr] model=%s  this can take a while on first run (model download)" % args.model)
    t0 = time.time()
    script = asr.transcribe(video, work, model=args.model, language=args.lang, vad=not args.no_vad)
    segs = asr.split_long(asr.merge_short(script["segments"]))
    script["segments"] = segs
    out = Path(args.output or (work / "script.json"))
    common.save_json(out, script)
    log("[asr] %d lines in %.1fs, language=%s" % (len(segs), time.time() - t0, script.get("language")))
    for s in segs[:5]:
        log("   %6.2f-%6.2f %s" % (s["start"], s["end"], s["text"]))
    log("[asr] saved -> %s" % out)
    return script


# ---------------------------------------------------------------- run


def cmd_run(args):
    video = Path(args.video).resolve()
    if not video.exists():
        raise SystemExit("video not found: %s" % video)

    work = Path(args.work or (video.parent / ("_dub_" + video.stem))).resolve()
    work.mkdir(parents=True, exist_ok=True)
    out_dir = Path(args.out or (video.parent / "out")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    targets = [x.strip().lower() for x in args.to.split(",") if x.strip()]
    unknown = [t for t in targets if t not in SUPPORTED]
    if unknown:
        raise SystemExit("unsupported language(s): %s\nsupported: %s" % (",".join(unknown), ", ".join(SUPPORTED)))

    info = cmd_probe(args)
    total = info["duration"] or 0.0

    # ---- 1. script
    script_path = work / "script.json"
    if args.script:
        script = common.load_json(args.script)
        log("\n[1/4] script  <- %s" % args.script)
    elif script_path.exists() and not args.force:
        script = common.load_json(script_path)
        log("\n[1/4] script  <- cached %s  (use --force to redo)" % script_path.name)
    else:
        log("\n[1/4] transcribing with %s ..." % args.model)
        t0 = time.time()
        script = asr.transcribe(video, work, model=args.model, language=args.src_value, vad=not args.no_vad)
        script["segments"] = asr.split_long(asr.merge_short(script["segments"]))
        common.save_json(script_path, script)
        log("      %d lines in %.1fs" % (len(script["segments"]), time.time() - t0))

    segments = script["segments"]
    if not segments:
        raise SystemExit("no speech found in this video")

    src = args.src_value or script.get("language") or "zh"
    if src not in SUPPORTED:
        src = "zh" if src.startswith("zh") else "en"
    log("      source language: %s, %d lines" % (src, len(segments)))
    for s in segments:
        log("        %6.2f %s" % (s["start"], s["text"][:48]))

    # slot for each line: must not run into the next line's start
    starts = [s["start"] for s in segments]
    slots = []
    for i, s in enumerate(segments):
        nxt = starts[i + 1] if i + 1 < len(starts) else max(total, s["end"])
        slots.append(max(0.5, nxt - s["start"] - 0.06))

    results = []
    for tgt in targets:
        t_lang = time.time()
        log("\n[2/4] %s  translating ..." % tgt)
        translated = translate.translate_lines(
            [s["text"] for s in segments], src, tgt, backend=args.translator
        )
        for s, t in list(zip(segments, translated))[:3]:
            log("        %s" % t[:60])

        log("[3/4] %s  synthesizing %d lines with %s" % (tgt, len(translated), dub_tts.voice_for(tgt, args.voice_index)))
        mp3s = dub_tts.synth_batch(translated, dub_tts.voice_for(tgt, args.voice_index), work / tgt, prefix=tgt)

        clips = []
        over = 0
        for i, (seg, mp3, slot) in enumerate(zip(segments, mp3s, slots)):
            wav, dur = dub_tts.fit(mp3, slot, work / tgt, tag="%s_%03d" % (tgt, i), max_speed=args.max_speed)
            if dur > slot + 0.05:
                over += 1
            clips.append((seg["start"], wav))
        if over:
            log("      %d line(s) still slightly over their slot (audio kept, picture untouched)" % over)

        voice_wav = work / tgt / "voice.wav"
        render.assemble_voice(clips, max(total, segments[-1]["end"] + 0.5), voice_wav)
        if args.keep_sfx > 0 and info.get("has_audio"):
            voice_wav = _mix_sfx(video, voice_wav, args.keep_sfx, work / tgt / "voice_sfx.wav")

        log("[4/4] %s  burning subtitles and muxing" % tgt)
        lines = [
            {"start": s["start"], "end": min(s["end"] + 0.25, (starts[i + 1] - 0.02) if i + 1 < len(starts) else total), "text": translated[i]}
            for i, s in enumerate(segments)
        ]
        ass = render.build_ass(
            lines,
            work / tgt / "subs.ass",
            info["width"] or 1080,
            info["height"] or 1920,
            tgt,
            secondary=[s["text"] for s in segments] if args.bilingual else None,
        )
        out_path = out_dir / ("%s.%s.mp4" % (video.stem, tgt))
        render.compose(
            video, voice_wav, ass if not args.no_burn else None, out_path,
            workdir=work / tgt, burn=not args.no_burn, crf=args.crf,
        )
        size_mb = out_path.stat().st_size / 1024 / 1024
        log("      -> %s  (%.1f MB, %.1fs)" % (out_path.name, size_mb, time.time() - t_lang))
        results.append(out_path)

    log("\ndone. %d version(s) in %s" % (len(results), out_dir))
    for p in results:
        log("  %s" % p)
    return results


def _mix_sfx(video, voice_wav, gain: float, out_wav):
    S = common.SR
    cmd = [
        common.ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(voice_wav), "-i", str(video),
        "-filter_complex",
        "[0:a]volume=1.0[a];[1:a]volume=%.3f[b];[a][b]amix=inputs=2:duration=first:normalize=0[o]" % gain,
        "-map", "[o]", "-ac", "1", "-ar", str(S), "-c:a", "pcm_s16le", str(out_wav),
    ]
    common.run(cmd)
    return Path(out_wav)


# ---------------------------------------------------------------- cli


def build_parser():
    p = argparse.ArgumentParser(
        prog="dub.py",
        description="Turn one finished video into multi-language dubbed versions.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("probe", help="print video info")
    sp.add_argument("video")
    sp.set_defaults(func=cmd_probe)

    st = sub.add_parser("transcribe", help="speech to timed script json")
    st.add_argument("video")
    st.add_argument("--model", default="small", choices=asr.MODELS)
    st.add_argument("--lang", default=None, help="force source language, e.g. zh")
    st.add_argument("--no-vad", action="store_true")
    st.add_argument("-o", "--output", default=None)
    st.add_argument("--work", default=None)
    st.set_defaults(func=cmd_transcribe, lang_value=None)

    sr = sub.add_parser("run", help="full pipeline")
    sr.add_argument("video")
    sr.add_argument("--to", required=True, help="target languages, comma separated: en,es,ar")
    sr.add_argument("--src", default=None, help="source language (default: auto detect)")
    sr.add_argument("--model", default="small", choices=asr.MODELS)
    sr.add_argument("--no-vad", action="store_true")
    sr.add_argument("--translator", default="auto", choices=["auto", "llm", "mymemory", "google"])
    sr.add_argument("--voice-index", type=int, default=0, help="0 best, 1 alternate voice")
    sr.add_argument("--max-speed", type=float, default=1.55, help="max time-stretch when a line runs long")
    sr.add_argument("--keep-sfx", type=float, default=0.0, help="mix original audio at this gain, e.g. 0.10")
    sr.add_argument("--bilingual", action="store_true", help="show source line under the translation")
    sr.add_argument("--no-burn", action="store_true", help="do not burn subtitles into picture")
    sr.add_argument("--crf", type=int, default=20)
    sr.add_argument("--script", default=None, help="use an existing script json instead of ASR")
    sr.add_argument("--work", default=None)
    sr.add_argument("--out", default=None)
    sr.add_argument("--force", action="store_true", help="redo transcription even if cached")
    sr.set_defaults(func=cmd_run, lang_value=None, src_value=None)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    # normalise the two spellings of source language
    if getattr(args, "src", None):
        args.src_value = args.src
    if getattr(args, "lang", None) and args.cmd == "run":
        args.lang_value = args.lang
    try:
        args.func(args)
    except KeyboardInterrupt:
        raise SystemExit("\ninterrupted")
    except RuntimeError as exc:
        raise SystemExit("error: %s" % exc)


if __name__ == "__main__":
    main()
