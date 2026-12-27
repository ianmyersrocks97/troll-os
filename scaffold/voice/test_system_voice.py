"""Admission and PCM edge cases without an installed voice, microphone or audio device."""
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import struct
from types import SimpleNamespace
import wave

import pytest

from scaffold.voice import system_voice as voice
from scaffold.voice.local_speech import SpeechUnavailable, _cancel_scope


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@pytest.fixture
def system(tmp_path, monkeypatch):
    root = tmp_path / "image"
    arch = root / voice._ARCH
    data = arch / "espeak-ng-data"
    empty = data / "voices"
    empty.mkdir(parents=True)
    binary = root / voice._BIN
    binary.parent.mkdir()
    files = [binary, *(arch / name for name in voice._LINKS.values()), data / "phondata"]
    for p in files:
        p.write_bytes(b"unit")
    links = {}
    try:
        for name, target in voice._LINKS.items():
            link = arch / name
            link.symlink_to(target)
            links[link.relative_to(root).as_posix()] = target
    except OSError:
        pytest.skip("This test needs symlinks")
    manifest = {"files": {p.relative_to(root).as_posix(): hashlib.sha256(b"unit").hexdigest() for p in files},
                "dirs": [p.relative_to(root).as_posix() for p in (data, empty)], "links": links}
    monkeypatch.setattr(voice, "_ROOT", root)
    monkeypatch.setattr(voice, "_COUNTS", (len(files), 2, len(files) * 4))
    monkeypatch.setattr(voice, "_MANIFEST", _digest(manifest))
    monkeypatch.setattr(voice, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(voice.os, "access", lambda *_: True)
    # The fixture models the installed root using local files with synthetic POSIX ownership.
    altered = {}
    original = Path.lstat

    def lstat(path, *args, **kwargs):
        real = original(path, *args, **kwargs)
        if not path.is_relative_to(root):
            return real
        row = SimpleNamespace(st_uid=0, st_mode=real.st_mode & ~0o022, st_ino=real.st_ino, st_dev=real.st_dev,
                              st_size=real.st_size, st_mtime_ns=real.st_mtime_ns, st_ctime_ns=real.st_ctime_ns)
        vars(row).update(altered.get(path, {}))
        return row

    monkeypatch.setattr(Path, "lstat", lstat)
    voice._verified.cache_clear()
    assert voice.available() and voice.available()
    yield SimpleNamespace(binary=binary, data=data, empty=empty, arch=arch, altered=altered)
    voice._verified.cache_clear()


@pytest.mark.parametrize("issue", [
    "renamed-empty", "extra-empty", "symlink-dir", "extra-file", "missing-file", "same-size-tamper",
    "wrong-link", "unowned-link", "unowned-dir", "world-write", "group-write", "wrong-type", "unowned-file",
])
def test_every_installed_voice_component_and_directory_is_bound(system, issue):
    s = system
    alias = s.arch / next(iter(voice._LINKS))
    if issue == "renamed-empty":
        s.empty.rename(s.data / "other")
    elif issue == "extra-empty":
        (s.data / "extra").mkdir()
    elif issue == "symlink-dir":
        s.empty.rmdir()
        s.empty.symlink_to(s.arch, target_is_directory=True)
    elif issue == "extra-file":
        (s.data / "extra").write_bytes(b"")
    elif issue == "missing-file":
        (s.data / "phondata").unlink()
    elif issue == "same-size-tamper":
        (s.data / "phondata").write_bytes(b"XXXX")
        voice._verified.cache_clear()
    elif issue == "wrong-link":
        alias.unlink()
        alias.symlink_to(list(voice._LINKS.values())[1])
    elif issue == "unowned-link":
        s.altered[alias] = {"st_uid": 5}
    elif issue == "unowned-dir":
        s.altered[s.empty] = {"st_uid": 5}
    elif issue == "world-write":
        s.altered[s.empty] = {"st_mode": stat.S_IFDIR | 0o757}
    elif issue == "group-write":
        s.altered[s.binary] = {"st_mode": stat.S_IFREG | 0o775}
    elif issue == "wrong-type":
        s.altered[s.binary] = {"st_mode": stat.S_IFIFO | 0o700}
    elif issue == "unowned-file":
        s.altered[s.data / "phondata"] = {"st_uid": 1}
    assert voice.available() is False


def test_voice_walk_and_content_digest_interrupt(system):
    calls = 0

    def stopped():
        nonlocal calls
        calls += 1
        return calls >= 5

    with pytest.raises(InterruptedError), _cancel_scope(stopped):
        voice.available()
    assert calls == 5
    signature = voice._inventory()
    voice._verified.cache_clear()
    calls = 0
    with pytest.raises(InterruptedError), _cancel_scope(stopped):
        voice._verified(signature)
    assert calls == 5 and voice.available()


def wav(raw=b"\x14\x01" * 2205, rate=22050):
    with io.BytesIO() as f:
        with wave.open(f, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(raw)
        return f.getvalue()


@pytest.mark.parametrize("bad", [
    b"", b"RIFF", b"RIFF" + bytes(1000), wav()[:-2], wav() + b"tail", wav(bytes(600)),
    wav(rate=44100), wav(b"\x01" * 301), wav(b"\x00\x03"), wav()[:40] + struct.pack("<I", 100) + wav()[44:],
])
def test_spoken_audio_rejects_invalid_or_silent_pcm(monkeypatch, bad):
    from scaffold.capabilities import process_lease
    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(process_lease, "captured", lambda *a, **k: SimpleNamespace(stdout=bad, returncode=0))
    with pytest.raises(SpeechUnavailable):
        voice.espeak_pcm("Short text")


def test_reading_uses_stdin_only_and_cancellable_fixed_process(monkeypatch):
    from scaffold.capabilities import process_lease
    seen = []

    def capture(argv, cwd, env, timeout, **kw):
        seen.append(tuple(argv))
        assert "private" not in str(argv) and kw["data"] == b"private"
        assert cwd is None and set(env) == {"LANG", "HOME"} and kw["max_processes"] == 2
        kw["check"]()
        return SimpleNamespace(stdout=wav(), returncode=0)

    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(process_lease, "captured", capture)
    assert len(voice.espeak_pcm("private")) == 3200
    with pytest.raises(InterruptedError):
        voice.espeak_pcm("private", cancelled=lambda: True)
    for script in ("<voice>", "[[phonemes]]", "\x00", "x" * 1201):
        with pytest.raises(ValueError):
            voice.espeak_pcm(script)
    assert len(seen) == 1
