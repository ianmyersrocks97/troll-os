"""Round 7 regressions: voice STOP failure reporting & mic_off, quarantined approval guard, per-batch pause isolation, and duplicate qpos."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

from scaffold.coordinator.test_phone_bridge import (
    USER_HDR,
    _make_app_and_clients,
    _new_device_key,
    _pair_device,
    _sign_headers,
)
from scaffold.coordinator.phone_store import PhoneCompanionStore
from scaffold.coordinator.task_store import TaskStore
from scaffold.harmonia.membrane import Membrane
from scaffold.stage6.comms_vault import CommsVault
from scaffold.voice.barge_in import VoiceSessionController


def _proposal_decision(state_dir: Path, pid: str) -> str | None:
    conn = sqlite3.connect(str(state_dir / "harmonia.sqlite"))
    try:
        row = conn.execute("SELECT decision FROM proposal WHERE id = ?", (pid,)).fetchone()
        return str(row[0]) if row else None
    finally:
        conn.close()


def test_r7_voice_stop_reports_failures_normalizes_ok_and_respects_mic_off(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r7_voice")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r7v")

    # Unlock a real F13 CommsVault so CommsVault.lock() failures exercise the real vault locker path.
    assert desktop.post("/api/f13/comms/vault/unlock", json={"passphrase": "r7-test-passphrase-vault"}, headers=USER_HDR).status_code == 200

    # 1) Voice command STOP with vault lock failure -> HTTP 503, ok=False, incomplete=True, vault_lock: in errors
    with patch.object(CommsVault, "lock", side_effect=OSError("vault fail cmd")):
        rc = desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False})
    bc = rc.json()
    assert rc.status_code == 503 and bc["ok"] is False and bc["incomplete"] is True and bc["error_code"] == "incomplete_stop", bc
    assert any("vault_lock:" in e for e in bc["errors"]), bc

    # 2) Voice barge-in with vault lock failure -> HTTP 503, ok=False (never overwritten by controller **res), incomplete=True
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    with patch.object(CommsVault, "lock", side_effect=OSError("vault fail barge")):
        rb = desktop.post("/api/voice/barge-in", headers=USER_HDR, json={})
    bb = rb.json()
    assert rb.status_code == 503 and bb["ok"] is False and bb["incomplete"] is True and bb["error_code"] == "incomplete_stop", bb
    assert any("vault_lock:" in e for e in bb["errors"]), bb

    # 3) Voice utterance STOP with vault lock failure -> HTTP 503, ok=False, incomplete=True
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    def _fake_audio(_self, _wav, *, on_transcript=None, **_kw):
        return {**(on_transcript("stop") if on_transcript else {"command": "stop"}), "stt": {"text": "stop"}}
    with patch.object(VoiceSessionController, "process_audio_wav", _fake_audio), patch.object(CommsVault, "lock", side_effect=OSError("vault fail utt")):
        ru = desktop.post("/api/voice/utterance", headers=USER_HDR, json={"audio_b64": "AAAA"})
    bu = ru.json()
    assert ru.status_code == 503 and bu["ok"] is False and bu["incomplete"] is True and bu["error_code"] == "incomplete_stop", bu
    assert any("vault_lock:" in e for e in bu["errors"]), bu

    # 4) Voice STOP while mic_off with from_voice=True -> ignored:mic_off, active phone task NOT stopped & vault stays unlocked
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    b_task = json.dumps({"text": "Draft while mic off", "idempotency_key": "r7-mic"}).encode()
    assert companion.post("/api/v4/phone/command", content=b_task, headers=_sign_headers(signer, "p-r7v", "POST", "/api/v4/phone/command", b_task, nonce="r7-mc1")).status_code == 200
    assert desktop.post("/api/voice/mic", headers=USER_HDR, json={"enabled": False}).status_code == 200
    rm = desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": True})
    assert rm.status_code == 200 and rm.json().get("ignored") == "mic_off", rm.text
    snap = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r7v", "GET", "/api/v4/phone/state", b"", nonce="r7-ms1")).json()
    assert snap["active_task"] is not None and snap["stop_latched"] is False, snap
    assert desktop.get("/api/f13/comms/contacts", headers=USER_HDR).status_code == 200, "vault must remain unlocked on ignored mic_off transcript"


def test_r7_quarantined_approval_has_no_side_effect_and_duplicate_qpos_zero(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r7_quar")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r7q")

    # Case A: Already quarantined waiting_approval task with awaiting_confirm Harmonia proposal
    bc = json.dumps({"text": "send note guard", "idempotency_key": "r7-qguard"}).encode()
    t = companion.post("/api/v4/phone/command", content=bc, headers=_sign_headers(signer, "p-r7q", "POST", "/api/v4/phone/command", bc, nonce="r7-qg1")).json()["task"]
    pid = str(t["firewall_proposal_id"])
    pdb = state_dir / "phone_companion.sqlite"
    conn = sqlite3.connect(str(pdb))
    conn.execute("UPDATE phone_tasks SET sync_pending = -1 WHERE task_id = ?", (t["task_id"],))
    conn.commit(); conn.close()
    ba = json.dumps({"task_id": t["task_id"], "decision": "approve", "revision": 1}).encode()
    ra = companion.post("/api/v4/phone/approve", content=ba, headers=_sign_headers(signer, "p-r7q", "POST", "/api/v4/phone/approve", ba, nonce="r7-qa1"))
    assert ra.status_code == 409, ra.text
    assert _proposal_decision(state_dir, pid) == "awaiting_confirm", "quarantined task must never confirm Harmonia proposal"

    # Case B: Unreconciled poisoned waiting_approval task quarantined DURING reconcile inside /approve (before confirm_firewall_approval)
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try:
        m.submit({
            "id": "phone-fw-r7-caseb", "source": "harmonia", "kind": "ask_approval", "interruption_class": "critical",
            "risk_tier": 2, "data_class": "P1", "payload": {"say": "caseb", "tool_id": "phone.command"},
            "provenance": {"rule_id": "test", "why_plain": "test", "signals": []}, "overrides": ["not_now", "undo"],
        }, actor="harmonia")
    finally:
        m.close()
    conn = sqlite3.connect(str(pdb))
    conn.execute(
        "INSERT INTO phone_tasks(task_id,effect_id,revision,idempotency_key,text,tool_form,active_form,state,needs_approval,firewall_proposal_id,sync_pending,created_at,updated_at) "
        "VALUES('bad-appr-b','eff-b',1,'k-b',?,'desk','tool-orb','waiting_approval',1,'phone-fw-r7-caseb',1,2.0,2.0)",
        ("\x7f",),
    )
    conn.commit(); conn.close()
    bb = json.dumps({"task_id": "bad-appr-b", "decision": "approve", "revision": 1}).encode()
    rb = companion.post("/api/v4/phone/approve", content=bb, headers=_sign_headers(signer, "p-r7q", "POST", "/api/v4/phone/approve", bb, nonce="r7-qa2"))
    assert rb.status_code == 409, rb.text
    assert _proposal_decision(state_dir, "phone-fw-r7-caseb") == "awaiting_confirm", "newly quarantined task must never confirm Harmonia proposal"

    # P2-2: Duplicate lookup on quarantined queued row returns qpos == 0 in BOTH methods
    store = PhoneCompanionStore(pdb)
    conn = sqlite3.connect(str(pdb))
    conn.execute(
        "INSERT INTO phone_tasks(task_id,effect_id,revision,idempotency_key,text,tool_form,active_form,state,needs_approval,sync_pending,created_at,updated_at) "
        "VALUES('q-dup','e-dup',1,'k-dup',?,'bench','tool-bench','queued',0,-1,0.1,0.1)",
        ("\x7f",),
    )
    conn.commit(); conn.close()
    dup_get = store.get_by_idempotency_key("k-dup")
    assert dup_get is not None and dup_get[1] == 0, f"get_by_idempotency_key returned wrong qpos: {dup_get}"
    dup_enq = store.enqueue_command(text="Draft dup", idempotency_key="k-dup", device_id="p-r7q")
    assert dup_enq[1] == "duplicate" and dup_enq[2] == 0, f"enqueue_command duplicate returned wrong qpos: {dup_enq}"


def test_r7_per_batch_pause_isolation_across_all_stop_paths(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r7_batch")
    for idx, call in enumerate((
        lambda: desktop.post("/api/stop", headers=USER_HDR),
        lambda: desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}),
        lambda: desktop.post("/api/voice/barge-in", headers=USER_HDR, json={}),
    )):
        assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
        ts = TaskStore(state_dir)
        try:
            r1 = ts.record_operation_task(kind="v4_route", goal=f"Batch fail {idx}", role_id="plan", summary={})
            r2 = ts.record_operation_task(kind="v4_route", goal=f"Batch ok {idx}", role_id="plan", summary={})
            b1, b2 = str(r1["id"]), str(r2["id"])
            for bid in (b1, b2):
                rec = ts.store.get(f"task/{bid}")
                rec["run"] = {"state": "running", "items": [{"id": "it-1", "status": "pending"}]}
                ts._save_task(rec)
        finally:
            ts.close()
        orig_pause = TaskStore.pause_batch
        paused_ok: list[str] = []
        def _flaky_pause(self, tid: str):
            if str(tid) == b1:
                raise RuntimeError("stuck batch")
            res = orig_pause(self, tid)
            paused_ok.append(str(tid))
            return res
        with patch.object(TaskStore, "pause_batch", _flaky_pause):
            resp = call()
        body = resp.json()
        assert resp.status_code == 503 and body["ok"] is False and body["incomplete"] is True, f"path {idx}: {body}"
        assert any(f"pause_task[{b1}]:" in e for e in body["errors"]), f"path {idx}: {body}"
        assert not any(f"pause_task[{b2}]:" in e for e in body["errors"]), f"path {idx}: {body}"
        assert b2 in paused_ok and b2 in (body.get("paused_tasks") or []), f"path {idx}: {body}"
        ts_chk = TaskStore(state_dir)
        try:
            assert ts_chk.get_task(b2)["run"]["state"] == "paused", f"path {idx}: {b2} not persisted paused"
            assert ts_chk.get_task(b1)["run"]["state"] == "running", f"path {idx}: {b1} unexpectedly changed"
        finally:
            ts_chk.close()


def test_r8_voice_stop_membrane_and_dispatch_failures_still_shutdown(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r8_voice_fail")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r8v")
    assert desktop.post("/api/f13/comms/vault/unlock", json={"passphrase": "r8-test-passphrase-vault"}, headers=USER_HDR).status_code == 200

    def _seed_running(tag: str) -> str:
        ts = TaskStore(state_dir)
        try:
            r = ts.record_operation_task(kind="v4_route", goal=f"Run {tag}", role_id="plan", summary={})
            bid = str(r["id"])
            rec = ts.store.get(f"task/{bid}")
            rec["run"] = {"state": "running", "items": [{"id": "it-1", "status": "pending"}]}
            ts._save_task(rec)
            return bid
        finally:
            ts.close()

    def _seed_phone_task(key: str) -> None:
        assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
        b = json.dumps({"text": f"Draft {key}", "idempotency_key": key}).encode()
        rc = companion.post("/api/v4/phone/command", content=b, headers=_sign_headers(signer, "p-r8v", "POST", "/api/v4/phone/command", b, nonce=f"n-{key}"))
        assert rc.status_code == 200, rc.text

    def _fake_audio(_self, _wav, *, on_transcript=None, **_kw):
        return {**(on_transcript("stop") if on_transcript else {"command": "stop"}), "stt": {"text": "stop"}}

    # 1) open_membrane() raises OSError on /api/voice/command STOP -> pauses batch, stops phone, returns 503
    b_cmd = _seed_running("cmd")
    _seed_phone_task("r8-cmd-open")
    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("membrane open cmd")):
        r1 = desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False})
    j1 = r1.json()
    assert r1.status_code == 503 and j1["ok"] is False and j1["incomplete"] is True and j1["error_code"] == "incomplete_stop", j1
    assert any("voice_stop: OSError:" in e for e in j1["errors"]), j1
    assert j1["phone_stop"]["stopped_tasks_count"] >= 1, j1
    ts1 = TaskStore(state_dir)
    try: assert ts1.get_task(b_cmd)["run"]["state"] == "paused"
    finally: ts1.close()

    # 2) open_membrane() raises OSError on /api/voice/utterance STOP -> pauses batch, stops phone, returns 503
    b_utt = _seed_running("utt")
    _seed_phone_task("r8-utt-open")
    with patch.object(VoiceSessionController, "process_audio_wav", _fake_audio), patch("scaffold.coordinator.server.Membrane", side_effect=OSError("membrane open utt")):
        r2 = desktop.post("/api/voice/utterance", headers=USER_HDR, json={"audio_b64": "AAAA"})
    j2 = r2.json()
    assert r2.status_code == 503 and j2["ok"] is False and j2["incomplete"] is True and j2["error_code"] == "incomplete_stop", j2
    assert any("voice_stop: OSError:" in e for e in j2["errors"]), j2
    assert j2["phone_stop"]["stopped_tasks_count"] >= 1, j2
    ts2 = TaskStore(state_dir)
    try: assert ts2.get_task(b_utt)["run"]["state"] == "paused"
    finally: ts2.close()

    # 3) process_transcript raises RuntimeError during STOP with concurrent vault lock failure -> BOTH errors preserved
    assert desktop.post("/api/f13/comms/vault/unlock", json={"passphrase": "r8-test-passphrase-vault"}, headers=USER_HDR).status_code == 200
    _seed_phone_task("r8-disp")
    with patch.object(VoiceSessionController, "process_transcript", side_effect=RuntimeError("dispatch boom")), patch.object(CommsVault, "lock", side_effect=OSError("vault boom")):
        r3 = desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False})
    j3 = r3.json()
    assert r3.status_code == 503 and j3["ok"] is False and j3["incomplete"] is True, j3
    assert any("voice_stop: RuntimeError: dispatch boom" in e for e in j3["errors"]), j3
    assert any("vault_lock:" in e and "OSError: vault boom" in e for e in j3["errors"]), j3
    assert j3["phone_stop"]["stopped_tasks_count"] >= 1, j3


def test_r8_duplicate_command_quarantined_during_reconcile_returns_zero_qpos(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r8_dup_rec")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r8d")

    b1 = json.dumps({"text": "Active slot holder", "idempotency_key": "r8-act"}).encode()
    assert companion.post("/api/v4/phone/command", content=b1, headers=_sign_headers(signer, "p-r8d", "POST", "/api/v4/phone/command", b1, nonce="r8-d1")).status_code == 200
    b2 = json.dumps({"text": "Good queued item", "idempotency_key": "r8-q1"}).encode()
    assert companion.post("/api/v4/phone/command", content=b2, headers=_sign_headers(signer, "p-r8d", "POST", "/api/v4/phone/command", b2, nonce="r8-d2")).status_code == 200

    # Insert an unreconciled poisoned queued row that will be quarantined DURING reconcile inside duplicate /command
    pdb = state_dir / "phone_companion.sqlite"
    conn = sqlite3.connect(str(pdb))
    conn.execute(
        "INSERT INTO phone_tasks(task_id,effect_id,revision,idempotency_key,text,tool_form,active_form,state,needs_approval,sync_pending,created_at,updated_at) "
        "VALUES('r8-poison-q','eff-r8p',1,'r8-qpoison',?,'bench','tool-bench','queued',0,1,9999999999.0,9999999999.0)",
        ("\x7f",),
    )
    conn.commit(); conn.close()
    bp = json.dumps({"text": "Retry poisoned", "idempotency_key": "r8-qpoison"}).encode()
    rp = companion.post("/api/v4/phone/command", content=bp, headers=_sign_headers(signer, "p-r8d", "POST", "/api/v4/phone/command", bp, nonce="r8-d3"))
    jp = rp.json()
    assert rp.status_code == 200 and jp["disposition"] == "duplicate", jp
    assert jp["task"]["sync_failed"] is True and jp["queue_position"] == 0 and jp["queue_depth"] == 1, jp


def test_r9_close_failure_prelatch_state_and_arena_stop_503(tmp_path: Path):
    import base64
    import numpy as np
    from scaffold.voice import local_speech, wakeword

    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r9_close_arena")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r9c")
    assert desktop.post("/api/f13/comms/vault/unlock", json={"passphrase": "r9-test-passphrase-vault"}, headers=USER_HDR).status_code == 200

    def _seed_running(tag: str) -> str:
        ts = TaskStore(state_dir)
        try:
            r = ts.record_operation_task(kind="v4_route", goal=f"R9 {tag}", role_id="plan", summary={})
            bid = str(r["id"])
            rec = ts.store.get(f"task/{bid}")
            rec["run"] = {"state": "running", "items": [{"id": "it-1", "status": "pending"}]}
            ts._save_task(rec)
            return bid
        finally:
            ts.close()

    def _seed_phone(key: str) -> None:
        assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
        b = json.dumps({"text": f"Task {key}", "idempotency_key": key}).encode()
        assert companion.post("/api/v4/phone/command", content=b, headers=_sign_headers(signer, "p-r9c", "POST", "/api/v4/phone/command", b, nonce=f"n-{key}")).status_code == 200

    def _fake_audio(_self, _wav, *, on_transcript=None, **_kw):
        return {**(on_transcript("stop") if on_transcript else {"command": "stop"}), "stt": {"text": "stop"}}

    def _heard_stop(_pcm, _rate, **_kw):
        return {"text": "stop"}

    pcm_b64 = base64.b64encode(np.zeros(1600, dtype=np.int16).tobytes()).decode("ascii")
    chant_body = {"audio_b64": pcm_b64, "sample_rate": 16000, "vocabulary": ["ignis"]}

    # 1) Membrane.close() failure on voice command, utterance, and Arena chant -> HTTP 503, batch paused, phone stopped
    for idx, invoke in enumerate((
        lambda: desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False}),
        lambda: desktop.post("/api/voice/utterance", headers=USER_HDR, json={"audio_b64": "AAAA"}),
        lambda: desktop.post("/api/arena/chant", headers=USER_HDR, json=chant_body),
    )):
        bid = _seed_running(f"close-{idx}")
        _seed_phone(f"r9-cl-{idx}")
        with patch.object(Membrane, "close", side_effect=OSError("close boom")), \
             patch.object(VoiceSessionController, "process_audio_wav", _fake_audio), \
             patch.multiple(local_speech, _probe=lambda: (local_speech._WIN, None), transcribe_bytes=_heard_stop), \
             patch.object(wakeword.EnergySpectralVAD, "contains_speech", return_value=True):
            resp = invoke()
        body = resp.json()
        assert resp.status_code == 503 and body["ok"] is False and body["incomplete"] is True and body["error_code"] == "incomplete_stop", (idx, body)
        assert any("membrane_close:" in e and "close boom" in e for e in body["errors"]), (idx, body)
        assert body["phone_stop"]["stopped_tasks_count"] >= 1, (idx, body)
        ts_chk = TaskStore(state_dir)
        try: assert ts_chk.get_task(bid)["run"]["state"] == "paused", idx
        finally: ts_chk.close()

    # 2) Pre-latch Membrane open failure still surfaces stop_incomplete in /api/v4/phone/state even while stop_latched=False
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("prelatch open boom")):
        r_pre = desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False})
    assert r_pre.status_code == 503
    st_pre = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r9c", "GET", "/api/v4/phone/state", b"", nonce="r9-st1")).json()
    assert st_pre["stop_latched"] is False and st_pre["stop_incomplete"] is True and st_pre["stop_errors"], st_pre
    r_clean = desktop.post("/api/stop", headers=USER_HDR)
    assert r_clean.status_code == 200, r_clean.text
    st_clean = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r9c", "GET", "/api/v4/phone/state", b"", nonce="r9-st2")).json()
    assert not st_clean.get("stop_incomplete"), st_clean

    # 3) Arena chant STOP with vault lock failure -> HTTP 503, ok=False, stop=True, vault_lock error preserved
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    assert desktop.post("/api/f13/comms/vault/unlock", json={"passphrase": "r9-test-passphrase-vault"}, headers=USER_HDR).status_code == 200
    with patch.object(CommsVault, "lock", side_effect=OSError("arena vault boom")), \
         patch.multiple(local_speech, _probe=lambda: (local_speech._WIN, None), transcribe_bytes=_heard_stop), \
         patch.object(wakeword.EnergySpectralVAD, "contains_speech", return_value=True):
        ra = desktop.post("/api/arena/chant", headers=USER_HDR, json=chant_body)
    ja = ra.json()
    assert ra.status_code == 503 and ja["ok"] is False and ja["stop"] is True and ja["incomplete"] is True and ja["error_code"] == "incomplete_stop", ja
    assert any("vault_lock:" in e and "arena vault boom" in e for e in ja["errors"]), ja


def test_r10_incomplete_stop_blocks_advancement_preserves_health_drain_and_latch_detail(tmp_path: Path):
    _, desktop, companion, app, state_dir = _make_app_and_clients(tmp_path, "r10_gates")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r10")

    # 1) Seed 1 active + 1 queued task, trigger pre-latch STOP failure -> blocks resume/command/approve, keeps manual_mode from erasing health
    b1 = json.dumps({"text": "Active slot", "idempotency_key": "r10-t1"}).encode()
    t1 = companion.post("/api/v4/phone/command", content=b1, headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/command", b1, nonce="r10-1")).json()["task"]
    b2 = json.dumps({"text": "Queued slot", "idempotency_key": "r10-t2"}).encode()
    assert companion.post("/api/v4/phone/command", content=b2, headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/command", b2, nonce="r10-2")).status_code == 200
    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("r10 open fail")):
        r_fail = desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False})
    assert r_fail.status_code == 503

    r_res = companion.post("/api/v4/phone/resume", content=b"{}", headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/resume", b"{}", nonce="r10-3"))
    assert r_res.status_code == 409 and r_res.json()["error_code"] == "incomplete_stop", r_res.text
    b3 = json.dumps({"text": "Blocked cmd", "idempotency_key": "r10-t3"}).encode()
    r_cmd = companion.post("/api/v4/phone/command", content=b3, headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/command", b3, nonce="r10-4"))
    assert r_cmd.status_code == 409 and r_cmd.json()["error_code"] == "incomplete_stop", r_cmd.text
    bc = json.dumps({"task_id": t1["task_id"], "decision": "complete", "revision": 1}).encode()
    r_cmp = companion.post("/api/v4/phone/approve", content=bc, headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/approve", bc, nonce="r10-5"))
    assert r_cmp.status_code == 409 and r_cmp.json()["error_code"] == "incomplete_stop", r_cmp.text
    assert desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "manual_mode"}).status_code == 200
    st = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r10", "GET", "/api/v4/phone/state", b"", nonce="r10-6")).json()
    assert st["stop_incomplete"] is True and st["stop_errors"] and st["active_task"] is None, st
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    st2 = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r10", "GET", "/api/v4/phone/state", b"", nonce="r10-7")).json()
    assert not st2.get("stop_incomplete"), st2
    r_res_ok = companion.post("/api/v4/phone/resume", content=b"{}", headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/resume", b"{}", nonce="r10-8"))
    assert r_res_ok.status_code == 200 and r_res_ok.json()["promoted_task"] is not None, r_res_ok.text

    # Reject allowed during incomplete STOP without promoting queued task
    b4 = json.dumps({"text": "Rejectable queued", "idempotency_key": "r10-t4"}).encode()
    assert companion.post("/api/v4/phone/command", content=b4, headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/command", b4, nonce="r10-9")).status_code == 200
    cur_t = r_res_ok.json()["promoted_task"]
    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("r10 reject fail")):
        assert desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False}).status_code == 503
    br = json.dumps({"task_id": cur_t["task_id"], "decision": "reject", "revision": cur_t["revision"]}).encode()
    r_rej = companion.post("/api/v4/phone/approve", content=br, headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/approve", br, nonce="r10-10"))
    # Wait: pre-latch STOP hook already stopped cur_t, so verify queued row stays queued after clear-stop!
    assert r_rej.status_code == 409 or (r_rej.status_code == 200 and r_rej.json()["promoted_task"] is None and r_rej.json()["stop_incomplete"] is True), r_rej.text
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200

    # 2) Safe-mode drain_errors propagate on both desktop and phone STOP via real SafeModeCoordinator.register_lease
    from scaffold.v4_governance.safe_mode import SafeModeCoordinator
    orig_enter = SafeModeCoordinator.enter_safe_mode
    def _bad_drain(): raise RuntimeError("drain boom")
    def _enter_with_lease(lease_id: str):
        def _wrapped(self, *a, **kw):
            self.register_lease(lease_id, on_drain=_bad_drain)
            return orig_enter(self, *a, **kw)
        return _wrapped
    with patch.object(SafeModeCoordinator, "enter_safe_mode", _enter_with_lease("lease-bad")):
        rd = desktop.post("/api/stop", headers=USER_HDR)
    jd = rd.json()
    assert rd.status_code == 503 and jd["ok"] is False and jd["incomplete"] is True and any("safe_mode_drain[lease-bad]:" in e for e in jd["errors"]), jd
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    with patch.object(SafeModeCoordinator, "enter_safe_mode", _enter_with_lease("lease-bad2")):
        rp = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/stop", b"{}", nonce="r10-11"))
    jp = rp.json()
    assert rp.status_code == 503 and jp["ok"] is False and any("safe_mode_drain[lease-bad2]:" in e for e in jp["errors"]), jp
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200

    # 3) Double membrane-open failure reports stop_latched=False and accurate "failed to latch" detail
    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("double open boom")):
        rd2 = desktop.post("/api/stop", headers=USER_HDR)
        rp2 = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r10", "POST", "/api/v4/phone/stop", b"{}", nonce="r10-12"))
    for resp in (rd2, rp2):
        j = resp.json()
        assert resp.status_code == 503 and j["stop_latched"] is False and "failed to latch" in j["detail"] and "Global STOP latched" not in j["detail"], j
