"""Offline pack tests. No binaries execute and the large archive is optional."""
import io
import os
from pathlib import Path
import sys
import tarfile

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "real_os")]
import image_audit as audit
import payload_packager as pack


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    # This fixture supplies only Codebase Memory, even in an owner build shell.
    for cache in ("HX_SCULTA_CACHE", "HX_SD_CACHE", "HX_LLAMA_CACHE"):
        monkeypatch.delenv(cache, raising=False)
    monkeypatch.setenv("HX_CBM_CACHE", str(tmp_path))
    pin = pack.cbm_pin()
    assert pin["files"]["codebase-memory-mcp"] == audit.CBM_DICTIONARY_SHA
    blobs = {name: name.encode() for name in pack.CBM_PATHS}
    archive = tmp_path / pin["archive"]
    with tarfile.open(archive, "w:gz") as stream:
        for name, blob in {**blobs, "install.sh": b"never stage me"}.items():
            item = tarfile.TarInfo(name)
            item.size = len(blob)
            stream.addfile(item, io.BytesIO(blob))
    pin.update(sha256=pack.sha256_bytes(archive.read_bytes()),
               files={k: pack.sha256_bytes(v) for k, v in blobs.items()})
    monkeypatch.setattr(pack, "cbm_pin", lambda: pin)
    return archive


def test_cli_and_notices_only(bundle):
    files = pack.cbm_assets(bundle.parent)
    assert files == {v: k.encode() for k, v in pack.CBM_PATHS.items()}
    engine, = pack.checked_engines(files)
    assert engine["sha256"] == pack.sha256_bytes(files[pack.CBM_CLI])
    assert engine["notice"] in files and engine["third_party"] in files
    assert pack.mode_for(pack.CBM_CLI) == 0o755
    assert pack.mode_for(engine["notice"]) == pack.mode_for(engine["third_party"]) == 0o644


@pytest.mark.parametrize("proof", (False, True))
def test_pack_into_desktop_and_proof(bundle, monkeypatch, proof):
    # Isolate the real staging loop from other checkouts, wheels and the Home Room build.
    monkeypatch.setattr(pack, "git_tree", lambda *a, **kw: ())
    monkeypatch.setattr(pack, "REPO_FILES", ())
    monkeypatch.setattr(pack, "room_html", lambda *a: b"<html/>")
    monkeypatch.setattr(pack, "image_overlay", lambda *a: ())
    monkeypatch.setattr(pack, "speech_samples", lambda: ())
    monkeypatch.setattr(pack, "walk", lambda *a: ())
    monkeypatch.setattr(pack, "PROOF_GUEST_FILES", ())
    staged = pack.entries(html=bundle, test=proof, vlock=None)
    assert {k for k, (_, src) in staged.items() if src == "codebase-memory-mcp"} == set(pack.CBM_PATHS.values())
    assert pack.checked_engines({p: b for p, (b, _) in staged.items()})


def test_check_requested_engine_absent(bundle, monkeypatch):
    with pytest.raises(ValueError, match="Codebase Memory"):
        pack.checked_engines({})
    monkeypatch.delenv("HX_CBM_CACHE")
    assert pack.checked_engines({}) == []


def test_bad_archive_rejected_before_unpack(bundle):
    bundle.write_bytes(b"broken archive")
    with pytest.raises(ValueError, match="archive digest"):
        pack.cbm_assets(bundle.parent)


@pytest.mark.parametrize("name", pack.CBM_PATHS)
def test_missing_or_tampered_asset(bundle, name):
    files = pack.cbm_assets(bundle.parent)
    target = pack.CBM_PATHS[name]
    del files[target]
    with pytest.raises(ValueError, match="missing or altered"):
        pack.checked_engines(files)
    files[target] = b"modified"
    with pytest.raises(ValueError, match="missing or altered"):
        pack.checked_engines(files)
    pack.cbm_pin()["files"][name] = "0" * 64
    with pytest.raises(ValueError, match="missing or altered"):
        pack.cbm_assets(bundle.parent)


def test_reject_duplicate_non_root_wrong_mode_or_symlink():
    cli = tarfile.TarInfo(pack.CBM_CLI)
    cli.mode = 0o755
    audit.check_cbm_members([cli])
    with pytest.raises(ValueError):
        audit.check_cbm_members([cli, cli])
    for attr, value in [("uid", 1000), ("gid", 1000), ("mode", 0o777), ("type", tarfile.SYMTYPE)]:
        original = getattr(cli, attr)
        setattr(cli, attr, value)
        with pytest.raises(ValueError):
            audit.check_cbm_members([cli])
        setattr(cli, attr, original)


def test_reviewed_collision_needs_exact_bytes_path_and_offset(monkeypatch):
    sample = b"\0affection\0affects\0affen\0affero\0affid\0affidavit\0affili\0 some AGPL"
    offset = sample.index(b"affero")
    monkeypatch.setattr(audit, "CBM_DICTIONARY_SHA", pack.sha256_bytes(sample))
    monkeypatch.setattr(audit, "CBM_DICTIONARY_OFFSET", offset)
    assert audit.scan_chunked(pack.CBM_CLI, sample)[0][0]["match"] == "affero"
    stats = {}
    assert [x["match"] for x in audit.scan_chunked(pack.CBM_CLI, sample, stats=stats)[0]] == ["AGPL"]
    assert stats["cbm_dictionary_match"]["offset"] == offset
    for name, blob, where, token in (("other", sample, offset, "affero"), (pack.CBM_CLI, sample+b"x", offset, "affero"),
                                     (pack.CBM_CLI, sample, offset+1, "affero"), (pack.CBM_CLI, sample, offset, "Affero")):
        assert not audit.cbm_dictionary_match(name, blob, where, token)


@pytest.mark.skipif(not os.environ.get("HX_CBM_CACHE"), reason="requires pinned upstream archive")
def test_real_cache_offline():
    files = pack.cbm_assets(os.environ["HX_CBM_CACHE"])
    assert pack.checked_cbm(files, required=True)
    stats = {}
    agpl, secrets, _ = audit.audit_files(files, stats=stats)
    assert not agpl and not secrets
    assert stats["cbm_dictionary_match"]["sha256"] == audit.CBM_DICTIONARY_SHA
