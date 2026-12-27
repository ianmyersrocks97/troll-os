"""Admission tests with no real audio, language files, system tools, or installation."""
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scaffold.voice import local_speech as speech


@pytest.fixture
def installed(tmp_path, monkeypatch):
    root = tmp_path / "image"
    model = root / speech._BASE
    (model / "en-us").mkdir(parents=True)
    receipt = root / "usr/share/hexgenie/local-tools.lock"
    receipt.parent.mkdir()
    receipt.write_bytes(speech._LOCK)
    data = {"lm": b"language", "en-us/mdef": b"acoustic", "en-us/means": b"example"}
    files = {}
    for name, raw in data.items():
        (model / name).write_bytes(raw)
        files[speech._BASE + "/" + name] = hashlib.sha256(raw).hexdigest()
    manifest = {"files": files, "dirs": [speech._BASE + "/en-us"], "links": {}}
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    monkeypatch.setattr(speech, "_ROOT", root)
    monkeypatch.setattr(speech, "_MODEL", model)
    monkeypatch.setattr(speech, "_ARCHIVE", root / "var/cache/apt/archives/example.deb")
    monkeypatch.setattr(speech, "_MANIFEST", digest)
    monkeypatch.setattr(speech, "_FILES", (3, 23, 8))
    if os.name == "posix":
        monkeypatch.setattr(speech, "_OWNER_UID", os.geteuid())
    else:
        # POSIX owner, mode and link tests run separately in the Linux suite.
        def typed(path, kind):
            info = path.lstat()
            if not kind(info.st_mode):
                raise speech.SpeechUnavailable()
            return info
        monkeypatch.setattr(speech, "_owned", typed)
    speech._verified_install.cache_clear()
    commands = []

    def fake(args):
        commands.append(args)
        if args == ["/usr/bin/dpkg-query", "-W", "-f=${Status} ${Version}", speech._PACK]:
            return f"install ok installed {speech._VERSION}".encode()
        if args == ["/usr/bin/dpkg", "--verify", speech._PACK]:
            return b""
        if args == ["/usr/bin/ffmpeg", "-hide_banner", "-filters"]:
            return b" ... asr  A->A  ASR\n"
        pytest.fail(f"Unexpected command {args!r}")

    monkeypatch.setattr(speech, "_run", fake)
    yield model, receipt, commands
    speech._verified_install.cache_clear()


def test_exact_installed_manifest_works_when_apt_cache_is_empty(installed):
    model, receipt, commands = installed
    assert not speech._ARCHIVE.exists()
    assert speech._linux_installed() and speech._linux_installed()
    assert len(commands) == 3
    receipt.write_bytes(b"0" * 64 + b"\n")
    assert not speech._linux_installed()
    receipt.write_bytes(speech._LOCK)
    assert speech._linux_installed()
    (model / "en-us/mdef").write_bytes(b"Acoustic")
    assert not speech._linux_installed() and len(commands) == 3


@pytest.mark.parametrize("change", ["missing", "name", "empty-directory", "absent-receipt", "wrong-lock",
                                    "extra", "directory", "archive", "oversized", "count", "wrong-content"])
def test_altered_data_fails_before_filter(installed, change):
    model, receipt, commands = installed
    sample = model / "lm"
    if change == "missing":
        sample.unlink()
    elif change == "name":
        sample.rename(model / "other")
    elif change == "empty-directory":
        (model / "en-us/extra").mkdir()
    elif change == "absent-receipt":
        receipt.unlink()
    elif change == "wrong-lock":
        receipt.write_bytes(b"1" * 64 + b"\n")
    elif change == "extra":
        (model / "new").write_bytes(b"!")
    elif change == "directory":
        sample.unlink()
        sample.mkdir()
    elif change == "archive":
        speech._ARCHIVE.parent.mkdir(parents=True)
        speech._ARCHIVE.write_bytes(b"broken")
    elif change == "oversized":
        sample.write_bytes(b"x" * 9)
    elif change == "count":
        sample.unlink()
        (model / "split1").write_bytes(b"abcd")
        (model / "split2").write_bytes(b"efgh")
    else:
        sample.write_bytes(b"Language")
    assert not speech._linux_installed() and not commands


@pytest.mark.skipif(os.name != "posix", reason="POSIX ownership and links")
@pytest.mark.parametrize("change", ["wrong-owner", "file-mode", "directory-mode", "receipt-mode",
                                    "link", "linked-dir", "hardlink", "pipe"])
def test_linux_owner_permission_and_alias_fail_closed(installed, change, monkeypatch):
    model, receipt, commands = installed
    path = model / "lm"
    if change == "wrong-owner":
        monkeypatch.setattr(speech, "_OWNER_UID", os.geteuid() + 1)
    elif change.endswith("-mode"):
        p = {"file-mode": path, "directory-mode": model / "en-us", "receipt-mode": receipt}[change]
        p.chmod(p.stat().st_mode | (0o002 if change == "directory-mode" else 0o020))
    elif change == "hardlink":
        os.link(path, speech._ROOT / "alias")
    elif change == "pipe":
        path.unlink()
        os.mkfifo(path)
    else:
        if change == "linked-dir":
            path = model / "en-us"
        real = speech._ROOT / "alias"
        path.rename(real)
        path.symlink_to(real)
    assert not speech._linux_installed() and not commands


@pytest.mark.parametrize("invalid", ["dpkg-query", "dpkg", "ffmpeg"])
def test_package_metadata_and_filter_are_required(installed, invalid, monkeypatch):
    fake = speech._run
    monkeypatch.setattr(speech, "_run", lambda args: b"wrong" if Path(args[0]).name == invalid else fake(args))
    assert not speech._linux_installed()


def test_interrupted_digest_never_launches_decoder(installed):
    model, receipt, commands = installed
    attempts = []

    def cancelled():
        attempts.append(1)
        return len(attempts) > 15

    with pytest.raises(InterruptedError), speech._cancel_scope(cancelled):
        speech._linux_installed()
    assert not commands and len(attempts) == 16
    assert speech._linux_installed()
