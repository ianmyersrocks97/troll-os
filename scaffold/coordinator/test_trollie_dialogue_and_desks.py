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
    assert "step status updates live" in w1["watch_slowdown_note"].lower()
    assert "10-20%" not in w1["watch_slowdown_note"]

    sched = build_job_schedule({
        "version": 1,
        "action": "f18_studio",
        "params": {"studio": "brand", "mode": "do", "inputs": {"name": "Nova", "color": "#23534c"}},
    })
    reg.start_job("genie-test1", "Brand wordmark", sched, "Summary readback.", profile_id="owner", generation=(1, 0))
    running = reg.update_step("genie-test1", 1, status="running", progress_pct=0, status_line="Running...", log_line="Step 1 running")
    assert running is not None
    assert running["watch_slowdown_active"] is True
    assert "shares system resources" in running["watch_slowdown_note"].lower()
    assert "10-20%" not in running["watch_slowdown_note"]
    assert "intermediate build snapshot" not in running["watch_slowdown_note"].lower()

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

    snap = reg.snapshot(profile_id="owner", generation=(1, 0))
    assert snap["desks"]["light_table"]["preview"]["kind"] == "svg"
    assert snap["desks"]["light_table"]["watch_slowdown_active"] is False
    # Hub events must be strictly content-free signals (H1).
    assert events and all(set(e.keys()) == {"type", "event"} and e["type"] == "desk_changed" for e in events)
    assert "Nova" not in json.dumps(events)
    assert "Brand wordmark" not in json.dumps(events)
    assert "Summary readback" not in json.dumps(events)

    # Another profile sees only clean IDLE desks (H1).
    other = reg.snapshot(profile_id="other-profile", generation=(1, 0))
    assert other["active_job"] is None
    assert other["recent_jobs"] == []
    assert other["desks"]["light_table"]["state"] == "IDLE"
    assert other["desks"]["light_table"]["preview"] is None

    # clear() bumps epoch so stale updates cannot repopulate state (H1).
    reg.clear()
    assert reg.update_step("genie-test1", 1, status="running", progress_pct=50, status_line="stale") is None
    assert reg.snapshot(profile_id="owner", generation=(1, 0))["recent_jobs"] == []

    # L4: finished jobs are trimmed from _jobs alongside _recent_job_ids.
    for i in range(20):
        tid = f"genie-trim-{i}"
        reg.start_job(tid, f"job {i}", sched, "", profile_id="owner", generation=(1, 0))
        reg.finish_job(tid, "done", "done")
    assert len(reg._jobs) <= 12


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
        assert all(set(e.keys()) == {"type", "event"} and e["type"] == "desk_changed" for e in events)
        assert "Nova" not in json.dumps(events)
        assert "studio-brand.json" not in json.dumps(events)
    finally:
        set_live_registry(None)


def test_r14_h1_desks_live_enforces_private_profile_guest_and_worker(tmp_path: Path):
    from fastapi import HTTPException

    events: list[dict] = []
    live_desks = LiveDeskRegistry(publish=events.append)
    set_live_registry(live_desks)
    state = {"pid": "owner-1", "guest": False, "role": "user", "gen": 1}
    proposals: dict[str, dict] = {}

    def require_actor(req, _detail):
        if req.headers.get("X-Role") == "worker":
            raise HTTPException(403, "worker cannot read private user data")

    def is_guest():
        return state["guest"]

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
        "require_user_actor": require_actor,
        "is_guest": is_guest,
        "is_stopped": lambda: False,
        "active_profile_id": lambda: state["pid"],
        "state_root": tmp_path,
        "submit_t2_proposal": submit_t2,
        "confirm_and_consume_t2_proposal": confirm_t2,
        "live_desks": live_desks,
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    client = TestClient(app)
    secret_note = "Private rhubarb opal diagnosis 98765"

    try:
        r_plan = client.post("/api/comp/intent/plan", json={"text": f"Summarize this note: {secret_note}", "data_class": "P0"})
        assert r_plan.status_code == 200
        bp = r_plan.json()
        r_conf = client.post("/api/comp/intent/confirm", json={
            "proposal_id": bp["t2_proposal"]["id"],
            "input_modality": "pointer",
            "plan_sha256": bp["plan_sha256"],
        })
        assert r_conf.status_code == 200
        import time
        tid = r_conf.json()["task_id"]
        for _ in range(40):
            st = client.get(f"/api/comp/intent/jobs/{tid}").json()
            if st["task"]["state"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.05)
        assert st["task"]["state"] == "done"

        # Owner sees the private preview.
        r_owner = client.get("/api/comp/desks/live")
        assert r_owner.status_code == 200
        assert secret_note in json.dumps(r_owner.json())

        # Worker token is blocked (403) and hub events never carried the private note.
        assert client.get("/api/comp/desks/live", headers={"X-Role": "worker"}).status_code == 403
        assert client.post("/api/comp/desks/bookshelf_nook/watch", json={"watching": True}, headers={"X-Role": "worker"}).status_code == 403
        assert secret_note not in json.dumps(events)

        # Guest session is blocked (403).
        state["guest"] = True
        assert client.get("/api/comp/desks/live").status_code == 403
        state["guest"] = False

        # Another profile sees only empty IDLE desks, never owner-1's note.
        state["pid"] = "other-2"
        r_other = client.get("/api/comp/desks/live")
        assert r_other.status_code == 200
        assert secret_note not in json.dumps(r_other.json())
        assert r_other.json()["active_job"] is None
    finally:
        set_live_registry(None)


def test_r14_m1_keywords_inside_note_do_not_override_explicit_request(tmp_path: Path):
    from scaffold.coordinator.sequential_planner import recognize_f18_studio

    cases = [
        ("Summarize this note: The data shows 10, 20 and 30 units sold across regions.", "summarize_note"),
        ("Summarize this note: Our brand called Nova uses color #23534c everywhere.", "summarize_note"),
        ("Create a PDF called Report: the data for May was 10, 20 and 30.", "pdf"),
    ]
    for prompt, want_action in cases:
        assert recognize_f18_studio(prompt) is None, f"F18 hijacked: {prompt}"

    ctx = {
        "check_origin": lambda _req: None,
        "check_token": lambda _req: None,
        "require_user_actor": lambda _req, _d: None,
        "is_guest": lambda: False,
        "is_stopped": lambda: False,
        "active_profile_id": lambda: "owner-1",
        "state_root": tmp_path,
        "submit_t2_proposal": lambda action, effect, why, data_class="P0", payload=None: {
            "id": "p-1", "action": action, "effect": effect, "why": why, "data_class": data_class, "payload": payload,
        },
        "confirm_and_consume_t2_proposal": lambda *a, **kw: {},
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    client = TestClient(app)
    for prompt, want_action in cases:
        r = client.post("/api/comp/intent/plan", json={"text": prompt, "data_class": "P0"})
        assert r.status_code == 200, (prompt, r.text)
        body = r.json()
        assert body["status"] == "planned", (prompt, body)
        assert body["schedule"][0]["action"] == want_action, (prompt, body["schedule"])


def test_r14_m2_slang_preserves_literal_note_and_quoted_title_end_to_end(tmp_path: Path):
    import time

    # Quoted text before colon must remain untouched.
    q_norm, _ = normalize_slang('Create a PDF called "My fire logo": hello world')
    assert '"My fire logo"' in q_norm

    # Narrative prose after colon containing "Next" and "cook up" and "for real" must remain untouched.
    raw = "yo rundown on this note: Bob was tired. Next he wanted to cook up dinner for real friends."
    norm, _ = normalize_slang(raw)
    assert "Bob was tired. Next he wanted to cook up dinner for real friends." in norm

    proposals: dict[str, dict] = {}
    ctx = {
        "check_origin": lambda _req: None,
        "check_token": lambda _req: None,
        "require_user_actor": lambda _req, _d: None,
        "is_guest": lambda: False,
        "is_stopped": lambda: False,
        "active_profile_id": lambda: "owner-1",
        "state_root": tmp_path,
        "submit_t2_proposal": lambda action, effect, why, data_class="P0", payload=None: proposals.setdefault(
            f"p-{len(proposals)+1}",
            {"id": f"p-{len(proposals)+1}", "action": action, "effect": effect, "why": why, "data_class": data_class, "payload": payload},
        ),
        "confirm_and_consume_t2_proposal": lambda prop_id, action, input_modality="pointer", expected_digest=None: {
            **proposals.pop(prop_id), "confirmed": True, "input_modality": input_modality,
        },
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    client = TestClient(app)

    r_plan = client.post("/api/comp/intent/plan", json={"text": raw, "data_class": "P0"})
    assert r_plan.status_code == 200
    bp = r_plan.json()
    assert bp["status"] == "planned"
    r_conf = client.post("/api/comp/intent/confirm", json={
        "proposal_id": bp["t2_proposal"]["id"],
        "input_modality": "pointer",
        "plan_sha256": bp["plan_sha256"],
    })
    assert r_conf.status_code == 200
    tid = r_conf.json()["task_id"]
    for _ in range(40):
        st = client.get(f"/api/comp/intent/jobs/{tid}").json()
        if st["task"]["state"] in ("done", "failed", "cancelled"):
            break
        time.sleep(0.05)
    assert st["task"]["state"] == "done"
    out = client.get(f"/api/comp/intent/jobs/{tid}/output").text
    assert "Next he wanted to cook up dinner for real friends." in out


def test_r14_l8_dialogue_token_expiry_and_round_cap():
    secret = b"k" * 32
    expired = make_dialogue_token(
        secret, "adult-1", (1, 0),
        original_text="yo thing",
        history=[],
        round_num=2,
        partial_summary="Need detail",
        ttl_seconds=-10,
    )
    with pytest.raises(ValueError, match="expired"):
        verify_dialogue_token(expired, secret, "adult-1", (1, 0))

    capped = build_clarification_reply(
        original_text="yo thing",
        latest_text="still dunno",
        prior_history=[{"q": "q", "a": "a"}] * 7,
        round_num=8,
        secret=secret, pid="adult-1", gen=(1, 0),
        router=None,
    )
    assert capped["status"] == "needs_input"
    assert capped["clarification"] is None


def test_r15_m3_and_l3_quoted_text_and_spacing_verbatim():
    raw = 'yo rundown on this note: "Boss said then check the bread and cook up dinner"'
    norm, changed = normalize_slang(raw)
    assert changed is True
    assert '"Boss said then check the bread and cook up dinner"' in norm

    spaced = 'yo bruh  "yo bruh  double , space fr"'
    spaced_norm, _ = normalize_slang(spaced)
    assert '"yo bruh  double , space fr"' in spaced_norm


def test_r15_h1_owner_sees_live_desk_and_preview_via_real_create_app(tmp_path: Path):
    import contextlib
    import time
    from scaffold.coordinator.server import create_app
    from scaffold.v4_runtime.router import DirectRouter

    user_hdr = {"X-HG-Token": "r15-user-token-000000"}
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>r15</title>", encoding="utf-8")
    app = create_app(
        tmp_path / "state",
        token=user_hdr["X-HG-Token"],
        hive_token="r15-hive-token-000000",
        html_path=html,
        use_dbos=False,
    )
    orig_choice = DirectRouter._local_choice
    DirectRouter._local_choice = lambda self: contextlib.nullcontext({"endpoint": None, "model": None, "reason": "test_stub"})
    try:
        with TestClient(app, base_url="http://127.0.0.1:8765") as client:
            note = "Owner visible rhubarb summary 4242"
            r_plan = client.post(
                "/api/comp/intent/plan",
                headers=user_hdr,
                json={"text": f"Summarize this note: {note}", "data_class": "P0"},
            )
            assert r_plan.status_code == 200, r_plan.text
            bp = r_plan.json()
            assert bp["status"] == "planned", bp

            r_conf = client.post(
                "/api/comp/intent/confirm",
                headers=user_hdr,
                json={
                    "proposal_id": bp["t2_proposal"]["id"],
                    "input_modality": "pointer",
                    "plan_sha256": bp["plan_sha256"],
                },
            )
            assert r_conf.status_code == 200, r_conf.text
            tid = r_conf.json()["task_id"]
            st = {}
            for _ in range(80):
                st = client.get(f"/api/comp/intent/jobs/{tid}", headers=user_hdr).json()
                if st["task"]["state"] in ("done", "failed", "cancelled"):
                    break
                time.sleep(0.05)
            assert st["task"]["state"] == "done", st

            # Owner MUST see the completed job, DONE desk, and non-empty preview with real f17_gates active.
            r_live = client.get("/api/comp/desks/live", headers=user_hdr)
            assert r_live.status_code == 200
            live = r_live.json()
            assert live["active_job"] is not None
            assert live["recent_jobs"]
            desk = live["desks"]["bookshelf_nook"]
            assert desk["state"] == "DONE"
            assert desk["preview"] is not None
            assert note in json.dumps(desk["preview"])

            r_watch = client.post(
                "/api/comp/desks/bookshelf_nook/watch",
                headers=user_hdr,
                json={"watching": True},
            )
            assert r_watch.status_code == 200
            assert r_watch.json()["desk"]["state"] == "DONE"
            assert r_watch.json()["desk"]["preview"] is not None

            # Profile switch clears state and isolates profile B.
            app.state.live_desks.clear()
            r_after = client.get("/api/comp/desks/live", headers=user_hdr)
            assert r_after.status_code == 200
            assert r_after.json()["recent_jobs"] == []
            assert r_after.json()["desks"]["bookshelf_nook"]["state"] == "IDLE"
    finally:
        DirectRouter._local_choice = orig_choice
