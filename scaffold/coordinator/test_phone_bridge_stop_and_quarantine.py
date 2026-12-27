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
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    with patch.object(CommsVault, "lock", side_effect=OSError("vault fail barge")):
        rb = desktop.post("/api/voice/barge-in", headers=USER_HDR, json={})
    bb = rb.json()
    assert rb.status_code == 503 and bb["ok"] is False and bb["incomplete"] is True and bb["error_code"] == "incomplete_stop", bb
    assert any("vault_lock:" in e for e in bb["errors"]), bb

    # 3) Voice utterance STOP with vault lock failure -> HTTP 503, ok=False, incomplete=True
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    def _fake_audio(_self, _wav, *, on_transcript=None, **_kw):
        return on_transcript("stop") if on_transcript else {"command": "stop"}
    with patch.object(VoiceSessionController, "process_audio_wav", _fake_audio), patch.object(CommsVault, "lock", side_effect=OSError("vault fail utt")):
        ru = desktop.post("/api/voice/utterance", headers=USER_HDR, json={"audio_b64": "AAAA"})
    bu = ru.json()
    assert ru.status_code == 503 and bu["ok"] is False and bu["incomplete"] is True and bu["error_code"] == "incomplete_stop", bu
    assert any("vault_lock:" in e for e in bu["errors"]), bu

    # 4) Voice STOP while mic_off with from_voice=True -> ignored:mic_off, active phone task NOT stopped & vault stays unlocked
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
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
        m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
        try: m.clear_stop(actor="user")
        finally: m.close()
        ts = TaskStore(state_dir)
        try:
            r1 = ts.record_operation_task(kind="v4_route", goal=f"Batch fail {idx}", role_id="plan", summary={})
            r2 = ts.record_operation_task(kind="v4_route", goal=f"Batch ok {idx}", role_id="plan", summary={})
            b1, b2 = str(r1["id"]), str(r2["id"])
            for bid in (b1, b2):
                rec = ts.store.get(f"task/{bid}")
                rec["run"] = {"state": "running"}
                ts._save_task(rec)
        finally:
            ts.close()
        orig_pause = TaskStore.pause_batch
        paused_ok: list[str] = []
        def _flaky_pause(self, tid: str):
            if str(tid) == b1:
                raise RuntimeError("stuck batch")
            paused_ok.append(str(tid))
            return orig_pause(self, tid)
        with patch.object(TaskStore, "pause_batch", _flaky_pause):
            resp = call()
        body = resp.json()
        assert resp.status_code == 503 and body["ok"] is False and body["incomplete"] is True, f"path {idx}: {body}"
        assert any(f"pause_task[{b1}]:" in e for e in body["errors"]), f"path {idx}: {body}"
        assert b2 in paused_ok, f"path {idx}: failure pausing {b1} must not skip pausing {b2}; paused_ok={paused_ok}"
