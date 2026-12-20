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


def test_qwen4_unreviewed_artifact_refused():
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


def _resident(*models):
    def get(url, timeout):
        if url.endswith("/api/v1/models"):
            return {"models": [{"key": m, "type": "llm", "loaded_instances": [{"id": m}]} for m in models]}
        return {"data": [{"id": m} for m in models]}
    return get


def _serving(monkeypatch, tmp_path):
    monkeypatch.setattr(mft, "_http_get_json", _resident("Qwen3.8-27B-Q4_K_M"))
    d = tmp_path / "qwen3.8-27b"
    d.mkdir()
    (d / "m.gguf").write_bytes(b"x")
    return dict(weight_roots=(str(tmp_path),), endpoints={"lm": "http://127.0.0.1:1234/v1"})


def test_live_probe_measures_timing(monkeypatch, tmp_path):
    calls = []

    def post(url, payload, timeout_s):
        calls.append(payload)
        return {"ttft_s": 0.25, "elapsed_s": 0.8, "completion_tokens": 16, "finished": True}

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
    assert table["seats"]["long_context_video"]["license_gate_status"] == "blocked_pending_artifact_review"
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
    assert t["measurement_source"] == "saved_trial"
    assert not {"servers", "discovered_weights", "weight_roots", "gpu_snapshot"}.intersection(t)
    assert not any(value in json.dumps(t).lower() for value in
                   ("weight_paths", "target_dir", "endpoint", ":/", "127.0.0.1", "gpu_consumers"))
    for s in t["seats"].values():
        if s["status"] == "NOT_RUN":
            assert s["reason"]


def test_saved_trial_omits_private_diagnostics_even_with_explicit_default_path(tmp_path, monkeypatch):
    monkeypatch.setattr(mft, "_REPO_ROOT", tmp_path)
    t = trial()
    marker = "workstation-only"
    t["weight_roots"] = {marker: True}
    t["baseline"][0].update(note=marker, gpu_consumers=[marker])
    timed = t["seats"]["daily_coexistence"]
    timed.update(status="MEASURED", endpoint=marker, weight_paths=[marker])
    timed["measurements"]["short_probe"] = dict(status="MEASURED", ttft_ms=200, tok_per_s=16,
                                                completion_tokens=16, max_tokens=16, elapsed_ms=1000, path=marker)
    t["seats"]["heavy_reasoning"].update(reason=marker, server_status=marker)
    for target in (None, tmp_path / mft.DEFAULT_TABLE_PATH):
        path = mft.write_table(t, target)
        saved = json.loads(path.read_text(encoding="utf-8"))
        assert marker not in json.dumps(saved)
        assert saved["seats"]["daily_coexistence"]["measurements"]["short_probe"]["tok_per_s"] == 16
        assert saved["seats"]["long_context_video"]["license_gate_status"] == "blocked_pending_artifact_review"
        assert saved["generated_utc"] == t["generated_utc"]
        assert set(saved["seats"]) == set(mft.MODEL_SEATS)
    assert marker in mft.write_table(t, tmp_path / "local.json").read_text(encoding="utf-8")
    assert t["baseline"][0]["note"] == marker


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
        _resident("Qwen3.8-27B-Q4_K_M", "gpt-oss-20b-Q4_K_M"),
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
    monkeypatch.setattr(mft, "_http_get_json", _resident("gpt-oss-20b-Q4_K_M"))
    t_od = trial(live_probe=True, post_fn=post, vram_sampler=lambda: {**GPU, "free_mib": 16000}, **kw)
    assert t_od["seats"]["evicted_on_demand"]["status"] == "NOT_RUN"
    assert "on_demand_only" in t_od["seats"]["evicted_on_demand"]["reason"]

    # Restore Qwen3.8-27B; when seat min_free_vram_mib exceeds free VRAM, refuse even above global watermark.
    monkeypatch.setattr(mft, "_http_get_json", _resident("Qwen3.8-27B-Q4_K_M"))
    orig = mft.MODEL_SEATS["heavy_reasoning"]
    monkeypatch.setitem(mft.MODEL_SEATS, "heavy_reasoning", {**orig, "min_free_vram_mib": 15500})
    t_min = trial(live_probe=True, post_fn=post, vram_sampler=lambda: {**GPU, "free_mib": 12000}, **kw)
    assert t_min["seats"]["heavy_reasoning"]["status"] == "NOT_RUN"
    assert "15500" in t_min["seats"]["heavy_reasoning"]["reason"]


def test_long_context_seat_splits_drafter_identity_and_keeps_gate_closed():
    seat = mft.MODEL_SEATS["long_context_video"]
    assert seat["seat_base_license"] == "Apache-2.0"
    assert seat["base_id"] == "Qwen/Qwen4-35B-A3B"
    assert seat["base_revision"] == "c93e56b88723044caa5fb44d752795e41f7a0cc8"
    assert seat["base_license_status"] == "verified_upstream"
    assert seat["base_artifact_status"] == "pending_owner_review"
    assert seat["drafter_optional"] is True and seat["drafter_license_source"] == "model_card"
    assert seat["drafter_sha256"] == "98f618f2a6a0483f091bf52c821af20cecca4f6077b85152c9fc5141f96dff68"
    assert seat["drafter_id"] == "Betelgeuse-AI/sagittarius-a"
    assert seat["drafter_artifact"] == "Qwen4-35B-A3B-DFlash2-MXFP4.gguf"
    assert seat["drafter_upstream_license"] == "Apache-2.0"
    assert seat["drafter_license_cleared"] is False
    assert seat["license_gate_status"] == "blocked_pending_artifact_review"
    r = sel("long_context_video", is_idle_or_night=True)
    assert r["allowed"] is False and "licence" in r["reason"]


@pytest.mark.parametrize("change", ["empty", "vanished", "mismatched", "malformed", "unknown"])
def test_a_catalog_does_not_grant_a_load(monkeypatch, tmp_path, change):
    kw = _serving(monkeypatch, tmp_path)
    model = "Qwen3.8-27B-Q4_K_M"
    calls = []

    def get(url, timeout):
        if not url.endswith("/api/v1/models"):
            return {"data": [{"id": model}]}
        calls.append(url)
        if change == "unknown":
            raise TimeoutError
        if change == "malformed":
            return {"models": None}
        if change == "empty" or len(calls) > 1:
            return {"models": []}
        key = "unknown" if change == "mismatched" else model
        return {"models": [{"type": "llm", "key": key, "loaded_instances": [{"id": model}]}]}

    monkeypatch.setattr(mft, "_http_get_json", get)
    t = trial(live_probe=True, post_fn=lambda *a: pytest.fail("would have cold-loaded a model"), **kw)
    row = t["seats"]["heavy_reasoning"]
    assert row["status"] == "NOT_RUN" and "resident" in row["reason"]
    assert len(calls) == (2 if change == "vanished" else 1)


def test_live_catalog_backends_use_loaded_endpoints(monkeypatch):
    calls = []

    def get(url, timeout):
        calls.append(url)
        if url.endswith("/api/ps"):
            return {"models": [{"name": "resident"}]}
        return {"running": [{"model": "loading", "state": "loading"}, {"model": "ready", "state": "ready"}]}

    monkeypatch.setattr(mft, "_http_get_json", get)
    assert mft.resident_models("http://127.0.0.1:11434/v1") == ["resident"]
    assert mft.resident_models("http://127.0.0.1:8080/v1") == ["ready"]
    for base in ("http://127.0.0.1:8081/v1", "http://127.0.0.1:4000", "http://192.0.2.1:1234"):
        assert mft.resident_models(base) is None
    assert calls == ["http://127.0.0.1:11434/api/ps", "http://127.0.0.1:8080/running"]


@pytest.mark.parametrize("tokens,elapsed,first", [
    (None, .3, .1), (False, .3, .1), (17, .3, .1), (3, float("nan"), .1), (2, .3, .8), (3, .4, None)])
def test_missing_and_inconsistent_usage_do_not_count(tokens, elapsed, first):
    result = mft._timing_probe("loopback", "already-loaded", lambda *a: {
        "elapsed_s": elapsed, "ttft_s": first, "completion_tokens": tokens, "finished": True})
    assert result["status"] == "NOT_RUN" and "tok_per_s" not in result

@pytest.fixture
def idle_resident(monkeypatch, tmp_path):
    from scaffold.gateway import vram_swap as vs
    import uuid
    row = {"state": "ready", "model": "nanbeige4.3-3b",
           "cmd": "llama-server -m C:/hexGenieOS/models/Nanbeige4.3-3B-Q4_K_M.gguf "
                  "-np 1 -c 131072 --reasoning off --no-context-shift -ctk q4_0 -ctv q4_0"}
    monkeypatch.setattr(mft, "_http_get_json", lambda *a: {"running": [row]})
    monkeypatch.setattr(vs, "_GPU_RESOURCE", "HX-context-" + uuid.uuid4().hex)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(vb, "input_idle_seconds", lambda: 360.5)
    monkeypatch.setattr(vb, "sample_device_vram", lambda: GPU)
    monkeypatch.setattr(vb, "foreground_fullscreen", lambda: False)
    monkeypatch.setattr(vs, "_foreground_busy", lambda: False)
    return row


def _reply(url, payload, timeout):
    assert url == "http://127.0.0.1:8080/v1/chat/completions" and timeout <= 300
    assert payload["model"] == "nanbeige4.3-3b" and payload["max_tokens"] in (1, 16)
    assert payload["chat_template_kwargs"]["enable_thinking"] is False
    words = payload["messages"][0]["content"].count(" A")
    return {"prompt_tokens": words + 24, "completion_tokens": payload["max_tokens"],
            "ttft_s": 3.9, "elapsed_s": 4.0, "finished": True}


@pytest.mark.parametrize("tier", ("32k", "128k"))
def test_large_context_requires_full_token_accounting(idle_resident, tier):
    row = mft.measure_resident_context(tier, post_fn=_reply)
    assert row["status"] == "MEASURED" and row["tok_per_s"] == 4
    assert row["prompt_tokens"] + row["completion_tokens"] == mft.CONTEXT_LIMITS[tier]
    assert row["cache_k"] == row["cache_v"] == "q4_0"


@pytest.mark.parametrize("change", ["prompt", "overhead", "incomplete", "idle", "foreground",
                                    "voice", "free", "timeout", "lost", "bad count"])
def test_long_context_does_not_promote_partial_results(idle_resident, change, monkeypatch):
    from scaffold.gateway import vram_swap as vs
    calls = []

    def reply(url, payload, timeout):
        calls.append(payload["max_tokens"])
        answer = _reply(url, payload, timeout)
        if change == "overhead" and len(calls) == 2:
            answer["prompt_tokens"] += 1
        elif change == "lost":
            idle_resident["state"] = "unloaded"
        elif change == "idle":
            monkeypatch.setattr(vb, "input_idle_seconds", lambda: 0)
        elif change == "foreground":
            monkeypatch.setattr(vb, "foreground_fullscreen", lambda: None)
        elif change == "voice":
            monkeypatch.setattr(vs, "is_voice_priority_active", lambda: True)
        elif change == "free":
            monkeypatch.setattr(vb, "sample_device_vram", lambda: {"free_mib": 2047})
        elif len(calls) == 3:
            if change == "timeout":
                raise TimeoutError
            if change == "prompt":
                answer["prompt_tokens"] -= 1
            if change == "incomplete":
                answer["finished"] = False
            if change == "bad count":
                answer["completion_tokens"] = True
        return answer

    result = mft.measure_resident_context("32k", post_fn=reply)
    assert result["status"] == "NOT_RUN" and "tok_per_s" not in result
    if change not in ("prompt", "incomplete", "bad count", "timeout"):
        assert 16 not in calls


@pytest.mark.parametrize("change", ("512k", "model", "path", "parallel", "thinking", "shift", "capacity"))
def test_long_context_never_loads_or_expands_a_resident(idle_resident, change):
    row = idle_resident
    if change == "model":
        row["model"] = "other"
    else:
        row["cmd"] = row["cmd"].replace({"path": "Nanbeige", "thinking": "off", "parallel": "-np 1",
                                         "shift": "--no-context-shift", "capacity": "131072"}.get(change, "unused"),
                                        "other")
    result = mft.measure_resident_context("512k" if change == "512k" else "32k",
                                          post_fn=lambda *a: pytest.fail("unexpected request"))
    assert result["status"] == "NOT_RUN"


@pytest.mark.parametrize("change", [
    {"finished": False}, {"finished": 1}, {"finished": None}, {"elapsed_s": 30.1},
    {"elapsed_s": 0.00000001, "ttft_s": 0}, {"completion_tokens": 2.0},
])
def test_incomplete_or_inconsistent_short_timing_is_not_a_measurement(change):
    answer = dict(ttft_s=.2, elapsed_s=.4, completion_tokens=2, finished=True)
    answer.update(change)
    got = mft._timing_probe("loopback", "local", lambda *a: answer)
    assert got["status"] == "NOT_RUN" and "tok_per_s" not in got


def test_saved_short_timing_rechecks_rate_against_token_count_and_interval():
    from scaffold.v4_governance import vram_broker
    row = dict(status="MEASURED", ttft_ms=203.3, elapsed_ms=325.9, tok_per_s=49.09,
               max_tokens=16, completion_tokens=16)
    def read(sample):
        trial = {"seats": {"daily_coexistence": {"measurements": {"short_probe": sample}}}}
        return vram_broker.model_seat_summary(trial)["seats"]["daily_coexistence"]["measurements"]["short_probe"]

    assert read(row) == row
    for key in row:
        assert read({k: v for k, v in row.items() if k != key}) == {"status": "NOT_RUN"}
    for k, v in (("ttft_ms", 350), ("elapsed_ms", 200), ("tok_per_s", 51), ("max_tokens", 16.0),
                 ("completion_tokens", False), ("elapsed_ms", 0), ("tok_per_s", True)):
        assert read({**row, k:v}) == {"status":"NOT_RUN"}
    assert read({**row, "completion_tokens": 1, "ttft_ms": 0, "elapsed_ms": 30_000, "tok_per_s": .03})["status"] == "MEASURED"
    assert read({**row, "completion_tokens": 1, "ttft_ms": 0, "elapsed_ms": 30_001, "tok_per_s": .03})["status"] == "NOT_RUN"


def _short_reply(calls):
    def post(_url, payload, _timeout):
        calls.append(payload["model"])
        return {"ttft_s": 0.02, "elapsed_s": 1, "completion_tokens": 16, "finished": True}
    return post


@pytest.mark.parametrize("advertised, key", [
    ("nanbeige4.2-3b", "nanbeige4.2-3b"),
    ("nanbeige4.3-3b", "nanbeige4.2-3b"),
    ("nanbeige4.3-3b", "nanbeige4.3-3b-unknown"),
    ("nanbeige4.3-3b-qwen4", "nanbeige4.3-3b-qwen4"),
    ("ornith-1.0-9b", "ornith-1.0-9b"),
])
def test_identity_no_family_substitution_in_a_measured_seat(tmp_path, monkeypatch, advertised, key):
    (tmp_path / "Nanbeige4.3-3B-Q4_K_M.gguf").write_bytes(b"fixture")

    def models(url, _timeout):
        if url.endswith("/api/v1/models"):
            return {"models": [{"key": key, "type": "llm", "loaded_instances": [{"id": advertised}]}]}
        return {"data": [{"id": advertised}]}

    calls = []
    monkeypatch.setattr(mft, "_http_get_json", models)
    t = trial(live_probe=True, post_fn=_short_reply(calls), weight_roots=(str(tmp_path),),
              endpoints={"lm": "http://127.0.0.1:1234/v1"})
    assert not calls
    assert t["seats"]["daily_coexistence"]["status"] == "NOT_RUN"


def test_identity_prefers_recorded_model_even_when_another_is_first(tmp_path, monkeypatch):
    (tmp_path / "nanbeige4.3-3b-q4_k_m.gguf").write_bytes(b"fixture")
    calls = []
    monkeypatch.setattr(mft, "_http_get_json", _resident("nanbeige4.2-3b", "nanbeige4.3-3b"))
    t = trial(live_probe=True, post_fn=_short_reply(calls), weight_roots=(str(tmp_path),),
              endpoints={"lm": "http://127.0.0.1:1234/v1"})
    assert calls == ["nanbeige4.3-3b"]
    assert mft.saved_trial(t)["seats"]["daily_coexistence"]["status"] == "MEASURED"


@pytest.mark.parametrize("endpoint", ["https://example.invalid/v1", "http://127.0.0.1:4000/v1",
                                      "http://x@127.0.0.1:8080/v1", "http://127.0.0.1:8080/v1/other",
                                      "http://127.0.0.1:not-a-port/v1", 42])
def test_identity_diagnostic_table_cannot_select_a_foreign_endpoint(endpoint):
    table = {"seats": {"daily_coexistence": {"endpoint": endpoint}}}
    result = mft.select_seat_for_task(table, role="daily", free_vram_mib=6000)
    assert result["endpoint"] is None and not result["allowed"]


def test_identity_nonlist_catalog_does_not_abort_other_probes(monkeypatch):
    monkeypatch.setattr(mft, "_http_get_json", lambda *_: {"data": 37})
    servers = mft.probe_local_servers({"bad": "http://127.0.0.1:1234/v1"})
    assert servers["bad"]["status"] != "SERVING" and servers["bad"]["models"] == []


def test_identity_rejects_the_wrong_overnight_context(monkeypatch, tmp_path):
    model = "Qwen3.5-4B-Q4_K_M"
    (tmp_path / (model + ".gguf")).write_bytes(b"fixture")
    calls = []
    monkeypatch.setattr(mft, "_http_get_json", _resident(model))
    monkeypatch.setattr(vb, "input_idle_seconds", lambda: 1)
    class Daytime(mft.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 20, 12, tzinfo=tz)

    monkeypatch.setattr(mft, "datetime", Daytime)
    t = trial(live_probe=True, post_fn=_short_reply(calls), weight_roots=(str(tmp_path),),
              endpoints={"lm": "http://127.0.0.1:1234/v1"})
    assert not calls and t["seats"]["overnight_dreaming"]["status"] == "NOT_RUN"

    monkeypatch.setattr(vb, "input_idle_seconds", lambda: 60)
    trial(live_probe=True, post_fn=_short_reply(calls), weight_roots=(str(tmp_path),),
          endpoints={"lm": "http://127.0.0.1:1234/v1"})
    assert calls == [model]


def test_identity_live_override_cannot_pick_a_restricted_alternative():
    seat = mft.MODEL_SEATS["daily_coexistence"]
    with pytest.raises(ValueError, match="roster"):
        trial(seats={"daily_coexistence": dict(seat, model="other")}, live_probe=True)


def test_identity_loopback_without_paths_keeps_its_assigned_port():
    table = {"seats": {"daily_coexistence": {"endpoint": "http://127.0.0.1:8080/v1/"}}}
    response = mft.select_seat_for_task(table, role="daily", free_vram_mib=6000)
    assert response["allowed"] and response["endpoint"] == "http://127.0.0.1:8080/v1"


@pytest.mark.parametrize("reported", ["nanbeige4.3-3b", "Nanbeige4.3-3B-Q4_K_M.gguf",
                                      "nanbeige4.2-3b", "ornith-1.0-9b", 4, ""])
def test_identity_summary_drops_a_different_observed_model(reported):
    sample = {"status": "MEASURED", "elapsed_ms": 1000, "ttft_ms": 10, "completion_tokens": 16,
              "max_tokens": 16, "tok_per_s": 16}
    raw = {"seats": {"daily_coexistence": {"served_model": reported, "status": "MEASURED",
                                             "measurements": {"short_probe": sample}}}}
    shown = vb.model_seat_summary(raw)["seats"]["daily_coexistence"]
    expected = "MEASURED" if reported in ("nanbeige4.3-3b", "Nanbeige4.3-3B-Q4_K_M.gguf") else "NOT_RUN"
    assert shown["status"] == expected
    if expected == "NOT_RUN":
        assert shown["measurements"]["short_probe"] == {"status": "NOT_RUN"}
