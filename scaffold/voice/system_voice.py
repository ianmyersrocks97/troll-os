"""Admit the exact, signed-image English and multilingual eSpeak NG installation.

Only the standalone process synthesizes speech. It has no desktop, credentials
or user configuration in its environment and receives plain text on stdin.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import wave

from .local_speech import SpeechUnavailable, _cancel_scope, _checkpoint

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_ROOT = Path("/")
_ARCH = "usr/lib/x86_64-linux-gnu"
_BIN = "usr/bin/espeak-ng"
_LINKS = {"libespeak-ng.so.1": "libespeak-ng.so.1.1.51",
          "libpcaudio.so.0": "libpcaudio.so.0.0.1", "libsonic.so.0": "libsonic.so.0.2.0"}
# Canonical paths and SHA-256s for every file, directory and SONAME link
# extracted from the five approved Debian packages, including empty directories.
_MANIFEST = "5f474b027a43d8961c1d8f996997418fe3e0a673327c9b54bf415b7c55bdd0b6"
_COUNTS = (517, 39, 24793347)
_MISSING = "The verified Debian speech voice is unavailable. Read the text instead."
_LANGUAGES = ("en-us", "en-gb", "fr", "de", "es", "it", "pt-br")


def _trusted(info, kind):
    if info.st_uid != 0 or info.st_mode & 0o022 or not kind(info.st_mode):
        raise SpeechUnavailable(_MISSING)
    return info


def _inventory():
    arch = _ROOT / _ARCH
    data = arch / "espeak-ng-data"
    _checkpoint()
    for folder in (_ROOT, _ROOT / "usr", _ROOT / "usr/bin", _ROOT / "usr/lib", arch, data):
        _trusted(folder.lstat(), stat.S_ISDIR)
    links = []
    for link, name in _LINKS.items():
        alias = arch / link
        info = alias.lstat()
        if info.st_uid != 0 or not stat.S_ISLNK(info.st_mode) or os.readlink(alias) != name:
            raise SpeechUnavailable(_MISSING)
        links.append((alias.relative_to(_ROOT).as_posix(), name))
    files = []
    directories = [data.relative_to(_ROOT).as_posix()]

    def add(name, info):
        _trusted(info, stat.S_ISREG)
        files.append((name, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))

    for name in (_BIN, *(_ARCH + "/" + target for target in _LINKS.values())):
        _checkpoint()
        add(name, (_ROOT / name).lstat())
    # Record each directory entry once, without following links. Keep the
    # whole-tree bounds and file identities used by the digest cache.
    pending = [directories[0]]
    while pending:
        _checkpoint()
        folder = pending.pop()
        with os.scandir(_ROOT / folder) as entries:
            for entry in entries:
                _checkpoint()
                name = folder + "/" + entry.name
                info = Path(entry.path).lstat()
                if stat.S_ISDIR(info.st_mode):
                    _trusted(info, stat.S_ISDIR)
                    directories.append(name)
                    pending.append(name)
                else:
                    add(name, info)
                if len(directories) > _COUNTS[1] or len(files) > _COUNTS[0]:
                    raise SpeechUnavailable(_MISSING)
    if (len(files), len(directories), sum(f[3] for f in files)) != _COUNTS:
        raise SpeechUnavailable(_MISSING)
    return tuple(sorted(files)), tuple(sorted(directories)), tuple(sorted(links))


@lru_cache(maxsize=1)
def _verified(signature):
    files, dirs, links = signature
    digests = {}
    for name, dev, ino, size, mtime, ctime in files:
        _checkpoint()
        with (_ROOT / name).open("rb") as source:
            info = os.fstat(source.fileno())
            if (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns) != (dev, ino, size, mtime, ctime):
                return False
            h = hashlib.sha256()
            for _ in range(0, size, 262144):
                _checkpoint()
                h.update(source.read(262144))
            digests[name] = h.hexdigest()
    doc = json.dumps({"files": digests, "dirs": dirs, "links": dict(links)},
                     sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(doc).hexdigest() == _MANIFEST


def available():
    if sys.platform != "linux":
        return False
    try:
        _checkpoint()
        if not os.access(_ROOT / _BIN, os.X_OK):
            return False
        result = _verified(_inventory())
        _checkpoint()
        return result
    except InterruptedError:
        raise
    except (OSError, SpeechUnavailable):
        return False


def _native_pcm(text, *, language="en-us", wpm=150, cancelled=None):
    """Return verified stock eSpeak audio at the native 22,050 Hz rate."""
    from scaffold.capabilities.process_lease import captured
    if (not isinstance(text, str) or not text.strip() or len(text) > 1200
            or any(word in text for word in ("<", ">", "[[", "]]", "\x00"))):
        raise ValueError("Use up to 1,200 characters of plain spoken text.")
    if language not in _LANGUAGES or type(wpm) is not int or not 95 <= wpm <= 235:
        raise ValueError("Choose a supported offline language and speaking speed.")
    with _cancel_scope(cancelled):
        if not available():
            raise SpeechUnavailable(_MISSING)
        command = [str(_ROOT / _BIN), "--path=" + str(_ROOT / _ARCH), "-v", language,
                   "-s", str(wpm), "--stdout", "--stdin"]
        try:
            result = captured(command, None, {"LANG": "C.UTF-8", "HOME": "/nonexistent"}, 30,
                              data=text.encode("utf-8"), check=_checkpoint, max_mib=256, max_processes=2)
            if result.returncode or type(result.stdout) is not bytes or not 44 < len(result.stdout) <= 12 << 20:
                raise SpeechUnavailable("The system voice could not render this passage.")
            riff, size, fmt, header, encoding, channels, rate, speed, align, depth, data, length = struct.unpack(
                "<4sI8sIHHIIHH4sI", result.stdout[:44])
            if ((riff, fmt, header, encoding, channels, rate, speed, align, depth, data)
                    != (b"RIFF", b"WAVEfmt ", 16, 1, 1, 22050, 44100, 2, 16, b"data")
                    or size != length + 36 or length not in (len(result.stdout) - 44, 0x7FFFF000)):
                raise SpeechUnavailable("Unexpected system voice header.")
            with wave.open(io.BytesIO(result.stdout), "rb") as stream:
                if stream.getparams()[:3] != (1, 2, 22_050) or stream.getcomptype() != "NONE":
                    raise SpeechUnavailable("Unexpected system voice format.")
                pcm = stream.readframes(22_050 * 120 + 1)
        except InterruptedError:
            raise
        except (OSError, subprocess.TimeoutExpired, EOFError, wave.Error):
            raise SpeechUnavailable("The system voice did not return usable speech.") from None
        if (len(pcm) < 220 or len(pcm) != len(result.stdout) - 44 or len(pcm) % 2
                or len(pcm) > 2 * 22_050 * 120 or not any(pcm)):
            raise SpeechUnavailable("The system voice returned empty or overlong speech.")
        return pcm


def espeak_pcm(text, *, language="en-us", wpm=150, cancelled=None):
    """Return mono 16 kHz signed little-endian PCM in memory or decline."""
    with _cancel_scope(cancelled):
        pcm = _native_pcm(text, language=language, wpm=wpm, cancelled=cancelled)
        import numpy as np
        samples = np.frombuffer(pcm, dtype="<i2")
        at = np.arange(round(len(samples) * 16_000 / 22_050)) * (22_050 / 16_000)
        return np.interp(at, np.arange(len(samples)), samples).round().astype("<i2").tobytes()
