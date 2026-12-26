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
    try:
        return int(conn.execute("SELECT COUNT(*) FROM proposal").fetchone()[0])
    finally:
        conn.close()


def _proposal_decision(state_dir: Path, pid: str) -> str | None:
    conn = sqlite3.connect(str(state_dir / "harmonia.sqlite"))
    try:
        row = conn.execute("SELECT decision FROM proposal WHERE id = ?", (pid,)).fetchone()
        return str(row[0]) if row else None
    finally:
        conn.close()


def test_h1_deep_focus_refuses_deferred_approval_and_recovers_in_light_work(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r3_h1")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-h1")

    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try:
        m.set_biological_state(mode="deep_focus", actor="user")
    finally:
        m.close()

    body = json.dumps({"text": "send note", "idempotency_key": "h1-df"}).encode()
    r = companion.post("/api/v4/phone/command", content=body, headers=_sign_headers(signer, "p-h1", "POST", "/api/v4/phone/command", body, nonce="h1-n1"))
    assert r.status_code == 409 and r.json()["error_code"] == "approval_deferred", r.text
    assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-h1", "GET", "/api/v4/phone/state", b"", nonce="h1-s1")).json()["active_task"] is None
    assert _proposal_count(state_dir) == 1, "must not submit second fallback proposal when fw proposal is already batched"

    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try:
        m.set_biological_state(mode="light_work", actor="user")
    finally:
        m.close()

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
    conn.commit()
    conn.close()

    ba = json.dumps({"task_id": task["task_id"], "decision": "approve", "revision": 1}).encode()
    r_fail = companion.post("/api/v4/phone/approve", content=ba, headers=_sign_headers(signer, "p-h2", "POST", "/api/v4/phone/approve", ba, nonce="h2-a1"))
    assert r_fail.status_code == 503 and r_fail.json()["error_code"] == "storage_unavailable", r_fail.text
    assert _proposal_decision(state_dir, pid) == "delivered", "proposal must stay delivered (not consumed) on phone write failure"

    conn = sqlite3.connect(str(pdb))
    conn.execute("DROP TRIGGER block_upd")
    conn.commit()
    conn.close()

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


if __name__ == "__main__":
    import tempfile

    fns = [v for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]
    for fn in fns:
        with tempfile.TemporaryDirectory() as td:
            fn(Path(td))
        print(f"PASS {fn.__name__}")
    print(f"ALL {len(fns)} RESILIENCE TESTS PASSED")
