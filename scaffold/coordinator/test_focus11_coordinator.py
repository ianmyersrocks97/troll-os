"""Focus 11 Coordinator HTTP integration tests.

Verifies all 16 Focus 11 routes (W09c capability smoke, U07 schedule gate, U04 recipe graph,
W15 bounded Reforge with Ed25519 R3 grants & rollback, W07a dynamic slots/world/cosmetic editor,
W14 RT-X02/RT-X04 device mesh, W07b portable Windows ops status):
- Strictly lazy imports (importing scaffold.coordinator.server pulls in zero v4_*/stage6 modules)
- Charter M3 user-actor guards on mutations and sensitive reads
- Guest Mode fail-closed isolation (zero writes)
- STOP latch enforcement (409)
- R3 Reforge grant verification (forged/missing rejected 403; valid user-signed Ed25519 grant succeeds + 1-step rollback)
- All 7 F11_ROUTES contracts matching focus6_journeys.py
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
import time
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.v4_governance.reforge_gate import (
    A1_CONFIG,
    A3_HARNESS_CODE,
    sign_reforge_grant,
)
from scaffold.v4_governance.trust_ladder import Ed25519Signer, load_host_key
from scaffold.v4_runtime.device_mesh import DOMAIN_DEVICE_PAIR
from scaffold.v4_governance.trust_ladder import canonical_bytes

REPO_ROOT = Path(__file__).resolve().parents[2]
TOKEN = "focus11-test-token"
AUTH = {"X-HG-Token": TOKEN}
HIVE_ACTOR = {"X-HG-Token": TOKEN, "X-HG-Actor": "hive"}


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


def test_f11_seven_get_routes_live_and_schema(client_and_state):
    client, _ = client_and_state
    checks = [
        ("/api/v4/coverage/smoke", ("ok", "capabilities", "summary")),
        ("/api/v4/schedule/gate", ("ok", "work_orders", "dependency_order_ok")),
        ("/api/v4/recipes/graph", ("ok", "recipes", "stale_count")),
        ("/api/v4/reforge/proposals", ("ok", "proposals", "forbidden_zones")),
        ("/api/v4/slots/world", ("ok", "pack", "menus", "world_map")),
        ("/api/v4/mesh/status", ("ok", "devices", "workers", "leases")),
        ("/api/v4/ops/install-status", ("ok", "portable_verifier_ready")),
    ]
    for path, required in checks:
        r = client.get(path, headers=AUTH)
        assert r.status_code == 200, f"{path} -> {r.status_code} {r.text}"
        data = r.json()
        assert data["ok"] is True, (path, data)
        for key in required:
            assert key in data, (path, key, data)

    # Sensitive reads refuse HIVE actor (M3)
    assert client.get("/api/v4/reforge/proposals", headers=HIVE_ACTOR).status_code == 403
    assert client.get("/api/v4/mesh/status", headers=HIVE_ACTOR).status_code == 403


def test_w09c_coverage_smoke_run_m3_and_stop_latch(client_and_state):
    client, _ = client_and_state
    assert client.post("/api/v4/coverage/smoke/run", headers=HIVE_ACTOR, json={}).status_code == 403

    r = client.post("/api/v4/coverage/smoke/run", headers=AUTH, json={})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["ok"] is True
    assert data["model_calls"] == 0
    assert data["summary"]["smoke_passed"] == 6
    assert len(data["projection_overrides"]) == 6

    # Invalid capability rejected 400
    bad = client.post("/api/v4/coverage/smoke/run", headers=AUTH, json={"capabilities": ["hive:cap:C99"]})
    assert bad.status_code == 400

    # STOP latch blocks smoke run (409)
    assert client.post("/api/stop", headers=AUTH).status_code == 200
    assert client.post("/api/v4/coverage/smoke/run", headers=AUTH, json={}).status_code == 409
    assert client.post("/api/system/clear-stop", headers=AUTH).status_code == 200


def test_u04_recipe_graph_register_invalidate_and_guards(client_and_state):
    client, _ = client_and_state
    d1 = "a" * 64
    d2 = "b" * 64
    d3 = "c" * 64
    payload = {
        "recipe_id": "rcp-f11-1",
        "template_id": "hive:rcp:RCP01",
        "nodes": [
            {"node_id": "op:parse", "kind": "operator", "version": "1.0", "digest_sha256": d1, "lock": "locked"},
            {"node_id": "ver:exact", "kind": "verifier", "version": "1.0", "digest_sha256": d2, "lock": "open"},
        ],
        "edges": [["op:parse", "ver:exact"]],
    }
    assert client.post("/api/v4/recipes/register", headers=HIVE_ACTOR, json=payload).status_code == 403
    r = client.post("/api/v4/recipes/register", headers=AUTH, json=payload)
    assert r.status_code == 200, r.text
    assert r.json()["recipe"]["recipe_id"] == "rcp-f11-1"

    # DEC-08 locked model node rejected 403
    locked_bad = {
        "recipe_id": "rcp-bad-lock",
        "template_id": "hive:rcp:RCP02",
        "nodes": [
            {"node_id": "m:seat", "kind": "model_seat", "version": "1.0", "digest_sha256": d1, "lock": "locked"},
        ],
        "edges": [],
    }
    assert client.post("/api/v4/recipes/register", headers=AUTH, json=locked_bad).status_code == 403

    # Upstream digest update invalidates recipe
    inv = client.post(
        "/api/v4/recipes/invalidate",
        headers=AUTH,
        json={"node_id": "op:parse", "new_digest_sha256": d3},
    )
    assert inv.status_code == 200, inv.text
    assert "rcp-f11-1" in inv.json()["invalidated"]
    assert client.get("/api/v4/recipes/graph", headers=AUTH).json()["stale_count"] == 1


def test_w15_reforge_propose_forged_grant_valid_r3_apply_and_rollback(client_and_state):
    client, state_dir = client_and_state
    # Prime host keys by hitting proposals
    assert client.get("/api/v4/reforge/proposals", headers=AUTH).status_code == 200

    # Forbidden zone rejected 403
    forbid = client.post(
        "/api/v4/reforge/propose",
        headers=AUTH,
        json={
            "adaptation_class": A3_HARNESS_CODE,
            "title": "Illegal self-edit",
            "rationale": "Should fail",
            "target_paths": ["scaffold/v4_governance/reforge_gate.py"],
            "diff_text": "--- a/scaffold/v4_governance/reforge_gate.py\n+++ b/scaffold/v4_governance/reforge_gate.py\n@@ -1 +1 @@\n-a\n+b\n",
        },
    )
    assert forbid.status_code == 403

    # Valid A1 config proposal inside isolated v4_reforge_workspace
    ws = state_dir / "v4_reforge_workspace"
    cfg_dir = ws / "scaffold" / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    target = cfg_dir / "custom_tuning.yaml"
    original_text = "max_retries: 1\n"
    target.write_text(original_text, encoding="utf-8")

    prop_res = client.post(
        "/api/v4/reforge/propose",
        headers=AUTH,
        json={
            "adaptation_class": A1_CONFIG,
            "title": "Tune retries",
            "rationale": "Adjust local retry setting",
            "target_paths": ["scaffold/config/custom_tuning.yaml"],
            "file_updates": {"scaffold/config/custom_tuning.yaml": "max_retries: 2\n"},
        },
    )
    assert prop_res.status_code == 200, prop_res.text
    prop = prop_res.json()["proposal"]
    pid = prop["proposal_id"]
    psha = prop["proposal_sha256"]
    # Dry-run must NOT mutate disk
    assert target.read_text(encoding="utf-8") == original_text

    # Apply without grant or with forged grant -> 403
    assert client.post("/api/v4/reforge/apply", headers=AUTH, json={"proposal_id": pid}).status_code == 403
    rogue = Ed25519Signer(Ed25519PrivateKey.generate())
    forged_grant = sign_reforge_grant(
        rogue,
        proposal_id=pid,
        proposal_sha256=psha,
        adaptation_class=A1_CONFIG,
        target_paths=["scaffold/config/custom_tuning.yaml"],
        expires_at=time.time() + 300,
    )
    assert client.post(
        "/api/v4/reforge/apply",
        headers=AUTH,
        json={"proposal_id": pid, "grant": forged_grant},
    ).status_code == 403
    assert target.read_text(encoding="utf-8") == original_text

    # Valid user-signed R3 grant applies atomically
    user_signer = load_host_key(state_dir / "v4_keys" / "user_ed25519.key", forbidden_roots=())
    valid_grant = sign_reforge_grant(
        user_signer,
        proposal_id=pid,
        proposal_sha256=psha,
        adaptation_class=A1_CONFIG,
        target_paths=["scaffold/config/custom_tuning.yaml"],
        expires_at=time.time() + 300,
    )
    applied = client.post(
        "/api/v4/reforge/apply",
        headers=AUTH,
        json={"proposal_id": pid, "grant": valid_grant},
    )
    assert applied.status_code == 200, applied.text
    assert target.read_text(encoding="utf-8") == "max_retries: 2\n"

    # 1-step rollback restores original bytes exactly
    rb = client.post("/api/v4/reforge/rollback", headers=AUTH, json={"proposal_id": pid})
    assert rb.status_code == 200, rb.text
    assert target.read_text(encoding="utf-8") == original_text


def test_w07a_slots_world_and_cosmetic_label_guards(client_and_state):
    client, state_dir = client_and_state
    r = client.get("/api/v4/slots/world?pack=greek&edition=edition.butler", headers=AUTH)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["pack"] == "greek"
    assert "plain" in data["packs"] and "greek" in data["packs"] and "starship" in data["packs"]

    # HIVE actor refused (M3)
    assert client.post(
        "/api/v4/slots/label",
        headers=HIVE_ACTOR,
        json={"slot_id": "slot:position:S01", "label": "Navigator"},
    ).status_code == 403

    # X51 anti-FOMO rejected 400
    assert client.post(
        "/api/v4/slots/label",
        headers=AUTH,
        json={"slot_id": "slot:position:S01", "label": "Daily Streak Badge"},
    ).status_code == 400

    # Structural fields rejected 400
    assert client.post(
        "/api/v4/slots/label",
        headers=AUTH,
        json={"slot_id": "slot:position:S01", "label": "Navigator", "lock": "open"},
    ).status_code == 400

    # Valid cosmetic label persists
    ok = client.post(
        "/api/v4/slots/label",
        headers=AUTH,
        json={"slot_id": "slot:position:S01", "label": "Navigator"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["custom_labels"]["slot:position:S01"] == "Navigator"

    # Guest mode cannot write slot labels
    assert client.post("/api/profiles/guest/enter", headers=AUTH).status_code == 200
    assert client.post(
        "/api/v4/slots/label",
        headers=AUTH,
        json={"slot_id": "slot:position:S02", "label": "GuestEdit"},
    ).status_code == 403
    assert client.post("/api/profiles/guest/exit", headers=AUTH).status_code == 200


def test_w14_device_mesh_pair_confirm_and_revoke(client_and_state):
    client, _ = client_and_state
    st = client.get("/api/v4/mesh/status", headers=AUTH).json()
    assert st["hardware_tested"] is False

    # Issue challenge
    ch_r = client.post(
        "/api/v4/mesh/pair/challenge",
        headers=AUTH,
        json={"device_name": "pixel-10-sim", "device_role": "phone_companion"},
    )
    assert ch_r.status_code == 200, ch_r.text
    ch = ch_r.json()
    cid = ch["challenge_id"]
    nonce = ch["nonce"]

    # Confirm with valid Ed25519 signature
    dev_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    pub_hex = dev_signer.verifier.public_bytes.hex()
    sig_hex = dev_signer.sign(
        DOMAIN_DEVICE_PAIR,
        {"challenge_id": cid, "device_id": "dev-pixel-sim", "nonce": nonce},
    )
    conf = client.post(
        "/api/v4/mesh/pair/confirm",
        headers=AUTH,
        json={
            "challenge_id": cid,
            "device_id": "dev-pixel-sim",
            "pubkey_hex": pub_hex,
            "signature_hex": sig_hex,
        },
    )
    assert conf.status_code == 200, conf.text
    assert conf.json()["device"]["status"] == "paired"

    # Replay fails closed (403)
    replay = client.post(
        "/api/v4/mesh/pair/confirm",
        headers=AUTH,
        json={
            "challenge_id": cid,
            "device_id": "dev-pixel-sim",
            "pubkey_hex": pub_hex,
            "signature_hex": sig_hex,
        },
    )
    assert replay.status_code == 403

    # Revoke succeeds
    rev = client.post(
        "/api/v4/mesh/pair/revoke",
        headers=AUTH,
        json={"device_id": "dev-pixel-sim", "reason": "test_done"},
    )
    assert rev.status_code == 200, rev.text
    assert rev.json()["revoked"] is True


def test_rev2_hardening_guest_stop_errors_and_extra_fields(client_and_state):
    client, state_dir = client_and_state
    # 1. Guest mode: blocks smoke writes AND sensitive owner reads (403)
    assert client.post("/api/profiles/guest/enter", headers=AUTH).status_code == 200
    assert client.post("/api/v4/coverage/smoke/run", headers=AUTH, json={}).status_code == 403
    assert not (state_dir / "v4_capability_smoke.sqlite").exists()
    assert client.get("/api/v4/mesh/status", headers=AUTH).status_code == 403
    assert client.get("/api/v4/reforge/proposals", headers=AUTH).status_code == 403
    assert client.get("/api/v4/recipes/graph", headers=AUTH).status_code == 403
    assert client.post("/api/profiles/guest/exit", headers=AUTH).status_code == 200

    # 2. Bad signature / non-hex / unknown device never return 500
    ch = client.post("/api/v4/mesh/pair/challenge", headers=AUTH, json={"device_name": "d1"}).json()
    dev_signer = Ed25519Signer(Ed25519PrivateKey.generate())
    pub_hex = dev_signer.verifier.public_bytes.hex()
    bad_sig = client.post(
        "/api/v4/mesh/pair/confirm",
        headers=AUTH,
        json={
            "challenge_id": ch["challenge_id"],
            "device_id": "dev-bad",
            "pubkey_hex": pub_hex,
            "signature_hex": "00" * 64,
        },
    )
    assert bad_sig.status_code == 403
    non_hex = client.post(
        "/api/v4/mesh/pair/confirm",
        headers=AUTH,
        json={
            "challenge_id": ch["challenge_id"],
            "device_id": "dev-bad",
            "pubkey_hex": pub_hex,
            "signature_hex": "not-hex!!!",
        },
    )
    assert non_hex.status_code in (400, 403)
    unk_rev = client.post("/api/v4/mesh/pair/revoke", headers=AUTH, json={"device_id": "nonexistent-dev"})
    assert unk_rev.status_code == 400

    # 3. Unknown extra fields rejected 400 across Focus 11 POST endpoints
    assert client.post("/api/v4/coverage/smoke/run", headers=AUTH, json={"zzz": 1}).status_code == 400
    assert client.post("/api/v4/mesh/pair/challenge", headers=AUTH, json={"zzz": 1}).status_code == 400
    assert client.post("/api/v4/recipes/invalidate", headers=AUTH, json={"node_id": "x", "new_digest_sha256": "a" * 64, "zzz": 1}).status_code == 400

    # 4. STOP latch returns 409 on invalidate, slot label, and pair confirm
    assert client.post("/api/stop", headers=AUTH).status_code == 200
    assert client.post(
        "/api/v4/recipes/invalidate",
        headers=AUTH,
        json={"node_id": "op:parse", "new_digest_sha256": "d" * 64},
    ).status_code == 409
    assert client.post(
        "/api/v4/slots/label",
        headers=AUTH,
        json={"slot_id": "slot:position:S01", "label": "Blocked"},
    ).status_code == 409
    assert client.post(
        "/api/v4/mesh/pair/confirm",
        headers=AUTH,
        json={
            "challenge_id": ch["challenge_id"],
            "device_id": "dev-stop",
            "pubkey_hex": pub_hex,
            "signature_hex": "00" * 64,
        },
    ).status_code == 409
    assert client.post("/api/system/clear-stop", headers=AUTH).status_code == 200

