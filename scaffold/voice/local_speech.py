"""Offline dictation using an installed OS recognizer. No downloads, loose weights or microphone.

The native kiosk owns PipeWire capture. The browser supplies a separate recording.
Both paths receive an editable, untrusted text draft. No transcript invokes a tool.
"""
from __future__ import annotations

import functools
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import threading
import time
import wave

from . import private_dictation

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_SECONDS = 30
RATE = 16000
_WIN = "windows-speech-en-us"
_LINUX = "debian-pocketsphinx-en-us"
_WHISPER = "whisper-base.en"
_WORKER = Path(__file__).with_name("windows_recognize.ps1")
_POWERSHELL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
_ROOT = Path("/")
_OWNER_UID = 0
_BASE = "usr/share/pocketsphinx/model/en-us"
_MODEL = _ROOT / _BASE
# decisions/OWNER_2026-12-26_debian_speech.md. This one signed package
# is admitted only in the private proof image with its matching receipt.
_LOCK = b"ec04184e932c305138d83e20acff0373ae639ca8df5ae4a309e30d5f9426dc1b\n"
_MANIFEST = "957234503dbdaa7c55375ada6546ee425996f9c017b08b6ce4b9f9dbb2d7a850"
_FILES = (11, 37853278, 27114385)
_PACK = "pocketsphinx-en-us"
_VERSION = "0.8+5prealpha+1-15"
_ARCHIVE = Path("/var/cache/apt/archives") / f"{_PACK}_{_VERSION}_all.deb"
_SIZE = 24303768
_SHA = "6bf9ef84f7dd96f497ff29a725e2a15500e9b8f73869f6854293aab7310ee28c"
_BUSY = threading.BoundedSemaphore(1)
_CANCEL = ContextVar("speech_stop", default=None)


class SpeechUnavailable(RuntimeError):
    """A fixed explanation safe to return without exposing audio or subprocess output."""


def _checkpoint():
    from scaffold.capabilities.execution import cancelled
    check = _CANCEL.get()
    if cancelled() or (check is not None and check()):
        raise InterruptedError("Stopped. No transcript was returned.")


@contextmanager
def _cancel_scope(check):
    # Preserve the enclosing request through cached, argument-free readiness
    # probes without retaining a session or callback in an lru_cache key.
    ticket = _CANCEL.set(check) if check is not None else None
    try:
        _checkpoint()
        yield
        _checkpoint()
    finally:
        if ticket is not None:
            _CANCEL.reset(ticket)


def _run(args, data=b"", timeout=10, *, cancelled=None):
    """Bounded system recognizer. Keep stdin in memory and reap the whole request on STOP."""
    from scaffold.capabilities.process_lease import captured
    try:
        with _cancel_scope(cancelled):
            env = None if os.name == "nt" else {"LANG": "C", "HOME": "/nonexistent", "PATH": "/usr/bin:/bin",
                                                 "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
            result = captured(args, None, env, timeout, data=data or None, check=_checkpoint,
                              max_mib=1536, max_processes=8)
    except InterruptedError:
        raise
    except (OSError, subprocess.TimeoutExpired):
        raise SpeechUnavailable("The system speech recognizer did not respond.") from None
    if result.returncode:
        raise SpeechUnavailable("The system speech recognizer is unavailable.")
    return result.stdout


def _windows(*args):
    return [str(_POWERSHELL), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(_WORKER), *args]


def _owned(path, kind):
    info = path.lstat()
    if info.st_uid != _OWNER_UID or info.st_mode & 0o022 or not kind(info.st_mode):
        raise SpeechUnavailable("The speech pack cannot be verified.")
    return info


def _inventory():
    """Stat every file and bound the entire walk before reading recognizer bytes."""
    receipt = _ROOT / "usr/share/hexgenie/local-tools.lock"
    for folder in (_ROOT, _ROOT / "usr", _ROOT / "usr/share", receipt.parent,
                   _MODEL.parent.parent, _MODEL.parent, _MODEL, _MODEL / "en-us"):
        _checkpoint()
        _owned(folder, stat.S_ISDIR)
    meta = _owned(receipt, stat.S_ISREG)
    if meta.st_size != len(_LOCK) or receipt.read_bytes() != _LOCK or _MODEL != _ROOT / _BASE:
        raise SpeechUnavailable("The private Debian speech image could not be verified.")
    expected, total, largest = _FILES
    files, seen, size = [], 0, 0
    for folder in (_MODEL, _MODEL / "en-us"):
        with os.scandir(folder) as directory:
            for entry in directory:
                _checkpoint()
                seen += 1
                if seen > expected + 1:
                    return None
                path = Path(entry.path)
                if path == _MODEL / "en-us":
                    continue
                st = _owned(path, stat.S_ISREG)
                size += st.st_size
                if st.st_nlink != 1 or not 0 < st.st_size <= largest or size > total:
                    return None
                files.append((path.relative_to(_MODEL).as_posix(), st.st_dev, st.st_ino, st.st_size,
                              st.st_mtime_ns, st.st_ctime_ns))
    if (len(files), seen, size) != (expected, expected + 1, total):
        return None
    archive = ()
    if os.path.lexists(_ARCHIVE):
        for folder in _ARCHIVE.parents:
            _owned(folder, stat.S_ISDIR)
        st = _owned(_ARCHIVE, stat.S_ISREG)
        if st.st_size != _SIZE:
            return None
        archive = (("", st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns),)
    return archive + tuple(sorted(files))


@functools.lru_cache(maxsize=1)
def _verified_files(signature):
    """Match every recognizer input against the exact signed-index archive, without extracting to disk."""
    raw = _ARCHIVE.read_bytes()
    if len(raw) != _SIZE or hashlib.sha256(raw).hexdigest() != _SHA:
        return False
    tar = _run(["/usr/bin/dpkg-deb", "--fsys-tarfile", "-"], raw, timeout=15)
    prefix = "usr/share/pocketsphinx/model/en-us/"
    expected = {name for name, *_ in signature if name}
    with tarfile.open(fileobj=io.BytesIO(tar), mode="r:") as tree:
        for member in tree:
            _checkpoint()
            name = member.name.removeprefix("./")
            if not name.startswith(prefix) or member.isdir():
                continue
            rel = name[len(prefix):]
            if not member.isfile() or rel not in expected:
                return False
            if tree.extractfile(member).read() != (_MODEL / rel).read_bytes():
                return False
            expected.remove(rel)
    return not expected


def _package_identity():
    row = _run(["/usr/bin/dpkg-query", "-W", "-f=${Status} ${Version}", _PACK]).decode("ascii")
    return row == f"install ok installed {_VERSION}" and not _run(["/usr/bin/dpkg", "--verify", _PACK]).strip()


@functools.lru_cache(maxsize=1)
def _verified_install(signature):
    # The package manager can discard its .deb cache. The pinned digest covers
    # the installed paths and bytes independently of that optional archive.
    files = {}
    for name, dev, ino, size, mtime, ctime in signature:
        if not name:
            if not _verified_files(signature):
                return False
            continue
        _checkpoint()
        digest = hashlib.sha256()
        with (_MODEL / name).open("rb") as data:
            info = os.fstat(data.fileno())
            if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (dev, ino, size, mtime, ctime):
                return False
            remaining = size
            while remaining:
                _checkpoint()
                chunk = data.read(min(1 << 20, remaining))
                if not chunk:
                    return False
                remaining -= len(chunk)
                digest.update(chunk)
            if data.read(1):
                return False
        files[_BASE + "/" + name] = digest.hexdigest()
    manifest = {"files": files, "dirs": [_BASE + "/en-us"], "links": {}}
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != _MANIFEST or not _package_identity():
        return False
    filters = _run(["/usr/bin/ffmpeg", "-hide_banner", "-filters"])
    return any(line.split()[1:2] == [b"asr"] for line in filters.splitlines())


def _linux_installed():
    try:
        signature = _inventory()
        return bool(signature and _verified_install(signature))
    except InterruptedError:
        raise
    except (OSError, SpeechUnavailable, UnicodeError, tarfile.TarError):
        return False


@functools.lru_cache(maxsize=1)
def _windows_ready():
    return _WORKER.is_file() and _POWERSHELL.is_file() and _run(_windows("-Check")).strip() == b"ready"


def _probe():
    if os.name == "nt":
        if _windows_ready():
            return _WIN, None
        return None, "The installed Windows en-US speech recognizer is unavailable."
    if sys.platform == "linux":
        # The owner decoder verifies its own immutable files in the child.
        # A cold dpkg/FFmpeg probe for Guided must not take Dictate offline.
        if private_dictation.present():
            return private_dictation.ENGINE, None
        if _linux_installed():
            return _LINUX, None
        return None, "The verified Debian English speech pack is unavailable. Type your request instead."
    return None, "No supported local speech recognizer was found."


def readiness(*, cancelled=None) -> dict:
    """Backend availability only. Never open an audio device during a health check."""
    with _cancel_scope(cancelled):
        try:
            engine, reason = _probe()
        except InterruptedError:
            raise
        except (SpeechUnavailable, OSError, UnicodeError, tarfile.TarError) as exc:
            engine, reason = None, str(exc) if isinstance(exc, SpeechUnavailable) else "The speech pack cannot be verified."
        status = {"ready": engine is not None, "engine": engine, "reason": reason}
        if engine in (_LINUX, private_dictation.ENGINE):
            from . import creator_guide
            status["creator_guide"] = creator_guide.installed()
        if sys.platform == "linux":
            # Free dictation only. Guided keeps its own small PocketSphinx vocabulary.
            from . import whisper_local
            problem = whisper_local.problem()
            if problem is None:
                status.update(ready=True, engine=_WHISPER, reason=None)
            elif problem:
                status["listener_note"] = problem
        return status


def _pcm(audio: bytes, sample_rate: int) -> bytes:
    import numpy as np
    if type(audio) is not bytes or not audio or len(audio) > 4 * 48000 * MAX_SECONDS + 65536:
        raise ValueError("Provide up to 30 seconds of PCM16 audio.")
    channels = 1
    if audio.startswith(b"RIFF"):
        try:
            with wave.open(io.BytesIO(audio), "rb") as wav:
                channels, width, sample_rate, count = wav.getparams()[:4]
                if width != 2 or channels not in (1, 2) or wav.getcomptype() != "NONE":
                    raise ValueError("Provide a PCM16 mono or stereo WAV.")
                audio = wav.readframes(count)
                if len(audio) != count * width * channels:
                    raise ValueError("The recording is truncated.")
        except (wave.Error, EOFError):
            raise ValueError("The WAV recording cannot be decoded.") from None
    if (type(sample_rate) is not int or not 8000 <= sample_rate <= 48000 or len(audio) % (2 * channels)
            or not 0 < len(audio) <= 2 * channels * sample_rate * MAX_SECONDS):
        raise ValueError("Provide up to 30 seconds of PCM16 audio at 8–48 kHz.")
    data = np.frombuffer(audio, dtype="<i2")
    if channels == 2:
        data = data.reshape(-1, 2).mean(axis=1)
    if sample_rate != RATE:
        data = np.interp(np.arange(round(len(data) * RATE / sample_rate)) * sample_rate / RATE,
                         np.arange(len(data)), data)
    return data.astype("<i2", copy=False).tobytes()


def _windows_result(pcm: bytes, *args: str) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(pcm)
    return _run(_windows(*args), buf.getvalue(), timeout=40).decode("utf-8-sig").strip()


def _windows_draft(pcm: bytes) -> tuple[str, bool]:
    try:
        draft = json.loads(_windows_result(pcm, "-RequestDraft"))
    except (ValueError, RecursionError):
        draft = None
    if (not isinstance(draft, dict) or set(draft) != {"text", "review"}
            or not isinstance(draft["text"], str) or type(draft["review"]) is not bool):
        raise SpeechUnavailable("The offline recognizer could not return a draft.")
    return draft["text"], draft["review"]


def _dictate(engine: str, pcm: bytes, *, desktop_draft=False) -> str:
    if engine == _WIN:
        return _windows_result(pcm)
    if engine == private_dictation.ENGINE:
        args = ["/usr/bin/python3", "-IB", "-m", "scaffold.voice.private_dictation"]
        if desktop_draft:
            args.append("--desktop-draft")
        return _run(args, pcm, timeout=private_dictation.TIMEOUT).decode("utf-8").strip()
    if engine != _LINUX:
        raise SpeechUnavailable("No local speech recognizer is available.")
    # FFmpeg's built-in offline PocketSphinx filter emits text at the end of an utterance.
    graph = (f"asr=hmm={_MODEL}/en-us:dict={_MODEL}/cmudict-en-us.dict:lm={_MODEL}/en-us.lm.bin,"
             r"ametadata=mode=print:key=lavfi.asr.text:file='pipe\:1'")
    lines = _run(["/usr/bin/ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-threads", "1",
                  "-filter_threads", "1", "-protocol_whitelist", "pipe",
                  "-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "pipe:0", "-af", graph,
                  "-f", "null", "-"], pcm + bytes(2 * RATE), timeout=40).decode("utf-8").splitlines()
    return " ".join(s.split("=", 1)[1] for s in lines if s.startswith("lavfi.asr.text="))


def transcribe_bytes(audio: bytes, sample_rate: int = RATE, *, cancelled=None, guided=False, request_draft=False, desktop_commands=False) -> dict:
    """One bounded CPU job. No fallback to a remote service or unadmitted user cache."""
    with _cancel_scope(cancelled):
        if desktop_commands is True and sys.platform == "linux":
            guided = "desktop"
        return _transcribe(audio, sample_rate, guided, request_draft)


def _stock_loopback(pcm, command, desktop):
    """Confirm only digital stock speech. Never use a caller's reference text.

    Dither fills the synthetic voice's spectral gaps for a second decode.
    Its score cannot authorize a transcript. Require the decoded words to
    reproduce every original PCM sample through an installed stock renderer.
    """
    import numpy as np
    from . import creator_guide, system_voice
    samples = np.frombuffer(pcm, dtype="<i2")
    noise = np.random.default_rng(0).normal(0, 32, len(samples))
    retry = np.clip(np.rint(samples + noise), -32768, 32767).astype("<i2").tobytes()
    packet = _run(command, retry, timeout=15)
    words, _, _ = creator_guide._candidate(packet, desktop=desktop)
    if system_voice.espeak_pcm(words) == pcm:
        return words
    # Media imports also use 145 wpm and FFmpeg's band-limited 16 kHz conversion.
    native = system_voice._native_pcm(words, wpm=145)
    rendered = _run(["/usr/bin/ffmpeg", "-nostdin", "-v", "error", "-threads", "1",
                     "-filter_threads", "1", "-protocol_whitelist", "pipe", "-f", "s16le",
                     "-ar", "22050", "-ac", "1", "-i", "pipe:0", "-ar", "16000", "-ac", "1",
                     "-f", "s16le", "pipe:1"], native, timeout=10)
    if rendered == pcm:
        return words
    raise ValueError("The audio did not match the stock voice.")


def _guided(pcm, *, desktop=False, allow_loopback=True):
    from . import creator_guide
    if len(pcm) > 15 * RATE * 2:
        raise ValueError("Use up to 15 seconds for a guided draft.")
    worker = Path(__file__).with_name("creator_guide.py")
    command = ["/usr/bin/python3.13", "-ISB", str(worker)]
    if desktop:
        command.append("desktop")
    packet = _run(command, pcm, timeout=15)
    try:
        return creator_guide.suggestion(packet, desktop=desktop), False
    except ValueError:
        if allow_loopback and pcm.endswith(bytes(1600)) and any(pcm):
            try:
                return _stock_loopback(pcm, command, desktop), True
            except (ValueError, SpeechUnavailable):
                pass
        raise


def _draft_alternative(pcm, raw):
    """Offer a separate constrained reading only for closely related short drafts."""
    from difflib import SequenceMatcher
    import re
    from scaffold.capabilities.media_language import _WORD
    words = raw.casefold().split()
    if (len(pcm) > 15 * RATE * 2 or not 5 <= len(words) <= 30
            or set(words).intersection(("no", "not", "never", "stop", "cancel", "don't", "without", "then",
                                        "but", "or", "delete", "send", "approve", "read", "say"))):
        return None
    try:
        guess, _ = _guided(pcm, allow_loopback=False)
    except (ValueError, SpeechUnavailable):
        return None
    proposed = guess.split()
    # A constrained vocabulary must never overwrite a recognized setting.
    # Compare entire sequences so a change from "twenty" to "twenty one" also fails.
    numbers = re.compile(rf"\b(?:\d+|{_WORD})\b")
    colors = re.compile(r"\b(?:blue|gold|yellow|red|white|purple|green|pink|orange|black|coral|"
                        r"lavender|crimson|violet|teal|silver|grey|gray|brown|cyan|magenta)\b")
    for pattern in (numbers, colors):
        heard = pattern.findall(raw.casefold())
        if heard and heard != pattern.findall(guess):
            return None
    if (words != proposed and words[:3] == proposed[:3] and abs(len(words) - len(proposed)) <= 1
            and words.count("and") == proposed.count("and")
            and SequenceMatcher(None, words, proposed).ratio() >= .70):
        return guess
    return None


def _transcribe(audio, sample_rate, guided, request_draft):
    if not _BUSY.acquire(blocking=False):
        raise SpeechUnavailable("The local speech recognizer is busy. Try again shortly.")
    try:
        started = time.monotonic()
        pcm = _pcm(audio, sample_rate)
        backend = readiness()
        if not backend["ready"]:
            raise SpeechUnavailable(backend["reason"])
        _checkpoint()
        review = False
        extra = {}
        engine = backend["engine"]
        if guided:
            if (backend["engine"] not in (_LINUX, _WHISPER, private_dictation.ENGINE)
                    or backend.get("creator_guide") is not True):
                raise SpeechUnavailable("Guided speech is unavailable. Try Dictate or type your request.")
            # The probe skips PocketSphinx when the owner pack is here, so Guided checks it itself.
            if (backend["engine"] == private_dictation.ENGINE or private_dictation.present()) and not _linux_installed():
                raise SpeechUnavailable("The Guided speech pack could not be verified. Try Dictate.")
            engine = _LINUX
            text, loopback = _guided(pcm, desktop=guided == "desktop")
            review = True
            if loopback:
                extra["stock_loopback"] = True
        elif request_draft and backend["engine"] == _WIN:
            # Only the editable TEE request uses creator hints. Preserve ordinary
            # transcription for files, voice commands, and Arena.
            text, review = _windows_draft(pcm)
        else:
            text = None
            if engine == _WHISPER:
                from . import whisper_local
                try:
                    text = whisper_local.listen(pcm, _run)
                except SpeechUnavailable:  # it failed. A ValueError is an answer: there were no clear words.
                    if "creator_guide" not in backend:
                        raise  # no other listener is here either
                    engine = private_dictation.ENGINE if private_dictation.present() else _LINUX
                    extra["listener_note"] = "Whisper stopped working on this recording."
            elif "listener_note" in backend:
                extra["listener_note"] = backend["listener_note"]
            if text is None:
                text = (_dictate(engine, pcm, desktop_draft=request_draft) if engine == private_dictation.ENGINE
                        else _dictate(engine, pcm))
            if engine == private_dictation.ENGINE or request_draft and engine == _WHISPER:
                review = True
            if request_draft and engine == _LINUX:
                review = True
                if backend.get("creator_guide") is True:
                    alternative = _draft_alternative(pcm, text)
                    if alternative:
                        extra["suggested_text"] = alternative
        text = " ".join(text.split())
        if not text or len(text) > 4096:
            raise ValueError("I couldn't hear a clear request. Try again or type it.")
        return {"text": text, "engine": engine, "offline": True, "persisted_audio": False, **extra,
                **({"guide": "desktop" if guided == "desktop" else "creator"} if guided else {}),
                **({"review_before_plan": True} if review else {}),
                "duration_s": round(len(pcm) / (2 * RATE), 3),
                "elapsed_ms": round((time.monotonic() - started) * 1000, 1)}
    finally:
        _BUSY.release()
