"""Tests for Wave 4 local P0 ops engines: ops_finance, ops_contacts, and /api/ops/* routes."""
from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from scaffold.adapters_factory import ops_contacts, ops_finance
from scaffold.coordinator.f17_http import F17Gates
from scaffold.coordinator.routes_ops import build_router
from scaffold.coordinator.server import create_app

USER = {"X-HG-Token": "ops-user-tok"}
HIVE = {"X-HG-Token": "ops-hive-tok"}


def test_finance_integer_cents_csv_idempotency_and_atomic_rollback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def _deny_net(*args, **kwargs):
        raise AssertionError("ops_finance must never access the network")

    monkeypatch.setattr(socket, "create_connection", _deny_net)
    monkeypatch.setattr(socket.socket, "connect", _deny_net)

    # Minor 10: strict separation between exact integer cents and CSV dollar strings.
    assert ops_finance.parse_dollar_amount_to_cents("0.10") + ops_finance.parse_dollar_amount_to_cents("0.20") == 30
    assert ops_finance.parse_exact_cents(-500) == -500
    assert ops_finance.parse_exact_cents(0) == 0
    for bad_int in ("500", "10.00", True, False, 1.5, None, 10**12):
        with pytest.raises(ValueError):
            ops_finance.parse_exact_cents(bad_int)
    for bad_str in (500, True, False, 1.5, float("nan"), float("inf"), "1.234", "1e4", "$10.00", "", "1000000000.01"):
        with pytest.raises(ValueError):
            ops_finance.parse_dollar_amount_to_cents(bad_str)

    # Fixed clock in December 2026 for deterministic B2 monthly envelope tests.
    dec_ts = 1796083200.0  # 2026-12-01T00:00:00Z
    store = ops_finance.LocalFinanceStore(tmp_path / "fin.sqlite", clock=lambda: dec_ts)
    store.upsert_envelope("p1", envelope_id="food", name="Groceries", monthly_cap_cents=50000)

    # B1: two genuine identical repeat purchases on the same day without external_id MUST both import!
    csv_ok = (
        "date,description,amount,envelope_id,external_id\n"
        "2026-12-01,Paycheck,1000.00,,pay-1\n"
        "2026-12-02,Coffee,-4.00,food,\n"
        "2026-12-02,Coffee,-4.00,food,\n"
        "2026-12-02,Market,-0.10,food,tx-1\n"
        "2026-12-02,Market,-0.20,food,tx-2\n"
    )
    r1 = store.import_csv("p1", csv_ok, account_name="Checking")
    assert r1["data_class"] == "P0" and r1["posted"] is False
    assert r1["imported"] == 5 and r1["skipped_duplicates"] == 0
    assert r1["total_amount_cents"] == 99170

    # Re-importing the exact same CSV skips every single row cleanly (including both coffees).
    r2 = store.import_csv("p1", csv_ok, account_name="Checking")
    assert r2["imported"] == 0 and r2["skipped_duplicates"] == 5

    # Minor 9: amended row sharing an external_id on the same account is skipped.
    csv_amended = (
        "date,description,amount,envelope_id,external_id\n"
        "2026-12-03,Market Amended,-0.20,food,tx-2\n"
    )
    assert store.import_csv("p1", csv_amended, account_name="Checking")["imported"] == 0

    # Minor 8: separate account does not mix with Checking during reconciliation.
    store.import_csv(
        "p1",
        "date,description,amount\n2026-12-02,Interest,5.00\n",
        account_name="Savings",
    )

    # B2: October & November spending must NOT reduce December's monthly cap!
    store.import_csv(
        "p1",
        "date,description,amount,envelope_id\n"
        "2026-10-15,Bulk,-400.00,food\n"
        "2026-11-10,Snacks,-4.00,food\n"
        "2026-12-05,Pantry,-450.00,food\n",
        account_name="OtherCard",
    )

    # Malformed CSV & oversized field (>131072 bytes, Minor 3) raise ValueError (400), never csv.Error (500).
    csv_bad = (
        "date,description,amount,envelope_id\n"
        "2026-12-03,Valid Row,-5.00,food\n"
        "2026-12-99,Bad Date,-1.00,food\n"
    )
    with pytest.raises(ValueError, match="calendar date"):
        store.import_csv("p1", csv_bad)
    csv_bad_env = (
        "date,description,amount,envelope_id\n"
        "2026-12-03,Unknown Env,-5.00,nope\n"
    )
    with pytest.raises(ValueError, match="unknown envelope_id"):
        store.import_csv("p1", csv_bad_env)
    with pytest.raises(ValueError, match="malformed CSV"):
        store.import_csv("p1", "date,description,amount\n2026-12-01," + ("x" * 140_000) + ",1.00\n")

    dec_summary = store.envelope_summary("p1", month="2026-12")
    assert dec_summary[0]["month"] == "2026-12"
    assert dec_summary[0]["spent_cents"] == 45830
    assert dec_summary[0]["remaining_cents"] == 4170
    oct_summary = store.envelope_summary("p1", month="2026-10")
    assert oct_summary[0]["spent_cents"] == 40000 and oct_summary[0]["remaining_cents"] == 10000
    with pytest.raises(ValueError, match="YYYY-MM"):
        store.envelope_summary("p1", month="2026-13")

    bal = store.reconcile("p1", account_name="Checking", opening_cents=10000, closing_cents=109170)
    assert bal["balanced"] is True and bal["difference_cents"] == 0 and bal["tx_count"] == 5
    # R2 Minor 1: case-insensitive / whitespace-normalized account matching across import & reconcile.
    bal_ci = store.reconcile("p1", account_name="checking", opening_cents=10000, closing_cents=109170)
    assert bal_ci["balanced"] is True and bal_ci["tx_count"] == 5
    sav = store.reconcile("p1", account_name="Savings", opening_cents=0, closing_cents=500)
    assert sav["balanced"] is True and sav["tx_count"] == 1
    unbal = store.reconcile("p1", account_name="Checking", opening_cents=10000, closing_cents=109200)
    assert unbal["balanced"] is False and unbal["difference_cents"] == 30

    # Per-profile isolation & forget.
    assert store.export_profile("p2")["transactions"] == []
    store.forget_profile("p1")
    assert store.export_profile("p1")["transactions"] == []
    assert store.export_profile("p1")["envelopes"] == []


def test_contacts_and_private_workouts_crud_isolation_and_validation(tmp_path: Path):
    store = ops_contacts.LocalPersonalOpsStore(tmp_path / "personal.sqlite")
    store.upsert_contact(
        "p1",
        contact_id="c1",
        display_name="Ada Lovelace",
        email="ada@example.org",
        org="Analytical",
        follow_up_date="2026-12-28",
    )
    store.upsert_contact("p1", contact_id="c2", display_name="Grace Hopper", follow_up_date="2027-01-15")
    # Minor 1: Unicode case-insensitive search + literal % and _ escaping.
    store.upsert_contact("p1", contact_id="c3", display_name="Élodie Martin", org="100% Real_Org")
    assert [c["contact_id"] for c in store.list_contacts("p1", q="élodie")] == ["c3"]
    assert [c["contact_id"] for c in store.list_contacts("p1", q="%")] == ["c3"]
    assert [c["contact_id"] for c in store.list_contacts("p1", q="_")] == ["c3"]
    assert len(store.list_contacts("p1", q="ada")) == 1
    assert [c["contact_id"] for c in store.list_contacts("p1", due_before="2026-12-31")] == ["c1"]
    assert store.list_contacts("p2") == []

    w1 = store.log_workout("p1", entry_id="w1", logged_date="2026-12-25", movement="squat", reps=10, sets=3, duration_s=120.0)
    w1_dup = store.log_workout("p1", entry_id="w1", logged_date="2026-12-25", movement="squat", reps=99, sets=9)
    assert w1["saved"] is True and w1_dup["saved"] is False and w1_dup["entry"]["reps"] == 10
    assert store.summary_counts("p1") == {"contacts": 3, "workouts": 1}
    assert store.summary_counts("p2") == {"contacts": 0, "workouts": 0}

    with pytest.raises(ValueError):
        store.upsert_contact("p1", contact_id="bad id", display_name="X")
    with pytest.raises(ValueError):
        store.log_workout("p1", entry_id="w2", logged_date="2026-12-25", movement="bad\ud800")

    exp = store.export_profile("p1")
    assert exp["data_class"] == "P0" and exp["historical_scores_untouched"] is True
    assert len(exp["contacts"]) == 3 and len(exp["workouts"]) == 1
    assert store.delete_contact("p1", "c2") is True
    assert store.delete_workout("p1", "w1") is True
    store.forget_profile("p1")
    assert store.summary_counts("p1") == {"contacts": 0, "workouts": 0}


def test_ops_http_routes_auth_stop_guest_profile_and_no_store(tmp_path: Path):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>ops</title>", "utf-8")
    app = create_app(
        tmp_path / "state",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        boot_token="ops-boot",
        html_path=html,
        use_dbos=False,
    )
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert client.get("/api/ops/status").status_code in (401, 403)
        hive_err = client.get("/api/ops/status", headers=HIVE)
        assert hive_err.status_code == 403 and "no-store" in hive_err.headers.get("cache-control", "")

        st = client.get("/api/ops/status?month=2026-12", headers=USER)
        assert st.status_code == 200 and st.json()["data_class"] == "P0" and st.json()["month"] == "2026-12"
        assert "no-store" in st.headers.get("cache-control", "")
        ext = {row["app"]: row for row in st.json()["external_apps"]}
        assert ext["Actual Budget"]["pin"].startswith("PINNED_NOT_PULLED")
        assert ext["Actual Budget"]["port"] == "127.0.0.1:18610"
        assert ext["wger"]["pin"].startswith("PINNED_NOT_PULLED")
        assert ext["wger"]["port"] == "127.0.0.1:18650"
        assert ext["Bigcapital"]["pin"].startswith("KEEP_EXTERNAL")
        assert ext["Firefly III"]["pin"] == "REJECTED_DUPLICATE"
        assert ext["Dolibarr"]["pin"] == "HOLD_UNTIL_NEEDED"
        assert ext["ERPNext"]["pin"] == "HOLD_UNTIL_NEEDED"
        assert ext["Twenty CRM"]["pin"] == "HOLD_UNTIL_NEEDED"
        assert all(row["legal"] == "HOLD (D13)" for row in ext.values())
        prof = st.json()["profile"]

        # Mismatched profile rejected 409 with no-store.
        bad_prof = client.post(
            "/api/ops/finance/envelopes",
            headers=USER,
            json={"profile": "p_other", "envelope_id": "env1", "name": "Home", "monthly_cap_cents": 10000},
        )
        assert bad_prof.status_code == 409 and "no-store" in bad_prof.headers.get("cache-control", "")

        # Minor 10: string passed for monthly_cap_cents is rejected 400.
        assert client.post(
            "/api/ops/finance/envelopes",
            headers=USER,
            json={"profile": prof, "envelope_id": "env1", "name": "Home", "monthly_cap_cents": "500"},
        ).status_code == 400

        # Valid finance + contacts + workout lifecycle.
        assert client.post(
            "/api/ops/finance/envelopes",
            headers=USER,
            json={"profile": prof, "envelope_id": "env1", "name": "Home", "monthly_cap_cents": 10000},
        ).status_code == 200
        imp = client.post(
            "/api/ops/finance/import-csv",
            headers=USER,
            json={"profile": prof, "account_name": "Main", "csv_text": "date,description,amount,envelope_id\n2026-12-01,Lamp,-25.50,env1\n"},
        )
        assert imp.status_code == 200 and imp.json()["imported"] == 1
        rec = client.post(
            "/api/ops/finance/reconcile",
            headers=USER,
            json={"profile": prof, "account_name": "Main", "opening_cents": 10000, "closing_cents": 7450},
        )
        assert rec.status_code == 200 and rec.json()["balanced"] is True

        assert client.post(
            "/api/ops/contacts",
            headers=USER,
            json={"profile": prof, "contact_id": "c-1", "display_name": "Alex"},
        ).status_code == 200
        assert client.post(
            "/api/ops/workouts",
            headers=USER,
            json={"profile": prof, "entry_id": "w-1", "logged_date": "2026-12-25", "movement": "pushup", "reps": 15, "sets": 2},
        ).status_code == 200
        assert client.post("/api/ops/contacts", headers=HIVE, json={"profile": prof, "contact_id": "c-2", "display_name": "No"}).status_code == 403

        # Guest mode sealed (403 on reads and writes, with no-store).
        client.post("/api/profiles/guest/enter", headers=USER, json={})
        g_err = client.get("/api/ops/status", headers=USER)
        assert g_err.status_code == 403 and "no-store" in g_err.headers.get("cache-control", "")
        assert client.get("/api/ops/contacts", headers=USER).status_code == 403
        assert client.post("/api/ops/contacts", headers=USER, json={"profile": prof, "contact_id": "g", "display_name": "G"}).status_code == 403
        client.post("/api/profiles/guest/exit", headers=USER, json={})

        # STOP latch returns 423 on mutations with no-store.
        client.post("/api/stop", headers=USER)
        s_err = client.post(
            "/api/ops/contacts",
            headers=USER,
            json={"profile": prof, "contact_id": "s", "display_name": "S"},
        )
        assert s_err.status_code == 423 and "no-store" in s_err.headers.get("cache-control", "")
        assert client.delete("/api/ops/finance", headers=USER).status_code == 423
        assert client.delete("/api/ops/personal", headers=USER).status_code == 423
        client.post("/api/system/clear-stop", headers=USER)

        # R2 Minor 3: 422 validation error and 405 Method Not Allowed on /api/ops/* carry Cache-Control: no-store.
        err_422 = client.get("/api/ops/contacts?limit=abc", headers=USER)
        assert err_422.status_code == 422 and "no-store" in err_422.headers.get("cache-control", "")
        err_405 = client.put("/api/ops/status", headers=USER)
        assert err_405.status_code == 405 and "no-store" in err_405.headers.get("cache-control", "")

        # Clean export & forget.
        assert len(client.get("/api/ops/personal/export", headers=USER).json()["contacts"]) == 1
        assert client.delete("/api/ops/personal", headers=USER).status_code == 200
        assert client.delete("/api/ops/finance", headers=USER).status_code == 200
        assert client.get("/api/ops/personal/export", headers=USER).json()["contacts"] == []
        assert client.get("/api/ops/finance/export", headers=USER).json()["transactions"] == []


def test_ops_mid_body_profile_switch_saves_nothing(tmp_path: Path):
    gates = F17Gates()
    ctx = {
        "check_origin": lambda r: None,
        "check_token": lambda r: None,
        "require_user_actor": lambda r, why: None,
        "is_guest": lambda: False,
        "is_stopped": lambda: False,
        "active_profile_id": lambda: "p_1",
        "f17_gates": gates,
        "state_root": tmp_path,
    }
    app = FastAPI()
    app.include_router(build_router(ctx))
    client = TestClient(app)

    def body_gen():
        gates.profile_changing("switch")
        yield json.dumps({"profile": "p_1", "contact_id": "c-mid", "display_name": "Mid"}).encode()

    assert client.post("/api/ops/contacts", content=body_gen()).status_code == 409
    assert ops_contacts.LocalPersonalOpsStore(tmp_path / "ops_personal.sqlite").list_contacts("p_1") == []
