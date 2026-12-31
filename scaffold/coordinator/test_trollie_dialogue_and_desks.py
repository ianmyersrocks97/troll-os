"""Tests for slang comprehension, 1-2 sentence readback summary, iterative multi-turn
clarification, desk responsibility scheduling, and live desk preview feed with slowdown notice.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scaffold.coordinator.desk_live_feed import (
    DESK_CATALOG,
    LiveDeskRegistry,
    build_artifact_preview,
    build_job_schedule,
    set_live_registry,
)
from scaffold.coordinator.routes_comp import build_router
from scaffold.coordinator.trollie_dialogue import (
    build_clarification_reply,
    build_readback_summary,
    looks_unintelligible,
    make_dialogue_token,
    normalize_slang,
    verify_dialogue_token,
)


def test_normalize_slang_preserves_quoted_and_colon_payloads():
    raw = (
        "yo trollie hook me up with a quick rundown on these notes: "
        "Keep my slang literal here like finna and bread. "
        "Then check my bread opening 100 entries 25, -10 closing 115 and then slap it into a pdf called Hustle"
    )
    norm, changed = normalize_slang(raw)
    assert changed is True
    assert "Summarize this note:" in norm
    assert "Keep my slang literal here like finna and bread." in norm
    assert "reconcile bookkeeping" in norm.lower()
    assert "create a pdf" in norm.lower()


def test_normalize_slang_brand_and_music():
    n1, c1 = normalize_slang("bruh cook up a sick logo for Nova Studio in #23534c")
    assert c1 is True
    assert "brand wordmark for Nova Studio in #23534c" in n1

    n2, c2 = normalize_slang("yo drop me a chill beat 96 bpm 12 seconds")
    assert c2 is True
    assert "gentle instrumental loop" in n2.lower()


def test_looks_unintelligible_detects_gibberish_and_bare_slang():
    assert looks_unintelligible("asdfghjkl qwrtyp") is True
    assert looks_unintelligible("zzzzzzzz") is True
    assert looks_unintelligible("yo") is True
    assert looks_unintelligible("bruh") is True
    assert looks_unintelligible("Summarize this note: Release passed.") is False
    assert looks_unintelligible("Reconcile bookkeeping opening 100 entries 25 closing 125") is False


def test_dialogue_token_roundtrip_and_tamper_rejection():
    secret = b"0" * 32
    tok = make_dialogue_token(
        secret, "adult-1", (1, 0),
        original_text="yo make that thing",
        history=[{"q": "What do you want built?", "a": ""}],
        round_num=2,
        partial_summary="Need details.",
    )
    verified = verify_dialogue_token(tok, secret, "adult-1", (1, 0))
    assert verified is not None
    assert verified["round"] == 2

    bad = dict(tok, round=1)
    with pytest.raises(ValueError):
        verify_dialogue_token(bad, secret, "adult-1", (1, 0))

    with pytest.raises(ValueError):
        verify_dialogue_token(tok, secret, "other-profile", (1, 0))


def test_clarification_loop_multi_turn_and_abort():
    secret = b"s" * 32
    r1 = build_clarification_reply(
        original_text="asdfghjkl blorb",
        latest_text="asdfghjkl blorb",
        prior_history=[],
        round_num=1,
        secret=secret, pid="p1", gen=1,
        router=None,
    )
    assert r1["status"] == "needs_input"
    assert r1["clarification"]["kind"] == "trollie_dialogue"
    assert r1["clarification"]["round"] == 1
    assert r1["readback_summary"]
    assert r1["clarification"]["options"]

    # Abort cleanly on turn 2
    r_abort = build_clarification_reply(
        original_text="asdfghjkl blorb",
        latest_text="never mind",
        prior_history=r1["clarification"]["context"]["history"],
        round_num=2,
        secret=secret, pid="p1", gen=1,
        router=None,
    )
    assert r_abort["status"] == "needs_input"
    assert r_abort["clarification"] is None
    assert "cancel" in r_abort["readback_summary"].lower() or "stopped" in r_abort["why_line"].lower()


def test_schedule_dissemination_and_readback_summary():
    recipe = {
        "version": 1,
        "action": "sequential_plan",
        "params": {
            "steps": [
                {"desk": "desk", "recipe": {"version": 1, "action": "summarize_note", "params": {"text": "Shipped v1."}}, "uses_previous_output": False, "gpu_heavy": False},
                {"desk": "f18", "recipe": {"version": 1, "action": "f18_studio", "params": {"studio": "bookkeeping", "mode": "do", "inputs": {"opening": "100", "entries": "25\n-10", "closing": "115"}}}, "uses_previous_output": False, "gpu_heavy": False},
                {"desk": "studio", "recipe": {"version": 1, "action": "pdf", "params": {"title": "Report", "text": "body"}}, "uses_previous_output": True, "gpu_heavy": False},
            ],
            "planner_model": "local-second",
            "model_calls": 1,
            "gpu_heavy_count": 0,
        },
    }
    sched = build_job_schedule(recipe)
    assert len(sched) == 3
    assert [s["archetype_id"] for s in sched] == ["bookshelf_nook", "ledger_desk", "bookshelf_nook"]
    assert sched[0]["pantheon_seat"] == "Athena"
    assert sched[1]["pantheon_seat"] == "The Steward"
    assert sched[2]["depends_on"] == [2]

    summary = build_readback_summary("yo summarize, check bread, make pdf", recipe, sched)
    assert summary.startswith("Here's what I heard:")
    assert "Bookshelf Nook" in summary
    assert "Ledger Desk" in summary
    assert "60 FPS" in summary


def test_live_desk_registry_watch_slowdown_and_artifact_previews(tmp_path: Path):
    events: list[dict] = []
    reg = LiveDeskRegistry(publish=events.append)

    assert len(reg.snapshot()["desks"]) == len(DESK_CATALOG) == 10

    # Arm watch on light_table before build starts
    w1 = reg.set_watching("light_table", True)
    assert w1["watching"] is True
    assert w1["watch_slowdown_active"] is False
    assert "slightly slow" in w1["watch_slowdown_note"].lower()

    sched = build_job_schedule({
        "version": 1,
        "action": "f18_studio",
        "params": {"studio": "brand", "mode": "do", "inputs": {"name": "Nova", "color": "#23534c"}},
    })
    reg.start_job("genie-test1", "Brand wordmark", sched, "Summary readback.")
    running = reg.update_step("genie-test1", 1, status="running", progress_pct=45, status_line="Drawing SVG...", log_line="Step 1 running")
    assert running is not None
    assert running["watch_slowdown_active"] is True
    assert "slows build progress" in running["watch_slowdown_note"].lower()

    # Build safe SVG preview from F18 brand JSON output
    brand_json = tmp_path / "studio-brand.json"
    brand_json.write_text(json.dumps({
        "summary": "Vector wordmark for Nova",
        "artifact": {"svg": "<svg xmlns='http://www.w3.org/2000/svg' width='100' height='40'><text>Nova</text></svg>"},
    }), encoding="utf-8")
    prev = build_artifact_preview(brand_json)
    assert prev["kind"] == "svg"
    assert prev["mime"] == "image/svg+xml"
    assert b"<svg" in base64.b64decode(prev["data_b64"])

    done = reg.update_step("genie-test1", 1, status="done", progress_pct=100, status_line="Done", preview=prev, log_line="Finished")
    assert done["state"] == "DONE"
    assert done["preview"]["kind"] == "svg"
    reg.finish_job("genie-test1", "done", "Ready · studio-brand.json")

    snap = reg.snapshot()
    assert snap["desks"]["light_table"]["preview"]["kind"] == "svg"
    assert snap["desks"]["light_table"]["watch_slowdown_active"] is False
    assert any(e["type"] == "desk_build" and e["event"] == "step_running" for e in events)
    assert any(e["type"] == "desk_build" and e["event"] == "job_finished" for e in events)


def test_routes_comp_slang_clarify_schedule_and_live_watch_end_to_end(tmp_path: Path):
    proposals: dict[str, dict] = {}
    events: list[dict] = []
    live_desks = LiveDeskRegistry(publish=events.append)
    set_live_registry(live_desks)

    class _StubRouter:
        skills: dict = {}

        def route(self, prompt, payload_class="P0", confidence=1.0, response_schema=None, schema_name=None, **_kwargs):
            if schema_name == "trollie_slang_interpret":
                if "make that dope thing" in prompt and "Clarifications:" not in prompt:
                    return {
                        "mode": "local-model",
                        "model_calls": 1,
                        "result": json.dumps({
                            "understood": False,
                            "plain_english": "Wants to build something unspecified",
                            "summary_readback": "I heard you want to build a project, but I need to know which kind.",
                            "clarifying_question": "Do you want a brand logo, a PDF summary, or a bookkeeping check?",
                            "canonical_prompt": "",
                            "options": ["Brand wordmark for Nova in #23534c", "Summarize a note into a PDF"],
                        }),
                    }
                return {
                    "mode": "local-model",
                    "model_calls": 1,
                    "result": json.dumps({
                        "understood": True,
                        "plain_english": "Design a brand wordmark for Nova in #23534c",
                        "summary_readback": "Here's what I heard: you want a brand wordmark for Nova in #23534c.",
                        "clarifying_question": "",
                        "canonical_prompt": "Brand wordmark for Nova in #23534c",
                        "options": [],
                    }),
                }
            return {"mode": "declined", "reason": "stub", "model_calls": 0}

    def submit_t2(action, effect, why, data_class="P0", payload=None):
        pid = f"prop-{len(proposals) + 1}"
        row = {"id": pid, "action": action, "effect": effect, "why": why, "data_class": data_class, "payload": payload}
        proposals[pid] = row
        return row

    def confirm_t2(prop_id, action, input_modality="pointer", expected_digest=None):
        row = proposals.pop(prop_id)
        return {**row, "confirmed": True, "input_modality": input_modality}

    ctx = {
        "check_origin": lambda _req: None,
        "check_token": lambda _req: None,
        "require_user_actor": lambda _req, _d: None,
        "is_guest": lambda: False,
        "is_stopped": lambda: False,
        "active_profile_id": lambda: "adult-1",
        "state_root": tmp_path,
        "submit_t2_proposal": submit_t2,
        "confirm_and_consume_t2_proposal": confirm_t2,
        "intent_router": _StubRouter(),
        "live_desks": live_desks,
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    client = TestClient(app)

    try:
        # 1. Unintelligible prompt -> clarification round 1
        r_gib = client.post("/api/comp/intent/plan", json={"text": "asdfghjkl qwrtyp", "data_class": "P0"})
        assert r_gib.status_code == 200
        b_gib = r_gib.json()
        assert b_gib["status"] == "needs_input"
        assert b_gib["clarification"]["kind"] == "trollie_dialogue"
        assert b_gib["readback_summary"]

        # 2. Vague slang -> multi-turn clarification -> resolved into brand wordmark plan!
        r_vague = client.post("/api/comp/intent/plan", json={"text": "yo make that dope thing", "data_class": "P0"})
        assert r_vague.status_code == 200
        b_vague = r_vague.json()
        assert b_vague["status"] == "needs_input"
        assert b_vague["clarification"]["kind"] == "trollie_dialogue"

        r_clar = client.post("/api/comp/intent/plan", json={
            "text": "a brand wordmark for Nova in #23534c",
            "data_class": "P0",
            "clarification_context": b_vague["clarification"]["context"],
        })
        assert r_clar.status_code == 200
        b_clar = r_clar.json()
        assert b_clar["status"] == "planned"
        assert b_clar["readback_summary"].startswith("Here's what I heard:")
        assert b_clar["schedule"][0]["archetype_id"] == "light_table"
        assert b_clar["schedule"][0]["pantheon_seat"] == "Poseidon"

        # 3. Arm live watch on light_table, then confirm and verify SVG preview + start confirmation!
        r_w = client.post("/api/comp/desks/light_table/watch", json={"watching": True})
        assert r_w.status_code == 200
        assert r_w.json()["desk"]["watching"] is True

        r_conf = client.post("/api/comp/intent/confirm", json={
            "proposal_id": b_clar["t2_proposal"]["id"],
            "input_modality": "pointer",
            "plan_sha256": b_clar["plan_sha256"],
        })
        assert r_conf.status_code == 200
        b_conf = r_conf.json()
        assert b_conf["ok"] is True
        assert "Confirmed and started!" in b_conf["start_confirmation"]
        assert b_conf["schedule"][0]["archetype_id"] == "light_table"

        # Poll briefly for background thread completion and verify live desk preview populated
        import time
        tid = b_conf["task_id"]
        for _ in range(40):
            st = client.get(f"/api/comp/intent/jobs/{tid}").json()
            if st["task"]["state"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.05)
        assert st["task"]["state"] == "done"

        live = client.get("/api/comp/desks/live").json()
        lt = live["desks"]["light_table"]
        assert lt["state"] == "DONE"
        assert lt["preview"]["kind"] == "svg"
        assert any(e.get("desk", {}).get("watch_slowdown_active") is True for e in events)
    finally:
        set_live_registry(None)
