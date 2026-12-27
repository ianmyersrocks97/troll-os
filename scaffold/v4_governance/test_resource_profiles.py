"""Tests for COMP-03 thin Work/Create/Play ResourceProfileController."""
from __future__ import annotations

import pytest

from scaffold.v4_governance import resource_profiles as rp
from scaffold.v4_governance.resource_profiles import ResourceProfileController, normalize_profile


def _controller(*, voice=False, lanes=(), fullscreen=False, evict_err=None, restore_err=None):
    events = []
    snap = {"model": "openai/gpt-oss-20b", "context_length": 8192, "parallel": 4}

    def evict():
        events.append("evict")
        if evict_err:
            raise evict_err
        return {"had_incumbent": True}

    def restore(s):
        events.append(("restore", dict(s)))
        if restore_err:
            raise restore_err
        return "ok"

    ctrl = ResourceProfileController(
        voice_active_fn=lambda: voice,
        held_lanes_fn=lambda: list(lanes),
        fullscreen_state_fn=lambda: fullscreen,
        snapshot_incumbent_fn=lambda: dict(snap),
        evict_fn=evict,
        restore_fn=restore,
        telemetry_reader_fn=lambda: {"used_mib": 4000, "total_mib": 16303, "free_mib": 12303},
    )
    return ctrl, events, snap


def test_metadata_and_aliases():
    assert rp.HANDSFREE_LEVEL == "H3" and rp.DATA_CLASS_MAX == "P2"
    assert normalize_profile("work") == "desk"
    assert normalize_profile("DESK") == "desk"
    assert normalize_profile("play") == "play"
    assert normalize_profile("create") == "create"
    with pytest.raises(ValueError):
        normalize_profile("turbo")


def test_desk_play_desk_restores_exact_incumbent_and_same_profile_is_idempotent():
    ctrl, events, snap = _controller()
    assert ctrl.switch("work")["changed"] is False

    to_play = ctrl.switch("play")
    assert to_play["ok"] is True and to_play["profile"] == "play" and events == ["evict"]

    # Create <-> Play keeps saved incumbent intact with no extra evict/restore.
    to_create = ctrl.switch("create")
    assert to_create["ok"] is True and to_create["profile"] == "create" and events == ["evict"]

    back = ctrl.switch("desk")
    assert back["ok"] is True and back["profile"] == "desk" and back["incumbent_restored"] is True
    assert events == ["evict", ("restore", snap)]
    assert ctrl.status()["telemetry"]["total_mib"] == 16303


def test_refuses_when_voice_active_lane_held_or_fullscreen_true_or_unknown():
    for kwargs, expected_reason in (
        ({"voice": True}, "voice_priority_active"),
        ({"lanes": ["media"]}, "gpu_lane_held"),
        ({"fullscreen": True}, "fullscreen_active_or_unknown"),
        ({"fullscreen": None}, "fullscreen_active_or_unknown"),
        ({"fullscreen": "unknown"}, "fullscreen_active_or_unknown"),
    ):
        ctrl, events, _ = _controller(**kwargs)
        res = ctrl.switch("play")
        assert res["ok"] is False and res["reason"] == expected_reason
        assert ctrl.current_profile == "desk" and events == []


def test_evict_error_triggers_exact_restore_and_keeps_desk():
    class _UnloadedError(RuntimeError):
        unloaded_incumbent = True

    ctrl, events, snap = _controller(evict_err=_UnloadedError("llama-swap down"))
    res = ctrl.switch("play")
    assert res["ok"] is False and res["restored_on_error"] is True
    assert ctrl.current_profile == "desk"
    assert events == ["evict", ("restore", snap)]

    # Generic error when incumbent was NOT unloaded must NOT trigger restore.
    ctrl2, events2, _ = _controller(evict_err=RuntimeError("pre-evict fail"))
    res2 = ctrl2.switch("play")
    assert res2["ok"] is False and res2["restored_on_error"] is False
    assert events2 == ["evict"]


def test_default_controller_enforces_lanes_tenant_lock_and_exact_incumbent(tmp_path, monkeypatch):
    import contextlib
    from scaffold.gateway import big_model, vram_swap

    monkeypatch.setattr(big_model, "declaration", lambda: ({"data_path": str(tmp_path)}, None))
    monkeypatch.setattr(rp, "foreground_fullscreen", lambda: False)
    monkeypatch.setattr(rp, "is_voice_priority_active", lambda: False)
    monkeypatch.setattr(rp, "sample_device_vram", lambda: {"used_mib": 1000, "total_mib": 16303, "free_mib": 15303})

    calls = []
    lock_depth = [0]

    @contextlib.contextmanager
    def fake_lock():
        lock_depth[0] += 1
        calls.append("lock_enter")
        try:
            yield
        finally:
            calls.append("lock_exit")
            lock_depth[0] -= 1

    monkeypatch.setattr(rp, "tenant_lock", fake_lock)
    monkeypatch.setattr(rp, "_check_lanes", lambda: calls.append(("check_lanes", lock_depth[0])))
    monkeypatch.setattr(rp, "unload_lmstudio", lambda: calls.append(("unload_lms", lock_depth[0])) or "unloaded")
    monkeypatch.setattr(rp, "unload_llama_swap", lambda: calls.append(("unload_swap", lock_depth[0])) or b"ok")
    monkeypatch.setattr(rp, "restore_lmstudio", lambda **kw: calls.append(("restore_lms", lock_depth[0], kw)) or "ok")

    # 1. Held lane file refuses before evicting.
    lane_file = tmp_path / "hexgenie-media-lane.json"
    lane_file.write_text("{}", encoding="utf-8")
    ctrl = ResourceProfileController()
    busy_lane = ctrl.switch("play")
    assert busy_lane["ok"] is False and busy_lane["reason"] == "gpu_lane_held"
    assert calls == []
    lane_file.unlink()

    # 2. GpuBusy from tenant_lock or unload_lmstudio (different model) refuses and NEVER restores gpt-oss-20b.
    monkeypatch.setattr(rp, "unload_lmstudio", lambda: (_ for _ in ()).throw(vram_swap.GpuBusy("other model")))
    busy_model = ctrl.switch("play")
    assert busy_model["ok"] is False and busy_model["reason"] == "gpu_lane_held"
    assert busy_model["restored_on_error"] is False
    assert not any(c[0] == "restore_lms" for c in calls if isinstance(c, tuple))

    calls.clear()

    @contextlib.contextmanager
    def busy_lock():
        raise vram_swap.GpuBusy("locked elsewhere")
        yield  # pragma: no cover

    monkeypatch.setattr(rp, "tenant_lock", busy_lock)
    assert ctrl.switch("play")["reason"] == "gpu_lane_held"
    assert calls == []

    # 3. Empty LM Studio (had_incumbent=False) does NOT load gpt-oss-20b on return to desk.
    monkeypatch.setattr(rp, "tenant_lock", fake_lock)
    monkeypatch.setattr(rp, "unload_lmstudio", lambda: False)
    to_play_empty = ctrl.switch("play")
    assert to_play_empty["ok"] is True and to_play_empty["incumbent_saved"] is False
    back_empty = ctrl.switch("desk")
    assert back_empty["ok"] is True and back_empty["incumbent_restored"] is False
    assert not any(isinstance(c, tuple) and c[0] == "restore_lms" for c in calls)

    # 4. Loaded incumbent + unload_llama_swap failure restores inside tenant_lock.
    calls.clear()
    monkeypatch.setattr(rp, "unload_lmstudio", lambda: "unloaded")
    monkeypatch.setattr(rp, "unload_llama_swap", lambda: (_ for _ in ()).throw(RuntimeError("swap down")))
    mid_fail = ctrl.switch("play")
    assert mid_fail["ok"] is False and mid_fail["restored_on_error"] is True
    assert any(isinstance(c, tuple) and c[0] == "restore_lms" and c[1] == 1 for c in calls)

    # 5. Loaded incumbent play -> desk restores under tenant_lock + _check_lanes (and checks lms ps first).
    calls.clear()
    monkeypatch.setattr(rp, "unload_llama_swap", lambda: b"ok")
    monkeypatch.setattr(vram_swap, "_run_lms", lambda *args: "[]")
    assert ctrl.switch("play")["incumbent_saved"] is True
    calls.clear()
    assert ctrl.switch("desk")["incumbent_restored"] is True
    assert ("check_lanes", 1) in calls
    assert any(isinstance(c, tuple) and c[0] == "restore_lms" and c[1] == 1 for c in calls)

    # 5b. Returning to desk when matching incumbent (incl. variant & flags) is already loaded skips duplicate lms load.
    assert ctrl.switch("play")["incumbent_saved"] is True
    calls.clear()
    monkeypatch.setattr(
        vram_swap,
        "_run_lms",
        lambda *args: (
            '[{"identifier":"openai/gpt-oss-20b","modelKey":"openai/gpt-oss-20b",'
            '"selectedVariant":"openai/gpt-oss-20b@mxfp4","contextLength":8192,'
            '"parallel":4,"ttlMs":null,"engineConfigFileEnabled":false}]'
        ),
    )
    assert ctrl.switch("desk")["ok"] is True
    assert not any(isinstance(c, tuple) and c[0] == "restore_lms" for c in calls)

    # 5c. Returning to desk when a different model is loaded refuses with gpu_lane_held.
    assert ctrl.switch("play")["incumbent_saved"] is True
    calls.clear()
    monkeypatch.setattr(
        vram_swap,
        "_run_lms",
        lambda *args: '[{"identifier":"other/model","contextLength":4096,"parallel":1}]',
    )
    diff_res = ctrl.switch("desk")
    assert diff_res["ok"] is False and diff_res["reason"] == "gpu_lane_held"
    assert not any(isinstance(c, tuple) and c[0] == "restore_lms" for c in calls)

    # 5d. Same identifier with wrong selectedVariant refuses with gpu_lane_held.
    monkeypatch.setattr(
        vram_swap,
        "_run_lms",
        lambda *args: (
            '[{"identifier":"openai/gpt-oss-20b","modelKey":"openai/gpt-oss-20b",'
            '"selectedVariant":"openai/gpt-oss-20b@q4_k_m","contextLength":8192,'
            '"parallel":4,"ttlMs":null,"engineConfigFileEnabled":false}]'
        ),
    )
    var_res = ctrl.switch("desk")
    assert var_res["ok"] is False and var_res["reason"] == "gpu_lane_held"
    assert not any(isinstance(c, tuple) and c[0] == "restore_lms" for c in calls)


def test_unknown_or_erroring_voice_and_lane_probes_fail_closed():
    def _boom():
        raise RuntimeError("probe failed")

    for bad_voice in (lambda: None, lambda: "yes", _boom):
        ctrl = ResourceProfileController(
            voice_active_fn=bad_voice,
            held_lanes_fn=lambda: [],
            fullscreen_state_fn=lambda: False,
            snapshot_incumbent_fn=lambda: None,
            evict_fn=lambda: {"had_incumbent": False},
            restore_fn=lambda _s: "ok",
            telemetry_reader_fn=lambda: None,
        )
        res = ctrl.switch("play")
        assert res["ok"] is False and res["reason"] == "voice_priority_unknown"

    for bad_lanes in (lambda: None, lambda: "busy", _boom):
        ctrl = ResourceProfileController(
            voice_active_fn=lambda: False,
            held_lanes_fn=bad_lanes,
            fullscreen_state_fn=lambda: False,
            snapshot_incumbent_fn=lambda: None,
            evict_fn=lambda: {"had_incumbent": False},
            restore_fn=lambda _s: "ok",
            telemetry_reader_fn=lambda: None,
        )
        res = ctrl.switch("play")
        assert res["ok"] is False and res["reason"] == "gpu_lane_held"
