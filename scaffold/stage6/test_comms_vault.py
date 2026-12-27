"""Tests for Focus 13 Wave 1 — Lane 3: Encrypted Mail, Contacts & Calendar Desk.

Covers Claude Opus Audit requirements B3, B4, B5, Sec 2, Note 1, Note 5:
- Zero sqlcipher3 / zero raw socket/SMTP/IMAP/HTTP imports in CommsVault & routes_f13_comms
- PBKDF2-HMAC-SHA256 (600k default, test-only kdf_iterations override) + AES-256-GCM P0 encryption
- Mandatory negative canary byte scan across .sqlite, .sqlite-wal, .sqlite-shm, .vault.json (0 hits)
- AAD tamper detection across tables/records/profiles & zero on-disk FTS index
- HTML mail sanitization (strips scripts/styles/iframes/objects/forms/on*/javascript:/remote pixels)
- Per-profile accounts_enabled helper (default False) & OutboundBridgeContract (hexgenie-mail-bridge)
- Harmonia T2 Proposal validation + mandatory fault-injection crash-after-send recovery test
  (for both mail Message-ID and calendar invite UID)
- Parser reuse (group_offline_messages, DailyPlanner.parse_ics/export_ics, meeting_prep)
- Consented meeting minutes gate (strict consent_recorded=True)
- Full FastAPI APIRouter integration tests (check_origin, check_token, M3, guest 403, STOP 423)
"""
from __future__ import annotations

import ast
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from cryptography.exceptions import InvalidTag
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from scaffold.coordinator import routes_f13_comms as routes_mod
from scaffold.harmonia.membrane import Membrane, validate_proposal
from scaffold.stage6 import comms_vault as cv_mod
from scaffold.stage6.comms_vault import (
    ACCOUNTS_ENABLED,
    DATA_CLASS_MAX,
    DEFAULT_BRIDGE_CONTRACT,
    HANDSFREE_LEVEL,
    KDF_ITERATIONS,
    STRICT_MAIL_CSP,
    UNTRUSTED_MAIL_NOTICE,
    VAULT_IDLE_TIMEOUT_S,
    CommsVault,
    build_deterministic_invite_uid,
    build_deterministic_message_id,
    build_outbound_mail_proposal,
    generate_meeting_agenda,
    generate_meeting_minutes,
    get_outbound_bridge_spec,
    reconcile_calendar_invite,
    reconcile_outbound_send,
    sanitize_mail_html,
)
from scaffold.stage6.side_tasks_and_drafts import (
    get_accounts_enabled,
    group_offline_messages,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
TEST_KDF_ITERS = 2_000  # Explicit test-only override; production KDF_ITERATIONS == 600_000


# ============================================================================================
# 1. Static Invariants, Zero Forbidden Imports & Lazy Router Loading
# ============================================================================================


def test_first_open_rolls_back_partial_schema_and_retries(tmp_path, monkeypatch):
    db = tmp_path / "comms_vault_default.sqlite"
    with monkeypatch.context() as patch:
        patch.setattr(cv_mod, "_COMMS_SCHEMA", cv_mod._COMMS_SCHEMA + "\nCREATE TABLE incomplete (")
        with pytest.raises(sqlite3.OperationalError):
            CommsVault(tmp_path)
    connection = sqlite3.connect(db)
    try:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert not connection.execute("SELECT name FROM sqlite_schema").fetchall()
    finally:
        connection.close()
    initial = CommsVault(tmp_path).status()
    assert len(initial["counts"]) == 6 and not any(initial["counts"].values())
    assert not initial["vault_exists"] and not initial["unlocked"] and not initial["accounts_enabled"]
    assert CommsVault(tmp_path).status() == initial


class TestStaticAndCryptoInvariants:
    def test_zero_sqlcipher_or_network_imports_and_production_kdf(self) -> None:
        assert HANDSFREE_LEVEL == "H3"
        assert DATA_CLASS_MAX == "P0"
        assert ACCOUNTS_ENABLED is False
        assert KDF_ITERATIONS == 600_000

        forbidden_modules = {
            "sqlcipher3",
            "socket",
            "smtplib",
            "imaplib",
            "poplib",
            "ftplib",
            "http",
            "urllib",
            "requests",
            "httpx",
            "aiohttp",
        }
        forbidden_calls = {"eval", "exec", "compile"}

        for mod in (cv_mod, routes_mod):
            src_path = Path(mod.__file__)
            tree = ast.parse(src_path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root = alias.name.split(".")[0]
                        assert root not in forbidden_modules, f"{src_path.name}: forbidden import {alias.name}"
                elif isinstance(node, ast.ImportFrom) and node.module:
                    root = node.module.split(".")[0]
                    assert root not in forbidden_modules, f"{src_path.name}: forbidden import-from {node.module}"
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    assert node.func.id not in forbidden_calls, f"{src_path.name}: forbidden call {node.func.id}"

    def test_routes_f13_comms_import_is_strictly_lazy(self) -> None:
        code = (
            "import sys; import scaffold.coordinator.routes_f13_comms; "
            "bad = [m for m in sys.modules if m.startswith(('scaffold.stage6', 'scaffold.workspace'))]; "
            "assert not bad, f'eager imports found: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout


# ============================================================================================
# 2. P0 Encryption at Rest & Mandatory Negative Canary Disk Scan (Audit B5 + Note 1 + Q3)
# ============================================================================================


class TestP0EncryptionAndCanaryNegativeScan:
    def test_mandatory_canary_negative_byte_scan_all_disk_files(self, tmp_path: Path) -> None:
        """Write known P0 canaries to mail, contacts & calendar; checkpoint; assert ZERO bytes on disk."""
        canaries = [
            "SECRET_SUBJECT_991",
            "alice.canary@example.test",
            "555-0199-SECRET",
            "Private Cardiologist Appt",
        ]
        vault_dir = tmp_path / "vault_state"
        v = CommsVault(vault_dir, profile_id="owner_primary")
        res = v.unlock(passphrase="correct-horse-battery-staple-99", kdf_iterations=TEST_KDF_ITERS)
        assert res["created"] is True
        recovery_code = res["recovery_code"]
        assert recovery_code.startswith("HG-")

        # Write P0 canary data across Mail, Drafts, Contacts, Calendar, Meetings, and Outbox Ledger
        eml = (
            "Message-ID: <msg-canary-991@example.test>\r\n"
            "From: alice.canary@example.test\r\n"
            "To: bob@example.test\r\n"
            "Subject: SECRET_SUBJECT_991\r\n"
            "Date: Tue, 15 Apr 2026 10:00:00 +0000\r\n"
            "\r\n"
            "Please confirm Private Cardiologist Appt and call 555-0199-SECRET.\r\n"
        )
        ing = v.ingest_mail([eml])
        assert ing["ingested_count"] == 1
        assert ing["untrusted_data"] is True

        v.create_draft(
            to="alice.canary@example.test",
            subject="Re: SECRET_SUBJECT_991",
            body="Calling 555-0199-SECRET regarding Private Cardiologist Appt",
        )
        v.add_contact(
            name="Alice Canary",
            emails=["alice.canary@example.test"],
            phones=["555-0199-SECRET"],
            notes="Discussed SECRET_SUBJECT_991 and Private Cardiologist Appt",
        )
        v.add_event(
            summary="Private Cardiologist Appt",
            start="2026-04-20T14:00:00",
            end="2026-04-20T15:00:00",
            location="Clinic Room 555-0199-SECRET",
            description="Follow up on SECRET_SUBJECT_991",
            attendees=["alice.canary@example.test"],
        )
        generate_meeting_minutes(
            title="Private Cardiologist Appt Notes",
            transcript_or_notes="TODO: email alice.canary@example.test about SECRET_SUBJECT_991 at 555-0199-SECRET",
            attendees=["alice.canary@example.test"],
            consent_recorded=True,
            consent_participants=["owner_primary", "alice.canary@example.test"],
            vault=v,
        )

        # In-memory decrypted search works while unlocked (no on-disk FTS)
        search_res = v.search_mail("SECRET_SUBJECT_991")
        assert search_res["count"] == 1
        assert search_res["fts_on_disk"] is False
        assert search_res["untrusted_data"] is True

        # Verify SQLite schema has ZERO FTS virtual tables and WAL mode
        with sqlite3.connect(str(v.db_path)) as raw_conn:
            mode = str(raw_conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            assert mode == "wal"
            schema_rows = raw_conn.execute("SELECT name, sql FROM sqlite_master").fetchall()
            for name, ddl in schema_rows:
                ddl_l = (ddl or "").lower()
                assert "fts3" not in ddl_l and "fts4" not in ddl_l and "fts5" not in ddl_l, (
                    f"FTS virtual table found on disk: {name} -> {ddl}"
                )

        # Close DB + WAL checkpoint
        v.close()
        assert v.is_unlocked is False

        # Scan EVERY file on disk (.sqlite, .sqlite-wal, .sqlite-shm, .vault.json, etc.)
        scanned_files = list(vault_dir.rglob("*"))
        assert any(f.name.endswith(".sqlite") for f in scanned_files)
        assert any(f.name.endswith(".vault.json") for f in scanned_files)

        for disk_file in scanned_files:
            if not disk_file.is_file():
                continue
            raw_bytes = disk_file.read_bytes()
            lower_bytes = raw_bytes.lower()
            for canary in canaries:
                assert canary.encode("utf-8") not in raw_bytes, f"Canary {canary!r} leaked in {disk_file.name}"
                assert canary.lower().encode("utf-8") not in lower_bytes, (
                    f"Lowercase canary {canary!r} leaked in {disk_file.name}"
                )

        # Verify unlock via Q3 printed recovery code restores all P0 data cleanly
        v2 = CommsVault(vault_dir, profile_id="owner_primary")
        with pytest.raises(PermissionError):
            v2.list_contacts()  # locked fails closed
        with pytest.raises(PermissionError):
            v2.unlock(passphrase="wrong-passphrase")

        u2 = v2.unlock(recovery_code=recovery_code)
        assert u2["unlocked"] is True and u2["created"] is False
        assert v2.search_mail("SECRET_SUBJECT_991")["count"] == 1
        assert v2.list_contacts("555-0199-SECRET")[0]["emails"] == ["alice.canary@example.test"]
        assert v2.list_events("Cardiologist")[0]["summary"] == "Private Cardiologist Appt"
        v2.close()

    def test_aad_tamper_detection_fails_closed(self, tmp_path: Path) -> None:
        v = CommsVault(tmp_path / "aad_test", profile_id="p_alice")
        v.unlock(passphrase="pass-123", kdf_iterations=TEST_KDF_ITERS)
        c1 = v.add_contact(name="First Person", emails=["first@example.test"])
        c2 = v.add_contact(name="Second Person", emails=["second@example.test"])

        # Tamper SQLite directly: copy c1's ciphertext+nonce into c2's row (record_id AAD mismatch!)
        with sqlite3.connect(str(v.db_path)) as conn:
            row = conn.execute(
                "SELECT nonce, ciphertext FROM contacts WHERE record_id = ?", (c1["contact_id"],)
            ).fetchone()
            conn.execute(
                "UPDATE contacts SET nonce = ?, ciphertext = ? WHERE record_id = ?",
                (row[0], row[1], c2["contact_id"]),
            )
            conn.commit()

        with pytest.raises(InvalidTag):
            v.get_contact(c2["contact_id"])
        v.close()


# ============================================================================================
# 3. HTML Mail Sanitizer & Untrusted Data Tagging (Audit Sec 2)
# ============================================================================================


class TestHtmlSanitizerAndUntrustedData:
    def test_strips_active_tags_handlers_js_urls_and_all_remote_resources(self) -> None:
        malicious = """
        <html>
          <head>
            <style>body { background-image: url("https://track.evil.test/css-pixel.png"); }</style>
            <link rel="stylesheet" href="https://track.evil.test/s.css">
          </head>
          <body>
            <script>alert("xss")</script>
            <iframe src="https://evil.test/frame"></iframe>
            <object data="https://evil.test/obj.swf"></object>
            <form action="https://phish.test/login">
              <input name="password" type="password"><button>Sign in</button>
            </form>
            <p onclick="steal()" onmouseover="evil()">Hello <b>Alice</b>!</p>
            <img src="https://tracker.test/open.gif" width="1" height="1">
            <img src="http://tracker.test/plain.png">
            <img src="//tracker.test/proto-rel.png">
            <img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7">
            <div style="background:url(https://tracker.test/inline.png)">Safe body text</div>
            <a href="javascript:alert(1)">Bad JS Link</a>
            <a href="java&#x09;script:alert(2)">Obfuscated JS Link</a>
            <a href="mailto:bob@example.test">Email Bob</a>
          </body>
        </html>
        """
        res = sanitize_mail_html(malicious)
        html_out = res["sanitized_html"]
        text_out = res["plain_text"]

        assert res["csp"] == STRICT_MAIL_CSP == "default-src 'none'"
        assert 'content="default-src \'none\'"' in html_out
        assert res["untrusted_data"] is True
        assert res["untrusted_notice"] == UNTRUSTED_MAIL_NOTICE

        # Dangerous elements & payloads completely gone
        for forbidden in (
            "<script",
            "alert(",
            "<style",
            "<iframe",
            "<object",
            "<form",
            "<input",
            "onclick",
            "onmouseover",
            "javascript:",
            "<img",
            "tracker.test",
            "track.evil.test",
            "evil.test",
            "phish.test",
            "data:image/gif",
        ):
            assert forbidden not in html_out.lower(), f"leaked {forbidden!r} in sanitized_html"
            assert forbidden not in text_out.lower(), f"leaked {forbidden!r} in plain_text"

        # Safe content & counters preserved
        assert "Hello Alice!" in text_out
        assert "Safe body text" in text_out
        assert "Bad JS Link" in text_out
        assert "mailto:bob@example.test" in html_out
        assert res["remote_resources_blocked"] >= 7
        assert res["dangerous_elements_stripped"] >= 5
        assert res["event_handlers_stripped"] >= 2
        assert res["dangerous_urls_stripped"] >= 2


# ============================================================================================
# 4. Per-Profile ACCOUNTS_ENABLED & OutboundBridgeContract (Audit Note 5 + B3)
# ============================================================================================


class TestAccountsEnabledAndBridgeContract:
    def test_per_profile_accounts_enabled_defaults_false_and_respects_bool_opt_in(self) -> None:
        assert get_accounts_enabled() is False
        assert get_accounts_enabled(None) is False
        assert get_accounts_enabled({}) is False
        assert get_accounts_enabled({"accounts_enabled": "true"}) is False  # fail-closed non-bool
        assert get_accounts_enabled({"accounts_enabled": 1}) is False
        assert get_accounts_enabled({"accounts_enabled": False}) is False
        assert get_accounts_enabled({"accounts_enabled": True}) is True
        assert get_accounts_enabled({"prefs": {"accounts_enabled": True}}) is True

        # group_offline_messages preserves default False and respects per-profile opt-in
        sample = [{"subject": "Hello", "sender": "a@b.test", "body": "TODO: check"}]
        r_def = group_offline_messages(sample)
        assert r_def["accounts_enabled"] is False
        assert r_def["drafts"][0]["accounts_enabled"] is False

        r_on = group_offline_messages(sample, profile_settings={"accounts_enabled": True})
        assert r_on["accounts_enabled"] is True
        assert r_on["drafts"][0]["accounts_enabled"] is True
        assert r_on["send_blocked"] is True

    def test_outbound_bridge_contract_spec_and_fail_closed_validation(self) -> None:
        spec = get_outbound_bridge_spec()
        assert spec["bridge_process"] == "hexgenie-mail-bridge"
        assert spec["coordinator_process"] == "hexgenie-coordinator"
        assert spec["in_process_sockets_allowed"] is False
        assert "deny network inet" in spec["apparmor"]["coordinator"]
        assert spec["nftables"]["default_policy"] == "drop"

        req = {"message_id": "<hg-1234@hexgenie.local>"}
        with pytest.raises(PermissionError, match="Offline Switch"):
            DEFAULT_BRIDGE_CONTRACT.validate_dispatch_request(
                req, accounts_enabled=True, offline_switch=True, proposal_approved=True
            )
        with pytest.raises(PermissionError, match="accounts_enabled"):
            DEFAULT_BRIDGE_CONTRACT.validate_dispatch_request(
                req, accounts_enabled=False, offline_switch=False, proposal_approved=True
            )
        with pytest.raises(PermissionError, match="T2 approval"):
            DEFAULT_BRIDGE_CONTRACT.validate_dispatch_request(
                req, accounts_enabled=True, offline_switch=False, proposal_approved=False
            )
        ok = DEFAULT_BRIDGE_CONTRACT.validate_dispatch_request(
            req, accounts_enabled=True, offline_switch=False, proposal_approved=True
        )
        assert ok["ok"] is True and ok["bridge_process"] == "hexgenie-mail-bridge"


# ============================================================================================
# 5. Mandatory Fault-Injection Crash-After-Send Recovery & T2 Proposal (Audit B4)
# ============================================================================================


class TestIdempotentOutboundAndFaultInjection:
    def test_deterministic_ids_and_harmonia_t2_proposal_contract(self) -> None:
        mid1 = build_deterministic_message_id("p1", "dft_1", "Alice@Example.Test ", "  Project   Update ", "Hello world")
        mid2 = build_deterministic_message_id("p1", "dft_1", "alice@example.test", "project update", "Hello world")
        mid3 = build_deterministic_message_id("p1", "dft_1", "alice@example.test", "project update", "Changed body")
        assert mid1 == mid2
        assert mid1 != mid3
        assert mid1.startswith("<hg-") and mid1.endswith("@hexgenie.local>")

        prop = build_outbound_mail_proposal(
            profile_id="p1",
            draft_id="dft_1",
            to="alice@example.test",
            subject="Project Update",
            body="Hello world",
            message_id=mid1,
        )
        assert prop["risk_tier"] == 2
        assert prop["data_class"] == "P0"
        assert prop["effect_kind"] == "outbound"
        assert prop["payload"]["message_id"] == mid1
        assert prop["payload"]["draft_id"] == "dft_1"
        assert prop["payload"]["body_bytes"] == len(b"Hello world")
        assert prop["payload"]["preview_plain"] == (
            "Send local email draft (P0 fields redacted from unencrypted membrane log)"
        )
        # Zero plaintext P0 fields in proposal payload or provenance
        assert "to" not in prop["payload"]
        assert "subject" not in prop["payload"]
        assert "body_excerpt" not in prop["payload"]
        assert "alice@example.test" not in str(prop)
        assert "Project Update" not in str(prop)
        assert "Hello world" not in str(prop)
        # Validate directly against real Harmonia Membrane proposal validator
        validated = validate_proposal(prop)
        assert validated["risk_tier"] == 2
        assert validated["data_class"] == "P0"
        assert validated["kind"] == "ask_approval"

    def test_imp1_outbound_mail_proposal_zero_p0_leak_in_harmonia_sqlite(self, tmp_path: Path) -> None:
        """Submit outbound mail proposal to real Harmonia Membrane; raw SQLite bytes must have 0 canary hits."""
        to_canary = "CANARY_RECIPIENT_777@private.test"
        subj_canary = "CANARY_SECRET_SUBJECT_888"
        body_canary = "CANARY_BODY_MEDICAL_DIAGNOSIS_999"

        prop = build_outbound_mail_proposal(
            profile_id="owner",
            draft_id="dft_p0_1",
            to=to_canary,
            subject=subj_canary,
            body=body_canary,
        )
        assert prop["data_class"] == "P0"

        harmonia_db = tmp_path / "harmonia.sqlite"
        mm = Membrane(harmonia_db, notes_dir=tmp_path / "notes")
        try:
            res = mm.submit(prop, actor="user")
            assert res["decision"] == "awaiting_confirm"
            assert res["proposal"]["data_class"] == "P0"
        finally:
            mm.close()

        # Grep raw bytes of harmonia.sqlite (and any WAL/SHM sidecars) for all P0 canaries -> 0 hits!
        for p in tmp_path.glob("harmonia.sqlite*"):
            raw = p.read_bytes()
            raw_lower = raw.lower()
            for canary in (to_canary, subj_canary, body_canary):
                assert canary.encode("utf-8") not in raw, f"P0 canary {canary!r} leaked in {p.name}"
                assert canary.lower().encode("utf-8") not in raw_lower, (
                    f"Lowercase P0 canary {canary!r} leaked in {p.name}"
                )

    def test_imp6_in_flight_crash_without_sent_folder_match_never_resends(self, tmp_path: Path) -> None:
        """If ledger entry is in_flight and NOT in sent_folder_ids, NEVER invoke transport_fn again."""
        vault_dir = tmp_path / "imp6_inflight"
        v = CommsVault(vault_dir, profile_id="owner")
        v.unlock(passphrase="imp6-pass", kdf_iterations=TEST_KDF_ITERS)

        # Mail case
        mid = build_deterministic_message_id("owner", "dft_inflight", "bob@example.test", "Wire", "Details")
        mail_calls = 0

        def mail_transport(message_id: str, payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal mail_calls
            mail_calls += 1
            return {"smtp_status": "250 OK", "message_id": message_id}

        with pytest.raises(RuntimeError, match="CRASH"):
            reconcile_outbound_send(
                v.outbox_ledger,
                mid,
                [],
                mail_transport,
                on_after_transport=lambda _m, _r: (_ for _ in ()).throw(RuntimeError("CRASH")),
            )
        assert mail_calls == 1
        assert v.outbox_ledger.get_entry("mail", mid)["status"] == "in_flight"

        # Retry with EMPTY sent_folder_ids -> MUST NOT call mail_transport again!
        res = reconcile_outbound_send(v.outbox_ledger, mid, [], mail_transport)
        assert res["status"] == "in_flight_requires_reconciliation"
        assert res["duplicate_prevented"] is True
        assert res["requires_user_resolution"] is True
        assert res["transport_invoked"] is False
        assert res["message_id"] == mid
        assert mail_calls == 1

        # Calendar invite case
        uid = build_deterministic_invite_uid("owner", "evt_inflight", "Sync", "2026-06-01T10:00:00", ["bob@example.test"])
        cal_calls = 0

        def cal_transport(event_uid: str, payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal cal_calls
            cal_calls += 1
            return {"caldav_status": 201, "uid": event_uid}

        with pytest.raises(RuntimeError, match="CRASH"):
            reconcile_calendar_invite(
                v.outbox_ledger,
                uid,
                [],
                cal_transport,
                on_after_transport=lambda _u, _r: (_ for _ in ()).throw(RuntimeError("CRASH")),
            )
        assert cal_calls == 1
        cal_res = reconcile_calendar_invite(v.outbox_ledger, uid, [], cal_transport)
        assert cal_res["status"] == "in_flight_requires_reconciliation"
        assert cal_res["duplicate_prevented"] is True
        assert cal_res["requires_user_resolution"] is True
        assert cal_res["transport_invoked"] is False
        assert cal_res["uid"] == uid
        assert cal_calls == 1
        v.close()

    def test_mandatory_fault_injection_crash_after_send_prevents_duplicate_mail(self, tmp_path: Path) -> None:
        """Crash right after transport_fn delivers (before ledger commit); restart must NOT resend."""
        vault_dir = tmp_path / "fault_mail"
        v1 = CommsVault(vault_dir, profile_id="owner")
        v1.unlock(passphrase="fault-test-pass", kdf_iterations=TEST_KDF_ITERS)

        mid = build_deterministic_message_id("owner", "dft_crash_1", "bob@example.test", "Invoice", "Body text")
        sent_folder_ids: list[str] = []
        sent_count = 0

        def transport_fn(message_id: str, payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal sent_count
            sent_count += 1
            sent_folder_ids.append(message_id)
            return {"smtp_status": "250 OK", "message_id": message_id}

        def inject_crash_before_commit(_mid: str, _receipt: Any) -> None:
            raise RuntimeError("SIMULATED CRASH AFTER TRANSPORT DELIVERY BEFORE LEDGER COMMIT")

        # Attempt 1: transport delivers (sent_count becomes 1, Sent folder has mid), then crash!
        with pytest.raises(RuntimeError, match="SIMULATED CRASH"):
            reconcile_outbound_send(
                v1.outbox_ledger,
                mid,
                sent_folder_ids,
                transport_fn,
                payload={"to": "bob@example.test"},
                on_after_transport=inject_crash_before_commit,
            )

        assert sent_count == 1
        assert mid in sent_folder_ids
        entry_after_crash = v1.outbox_ledger.get_entry("mail", mid)
        assert entry_after_crash is not None
        assert entry_after_crash["status"] == "in_flight"  # NOT committed yet!
        v1.close()

        # Simulate DBOS restart / retry with fresh CommsVault instance from disk
        v2 = CommsVault(vault_dir, profile_id="owner")
        v2.unlock(passphrase="fault-test-pass")
        retry_res = reconcile_outbound_send(
            v2.outbox_ledger,
            mid,
            sent_folder_ids,  # Simulated IMAP Sent folder now contains Message-ID
            transport_fn,
            payload={"to": "bob@example.test"},
        )
        assert retry_res["status"] == "already_sent_reconciled"
        assert retry_res["duplicate_prevented"] is True
        assert retry_res["transport_invoked"] is False
        assert sent_count == 1  # transport_fn was NOT called a second time!

        # Third retry even with empty sent_folder_ids is still caught by reconciled local ledger
        retry_local = reconcile_outbound_send(
            v2.outbox_ledger,
            mid,
            [],
            transport_fn,
            payload={"to": "bob@example.test"},
        )
        assert retry_local["status"] == "already_sent_reconciled"
        assert retry_local["duplicate_prevented"] is True
        assert retry_local["reconciled_from"] == "local_ledger"
        assert sent_count == 1
        v2.close()

    def test_fault_injection_crash_after_send_prevents_duplicate_calendar_invite(self, tmp_path: Path) -> None:
        vault_dir = tmp_path / "fault_cal"
        v1 = CommsVault(vault_dir, profile_id="owner")
        v1.unlock(passphrase="fault-cal-pass", kdf_iterations=TEST_KDF_ITERS)

        uid = build_deterministic_invite_uid(
            "owner", "evt_1", "Design Review", "2026-05-01T10:00:00", ["bob@example.test"]
        )
        sent_uids: list[str] = []
        sent_count = 0

        def transport_fn(event_uid: str, payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal sent_count
            sent_count += 1
            sent_uids.append(event_uid)
            return {"caldav_status": 201, "uid": event_uid}

        with pytest.raises(RuntimeError, match="CRASH"):
            reconcile_calendar_invite(
                v1.outbox_ledger,
                uid,
                sent_uids,
                transport_fn,
                on_after_transport=lambda _u, _r: (_ for _ in ()).throw(RuntimeError("CRASH")),
            )
        assert sent_count == 1
        v1.close()

        v2 = CommsVault(vault_dir, profile_id="owner")
        v2.unlock(passphrase="fault-cal-pass")
        res = reconcile_calendar_invite(v2.outbox_ledger, uid, sent_uids, transport_fn)
        assert res["status"] == "already_sent_reconciled"
        assert res["duplicate_prevented"] is True
        assert sent_count == 1
        v2.close()


# ============================================================================================
# 6. Calendar .ics Reuse & Consented Meeting Agenda / Minutes
# ============================================================================================


class TestCalendarAndMeetingConsent:
    def test_ics_import_export_reuse_and_meeting_minutes_consent_gate(self, tmp_path: Path) -> None:
        v = CommsVault(tmp_path / "cal_meet", profile_id="owner")
        v.unlock(passphrase="cal-pass", kdf_iterations=TEST_KDF_ITERS)

        sample_ics = (
            "BEGIN:VCALENDAR\r\n"
            "VERSION:2.0\r\n"
            "BEGIN:VEVENT\r\n"
            "UID:sync-42@example.test\r\n"
            "DTSTART:20260422T093000\r\n"
            "DTEND:20260422T103000\r\n"
            "SUMMARY:Weekly Architecture Sync\r\n"
            "LOCATION:Room 3B\r\n"
            "DESCRIPTION:TODO: finalize encryption key rotation schedule.\r\n"
            "END:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        imp = v.import_ics(sample_ics)
        assert imp["imported_count"] == 1
        event_id = imp["events"][0]["event_id"]

        # Re-importing the same UID is idempotent (no duplicate event row)
        v.import_ics(sample_ics)
        assert len(v.list_events()) == 1

        exported = v.export_ics()
        assert "BEGIN:VCALENDAR" in exported
        assert "UID:sync-42@example.test" in exported
        assert "SUMMARY:Weekly Architecture Sync" in exported

        # Agenda generation links event + meeting_prep metadata + strict CSP HTML
        agenda = generate_meeting_agenda(
            title="Weekly Architecture Sync",
            event_id=event_id,
            attendees=["alice@example.test"],
            notes="Please review the backup checklist?",
            vault=v,
        )
        assert agenda["csp"] == STRICT_MAIL_CSP
        assert agenda["meeting_prep"]["app_id"] == "meeting-prep"
        assert len(agenda["action_items"]) >= 2

        # Consented minutes strictly refuse missing/False/non-bool consent_recorded
        for bad_consent in (False, None, "yes", 1):
            with pytest.raises(PermissionError, match="consent_recorded=True"):
                generate_meeting_minutes(
                    title="Weekly Sync",
                    transcript_or_notes="TODO: send recap",
                    consent_recorded=bad_consent,  # type: ignore[arg-type]
                    vault=v,
                )

        # Must NOT silently populate consent_participants from attendees
        with pytest.raises(PermissionError, match="consent_participants"):
            generate_meeting_minutes(
                title="Weekly Sync",
                transcript_or_notes="Action: Please send the updated docs by 2026-04-24.",
                attendees=["alice@example.test", "bob@example.test"],
                consent_recorded=True,
                vault=v,
            )

        # Solo notes with no attendees defaults consent_participants to ["user"]
        solo_mins = generate_meeting_minutes(
            title="Solo Reflection",
            transcript_or_notes="TODO: review budget.",
            consent_recorded=True,
            vault=v,
        )
        assert solo_mins["consent_participants"] == ["user"]

        mins = generate_meeting_minutes(
            title="Weekly Sync",
            transcript_or_notes="Action: Please send the updated docs by 2026-04-24.",
            attendees=["alice@example.test", "bob@example.test"],
            consent_recorded=True,
            consent_participants=["alice@example.test", "bob@example.test"],
            vault=v,
        )
        assert mins["consent_recorded"] is True
        assert mins["consent_participants"] == ["alice@example.test", "bob@example.test"]
        assert len(mins["action_items"]) == 1
        assert len(v.list_meeting_records("minutes")) == 2
        v.close()


# ============================================================================================
# 7. FastAPI Router Integration Tests (routes_f13_comms.build_router)
# ============================================================================================


def _make_router_test_app(
    tmp_path: Path,
    *,
    active_profile_id: str | None = None,
    vault_idle_timeout_s: float | None = None,
    vault_clock: Any = None,
    use_two_arg_getter: bool = False,
):
    token = "f13-comms-test-token"
    state: dict[str, Any] = {
        "guest": False,
        "stopped": False,
        "offline": False,
        "accounts_enabled": False,
        "accounts_enabled_by_profile": {},
        "active_profile": active_profile_id or "default",
        "proposals": [],
        "vault_lockers": [],
        "setting_calls": [],
    }

    def check_origin(request: Request) -> None:
        origin = request.headers.get("origin")
        if origin and not origin.startswith("http://127.0.0.1"):
            raise HTTPException(status_code=403, detail="Origin refused")

    def check_token(request: Request) -> None:
        tok = request.headers.get("x-hg-token")
        if tok != token:
            raise HTTPException(status_code=401, detail="Invalid or missing token")
        actor = (request.headers.get("x-hg-actor") or "user").strip().lower()
        request.state.actor = "hive" if actor == "hive" else "user"

    def require_user_actor(request: Request, detail: str) -> None:
        if getattr(request.state, "actor", "hive") != "user":
            raise HTTPException(status_code=403, detail=detail)

    def submit_proposal(proposal: dict[str, Any]) -> dict[str, Any]:
        validated = validate_proposal(proposal)
        state["proposals"].append(proposal)
        return {"decision": "awaiting_confirm", "proposal_id": validated["id"]}

    def get_profile_setting_3arg(key: str, default: Any = False, profile_id: str | None = None) -> Any:
        state["setting_calls"].append((key, default, profile_id))
        if key == "accounts_enabled":
            if profile_id and profile_id in state["accounts_enabled_by_profile"]:
                return state["accounts_enabled_by_profile"][profile_id]
            return state["accounts_enabled"]
        return default

    def get_profile_setting_2arg(key: str, default: Any = False) -> Any:
        state["setting_calls"].append((key, default))
        if key == "accounts_enabled":
            return state["accounts_enabled"]
        return default

    ctx: dict[str, Any] = {
        "workspace_root": tmp_path,
        "state_dir": tmp_path / "coord_state",
        "check_origin": check_origin,
        "check_token": check_token,
        "require_user_actor": require_user_actor,
        "is_guest": lambda: state["guest"],
        "is_stopped": lambda: state["stopped"],
        "submit_proposal": submit_proposal,
        "get_profile_setting": get_profile_setting_2arg if use_two_arg_getter else get_profile_setting_3arg,
        "offline_switch": lambda: state["offline"],
        "register_vault_locker": lambda fn: state["vault_lockers"].append(fn),
        "kdf_iterations": TEST_KDF_ITERS,
    }
    if active_profile_id is not None:
        ctx["active_profile_id"] = lambda: state["active_profile"]
    if vault_idle_timeout_s is not None:
        ctx["vault_idle_timeout_s"] = vault_idle_timeout_s
    if vault_clock is not None:
        ctx["vault_clock"] = vault_clock
    app = FastAPI()
    app.include_router(routes_mod.build_router(ctx))
    return TestClient(app), state, {"X-HG-Token": token}, {"X-HG-Token": token, "X-HG-Actor": "hive"}


class TestF13CommsRouterEndpointsAndGuards:
    def test_full_router_lifecycle_and_security_guards(self, tmp_path: Path) -> None:
        client, state, auth, hive_auth = _make_router_test_app(tmp_path)

        # Auth, Origin & M3 guards
        assert client.get("/api/f13/comms/status").status_code == 401
        assert client.get("/api/f13/comms/status", headers={**auth, "Origin": "https://evil.test"}).status_code == 403
        assert client.get("/api/f13/comms/status", headers=hive_auth).status_code == 403
        assert client.post("/api/f13/comms/vault/unlock", headers=hive_auth, json={"passphrase": "x"}).status_code == 403

        # Status before unlock
        st = client.get("/api/f13/comms/status", headers=auth)
        assert st.status_code == 200
        assert st.json()["unlocked"] is False
        assert st.json()["accounts_enabled"] is False
        assert st.json()["fts_on_disk"] is False

        # Locked vault refuses P0 reads/writes with 423
        assert client.get("/api/f13/comms/contacts", headers=auth).status_code == 423
        assert client.post("/api/f13/comms/mail/search", headers=auth, json={"query": "hi"}).status_code == 423

        # Guest mode blocks vault unlock, writes, and private reads with 403
        state["guest"] = True
        assert client.post("/api/f13/comms/vault/unlock", headers=auth, json={"passphrase": "pw"}).status_code == 403
        assert client.post("/api/f13/comms/contacts", headers=auth, json={"name": "A"}).status_code == 403
        assert client.get("/api/f13/comms/contacts", headers=auth).status_code == 403
        gst = client.get("/api/f13/comms/status", headers=auth)
        assert gst.status_code == 200 and gst.json()["guest_mode"] is True and gst.json()["unlocked"] is False
        state["guest"] = False

        # STOP latch blocks mutations with 423
        state["stopped"] = True
        assert client.post("/api/f13/comms/vault/unlock", headers=auth, json={"passphrase": "pw"}).status_code == 423
        state["stopped"] = False

        # Unlock (first create)
        un = client.post("/api/f13/comms/vault/unlock", headers=auth, json={"passphrase": "my-vault-pass"})
        assert un.status_code == 200
        udata = un.json()
        assert udata["unlocked"] is True and udata["created"] is True
        assert udata["recovery_code"].startswith("HG-")

        # Sanitize endpoint
        san = client.post(
            "/api/f13/comms/mail/sanitize",
            headers=auth,
            json={"raw_html": '<p onclick="x()">Hi</p><script>bad()</script><img src="https://px.test/1.gif">'},
        )
        assert san.status_code == 200
        assert san.json()["remote_resources_blocked"] == 1
        assert san.json()["untrusted_data"] is True
        assert san.json()["csp"] == STRICT_MAIL_CSP

        # Ingest & Search Mail
        ing = client.post(
            "/api/f13/comms/mail/ingest",
            headers=auth,
            json={
                "messages": [
                    {
                        "message_id": "<m1@example.test>",
                        "sender": "alice@example.test",
                        "subject": "Quarterly Plan",
                        "body": "TODO: review Q3 numbers before Friday.",
                    }
                ]
            },
        )
        assert ing.status_code == 200 and ing.json()["ingested_count"] == 1 and ing.json()["untrusted_data"] is True

        srch = client.post("/api/f13/comms/mail/search", headers=auth, json={"query": "Quarterly"})
        assert srch.status_code == 200 and srch.json()["count"] == 1

        # Draft + send-propose gates (accounts_enabled=False -> 403; offline_switch=True -> 403; enabled -> T2)
        dft = client.post(
            "/api/f13/comms/mail/draft",
            headers=auth,
            json={"to": "alice@example.test", "subject": "Re: Quarterly Plan", "body": "Looks good!"},
        )
        assert dft.status_code == 200
        draft_id = dft.json()["draft"]["draft_id"]

        # Blocked by default accounts_enabled=False
        sp_blocked = client.post("/api/f13/comms/mail/send-propose", headers=auth, json={"draft_id": draft_id})
        assert sp_blocked.status_code == 403
        assert len(state["proposals"]) == 0

        # Blocked when offline_switch=True even if accounts_enabled=True
        state["accounts_enabled"] = True
        state["offline"] = True
        sp_offline = client.post("/api/f13/comms/mail/send-propose", headers=auth, json={"draft_id": draft_id})
        assert sp_offline.status_code == 403
        assert len(state["proposals"]) == 0

        # Allowed when accounts_enabled=True and offline_switch=False -> submits Harmonia T2 Proposal!
        state["offline"] = False
        sp_ok = client.post("/api/f13/comms/mail/send-propose", headers=auth, json={"draft_id": draft_id})
        assert sp_ok.status_code == 200
        sp_data = sp_ok.json()
        assert sp_data["proposal_submitted"] is True
        assert sp_data["risk_tier"] == 2
        assert sp_data["effect_kind"] == "outbound"
        assert len(state["proposals"]) == 1
        assert state["proposals"][0]["risk_tier"] == 2
        assert state["proposals"][0]["effect_kind"] == "outbound"

        # Contacts CRUD
        c_post = client.post(
            "/api/f13/comms/contacts",
            headers=auth,
            json={"name": "Dr. Lee", "emails": ["lee@clinic.test"], "phones": ["555-0100"]},
        )
        assert c_post.status_code == 200
        cid = c_post.json()["contact"]["contact_id"]
        c_get = client.get("/api/f13/comms/contacts", headers=auth)
        assert c_get.status_code == 200 and c_get.json()["count"] == 1
        c_del = client.delete(f"/api/f13/comms/contacts/{cid}", headers=auth)
        assert c_del.status_code == 200 and c_del.json()["deleted"] is True
        assert client.get("/api/f13/comms/contacts", headers=auth).json()["count"] == 0

        # Calendar CRUD + ICS import/export
        e_post = client.post(
            "/api/f13/comms/calendar/events",
            headers=auth,
            json={"summary": "Team Lunch", "start": "2026-04-25T12:00:00", "end": "2026-04-25T13:00:00"},
        )
        assert e_post.status_code == 200
        assert client.get("/api/f13/comms/calendar/events", headers=auth).json()["count"] == 1

        ics_imp = client.post(
            "/api/f13/comms/calendar/import-ics",
            headers=auth,
            json={
                "ics": (
                    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
                    "UID:imp-1@test\r\nDTSTART:20260426T090000\r\nDTEND:20260426T100000\r\n"
                    "SUMMARY:Imported Standup\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
                )
            },
        )
        assert ics_imp.status_code == 200 and ics_imp.json()["imported_count"] == 1
        ics_exp = client.get("/api/f13/comms/calendar/export-ics", headers=auth)
        assert ics_exp.status_code == 200 and "Imported Standup" in ics_exp.json()["ics"]

        # Meetings: agenda & consented minutes
        ag = client.post(
            "/api/f13/comms/meetings/agenda",
            headers=auth,
            json={"title": "Sprint Review", "notes": "TODO: demo comms vault"},
        )
        assert ag.status_code == 200 and ag.json()["agenda"]["csp"] == STRICT_MAIL_CSP

        # Minutes refused without consent_recorded=True
        mn_no = client.post(
            "/api/f13/comms/meetings/minutes",
            headers=auth,
            json={"title": "Sprint Review", "transcript_or_notes": "TODO: ship", "consent_recorded": False},
        )
        assert mn_no.status_code == 403

        mn_ok = client.post(
            "/api/f13/comms/meetings/minutes",
            headers=auth,
            json={"title": "Sprint Review", "transcript_or_notes": "TODO: ship", "consent_recorded": True},
        )
        assert mn_ok.status_code == 200 and mn_ok.json()["minutes"]["consent_recorded"] is True

        # STOP latch returns 423 across mutations even while vault is unlocked
        state["stopped"] = True
        assert client.post("/api/f13/comms/mail/ingest", headers=auth, json={"messages": []}).status_code == 423
        assert client.post("/api/f13/comms/mail/draft", headers=auth, json={"to": "a@b", "body": "x"}).status_code == 423
        assert client.post("/api/f13/comms/mail/send-propose", headers=auth, json={"draft_id": draft_id}).status_code == 423
        assert client.post("/api/f13/comms/contacts", headers=auth, json={"name": "X"}).status_code == 423
        assert client.delete("/api/f13/comms/contacts/cnt_1", headers=auth).status_code == 423
        assert client.post("/api/f13/comms/calendar/events", headers=auth, json={"summary": "S", "start": "2026-04-25T12:00:00"}).status_code == 423
        assert client.post("/api/f13/comms/calendar/import-ics", headers=auth, json={"ics": "x"}).status_code == 423
        assert client.post("/api/f13/comms/meetings/agenda", headers=auth, json={"title": "A"}).status_code == 423
        assert client.post("/api/f13/comms/meetings/minutes", headers=auth, json={"title": "M", "transcript_or_notes": "x", "consent_recorded": True}).status_code == 423
        state["stopped"] = False

        # Lock vault -> subsequent P0 reads fail closed with 423
        lk = client.post("/api/f13/comms/vault/lock", headers=auth, json={})
        assert lk.status_code == 200 and lk.json()["unlocked"] is False
        assert client.get("/api/f13/comms/contacts", headers=auth).status_code == 423

    def test_imp2_per_profile_accounts_enabled_3arg_and_2arg_compat(self, tmp_path: Path) -> None:
        # 3-arg callable (matching server.py _f13_get_profile_setting(key, default, profile_id))
        client, state, auth, _ = _make_router_test_app(tmp_path / "p3")
        state["accounts_enabled_by_profile"] = {"alice": True, "bob": False}
        st_alice = client.get("/api/f13/comms/status?profile_id=alice", headers=auth)
        assert st_alice.status_code == 200 and st_alice.json()["accounts_enabled"] is True
        st_bob = client.get("/api/f13/comms/status?profile_id=bob", headers=auth)
        assert st_bob.status_code == 200 and st_bob.json()["accounts_enabled"] is False
        assert ("accounts_enabled", False, "alice") in state["setting_calls"]
        assert ("accounts_enabled", False, "bob") in state["setting_calls"]

        # 2-arg minimal mock callable backward compatibility
        client2, state2, auth2, _ = _make_router_test_app(tmp_path / "p2", use_two_arg_getter=True)
        state2["accounts_enabled"] = True
        st2 = client2.get("/api/f13/comms/status", headers=auth2)
        assert st2.status_code == 200 and st2.json()["accounts_enabled"] is True
        assert ("accounts_enabled", False) in state2["setting_calls"]

    def test_imp9_idle_timeout_auto_locks_vault_and_zeroes_keys(self, tmp_path: Path) -> None:
        assert VAULT_IDLE_TIMEOUT_S == 900.0
        now = {"t": 10_000.0}
        v = CommsVault(tmp_path / "idle_direct", profile_id="owner", clock=lambda: now["t"], idle_timeout_s=60.0)
        v.unlock(passphrase="idle-pass", kdf_iterations=TEST_KDF_ITERS)
        key_ref = v._record_key
        assert isinstance(key_ref, bytearray) and any(b != 0 for b in key_ref)

        # Within idle window: access succeeds and refreshes _last_access_ts
        now["t"] += 50.0
        v.add_contact(name="Still Unlocked", emails=["u@example.test"])
        assert len(v.list_contacts()) == 1

        # Advance past idle window (> 60s since last access) -> auto-locks & zeroes key material
        now["t"] += 61.0
        with pytest.raises(PermissionError, match="idle timeout|locked"):
            v.list_contacts()
        assert v.is_unlocked is False
        assert all(b == 0 for b in key_ref)

        # Router also returns 423 after idle timeout expires
        r_now = {"t": 20_000.0}
        client, _, auth, _ = _make_router_test_app(
            tmp_path / "idle_router",
            vault_idle_timeout_s=30.0,
            vault_clock=lambda: r_now["t"],
        )
        assert client.post("/api/f13/comms/vault/unlock", headers=auth, json={"passphrase": "pw"}).status_code == 200
        assert client.get("/api/f13/comms/contacts", headers=auth).status_code == 200
        r_now["t"] += 31.0
        assert client.get("/api/f13/comms/contacts", headers=auth).status_code == 423

    def test_imp9_vault_locker_callback_and_active_profile_binding(self, tmp_path: Path) -> None:
        client, state, auth, _ = _make_router_test_app(tmp_path / "locker", active_profile_id="alice")
        assert len(state["vault_lockers"]) == 1

        # Mismatched profile_id -> 403 "profile_id must match active profile"
        r_mismatch = client.get("/api/f13/comms/status?profile_id=bob", headers=auth)
        assert r_mismatch.status_code == 403
        assert "active profile" in r_mismatch.json()["detail"].lower()

        r_unlock_bad = client.post(
            "/api/f13/comms/vault/unlock",
            headers=auth,
            json={"profile_id": "bob", "passphrase": "pw"},
        )
        assert r_unlock_bad.status_code == 403

        # Matching active profile unlocks cleanly
        r_unlock_ok = client.post(
            "/api/f13/comms/vault/unlock",
            headers=auth,
            json={"profile_id": "alice", "passphrase": "alice-pass"},
        )
        assert r_unlock_ok.status_code == 200 and r_unlock_ok.json()["unlocked"] is True
        assert client.get("/api/f13/comms/contacts?profile_id=alice", headers=auth).status_code == 200

        # Firing registered lock_all_vaults callback (e.g. STOP / guest_enter / profile_switch) locks immediately!
        lock_res = state["vault_lockers"][0]("global_stop")
        assert lock_res["ok"] is True and "alice" in lock_res["locked_profiles"]
        assert client.get("/api/f13/comms/contacts?profile_id=alice", headers=auth).status_code == 423

        # Also verify "default" is allowed when active_profile is "default"
        state["active_profile"] = "default"
        assert client.get("/api/f13/comms/status", headers=auth).status_code == 200
