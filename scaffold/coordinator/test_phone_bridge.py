"""Tests for Single-Genie paired phone bridge (`/api/v4/phone/*` + OD14 LAN policy + Java round-trip)."""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import unittest
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app, validate_coordinator_bind_host
from scaffold.v4_governance.trust_ladder import Ed25519Signer
from scaffold.v4_runtime.device_mesh import DOMAIN_DEVICE_PAIR, DOMAIN_REMOTE_REQUEST

REPO_ROOT = Path(__file__).resolve().parents[2]
USER_TOKEN = "phone-test-user-tok"
HIVE_TOKEN = "phone-test-hive-tok"
USER_HDR = {"X-HG-Token": USER_TOKEN}
HIVE_HDR = {"X-HG-Token": HIVE_TOKEN}
JDK_BIN = Path("D:/Tools/android-dance/jdk-17.0.20.1+1/bin")


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(tmp_path / "coord_phone", token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return TestClient(app, client=("127.0.0.1", 50123))


def _new_device_key() -> tuple[Ed25519Signer, str]:
    priv = Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    return Ed25519Signer(priv), pub_hex


def _sign_headers(signer: Ed25519Signer, device_id: str, method: str, path: str, body_bytes: bytes, *, nonce: str, ts: int | float | None = None) -> dict[str, str]:
    ts_val = float(int(time.time()) if ts is None else ts)
    body_sha = hashlib.sha256(body_bytes).hexdigest()
    sig_hex = signer.sign(DOMAIN_REMOTE_REQUEST, {
        "body_sha256": body_sha,
        "device_id": device_id,
        "method": method,
        "nonce": nonce,
        "path": path,
        "ts": ts_val,
    })
    return {
        "X-HG-Device-Id": device_id,
        "X-HG-Device-Nonce": nonce,
        "X-HG-Device-Ts": str(ts_val),
        "X-HG-Device-Sig": sig_hex,
        "X-HG-Body-Sha256": body_sha,
        "Content-Type": "application/json",
    }


def _pair_device(client: TestClient, signer: Ed25519Signer, pub_hex: str, device_id: str = "dev-phone-1") -> dict:
    start = client.post("/api/v4/phone/pair/start", headers=USER_HDR, json={"device_name": "Test Phone"})
    assert start.status_code == 200, start.text
    bundle = start.json()
    sig = signer.sign(DOMAIN_DEVICE_PAIR, {
        "challenge_id": bundle["challenge_id"],
        "device_id": device_id,
        "nonce": bundle["nonce"],
    })
    comp = client.post("/api/v4/phone/pair/complete", json={
        "challenge_id": bundle["challenge_id"],
        "device_id": device_id,
        "pubkey_hex": pub_hex,
        "signature_hex": sig,
        "pairing_secret": bundle["pairing_secret"],
    })
    assert comp.status_code == 200, comp.text
    assert comp.json()["hardware_tested"] is False
    return bundle


def test_pairing_auth_and_replay_guards(tmp_path: Path):
    client = _make_client(tmp_path)
    # HIVE cannot start pairing (M3)
    assert client.post("/api/v4/phone/pair/start", headers=HIVE_HDR, json={}).status_code == 403
    assert client.post("/api/v4/phone/pair/start", json={}).status_code == 401

    signer, pub_hex = _new_device_key()
    bundle = client.post("/api/v4/phone/pair/start", headers=USER_HDR, json={}).json()
    sig = signer.sign(DOMAIN_DEVICE_PAIR, {
        "challenge_id": bundle["challenge_id"],
        "device_id": "phone-a",
        "nonce": bundle["nonce"],
    })
    # Bad secret rejected
    bad = client.post("/api/v4/phone/pair/complete", json={
        "challenge_id": bundle["challenge_id"],
        "device_id": "phone-a",
        "pubkey_hex": pub_hex,
        "signature_hex": sig,
        "pairing_secret": "wrong-secret",
    })
    assert bad.status_code == 403
    # Good completion succeeds
    ok = client.post("/api/v4/phone/pair/complete", json={
        "challenge_id": bundle["challenge_id"],
        "device_id": "phone-a",
        "pubkey_hex": pub_hex,
        "signature_hex": sig,
        "pairing_secret": bundle["pairing_secret"],
    })
    assert ok.status_code == 200
    # Replay of consumed challenge/secret rejected
    replay = client.post("/api/v4/phone/pair/complete", json={
        "challenge_id": bundle["challenge_id"],
        "device_id": "phone-b",
        "pubkey_hex": pub_hex,
        "signature_hex": sig,
        "pairing_secret": bundle["pairing_secret"],
    })
    assert replay.status_code == 403


def test_signed_requests_single_genie_queue_idempotency_and_revocation(tmp_path: Path):
    client = _make_client(tmp_path)
    signer, pub_hex = _new_device_key()
    _pair_device(client, signer, pub_hex, "phone-1")

    # Tampered body digest rejected
    body1 = json.dumps({"text": "Inspect photo", "idempotency_key": "k1"}).encode("utf-8")
    hdrs_bad = _sign_headers(signer, "phone-1", "POST", "/api/v4/phone/command", b'{"text":"tampered"}', nonce="n-bad-1")
    assert client.post("/api/v4/phone/command", content=body1, headers=hdrs_bad).status_code == 401

    # Tailscale header cannot bypass signature auth
    assert client.get("/api/v4/phone/state", headers={"Tailscale-User-Login": "attacker@example.com"}).status_code == 401

    # First command occupies the single Genie slot
    hdrs1 = _sign_headers(signer, "phone-1", "POST", "/api/v4/phone/command", body1, nonce="n-cmd-1")
    r1 = client.post("/api/v4/phone/command", content=body1, headers=hdrs1)
    assert r1.status_code == 200, r1.text
    j1 = r1.json()
    assert j1["single_body"] is True
    assert j1["disposition"] == "active"
    assert j1["active_form"] == "tool-lens"
    assert j1["queue_depth"] == 0
    task1 = j1["task"]

    # Nonce replay refused
    assert client.post("/api/v4/phone/command", content=body1, headers=hdrs1).status_code == 401

    # Idempotency replay returns duplicate, zero extra queued task
    hdrs1b = _sign_headers(signer, "phone-1", "POST", "/api/v4/phone/command", body1, nonce="n-cmd-1b")
    r1b = client.post("/api/v4/phone/command", content=body1, headers=hdrs1b)
    assert r1b.status_code == 200
    assert r1b.json()["disposition"] == "duplicate"
    assert r1b.json()["queue_depth"] == 0

    # Second command queues on PC (never overloads single Genie)
    body2 = json.dumps({"text": "Delete old draft files", "idempotency_key": "k2"}).encode("utf-8")
    hdrs2 = _sign_headers(signer, "phone-1", "POST", "/api/v4/phone/command", body2, nonce="n-cmd-2")
    r2 = client.post("/api/v4/phone/command", content=body2, headers=hdrs2)
    assert r2.status_code == 200
    assert r2.json()["disposition"] == "queued"
    assert r2.json()["queue_depth"] == 1
    assert r2.json()["active_task"]["task_id"] == task1["task_id"]

    # Stale revision rejected with 409
    stale_body = json.dumps({"task_id": task1["task_id"], "decision": "complete", "revision": 99}).encode("utf-8")
    stale_hdrs = _sign_headers(signer, "phone-1", "POST", "/api/v4/phone/approve", stale_body, nonce="n-stale")
    assert client.post("/api/v4/phone/approve", content=stale_body, headers=stale_hdrs).status_code == 409

    # Completing task1 promotes queued task2 (waiting_approval -> tool-orb)
    done_body = json.dumps({"task_id": task1["task_id"], "decision": "complete", "revision": 1}).encode("utf-8")
    done_hdrs = _sign_headers(signer, "phone-1", "POST", "/api/v4/phone/approve", done_body, nonce="n-done")
    rd = client.post("/api/v4/phone/approve", content=done_body, headers=done_hdrs)
    assert rd.status_code == 200
    assert rd.json()["active_task"]["idempotency_key"] == "k2"
    assert rd.json()["active_form"] == "tool-orb"
    assert rd.json()["queue_depth"] == 0
    assert len(rd.json()["checkpoint"]["result_digest"]) == 64

    # Stale timestamp refused
    hdrs_old = _sign_headers(signer, "phone-1", "GET", "/api/v4/phone/state", b"", nonce="n-old", ts=int(time.time()) - 300)
    assert client.get("/api/v4/phone/state", headers=hdrs_old).status_code == 401

    # Revoking device blocks immediately with 403
    rev = client.post("/api/v4/mesh/pair/revoke", headers=USER_HDR, json={"device_id": "phone-1", "reason": "test_revoke"})
    assert rev.status_code == 200
    hdrs_rev = _sign_headers(signer, "phone-1", "GET", "/api/v4/phone/state", b"", nonce="n-after-rev")
    assert client.get("/api/v4/phone/state", headers=hdrs_rev).status_code == 403


def test_od14_lan_policy_guards():
    assert validate_coordinator_bind_host("127.0.0.1", allow_lan=False) == "127.0.0.1"
    for host, flag in (("192.168.1.10", False), ("0.0.0.0", True), ("::", True), ("8.8.8.8", True)):
        try:
            validate_coordinator_bind_host(host, allow_lan=flag)
            raise AssertionError(f"Should have refused {host} allow_lan={flag}")
        except PermissionError:
            pass
    assert validate_coordinator_bind_host("192.168.1.10", allow_lan=True) == "192.168.1.10"
    assert validate_coordinator_bind_host("100.80.1.2", allow_lan=True) == "100.80.1.2"


def test_pair_complete_rejects_public_ip_even_when_lan_enabled(tmp_path: Path):
    prev = os.environ.get("HIVE_MESH_LAN_ENABLED")
    os.environ["HIVE_MESH_LAN_ENABLED"] = "1"
    try:
        app = create_app(tmp_path / "coord_lan", token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
        pc_client = TestClient(app, client=("127.0.0.1", 50123))
        pub_client = TestClient(app, client=("8.8.8.8", 50124))
        bundle = pc_client.post("/api/v4/phone/pair/start", headers=USER_HDR, json={}).json()
        signer, pub_hex = _new_device_key()
        sig = signer.sign(DOMAIN_DEVICE_PAIR, {
            "challenge_id": bundle["challenge_id"],
            "device_id": "phone-pub",
            "nonce": bundle["nonce"],
        })
        res = pub_client.post("/api/v4/phone/pair/complete", json={
            "challenge_id": bundle["challenge_id"],
            "device_id": "phone-pub",
            "pubkey_hex": pub_hex,
            "signature_hex": sig,
            "pairing_secret": bundle["pairing_secret"],
        })
        assert res.status_code == 403, f"expected 403 for 8.8.8.8, got {res.status_code}: {res.text}"
    finally:
        if prev is None:
            os.environ.pop("HIVE_MESH_LAN_ENABLED", None)
        else:
            os.environ["HIVE_MESH_LAN_ENABLED"] = prev


def test_cross_language_java_companion_roundtrip(tmp_path: Path):
    """Real TCP loopback Coordinator <-> compiled Java Ed25519Mini/CoordinatorBridge/HandoffClient."""
    classes_dir = tmp_path / "java_classes"
    classes_dir.mkdir()
    srcs = [
        REPO_ROOT / "scaffold/android/HandoffClient.java",
        REPO_ROOT / "scaffold/android-companion/src/dev/hexgenie/companion/Ed25519Mini.java",
        REPO_ROOT / "scaffold/android-companion/src/dev/hexgenie/companion/CoordinatorBridge.java",
        REPO_ROOT / "scaffold/android-companion/test/CompanionBridgeTest.java",
    ]
    comp = subprocess.run(
        [str(JDK_BIN / "javac.exe"), "-encoding", "UTF-8", "-proc:none", "-source", "8", "-target", "8", "-d", str(classes_dir), *[str(s) for s in srcs]],
        capture_output=True, text=True, timeout=60,
    )
    assert comp.returncode == 0, comp.stderr

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    app = create_app(
        tmp_path / "live_coord",
        token=USER_TOKEN,
        hive_token=HIVE_TOKEN,
        allowed_origins={base_url},
        use_dbos=False,
        ready_info={"port": port, "baseUrl": base_url},
    )
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    srv = uvicorn.Server(cfg)
    t = threading.Thread(target=srv.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    try:
        import urllib.request
        for _ in range(40):
            try:
                urllib.request.urlopen(f"{base_url}/api/health", timeout=0.5)
                break
            except Exception:
                time.sleep(0.1)
        req = urllib.request.Request(
            f"{base_url}/api/v4/phone/pair/start",
            data=b'{"device_name":"Java Live Test"}',
            headers={"X-HG-Token": USER_TOKEN, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            bundle = json.loads(resp.read().decode("utf-8"))

        run = subprocess.run(
            [str(JDK_BIN / "java.exe"), "-cp", str(classes_dir), "dev.hexgenie.companion.CompanionBridgeTest",
             "--live", base_url, bundle["challenge_id"], bundle["nonce"], bundle["pairing_secret"]],
            capture_output=True, text=True, timeout=30,
        )
        assert run.returncode == 0, f"stdout={run.stdout}\nstderr={run.stderr}"
        assert "LIVE_OK java-test-phone" in run.stdout
    finally:
        srv.should_exit = True
        t.join(timeout=5)
