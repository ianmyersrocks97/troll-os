"""Integrated Focus 13 Coordinator E2E tests (Files, Office/PDF, Encrypted Comms, Utils).

Verifies all 4 Focus 13 APIRouters mounted into scaffold.coordinator.server.create_app:
- Real token/origin auth, M3 actor separation, guest sealing (403), and STOP latch (423).
- Real Harmonia Membrane T2 proposal integration for sync apply / document sign / mail send-propose.
- Encrypted P0 CommsVault zero-plaintext on-disk verification through live HTTP routes.
- Pure-Python DOCX/PDF round-trip, dry-run folder sync, QR SVG, FocusChronometer, RAM clipboard.
"""
from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from scaffold.coordinator.server import create_app


USER_TOK = "f13-user-token-test"
HIVE_TOK = "f13-hive-token-test"
U_HDR = {"X-HG-Token": USER_TOK}
H_HDR = {"X-HG-Token": HIVE_TOK}


@pytest.fixture()
def f13_client(tmp_path: Path):
    app = create_app(
        tmp_path / "state",
        token=USER_TOK,
        hive_token=HIVE_TOK,
        use_dbos=False,
    )
    return TestClient(app), tmp_path / "state"


def test_f13_status_routes_and_auth(f13_client):
    client, _ = f13_client
    for ep in (
        "/api/f13/files/status",
        "/api/f13/office/status",
        "/api/f13/comms/status",
        "/api/f13/utils/status",
    ):
        assert client.get(ep).status_code == 401
        r = client.get(ep, headers=U_HDR)
        assert r.status_code == 200, (ep, r.text)
        body = r.json()
        assert body["ok"] is True

    assert client.get("/api/f13/office/status", headers=U_HDR).json()["zero_agpl"] is True
    comms = client.get("/api/f13/comms/status", headers=U_HDR).json()
    assert comms["accounts_enabled"] is False
    assert comms["mail_offline_default"] is True
    assert comms["fts_on_disk"] is False
    utils = client.get("/api/f13/utils/status", headers=U_HDR).json()
    assert utils["clipboard_enabled"] is False
    assert utils["clipboard_ram_only"] is True
    assert utils["macros"]["status"] == "PARKED"


def test_f13_files_and_office_live_roundtrip(f13_client):
    client, state_dir = f13_client
    ws = state_dir / "f13_workspace"
    (ws / "notes.txt").write_text("hello focus 13\nline two\n", encoding="utf-8")

    br = client.post("/api/f13/files/browse", json={"rel_dir": "."}, headers=U_HDR)
    assert br.status_code == 200
    assert any(e["name"] == "notes.txt" for e in br.json()["entries"])

    ck = client.post("/api/f13/files/checksum", json={"path": "notes.txt"}, headers=U_HDR)
    assert ck.status_code == 200
    ck_body = ck.json()
    digest = ck_body.get("digest") or (ck_body.get("result") or {}).get("digest") or ""
    assert len(digest) == 64

    # Protected asset refusal
    prot = client.post(
        "/api/f13/files/rename/plan",
        json={"target_dir": "apps/alarm", "replace_from": "a", "replace_to": "b"},
        headers=U_HDR,
    )
    assert prot.status_code in (400, 403)

    # Pure-Python DOCX + PDF round-trip
    dc = client.post(
        "/api/f13/office/docx/create",
        json={"title": "Focus 13 Brief", "paragraphs": ["Alpha <1>", "Beta & 2"], "output_path": "brief.docx"},
        headers=U_HDR,
    )
    assert dc.status_code == 200, dc.text
    dr = client.post("/api/f13/office/docx/read", json={"docx_path": "brief.docx"}, headers=U_HDR)
    assert dr.status_code == 200
    dr_body = dr.json()
    docx_text = dr_body.get("text") or (dr_body.get("result") or {}).get("text") or ""
    assert "Alpha <1>" in docx_text

    pc = client.post(
        "/api/f13/office/pdf/create",
        json={"title": "Report", "lines": ["Line 1", "Line 2"], "output_path": "report.pdf"},
        headers=U_HDR,
    )
    assert pc.status_code == 200
    pi = client.post("/api/f13/office/pdf/inspect", json={"pdf_path": "report.pdf"}, headers=U_HDR)
    assert pi.status_code == 200
    pi_body = pi.json()
    pages = pi_body.get("page_count") or (pi_body.get("result") or {}).get("page_count") or 0
    assert pages >= 1


def test_f13_comms_vault_encryption_and_t2_proposal(f13_client):
    client, state_dir = f13_client
    u = client.post(
        "/api/f13/comms/vault/unlock",
        json={"passphrase": "correct-horse-f13-vault"},
        headers=U_HDR,
    )
    assert u.status_code == 200, u.text
    assert u.json()["unlocked"] is True
    # Hostile caller-supplied KDF downgrade over HTTP must be rejected
    bad_kdf = client.post(
        "/api/f13/comms/vault/unlock",
        json={"passphrase": "correct-horse-f13-vault", "kdf_iterations": 1000},
        headers=U_HDR,
    )
    assert bad_kdf.status_code == 400

    canary = "CANARY_LIVE_COORDINATOR_99182"
    ct = client.post(
        "/api/f13/comms/contacts",
        json={"name": canary, "emails": ["canary@example.test"], "phones": ["555-0199"]},
        headers=U_HDR,
    )
    assert ct.status_code == 200, ct.text

    # Mail send-propose must be blocked while accounts_enabled is False (R2 default)
    sp = client.post(
        "/api/f13/comms/mail/send-propose",
        json={"to": "canary@example.test", "subject": "Hi", "body": "Body"},
        headers=U_HDR,
    )
    assert sp.status_code == 403

    # Lock vault and assert canary never appears in raw files on disk
    assert client.post("/api/f13/comms/vault/lock", json={}, headers=U_HDR).status_code == 200
    for p in state_dir.rglob("*"):
        if p.is_file():
            raw = p.read_bytes()
            assert canary.encode("utf-8") not in raw, f"P0 canary leaked to {p}"


def test_f13_utils_m3_guest_and_stop_gates(f13_client):
    client, _ = f13_client
    calc = client.post("/api/f13/utils/calc", json={"expression": "2 + 3 * 4"}, headers=U_HDR)
    assert calc.status_code == 200
    calc_res = calc.json()["result"]
    assert (calc_res.get("exact") if isinstance(calc_res, dict) else str(calc_res)) == "14"

    qr = client.post("/api/f13/utils/qr", json={"payload": "https://example.invalid/f13"}, headers=U_HDR)
    assert qr.status_code == 200
    qr_body = qr.json()
    svg = qr_body.get("svg") or (qr_body.get("result") or {}).get("svg") or ""
    assert "<svg" in svg and "<script" not in svg.lower()

    # M3: HIVE actor cannot toggle user clipboard or mutate chronometer
    assert client.post("/api/f13/utils/clipboard/toggle", json={"enabled": True}, headers=H_HDR).status_code == 403
    assert client.post("/api/f13/office/docx/create", json={"title": "x", "paragraphs": ["a"], "output_path": "h.docx"}, headers=H_HDR).status_code == 403

    # STOP latch returns 423 on Focus 13 mutations
    assert client.post("/api/stop", json={}, headers=U_HDR).status_code == 200
    assert client.post("/api/f13/utils/chronometer/create", json={"name": "stopped"}, headers=U_HDR).status_code == 423
    assert client.post("/api/f13/office/pdf/create", json={"title": "s", "lines": ["a"], "output_path": "s.pdf"}, headers=U_HDR).status_code == 423
    assert client.post("/api/system/clear-stop", json={}, headers=U_HDR).status_code == 200

    # Guest mode seals writes (403) while allowing read-only calc
    g = client.post("/api/profiles/guest/enter", json={}, headers=U_HDR)
    assert g.status_code == 200
    assert client.post("/api/f13/utils/calc", json={"expression": "6 * 7"}, headers=U_HDR).status_code == 200
    assert client.post("/api/f13/comms/vault/unlock", json={"passphrase": "guest-fail"}, headers=U_HDR).status_code == 403
    assert client.post("/api/f13/office/docx/create", json={"title": "g", "paragraphs": ["a"], "output_path": "g.docx"}, headers=U_HDR).status_code == 403
    assert client.post("/api/f13/files/browse", json={"rel_dir": "."}, headers=U_HDR).status_code == 403


def test_f13_live_membrane_t2_flows_and_remediation_guards(f13_client):
    """End-to-end live create_app() proofs for B1/B2/B3 and Imp 1/2/5/9."""
    import time
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization

    client, state_dir = f13_client
    ws = state_dir / "f13_workspace"
    (ws / "src").mkdir(parents=True, exist_ok=True)
    (ws / "dst").mkdir(parents=True, exist_ok=True)
    (ws / "src" / "a.txt").write_text("sync payload alpha", encoding="utf-8")

    # 1. Real sync/plan -> awaiting_confirm -> unconfirmed/forged 403 -> confirm -> apply 200
    plan_res = client.post(
        "/api/f13/files/sync/plan",
        json={"src_dir": "src", "dst_dir": "dst", "delete_extraneous": False},
        headers=U_HDR,
    )
    assert plan_res.status_code == 200, plan_res.text
    pb = plan_res.json()
    pid = pb["proposal_id"]
    hmac_tok = pb["plan_hmac"]
    assert pb["decision"] == "awaiting_confirm"

    # Unconfirmed T2 proposal MUST fail 403
    r_unconf = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": pb, "proposal_id": pid, "plan_hmac": hmac_tok, "proposal_approved": True},
        headers=U_HDR,
    )
    assert r_unconf.status_code == 403

    # User confirms T2 proposal via Membrane
    conf = client.post(
        f"/api/harmonia/proposals/{pid}/confirm",
        json={"read_back_confirmed": True},
        headers=U_HDR,
    )
    assert conf.status_code == 200, conf.text

    # Forged plan with valid confirmed proposal_id MUST still fail 403
    forged = dict(pb)
    forged["actions"] = [{"op": "delete", "rel_path": "victim.txt"}]
    r_forged = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": forged, "proposal_id": pid, "plan_hmac": hmac_tok},
        headers=U_HDR,
    )
    assert r_forged.status_code == 403

    # Legitimate confirmed plan applies cleanly (M2: one-shot consumption)
    r_ok = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": pb, "proposal_id": pid, "plan_hmac": hmac_tok},
        headers=U_HDR,
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json().get("proposal_decision") == "consumed"
    assert (ws / "dst" / "a.txt").read_text(encoding="utf-8") == "sync payload alpha"

    # M2: Replaying the already-consumed T2 sync proposal MUST fail 403
    r_replay = client.post(
        "/api/f13/files/sync/apply",
        json={"plan": pb, "proposal_id": pid, "plan_hmac": hmac_tok},
        headers=U_HDR,
    )
    assert r_replay.status_code == 403

    # M1: Restic restore proposal binds digest to (repo_path, target_dir, snapshot_id) + one-shot
    (ws / "repo").mkdir(parents=True, exist_ok=True)
    (ws / "restore_a").mkdir(parents=True, exist_ok=True)
    (ws / "restore_b").mkdir(parents=True, exist_ok=True)
    rp = client.post(
        "/api/f13/files/backup/plan",
        json={"mode": "restore", "action": "propose", "repo_path": "repo", "target_dir": "restore_a", "snapshot_id": "snap-001"},
        headers=U_HDR,
    )
    assert rp.status_code == 200, rp.text
    restore_pid = rp.json()["proposal_id"]
    assert len(rp.json().get("plan_sha256", "")) == 64
    assert client.post(
        f"/api/harmonia/proposals/{restore_pid}/confirm",
        json={"read_back_confirmed": True},
        headers=U_HDR,
    ).status_code == 200
    # M1: Substituting target_dir or snapshot_id with confirmed restore proposal MUST fail 403
    r_bad_target = client.post(
        "/api/f13/files/backup/plan",
        json={"mode": "restore", "proposal_id": restore_pid, "repo_path": "repo", "target_dir": "restore_b", "snapshot_id": "snap-001", "vault_secret": "test-restic-vault-secret"},
        headers=U_HDR,
    )
    assert r_bad_target.status_code == 403
    # Minor 1a/1b: Short vault_secret returns 400 (never 500) AND does NOT consume the confirmed proposal
    r_short_secret = client.post(
        "/api/f13/files/backup/plan",
        json={"mode": "restore", "proposal_id": restore_pid, "repo_path": "repo", "target_dir": "restore_a", "snapshot_id": "snap-001", "vault_secret": "short"},
        headers=U_HDR,
    )
    assert r_short_secret.status_code == 400
    # Matching restore parameters succeed once and consume the proposal
    r_rest_ok = client.post(
        "/api/f13/files/backup/plan",
        json={"mode": "restore", "proposal_id": restore_pid, "repo_path": "repo", "target_dir": "restore_a", "snapshot_id": "snap-001", "vault_secret": "test-restic-vault-secret"},
        headers=U_HDR,
    )
    assert r_rest_ok.status_code == 200, r_rest_ok.text
    assert r_rest_ok.json().get("proposal_decision") == "consumed"
    # M2: Replay of consumed restore proposal MUST fail 403
    r_rest_replay = client.post(
        "/api/f13/files/backup/plan",
        json={"mode": "restore", "proposal_id": restore_pid, "repo_path": "repo", "target_dir": "restore_a", "snapshot_id": "snap-001", "vault_secret": "test-restic-vault-secret"},
        headers=U_HDR,
    )
    assert r_rest_replay.status_code == 403

    # 2. Real office sign/propose -> fabricated 403 -> unconfirmed 403 -> confirm -> sign 200
    (ws / "contract.txt").write_text("signed contract body", encoding="utf-8")
    priv_pem = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode("ascii")
    assert client.post(
        "/api/f13/office/sign",
        json={"file_path": "contract.txt", "proposal_id": "made-up-123", "signer_label": "alice", "user_private_key_pem": priv_pem},
        headers=U_HDR,
    ).status_code == 403
    assert not (ws / "contract.txt.sig.json").exists()

    sp = client.post(
        "/api/f13/office/sign/propose",
        json={"file_path": "contract.txt", "signer_label": "alice"},
        headers=U_HDR,
    )
    assert sp.status_code == 200, sp.text
    sign_pid = sp.json()["proposal_id"]
    assert client.post(
        "/api/f13/office/sign",
        json={"file_path": "contract.txt", "proposal_id": sign_pid, "signer_label": "alice", "user_private_key_pem": priv_pem},
        headers=U_HDR,
    ).status_code == 403
    assert client.post(
        f"/api/harmonia/proposals/{sign_pid}/confirm",
        json={"read_back_confirmed": True},
        headers=U_HDR,
    ).status_code == 200
    # Minor 1b: Invalid private key PEM returns 400 and does NOT consume the confirmed proposal
    assert client.post(
        "/api/f13/office/sign",
        json={"file_path": "contract.txt", "proposal_id": sign_pid, "signer_label": "alice", "user_private_key_pem": "not-a-valid-pem"},
        headers=U_HDR,
    ).status_code == 400
    assert not (ws / "contract.txt.sig.json").exists()
    # Minor 2: Signer label mismatch (mallory vs confirmed alice) returns 403 and does NOT consume proposal
    assert client.post(
        "/api/f13/office/sign",
        json={"file_path": "contract.txt", "proposal_id": sign_pid, "signer_label": "mallory", "user_private_key_pem": priv_pem},
        headers=U_HDR,
    ).status_code == 403
    assert not (ws / "contract.txt.sig.json").exists()
    signed = client.post(
        "/api/f13/office/sign",
        json={"file_path": "contract.txt", "proposal_id": sign_pid, "signer_label": "alice", "user_private_key_pem": priv_pem},
        headers=U_HDR,
    )
    assert signed.status_code == 200, signed.text
    assert (ws / "contract.txt.sig.json").exists()
    # M2: Replaying the already-consumed T2 sign proposal MUST fail 403
    signed_replay = client.post(
        "/api/f13/office/sign",
        json={"file_path": "contract.txt", "proposal_id": sign_pid, "signer_label": "alice", "user_private_key_pem": priv_pem},
        headers=U_HDR,
    )
    assert signed_replay.status_code == 403

    # 3. Power-tower, wrapped-call & symbolic blowup calc DoS (I1-r3) fail fast (<0.5s) with 400
    for bad_calc in (
        "9**9**9**9",
        "factorial(abs(2000000))",
        "2**abs(3000000000)",
        "2**floor(999999)",
        "exp(abs(50000))",
        "(x+y+z+t+1)**12*(x-y+z-t+2)**12",
        "((x+y+z+t+1)**12+1)/((x+y+z+1)**12+1)",
    ):
        t0 = time.monotonic()
        dos = client.post("/api/f13/utils/calc", json={"expression": bad_calc}, headers=U_HDR)
        assert dos.status_code == 400 and (time.monotonic() - t0) < 0.5, (bad_calc, dos.status_code)
    assert client.post("/api/f13/utils/calc", json={"expression": "2+2"}, headers=H_HDR).status_code == 403

    # 4. Per-profile accounts_enabled=True allows P0-redacted mail proposal with zero plaintext in harmonia.sqlite
    prof = client.post("/api/profiles", json={"name": "Owner", "kind": "adult"}, headers=U_HDR)
    assert prof.status_code == 200, prof.text
    prof_id = prof.json()["profile"]["id"]
    assert client.post("/api/profiles/switch", json={"profile_id": prof_id}, headers=U_HDR).status_code == 200
    # Omitting profile_id on /api/f13/comms/status resolves to the active profile; foreign profile_id stays 403
    st_active = client.get("/api/f13/comms/status", headers=U_HDR)
    assert st_active.status_code == 200 and st_active.json().get("profile_id") == prof_id
    assert client.get("/api/f13/comms/status?profile_id=foreign-profile", headers=U_HDR).status_code == 403
    upd = client.post(
        "/api/profiles/preferences",
        json={"profile_id": prof_id, "prefs": {"accounts_enabled": True}},
        headers=U_HDR,
    )
    assert upd.status_code == 200, upd.text
    assert client.post(
        "/api/f13/comms/vault/unlock",
        json={"profile_id": prof_id, "passphrase": "owner-p0-passphrase"},
        headers=U_HDR,
    ).status_code == 200

    p0_to = "secret.recipient@example.test"
    p0_subj = "SECRET_MEMBRANE_SUBJ_4412"
    p0_body = "SECRET_MEMBRANE_BODY_8821"
    mp = client.post(
        "/api/f13/comms/mail/send-propose",
        json={"profile_id": prof_id, "to": p0_to, "subject": p0_subj, "body": p0_body},
        headers=U_HDR,
    )
    assert mp.status_code == 200, mp.text
    harmonia_db = state_dir / "harmonia.sqlite"
    assert harmonia_db.is_file()
    raw_harmonia = harmonia_db.read_bytes()
    for canary in (p0_to, p0_subj, p0_body):
        assert canary.encode("utf-8") not in raw_harmonia, f"P0 canary {canary} leaked to harmonia.sqlite!"

    # 5. STOP automatically locks CommsVault AND blocks sync/plan (M3 -> 423)
    assert client.post("/api/stop", json={}, headers=U_HDR).status_code == 200
    assert client.post(
        "/api/f13/files/sync/plan",
        json={"src_dir": "src", "dst_dir": "dst"},
        headers=U_HDR,
    ).status_code == 423
    st = client.get(f"/api/f13/comms/status?profile_id={prof_id}", headers=U_HDR).json()
    assert st["unlocked"] is False
    assert client.post("/api/system/clear-stop", json={}, headers=U_HDR).status_code == 200
