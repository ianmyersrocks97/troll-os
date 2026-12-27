"""Prove arbitration without opening any model, inference service, microphone or camera."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from scaffold.gateway import vram_swap as vs

_real_foreground_busy = vs._foreground_busy


@pytest.fixture
def calls(tmp_path, monkeypatch):
    from scaffold.gateway import big_model
    log = []
    monkeypatch.setattr(big_model, "declaration", lambda: ({"data_path": str(tmp_path)}, {}))
    monkeypatch.setattr(vs, "_foreground_busy", lambda: False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(vs, "_GPU_RESOURCE", "HX-test-" + uuid.uuid4().hex)
    for name in ("unload_lmstudio", "unload_llama_swap", "restore_lmstudio", "unload_strata"):
        monkeypatch.setattr(vs, name, lambda *a, name=name: log.append(name))
    monkeypatch.setattr(vs, "sample_vram_mib", lambda: {"used_mib": 1280, "total_mib": 16384, "free_mib": 15104})
    monkeypatch.setattr(vs, "check_vram_watermark", lambda **kw: {"granted": True})
    return log


@pytest.mark.parametrize("first,second", [
    (vs.exclusive_gpu_session, vs.exclusive_strata_session), (vs.exclusive_strata_session, vs.exclusive_gpu_session),
    (vs.exclusive_gpu_session, vs.exclusive_gpu_session), (vs.exclusive_strata_session, vs.exclusive_strata_session)])
def test_second_tenant_cannot_evict_even_during_restore(calls, tmp_path, monkeypatch, first, second):
    def denied():
        with pytest.raises(vs.GpuBusy):
            with second("blocked", evidence_dir=tmp_path):
                pytest.fail("two active tenants")
        with pytest.raises(vs.GpuBusy):
            vs.main(["unload"])
        with pytest.raises(vs.GpuBusy):
            vs.main(["restore"])

    restore = vs.restore_lmstudio
    guarded = []

    def restore_while_busy():
        denied()
        guarded.append(True)
        restore()

    monkeypatch.setattr(vs, "restore_lmstudio", restore_while_busy)
    with first("first", evidence_dir=tmp_path):
        denied()
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(denied).result(timeout=8)
        assert calls == ["unload_lmstudio", "unload_llama_swap"]
    assert guarded == [True] and calls.count("restore_lmstudio") == 1
    with vs.tenant_lock():
        pass


@pytest.mark.parametrize("lane", vs.LANE_STATES)
def test_persistent_lane_excludes_batch_before_side_effects(calls, tmp_path, lane):
    claim = tmp_path / lane
    claim.write_text("{}", encoding="utf-8")
    with pytest.raises(vs.GpuBusy, match=lane):
        with vs.exclusive_gpu_session("another", evidence_dir=tmp_path):
            pytest.fail("persistent engine displaced")
    assert not calls and claim.read_text() == "{}"


def test_voice_reservation_wins_before_side_effects(calls, tmp_path):
    with vs.enter_voice_priority():
        with pytest.raises(vs.GpuBusy):
            with vs.exclusive_gpu_session("render", evidence_dir=tmp_path):
                pytest.fail("voice preempted")
    assert not calls


def test_lease_crosses_interpreter_boundary_and_releases_after_error(calls, tmp_path):
    # The second process imports the same file even in an isolated test overlay.
    script = """
import sys
sys.path.insert(0, sys.argv[1])
import scaffold.gateway
scaffold.gateway.__path__ = [sys.argv[2], *scaffold.gateway.__path__]
from scaffold.gateway import vram_swap as vs
vs._GPU_RESOURCE = sys.argv[3]
try:
    with vs.tenant_lock():
        print("free")
except vs.GpuBusy:
    print("occupied")
"""
    def probe():
        return subprocess.check_output(
            [sys.executable, "-B", "-c", script, str(vs.ROOT), str(Path(vs.__file__).parent), vs._GPU_RESOURCE],
            text=True, timeout=30).strip()

    with pytest.raises(ValueError, match="injected"):
        with vs.exclusive_gpu_session("triposr", evidence_dir=tmp_path):
            assert probe() == "occupied"
            raise ValueError("injected")
    assert probe() == "free"
    assert calls.count("restore_lmstudio") == 1


def test_strata_cannot_spend_watermark(calls, tmp_path, monkeypatch):
    monkeypatch.setattr(vs, "check_vram_watermark", lambda **kw: {"granted": False, "reason": "below_watermark"})
    with pytest.raises(RuntimeError, match="watermark"):
        with vs.exclusive_strata_session(evidence_dir=tmp_path):
            pytest.fail("missing safety margin")
    path, = tmp_path.glob("vram-swap-*.json")
    report = json.loads(path.read_bytes())
    assert report["fail_closed"] and report["vram_watermark_check"]["granted"] is False
    assert calls[-1] == "restore_lmstudio"


@pytest.mark.parametrize("session", [vs.exclusive_gpu_session, vs.exclusive_strata_session])
@pytest.mark.parametrize("cause", ["foreground", "unknown", "voice"])
@pytest.mark.parametrize("when", ["sampling", "unloading"])
def test_priority_change_during_slow_admission(calls, tmp_path, monkeypatch, session, cause, when):
    from scaffold.v4_governance import vram_broker
    active = False
    name = "sample_vram_mib" if when == "sampling" else "unload_llama_swap"
    original = getattr(vs, name)

    def slow(*args):
        nonlocal active
        active = True
        return original(*args)

    monkeypatch.setattr(vs, name, slow)
    monkeypatch.setattr(vram_broker, "foreground_fullscreen",
                        lambda: {"foreground": True, "unknown": None, "voice": False}[cause] if active else False)
    monkeypatch.setattr(vs, "_foreground_busy", _real_foreground_busy)
    monkeypatch.setattr(vs, "is_voice_priority_active", lambda: active and cause == "voice")
    with pytest.raises(vs.GpuBusy, match="voice" if cause == "voice" else "foreground"):
        with session("media", evidence_dir=tmp_path):
            pytest.fail("preempted batch ran")
    if when == "sampling":
        assert calls == []
    else:
        assert calls[-1] == "restore_lmstudio"
        path, = tmp_path.glob("vram-swap-*.json")
        assert json.loads(path.read_bytes())["fail_closed"] is True


def test_measurement_inside_an_active_batch_is_specific_to_thread_and_model(calls, tmp_path):
    def blocked(model):
        with pytest.raises(vs.GpuBusy):
            with vs.measurement_lock(model):
                pytest.fail("foreign timing probe took the lease")
    with vs.exclusive_gpu_session("owned", evidence_dir=tmp_path):
        with vs.measurement_lock("owned"):
            blocked("other")
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(blocked, "owned").result(timeout=8)
            with vs.enter_voice_priority():
                blocked("owned")
            with pytest.raises(vs.GpuBusy):
                with vs.exclusive_gpu_session("owned", evidence_dir=tmp_path):
                    pytest.fail("a timed model cannot reenter an eviction")
    with vs.tenant_lock():
        blocked("owned")
    assert calls.count("unload_lmstudio") == calls.count("restore_lmstudio") == 1


@pytest.mark.parametrize("session", [vs.exclusive_gpu_session, vs.exclusive_strata_session])
def test_never_restore_a_model_that_was_not_loaded(calls, tmp_path, monkeypatch, session):
    monkeypatch.setattr(vs, "unload_lmstudio", lambda: False)
    with session("work", evidence_dir=tmp_path) as state:
        assert "lmstudio-empty" in state["events"]
    assert "restore_lmstudio" not in calls
    calls.clear()
    def refuse():
        raise vs.GpuBusy("different tenant")
    monkeypatch.setattr(vs, "unload_lmstudio", refuse)
    with pytest.raises(vs.GpuBusy):
        with session("different", evidence_dir=tmp_path):
            pytest.fail("unexpected tenant")
    assert not calls
