from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from grammar import match_closed_grammar
from job_manager import DurableJobManager, ExecutorUnavailableError
from pipecat_pipeline import TurnGuardStage, build_voice_pipeline_chain, normalize_visual_event
from smart_turn import SmartTurnController


def test_upstream_grammar_and_smart_turn_separation() -> None:
    # Upstream STOP variants match global STOP
    for phrase in ("stop", "stop talking", "stop everything", "um hey trollie please stop"):
        m = match_closed_grammar(phrase)
        assert m is not None and m.command == "stop", phrase

    # "wait" / "hold on" pause speech only, never latch global STOP
    ctrl = SmartTurnController()
    ctrl.begin_speaking("Explaining something in detail right now.")
    d_wait = ctrl.evaluate("wait", silence_ms=0, speech_ms=200)
    assert d_wait.action == "barge_in_pause"
    d_hold = ctrl.evaluate("hold on", silence_ms=0, speech_ms=250)
    assert d_hold.action == "barge_in_pause"

    # Mid-thought trailing word waits patiently
    d1 = ctrl.evaluate("So I was thinking we should check into", silence_ms=950, is_final=False)
    assert d1.action == "wait"
    assert d1.reason == "thinking_pause_incomplete_clause"
    assert d1.wait_ms > 1000

    # Complete utterance commits
    assert ctrl.evaluate("Can you check my notes from yesterday?", silence_ms=900, is_final=True).action == "commit"

    # Backchannel & echo suppressed while speaking; multi-word barge-in yields; STOP always wins
    ctrl.begin_speaking("I am researching that on your home PC right now.")
    assert ctrl.evaluate("mm-hmm", silence_ms=0, speech_ms=250).action == "ignore_backchannel"
    assert ctrl.evaluate("researching that on your home pc", silence_ms=0, speech_ms=600).action == "ignore_echo"
    assert ctrl.evaluate("actually look at the android branch instead", silence_ms=0, speech_ms=600).action == "barge_in_yield"

    ctrl.begin_speaking("Long explanation")
    stop_res = ctrl.evaluate("please stop talking", silence_ms=0, speech_ms=150)
    assert stop_res.action == "barge_in_stop"
    assert stop_res.model_calls == 0


def test_pipecat_complete_9_stage_chain_and_visual_normalization() -> None:
    stopped = []
    paused = []

    async def _run() -> None:
        async def _on_stop() -> None:
            stopped.append(True)

        async def _on_pause() -> None:
            paused.append(True)

        guard = TurnGuardStage(SmartTurnController(), on_stop=_on_stop, on_pause_speech=_on_pause)
        chain = build_voice_pipeline_chain(
            transport_input="in",
            stt="whisper",
            turn_guard=guard,
            user_aggregator="u_agg",
            llm="ollama",
            tts="kokoro",
            visual_bridge="vis",
            transport_output="out",
            assistant_aggregator="a_agg",
        )
        assert len(chain.as_list()) == 9

        # DataChannel pause & stop controls work (stop also halts speech immediately and blocks stale speaking frames)
        assert await guard.handle_datachannel_control({"type": "barge_in_pause"}) == "paused"
        assert await guard.handle_datachannel_control({"type": "barge_in_stop"}) == "stopped"
        assert len(paused) == 2 and len(stopped) == 1
        guard.mark_bot_started_speaking("Stale frame right after STOP")
        assert guard.controller.speaking is False

        # Once STOP is cleared, mark_bot_started_speaking -> mark_bot_stopped_speaking resets speaking state
        guard.clear_stop()
        guard.mark_bot_started_speaking("What color would you like?")
        assert guard.controller.speaking is True
        guard.mark_bot_stopped_speaking()
        assert guard.controller.speaking is False
        d_blue = await guard.process_transcript("Blue.", silence_ms=900, is_final=True)
        assert d_blue.action == "commit"

        # Blocker #6: spoken approval routes directly when a job is waiting_approval
        approvals: list[str] = []

        async def _approve(dec: str) -> dict:
            approvals.append(dec)
            return {"task_id": "t1", "state": "active"}

        guard2 = TurnGuardStage(
            SmartTurnController(),
            on_approve_pending=_approve,
            has_pending_approval=lambda: True,
        )
        d_appr = await guard2.process_transcript("go ahead", silence_ms=0, is_final=True)
        assert d_appr.reason == "explicit_approval_decision"
        assert approvals == ["approve"]

        # snake_case tool args normalize to camelCase for mobile client
        ev = normalize_visual_event({"model3d_id": "kraken", "pantheon_style_id": "origami_folder", "mood": "yay"})
        assert ev == {"type": "visual", "model3dId": "kraken", "pantheonStyleId": "origami_folder", "mood": "yay"}

    asyncio.run(_run())


def test_durable_job_manager_refuses_without_executor_recovers_failures_and_enforces_pc_stop_clear() -> None:
    async def _ok_exec(job: dict) -> str:
        await asyncio.sleep(0.02)
        return f"Done: {job['text']}"

    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "bridge.sqlite"

        # 1. Without a real executor, enqueue MUST refuse instead of faking success
        no_exec_mgr = DurableJobManager(db)
        with pytest.raises(ExecutorUnavailableError):
            no_exec_mgr.enqueue(text="Delete old drafts", idempotency_key="no-exec-1")

        # 2. With an executor, enqueue + idempotency + queue work
        mgr = DurableJobManager(db, executor=_ok_exec)
        job1, disp1 = mgr.enqueue(text="Research Pipecat turn latency", idempotency_key="k-1")
        assert disp1 == "active"
        dup, disp_dup = mgr.enqueue(text="Research Pipecat turn latency", idempotency_key="k-1")
        assert disp_dup == "duplicate" and dup["task_id"] == job1["task_id"]

        job2, disp2 = mgr.enqueue(text="Delete old temporary exports", idempotency_key="k-2")
        assert disp2 == "queued" and job2["needs_approval"] is True

        # 3. Simulate crash/restart while job1 is active -> startup recovery marks job1 'failed'
        #    AND promotes job2 into waiting_approval automatically without replaying job1!
        mgr_restarted = DurableJobManager(db, executor=_ok_exec)
        j1_after = mgr_restarted.get_job(job1["task_id"])
        assert j1_after is not None and j1_after["state"] == "failed"

        j2_after = mgr_restarted.get_job(job2["task_id"])
        assert j2_after is not None and j2_after["state"] == "waiting_approval"
        assert mgr_restarted.resume_queue() is None  # already busy, never promotes second job

        # 4. Global STOP halts waiting_approval; phone resume_queue refuses until pc_clear_stop()
        assert mgr_restarted.trigger_stop() == 1
        assert mgr_restarted.stop_latched is True
        with pytest.raises(PermissionError):
            mgr_restarted.resume_queue()
        with pytest.raises(PermissionError):
            mgr_restarted.enqueue(text="Blocked", idempotency_key="k-3")

        mgr_restarted.pc_clear_stop()
        assert mgr_restarted.stop_latched is False


def test_failing_executor_marks_failed_and_promotes_next_job() -> None:
    events: list[dict] = []

    async def _flaky_exec(job: dict) -> str:
        if "boom" in job["text"]:
            raise RuntimeError("boom failure")
        await asyncio.sleep(0.02)
        return f"Recovered: {job['text']}"

    async def _run() -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "fail.sqlite"

            async def _on_event(ev: dict) -> None:
                events.append(ev)

            mgr = DurableJobManager(db, executor=_flaky_exec, on_event=_on_event)
            j1, _ = mgr.enqueue(text="Run boom test", idempotency_key="f-1")
            j2, _ = mgr.enqueue(text="Follow-up lookup", idempotency_key="f-2")
            mgr.start_background_job(j1["task_id"])
            await asyncio.sleep(0.18)

            j1_done = mgr.get_job(j1["task_id"])
            j2_done = mgr.get_job(j2["task_id"])
            assert j1_done is not None and j1_done["state"] == "failed"
            assert j2_done is not None and j2_done["state"] == "completed"
            assert any(e.get("type") == "job_failed" for e in events)
            assert any(e.get("type") == "job_completed" for e in events)

    asyncio.run(_run())


def test_fastapi_bridge_security_tickets_and_stop_invariants() -> None:
    from fastapi.testclient import TestClient
    from server import create_app

    async def _real_exec(job: dict) -> str:
        return f"Executed: {job['text']}"

    with tempfile.TemporaryDirectory() as td:
        # 1. Bridge refuses to start without a non-empty token
        with pytest.raises(ValueError):
            create_app(Path(td) / "noauth.sqlite", bearer_token="")

        app = create_app(Path(td) / "http_bridge.sqlite", bearer_token="secret-token", executor=_real_exec)
        client = TestClient(app)

        # 2. Foreign Origin is refused (403)
        assert client.get("/api/v4/phone/health", headers={"Origin": "https://evil.example"}).status_code == 403
        assert client.get("/api/v4/phone/health").status_code == 200

        # 3. Auth enforced
        assert client.get("/api/v4/phone/state").status_code == 401
        headers = {"Authorization": "Bearer secret-token", "X-HG-Device-Id": "pixel-test"}

        # 4. Single-use WebSocket ticket required (no bearer token in URL!)
        t_resp = client.post("/api/v4/phone/stream-ticket", headers=headers)
        assert t_resp.status_code == 200
        ticket = t_resp.json()["ticket"]

        with client.websocket_connect(f"/api/v4/phone/stream?ticket={ticket}") as ws:
            hello = ws.receive_json()
            assert hello["type"] == "hello"

            resp = client.post(
                "/api/v4/phone/dispatch",
                headers=headers,
                json={"text": "Delete old temporary builds", "idempotency_key": "ws-1"},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["task"]["state"] == "waiting_approval"
            ev = ws.receive_json()
            assert ev["type"] == "job_updated"

            # Enqueue second approval job behind it (Blocker #11)
            resp2 = client.post(
                "/api/v4/phone/dispatch",
                headers=headers,
                json={"text": "Remove stale archive folder", "idempotency_key": "ws-2"},
            )
            assert resp2.status_code == 200
            assert resp2.json()["task"]["state"] == "queued"
            assert ws.receive_json()["type"] == "job_updated"

            # Reject job 1 -> job 2 promoted to waiting_approval AND broadcast over WS!
            rej = client.post(
                "/api/v4/phone/approve",
                headers=headers,
                json={"task_id": data["task"]["task_id"], "decision": "reject", "revision": 1},
            )
            assert rej.status_code == 200
            assert rej.json()["promoted_task"]["state"] == "waiting_approval"
            ev_rej = ws.receive_json()
            ev_prom = ws.receive_json()
            assert ev_rej["job"]["state"] == "rejected"
            assert ev_prom["type"] == "job_updated"
            assert ev_prom["job"]["state"] == "waiting_approval"

            # STOP latches and phone /resume MUST return 409 until PC clears STOP
            stop_resp = client.post("/api/v4/phone/stop", headers=headers)
            assert stop_resp.status_code == 200 and stop_resp.json()["stop_latched"] is True
            assert ws.receive_json()["type"] == "stop_state"
            assert client.post("/api/v4/phone/resume", headers=headers).status_code == 409

            # Blocker #7: PC-local clear-stop requires X-HG-PC-Local: 1 and clears STOP
            assert client.post("/api/v4/phone/pc/clear-stop", headers=headers).status_code == 403
            clr = client.post(
                "/api/v4/phone/pc/clear-stop",
                headers={**headers, "X-HG-PC-Local": "1"},
            )
            assert clr.status_code == 200 and clr.json()["stop_latched"] is False
            assert ws.receive_json() == {"type": "stop_state", "stop_latched": False, "stop_incomplete": False}

        # Reusing the single-use ticket must fail
        with pytest.raises(Exception):
            with client.websocket_connect(f"/api/v4/phone/stream?ticket={ticket}"):
                pass


def test_executor_env_resolution_and_r3_safety_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    from executors import make_local_llm_executor, resolve_executor_from_env
    from pipecat_pipeline import DEFAULT_OPENAI_TTS_VOICE, TurnGuardStage

    monkeypatch.delenv("TROLLIE_EXECUTOR", raising=False)
    assert resolve_executor_from_env() is None
    monkeypatch.setenv("TROLLIE_EXECUTOR", "llm")
    assert callable(resolve_executor_from_env())

    # B1: default TTS voice must be a valid OpenAI voice (not 'af_heart')
    assert DEFAULT_OPENAI_TTS_VOICE in ("alloy", "echo", "fable", "onyx", "nova", "shimmer")

    # B5: local LLM executor refuses destructive / side-effect action jobs (including email/clean up/move/turn off)
    #     while allowing read-only questions like "What is the latest git commit about?"
    from executors import CoordinatorEscalationError, is_side_effect_request

    for side_eff in (
        "Delete old builds on my PC",
        "clean up my downloads",
        "email Bob about the meeting",
        "move my photos to archive",
        "turn off my computer",
    ):
        assert is_side_effect_request(side_eff) is True, side_eff
    assert is_side_effect_request("What is the latest git commit about?") is False

    llm_exec = make_local_llm_executor(base_url="http://127.0.0.1:99999/v1")
    with pytest.raises(RuntimeError, match="research/Q&A-only"):
        asyncio.run(llm_exec({"text": "Delete old builds on my PC", "needs_approval": True}))

    # R4-2: Promoted queued job has revision >= 2 but user_approved == False, and CoordinatorEscalationError
    #       transitions it to waiting_approval instead of auto-approving!
    with tempfile.TemporaryDirectory() as td:
        async def _escalating_exec(job: dict) -> str:
            if not job.get("user_approved"):
                raise CoordinatorEscalationError("coord-99", 1, "Harmonia escalated task")
            return "Approved and completed"

        mgr = DurableJobManager(Path(td) / "esc.sqlite", executor=_escalating_exec)
        j1, _ = mgr.enqueue(text="Quick lookup 1", idempotency_key="esc-1")
        j2, _ = mgr.enqueue(text="Quick lookup 2", idempotency_key="esc-2")
        mgr.decide(task_id=j1["task_id"], decision="complete", revision=1, summary="done")
        j2_promoted = mgr.get_job(j2["task_id"])
        assert j2_promoted is not None
        assert j2_promoted["revision"] == 2
        assert j2_promoted["user_approved"] is False

        async def _run_esc() -> None:
            mgr.start_background_job(j2["task_id"])
            await asyncio.sleep(0.08)

        asyncio.run(_run_esc())
        j2_after = mgr.get_job(j2["task_id"])
        assert j2_after is not None and j2_after["state"] == "waiting_approval" and j2_after["user_approved"] is False

    # R4-3 / R5 Blocker 3: Python grammar matches mid-sentence & multi-clause STOPs and rejects questions/negations
    for must_stop in (
        "don't do that, stop!",
        "delete the last one, stop",
        "do the research on cats stop",
        "please do stop",
        "No, stop, don't delete that!",
        "Wait, stop, don't do that.",
        "No! Stop! Wait!",
        "no stop it",
        "wait stop that",
        "actually stop it",
        "no no stop it",
        "no wait stop it",
        "no please stop it",
        "that's wrong stop it",
        "don't do that stop it",
        "yeah stop it",
        "I said stop it",
        "no trollie stop it",
        "nope stop it",
        "shut up stop talking",
        "that is wrong stop it",
    ):
        m = match_closed_grammar(must_stop)
        assert m is not None and m.command == "stop", must_stop
    for must_not in (
        "the build didn't stop",
        "how do I make it stop",
        "what time does the store stop",
        "I couldn't stop",
        "don't ever stop",
        "do you know when the rain will stop",
        "please don't stop talking",
        "don't stop it",
        "he told me to stop it",
    ):
        m = match_closed_grammar(must_not)
        assert m is None or m.command != "stop", must_not

    # N3 (PC): Speech started BEFORE the approval job entered waiting_approval MUST NOT approve it!
    async def _test_n3_pc() -> None:
        approvals_n3: list[str] = []

        async def _appr(d: str) -> dict:
            approvals_n3.append(d)
            return {}

        guard_n3 = TurnGuardStage(
            SmartTurnController(),
            on_approve_pending=_appr,
            has_pending_approval=lambda: True,
            get_pending_approval_since=lambda: 1000.0,
        )
        # N3 PC: Pre-STT FIFO handles back-to-back utterances AND coughs with no transcript!
        # Cough at t=998.0 (started + stopped with no transcript) -> cleared by mark_user_stopped_speaking
        guard_n3.record_pre_stt_speech_start(now=998.0)
        guard_n3.mark_user_started_speaking()
        guard_n3.mark_user_stopped_speaking()
        # Back-to-back: U1 started at 998.5, U2 ("go ahead") started at 999.7 (BEFORE prompt at 1000.0)
        guard_n3.record_pre_stt_speech_start(now=998.5)
        guard_n3.record_pre_stt_speech_start(now=999.7)
        # U1 exits STT
        guard_n3.mark_user_started_speaking()
        await guard_n3.process_transcript("hello there", silence_ms=900, is_final=True)
        guard_n3.mark_user_stopped_speaking()
        # U2 exits STT AFTER 1000.0, but its pre-STT start was 999.7 < 1000.0 -> BLOCKED!
        guard_n3.mark_user_started_speaking()
        d_b2b = await guard_n3.process_transcript("go ahead", silence_ms=0, is_final=True)
        guard_n3.mark_user_stopped_speaking()
        assert d_b2b.reason == "pre_prompt_speech_ignored_for_approval"
        assert approvals_n3 == []

        # Fresh speech started at t=1001.0 (AFTER job created AND after prior cough) approves cleanly
        guard_n3.record_pre_stt_speech_start(now=1001.0)
        guard_n3.mark_user_started_speaking()
        d_post = await guard_n3.process_transcript("go ahead", silence_ms=0, is_final=True)
        assert d_post.reason == "explicit_approval_decision"
        assert approvals_n3 == ["approve"]

    asyncio.run(_test_n3_pc())

    # N6: Synchronous pc_clear_stop() (used by CLI) MUST refuse when stop_incomplete=True unless force=True
    with tempfile.TemporaryDirectory() as td:
        class _FailStop:
            async def __call__(self, job: dict) -> str:
                return "ok"

            def forward_stop_sync(self) -> bool:
                return False

        mgr_cli = DurableJobManager(Path(td) / "cli.sqlite", executor=_FailStop())
        # N6: _stop_local_db marks stop_incomplete=True IMMEDIATELY when downstream coordinator exists
        mgr_cli._stop_local_db()
        assert mgr_cli.stop_incomplete is True
        with pytest.raises(PermissionError, match="still incomplete"):
            mgr_cli.pc_clear_stop()
        mgr_cli.pc_clear_stop(force=True)
        assert mgr_cli.stop_latched is False

    # N5: Approving during escalation broadcast keeps the NEW runner in _running_tasks so STOP cancels it!
    with tempfile.TemporaryDirectory() as td:
        new_runner_cancelled = []

        async def _esc_then_sleep(job: dict) -> str:
            if not job.get("user_approved"):
                raise CoordinatorEscalationError("c-n5", 1, "escalated")
            try:
                await asyncio.sleep(5)
                return "should have been cancelled"
            except asyncio.CancelledError:
                new_runner_cancelled.append(True)
                raise

        async def _test_n5() -> None:
            mgr_n5: DurableJobManager

            async def _on_ev(ev: dict) -> None:
                job = ev.get("job") or {}
                if ev.get("type") == "job_updated" and job.get("state") == "waiting_approval":
                    # Approve IMMEDIATELY inside the escalation broadcast (before old runner's finally runs!)
                    t, _ = mgr_n5.decide(task_id=job["task_id"], decision="approve", revision=int(job["revision"]))
                    mgr_n5.start_background_job(t["task_id"])

            mgr_n5 = DurableJobManager(Path(td) / "n5.sqlite", executor=_esc_then_sleep, on_event=_on_ev)
            j, _ = mgr_n5.enqueue(text="Escalate me", idempotency_key="n5-1")
            mgr_n5.start_background_job(j["task_id"])
            await asyncio.sleep(0.06)
            assert j["task_id"] in mgr_n5._running_tasks
            await mgr_n5.trigger_stop_async()
            await asyncio.sleep(0.04)
            assert new_runner_cancelled == [True]

        asyncio.run(_test_n5())

    # R5 Blocker 2: LLM tool schema MUST NOT expose approve_pc_job (prevents same-turn dispatch+approve)
    from pipecat_pipeline import VOICE_TOOLS_SCHEMA
    tool_names = [t["function"]["name"] for t in VOICE_TOOLS_SCHEMA]
    assert "approve_pc_job" not in tool_names

    # R4-4 & R5 Medium: Failed downstream coordinator STOP reports stop_incomplete=True AND pc_clear_stop_async refuses while still incomplete
    with tempfile.TemporaryDirectory() as td:
        class _FailingStopExec:
            async def __call__(self, job: dict) -> str:
                return "ok"

            async def forward_stop_async(self) -> bool:
                return False

        mgr_stop = DurableJobManager(Path(td) / "stopinc.sqlite", executor=_FailingStopExec())
        _cnt, confirmed = asyncio.run(mgr_stop.trigger_stop_async())
        assert confirmed is False
        assert mgr_stop.stop_incomplete is True
        assert mgr_stop.state_snapshot()["stop_incomplete"] is True
        with pytest.raises(PermissionError, match="still incomplete"):
            asyncio.run(mgr_stop.pc_clear_stop_async())

    # R5 High: Rejecting an active or escalated coordinator job forwards reject (NOT global STOP!)
    with tempfile.TemporaryDirectory() as td:
        rejected_ids: list[str] = []
        stopped_calls: list[bool] = []

        class _RejectTrackingExec:
            async def __call__(self, job: dict) -> str:
                await asyncio.sleep(5)
                return "done"

            async def forward_stop_async(self) -> bool:
                stopped_calls.append(True)
                return True

            async def forward_reject_async(self, task_id: str) -> bool:
                rejected_ids.append(task_id)
                return True

        mgr_rej = DurableJobManager(Path(td) / "rej.sqlite", executor=_RejectTrackingExec())
        j_act, _ = mgr_rej.enqueue(text="Long running task", idempotency_key="rej-1")

        async def _do_rej() -> None:
            mgr_rej.start_background_job(j_act["task_id"])
            await asyncio.sleep(0.02)
            mgr_rej.decide(task_id=j_act["task_id"], decision="reject", revision=1)
            await mgr_rej.forward_rejection_to_executor(j_act["task_id"])
            await asyncio.sleep(0.02)

        asyncio.run(_do_rej())
        assert rejected_ids == [j_act["task_id"]]
        assert stopped_calls == []
        assert mgr_rej.stop_latched is False

    # R10 Fix #2: If an in-flight /command errors (e.g. 503 after queueing), forward_reject_async must NOT
    # falsely return True — it falls through to /state lookup and stays incomplete if unresolved!
    from executors import CoordinatorExecutor

    async def _test_r10_inflight_err() -> None:
        ce = CoordinatorExecutor(base_url="http://127.0.0.1:99999", token="tok")

        async def _boom():
            raise RuntimeError("HTTP 503 after queueing")

        t = asyncio.create_task(_boom())
        ce._in_flight_tasks["b-1"] = t
        await asyncio.sleep(0)
        ok = await ce.forward_reject_async("b-1", was_active=True, idempotency_key="idem-r10")
        assert ok is False

    asyncio.run(_test_r10_inflight_err())

    # B2 & casual-yeah guard: spoken STOP calls BOTH pause_speech AND on_stop, and casual "yeah" does not approve deletes
    paused: list[bool] = []
    stopped: list[bool] = []
    approved: list[str] = []

    async def _run() -> None:
        async def _p() -> None:
            paused.append(True)

        async def _s() -> None:
            stopped.append(True)

        async def _a(d: str) -> dict:
            approved.append(d)
            return {}

        g = TurnGuardStage(
            SmartTurnController(),
            on_stop=_s,
            on_pause_speech=_p,
            on_approve_pending=_a,
            has_pending_approval=lambda: True,
        )
        # Casual "yeah" must NOT approve a pending job
        await g.process_transcript("yeah", silence_ms=900, is_final=True)
        assert approved == []

        # Spoken STOP must trigger BOTH pause_speech and on_stop
        await g.process_transcript("delete old builds on my PC stop", silence_ms=0, is_final=True)
        assert paused == [True]
        assert stopped == [True]
        assert g.stop_active is True

    asyncio.run(_run())
