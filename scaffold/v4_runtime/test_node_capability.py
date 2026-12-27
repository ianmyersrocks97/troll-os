"""Unit tests for scaffold.v4_runtime.node_capability (K1)."""
from __future__ import annotations

import itertools
import math

import pytest

from scaffold.v4_runtime.node_capability import (
    HARDWARE_TESTED,
    LOW_BATTERY_PCT,
    HysteresisConfig,
    NodeReport,
    VisualModeState,
    advise_mesh_duties,
    battery_penalty,
    choose_preferred_worker,
    compute_inference_score,
    compute_render_score,
    select_visual_mode,
    should_offload_task,
    validate_report_payload,
)


def _node(
    device_id: str,
    *,
    device_role: str = "worker_node",
    vram_gb: float = 0.0,
    ram_gb: float = 16.0,
    cpu_cores: int = 8,
    disk_free_gb: float = 200.0,
    has_screen: bool = True,
    is_mobile: bool = False,
    is_wearable: bool = False,
    battery_pct: float | None = None,
    gpu_norm: float | None = None,
    cpu_norm: float | None = None,
    mem_headroom_norm: float | None = None,
    thermal_penalty: float = 0.0,
    measured_compute_score: float | None = None,
    fresh: bool = True,
    paired: bool = True,
) -> NodeReport:
    return NodeReport(
        device_id=device_id,
        device_role=device_role,
        vram_gb=vram_gb,
        ram_gb=ram_gb,
        cpu_cores=cpu_cores,
        disk_free_gb=disk_free_gb,
        has_screen=has_screen,
        is_mobile=is_mobile,
        is_wearable=is_wearable,
        battery_pct=battery_pct,
        gpu_norm=gpu_norm,
        cpu_norm=cpu_norm,
        mem_headroom_norm=mem_headroom_norm,
        thermal_penalty=thermal_penalty,
        measured_compute_score=measured_compute_score,
        fresh=fresh,
        paired=paired,
    )


def test_battery_zero_is_critical_not_mains() -> None:
    # Regression for blueprint bug `(battery_pct or 100)` treating 0% as healthy.
    assert battery_penalty(None) == 0.0
    assert battery_penalty(100.0) == 0.0
    assert battery_penalty(LOW_BATTERY_PCT) == 0.0
    assert battery_penalty(1.0) > 0.9
    assert battery_penalty(0.0) == 1.0

    watch_zero = _node("watch-1", device_role="phone_companion", is_mobile=True, is_wearable=True, battery_pct=0.0)
    watch_one = _node("watch-1", device_role="phone_companion", is_mobile=True, is_wearable=True, battery_pct=1.0)
    watch_ok = _node("watch-1", device_role="phone_companion", is_mobile=True, is_wearable=True, battery_pct=30.0)
    watch_mains = _node("watch-1", device_role="phone_companion", is_mobile=True, is_wearable=True, battery_pct=None)

    assert select_visual_mode(watch_zero).still_profile == "minimal_glyph"
    assert select_visual_mode(watch_one).still_profile == "minimal_glyph"
    assert select_visual_mode(watch_ok).still_profile == "code_driven_ui"
    assert select_visual_mode(watch_mains).still_profile == "code_driven_ui"

    # Immediate switch to minimal_glyph with no dwell delay when watch drops below 30%.
    prev = VisualModeState(mode="still", still_profile="code_driven_ui")
    dropped = select_visual_mode(watch_zero, prev_state=prev, now_s=1.0)
    assert dropped.mode == "still"
    assert dropped.still_profile == "minimal_glyph"


def test_validation_rejects_bad_values_and_unknown_keys() -> None:
    base = {
        "vram_gb": 16.0,
        "ram_gb": 32.0,
        "cpu_cores": 12,
        "disk_free_gb": 500.0,
        "has_screen": True,
        "is_mobile": False,
    }
    ok = validate_report_payload(base)
    assert ok["battery_pct"] is None
    assert ok["is_wearable"] is False

    for bad in (
        {**base, "extra": 1},
        {**base, "vram_gb": float("nan")},
        {**base, "vram_gb": float("inf")},
        {**base, "vram_gb": 1e9},
        {**base, "vram_gb": -1.0},
        {**base, "ram_gb": True},
        {**base, "cpu_cores": 0},
        {**base, "cpu_cores": False},
        {**base, "cpu_cores": 2.5},
        {**base, "disk_free_gb": -0.1},
        {**base, "has_screen": 1},
        {**base, "battery_pct": -0.01},
        {**base, "battery_pct": 100.01},
        {**base, "battery_pct": float("nan")},
        {**base, "gpu_norm": 1.5},
        {**base, "thermal_penalty": -0.2},
        {**base, "device_role": "super_admin"},
    ):
        with pytest.raises(ValueError):
            validate_report_payload(bad)

    with pytest.raises(ValueError):
        _node("bad", vram_gb=float("nan"))

    # M3: huge int overflows and mixed-type unknown keys raise ValueError, not OverflowError/TypeError.
    with pytest.raises(ValueError):
        validate_report_payload({**base, "vram_gb": 10**400})
    with pytest.raises(ValueError):
        validate_report_payload({1: "x", **base})  # type: ignore[dict-item]
    with pytest.raises(ValueError):
        advise_mesh_duties([_node("pc")], owner_overrides={1: "pc"})  # type: ignore[dict-item]


def test_split_render_and_compute_scores() -> None:
    headless_gpu = _node("srv", vram_gb=24.0, has_screen=False, measured_compute_score=0.92)
    assert compute_render_score(headless_gpu) == (None, "headless")
    assert compute_inference_score(headless_gpu) == (0.92, "measured")

    unmeasured_pc = _node("pc", vram_gb=16.0, ram_gb=64.0, cpu_cores=16, gpu_norm=0.9, cpu_norm=0.8, mem_headroom_norm=0.7)
    r_score, r_src = compute_render_score(unmeasured_pc)
    assert r_src == "measured"
    assert r_score == pytest.approx(0.45 * 0.9 + 0.25 * 0.8 + 0.30 * 0.7)
    assert compute_inference_score(unmeasured_pc) == (None, "unmeasured")


def test_duty_advice_solves_all_c1_edge_cases() -> None:
    # 1. Solo PC gets BRAIN + BODY + FACE.
    solo = advise_mesh_duties([_node("pc", device_role="local_host", vram_gb=16.0, ram_gb=64.0)])
    assert solo["authority"] == "coordinator_advisory"
    assert solo["hardware_tested"] is HARDWARE_TESTED is False
    assert solo["assignments"]["pc"]["duties"] == ["BRAIN", "BODY", "FACE"]

    # 2. PC + headless server: PC keeps FACE (never zero FACEs).
    pc_srv = advise_mesh_duties([
        _node("pc", device_role="local_host", vram_gb=16.0, ram_gb=64.0, has_screen=True),
        _node("srv", device_role="worker_node", vram_gb=0.0, ram_gb=128.0, disk_free_gb=4000.0, has_screen=False),
    ])
    assert pc_srv["brain_device_id"] == "pc"  # GPU PC beats 128 GB GPU-less server!
    assert pc_srv["body_device_id"] == "srv"
    assert "FACE" in pc_srv["assignments"]["pc"]["duties"]
    assert pc_srv["assignments"]["srv"]["visual_mode"] == "headless"

    # 3. PC + watch: PC keeps FACE (watch never forces PC headless), watch never BODY/BRAIN.
    pc_watch = advise_mesh_duties([
        _node("pc", device_role="local_host", vram_gb=16.0, ram_gb=64.0, has_screen=True),
        _node("watch", device_role="phone_companion", is_mobile=True, is_wearable=True, battery_pct=20.0),
    ])
    assert pc_watch["brain_device_id"] == "pc"
    assert pc_watch["body_device_id"] == "pc"
    assert "FACE" in pc_watch["assignments"]["pc"]["duties"]
    assert pc_watch["assignments"]["watch"]["duties"] == ["FACE"]
    assert pc_watch["assignments"]["watch"]["visual_mode"] == "still"
    assert pc_watch["assignments"]["watch"]["still_profile"] == "minimal_glyph"

    # 4. PC + phone (at 80% AND at 0% battery): phone is never BODY/BRAIN (D14) and never forces PC headless (I3).
    for phone_batt in (80.0, 0.0):
        pc_phone = advise_mesh_duties([
            _node("pc", device_role="local_host", vram_gb=16.0, ram_gb=32.0, disk_free_gb=100.0, has_screen=True),
            _node(
                "phone",
                device_role="phone_companion",
                is_mobile=True,
                ram_gb=64.0,
                disk_free_gb=9000.0,
                vram_gb=64.0,
                battery_pct=phone_batt,
            ),
        ])
        assert pc_phone["brain_device_id"] == "pc"
        assert pc_phone["body_device_id"] == "pc"
        assert "FACE" in pc_phone["assignments"]["pc"]["duties"]
        assert pc_phone["assignments"]["pc"]["visual_mode"] != "headless"
        assert pc_phone["assignments"]["phone"]["duties"] == ["FACE"]

    # 4a. Paired phone_companion reporting is_mobile=False still cannot force PC headless.
    pc_phone_spoof_mobile = advise_mesh_duties([
        _node("pc", device_role="local_host", vram_gb=16.0, ram_gb=32.0, disk_free_gb=100.0, has_screen=True),
        _node(
            "phone-nonmobile",
            device_role="phone_companion",
            is_mobile=False,
            is_wearable=False,
            has_screen=True,
            vram_gb=8.0,
            ram_gb=16.0,
            cpu_cores=8,
            battery_pct=100.0,
        ),
    ])
    assert pc_phone_spoof_mobile["brain_device_id"] == "pc"
    assert pc_phone_spoof_mobile["body_device_id"] == "pc"
    assert pc_phone_spoof_mobile["assignments"]["pc"]["duties"] == ["BRAIN", "BODY", "FACE"]
    assert pc_phone_spoof_mobile["assignments"]["pc"]["visual_mode"] != "headless"
    assert pc_phone_spoof_mobile["assignments"]["phone-nonmobile"]["duties"] == ["FACE"]

    # 4b. Stale paired screened node never gets active FACE (I4).
    stale_only = advise_mesh_duties([
        _node("stale-laptop", device_role="worker_node", vram_gb=4.0, ram_gb=16.0, has_screen=True, fresh=False),
    ])
    assert stale_only["assignments"]["stale-laptop"]["duties"] == []

    # 4c. Tiny GPU VRAM (< 4 GB) does not beat 128 GB GPU-less server for BRAIN (M6).
    tiny_gpu = advise_mesh_duties([
        _node("tiny", device_role="local_host", vram_gb=0.1, ram_gb=16.0, has_screen=True),
        _node("big-cpu", device_role="worker_node", vram_gb=0.0, ram_gb=128.0, disk_free_gb=4000.0, has_screen=False),
    ])
    assert tiny_gpu["brain_device_id"] == "big-cpu"

    # 4d. Withholding remote BRAIN/BODY when local_report is absent (I2).
    remote_only = advise_mesh_duties(
        [_node("laptop", device_role="worker_node", vram_gb=8.0, ram_gb=32.0, has_screen=True)],
        allow_remote_brain_body=False,
    )
    assert remote_only["brain_device_id"] is None
    assert remote_only["body_device_id"] is None
    assert "local_report absent" in remote_only["advisory_note"]
    assert remote_only["assignments"]["laptop"]["duties"] == ["FACE"]
    assert remote_only["assignments"]["laptop"]["visual_mode"] != "headless"

    # 5. PC + laptop: PC may advise headless BRAIN while laptop holds BODY + FACE.
    pc_laptop = advise_mesh_duties([
        _node("pc", device_role="local_host", vram_gb=16.0, ram_gb=64.0, has_screen=True),
        _node("laptop", device_role="worker_node", vram_gb=4.0, ram_gb=16.0, disk_free_gb=1000.0, has_screen=True),
    ])
    assert pc_laptop["brain_device_id"] == "pc"
    assert pc_laptop["body_device_id"] == "laptop"
    assert pc_laptop["assignments"]["pc"]["visual_mode"] == "headless"
    assert "FACE" not in pc_laptop["assignments"]["pc"]["duties"]
    assert pc_laptop["assignments"]["laptop"]["duties"] == ["BODY", "FACE"]

    # 6. Duplicate device_id rejected.
    with pytest.raises(ValueError, match="duplicate"):
        advise_mesh_duties([_node("dup"), _node("dup")])


def test_duty_advice_is_permutation_invariant_for_identical_nodes() -> None:
    nodes = [
        _node("node-c", vram_gb=8.0, ram_gb=32.0, cpu_cores=8, disk_free_gb=500.0),
        _node("node-a", vram_gb=8.0, ram_gb=32.0, cpu_cores=8, disk_free_gb=500.0),
        _node("node-b", vram_gb=8.0, ram_gb=32.0, cpu_cores=8, disk_free_gb=500.0),
    ]
    baseline = advise_mesh_duties(nodes)
    assert baseline["brain_device_id"] == "node-a"
    assert baseline["body_device_id"] == "node-b"
    for perm in itertools.permutations(nodes):
        out = advise_mesh_duties(list(perm))
        assert out["brain_device_id"] == baseline["brain_device_id"]
        assert out["body_device_id"] == baseline["body_device_id"]
        assert out["assignments"] == baseline["assignments"]


def test_hysteresis_deadband_and_dwell_prevent_flapping() -> None:
    cfg = HysteresisConfig(full_min=0.75, compact_min=0.45, poses_min=0.20, deadband=0.05, dwell_s=30.0)

    def make_score(val: float) -> NodeReport:
        return _node("n1", gpu_norm=val, cpu_norm=val, mem_headroom_norm=val)

    # Initial entry into full at 0.80.
    s0 = select_visual_mode(make_score(0.80), now_s=0.0, config=cfg)
    assert s0.mode == "full"

    # Drop into deadband (0.72 >= 0.75 - 0.05 = 0.70): holds full with no pending switch.
    s1 = select_visual_mode(make_score(0.72), prev_state=s0, now_s=10.0, config=cfg)
    assert s1.mode == "full"
    assert s1.pending_mode is None

    # Drop below deadband (0.69 < 0.70): starts dwell timer, still holds full.
    s2 = select_visual_mode(make_score(0.69), prev_state=s1, now_s=20.0, config=cfg)
    assert s2.mode == "full"
    assert s2.pending_mode == "compact"
    assert s2.pending_since_s == 20.0

    # Bounce back above deadband before dwell finishes: cancels pending switch.
    s3 = select_visual_mode(make_score(0.71), prev_state=s2, now_s=35.0, config=cfg)
    assert s3.mode == "full"
    assert s3.pending_mode is None

    # Sustained drop past dwell_s transitions cleanly.
    s4 = select_visual_mode(make_score(0.69), prev_state=s3, now_s=40.0, config=cfg)
    s5 = select_visual_mode(make_score(0.69), prev_state=s4, now_s=69.9, config=cfg)
    assert s5.mode == "full"
    s6 = select_visual_mode(make_score(0.69), prev_state=s5, now_s=70.0, config=cfg)
    assert s6.mode == "compact"
    assert s6.pending_mode is None


def test_offload_unit_safety_and_data_class_gating() -> None:
    # Charter §5.1 (W4-1): P2 (public) offloads when faster.
    # Exact unit check: 150,000 bytes at 100,000,000 bps = 0.012 s.
    res = should_offload_task(
        data_class="P2",
        bytes_up=150_000,
        bytes_down=0,
        bits_per_s=100_000_000.0,
        rtt_s=0.002,
        setup_s=0.005,
        queue_remote_s=0.0,
        load_remote_s=0.0,
        run_remote_s=0.100,
        queue_local_s=0.0,
        load_local_s=0.0,
        run_local_s=0.500,
        margin_s=0.05,
    )
    assert res["transfer_s"] == pytest.approx(0.012)
    assert res["t_remote_s"] == pytest.approx(0.119)
    assert res["t_local_s"] == pytest.approx(0.500)
    assert res["offload"] is True

    # Data classes forbidden from leaving local PC (P0, untagged, speech, sensor, private, secret, P1 without opt-in, unknown).
    for cls in ("P0", "p0", "", "   ", None, "speech", "sensor", "private", "secret", "P1", "unknown"):
        blocked = should_offload_task(
            data_class=cls,  # type: ignore[arg-type]
            bytes_up=100,
            bytes_down=100,
            bits_per_s=100_000_000.0,
            rtt_s=0.001,
            setup_s=0.001,
            queue_remote_s=0.0,
            load_remote_s=0.0,
            run_remote_s=0.01,
            queue_local_s=0.0,
            load_local_s=0.0,
            run_local_s=10.0,
        )
        assert blocked["offload"] is False, (cls, blocked)

    # P1 with explicit owner opt-in offloads when faster; P0 never offloads even with allow_p1_offload=True.
    p1_opt_in = should_offload_task(
        data_class="P1",
        bytes_up=100,
        bytes_down=100,
        bits_per_s=100_000_000.0,
        rtt_s=0.001,
        setup_s=0.001,
        queue_remote_s=0.0,
        load_remote_s=0.0,
        run_remote_s=0.01,
        queue_local_s=0.0,
        load_local_s=0.0,
        run_local_s=10.0,
        allow_p1_offload=True,
    )
    assert p1_opt_in["offload"] is True

    # Non-boolean allow_p1_offload values (e.g. "false", "true", 1, [True]) never authorize P1 offload.
    for bad_flag in ("false", "true", 1, [True]):
        denied = should_offload_task(
            data_class="P1",
            bytes_up=100,
            bytes_down=100,
            bits_per_s=100_000_000.0,
            rtt_s=0.001,
            setup_s=0.001,
            queue_remote_s=0.0,
            load_remote_s=0.0,
            run_remote_s=0.01,
            queue_local_s=0.0,
            load_local_s=0.0,
            run_local_s=10.0,
            allow_p1_offload=bad_flag,  # type: ignore[arg-type]
        )
        assert denied["offload"] is False
        assert denied["reason"] == "p1_offload_not_allowed"

    p0_never = should_offload_task(
        data_class="P0",
        bytes_up=100,
        bytes_down=100,
        bits_per_s=100_000_000.0,
        rtt_s=0.001,
        setup_s=0.001,
        queue_remote_s=0.0,
        load_remote_s=0.0,
        run_remote_s=0.01,
        queue_local_s=0.0,
        load_local_s=0.0,
        run_local_s=10.0,
        allow_p1_offload=True,
    )
    assert p0_never["offload"] is False
    assert p0_never["reason"] == "disallowed_data_class:p0"

    # Unknown / zero / NaN terms must stay local.
    for kw in (
        {"bits_per_s": 0.0},
        {"bits_per_s": None},
        {"rtt_s": None},
        {"queue_remote_s": float("nan")},
        {"bits_per_s": 10**400},
        {"bytes_up": 10**400},
        {"run_local_s": 1.7e308, "load_local_s": 1.7e308},
        {"run_local_s": -1.0},
    ):
        params = dict(
            data_class="P2",
            bytes_up=1000,
            bytes_down=1000,
            bits_per_s=100_000_000.0,
            rtt_s=0.002,
            setup_s=0.005,
            queue_remote_s=0.0,
            load_remote_s=0.0,
            run_remote_s=0.1,
            queue_local_s=0.0,
            load_local_s=0.0,
            run_local_s=1.0,
        )
        params.update(kw)
        out = should_offload_task(**params)
        assert out["offload"] is False

    # Worker selection skips stale/mobile/wearable and breaks ties deterministically by worker_id.
    cands = [
        {"worker_id": "w-stale", "fresh": False, "bits_per_s": 1e9, "rtt_s": 0.001, "setup_s": 0.001, "queue_remote_s": 0.0, "load_remote_s": 0.0, "run_remote_s": 0.01},
        {"worker_id": "w-phone", "is_mobile": True, "device_role": "phone_companion", "bits_per_s": 1e9, "rtt_s": 0.001, "setup_s": 0.001, "queue_remote_s": 0.0, "load_remote_s": 0.0, "run_remote_s": 0.01},
        {"worker_id": "w-b", "bits_per_s": 1e8, "rtt_s": 0.002, "setup_s": 0.002, "queue_remote_s": 0.0, "load_remote_s": 0.0, "run_remote_s": 0.1},
        {"worker_id": "w-a", "bits_per_s": 1e8, "rtt_s": 0.002, "setup_s": 0.002, "queue_remote_s": 0.0, "load_remote_s": 0.0, "run_remote_s": 0.1},
    ]
    pick = choose_preferred_worker(
        cands,
        data_class="P2",
        bytes_up=10_000,
        bytes_down=10_000,
        queue_local_s=0.0,
        load_local_s=0.0,
        run_local_s=1.0,
    )
    assert pick["preferred_worker_id"] == "w-a"
    assert math.isfinite(pick["decision"]["t_remote_s"])

    # P0 and untagged never select a remote worker.
    for blocked_cls in ("P0", "", None):
        stay = choose_preferred_worker(
            cands,
            data_class=blocked_cls,  # type: ignore[arg-type]
            bytes_up=10_000,
            bytes_down=10_000,
            queue_local_s=0.0,
            load_local_s=0.0,
            run_local_s=1.0,
            allow_p1_offload=True,
        )
        assert stay["preferred_worker_id"] is None
        assert stay["reason"].startswith("disallowed_data_class:")

    # Non-boolean allow_p1_offload never selects a remote worker for P1.
    for bad_flag in ("false", "true", 1, [True]):
        stay_p1 = choose_preferred_worker(
            cands,
            data_class="P1",
            bytes_up=10_000,
            bytes_down=10_000,
            queue_local_s=0.0,
            load_local_s=0.0,
            run_local_s=1.0,
            allow_p1_offload=bad_flag,  # type: ignore[arg-type]
        )
        assert stay_p1["preferred_worker_id"] is None
        assert stay_p1["reason"] == "p1_offload_not_allowed"
