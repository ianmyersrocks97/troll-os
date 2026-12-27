"""Local-only package option. No network, installs, package fetches or changes to the default lock."""
from __future__ import annotations

import copy
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import wave

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import image_audit
import trixie_pins as pins
import common
import payload_packager
from guest import focus6_journeys as journeys


@pytest.fixture
def base(monkeypatch):
    monkeypatch.delenv("HX_LOCAL_TOOLS", raising=False)
    monkeypatch.delenv("HX_LOCAL_DEBS", raising=False)
    monkeypatch.delenv("HX_BUILD_SLOT", raising=False)
    raw = pins.LOCK.read_bytes()
    lock = json.loads(raw)
    pins.check_lock(lock)
    assert lock["lock_sha256"] == pins.LOCAL_BASE_SHA and not pins.LOCAL_EXTRA.intersection(
        p["name"] for p in lock["packages"])
    yield lock
    assert pins.LOCK.read_bytes() == raw


def test_variant_label_never_changes_packages_or_default_cache(monkeypatch, tmp_path, base):
    monkeypatch.setenv("HX_VARIANT", "resources-speech")
    monkeypatch.setenv("HX_LOCAL_DEBS", str(tmp_path))
    monkeypatch.setattr(pins, "build_lock", lambda: base)
    assert pins.image_lock() == pins.image_lock(verify_signed=True) == base
    row = base["packages"][0]
    assert pins.package_path(row) == pins.DEBS / pins.deb_name(row)
    assert pins._roots(False) == pins.ROOTS
    assert "local-utilities" not in pins.ROOTS
    assert image_audit.LOCAL_NOTICES.keys() == pins.LOCAL_EXTRA
    with pytest.raises(ValueError):
        pins.package_path({"name": "espeak-ng", "filename": "pool/main/espeak-ng.deb"})


def test_local_tools_reject_unknown_settings_and_default_writes(monkeypatch, base):
    monkeypatch.setenv("HX_LOCAL_TOOLS", "custom")
    with pytest.raises(ValueError, match="unknown"):
        pins.image_lock()
    monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS)
    for action in ("lock", "fetch"):
        with pytest.raises(ValueError, match="read-only"):
            pins.main(["trixie_pins.py", action])
    for name in ("", "../other", "."):
        monkeypatch.setenv("HX_LOCAL_DEBS", name)
        with pytest.raises(ValueError, match="HX_LOCAL_DEBS"):
            pins.image_lock()


def test_reject_changed_scope_or_forged_self_hash(monkeypatch, tmp_path, base):
    monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS)
    monkeypatch.setenv("HX_LOCAL_DEBS", str(tmp_path))
    wrong = copy.deepcopy(base)
    wrong["roots"] = pins._roots(True)
    wrong.pop("lock_sha256")
    wrong["lock_sha256"] = pins.sha256_bytes(pins.canonical(wrong))
    monkeypatch.setattr(pins, "build_lock", lambda **kw: wrong)
    with pytest.raises(ValueError):
        pins.image_lock()
    monkeypatch.setattr(pins, "build_lock", lambda **kw: base)
    with pytest.raises(ValueError, match="closure differs"):
        pins.image_lock()
    assert "local-utilities" not in pins.ROOTS


def test_local_tools_cannot_build_a_product_image(monkeypatch, tmp_path, base):
    import disk_builder
    isolated(monkeypatch, tmp_path)
    monkeypatch.setattr(disk_builder, "guard", lambda: pytest.fail("entered production build"))
    with pytest.raises(ValueError, match="private test image"):
        disk_builder.build(product=True)
    monkeypatch.setenv("HX_LOCAL_DEBS", str(tmp_path))
    with pytest.raises(ValueError, match="must stay on D:"):
        disk_builder.build(product=False)


def test_variant_locks_cover_both_runtime_receipts_and_approved_pack(base):
    scaffold = common.SCAFFOLD
    for module in ("voice/local_speech.py", "capabilities/system_psutil.py"):
        assert pins.LOCAL_LOCK_SHA in (scaffold / module).read_text(encoding="utf-8")
    assert "pocketsphinx-en-us" in pins._roots(True)["local-utilities"]
    assert "pocketsphinx-en-us" in pins.LOCAL_EXTRA


def test_extra_input_and_all_seven_notices_are_mandatory(monkeypatch, tmp_path, base):
    monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS)
    monkeypatch.setenv("HX_LOCAL_DEBS", str(tmp_path.resolve()))
    row = {"name": "python3-psutil", "filename": "pool/main/p/psutil/unit.deb", "size": 4}
    with pytest.raises(ValueError, match="local archive"):
        pins.package_path(row)
    marker = tmp_path / "unit.deb"
    marker.write_bytes(b"unit")
    assert pins.package_path(row) == marker
    marker.write_bytes(b"unit2")
    with pytest.raises(ValueError, match="local archive"):
        pins.package_path(row)
    for name in pins.LOCAL_EXTRA:
        for content in (b"", b"wrong"):
            with pytest.raises(ValueError, match="copyright"):
                image_audit.local_notice(name, content)
    name = "python3-psutil"
    contents = b"AGPL"
    monkeypatch.setitem(image_audit.LOCAL_NOTICES, name, hashlib.sha256(contents).hexdigest())
    with pytest.raises(ValueError, match="licence gate"):
        image_audit.local_notice(name, contents)


def symlink(link, target):
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        pytest.skip("This test needs symlinks")


@pytest.fixture
def archives(tmp_path, monkeypatch, base):
    stock, extra = tmp_path / "stock", tmp_path / "extra"
    stock.mkdir()
    extra.mkdir()
    monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS)
    monkeypatch.setenv("HX_LOCAL_DEBS", str(extra))
    names = sorted(pins.LOCAL_EXTRA) + ["ordinary-deb"]
    packages = []
    for name in names:
        data = name.encode()
        p = (extra if name in pins.LOCAL_EXTRA else stock) / (name + ".deb")
        p.write_bytes(data)
        packages.append(dict(name=name, component="main", version="1", arch="amd64", filename="pool/main/" + p.name,
                             sha256=pins.sha256_bytes(data), size=len(data)))
    lock = dict(packages=packages, count=len(packages), total_bytes=sum(p["size"] for p in packages),
                lock_sha256=pins.LOCAL_LOCK_SHA, components=base["components"])
    monkeypatch.setattr(pins, "check_lock", lambda x: x is lock or pytest.fail("wrong test closure"))
    assert pins.verify_cache(lock, stock)["verified"] == len(packages) == 8
    return stock, extra, lock


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize("change", ["wrong-digest", "dir", "linked-file", "linked-parent", "shared-cache"])
def test_all_selected_archives_are_regular_hash_pinned_and_separate(archives, local, change, monkeypatch):
    stock, extra, lock = archives
    root = extra if local else stock
    path = next(root.glob("*.deb"))
    if change == "wrong-digest":
        path.write_bytes(b"x" * path.stat().st_size)
    elif change == "dir":
        path.unlink()
        path.mkdir()
    elif change == "linked-file":
        actual = path.with_suffix(".actual")
        path.rename(actual)
        symlink(path, actual)
    elif change == "linked-parent":
        actual = root.with_name("actual")
        root.rename(actual)
        symlink(root, actual)
    else:
        monkeypatch.setenv("HX_LOCAL_DEBS", str(stock))
    with pytest.raises(ValueError):
        pins.verify_cache(lock, stock)


def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("HX_BUILD_SLOT", "unit-1")
    monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS)
    runtime = tmp_path / "runtime"
    work, reports = tmp_path / "work", runtime / "proofs" / "unit-1"
    work.mkdir()
    reports.mkdir(parents=True)
    monkeypatch.setattr(common, "RUNTIME", runtime)
    monkeypatch.setattr(common, "WORK", work)
    monkeypatch.setattr(common, "REPORTS", reports)
    monkeypatch.setattr(common, "build_paths", lambda slot: (work, reports) if slot == "unit-1"
                        else (tmp_path / "shared", runtime))
    return runtime, reports


def test_audit_and_packaging_never_write_local_variant_to_shared_outputs(tmp_path, base, monkeypatch):
    monkeypatch.setenv("HX_LOCAL_TOOLS", pins.LOCAL_TOOLS)
    with pytest.raises(ValueError, match="HX_BUILD_SLOT"):
        image_audit.run(None)
    with pytest.raises(ValueError, match="HX_BUILD_SLOT"):
        payload_packager.write_tar({}, tmp_path / "payload.tar")
    runtime, reports = isolated(monkeypatch, tmp_path)
    common.write_output(reports / "ok", b"one")
    common.write_output(reports / "ok", b"two")
    assert (reports / "ok").read_bytes() == b"two"
    for path in (runtime / "sbom.json", runtime / "proofs" / "bad.json"):
        with pytest.raises(ValueError, match="separate output"):
            image_audit.main(["--out", str(path)])
        with pytest.raises(ValueError, match="separate output"):
            payload_packager.write_tar({}, path)
        assert not path.exists()
    monkeypatch.setenv("HX_BUILD_SLOT", "another")
    with pytest.raises(ValueError, match="HX_BUILD_SLOT"):
        common.check_build_slot()


@pytest.mark.parametrize("leaf", ["payload.tar", "payload.manifest.json", "sbom.json", "parent"])
@pytest.mark.parametrize("shape", ["dir", "symlink", "dangling"])
def test_refuse_unsafe_output_before_writing_other_files(tmp_path, base, monkeypatch, leaf, shape):
    _, reports = isolated(monkeypatch, tmp_path)
    out = reports / leaf
    other = tmp_path / "keep"
    other.write_bytes(b"intact")
    if leaf == "parent":
        symlink(out, reports)
        reports = out
    elif shape == "dir":
        out.mkdir()
    else:
        symlink(out, other if shape == "symlink" else tmp_path / "absent")
    with pytest.raises(ValueError, match="unsafe output"):
        if leaf == "sbom.json":
            image_audit.main(["--out", str(out)])
        else:
            payload_packager.write_tar({}, reports / "payload.tar")
    assert other.read_bytes() == b"intact" and not (tmp_path / "absent").exists()
    if leaf != "payload.tar":
        assert not (reports / "payload.tar").exists()


def test_only_private_image_preserves_the_complete_signed_speech_package(base, tmp_path, monkeypatch):
    def filters():
        return {path: data for path, data, _ in payload_packager.image_overlay(common.OVERLAY)}

    stock = filters()
    path = payload_packager.DPKG_FILTER
    assert stock[path] == (common.OVERLAY / path).read_bytes()
    assert pins.LOCAL_RECEIPT not in stock
    assert b"path-exclude=/usr/share/doc/*" in stock[path] and b"pocketsphinx-en-us" not in stock[path]
    isolated(monkeypatch, tmp_path)
    local = filters()
    assert local.pop(pins.LOCAL_RECEIPT) == (pins.LOCAL_LOCK_SHA + "\n").encode("ascii")
    assert local.pop(path) == stock.pop(path) + b"path-include=/usr/share/doc/pocketsphinx-en-us/changelog.Debian.gz\n"
    assert local == stock
    monkeypatch.setattr(payload_packager, "walk", lambda *_: iter(()))
    with pytest.raises(ValueError, match="missing dpkg"):
        filters()


def test_no_copyright_still_requires_every_local_notice_and_shows_release_hold(archives, tmp_path, monkeypatch):
    stock, _, lock = archives
    isolated(monkeypatch, tmp_path)
    originals = image_audit.audit_debs
    checked = []
    for name in pins.LOCAL_EXTRA:
        monkeypatch.setitem(image_audit.LOCAL_NOTICES, name, pins.sha256_bytes(name.encode()))

    def notice(path):
        checked.append(path.stem)
        return path.stem.encode()

    monkeypatch.setattr(image_audit, "deb_copyright", notice)
    monkeypatch.setattr(pins, "image_lock", lambda: lock)
    monkeypatch.setattr(image_audit, "audit_debs", lambda lock, with_copyright: originals(lock, stock, with_copyright))
    monkeypatch.setattr(image_audit, "room_matches_pin", lambda files: True)
    monkeypatch.setattr(image_audit, "owner_exceptions", lambda files: {})
    rows = {p: (b"<html>", "genesis") for p in image_audit.PAGES}
    monkeypatch.setattr(payload_packager, "entries", lambda: rows)
    with pytest.raises(ValueError, match="receipt"):
        image_audit.run(None, with_copyright=False)
    rows[pins.LOCAL_RECEIPT] = ((pins.LOCAL_LOCK_SHA + "\n").encode(), "local-tools")
    with pytest.raises(ValueError, match="speech package file filter"):
        image_audit.run(None, with_copyright=False)
    rows[payload_packager.DPKG_FILTER] = (payload_packager.SPEECH_DOC, "overlay")
    result, sbom = image_audit.run(None, with_copyright=False)
    assert not result["pass"] and not result["copyright_scanned"]
    assert sorted(checked) == sorted(pins.LOCAL_EXTRA)
    assert "libpcaudio0" in str(sbom["release_hold"]) and "GPL source offer" in str(sbom["release_hold"])
    assert sbom["release_hold"]["scope"] == "local image only"
    assert "PocketSphinx" in str(sbom["release_hold"]) and "private D:" in str(sbom["release_hold"])
    monkeypatch.setattr(image_audit, "deb_copyright", lambda _: b"wrong")
    with pytest.raises(ValueError, match="copyright"):
        image_audit.run(None, with_copyright=False)


def test_journey_requires_real_engine_on_optional_image_and_truthful_unavailable_on_stock(monkeypatch):
    client = SimpleNamespace(uds="socket")
    missing = {"ready": False, "engine": None}
    skipped = dict(spoken_audio=False, persisted_audio=False, engine=None, skipped="voice_unavailable")
    engine = {"ready": True, "engine": "espeak-ng"}
    f = io.BytesIO()
    with wave.open(f, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "none"))
        wav.writeframes(b"\x04\x02" * 16000)
    real = dict(spoken_audio=True, persisted_audio=False, engine="espeak-ng", cancelled=False,
                audio_b64=base64.b64encode(f.getvalue()).decode())
    monkeypatch.setattr(journeys.os.path, "lexists", lambda p: False)
    journeys._verify_spoken_reply(client, missing, skipped)
    with pytest.raises(AssertionError):
        journeys._verify_spoken_reply(client, engine, real)
    for present in ("espeak-ng.list", "espeak-ng", "local-tools.lock"):
        monkeypatch.setattr(journeys.os.path, "lexists", lambda p: p.endswith(present))
        journeys._verify_spoken_reply(client, engine, real)
        with pytest.raises(AssertionError):
            journeys._verify_spoken_reply(client, missing, skipped)
        for invalid in (dict(real, engine="tone-fallback"), dict(real, persisted_audio=True),
                        dict(real, audio_b64="AAAA"), dict(real, spoken_audio=False)):
            with pytest.raises(AssertionError):
                journeys._verify_spoken_reply(client, engine, invalid)


def test_guest_dictation_checks_stock_and_requires_a_real_draft_on_the_private_image(monkeypatch):
    client = SimpleNamespace(uds="socket")
    state = {"voice_ready": False, "speech_input": {"ready": False, "engine": None}}
    engine = "debian-pocketsphinx-en-us"
    reply = {"text": "i would like to write a letter", "engine": engine, "offline": True,
             "persisted_audio": False, "elapsed_ms": 2100}
    calls = []

    def ok(method, route, body=None):
        calls.append(route)
        if (method, route) == ("GET", "/api/health"):
            return state
        if (method, route) == ("POST", "/api/voice/speak"):
            assert body["text"] == "I would like to write a letter."
            return {"audio_b64": "test"}
        assert (method, route) == ("POST", "/api/voice/utterance")
        assert body == {"mode": "draft", "generation": "2.0.5", "sample_rate": 16000, "audio_b64": "test"}
        return reply

    client.ok = ok
    client.call = lambda method, route, body: (503 if body["mode"] == "command" else 200, {})
    monkeypatch.setattr(journeys.os.path, "lexists", lambda path: False)
    assert journeys._verify_dictation(client) == {"state": "unavailable"}
    assert calls == ["/api/health"]
    monkeypatch.setattr(journeys.os.path, "lexists", lambda path: path.endswith("local-tools.lock"))
    with pytest.raises(AssertionError):
        journeys._verify_dictation(client)
    state.update(voice_ready=True, speech_input={"ready": True, "engine": engine, "generation": "2.0.5"},
                 speech_output={"ready": True, "engine": "espeak-ng"})
    monkeypatch.setattr(journeys, "_verify_spoken_reply", lambda *args: None)
    receipt = journeys._verify_dictation(client)
    assert receipt["command_refused"] and receipt["synthetic"] and "text" not in receipt
    for field, wrong in (("text", "words with no match"), ("engine", "mock"), ("persisted_audio", True),
                         ("offline", False), ("command", "stop"), ("task_id", "forbidden")):
        with monkeypatch.context() as patch:
            patch.setitem(reply, field, wrong)
            with pytest.raises(AssertionError):
                journeys._verify_dictation(client)
