"""Focus 17 Lane 2: first-party glyph avatar, lip-sync timeline from text.

Deterministic, no model, no I/O, no face input (HIVE-298: nothing here infers emotion, mood or identity).
The drawing lives in the browser (glyph-avatar.mjs); the server keeps no avatar state.
"""
from __future__ import annotations

import math
import unicodedata
from typing import Any

CAPABILITIES = ("HIVE-284", "HIVE-288")   # 2D speaking avatar; lip-sync from text (partial). Not HIVE-285/298.
HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"
VOWELS = ("a", "i", "u", "e", "o", "n")    # "n" = lips closed / rest
MAX_LIPSYNC_CHARS = 2000

_DIRECT = {"a": "a", "e": "e", "i": "i", "y": "i", "o": "o", "u": "u", "w": "u", "m": "n", "b": "n", "p": "n"}
_ASCII_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyz")


def lipsync_timeline(text: str, *, rate_cps: float = 14.0) -> dict[str, Any]:
    if not isinstance(text, str) or not 1 <= len(text) <= MAX_LIPSYNC_CHARS:
        raise ValueError("text must be 1..2000 characters")
    if (isinstance(rate_cps, bool) or not isinstance(rate_cps, (int, float))
            or not math.isfinite(rate_cps) or not 4 <= rate_cps <= 30):
        raise ValueError("rate_cps must be a number from 4 to 30")
    s = unicodedata.normalize("NFKC", text).casefold()
    runs: list[list[Any]] = []  # [first_index, end_index, vowel]
    prev = "n"
    for k, ch in enumerate(s):
        if ch in _DIRECT:
            v = _DIRECT[ch]
        elif ch in _ASCII_LETTERS:
            v = prev  # other consonants keep the mouth where it was
        else:
            v = "n"
        prev = v
        if runs and runs[-1][2] == v:
            runs[-1][1] = k + 1
        else:
            runs.append([k, k + 1, v])
    return {
        "ok": True,
        "frames": [{"t0": round(a / rate_cps, 4), "t1": round(b / rate_cps, 4), "vowel": v} for a, b, v in runs],
        "duration_s": round(len(s) / rate_cps, 4),
        "vowels": list(VOWELS),
        "model_calls": 0,
        "face_inference": False,
    }


def avatar_status() -> dict[str, Any]:
    return {
        "ok": True,
        "tool": "f17_avatar",
        "engine": {
            "name": "hexgenie-glyph",
            "kind": "canvas2d_procedural",
            "license": "first-party",
            "face_tracking_included": False,
            "bundled_character": "glyph",
            "webgl_required": False,
        },
        "lipsync_ready": True,
        "vowels": list(VOWELS),
        "face_inference": False,
        "max_lipsync_chars": MAX_LIPSYNC_CHARS,
        "paid_usd": 0.0,
        "handsfree_level": HANDSFREE_LEVEL,
        "data_class_max": DATA_CLASS_MAX,
    }
