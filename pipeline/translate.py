"""Text translation backends. Default order: llm -> mymemory -> google."""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import quote

import requests

LANG_NAMES = {
    "en": "English",
    "es": "Spanish",
    "ar": "Arabic",
    "ja": "Japanese",
    "ko": "Korean",
    "pt": "Portuguese",
    "ru": "Russian",
    "fr": "French",
    "de": "German",
    "th": "Thai",
    "vi": "Vietnamese",
    "id": "Indonesian",
    "zh": "Chinese",
}

MYMEMORY_PAIR = {
    "zh": "zh-CN",
    "en": "en",
    "es": "es-ES",
    "ar": "ar-SA",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "pt": "pt-BR",
    "ru": "ru-RU",
    "fr": "fr-FR",
    "de": "de-DE",
    "th": "th-TH",
    "vi": "vi-VN",
    "id": "id-ID",
}

SYSTEM_PROMPT = (
    "You are a subtitle translator for short drama dubbing. "
    "Translate each numbered line into {tgt}. Rules: keep the SAME number of lines and the SAME order; "
    "output only a JSON array of strings, no numbering, no notes; "
    "use natural spoken language that an actor would say out loud; "
    "keep each line roughly as long as the source so dubbing still fits the shot; "
    "never merge or split lines; drop no content that carries plot."
)


def translate_lines(lines, src: str, tgt: str, backend: str = "auto", verbose: bool = True):
    src = _norm(src)
    tgt = _norm(tgt)
    if src == tgt:
        return list(lines)

    order = [backend] if backend != "auto" else ["llm", "mymemory", "google"]
    last_err = None
    for name in order:
        try:
            if name == "llm":
                if not _llm_ready():
                    if backend == "llm":
                        raise RuntimeError("set DUB_LLM_KEY / DUB_LLM_BASE / DUB_LLM_MODEL first")
                    continue
                out = _llm_translate(lines, src, tgt)
            elif name == "mymemory":
                out = _mymemory_translate(lines, src, tgt)
            elif name == "google":
                out = _google_translate(lines, src, tgt)
            else:
                raise ValueError("unknown translator: %s" % name)
            if len(out) == len(lines) and all(isinstance(x, str) for x in out):
                if verbose:
                    print("  translated with %s -> %s (%d lines)" % (name, tgt, len(out)))
                return out
            raise RuntimeError("line count mismatch from %s" % name)
        except Exception as exc:
            last_err = exc
            if verbose:
                print("  translator %s failed: %s" % (name, exc))
            continue
    raise RuntimeError("all translators failed for %s: %s" % (tgt, last_err))


def _norm(code: str) -> str:
    code = (code or "").strip().lower()
    alias = {"zh-cn": "zh", "zh-tw": "zh", "cn": "zh", "eng": "en", "spa": "es", "ara": "ar", "jpn": "ja"}
    return alias.get(code, code)


def _llm_ready() -> bool:
    return bool(os.environ.get("DUB_LLM_KEY") and os.environ.get("DUB_LLM_BASE"))


def _llm_translate(lines, src, tgt):
    base = os.environ["DUB_LLM_BASE"].rstrip("/")
    key = os.environ["DUB_LLM_KEY"]
    model = os.environ.get("DUB_LLM_MODEL", "doubao-seed-1-6")
    numbered = "\n".join("%d. %s" % (i + 1, t) for i, t in enumerate(lines))
    body = {
        "model": model,
        "temperature": 0.3,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT.format(tgt=LANG_NAMES.get(tgt, tgt))},
            {"role": "user", "content": numbered},
        ],
    }
    r = requests.post(
        base + "/chat/completions",
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        json=body,
        timeout=180,
    )
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    data = _parse_json_array(content)
    if len(data) != len(lines):
        raise RuntimeError("llm returned %d lines, expected %d" % (len(data), len(lines)))
    return [str(x).strip() for x in data]


def _parse_json_array(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\[.*\]", text, flags=re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def _mymemory_translate(lines, src, tgt):
    pair = "%s|%s" % (MYMEMORY_PAIR.get(src, src), MYMEMORY_PAIR.get(tgt, tgt))
    out = []
    for line in lines:
        out.append(_mymemory_one(line, pair))
        time.sleep(0.25)
    return out


def _mymemory_one(text: str, pair: str) -> str:
    if len(text) > 480:
        text = text[:480]
    url = "https://api.mymemory.translated.net/get?q=%s&langpair=%s" % (quote(text), quote(pair))
    email = os.environ.get("DUB_MM_EMAIL")
    if email:
        url += "&de=" + quote(email)
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=30)
            data = r.json()
            translated = (data.get("responseData") or {}).get("translatedText")
            if translated and "MYMEMORY WARNING" not in translated.upper():
                return _clean(translated)
        except Exception:
            pass
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("mymemory failed on line: %s" % text[:40])


def _google_translate(lines, src, tgt):
    out = []
    for line in lines:
        url = (
            "https://translate.googleapis.com/translate_a/single?client=gtx&sl=%s&tl=%s&dt=t&q=%s"
            % (src, tgt, quote(line))
        )
        r = requests.get(url, timeout=25)
        r.raise_for_status()
        payload = r.json()
        out.append(_clean("".join(part[0] for part in payload[0] if part and part[0])))
        time.sleep(0.15)
    return out


def _clean(text: str) -> str:
    text = text.replace("\n", " ").strip()
    text = text.replace(" ,", ",").replace(" .", ".")
    return text
