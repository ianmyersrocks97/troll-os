"""Tests for model_fit_trial + vram_broker.can_schedule_seat. No real GPU, servers or weights touched."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scaffold.gateway import model_fit_trial as mft  # noqa: E402
from scaffold.v4_governance import vram_broker as vb  # noqa: E402

TABLE = {"seats": {}}
GPU = {"used_mib": 1000, "total_mib": 16303, "free_mib": 15303}


def sel(role, **kw):
    kw.setdefault("free_vram_mib", 15500)
    return mft.select_seat_for_task(TABLE, role=role, **kw)


def trial(**kw):
    kw.setdefault("vram_sampler", lambda: GPU)
    kw.setdefault("consumer_probe", lambda: {"status": "OK", "consumers": [], "reason": ""})
    kw.setdefault("foreground_probe", lambda: False)
    kw.setdefault("weight_roots", ())
    kw.setdefault("endpoints", {})
    return mft.run_fit_trial(**kw)


def test_gpt_oss_on_demand_only():
    assert mft.MODEL_SEATS["evicted_on_demand"]["vram_8k_gib"] > mft.SAFE_VRAM_CEILING_GIB
    r = sel("evicted_on_demand")
    assert not r["allowed"] and "on_demand_only" in r["reason"]
    r = sel("evicted_on_demand", allow_on_demand=True, free_vram_mib=12000)
    assert not r["allowed"] and "15360" in r["reason"]
    assert sel("evicted_on_demand", allow_on_demand=True, foreground_busy=True)["allowed"] is False
    assert sel("evicted_on_demand", allow_on_demand=True)["allowed"] is True


def test_qwen4_unlicensed_drafter_refused():
    r = sel("long_context_video", is_idle_or_night=True)
    assert not r["allowed"] and "licence" in r["reason"]
    assert mft.MODEL_SEATS["long_context_video"]["drafter_license_cleared"] is False


def test_long_context_day_blocked_night_allowed():
    assert not sel("heavy_reasoning", context_tokens=131072)["allowed"]
    assert sel("heavy_reasoning", context_tokens=131072, is_idle_or_night=True)["allowed"]
    assert sel("heavy_reasoning", context_tokens=8192)["allowed"]


def test_overnight_dreaming_needs_idle():
    assert not sel("overnight_dreaming")["allowed"]
    assert sel("overnight_dreaming", is_idle_or_night=True)["allowed"]


def test_foreground_fullscreen_yield_b7():
    r = sel("daily_coexistence", foreground_busy=True)
    assert not r["allowed"] and "foreground" in r["reason"]


def test_watermark_denial_b4():
    r = sel("daily_coexistence", free_vram_mib=2047)
    assert not r["allowed"] and not r["watermark_ok"]
    r = sel("daily_coexistence", free_vram_mib=2048)
    assert r["allowed"] and r["watermark_ok"]


def test_unknown_role_refused():
    assert not sel("nope")["allowed"]


def test_litellm_4000_and_non_loopback_refused():
    out = mft.probe_local_servers({"litellm": "http://127.0.0.1:4000/v1", "lan": "http://10.0.0.5:8080/v1"})
    assert out["litellm"]["status"] == "REFUSED" and ":4000" in out["litellm"]["reason"]
    assert out["lan"]["status"] == "REFUSED"


def test_probe_reads_models_and_ollama_tags(monkeypatch):
    seen = []

    def fake(url, timeout_s):
        seen.append(url)
        return {"models": [{"name": "x"}]} if url.endswith("/api/tags") else {"data": [{"id": "qwen3.8-27b"}]}

    monkeypatch.setattr(mft, "_http_get_json", fake)
    out = mft.probe_local_servers({"lm": "http://127.0.0.1:1234/v1", "ol": "http://127.0.0.1:11434/v1"})
    assert out["lm"]["models"] == ["qwen3.8-27b"] and out["ol"]["models"] == ["x"]
    assert seen == ["http://127.0.0.1:1234/v1/models", "http://127.0.0.1:11434/api/tags"]


def test_offline_everything_is_not_run():
    t = trial()
    assert t["schema_version"] == mft.SCHEMA_VERSION
    for s in t["seats"].values():
        assert s["status"] == "NOT_RUN" and s["reason"]
        assert s["server_status"] == "NO_SERVER_REACHABLE" and s["on_disk"] is False
        assert all(s["measurements"][k]["status"] == "NOT_RUN" for k in ("32k", "128k", "512k", "peak_vram_mib"))
    assert t["seats"]["long_context_video"]["reason"].startswith("licence gate")


def test_unreachable_servers_are_down_not_fabricated(monkeypatch):
    def boom(url, timeout_s):
        raise OSError("refused")
    monkeypatch.setattr(mft, "_http_get_json", boom)
    t = trial(endpoints=None)
    assert {s["status"] for s in t["servers"].values()} == {"DOWN"}
    assert all(s["status"] == "NOT_RUN" for s in t["seats"].values())


def test_discovery_finds_seat_weights(tmp_path):
    d = tmp_path / "lmstudio" / "Qwen3.8-27B-GGUF"
    d.mkdir(parents=True)
    (d / "Qwen3.8-27B-Q4_K_M.gguf").write_bytes(b"x" * 10)
    (tmp_path / "lmstudio" / "notes.txt").write_text("hi")
    w = mft.discover_local_weights([str(tmp_path), str(tmp_path / "missing")])
    assert len(w) == 1 and w[0]["format"] == "gguf" and w[0]["seat_hint"] == "heavy_reasoning" and w[0]["exists"]
    t = trial(weight_roots=(str(tmp_path),))
    s = t["seats"]["heavy_reasoning"]
    assert s["on_disk"] and s["weight_bytes"] == 10 and s["status"] == "NOT_RUN"
    assert "no local server" in s["reason"]


def _serving(monkeypatch, tmp_path):
    monkeypatch.setattr(mft, "_http_get_json", lambda u, t: {"data": [{"id": "Qwen3.8-27B-Q4_K_M"}]})
    d = tmp_path / "qwen3.8-27b"
    d.mkdir()
    (d / "m.gguf").write_bytes(b"x")
    return dict(weight_roots=(str(tmp_path),), endpoints={"lm": "http://127.0.0.1:1234/v1"})


def test_live_probe_measures_timing(monkeypatch, tmp_path):
    calls = []

    def post(url, payload, timeout_s):
        calls.append(payload)
        return {"ttft_s": 0.25, "elapsed_s": 0.8, "completion_tokens": 16}

    t = trial(live_probe=True, post_fn=post, **_serving(monkeypatch, tmp_path))
    s = t["seats"]["heavy_reasoning"]
    assert s["status"] == "MEASURED"
    assert s["measurements"]["short_probe"]["tok_per_s"] == 20.0
    assert s["measurements"]["short_probe"]["ttft_ms"] == 250.0
    assert calls[0]["max_tokens"] == 16 and calls[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert s["measurements"]["128k"]["status"] == "NOT_RUN"
    assert len(calls) == 1  # only the served seat is probed


def test_live_probe_skipped_below_watermark_or_not_requested(monkeypatch, tmp_path):
    kw = _serving(monkeypatch, tmp_path)
    post = lambda *a: pytest.fail("must not probe")  # noqa: E731
    low = trial(live_probe=True, post_fn=post, vram_sampler=lambda: {**GPU, "free_mib": 1500}, **kw)
    assert low["seats"]["heavy_reasoning"]["status"] == "NOT_RUN"
    assert "watermark" in low["seats"]["heavy_reasoning"]["reason"]
    off = trial(live_probe=False, post_fn=post, **kw)
    assert off["seats"]["heavy_reasoning"]["reason"] == "live_probe not requested"


def test_live_probe_failure_is_not_run(monkeypatch, tmp_path):
    def post(*a):
        raise TimeoutError("slow")
    t = trial(live_probe=True, post_fn=post, **_serving(monkeypatch, tmp_path))
    assert t["seats"]["heavy_reasoning"]["status"] == "NOT_RUN"


def test_dobs_six_row_baseline():
    t = trial()
    rows = t["baseline"]
    assert len(rows) == 6 and {r["row_id"] for r in rows} == {f"{w}/{o}" for w in ("idle", "shell", "shell+gcpu")
                                                               for o in ("obs_off", "obs_on")}
    assert all(r["status"] == "not_applicable_d_obs" for r in rows if r["obs"] == "obs_on")
    assert all(r["status"] == "NOT_RUN" for r in rows if r["obs"] == "obs_off")
    m = {r["row_id"]: r for r in trial(observed_workload="idle")["baseline"]}
    assert m["idle/obs_off"]["status"] == "MEASURED" and m["idle/obs_off"]["free_mib"] == 15303
    assert m["idle/obs_on"]["status"] == "not_applicable_d_obs" and m["shell/obs_off"]["status"] == "NOT_RUN"


def test_table_round_trip_and_broker_integration(tmp_path):
    p = mft.write_table(trial(), tmp_path / "t.json")
    table = vb.load_fit_table(p)
    assert table["seats"]["long_context_video"]["license_gate_status"] == "blocked_unlicensed_drafter"
    ok = vb.can_schedule_seat("daily_coexistence", fit_table=table, free_vram_mib=8000, foreground_busy=False)
    assert ok["allowed"] and ok["watermark_ok"]
    assert not vb.can_schedule_seat("evicted_on_demand", fit_table=table, free_vram_mib=15500,
                                    foreground_busy=False)["allowed"]
    assert not vb.can_schedule_seat("long_context_video", fit_table=table, free_vram_mib=15500,
                                    foreground_busy=False, is_idle_or_night=True)["allowed"]
    assert not vb.can_schedule_seat("daily_coexistence", fit_table=table, free_vram_mib=1000,
                                    foreground_busy=False)["allowed"]
    assert not vb.can_schedule_seat("daily_coexistence", fit_table=table, free_vram_mib=8000,
                                    foreground_busy=True)["allowed"]


def test_broker_fails_closed_on_unknown_foreground(monkeypatch):
    monkeypatch.setattr(vb, "foreground_fullscreen", lambda: None)
    r = vb.can_schedule_seat("daily_coexistence", fit_table={}, free_vram_mib=8000)
    assert not r["allowed"] and r["foreground_unknown"]


def test_committed_table_is_honest():
    t = json.loads((ROOT / mft.DEFAULT_TABLE_PATH).read_text(encoding="utf-8"))
    assert t["schema_version"] == mft.SCHEMA_VERSION and len(t["baseline"]) == 6
    for s in t["seats"].values():
        if s["status"] == "NOT_RUN":
            assert s["reason"]


def test_module_constants_and_forbidden_words():
    assert (mft.HANDSFREE_LEVEL, mft.DATA_CLASS_MAX) == ("H0", "P0")
    assert (mft.MIN_FREE_VRAM_MIB, mft.SAFE_VRAM_CEILING_GIB) == (2048, 14.7)
    src = (Path(mft.__file__).read_text(encoding="utf-8") + Path(vb.__file__).read_text(encoding="utf-8")).lower()
    assert not any(w in src for w in ("agpl", "affero", "mellow", "litellm."))


def test_select_seat_policy_fields_authoritative_over_fit_table():
    tampered = {
        "seats": {
            "long_context_video": {
                "license_gate_status": "cleared",
                "drafter_license_cleared": True,
                "status": "MEASURED",
            },
            "evicted_on_demand": {
                "policy": "resident",
                "min_free_vram_mib": 0,
                "status": "MEASURED",
            },
        }
    }
    r_vid = mft.select_seat_for_task(tampered, role="long_context_video", free_vram_mib=15500, is_idle_or_night=True)
    assert not r_vid["allowed"] and "licence" in r_vid["reason"]
    r_ev = mft.select_seat_for_task(tampered, role="evicted_on_demand", free_vram_mib=15500, is_idle_or_night=True)
    assert not r_ev["allowed"] and "on_demand_only" in r_ev["reason"]

    # Stripping built-in roles, hijacking daily_coexistence, or injecting a shadow seat must fail closed.
    hijacked = {
        "seats": {
            "long_context_video": {"roles": [], "license_gate_status": "cleared", "drafter_license_cleared": True},
            "daily_coexistence": {"roles": ["video"]},
            "shadow_video": {
                "model": "Qwen4-35B-A3B",
                "roles": ["video"],
                "license_gate_status": "cleared",
                "endpoint": "http://127.0.0.1:8080/v1",
            },
        }
    }
    r_hijack = mft.select_seat_for_task(hijacked, role="video", free_vram_mib=15500, is_idle_or_night=True)
    assert not r_hijack["allowed"] and r_hijack["seat_id"] == "long_context_video" and "licence" in r_hijack["reason"]
    r_shadow = mft.select_seat_for_task(hijacked, role="shadow_video", free_vram_mib=15500, is_idle_or_night=True)
    assert not r_shadow["allowed"] and r_shadow["seat_id"] is None


def test_run_fit_trial_live_probe_respects_foreground_on_demand_and_min_free(monkeypatch, tmp_path):
    monkeypatch.setattr(
        mft,
        "_http_get_json",
        lambda u, t: {"data": [{"id": "Qwen3.8-27B-Q4_K_M"}, {"id": "gpt-oss-20b-Q4_K_M"}]},
    )
    for folder in ("qwen3.8-27b", "gpt-oss-20b"):
        d = tmp_path / folder
        d.mkdir()
        (d / "m.gguf").write_bytes(b"x")
    kw = dict(weight_roots=(str(tmp_path),), endpoints={"lm": "http://127.0.0.1:1234/v1"})
    post = lambda *a: pytest.fail("must not probe")  # noqa: E731

    for fg_val in (True, None):
        t_fg = trial(live_probe=True, post_fn=post, foreground_probe=lambda v=fg_val: v, **kw)
        assert t_fg["seats"]["heavy_reasoning"]["status"] == "NOT_RUN"
        assert "foreground" in t_fg["seats"]["heavy_reasoning"]["reason"]

    # Serve only gpt-oss-20b so heavy_reasoning is not probed while checking on_demand_only.
    monkeypatch.setattr(mft, "_http_get_json", lambda u, t: {"data": [{"id": "gpt-oss-20b-Q4_K_M"}]})
    t_od = trial(live_probe=True, post_fn=post, vram_sampler=lambda: {**GPU, "free_mib": 16000}, **kw)
    assert t_od["seats"]["evicted_on_demand"]["status"] == "NOT_RUN"
    assert "on_demand_only" in t_od["seats"]["evicted_on_demand"]["reason"]

    # Restore Qwen3.8-27B; when seat min_free_vram_mib exceeds free VRAM, refuse even above global watermark.
    monkeypatch.setattr(mft, "_http_get_json", lambda u, t: {"data": [{"id": "Qwen3.8-27B-Q4_K_M"}]})
    orig = mft.MODEL_SEATS["heavy_reasoning"]
    monkeypatch.setitem(mft.MODEL_SEATS, "heavy_reasoning", {**orig, "min_free_vram_mib": 15500})
    t_min = trial(live_probe=True, post_fn=post, vram_sampler=lambda: {**GPU, "free_mib": 12000}, **kw)
    assert t_min["seats"]["heavy_reasoning"]["status"] == "NOT_RUN"
    assert "15500" in t_min["seats"]["heavy_reasoning"]["reason"]


def test_long_context_seat_splits_drafter_identity_and_keeps_gate_closed():
    seat = mft.MODEL_SEATS["long_context_video"]
    assert seat["seat_base_license"] == "Apache-2.0"
    assert seat["drafter_id"] == "Betelgeuse-AI/sagittarius-a"
    assert seat["drafter_artifact"] == "Qwen4-35B-A3B-DFlash2-MXFP4.gguf"
    assert seat["drafter_upstream_license"] == "Apache-2.0"
    assert seat["drafter_license_cleared"] is False
    assert seat["license_gate_status"] == "blocked_unlicensed_drafter"
    r = sel("long_context_video", is_idle_or_night=True)
    assert r["allowed"] is False and "licence" in r["reason"]
