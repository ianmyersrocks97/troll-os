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
