"""Deterministic runner for 5 flagship Make/Plan/Research/Do journeys (COMP-15 / A17).

Honesty invariants:
- Emits {journey_id, status ("PASS"|"FAIL"|"NOT_RUN"), model_mode, evidence_path, u_matrix_modified: False}.
- Mocked model journeys are explicitly labeled model_mode="mocked_model".
- Live GPU/model journeys without a live probe report status="NOT_RUN".
- NEVER edits docs/genesis-1217/v2/level_a_u_matrix.md (A17).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from scaffold.audio_pipeline.edit_list import ReversibleEditList
from scaffold.docs_pipeline.compare import compare_documents
from scaffold.durable.task_undo import TaskUndoJournal
from scaffold.exec_graph import graph as eg
from scaffold.stage6.planning import DailyPlanner
from scaffold.v4_runtime.intent_planner import IntentPlanner
from scaffold.v4_runtime.router import DirectRouter


def _write_evidence(out_dir: Path, journey_id: str, payload: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{journey_id}.json"
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _j1_docs_compare_claims(work_dir: Path, ev_dir: Path) -> dict[str, Any]:
    d1 = work_dir / "v1.md"
    d2 = work_dir / "v2.md"
    d1.write_text("Deadline: 2026-05-01\nBudget: $1000\n", encoding="utf-8")
    d2.write_text("Deadline: 2026-06-15\nBudget: $1200\n", encoding="utf-8")
    rep = compare_documents(d1, d2, workspace_root=work_dir)
    ok = len(rep.get("claims", [])) >= 1
    ev = _write_evidence(ev_dir, "J1_docs_compare_claims", {"claims_count": len(rep.get("claims", [])), "ok": ok})
    return {
        "journey_id": "J1_docs_compare_claims",
        "status": "PASS" if ok else "FAIL",
        "model_mode": "zero_model",
        "not_run_steps": ["narrative_brief_generation"],
        "evidence_path": str(ev),
        "u_matrix_modified": False,
    }


def _j2_plan_daily_ics(work_dir: Path, ev_dir: Path) -> dict[str, Any]:
    from datetime import date

    planner = DailyPlanner()
    day_obj = date(2026, 12, 25)
    plan = planner.build_daily_plan(
        [],
        reminders=[{"title": "Review quarterly plan", "minutes": 45, "effort": "high"}],
        energy_level="high",
        day=day_obj,
    )
    ics = DailyPlanner.export_ics(
        [{"summary": b["title"], "start": b["start"], "end": b["end"]} for b in plan.get("blocks", [])]
    )
    ok = bool(plan.get("blocks")) and "BEGIN:VCALENDAR" in ics
    ev = _write_evidence(ev_dir, "J2_plan_daily_ics", {"block_count": len(plan.get("blocks", [])), "ics_len": len(ics), "ok": ok})
    return {
        "journey_id": "J2_plan_daily_ics",
        "status": "PASS" if ok else "FAIL",
        "model_mode": "zero_model",
        "not_run_steps": ["encrypted_vault_storage"],
        "evidence_path": str(ev),
        "u_matrix_modified": False,
    }


def _j3_audio_edl_undo(work_dir: Path, ev_dir: Path) -> dict[str, Any]:
    src = work_dir / "tone.wav"
    src.write_bytes(b"RIFF0000WAVEfmt ")
    edl = ReversibleEditList(source_path=src, workspace_root=work_dir)
    edl.add_op({"op": "trim", "start_s": 0.0, "end_s": 5.0})
    edl.add_op({"op": "gain_db", "db": -3.0})
    undone = edl.undo()
    ops_after = edl.preview_ops()
    ok = undone is not None and len(ops_after) == 1
    ev = _write_evidence(ev_dir, "J3_audio_edl_undo", {"ops_after_undo": len(ops_after), "ok": ok})
    return {
        "journey_id": "J3_audio_edl_undo",
        "status": "PASS" if ok else "FAIL",
        "model_mode": "zero_model",
        "not_run_steps": ["whisper_caption_generation"],
        "evidence_path": str(ev),
        "u_matrix_modified": False,
    }


def _j4_code_patch_undo(work_dir: Path, ev_dir: Path) -> dict[str, Any]:
    ws = work_dir / "repo"
    ws.mkdir(parents=True, exist_ok=True)
    target = ws / "app.py"
    created = ws / "helper.py"
    target.write_text("VALUE = 1\n", encoding="utf-8")
    journal = TaskUndoJournal(work_dir / "undo_journal", ws)
    journal.snapshot_before("j4-patch", [target], created_paths=[created])
    target.write_text("VALUE = 2\n", encoding="utf-8")
    created.write_text("def helper():\n    return 2\n", encoding="utf-8")
    journal.commit_after("j4-patch")
    res = journal.undo("j4-patch", actor="user")
    ok = target.read_text(encoding="utf-8") == "VALUE = 1\n" and not created.exists() and res["ok"] is True
    ev = _write_evidence(ev_dir, "J4_code_patch_undo", {"restored": res["restored"], "removed": res["removed"], "ok": ok})
    return {
        "journey_id": "J4_code_patch_undo",
        "status": "PASS" if ok else "FAIL",
        "model_mode": "zero_model",
        "not_run_steps": [],
        "evidence_path": str(ev),
        "u_matrix_modified": False,
    }


def _j5_intent_graph_plan_mocked(work_dir: Path, ev_dir: Path) -> dict[str, Any]:
    def noop(args, inputs, out_dir: Path) -> Path:
        raise AssertionError("not executed")

    drivers = {"studio": {"render_card": eg.Action(fn=noop, deterministic=True)}}
    plan_json = {
        "pantheon_id": "hephaestus",
        "mcp_server": "studio",
        "distilled_prompt": "Render a welcome card",
        "deliverable_summary": "Card {{title}} ready",
        "parameters": {"title": {"type": "string", "value": "Hi", "default": "Hi", "label": "Title"}},
        "nodes": [{
            "node_id": "n1",
            "depends_on": [],
            "layer1_plain_english": "Render {{title}}",
            "layer2_param_refs": ["title"],
            "layer3_execution": {
                "engine": "mcp_tool",
                "tool_name": "render_card",
                "command_template": "render_card(title={{title}})",
                "deterministic": True,
            },
        }],
    }
    router = DirectRouter(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(plan_json)}}]})
        )
    )
    out = IntentPlanner(router, drivers).plan("render a welcome card", data_class="P1")
    ok = out["status"] == "planned" and out["model_calls"] == 1
    ev = _write_evidence(ev_dir, "J5_intent_graph_plan_mocked", {"stage": out["stage"], "model_mode": "mocked_model", "ok": ok})
    return {
        "journey_id": "J5_intent_graph_plan_mocked",
        "status": "PASS" if ok else "FAIL",
        "model_mode": "mocked_model",
        "not_run_steps": ["graph_crystallization_and_reuse"],
        "evidence_path": str(ev),
        "u_matrix_modified": False,
    }


def run_all_journeys(
    work_dir: str | Path,
    *,
    evidence_dir: str | Path | None = None,
    include_live_local_model: bool = False,
) -> dict[str, Any]:
    """Run all 5 flagship journeys and record honest evidence JSONs without touching U01-U27."""
    wd = Path(work_dir)
    wd.mkdir(parents=True, exist_ok=True)
    ed = Path(evidence_dir) if evidence_dir is not None else (wd / "evidence")
    ed.mkdir(parents=True, exist_ok=True)

    results = [
        _j1_docs_compare_claims(wd, ed),
        _j2_plan_daily_ics(wd, ed),
        _j3_audio_edl_undo(wd, ed),
        _j4_code_patch_undo(wd, ed),
        _j5_intent_graph_plan_mocked(wd, ed),
    ]
    if include_live_local_model:
        # Honest NOT_RUN placeholder until a real live GPU session is explicitly executed.
        ev_live = _write_evidence(
            ed, "J_live_local_model", {"reason": "no live local GPU probe authorized in this run"}
        )
        results.append({
            "journey_id": "J_live_local_model",
            "status": "NOT_RUN",
            "model_mode": "live_local_model",
            "evidence_path": str(ev_live),
            "u_matrix_modified": False,
        })
    return {
        "schema": "hexgenie.flagship_journeys.v1",
        "journeys": results,
        "u_matrix_modified": False,
    }
