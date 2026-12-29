"""Whisper on this PC's own processor, for free dictation.

Only the private Debian image has it. The small program and the one approved model are checked against their pins before use.
The recording goes in through memory, the words come back, and the program ends. No server, network, file or graphics card.
Whisper can make up words when nobody speaks, so silence never reaches it and what it returns is judged before anyone sees it.
"""
from __future__ import annotations

import functools
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import zlib

ENGINE = "whisper-base.en"
_PROGRAM = "usr/libexec/hexgenie/troll-listen"
_MODEL = "usr/share/hexgenie/models/whisper-base.en/ggml-base.en.bin"
# The same numbers as "whisper_linux" in pins.yaml; test_whisper_local.py compares them.
FILES = {
    _PROGRAM: (2666408, "a6ad91d0d7aadcf8f9ec24b1e3abb495085ebb98cd083d67ff00c28010529f29"),
    _MODEL: (147964211, "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002"),
}
_ROOT = Path("/")
_OWNER_UID = 0
_CPUINFO = Path("/proc/cpuinfo")
_NEEDS = frozenset(("avx2", "fma", "f16c", "bmi2"))  # the program is built for x86-64-v3
TIMEOUT = 20
NOTHING = "I didn't hear any words. Check the microphone and try again, or type it."
UNSURE = "I couldn't make out clear words. Try again a little closer to the microphone, or type it."


def _signature():
    """Who owns each file and exactly which file it is. A changed file gets a new signature, so it is read again."""
    rows = []
    for name, (size, _) in FILES.items():
        path = _ROOT / name
        for folder in path.parents:
            info = folder.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != _OWNER_UID or info.st_mode & 0o022:
                return None
            if folder == _ROOT:
                break
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != _OWNER_UID or info.st_mode & 0o022
                or info.st_nlink != 1 or info.st_size != size):
            return None
        rows.append((name, info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns))
    return tuple(rows)


@functools.lru_cache(maxsize=1)
def _intact(signature):
    from .local_speech import _checkpoint
    for name, *_ in signature:
        digest = hashlib.sha256()
        with (_ROOT / name).open("rb") as stream:
            while chunk := stream.read(1 << 20):
                _checkpoint()
                digest.update(chunk)
        if digest.hexdigest() != FILES[name][1]:
            return False
    return True


@functools.lru_cache(maxsize=1)
def _processor():
    flags = re.search(r"^flags\s*:(.*)$", _CPUINFO.read_text(), re.M)
    return bool(flags) and _NEEDS <= set(flags[1].split())


def problem():
    """None when Whisper can listen, "" when this system never had it, else why not in plain words."""
    try:
        if not any(os.path.lexists(_ROOT / name) for name in FILES):
            return ""
        signature = _signature()
        if signature is None or not _intact(signature):
            return "Whisper's files are damaged or were changed, so I did not use them."
        return None if _processor() else "This PC's processor is too old for Whisper."
    except InterruptedError:
        raise
    except OSError:
        return "Whisper's files are missing or cannot be read."


def speech_in(pcm: bytes) -> bool:
    """Is anyone speaking? Silence, hiss and hum stay out: Whisper would turn them into words.

    Speech rises and falls between syllables. A fan, hum or hiss stays level. Measured on 28 December: the loudest frames were at
    least 5 times the quietest in synthetic speech 10 dB above noise, and at most 1.9 times in steady noise. The wake word's
    detector (wakeword.py) was tried first and missed 5 of those 48 noisy sentences.
    """
    import numpy as np
    frame = 320  # 20 ms
    samples = np.frombuffer(pcm, dtype="<i2")
    if len(samples) < 10 * frame:
        return False
    level = np.sqrt((samples[:len(samples) // frame * frame].reshape(-1, frame).astype(float) ** 2).mean(axis=1)) + 1
    loud, still = np.percentile(level, (90, 10))
    return bool(loud >= 40 and loud >= 2 * still)


SURE = -1.0  # right sentences went down to -0.90 on 28 December; steady noise that got this far was below -1.1
_TAGS = re.compile(r"\[[^\]]*\]|\([^)]*\)|[♪♫*]+")
# What Whisper says about recordings without speech. It learned them from video subtitles.
_GHOSTS = re.compile(r"(?:you|bye(?: bye)?|(?:okay |so )?thank you(?: (?:so|very) much)?(?: for watching)?|thanks(?: for watching)?|"
                     r"(?:please )?(?:like and )?subscribe.*|.*subtitles by.*|.*amara org.*|the end)")


# No dictionary has Trollie's name. Only as the first word, called out to, never inside a sentence.
_NAME = re.compile(r"^((?:hey|yo),? )?(?:troll?(?:e?y|i|ie)|troll-?e),", re.I)


def judge(facts: dict, raw: str, seconds: float) -> str:
    """The words, or ValueError. Never repair or guess: a wrong draft costs more than a second try."""
    text = " ".join(_TAGS.sub(" ", raw).split())
    plain = " ".join(re.sub(r"[^a-z0-9' ]", " ", text.casefold()).split())
    words = plain.split()
    if not words or _GHOSTS.fullmatch(plain):
        raise ValueError(NOTHING)
    packed = plain.encode()
    if (facts["logprob"] < SURE or facts["tokens"] >= 200 or len(words) > 6 * seconds + 3
            or len(packed) > 60 and len(packed) > 2.4 * len(zlib.compress(packed))):  # the same words again and again
        raise ValueError(UNSURE)
    return _NAME.sub(lambda m: (m[1] or "") + "Trollie,", text)


def listen(pcm: bytes, run) -> str:
    """run is local_speech._run: memory only, time and size limits, and STOP ends the program."""
    from .local_speech import SpeechUnavailable
    if not speech_in(pcm):
        raise ValueError(NOTHING)
    threads = str(max(1, min(4, os.cpu_count() or 1)))
    out = run([str(_ROOT / _PROGRAM), str(_ROOT / _MODEL), threads], pcm, timeout=TIMEOUT)
    try:
        head, text = out.decode("utf-8").split("\n", 1)
        facts = json.loads(head)
        if (type(facts) is not dict or set(facts) != {"no_speech", "logprob", "tokens"} or len(text) > 8192
                or type(facts["tokens"]) is not int or not isinstance(facts["logprob"], (int, float))):
            raise ValueError
    except (ValueError, RecursionError):
        raise SpeechUnavailable("Whisper did not answer properly.") from None
    return judge(facts, text, len(pcm) / 32000)
