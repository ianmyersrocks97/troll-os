"""Private build gates and transfers. Only synthetic, tiny fixtures are staged."""
import hashlib
from pathlib import Path
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parents[2])]
import build
import common
import install_reranker as guest
from scaffold.gateway import local_reranker as pack


def test_default_never_stages_reranker(monkeypatch):
    monkeypatch.delenv("HX_PRIVATE_RERANK_DIR", raising=False)
    assert build.private_reranker(False) is build.private_reranker(True) is None


def test_refuse_product_even_with_proof_flag():
    proc = subprocess.run([sys.executable, "-B", str(HERE / "build.py"), "build", "--proof", "--product"],
                          capture_output=True, text=True)
    assert proc.returncode and proc.stderr.startswith("Build and test")


def test_private_requires_speech_proof_and_isolation(monkeypatch, tmp_path):
    monkeypatch.setenv("HX_PRIVATE_RERANK_DIR", str(tmp_path))
    monkeypatch.setenv("HX_LOCAL_TOOLS", build.pins.apt.LOCAL_TOOLS)
    monkeypatch.setattr(build, "WORK", tmp_path)
    monkeypatch.setattr(build.disk, "WORK", tmp_path)
    with pytest.raises(ValueError, match="isolated speech"):
        build.private_reranker(False)
    monkeypatch.delenv("HX_BUILD_SLOT", raising=False)
    with pytest.raises(ValueError, match="HX_BUILD_SLOT"):
        build.private_reranker(True)
    monkeypatch.delenv("HX_LOCAL_TOOLS")
    with pytest.raises(ValueError, match="isolated speech"):
        build.private_reranker(True)


@pytest.fixture
def source(monkeypatch, tmp_path):
    source = tmp_path / "sources"
    source.mkdir()
    pins = {}
    for name in pack.FILES:
        data = ("fixture " + name).encode()
        (source / name).write_bytes(data)
        pins[name] = (len(data), hashlib.sha256(data).hexdigest())
    (source / "unrelated").touch()
    monkeypatch.setattr(pack, "FILES", pins)
    return source


@pytest.mark.parametrize("name", pack.FILES)
def test_host_checks_each_copy(source, tmp_path, name):
    path = source / name
    path.write_bytes(b"x" * path.stat().st_size)
    with pytest.raises(ValueError, match="pin mismatch"):
        build.stage_reranker(source, tmp_path)


@pytest.mark.parametrize("bad", [None, *pack.FILES])
def test_guest_verifies_staged_copy(source, tmp_path, monkeypatch, bad):
    build.stage_reranker(source, tmp_path)
    stage = tmp_path / "private-reranker"
    assert {p.name for p in stage.iterdir()} == pack.FILES.keys()
    assert (tmp_path / "install_reranker.py").is_file()
    monkeypatch.setattr(guest, "Path", lambda path: stage)
    monkeypatch.setattr(guest.importlib, "import_module", lambda name: None)
    monkeypatch.setattr(pack, "PACK", tmp_path / "image")
    monkeypatch.setattr(pack, "blocked_reason", lambda: None)
    ownership = []
    monkeypatch.setattr(guest.os, "chown", lambda path, uid, gid: ownership.append((path.name, uid, gid)), raising=False)
    with pytest.raises(ValueError, match="proof disk"):
        guest.install()
    (tmp_path / "proof").touch()
    if bad:
        item = stage / bad
        item.write_bytes(b"x" * item.stat().st_size)
        with pytest.raises(ValueError, match="pin mismatch"):
            guest.install()
    else:
        guest.install()
        assert ownership == [(name, 0, 0) for name in pack.FILES]
        assert all(not (pack.PACK / name).stat().st_mode & 0o222 for name in pack.FILES)


def test_owner_requires_both_packs_and_never_proof(monkeypatch):
    monkeypatch.delenv("HX_PRIVATE_RERANK_DIR", raising=False)
    with pytest.raises(ValueError, match="--owner"):
        build.private_reranker(False, True)
    monkeypatch.setenv("HX_PRIVATE_RERANK_DIR", "/mnt/d/owner")
    monkeypatch.delenv("HX_LOCAL_TOOLS", raising=False)
    with pytest.raises(ValueError, match="isolated speech"):
        build.private_reranker(False, True)
    monkeypatch.setenv("HX_LOCAL_TOOLS", build.pins.apt.LOCAL_TOOLS)
    with pytest.raises(ValueError, match="--owner"):
        build.private_reranker(True, True)
    monkeypatch.setenv("HX_GUIDED_TEST_SAMPLES", "/mnt/d/test")
    with pytest.raises(ValueError, match="--owner"):
        build.private_reranker(False, True)


def test_owner_has_no_proof_login(source, tmp_path, monkeypatch):
    build.stage_reranker(source, tmp_path)
    (tmp_path / "owner").touch()
    monkeypatch.setattr(guest, "Path", lambda path: tmp_path / "private-reranker")
    monkeypatch.setattr(guest.importlib, "import_module", lambda name: None)
    monkeypatch.setattr(pack, "PACK", tmp_path / "image")
    monkeypatch.setattr(pack, "blocked_reason", lambda: None)
    monkeypatch.setattr(guest.os, "chown", lambda *args: None, raising=False)
    guest.install()
    assert set(p.name for p in pack.PACK.iterdir()) == pack.FILES.keys()
    (tmp_path / "proof").touch()
    with pytest.raises(ValueError, match="owner disk"):
        guest.install()
