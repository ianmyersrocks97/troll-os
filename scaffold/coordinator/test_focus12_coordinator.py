"""Focus 12 Coordinator HTTP integration tests.

Verifies all 13 Focus 12 routes (W12 26-cap/11-sys smoke, W07c sanitized publication preview & staging,
W13 LoRA adapter foundry with Ed25519 grants, W08a MS3 compounding cycle, W10 isolated side-tasks,
Rank 24 offline local mail grouping, Rank 16 calm X51 milestones):
- Strictly lazy imports (importing scaffold.coordinator.server pulls in zero v4_*/stage6 modules)
- Charter M3 user-actor guards on mutations and sensitive reads
- Guest Mode fail-closed isolation (zero DB writes + 403 on sensitive owner reads)
- STOP latch enforcement (409)
- Strict unknown extra-field rejection (400)
- All 5 F12_ROUTES contracts matching focus6_journeys.py
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.gateway.adapter_foundry import sign_adapter_promote_grant
from scaffold.v4_governance.trust_ladder import Ed25519Signer, load_host_key

REPO_ROOT = Path(__file__).resolve().parents[2]
TOKEN = "focus12-test-token"
AUTH = {"X-HG-Token": TOKEN}
HIVE_ACTOR = {"X-HG-Token": TOKEN, "X-HG-Actor": "hive"}


def _make_minimal_safetensors(path: Path) -> str:
    tensor_bytes = b"\x00\x00\x80\x3f" * 4
    header = json.dumps(
        {
            "__metadata__": {"format": "pt", "adapter": "lora_test"},
            "lora_A.weight": {"dtype": "F32", "shape": [2, 2], "data_offsets": [0, len(tensor_bytes)]},
        },
        separators=(",", ":"),
    ).encode("utf-8")
    raw = struct.pack("<Q", len(header)) + header + tensor_bytes
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture()
def client_and_state(tmp_path: Path):
    state_dir = tmp_path / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    app = create_app(state_dir, token=TOKEN, use_dbos=False)
    with TestClient(app) as client:
        yield client, state_dir


def test_server_import_remains_strictly_lazy():
    code = (
        "import sys; import scaffold.coordinator.server; "
        "bad = [m for m in sys.modules if m.startswith(('scaffold.v4_', 'scaffold.stage6'))]; "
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


def test_f12_five_get_routes_live_and_schema(client_and_state):
    client, _ = client_and_state
    checks = [
        ("/api/v4/coverage/w12", ("ok", "capabilities", "system_areas", "summary")),
        ("/api/v4/publish/preview", ("ok", "projection", "validation", "export_rules_ok")),
        ("/api/v4/foundry/adapters", ("ok", "adapters", "hardware_live_trained")),
        ("/api/v4/compounding/status", ("ok", "trials", "summary")),
        ("/api/v4/sidetasks/status", ("ok", "side_tasks", "milestones", "mail_offline_default")),
    ]
    for path, required in checks:
        r = client.get(path, headers=AUTH)
        assert r.status_code == 200, f"{path} -> {r.status_code} {r.text}"
        data = r.json()
        assert data["ok"] is True, (path, data)
        for key in required:
            assert key in data, (path, key, data)

    # Sensitive reads refuse HIVE actor (M3)
    assert client.get("/api/v4/foundry/adapters", headers=HIVE_ACTOR).status_code == 403
    assert client.get("/api/v4/compounding/status", headers=HIVE_ACTOR).status_code == 403
    assert client.get("/api/v4/sidetasks/status", headers=HIVE_ACTOR).status_code == 403


def test_w12_coverage_and_w07c_publish_stage(client_and_state):
    client, state_dir = client_and_state
    r = client.post("/api/v4/coverage/w12/run", headers=AUTH, json={})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["model_calls"] == 0
    assert data["summary"]["capabilities_smoke_passed"] == 26
    assert data["summary"]["system_areas_smoke_passed"] == 11

    # Preview & local staging bundle
    prev = client.get("/api/v4/publish/preview", headers=AUTH)
    assert prev.status_code == 200 and prev.json()["export_rules_ok"] is True

    st = client.post("/api/v4/publish/stage", headers=AUTH, json={"release_id": "focus12-test"})
    assert st.status_code == 200, st.text
    sdata = st.json()
    assert sdata["ok"] is True and len(sdata["manifest_sha256"]) == 64
    assert (state_dir / "v4_publish_stage" / "hive" / "CURRENT_PROJECTION.json").is_file()


def test_w13_foundry_register_forged_and_valid_promote(client_and_state):
    client, state_dir = client_and_state
    assert client.get("/api/v4/foundry/adapters", headers=AUTH).status_code == 200

    art_dir = state_dir / "v4_foundry_artifacts"
    art_dir.mkdir(parents=True, exist_ok=True)
    art_sha = _make_minimal_safetensors(art_dir / "demo_lora.safetensors")
    base_sha = "1" * 64
    eval_sha = "2" * 64

    # Path traversal refused 403
    bad_path = client.post(
        "/api/v4/foundry/register",
        headers=AUTH,
        json={
            "adapter_id": "adp-escape",
            "base_seat_id": "daily_coexistence",
            "base_model_sha256": base_sha,
            "artifact_name": "../escape.safetensors",
            "spdx_license": "Apache-2.0",
            "adapter_vram_mib": 128,
            "rank": 8,
            "target_modules": ["q_proj"],
            "eval_receipt_sha256": eval_sha,
        },
    )
    assert bad_path.status_code == 403

    # NUL byte and ASCII control characters in artifact_name refused 400/403 (never 500)
    for bad_name in ("demo\x00lora.safetensors", "demo\nlora.safetensors", "demo\x1flora.safetensors", "C:demo.safetensors"):
        bad_ctrl = client.post(
            "/api/v4/foundry/register",
            headers=AUTH,
            json={
                "adapter_id": "adp-bad-name",
                "base_seat_id": "daily_coexistence",
                "base_model_sha256": base_sha,
                "artifact_name": bad_name,
                "spdx_license": "Apache-2.0",
                "adapter_vram_mib": 128,
                "rank": 8,
                "target_modules": ["q_proj"],
                "eval_receipt_sha256": eval_sha,
            },
        )
        assert bad_ctrl.status_code in (400, 403), (bad_name, bad_ctrl.status_code, bad_ctrl.text)

    # Valid registration
    reg = client.post(
        "/api/v4/foundry/register",
        headers=AUTH,
        json={
            "adapter_id": "adp-f12-1",
            "base_seat_id": "daily_coexistence",
            "base_model_sha256": base_sha,
            "artifact_name": "demo_lora.safetensors",
            "spdx_license": "Apache-2.0",
            "adapter_vram_mib": 128,
            "rank": 8,
            "target_modules": ["q_proj"],
            "eval_receipt_sha256": eval_sha,
        },
    )
    assert reg.status_code == 200, reg.text
    reg_adapter = reg.json()["adapter"]
    assert reg_adapter["state"] == "REGISTERED"
    base_model_id = reg_adapter["base_model_id"]

    # Forged promote grant -> 403
    rogue = Ed25519Signer(Ed25519PrivateKey.generate())
    forged = sign_adapter_promote_grant(
        rogue,
        adapter_id="adp-f12-1",
        adapter_sha256=art_sha,
        base_seat_id="daily_coexistence",
        base_model_id=base_model_id,
        base_model_sha256=base_sha,
        eval_receipt_sha256=eval_sha,
        expires_at=time.time() + 300,
    )
    assert client.post(
        "/api/v4/foundry/promote",
        headers=AUTH,
        json={"adapter_id": "adp-f12-1", "grant": forged},
    ).status_code == 403

    # Valid user-signed Ed25519 grant -> 200 SERVING
    user_signer = load_host_key(state_dir / "v4_keys" / "user_ed25519.key", forbidden_roots=())
    valid = sign_adapter_promote_grant(
        user_signer,
        adapter_id="adp-f12-1",
        adapter_sha256=art_sha,
        base_seat_id="daily_coexistence",
        base_model_id=base_model_id,
        base_model_sha256=base_sha,
        eval_receipt_sha256=eval_sha,
        expires_at=time.time() + 300,
    )
    prom = client.post(
        "/api/v4/foundry/promote",
        headers=AUTH,
        json={"adapter_id": "adp-f12-1", "grant": valid},
    )
    assert prom.status_code == 200, prom.text
    assert prom.json()["adapter"]["state"] == "SERVING"


def test_w08a_compounding_w10_sidetasks_mail_and_milestones(client_and_state):
    client, _ = client_and_state
    # Compounding run
    cr = client.post("/api/v4/compounding/run", headers=AUTH, json={})
    assert cr.status_code == 200, cr.text
    assert cr.json()["verdict"] in ("PROMOTE_PROPOSED", "COMPLETED_NO_GAIN", "REJECTED_REGRESSION")

    # Side task
    sr = client.post("/api/v4/sidetasks/run", headers=AUTH, json={"query": "hello local world"})
    assert sr.status_code == 200, sr.text
    assert sr.json()["foreground_untouched"] is True

    # Offline local mail grouping (zero accounts)
    mr = client.post(
        "/api/v4/mail/group",
        headers=AUTH,
        json={
            "messages": [
                {
                    "message_id": "<m1@local>",
                    "subject": "Release checklist",
                    "sender": "alex@local",
                    "date": "2026-12-18",
                    "body": "TODO: verify checksums by 2026-12-20\nCan you confirm?",
                }
            ]
        },
    )
    assert mr.status_code == 200, mr.text
    assert mr.json()["mail_offline_default"] is True
    assert len(mr.json()["threads"]) == 1

    # Malformed mail messages (neither str nor dict, or malformed group From:) rejected cleanly with 400 (never 500)
    for bad_msg in (123, "From: a:;b", "From: g: a@b;x", "From: a:;b\r\n\r\nhello", "From: g: a@b;x\r\n\r\nhello"):
        bad_mr = client.post(
            "/api/v4/mail/group",
            headers=AUTH,
            json={"messages": [bad_msg]},
        )
        assert bad_mr.status_code == 400, (bad_msg, bad_mr.status_code, bad_mr.text)

    # Calm milestone succeeds; FOMO milestone rejected 400
    ok_ms = client.post(
        "/api/v4/milestones/record",
        headers=AUTH,
        json={"domain": "code", "title": "Completed Focus 12 tests"},
    )
    assert ok_ms.status_code == 200, ok_ms.text
    bad_ms = client.post(
        "/api/v4/milestones/record",
        headers=AUTH,
        json={"domain": "code", "title": "Keep your 7-day Streak Badge!"},
    )
    assert bad_ms.status_code == 400


def test_f12_guest_stop_and_extra_fields_hardening(client_and_state):
    client, state_dir = client_and_state
    f12_sqlite_files = (
        "v4_capability_smoke_w12.sqlite",
        "v4_adapter_foundry.sqlite",
        "v4_compounding.sqlite",
        "stage6_sidetasks.sqlite",
    )
    foundry_reg_payload = {
        "adapter_id": "adp-guest-1",
        "base_seat_id": "daily_coexistence",
        "base_model_sha256": "1" * 64,
        "artifact_name": "demo_lora.safetensors",
        "spdx_license": "Apache-2.0",
        "adapter_vram_mib": 128,
        "rank": 8,
        "target_modules": ["q_proj"],
        "eval_receipt_sha256": "2" * 64,
    }
    foundry_promote_payload = {"adapter_id": "adp-guest-1", "grant": {"signature": "00"}}

    # Guest mode blocks ALL 3 owner GET endpoints and ALL 8 Focus 12 POST endpoints with 403,
    # leaving ZERO new Focus 12 SQLite files created on disk.
    assert client.post("/api/profiles/guest/enter", headers=AUTH).status_code == 200
    for owner_get in (
        "/api/v4/foundry/adapters",
        "/api/v4/compounding/status",
        "/api/v4/sidetasks/status",
    ):
        r = client.get(owner_get, headers=AUTH)
        assert r.status_code == 403, f"guest GET {owner_get} -> {r.status_code} {r.text}"

    # Non-owner safe GET routes remain readable in guest mode without creating SQLite stores
    assert client.get("/api/v4/coverage/w12", headers=AUTH).status_code == 200
    assert client.get("/api/v4/publish/preview", headers=AUTH).status_code == 200

    all_eight_posts = (
        ("/api/v4/coverage/w12/run", {}),
        ("/api/v4/publish/stage", {}),
        ("/api/v4/foundry/register", foundry_reg_payload),
        ("/api/v4/foundry/promote", foundry_promote_payload),
        ("/api/v4/compounding/run", {}),
        ("/api/v4/sidetasks/run", {"query": "guest isolated test"}),
        ("/api/v4/mail/group", {"messages": []}),
        ("/api/v4/milestones/record", {"domain": "code", "title": "Guest"}),
    )
    for path, payload in all_eight_posts:
        r = client.post(path, headers=AUTH, json=payload)
        assert r.status_code == 403, f"guest POST {path} -> {r.status_code} {r.text}"

    for db_name in f12_sqlite_files:
        assert not (state_dir / db_name).exists(), f"guest mode created {db_name}"

    assert client.post("/api/profiles/guest/exit", headers=AUTH).status_code == 200

    # Extra unknown fields rejected 400
    assert client.post("/api/v4/coverage/w12/run", headers=AUTH, json={"zzz": 1}).status_code == 400
    assert client.post("/api/v4/publish/stage", headers=AUTH, json={"zzz": 1}).status_code == 400
    assert client.post("/api/v4/foundry/register", headers=AUTH, json={**foundry_reg_payload, "zzz": 1}).status_code == 400
    assert client.post("/api/v4/foundry/promote", headers=AUTH, json={**foundry_promote_payload, "zzz": 1}).status_code == 400
    assert client.post("/api/v4/compounding/run", headers=AUTH, json={"zzz": 1}).status_code == 400
    assert client.post("/api/v4/sidetasks/run", headers=AUTH, json={"query": "hi", "zzz": 1}).status_code == 400
    assert client.post("/api/v4/mail/group", headers=AUTH, json={"messages": [], "zzz": 1}).status_code == 400
    assert client.post("/api/v4/milestones/record", headers=AUTH, json={"domain": "code", "title": "Ok", "zzz": 1}).status_code == 400

    # STOP latch -> 409 on ALL 8 Focus 12 POST endpoints (including foundry/register & foundry/promote)
    assert client.post("/api/stop", headers=AUTH).status_code == 200
    for path, payload in all_eight_posts:
        r = client.post(path, headers=AUTH, json=payload)
        assert r.status_code == 409, f"STOP POST {path} -> {r.status_code} {r.text}"
    assert client.post("/api/system/clear-stop", headers=AUTH).status_code == 200


def test_f12_publish_loads_persisted_w12_smoke_across_restart(tmp_path: Path):
    state_dir = tmp_path / "state_restart"
    state_dir.mkdir(parents=True, exist_ok=True)
    # First process runs W12 smoke so v4_capability_smoke_w12.sqlite is persisted
    app1 = create_app(state_dir, token=TOKEN, use_dbos=False)
    with TestClient(app1) as client1:
        r = client1.post("/api/v4/coverage/w12/run", headers=AUTH, json={})
        assert r.status_code == 200, r.text
        prev1 = client1.get("/api/v4/publish/preview", headers=AUTH)
        assert prev1.status_code == 200, prev1.text
        sha1 = prev1.json()["bundle_sha256"]

    # Second fresh app instance (unopened _lazy['w12_smoke']) must automatically load persisted smoke DB
    app2 = create_app(state_dir, token=TOKEN, use_dbos=False)
    with TestClient(app2) as client2:
        prev2 = client2.get("/api/v4/publish/preview", headers=AUTH)
        assert prev2.status_code == 200, prev2.text
        assert prev2.json()["bundle_sha256"] == sha1
        stage2 = client2.post("/api/v4/publish/stage", headers=AUTH, json={"release_id": "focus12-dev"})
        assert stage2.status_code == 200, stage2.text
        assert stage2.json()["bundle_sha256"] == sha1


def test_f12_corrupt_sqlite_stores_and_storage_oserror_fail_closed_503(tmp_path: Path):
    state_dir = tmp_path / "state_corrupt"
    state_dir.mkdir(parents=True, exist_ok=True)
    # Write corrupt SQLite headers for every Focus 12 store before launching the app
    for db_name in (
        "v4_capability_smoke_w12.sqlite",
        "v4_adapter_foundry.sqlite",
        "v4_compounding.sqlite",
        "stage6_sidetasks.sqlite",
    ):
        (state_dir / db_name).write_bytes(b"NOT A VALID SQLITE DATABASE FILE" * 8)

    art_dir = state_dir / "v4_foundry_artifacts"
    art_dir.mkdir(parents=True, exist_ok=True)
    _make_minimal_safetensors(art_dir / "demo_lora.safetensors")

    app = create_app(state_dir, token=TOKEN, use_dbos=False)
    with TestClient(app) as client:
        # W12 smoke & projection publish (both preview AND stage must fail closed with 503!)
        assert client.get("/api/v4/coverage/w12", headers=AUTH).status_code == 503
        assert client.post("/api/v4/coverage/w12/run", headers=AUTH, json={}).status_code == 503
        assert client.get("/api/v4/publish/preview", headers=AUTH).status_code == 503
        assert client.post("/api/v4/publish/stage", headers=AUTH, json={}).status_code == 503

        # Adapter foundry
        assert client.get("/api/v4/foundry/adapters", headers=AUTH).status_code == 503
        assert client.post(
            "/api/v4/foundry/register",
            headers=AUTH,
            json={
                "adapter_id": "adp-corrupt",
                "base_seat_id": "daily_coexistence",
                "base_model_sha256": "1" * 64,
                "artifact_name": "demo_lora.safetensors",
                "spdx_license": "Apache-2.0",
                "adapter_vram_mib": 128,
                "rank": 8,
                "target_modules": ["q_proj"],
                "eval_receipt_sha256": "2" * 64,
            },
        ).status_code == 503
        assert client.post(
            "/api/v4/foundry/promote",
            headers=AUTH,
            json={"adapter_id": "adp-corrupt", "grant": {"signature": "00"}},
        ).status_code == 503

        # Compounding harness
        assert client.get("/api/v4/compounding/status", headers=AUTH).status_code == 503
        assert client.post("/api/v4/compounding/run", headers=AUTH, json={}).status_code == 503

        # Side-tasks & milestones
        assert client.get("/api/v4/sidetasks/status", headers=AUTH).status_code == 503
        assert client.post("/api/v4/sidetasks/run", headers=AUTH, json={"query": "hello"}).status_code == 503
        assert client.post(
            "/api/v4/milestones/record",
            headers=AUTH,
            json={"domain": "code", "title": "Corrupt test"},
        ).status_code == 503

    # Also verify OSError on mkdir for staging_dir and art_root returns 503 (never 500)
    state_dir_io = tmp_path / "state_io_err"
    state_dir_io.mkdir(parents=True, exist_ok=True)
    (state_dir_io / "v4_publish_stage").write_text("file blocking dir", encoding="utf-8")
    (state_dir_io / "v4_foundry_artifacts").write_text("file blocking dir", encoding="utf-8")
    app_io = create_app(state_dir_io, token=TOKEN, use_dbos=False)
    with TestClient(app_io) as client_io:
        assert client_io.post("/api/v4/publish/stage", headers=AUTH, json={}).status_code == 503
        assert client_io.post(
            "/api/v4/foundry/register",
            headers=AUTH,
            json={
                "adapter_id": "adp-io",
                "base_seat_id": "daily_coexistence",
                "base_model_sha256": "1" * 64,
                "artifact_name": "demo_lora.safetensors",
                "spdx_license": "Apache-2.0",
                "adapter_vram_mib": 128,
                "rank": 8,
                "target_modules": ["q_proj"],
                "eval_receipt_sha256": "2" * 64,
            },
        ).status_code == 503


def test_f12_zero_byte_w12_smoke_db_returns_503_on_publish(tmp_path: Path):
    state_dir = tmp_path / "state_zero_byte_w12"
    state_dir.mkdir(parents=True, exist_ok=True)
    # Zero-byte W12 coverage smoke DB MUST fail closed with 503 on BOTH preview AND stage
    (state_dir / "v4_capability_smoke_w12.sqlite").write_bytes(b"")

    app = create_app(state_dir, token=TOKEN, use_dbos=False)
    with TestClient(app) as client:
        prev = client.get("/api/v4/publish/preview", headers=AUTH)
        assert prev.status_code == 503, (prev.status_code, prev.text)
        stage = client.post("/api/v4/publish/stage", headers=AUTH, json={"release_id": "focus12-zero"})
        assert stage.status_code == 503, (stage.status_code, stage.text)


def test_f12_mail_group_error_mapping(client_and_state, monkeypatch):
    import sqlite3
    import scaffold.stage6.side_tasks_and_drafts as mod

    client, _ = client_and_state
    for exc in (
        IndexError("bad header index"),
        OverflowError("date overflow"),
        AttributeError("'Group' object has no attribute 'local_part'"),
    ):
        monkeypatch.setattr(mod, "group_offline_messages", lambda _msgs, _e=exc: (_ for _ in ()).throw(_e))
        r = client.post("/api/v4/mail/group", headers=AUTH, json={"messages": []})
        assert r.status_code == 400, (exc, r.status_code, r.text)

    for exc in (OSError("disk error"), sqlite3.OperationalError("db locked")):
        monkeypatch.setattr(mod, "group_offline_messages", lambda _msgs, _e=exc: (_ for _ in ()).throw(_e))
        r = client.post("/api/v4/mail/group", headers=AUTH, json={"messages": []})
        assert r.status_code == 503, (exc, r.status_code, r.text)
