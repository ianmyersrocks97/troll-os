"""Round 3 resilience regression tests for `/api/v4/phone/*` (H1-H4, M1, M5-M7)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

from scaffold.coordinator.test_phone_bridge import (
    HIVE_HDR,
    USER_HDR,
    _make_app_and_clients,
    _new_device_key,
    _pair_device,
    _sign_headers,
)
from scaffold.harmonia.membrane import Membrane


def _proposal_count(state_dir: Path) -> int:
    conn = sqlite3.connect(str(state_dir / "harmonia.sqlite"))
    try: return int(conn.execute("SELECT COUNT(*) FROM proposal").fetchone()[0])
    finally: conn.close()


def _proposal_decision(state_dir: Path, pid: str) -> str | None:
    conn = sqlite3.connect(str(state_dir / "harmonia.sqlite"))
    try:
        row = conn.execute("SELECT decision FROM proposal WHERE id = ?", (pid,)).fetchone()
        return str(row[0]) if row else None
    finally: conn.close()


def test_h1_deep_focus_refuses_deferred_approval_and_recovers_in_light_work(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r3_h1")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-h1")

    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.set_biological_state(mode="deep_focus", actor="user")
    finally: m.close()

    body = json.dumps({"text": "send note", "idempotency_key": "h1-df"}).encode()
    r = companion.post("/api/v4/phone/command", content=body, headers=_sign_headers(signer, "p-h1", "POST", "/api/v4/phone/command", body, nonce="h1-n1"))
    assert r.status_code == 409 and r.json()["error_code"] == "approval_deferred", r.text
    assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-h1", "GET", "/api/v4/phone/state", b"", nonce="h1-s1")).json()["active_task"] is None
    assert _proposal_count(state_dir) == 1, "must not submit second fallback proposal when fw proposal is already batched"

    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.set_biological_state(mode="light_work", actor="user")
    finally: m.close()

    b2 = json.dumps({"text": "send note", "idempotency_key": "h1-lw"}).encode()
    r2 = companion.post("/api/v4/phone/command", content=b2, headers=_sign_headers(signer, "p-h1", "POST", "/api/v4/phone/command", b2, nonce="h1-n2"))
    assert r2.status_code == 200, r2.text
    t = r2.json()["task"]
    assert t["state"] == "waiting_approval"
    ba = json.dumps({"task_id": t["task_id"], "decision": "approve", "revision": 1}).encode()
    ra = companion.post("/api/v4/phone/approve", content=ba, headers=_sign_headers(signer, "p-h1", "POST", "/api/v4/phone/approve", ba, nonce="h1-a1"))
    assert ra.status_code == 200 and ra.json()["task"]["state"] == "active", ra.text


def test_h2_transient_phone_store_failure_recovers_delivered_proposal(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r3_h2")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-h2")

    b = json.dumps({"text": "send note", "idempotency_key": "h2-1"}).encode()
    r = companion.post("/api/v4/phone/command", content=b, headers=_sign_headers(signer, "p-h2", "POST", "/api/v4/phone/command", b, nonce="h2-n1"))
    assert r.status_code == 200, r.text
    task = r.json()["task"]
    pid = str(task["firewall_proposal_id"])
    assert pid

    pdb = state_dir / "phone_companion.sqlite"
    conn = sqlite3.connect(str(pdb))
    conn.execute("CREATE TRIGGER block_upd BEFORE UPDATE ON phone_tasks BEGIN SELECT RAISE(ABORT, 'transient'); END")
    conn.commit(); conn.close()

    ba = json.dumps({"task_id": task["task_id"], "decision": "approve", "revision": 1}).encode()
    r_fail = companion.post("/api/v4/phone/approve", content=ba, headers=_sign_headers(signer, "p-h2", "POST", "/api/v4/phone/approve", ba, nonce="h2-a1"))
    assert r_fail.status_code == 503 and r_fail.json()["error_code"] == "storage_unavailable", r_fail.text
    assert _proposal_decision(state_dir, pid) == "delivered", "proposal must stay delivered (not consumed) on phone write failure"

    conn = sqlite3.connect(str(pdb))
    conn.execute("DROP TRIGGER block_upd"); conn.commit(); conn.close()

    r_ok = companion.post("/api/v4/phone/approve", content=ba, headers=_sign_headers(signer, "p-h2", "POST", "/api/v4/phone/approve", ba, nonce="h2-a2"))
    assert r_ok.status_code == 200 and r_ok.json()["task"]["state"] == "active", r_ok.text
    assert _proposal_decision(state_dir, pid) == "consumed", "proposal must become consumed after phone task commits"


def test_h3_stop_reports_reconciliation_failure_and_repairs_on_repeat(tmp_path: Path):
    _, desktop, companion, _, _ = _make_app_and_clients(tmp_path, "r3_h3")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-h3")

    b = json.dumps({"text": "Inspect photo", "idempotency_key": "h3-1"}).encode()
    t = companion.post("/api/v4/phone/command", content=b, headers=_sign_headers(signer, "p-h3", "POST", "/api/v4/phone/command", b, nonce="h3-n1")).json()["task"]

    with patch("scaffold.coordinator.phone_auth.reconcile_coordinator_task", side_effect=sqlite3.OperationalError("boom")):
        r_inc = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-h3", "POST", "/api/v4/phone/stop", b"{}", nonce="h3-s1"))
    assert r_inc.status_code == 503 and r_inc.json()["error_code"] == "incomplete_stop", r_inc.text
    ps = r_inc.json()["stop_result"]["phone_stop"]
    assert ps["incomplete"] is True and ps["stopped_tasks_count"] == 1 and ps["errors"]

    r_fix = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-h3", "POST", "/api/v4/phone/stop", b"{}", nonce="h3-s2"))
    assert r_fix.status_code == 200, r_fix.text
    assert r_fix.json()["stop_result"]["phone_stop"]["incomplete"] is False
    assert r_fix.json()["stop_result"]["phone_stop"]["errors"] == []

    tasks = desktop.get("/api/tasks", headers=USER_HDR).json()["tasks"]
    rec = next(x for x in tasks if x["id"] == t["coordinator_task_id"])
    assert rec["summary"]["state"] == "stopped", rec["summary"]


def test_h4_decision_reconciliation_failure_recovers_on_retry_and_state_read(tmp_path: Path):
    _, desktop, companion, _, _ = _make_app_and_clients(tmp_path, "r3_h4")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-h4")

    b1 = json.dumps({"text": "Inspect photo", "idempotency_key": "h4-a"}).encode()
    t1 = companion.post("/api/v4/phone/command", content=b1, headers=_sign_headers(signer, "p-h4", "POST", "/api/v4/phone/command", b1, nonce="h4-1")).json()["task"]
    b2 = json.dumps({"text": "Draft outline", "idempotency_key": "h4-b"}).encode()
    t2 = companion.post("/api/v4/phone/command", content=b2, headers=_sign_headers(signer, "p-h4", "POST", "/api/v4/phone/command", b2, nonce="h4-2")).json()["task"]

    bc = json.dumps({"task_id": t1["task_id"], "decision": "complete", "revision": 1}).encode()
    with patch("scaffold.coordinator.phone_auth.reconcile_coordinator_task", side_effect=sqlite3.OperationalError("reconcile down")):
        r_fail = companion.post("/api/v4/phone/approve", content=bc, headers=_sign_headers(signer, "p-h4", "POST", "/api/v4/phone/approve", bc, nonce="h4-c1"))
    assert r_fail.status_code == 503 and r_fail.json()["error_code"] == "storage_unavailable"

    r_ok = companion.post("/api/v4/phone/approve", content=bc, headers=_sign_headers(signer, "p-h4", "POST", "/api/v4/phone/approve", bc, nonce="h4-c2"))
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["checkpoint"]["state"] == "completed"
    assert r_ok.json()["promoted_task"]["task_id"] == t2["task_id"]

    tasks = desktop.get("/api/tasks", headers=USER_HDR).json()["tasks"]
    by_id = {x["id"]: x["summary"]["state"] for x in tasks}
    assert by_id[t1["coordinator_task_id"]] == "completed"
    assert by_id[t2["coordinator_task_id"]] == "active"

    # Once reconciled, repeating the old revision returns 409 stale_revision
    r_dup = companion.post("/api/v4/phone/approve", content=bc, headers=_sign_headers(signer, "p-h4", "POST", "/api/v4/phone/approve", bc, nonce="h4-c3"))
    assert r_dup.status_code == 409 and r_dup.json()["error_code"] == "stale_revision"

    # Separate fault repaired via GET /api/v4/phone/state
    bc2 = json.dumps({"task_id": t2["task_id"], "decision": "complete", "revision": 2}).encode()
    with patch("scaffold.coordinator.phone_auth.reconcile_coordinator_task", side_effect=sqlite3.OperationalError("reconcile down 2")):
        assert companion.post("/api/v4/phone/approve", content=bc2, headers=_sign_headers(signer, "p-h4", "POST", "/api/v4/phone/approve", bc2, nonce="h4-d1")).status_code == 503
    assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-h4", "GET", "/api/v4/phone/state", b"", nonce="h4-st")).status_code == 200
    tasks2 = {x["id"]: x["summary"]["state"] for x in desktop.get("/api/tasks", headers=USER_HDR).json()["tasks"]}
    assert tasks2[t2["coordinator_task_id"]] == "completed"


def test_m1_m5_m6_m7_idempotency_error_codes_latch_and_pullback(tmp_path: Path):
    app, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r3_misc")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-misc")

    # M1: duplicate idempotency_key creates only ONE Harmonia proposal
    b_dup = json.dumps({"text": "send note", "idempotency_key": "m1-same"}).encode()
    r1 = companion.post("/api/v4/phone/command", content=b_dup, headers=_sign_headers(signer, "p-misc", "POST", "/api/v4/phone/command", b_dup, nonce="m1-1"))
    assert r1.status_code == 200
    count_after_1 = _proposal_count(state_dir)
    r2 = companion.post("/api/v4/phone/command", content=b_dup, headers=_sign_headers(signer, "p-misc", "POST", "/api/v4/phone/command", b_dup, nonce="m1-2"))
    assert r2.status_code == 200 and r2.json()["disposition"] == "duplicate"
    assert _proposal_count(state_dir) == count_after_1 == 1, "duplicate command must not create orphaned Harmonia proposals"

    # M7: Harmonia pull-back mechanic returns controlled 403 firewall_blocked (never 500)
    b_pb = json.dumps({"text": "send streak reminder", "idempotency_key": "m7-pb"}).encode()
    r_pb = companion.post("/api/v4/phone/command", content=b_pb, headers=_sign_headers(signer, "p-misc", "POST", "/api/v4/phone/command", b_pb, nonce="m7-pb"))
    assert r_pb.status_code == 403 and r_pb.json()["error_code"] == "firewall_blocked", r_pb.text

    # M5: Desktop origin/token errors include machine-readable error_code
    r_org = desktop.get("/api/v4/phone/state", headers={**USER_HDR, "Origin": "http://evil.example"})
    assert r_org.status_code == 403 and r_org.json()["error_code"] == "origin_forbidden", r_org.text
    r_tok = desktop.get("/api/v4/phone/state", headers={"X-HG-Token": "wrong"})
    assert r_tok.status_code == 401 and r_tok.json()["error_code"] == "auth_invalid", r_tok.text
    r_hive = desktop.get("/api/v4/phone/state", headers=HIVE_HDR)
    assert r_hive.status_code == 403 and r_hive.json()["error_code"] == "device_role_forbidden", r_hive.text

    # M6: STOP-latch DB failure returns controlled 503 storage_unavailable across routes
    from scaffold.coordinator.phone_auth import PhoneHttpError, safe_is_stopped
    def _boom(): raise sqlite3.OperationalError("latch down")
    try:
        safe_is_stopped({"is_stopped": _boom})
        raise AssertionError("safe_is_stopped must normalize DB error to 503")
    except PhoneHttpError as exc:
        assert exc.status_code == 503 and exc.error_code == "storage_unavailable"
    with patch("scaffold.coordinator.routes_phone.safe_is_stopped", side_effect=PhoneHttpError(503, "latch down", "storage_unavailable")):
        assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-misc", "GET", "/api/v4/phone/state", b"", nonce="m6-1")).status_code == 503
        bc = json.dumps({"text": "Draft note", "idempotency_key": "m6-c"}).encode()
        r_m6c = companion.post("/api/v4/phone/command", content=bc, headers=_sign_headers(signer, "p-misc", "POST", "/api/v4/phone/command", bc, nonce="m6-2"))
        assert r_m6c.status_code == 503 and r_m6c.json()["error_code"] == "storage_unavailable"
        ba = json.dumps({"task_id": r1.json()["task"]["task_id"], "decision": "approve", "revision": 1}).encode()
        assert companion.post("/api/v4/phone/approve", content=ba, headers=_sign_headers(signer, "p-misc", "POST", "/api/v4/phone/approve", ba, nonce="m6-a")).status_code == 503
        assert companion.post("/api/v4/phone/resume", content=b"{}", headers=_sign_headers(signer, "p-misc", "POST", "/api/v4/phone/resume", b"{}", nonce="m6-3")).status_code == 503
        assert desktop.post("/api/v4/phone/pair/start", headers=USER_HDR, json={}).status_code == 503
        assert companion.post("/api/v4/phone/pair/complete", json={"challenge_id": "x", "device_id": "d", "pubkey_hex": "00", "signature_hex": "00", "pairing_secret": "s"}).status_code == 503
    # Directly verify real _comp_is_stopped handles DB open failure cleanly without crashing
    with patch("scaffold.harmonia.schema.open_isolated_db_connection", side_effect=sqlite3.OperationalError("locked")):
        r_m6a = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-misc", "GET", "/api/v4/phone/state", b"", nonce="m6-open"))
        assert r_m6a.status_code == 200 and r_m6a.json()["stop_latched"] is True


def test_r4_p1_stop_guarantees_and_desktop_503(tmp_path: Path):
    """P1-2: Phone stop runs even if TaskStore fails; desktop STOP endpoints return 503 on incomplete shutdown."""
    from scaffold.coordinator.phone_store import PhoneCompanionStore
    from scaffold.coordinator.task_store import TaskStore

    _, desktop, companion, _, _ = _make_app_and_clients(tmp_path, "r4_stop")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r4s")

    b = json.dumps({"text": "Inspect photo", "idempotency_key": "r4s-1"}).encode()
    assert companion.post("/api/v4/phone/command", content=b, headers=_sign_headers(signer, "p-r4s", "POST", "/api/v4/phone/command", b, nonce="r4s-n1")).status_code == 200

    with patch.object(TaskStore, "list_tasks", side_effect=sqlite3.OperationalError("taskstore down")):
        r_st = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r4s", "POST", "/api/v4/phone/stop", b"{}", nonce="r4s-st"))
    assert r_st.status_code == 503 and r_st.json()["error_code"] == "incomplete_stop", r_st.text
    snap = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r4s", "GET", "/api/v4/phone/state", b"", nonce="r4s-s2")).json()
    assert snap["stop_latched"] is True and snap["active_task"] is None, f"phone task must be stopped even when TaskStore failed: {snap}"

    # Clear stop and verify desktop /api/stop and /api/harmonia/override return 503 when phone stop_active() fails
    with patch.object(PhoneCompanionStore, "stop_active", side_effect=RuntimeError("phone db locked")):
        r_d1 = desktop.post("/api/stop", headers=USER_HDR)
        assert r_d1.status_code == 503 and r_d1.json()["incomplete"] is True and r_d1.json()["error_code"] == "incomplete_stop", r_d1.text
        r_d2 = desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
        assert r_d2.status_code == 503 and r_d2.json()["incomplete"] is True and r_d2.json()["error_code"] == "incomplete_stop", r_d2.text


def test_r4_p1_invalid_control_char_rejected_and_quarantined(tmp_path: Path):
    """P1-3: Reject U+007F before enqueue and quarantine pre-existing poisoned sync_pending rows."""
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r4_ctrl")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r4c")

    b_bad = json.dumps({"text": "\x7f", "idempotency_key": "r4c-bad"}).encode()
    r_bad = companion.post("/api/v4/phone/command", content=b_bad, headers=_sign_headers(signer, "p-r4c", "POST", "/api/v4/phone/command", b_bad, nonce="r4c-1"))
    assert r_bad.status_code == 400 and r_bad.json()["error_code"] == "invalid_request", r_bad.text

    # Insert a poisoned row directly into phone_tasks with sync_pending=1
    conn = sqlite3.connect(str(state_dir / "phone_companion.sqlite"))
    conn.execute(
        "INSERT INTO phone_tasks(task_id,effect_id,revision,idempotency_key,text,tool_form,active_form,state,needs_approval,sync_pending,created_at,updated_at) "
        "VALUES('bad-1','eff-1',1,'k-bad',?,'bench','tool-bench','queued',0,1,1.0,1.0)",
        ("\x7f",),
    )
    conn.commit(); conn.close()
    assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r4c", "GET", "/api/v4/phone/state", b"", nonce="r4c-s")).status_code == 200
    b_ok = json.dumps({"text": "Draft valid note", "idempotency_key": "r4c-ok"}).encode()
    assert companion.post("/api/v4/phone/command", content=b_ok, headers=_sign_headers(signer, "p-r4c", "POST", "/api/v4/phone/command", b_ok, nonce="r4c-ok")).status_code == 200
    assert companion.post("/api/v4/phone/resume", content=b"{}", headers=_sign_headers(signer, "p-r4c", "POST", "/api/v4/phone/resume", b"{}", nonce="r4c-res")).status_code == 200
    assert companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r4c", "POST", "/api/v4/phone/stop", b"{}", nonce="r4c-st")).status_code == 200
    conn = sqlite3.connect(str(state_dir / "phone_companion.sqlite"))
    flag = conn.execute("SELECT sync_pending FROM phone_tasks WHERE task_id='bad-1'").fetchone()[0]; conn.close()
    assert flag == -1, f"poisoned row must be quarantined (sync_pending=-1), got {flag}"


def test_r4_p2_approval_cleanup_enqueue_retry_and_replay_safe_reconcile(tmp_path: Path):
    """Covers P2-1 (reject/STOP close awaiting/delivered proposals), P2-2 (enqueue retry reuses proposal), P2-3 (replay-safe rev & events)."""
    from scaffold.coordinator.phone_store import PhoneCompanionStore, PhoneStorageError

    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r4_p2")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r4p2")

    # P2-2: enqueue failure after firewall evaluation -> retry reuses SAME deterministic Harmonia proposal
    b_enq = json.dumps({"text": "send note alpha", "idempotency_key": "r4p2-enq"}).encode()
    with patch.object(PhoneCompanionStore, "enqueue_command", side_effect=PhoneStorageError("transient enqueue")):
        r_ef = companion.post("/api/v4/phone/command", content=b_enq, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/command", b_enq, nonce="r4p2-e1"))
    assert r_ef.status_code == 503
    assert _proposal_count(state_dir) == 1
    r_eo = companion.post("/api/v4/phone/command", content=b_enq, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/command", b_enq, nonce="r4p2-e2"))
    assert r_eo.status_code == 200, r_eo.text
    assert _proposal_count(state_dir) == 1, "enqueue retry must reuse deterministic proposal instead of creating a second one"
    t_rej = r_eo.json()["task"]
    pid_rej = str(t_rej["firewall_proposal_id"])

    # P2-1 Path C: ordinary reject closes awaiting_confirm -> dropped
    br1 = json.dumps({"task_id": t_rej["task_id"], "decision": "reject", "revision": 1}).encode()
    assert companion.post("/api/v4/phone/approve", content=br1, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/approve", br1, nonce="r4p2-r1")).status_code == 200
    assert _proposal_decision(state_dir, pid_rej) == "dropped"

    # P2-1 Path A: failed approval write (leaves proposal delivered) followed by reject -> dropped
    b_a = json.dumps({"text": "send note beta", "idempotency_key": "r4p2-beta"}).encode()
    t_a = companion.post("/api/v4/phone/command", content=b_a, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/command", b_a, nonce="r4p2-b1")).json()["task"]
    pid_a = str(t_a["firewall_proposal_id"])
    pdb = state_dir / "phone_companion.sqlite"
    conn = sqlite3.connect(str(pdb))
    conn.execute("CREATE TRIGGER blk_a BEFORE UPDATE ON phone_tasks BEGIN SELECT RAISE(ABORT, 'x'); END")
    conn.commit(); conn.close()
    ba1 = json.dumps({"task_id": t_a["task_id"], "decision": "approve", "revision": 1}).encode()
    assert companion.post("/api/v4/phone/approve", content=ba1, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/approve", ba1, nonce="r4p2-ba")).status_code == 503
    assert _proposal_decision(state_dir, pid_a) == "delivered"
    conn = sqlite3.connect(str(pdb))
    conn.execute("DROP TRIGGER blk_a"); conn.commit(); conn.close()
    br2 = json.dumps({"task_id": t_a["task_id"], "decision": "reject", "revision": 1}).encode()
    assert companion.post("/api/v4/phone/approve", content=br2, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/approve", br2, nonce="r4p2-br2")).status_code == 200
    assert _proposal_decision(state_dir, pid_a) == "dropped"

    # P2-1 Path B: failed consume leaves delivered, then STOP closes delivered -> dropped (and reports 503 if cleanup fails)
    b_s = json.dumps({"text": "send note gamma", "idempotency_key": "r4p2-gamma"}).encode()
    t_s = companion.post("/api/v4/phone/command", content=b_s, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/command", b_s, nonce="r4p2-g1")).json()["task"]
    pid_s = str(t_s["firewall_proposal_id"])
    bs_ap = json.dumps({"task_id": t_s["task_id"], "decision": "approve", "revision": 1}).encode()
    with patch.object(Membrane, "consume_proposal", side_effect=sqlite3.OperationalError("consume fail")):
        assert companion.post("/api/v4/phone/approve", content=bs_ap, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/approve", bs_ap, nonce="r4p2-ga")).status_code == 503
    assert _proposal_decision(state_dir, pid_s) == "delivered"
    with patch("scaffold.coordinator.phone_auth.close_firewall_approval_on_terminal", side_effect=sqlite3.OperationalError("cleanup fail")):
        r_sf = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/stop", b"{}", nonce="r4p2-sf"))
    assert r_sf.status_code == 503 and r_sf.json()["error_code"] == "incomplete_stop"
    assert companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/stop", b"{}", nonce="r4p2-so")).status_code == 200
    assert _proposal_decision(state_dir, pid_s) == "dropped"

    # P2-3: replay after mark_synced failure advances canonical rev and appends exactly ONE phone_decision event
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    b_r = json.dumps({"text": "Inspect replay target", "idempotency_key": "r4p2-rep"}).encode()
    t_r = companion.post("/api/v4/phone/command", content=b_r, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/command", b_r, nonce="r4p2-rp1")).json()["task"]
    bc = json.dumps({"task_id": t_r["task_id"], "decision": "complete", "revision": 1}).encode()
    with patch.object(PhoneCompanionStore, "mark_synced", side_effect=PhoneStorageError("mark fail")):
        assert companion.post("/api/v4/phone/approve", content=bc, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/approve", bc, nonce="r4p2-rc1")).status_code == 503
    assert companion.post("/api/v4/phone/approve", content=bc, headers=_sign_headers(signer, "p-r4p2", "POST", "/api/v4/phone/approve", bc, nonce="r4p2-rc2")).status_code == 200
    rec = next(x for x in desktop.get("/api/tasks", headers=USER_HDR).json()["tasks"] if x["id"] == t_r["coordinator_task_id"])
    assert rec["rev"] == 2, f"canonical rev must advance via _save_task, got {rec['rev']}"
    dec_evts = [e for e in rec["events"] if e["kind"] == "phone_decision" and e["data"].get("revision") == 2]
    assert len(dec_evts) == 1, f"expected exactly 1 phone_decision event for rev 2, got {dec_evts}"


def test_r5_p1_harmonia_latch_sensor_vault_and_quarantine_and_history(tmp_path: Path):
    """Round 5 regressions: P1-A latch error, P1-B sensor/vault errors, P2-A proposal key encoding, P2-B narrow quarantine, P2-C first-sync history."""
    from scaffold.coordinator.phone_auth import reconcile_coordinator_task
    from scaffold.coordinator.phone_store import PhoneCompanionStore
    from scaffold.coordinator.task_store import TaskStore
    from scaffold.v4_governance.needs_you_and_sensors import SensorContract

    app, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r5_all")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r5")

    # P1-A: Membrane.override raising OperationalError during harmonia/override stop MUST still stop phone task
    b1 = json.dumps({"text": "Inspect latch safety", "idempotency_key": "r5-p1a"}).encode()
    assert companion.post("/api/v4/phone/command", content=b1, headers=_sign_headers(signer, "p-r5", "POST", "/api/v4/phone/command", b1, nonce="r5-1")).status_code == 200
    with patch.object(Membrane, "override", side_effect=sqlite3.OperationalError("latch boom")):
        r_ho = desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
    assert r_ho.status_code == 503 and r_ho.json()["error_code"] == "incomplete_stop", r_ho.text
    assert any("membrane_stop:" in e for e in r_ho.json()["errors"]), r_ho.json()
    snap = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r5", "GET", "/api/v4/phone/state", b"", nonce="r5-s1")).json()
    assert snap["active_task"] is None, f"phone task must be stopped even when Membrane.override fails: {snap}"

    # P1-B: Sensor kill failure AND throwing vault locker must report 503 ok=False incomplete=True on BOTH STOP routes
    import scaffold.coordinator.routes_f13_comms as _f13_comms
    _orig_build_comms = _f13_comms.build_router
    def _build_comms_with_bad_locker(ctx):
        ctx["register_vault_locker"](lambda _reason: (_ for _ in ()).throw(RuntimeError("vault lock boom")))
        return _orig_build_comms(ctx)
    with patch.object(_f13_comms, "build_router", side_effect=_build_comms_with_bad_locker):
        _, desktop_v, _, _, _ = _make_app_and_clients(tmp_path, "r5_vault")
    with patch.object(SensorContract, "kill_switch", side_effect=OSError("sensor boom")):
        r_gs = desktop_v.post("/api/stop", headers=USER_HDR)
        r_hs = desktop_v.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
    for lbl, resp in (("global_stop", r_gs), ("harmonia_stop", r_hs)):
        body = resp.json()
        assert resp.status_code == 503 and body["ok"] is False and body["incomplete"] is True, f"{lbl}: {body}"
        assert body["sensors"]["killed"] is False, f"{lbl}: {body}"
        assert any("sensors:" in e for e in body["errors"]) and any("vault_lock:" in e for e in body["errors"]), f"{lbl}: {body}"

    # Fresh app for P2-A/B/C without test vault locker
    _, desktop2, companion2, _, state_dir2 = _make_app_and_clients(tmp_path, "r5_part2")
    signer2, pub_hex2 = _new_device_key()
    _pair_device(desktop2, companion2, signer2, pub_hex2, "p-r5b")

    # P2-A: Ambiguous colon-delimited (idempotency_key, text) tuples MUST produce distinct proposals
    bc1 = json.dumps({"text": "send:b:c", "idempotency_key": "a", "requires_approval": True}).encode()
    bc2 = json.dumps({"text": "b:c", "idempotency_key": "a:send", "requires_approval": True}).encode()
    rc1 = companion2.post("/api/v4/phone/command", content=bc1, headers=_sign_headers(signer2, "p-r5b", "POST", "/api/v4/phone/command", bc1, nonce="r5-c1"))
    assert rc1.status_code == 200, rc1.text
    p1_id = rc1.json()["task"]["firewall_proposal_id"]
    b_done1 = json.dumps({"task_id": rc1.json()["task"]["task_id"], "decision": "reject", "revision": 1}).encode()
    assert companion2.post("/api/v4/phone/approve", content=b_done1, headers=_sign_headers(signer2, "p-r5b", "POST", "/api/v4/phone/approve", b_done1, nonce="r5-cr1")).status_code == 200
    rc2 = companion2.post("/api/v4/phone/command", content=bc2, headers=_sign_headers(signer2, "p-r5b", "POST", "/api/v4/phone/command", bc2, nonce="r5-c2"))
    assert rc2.status_code == 200, rc2.text
    p2_id = rc2.json()["task"]["firewall_proposal_id"]
    assert p1_id and p2_id and p1_id != p2_id, f"distinct command tuples reused proposal: {p1_id} vs {p2_id}"
    assert _proposal_count(state_dir2) == 2

    # P2-B: ValueError during approval cleanup MUST NOT quarantine task as sync_failed (-1)
    with patch("scaffold.coordinator.phone_auth.close_firewall_approval_on_terminal", side_effect=ValueError("bad cleanup")):
        r_ve = companion2.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer2, "p-r5b", "POST", "/api/v4/phone/stop", b"{}", nonce="r5-ve1"))
    assert r_ve.status_code == 503 and r_ve.json()["error_code"] == "incomplete_stop", r_ve.text
    conn = sqlite3.connect(str(state_dir2 / "phone_companion.sqlite"))
    sp_flag = conn.execute("SELECT sync_pending FROM phone_tasks WHERE task_id = ?", (rc2.json()["task"]["task_id"],)).fetchone()[0]
    conn.close()
    assert sp_flag == 1, f"cleanup ValueError must keep sync_pending=1 for retry, got {sp_flag}"
    r_ve_ok = companion2.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer2, "p-r5b", "POST", "/api/v4/phone/stop", b"{}", nonce="r5-ve2"))
    assert r_ve_ok.status_code == 200, r_ve_ok.text
    assert _proposal_decision(state_dir2, str(p2_id)) == "dropped"

    # P2-C: First canonical sync occurring after STOP preserves stopped decision, phone_stopped event, and replay idempotency
    m2 = Membrane(state_dir2 / "harmonia.sqlite", state_dir2 / "notes")
    try: m2.clear_stop(actor="user")
    finally: m2.close()
    bh = json.dumps({"text": "Draft history check", "idempotency_key": "r5-hist"}).encode()
    with patch.object(TaskStore, "record_operation_task", side_effect=sqlite3.OperationalError("ts down")):
        assert companion2.post("/api/v4/phone/command", content=bh, headers=_sign_headers(signer2, "p-r5b", "POST", "/api/v4/phone/command", bh, nonce="r5-h1")).status_code == 503
    assert companion2.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer2, "p-r5b", "POST", "/api/v4/phone/stop", b"{}", nonce="r5-h2")).status_code == 200
    tasks = desktop2.get("/api/tasks", headers=USER_HDR).json()["tasks"]
    hrec = next(x for x in tasks if x["goal"] == "Draft history check")
    assert hrec["summary"]["state"] == "stopped" and hrec["summary"]["revision"] == 2 and hrec["summary"]["decision"] == "stop", hrec["summary"]
    kinds = [e["kind"] for e in hrec["events"]]
    assert "recorded" in kinds and "phone_stopped" in kinds, f"expected recorded + phone_stopped events, got {kinds}"
    ps = PhoneCompanionStore(state_dir2 / "phone_companion.sqlite")
    row = ps.get_by_idempotency_key("r5-hist")[0]
    reconcile_coordinator_task({"open_tasks": lambda: TaskStore(state_dir2)}, ps, row, "p-r5b", event_kind="phone_stopped", detail={"state": "stopped", "revision": 2, "decision": "stop"})
    hrec2 = next(x for x in desktop2.get("/api/tasks", headers=USER_HDR).json()["tasks"] if x["id"] == hrec["id"])
    assert hrec2["rev"] == hrec["rev"] and len(hrec2["events"]) == len(hrec["events"])


def test_r6_stop_perm_val_real_vault_barge_in_and_quarantine(tmp_path: Path):
    """Round 6 regressions: P1-1 perm/val on harmonia stop, P1-2 real CommsVault.lock error, P1-3 voice barge-in/command stop, P2-1 quarantine excluded."""
    from scaffold.stage6.comms_vault import CommsVault

    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r6_all")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r6")

    # P1-1: PermissionError & ValueError from Membrane.override on user harmonia stop still run phone stop hooks and return 503
    for i, exc in enumerate((PermissionError("perm boom"), ValueError("val boom"))):
        if i:
            m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
            try: m.clear_stop(actor="user")
            finally: m.close()
        b = json.dumps({"text": f"Inspect p11-{i}", "idempotency_key": f"r6-p11-{i}"}).encode()
        assert companion.post("/api/v4/phone/command", content=b, headers=_sign_headers(signer, "p-r6", "POST", "/api/v4/phone/command", b, nonce=f"r6-p11c-{i}")).status_code == 200
        with patch.object(Membrane, "override", side_effect=exc):
            r = desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
        assert r.status_code == 503 and r.json()["error_code"] == "incomplete_stop" and any("membrane_stop:" in e for e in r.json()["errors"]), r.text
        assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r6", "GET", "/api/v4/phone/state", b"", nonce=f"r6-p11s-{i}")).json()["active_task"] is None

    # P1-2: Real F13 CommsVault.lock() failure propagates through lock_all_vaults -> 503 and retains vault until retry succeeds
    assert desktop.post("/api/f13/comms/vault/unlock", json={"passphrase": "r6-test-passphrase-vault"}, headers=USER_HDR).status_code == 200
    with patch.object(CommsVault, "lock", side_effect=OSError("real vault fail")):
        for ep, payload in (("/api/stop", {}), ("/api/harmonia/override", {"kind": "stop"}), ("/api/voice/barge-in", {})):
            rv = desktop.post(ep, headers=USER_HDR, json=payload)
            assert rv.status_code == 503 and rv.json()["incomplete"] is True and any("vault_lock:" in e for e in rv.json()["errors"]), f"{ep}: {rv.text}"
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    assert desktop.get("/api/f13/comms/contacts", headers=USER_HDR).status_code == 423, "retained vault must lock cleanly on retry"

    # P1-3: voice barge-in AND voice command 'stop' stop active phone task and drop waiting approval
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    for lbl, call in (("barge_in", lambda: desktop.post("/api/voice/barge-in", headers=USER_HDR, json={})), ("voice_cmd", lambda: desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False}))):
        m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
        try: m.clear_stop(actor="user")
        finally: m.close()
        bv = json.dumps({"text": f"send note {lbl}", "idempotency_key": f"r6-{lbl}"}).encode()
        tv = companion.post("/api/v4/phone/command", content=bv, headers=_sign_headers(signer, "p-r6", "POST", "/api/v4/phone/command", bv, nonce=f"r6-c-{lbl}")).json()["task"]
        assert call().status_code == 200
        assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r6", "GET", "/api/v4/phone/state", b"", nonce=f"r6-s-{lbl}")).json()["active_task"] is None
        assert _proposal_decision(state_dir, str(tv["firewall_proposal_id"])) == "dropped"

    # P2-1: Quarantined queued row is excluded from queue_depth, preview, and resume promotion
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    conn = sqlite3.connect(str(state_dir / "phone_companion.sqlite"))
    conn.execute("INSERT INTO phone_tasks(task_id,effect_id,revision,idempotency_key,text,tool_form,active_form,state,needs_approval,sync_pending,created_at,updated_at) VALUES('q-bad','e-q',1,'k-q',?,'bench','tool-bench','queued',0,1,0.5,0.5)", ("\x7f",))
    conn.commit(); conn.close()
    assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r6", "GET", "/api/v4/phone/state", b"", nonce="r6-q1")).status_code == 200
    bg = json.dumps({"text": "Draft good task", "idempotency_key": "r6-good"}).encode()
    tg = companion.post("/api/v4/phone/command", content=bg, headers=_sign_headers(signer, "p-r6", "POST", "/api/v4/phone/command", bg, nonce="r6-q2")).json()
    assert tg["task"]["state"] == "active" and tg["queue_depth"] == 0 and tg["queued_preview"] == []
    assert companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r6", "POST", "/api/v4/phone/stop", b"{}", nonce="r6-q3")).status_code == 200
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try: m.clear_stop(actor="user")
    finally: m.close()
    res = companion.post("/api/v4/phone/resume", content=b"{}", headers=_sign_headers(signer, "p-r6", "POST", "/api/v4/phone/resume", b"{}", nonce="r6-q4")).json()
    assert res["promoted_task"] is None and res["queue_depth"] == 0, res


if __name__ == "__main__":
    import tempfile

    fns = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        with tempfile.TemporaryDirectory() as td:
            fn(Path(td))
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(fns)} RESILIENCE TESTS PASSED")
