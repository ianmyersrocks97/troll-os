"""Tests for Wave 1 Hearth Ledger, Answer Verifier, encrypted Notes, and Wave 2 module status API."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app

USER = {"X-HG-Token": "hearth-user-tok"}
HIVE = {"X-HG-Token": "hearth-hive-tok"}


def _make_client(tmp_path: Path, *, passphrase: str | None = None, extra_state: dict | None = None):
    html = tmp_path / "HexGenieOS.html"
    html.write_text("<title>hearth</title>", "utf-8")
    app = create_app(
        tmp_path / "state",
        token=USER["X-HG-Token"],
        hive_token=HIVE["X-HG-Token"],
        boot_token="hearth-boot",
        html_path=html,
        use_dbos=False,
        passphrase=passphrase,
    )
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_hearth_auth_guest_stop_ledger_verify_and_modules(tmp_path: Path):
    with _make_client(tmp_path) as client:
        assert client.get("/api/hearth/ledger").status_code in (401, 403)
        hive_err = client.get("/api/hearth/ledger", headers=HIVE)
        assert hive_err.status_code == 403 and "no-store" in hive_err.headers.get("cache-control", "")

        # Seed finance envelope + transaction for deterministic answer verification.
        ops = client.get("/api/ops/status?month=2026-12", headers=USER)
        prof = ops.json()["profile"]
        assert client.post(
            "/api/ops/finance/envelopes",
            headers=USER,
            json={"profile": prof, "envelope_id": "groceries", "name": "Food", "monthly_cap_cents": 40000},
        ).status_code == 200
        assert client.post(
            "/api/ops/finance/import-csv",
            headers=USER,
            json={"profile": prof, "csv_text": "date,description,amount,envelope_id\n2026-12-01,Store,-125.50,groceries\n"},
        ).status_code == 200

        led = client.get("/api/hearth/ledger?month=2026-12", headers=USER)
        assert led.status_code == 200 and "no-store" in led.headers.get("cache-control", "")
        ld = led.json()
        assert ld["data_class"] == "P0" and ld["read_only"] is True
        assert ld["spend_ledger"]["total_usd"] == 0.0 and ld["ops_summary"]["envelope_count"] == 1

        # B1: Ledger must NOT consume batched digest proposals and must stay readable while STOP latched.
        from scaffold.harmonia.membrane import Membrane
        m = Membrane(tmp_path / "state" / "harmonia.sqlite", tmp_path / "state" / "notes")
        try:
            m.conn.execute(
                "INSERT INTO proposal (id, ts, source, kind, interruption_class, risk_tier, data_class, payload_json, decision) "
                "VALUES ('batched-b1', '2026-12-25T10:00:00+00:00', 'hive', 'digest_item', 'batch', 0, 'P1', '{\"text\":\"keep me\"}', 'batched')"
            )
            m.conn.commit()
        finally:
            m.close()
        led1 = client.get("/api/hearth/ledger?month=2026-12", headers=USER)
        led2 = client.get("/api/hearth/ledger?month=2026-12", headers=USER)
        assert led1.json()["digest_pending_count"] == 1 and led2.json()["digest_pending_count"] == 1
        dig = client.get("/api/harmonia/digest", headers=USER)
        assert dig.status_code == 200 and len(dig.json().get("items") or []) == 1

        ver_ok = client.post(
            "/api/hearth/verify-answer",
            headers=USER,
            json={
                "domain": "finance",
                "month": "2026-12",
                "claims": {"envelopes": [{"envelope_id": "groceries", "spent_cents": 12550, "remaining_cents": 27450}]},
            },
        )
        assert ver_ok.status_code == 200 and ver_ok.json()["status"] == "VERIFIED" and ver_ok.json()["model_calls"] == 0

        ver_bad = client.post(
            "/api/hearth/verify-answer",
            headers=USER,
            json={"domain": "sum", "claims": {"line_items_dollars": ["0.10", "0.20"], "claimed_total_dollars": "0.31"}},
        )
        assert ver_bad.status_code == 200 and ver_bad.json()["status"] == "MISMATCH"

        # M1: bad month / bad tx_count / unknown sum keys return 400 with no-store (never 500).
        bad_month = client.get("/api/hearth/ledger?month=not-a-month", headers=USER)
        assert bad_month.status_code == 400 and "no-store" in bad_month.headers.get("cache-control", "")
        bad_tx = client.post(
            "/api/hearth/verify-answer",
            headers=USER,
            json={"domain": "finance", "claims": {"tx_count": [1]}},
        )
        assert bad_tx.status_code == 400 and "no-store" in bad_tx.headers.get("cache-control", "")
        bad_sum_key = client.post(
            "/api/hearth/verify-answer",
            headers=USER,
            json={"domain": "sum", "claims": {"line_items_dollars": ["1.00"], "claimed_total_dollars": "1.00", "extra": 1}},
        )
        assert bad_sum_key.status_code == 400

        # M6: receipt file drives live module status.
        receipt = tmp_path / "state" / "wave2_modules_receipt.json"
        receipt.write_text(json.dumps({"modules": {"localai": {"status": "RUNNING"}, "khoj": {"status": "BAD_STATUS"}}}), encoding="utf-8")
        mods = client.get("/api/hearth/modules", headers=USER)
        assert mods.status_code == 200 and "no-store" in mods.headers.get("cache-control", "")
        md = mods.json()
        assert md["c_floor_gb"] == 25 and md["c_floor_ok"] is not None
        by_id = {m["id"]: m for m in md["modules"]}
        assert {"actual_budget", "localai", "open_webui", "khoj", "messaging_bridge", "home_assistant"} <= set(by_id)
        assert by_id["localai"]["status"] == "RUNNING"
        assert by_id["khoj"]["status"] == "PINNED_NOT_PULLED"

        # B2: no-passphrase launch refuses plaintext note saves with 409.
        locked = client.post("/api/hearth/notes", headers=USER, json={"name": "plain.md", "content": "nope"})
        assert locked.status_code == 409 and "no-store" in locked.headers.get("cache-control", "")

        # Guest sealed (403).
        client.post("/api/profiles/guest/enter", headers=USER, json={})
        assert client.get("/api/hearth/ledger", headers=USER).status_code == 403
        assert client.get("/api/hearth/notes", headers=USER).status_code == 403
        client.post("/api/profiles/guest/exit", headers=USER, json={})

        # STOP blocks mutations (423), while read-only ledger still succeeds.
        client.post("/api/stop", headers=USER)
        assert client.get("/api/hearth/ledger?month=2026-12", headers=USER).status_code == 200
        assert client.post("/api/hearth/notes", headers=USER, json={"name": "a.md", "content": "hi"}).status_code == 423
        assert client.delete("/api/hearth/notes/a.md", headers=USER).status_code == 423
        client.post("/api/system/clear-stop", headers=USER)


def test_hearth_encrypted_notes_profile_isolation_and_plaintext_twin_cleanup(tmp_path: Path):
    with _make_client(tmp_path, passphrase="hearth-vault-test-pass") as client:
        p1 = client.get("/api/ops/status?month=2026-12", headers=USER).json()["profile"]
        # Seed a Harmonia session intent note (must never appear in Hearth notes or be deletable).
        notes_dir = tmp_path / "state" / "notes"
        notes_dir.mkdir(parents=True, exist_ok=True)
        intent_note = notes_dir / "intent-1.md"
        intent_note.write_text("SESSION-INTENT", encoding="utf-8")
        # Seed a legacy plaintext twin for p1's daily.md.
        legacy_twin = notes_dir / f"hearth-{p1}-daily.md"
        legacy_twin.write_text("OLD-PLAINTEXT", encoding="utf-8")

        saved = client.post("/api/hearth/notes", headers=USER, json={"name": "daily.md", "content": "SECRET-NOTE-TEXT"})
        assert saved.status_code == 200 and saved.json()["encrypted"] is True
        assert saved.json()["stored_as"] == f"hearth-{p1}-daily.md.enc"
        on_disk = notes_dir / f"hearth-{p1}-daily.md.enc"
        assert on_disk.is_file() and b"SECRET-NOTE-TEXT" not in on_disk.read_bytes()
        assert not legacy_twin.exists()

        listed = client.get("/api/hearth/notes", headers=USER)
        assert listed.status_code == 200 and listed.json()["encrypted"] is True
        assert listed.json()["notes"] == [{"name": "daily.md", "content": "SECRET-NOTE-TEXT"}]

        # Create & switch to a second profile: p1 notes must stay invisible and undeletable.
        c_resp = client.post("/api/profiles", headers=USER, json={"name": "Kid", "kind": "child"})
        assert c_resp.status_code == 200
        p2 = c_resp.json()["profile"]["id"]
        assert client.post("/api/profiles/switch", headers=USER, json={"profile_id": p2}).status_code == 200
        assert client.get("/api/hearth/notes", headers=USER).json()["notes"] == []
        assert client.delete("/api/hearth/notes/daily.md", headers=USER).json()["deleted"] is False
        assert on_disk.is_file() and intent_note.is_file()

        # Switch back to p1 and delete cleanly.
        assert client.post("/api/profiles/switch", headers=USER, json={"profile_id": p1}).status_code == 200
        for bad_name in ("../evil.md", "sub/a.md", "a.txt", ".hidden.md"):
            assert client.post("/api/hearth/notes", headers=USER, json={"name": bad_name, "content": "x"}).status_code == 400
        deleted = client.delete("/api/hearth/notes/daily.md", headers=USER)
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        assert not on_disk.exists() and intent_note.is_file()
        assert client.get("/api/hearth/notes", headers=USER).json()["notes"] == []


def test_hearth_modules_injected_reader_non_windows_and_ledger_error_null(tmp_path: Path):
    from fastapi import FastAPI
    from scaffold.coordinator import routes_hearth
    from scaffold.coordinator.f17_http import F17Gates

    app = FastAPI()
    ctx = {
        "f17_gates": F17Gates(),
        "active_profile_id": lambda: "p_test",
        "state_root": tmp_path,
        "is_stopped": lambda: False,
        "is_guest": lambda: False,
        "check_origin": lambda _r: None,
        "check_token": lambda _r: None,
        "require_user_actor": lambda _r, _m: None,
        "open_membrane": lambda: (_ for _ in ()).throw(AssertionError("unused")),
        "get_ledger": lambda: (_ for _ in ()).throw(RuntimeError("boom")),
        "c_free_gb_reader": lambda: None,
    }
    app.include_router(routes_hearth.build_router(ctx))
    with TestClient(app) as client:
        mods = client.get("/api/hearth/modules").json()
        assert mods["c_free_gb"] is None and mods["c_floor_ok"] is None and mods["c_floor_gb"] == 25

        from scaffold.harmonia.membrane import Membrane
        ctx["open_membrane"] = lambda: Membrane(tmp_path / "m.sqlite", tmp_path / "notes")
        led = client.get("/api/hearth/ledger").json()
        assert led["spend_ledger"] == {"verified": False, "total_usd": None}


def test_graceful_exit_route_decrypts_passphrase_profile_memories_n4(tmp_path: Path):
    import sqlite3
    from scaffold.stage6.profiles import ProfileManager

    with _make_client(tmp_path, passphrase="exit-pass") as client:
        p1 = client.get("/api/ops/status?month=2026-12", headers=USER).json()["profile"]
        pm = ProfileManager(tmp_path / "state" / "stage6_profiles", passphrase="exit-pass")
        try:
            pm.add_memory(p1, "ROUTE-EXPORT-MEM")
            pm.add_task(p1, "ROUTE-EXPORT-TASK")
        finally:
            pm.close()
        resp = client.post(
            "/api/system/graceful-exit",
            headers=USER,
            json={"confirm_t2": True, "readback_phrase": "export my data"},
        )
        assert resp.status_code == 200, resp.text
        dest = Path(resp.json()["dest"])
        db = sqlite3.connect(str(dest / "stage6_profiles_export.sqlite"))
        try:
            assert [r[0] for r in db.execute("SELECT text FROM memories")] == ["ROUTE-EXPORT-MEM"]
            assert [r[0] for r in db.execute("SELECT title FROM tasks")] == ["ROUTE-EXPORT-TASK"]
        finally:
            db.close()
