"""Unit tests for local_llm_fallback and sequential_planner (specialist desks + PC-paced execution)."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from unittest import mock

import pytest

from scaffold.creative.design import ActionError
from scaffold.gateway import local_llm_fallback
from scaffold.coordinator import sequential_planner as sp


def test_local_llm_fallback_preserves_swap_refusal_and_falls_back_when_offline():
    events = []
    unreg = local_llm_fallback.register_gpu_lease_hook(events.append)
    try:
        local_llm_fallback.notify_gpu_lease("requested", engine="sdxl-base-1.0", need_mib=11648)
        local_llm_fallback.notify_gpu_lease("released", engine="sdxl-base-1.0", need_mib=0)
    finally:
        unreg()
    assert [e["phase"] for e in events] == ["requested", "released"]

    busy = {"endpoint": None, "model": None, "reason": "swap_in_progress"}
    assert local_llm_fallback.resolve_live_choice(busy) == busy

    offline_lms = {"endpoint": "http://127.0.0.1:1234/v1", "model": "openai/gpt-oss-20b", "reason": "preferred"}
    fake_swap = {"endpoint": "http://127.0.0.1:8080/v1", "model": "nanbeige4.3-3b", "loaded_models": ["nanbeige4.3-3b"], "available_models": ["nanbeige4.3-3b"]}
    with mock.patch.object(local_llm_fallback, "loopback_port_open", return_value=False), \
         mock.patch.object(local_llm_fallback, "probe_llama_swap", return_value=fake_swap):
        resolved = local_llm_fallback.resolve_live_choice(offline_lms)
    assert resolved["endpoint"] == "http://127.0.0.1:8080/v1"
    assert resolved["model"] == "nanbeige4.3-3b"
    assert resolved["reason"] == "llama_swap_live_fallback"


def test_specialist_desk_inventory_exposes_all_families():
    inv = sp.specialist_desk_inventory()
    assert set(inv["desk"]) == {"summarize_note", "compare_docs", "prepare_brief"}
    assert len(inv["f18"]) == 16
    assert "bookkeeping" in inv["f18"] and "brand" in inv["f18"] and "cad" in inv["f18"]
    assert inv["operation_total"] == 720
    assert inv["operation_available"] >= 600
    assert len(inv["engine"]) >= 1


def test_recognize_f18_studios():
    r1 = sp.recognize_f18_studio("Reconcile bookkeeping opening 100 entries 25, -10 closing 115")
    assert r1 and r1["action"] == "f18_studio" and r1["params"]["studio"] == "bookkeeping"

    r2 = sp.recognize_f18_studio("Brand wordmark for Acme Studio in #23534c")
    assert r2 and r2["action"] == "f18_studio" and r2["params"]["studio"] == "brand"

    r3 = sp.recognize_f18_studio("CAD box 100 x 50 x 25 tolerance 0.5")
    assert r3 and r3["action"] == "f18_studio" and r3["params"]["studio"] == "cad"

    r4 = sp.recognize_f18_studio('studio data: {"values": "10\\n20\\n30\\n100"}')
    assert r4 and r4["action"] == "f18_studio" and r4["params"]["studio"] == "data"


def test_forbidden_multi_step_side_effects_blocked():
    assert sp.has_forbidden_side_effects("Summarize this note and then upload it to server")
    assert sp.has_forbidden_side_effects("Calculate 2+2 and then delete my files")
    assert not sp.is_compound_request("Summarize this note and then email it")
    with pytest.raises(ActionError):
        sp.plan_sequential("Calculate 2+2 and then run powershell", {}, router=None)


def test_sequential_plan_and_execution_with_previous_output_and_stop(tmp_path: Path):
    prompt = (
        "Summarize this note: We completed the sandbox audit and need to ship the release by Friday. "
        "Then reconcile bookkeeping opening 100 entries 25, -10 closing 115. "
        "Then create a PDF called AuditSummary."
    )
    assert sp.is_compound_request(prompt)
    recipe = sp.plan_sequential(prompt, {}, router=None)
    assert recipe is not None and recipe["action"] == "sequential_plan"
    steps = recipe["params"]["steps"]
    assert len(steps) == 3
    assert steps[0]["recipe"]["action"] == "summarize_note"
    assert steps[1]["recipe"]["action"] == "f18_studio"
    assert steps[2]["recipe"]["action"] == "pdf"
    assert steps[2]["uses_previous_output"] is True

    out_dir = tmp_path / "run_ok"
    out_dir.mkdir()
    zip_path = sp.run_sequential(recipe["params"], out_dir, stop=lambda: False)
    assert zip_path.is_file() and zip_path.suffix == ".zip"
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["step_count"] == 3
        assert manifest["all_completed"] is True
        assert [s["step"] for s in manifest["steps"]] == [1, 2, 3]
        for s in manifest["steps"]:
            assert s["output_name"] in names
            assert s["output_bytes"] > 0

    # Verify cooperative STOP interrupts cleanly between steps.
    calls = {"n": 0}
    def stop_after_first():
        calls["n"] += 1
        return calls["n"] >= 3

    out_stop = tmp_path / "run_stop"
    out_stop.mkdir()
    with pytest.raises(InterruptedError):
        sp.run_sequential(recipe["params"], out_stop, stop=stop_after_first)


def test_r14_m3_prose_then_preserved_and_unresolved_clause_refused():
    # Narrative "Then" inside the brief note must stay intact instead of truncating the note.
    prompt = "Prepare a brief: First we met Bob. Then we agreed on pricing of 40 dollars. Then create a PDF called Summary"
    plan = sp.plan_sequential(prompt, {}, router=None)
    assert plan is not None
    steps = plan["params"]["steps"]
    assert len(steps) == 2
    assert "agreed on pricing of 40 dollars" in steps[0]["recipe"]["params"]["text"]
    assert steps[1]["recipe"]["action"] == "pdf"

    # Unresolvable middle clause must fail closed (return None), never silently drop step 2.
    assert sp.plan_sequential("What is 2+2, then water my plants, then create a PDF called Calc", {}, router=None) is None


def test_r14_m4_non_text_chain_and_missing_prev_text_refused(tmp_path: Path):
    with pytest.raises(ActionError, match="non-text output"):
        sp.plan_sequential("Draw a red 2D rose then create a PDF of it", {}, router=None)

    from scaffold.coordinator.operation_intent import resolve_request

    rose = resolve_request("Draw a red 2D rose", {})
    assert rose is not None
    params = {
        "steps": [
            {"desk": "illustration", "recipe": rose, "uses_previous_output": False, "gpu_heavy": False},
            {"desk": "pdf", "recipe": {"version": 1, "action": "pdf", "params": {"title": "Out", "text": sp._PENDING_PREV_SENTINEL}}, "uses_previous_output": True, "gpu_heavy": False},
        ],
        "planner_model": "deterministic",
        "model_calls": 0,
        "gpu_heavy_count": 0,
    }
    with pytest.raises(ActionError, match="produced no text"):
        sp.run_sequential(params, tmp_path / "m4", stop=lambda: False)


def test_r14_m5_creator_gpu_does_not_evict_swap_when_unrestorable():
    from scaffold.gateway import creator_gpu, vram_swap

    events: list[dict] = []
    unreg = local_llm_fallback.register_gpu_lease_hook(events.append)
    unload_calls = []
    try:
        with mock.patch.object(creator_gpu.media_lane, "_engine", return_value=(None, True)), \
             mock.patch.object(creator_gpu.vram, "tenant_lock", return_value=mock.MagicMock(__enter__=lambda s: None, __exit__=lambda *a: False)), \
             mock.patch.object(creator_gpu.vram, "_check_lanes"), \
             mock.patch.object(creator_gpu.vram, "_check_priority"), \
             mock.patch.object(creator_gpu.vram, "sample_vram_mib", return_value={"total_mib": 16384, "free_mib": 2048}), \
             mock.patch.object(creator_gpu.big_model, "available_commit", return_value=64 << 30), \
             mock.patch.object(creator_gpu, "inventory", return_value=[{"id": "unknown-model"}]), \
             mock.patch.object(creator_gpu.vram, "restorable", return_value=False), \
             mock.patch.object(vram_swap, "unload_llama_swap", side_effect=lambda: unload_calls.append(1)):
            with pytest.raises(creator_gpu.Blocked):
                with creator_gpu.lease("sdxl-base-1.0", stop=lambda: False):
                    pass
    finally:
        unreg()
    assert unload_calls == []
    assert events == []
    assert local_llm_fallback.is_gpu_lease_active() is False


def test_r14_l6_nested_gpu_lease_ref_counting():
    events: list[dict] = []
    unreg = local_llm_fallback.register_gpu_lease_hook(events.append)
    try:
        assert local_llm_fallback.is_gpu_lease_active() is False
        local_llm_fallback.notify_gpu_lease("requested", engine="sequential_plan", need_mib=10240)
        assert local_llm_fallback.is_gpu_lease_active() is True
        local_llm_fallback.notify_gpu_lease("requested", engine="sdxl-base-1.0", need_mib=11648)
        assert local_llm_fallback.is_gpu_lease_active() is True
        local_llm_fallback.notify_gpu_lease("released", engine="sdxl-base-1.0", need_mib=0)
        assert local_llm_fallback.is_gpu_lease_active() is True
        local_llm_fallback.notify_gpu_lease("released", engine="sequential_plan", need_mib=0)
        assert local_llm_fallback.is_gpu_lease_active() is False
        assert [e["phase"] for e in events] == ["requested", "released"]
    finally:
        unreg()


def test_r14_l2_word_document_resolves_to_docx():
    plan = sp.plan_sequential("Summarize this note: Hello team. Then make a word document called Memo", {}, router=None)
    assert plan is not None
    assert plan["params"]["steps"][1]["recipe"]["action"] == "docx"


def test_r15_m1_colon_in_later_step_preserves_all_steps():
    p1 = "data stats for 10, 20, 30, 100 then summarize this note: Release passed all tests today. Then create a PDF"
    assert sp.is_compound_request(p1)
    plan1 = sp.plan_sequential(p1, {}, router=None)
    assert plan1 is not None
    steps1 = plan1["params"]["steps"]
    assert len(steps1) == 3
    assert steps1[0]["recipe"]["action"] == "f18_studio"
    assert steps1[1]["recipe"]["action"] == "summarize_note"
    assert "Release passed all tests today" in steps1[1]["recipe"]["params"]["text"]
    assert steps1[2]["recipe"]["action"] == "pdf"
    assert steps1[2]["uses_previous_output"] is True

    p2 = "data stats for 10, 20, 30, 100 and then summarize this note: Release passed all tests today."
    plan2 = sp.plan_sequential(p2, {}, router=None)
    assert plan2 is not None
    assert len(plan2["params"]["steps"]) == 2
    assert plan2["params"]["steps"][1]["recipe"]["action"] == "summarize_note"


def test_r15_m2_fail_closed_end_to_end_and_step_limit(tmp_path: Path):
    import contextlib
    from fastapi.testclient import TestClient
    from scaffold.coordinator.server import create_app
    from scaffold.v4_runtime.router import DirectRouter

    user_hdr = {"X-HG-Token": "r15-m2-token-000000"}
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>m2</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state",
        token=user_hdr["X-HG-Token"],
        hive_token="r15-m2-hive-000000",
        html_path=html,
        use_dbos=False,
    )
    orig_choice = DirectRouter._local_choice
    DirectRouter._local_choice = lambda self: contextlib.nullcontext({"endpoint": None, "model": None, "reason": "test_stub"})
    try:
        with TestClient(app, base_url="http://127.0.0.1:8765") as client:
            # Unresolvable second step must NOT fall through to single-step Brand wordmark.
            r1 = client.post(
                "/api/comp/intent/plan",
                headers=user_hdr,
                json={"text": "Brand wordmark for Acme in #23534c then frobnicate the widget", "data_class": "P0"},
            )
            assert r1.status_code == 200, r1.text
            assert r1.json()["status"] == "needs_input", r1.json()

            # Forbidden verb in step 2 ("Launch") must refuse loudly (400), NEVER drop step 2 and run Brand alone.
            r_launch = client.post(
                "/api/comp/intent/plan",
                headers=user_hdr,
                json={"text": "Brand wordmark for Acme in #23534c then create a PDF called Launch: hello world this is it", "data_class": "P0"},
            )
            assert r_launch.status_code == 400, r_launch.text

            # Valid brand + PDF with colon payload MUST plan 2 steps and preserve literal PDF body.
            r2 = client.post(
                "/api/comp/intent/plan",
                headers=user_hdr,
                json={"text": "Brand wordmark for Acme in #23534c then create a PDF called Release: hello world this is it", "data_class": "P0"},
            )
            assert r2.status_code == 200, r2.text
            b2 = r2.json()
            assert b2["status"] == "planned", b2
            assert len(b2["schedule"]) == 2
            assert b2["schedule"][1]["action"] == "pdf"

            # 8-step request must fail loudly (400), never silently truncate to 6.
            eight = " then ".join([
                "calculate 1+1", "calculate 2+2", "calculate 3+3", "calculate 4+4",
                "calculate 5+5", "calculate 6+6", "calculate 7+7", "create a PDF called End",
            ])
            r3 = client.post("/api/comp/intent/plan", headers=user_hdr, json={"text": eight, "data_class": "P0"})
            assert r3.status_code == 400, r3.text
            assert "at most 6" in r3.text.lower()
    finally:
        DirectRouter._local_choice = orig_choice


def test_r15_l1_f18_colon_and_calculate_data_stats():
    r1 = sp.recognize_f18_studio("data stats: 10, 20, 30, 100")
    assert r1 and r1["action"] == "f18_studio" and r1["params"]["studio"] == "data"

    r2 = sp.recognize_f18_studio("reconcile bookkeeping: opening 100 entries 25, -10 closing 115")
    assert r2 and r2["action"] == "f18_studio" and r2["params"]["studio"] == "bookkeeping"

    r3 = sp.recognize_f18_studio("calculate data stats for 10, 20, 30, 100")
    assert r3 and r3["action"] == "f18_studio" and r3["params"]["studio"] == "data"

    r4 = sp.recognize_f18_studio("cad box: 100 x 50 x 25 tolerance 0.5")
    assert r4 and r4["action"] == "f18_studio" and r4["params"]["studio"] == "cad"

    # Negative M1 cases must remain None.
    assert sp.recognize_f18_studio("Summarize this note: data stats for 10, 20, 30, 100") is None
    assert sp.recognize_f18_studio("Summarize this note: cad box 100 x 50 x 25") is None
    assert sp.recognize_f18_studio("calculate 2 + 2") is None
