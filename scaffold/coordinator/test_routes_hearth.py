"""Tests for Wave 1 Hearth Ledger, Answer Verifier, encrypted Notes, and Wave 2 module status API."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app

USER = {"X-HG-Token": "hearth-user-tok"}
HIVE = {"X-HG-Token": "hearth-hive-tok"}


def _make_client(tmp_path: Path, *, passphrase: str | None = None):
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

        mods = client.get("/api/hearth/modules", headers=USER)
        assert mods.status_code == 200 and "no-store" in mods.headers.get("cache-control", "")
        md = mods.json()
        assert md["c_floor_gb"] == 25 and md["c_floor_ok"] is True
        ids = {m["id"] for m in md["modules"]}
        assert {"actual_budget", "localai", "open_webui", "khoj", "messaging_bridge", "home_assistant"} <= ids

        # Guest sealed (403).
        client.post("/api/profiles/guest/enter", headers=USER, json={})
        assert client.get("/api/hearth/ledger", headers=USER).status_code == 403
        assert client.get("/api/hearth/notes", headers=USER).status_code == 403
        client.post("/api/profiles/guest/exit", headers=USER, json={})

        # STOP blocks mutations (423).
        client.post("/api/stop", headers=USER)
        assert client.post("/api/hearth/notes", headers=USER, json={"name": "a.md", "content": "hi"}).status_code == 423
        assert client.delete("/api/hearth/notes/a.md", headers=USER).status_code == 423
        client.post("/api/system/clear-stop", headers=USER)


def test_hearth_encrypted_notes_crud_and_traversal_blocked(tmp_path: Path):
    with _make_client(tmp_path, passphrase="hearth-vault-test-pass") as client:
        saved = client.post("/api/hearth/notes", headers=USER, json={"name": "daily.md", "content": "SECRET-NOTE-TEXT"})
        assert saved.status_code == 200 and saved.json()["encrypted"] is True
        assert saved.json()["stored_as"] == "daily.md.enc"
        on_disk = tmp_path / "state" / "notes" / "daily.md.enc"
        assert on_disk.is_file() and b"SECRET-NOTE-TEXT" not in on_disk.read_bytes()

        listed = client.get("/api/hearth/notes", headers=USER)
        assert listed.status_code == 200 and listed.json()["encrypted"] is True
        assert listed.json()["notes"] == [{"name": "daily.md", "content": "SECRET-NOTE-TEXT"}]

        # Reject path traversal and non-.md names.
        for bad_name in ("../evil.md", "sub/a.md", "a.txt", ".hidden.md"):
            assert client.post("/api/hearth/notes", headers=USER, json={"name": bad_name, "content": "x"}).status_code == 400

        deleted = client.delete("/api/hearth/notes/daily.md", headers=USER)
        assert deleted.status_code == 200 and deleted.json()["deleted"] is True
        assert not on_disk.exists()
        assert client.get("/api/hearth/notes", headers=USER).json()["notes"] == []
