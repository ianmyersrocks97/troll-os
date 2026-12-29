"""Private Qwen CPU routing. No test here opens a real model by default."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scaffold.capabilities.core import Blocked
from scaffold.gateway import creator, local_reranker as local

ENGINE = "qwen3-reranker-0.6b"
JOB = {"query": "Yellow fruit?", "documents": ["A green apple", "A ripe banana"]}


@pytest.fixture
def pack(monkeypatch, tmp_path):
    monkeypatch.setattr(creator, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(creator, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(local, "find_spec", lambda name: object())
    monkeypatch.setattr(local, "PACK", tmp_path)
    monkeypatch.setattr(local, "_trusted", lambda _: True)
    files = {}
    for name in local.FILES:
        data = ("fake fixture " + name).encode()
        (tmp_path / name).write_bytes(data)
        files[name] = (len(data), hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(local, "FILES", files)
    return tmp_path


def test_source_pins_match_admitted_revision():
    pins = json.loads((Path(__file__).resolve().parents[2] / "pins.yaml").read_text(encoding="utf-8"))
    group = pins["media_models"]
    rows = [p for p in group["files"] if p["group"] == "reranker"]
    assert {p["revision"] for p in rows} == {"e61197ed45024b0ed8a2d74b80b4d909f1255473"}
    assert group["licences"]["Qwen/Qwen3-Reranker-0.6B"] == "Apache-2.0"
    for name in ("tokenizer.json", "model.safetensors"):
        record = next(p for p in rows if p["file"] == name)
        assert local.FILES[name] == (record["bytes"], record["sha256"])


def test_refuse_mutable_or_non_root_files():
    assert local._trusted(SimpleNamespace(st_uid=0, st_mode=0o644))
    assert not local._trusted(SimpleNamespace(st_uid=1000, st_mode=0o444))
    assert not local._trusted(SimpleNamespace(st_uid=0, st_mode=0o664))


@pytest.mark.parametrize("name", local.FILES)
def test_fail_closed_on_any_missing_or_changed_file(pack, name, monkeypatch):
    monkeypatch.setattr(local, "_scores", lambda *_: pytest.fail("unverified data was loaded"))
    path = pack / name
    path.write_bytes(b"x" * path.stat().st_size)
    with pytest.raises(Blocked, match="verification"):
        creator.invoke(ENGINE, JOB, pack)
    path.unlink()
    assert creator.blocked_reason(ENGINE)
    with pytest.raises(Blocked, match="Reranker"):
        creator.invoke(ENGINE, JOB, pack)


def test_cpu_dispatch_and_cancellation(pack, monkeypatch):
    assert not creator.blocked_reason(ENGINE)
    assert all(creator.blocked_reason(key) for key in creator.ENGINES if key not in (ENGINE, "tesseract-5.4-eng"))
    monkeypatch.setattr(local, "_scores", lambda *_: [0.15, 0.82])
    with pytest.raises(InterruptedError):
        creator.invoke(ENGINE, JOB, pack, stop=lambda: True)
    with pytest.raises(Blocked, match="timed out"):
        creator.invoke(ENGINE, JOB, pack, limit=0)
    assert json.loads(creator.invoke(ENGINE, JOB, pack)) == {"ranking": [1, 0], "scores": [0.15, 0.82]}
    with pytest.raises(ValueError):
        creator.invoke(ENGINE, dict(JOB, documents=["x"] * 17), pack)


def test_cpu_projection():
    import numpy as np
    x = np.asarray([[1, 2, 3], [4, 5, 6]], dtype="f")
    np.testing.assert_allclose(local._matrix()(x, x), x @ x.T)


def test_catalog_only_offers_installed_reranker(pack, monkeypatch):
    from scaffold.coordinator import creator_catalog, engine_intent

    def row():
        return next(x for x in creator_catalog.creator_engines() if x["id"] == ENGINE)

    monkeypatch.setattr(creator, "invoke", lambda *_: pytest.fail("planning ran an engine"))
    entry = row()
    assert entry["availability"] == "check_on_run"
    assert engine_intent.prepare(entry["prompt"], {})["params"]["engine"] == ENGINE
    (pack / "approval.json").unlink()
    assert row()["availability"] == "blocked" and row()["prompt"] is None


@pytest.mark.skipif(sys.platform != "linux" or os.getenv("HX_PRIVATE_RERANK_PROOF") != "1",
                    reason="one real inference on the owner's Linux proof only")
def test_linux_rerank_proof(tmp_path):
    """Set HX_PRIVATE_RERANK_PROOF=1 on the private Linux test PC to check actual ranking."""
    assert not creator.blocked_reason(ENGINE)
    raw = creator.invoke(ENGINE, JOB, tmp_path)
    result = json.loads(raw)
    assert creator.valid("rerank", raw, JOB)
    assert result["ranking"] == [1, 0] and result["scores"][1] > result["scores"][0]


def test_root_owned_read_only_regular_file_required():
    assert local._trusted(SimpleNamespace(st_uid=0, st_gid=0, st_mode=0o100444))
    for uid, gid, mode in ((0, 0, 0o100644), (0, 1, 0o100444), (1, 0, 0o100444)):
        assert not local._trusted(SimpleNamespace(st_uid=uid, st_gid=gid, st_mode=mode))


@pytest.mark.parametrize("missing", local.DEPENDENCIES)
def test_missing_cpu_runtime_blocks_planning_and_run(pack, monkeypatch, missing):
    monkeypatch.setattr(local, "find_spec", lambda name: None if name == missing else object())
    assert missing in creator.blocked_reason(ENGINE)
    with pytest.raises(Blocked, match=missing):
        creator.invoke(ENGINE, JOB, pack)


def test_media_lane_without_site_packages():
    # No site packages, including psutil. Exercise the entry and validation,
    # deliberately supplying no passages, without touching a real pack.
    code = """
import sys
sys.path.insert(0, '.')
from scaffold.gateway import media_lane
try:
    media_lane.rerank_local({}, stop=lambda: False, limit=1)
except ValueError:
    pass
else:
    raise AssertionError("invalid local rerank job accepted")
assert 'psutil' not in sys.modules and 'scaffold.gateway.big_model' not in sys.modules
"""
    subprocess.run([sys.executable, "-IBS", "-c", code], cwd=Path(__file__).resolve().parents[2], check=True)

def test_cancel_during_scores_is_not_a_runtime_error(monkeypatch, pack):
    def cancelled(*args):
        raise InterruptedError
    monkeypatch.setattr(local, "_scores", cancelled)
    with pytest.raises(InterruptedError):
        creator.invoke(ENGINE, JOB, pack)
    assert not local._BUSY.locked()


def test_weak_results_keep_raw_scores_and_warn(monkeypatch, pack):
    monkeypatch.setattr(local, "_scores", lambda *_: [.011, .045])
    result = json.loads(creator.invoke(ENGINE, JOB, pack))
    assert result["ranking"] == [1, 0] and result["scores"] == [.011, .045]
    assert "No clear match" in result["warning"]
