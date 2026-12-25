"""Offline unit tests for opt-in OD14 LAN & mDNS mesh gate."""
from __future__ import annotations

import hashlib

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scaffold.v4_governance.trust_ladder import BadSignatureError, Ed25519Signer
from scaffold.v4_runtime.device_mesh import (
    DOMAIN_DEVICE_PAIR,
    DOMAIN_REMOTE_REQUEST,
    DeviceMeshStore,
    DeviceRevokedError,
    StopLatchedError,
)
from scaffold.v4_runtime.mesh_lan_gate import (
    MODEL_SERVER_PORTS,
    MeshLanConfig,
    authorize_lan_mesh_request,
    build_mdns_txt_record,
    load_mesh_lan_config,
    policy_snapshot,
    validate_mesh_bind_host,
)


def _pair(store: DeviceMeshStore, device_id: str, now_ts: float = 1_700_000_000.0):
    signer = Ed25519Signer(Ed25519PrivateKey.generate())
    pub_hex = signer.verifier.public_bytes.hex()
    ch = store.issue_pairing_challenge(f"dev-{device_id}", device_role="worker_node", ttl_s=120.0, now_ts=now_ts)
    sig = signer.sign(DOMAIN_DEVICE_PAIR, {"challenge_id": ch["challenge_id"], "device_id": device_id, "nonce": ch["nonce"]})
    store.confirm_pairing(ch["challenge_id"], device_id, pub_hex, sig, now_ts=now_ts + 1.0)
    return signer, pub_hex


def _sign_req(signer: Ed25519Signer, device_id: str, method: str, path: str, body: bytes, nonce: str, ts: float) -> str:
    return signer.sign(
        DOMAIN_REMOTE_REQUEST,
        {
            "device_id": device_id,
            "method": method,
            "path": path,
            "body_sha256": hashlib.sha256(body).hexdigest(),
            "nonce": nonce,
            "ts": ts,
        },
    )


def _pair_keys_only():
    s = Ed25519Signer(Ed25519PrivateKey.generate())
    return s, s.verifier.public_bytes.hex()


def test_defaults_and_ipv6_loopback():
    cfg = load_mesh_lan_config({})
    assert cfg.lan_enabled is False
    assert cfg.mdns_enabled is False
    assert cfg.bind_host == "127.0.0.1"
    assert cfg.port == 8765
    assert validate_mesh_bind_host("::1", lan_enabled=False) == "::1"
    assert validate_mesh_bind_host("::1", lan_enabled=True) == "::1"
    assert validate_mesh_bind_host("127.0.0.1", lan_enabled=False) == "127.0.0.1"
    assert validate_mesh_bind_host("localhost", lan_enabled=False) == "localhost"
    snap = policy_snapshot(cfg)
    assert snap["wildcard_bind_allowed"] is False
    assert snap["requires_ed25519_pairing"] is True
    assert snap["hardware_tested"] is False
    assert set(snap["blocked_model_ports"]) == MODEL_SERVER_PORTS


@pytest.mark.parametrize("bad_host", [
    "0.0.0.0", "::", "::ffff:0.0.0.0", "::ffff:8.8.8.8", "8.8.8.8", "1.1.1.1",
    "224.0.0.1", "169.254.1.2", "240.0.0.1", "255.255.255.255", "example.com", "", "127.0.0.1\n",
])
def test_wildcard_public_and_bad_hosts_always_refused(bad_host):
    with pytest.raises(PermissionError):
        validate_mesh_bind_host(bad_host, lan_enabled=False)
    with pytest.raises(PermissionError):
        validate_mesh_bind_host(bad_host, lan_enabled=True)


@pytest.mark.parametrize("lan_host", ["192.168.1.20", "10.0.0.5", "172.16.4.9", "100.64.10.2", "fd00::1"])
def test_private_lan_hosts_require_explicit_opt_in(lan_host):
    with pytest.raises(PermissionError):
        validate_mesh_bind_host(lan_host, lan_enabled=False)
    assert validate_mesh_bind_host(lan_host, lan_enabled=True) == lan_host


def test_mdns_requires_lan_and_non_loopback_and_leaks_no_hardware_metadata():
    _, pub_hex = _pair_keys_only()
    with pytest.raises(PermissionError):
        load_mesh_lan_config({"HIVE_MESH_MDNS_ENABLED": "1"})
    with pytest.raises(PermissionError):
        load_mesh_lan_config({"HIVE_MESH_LAN_ENABLED": "1", "HIVE_MESH_MDNS_ENABLED": "1", "HIVE_MESH_BIND_HOST": "127.0.0.1"})
    with pytest.raises(PermissionError):
        build_mdns_txt_record(config=MeshLanConfig(lan_enabled=False, mdns_enabled=True), coordinator_pubkey_hex=pub_hex)
    with pytest.raises(PermissionError):
        build_mdns_txt_record(config=MeshLanConfig(lan_enabled=True, mdns_enabled=True, bind_host="::1"), coordinator_pubkey_hex=pub_hex)
    cfg = load_mesh_lan_config({"HIVE_MESH_LAN_ENABLED": "1", "HIVE_MESH_MDNS_ENABLED": "1", "HIVE_MESH_BIND_HOST": "192.168.1.20", "HIVE_MESH_PORT": "9123"})
    txt = build_mdns_txt_record(config=cfg, coordinator_pubkey_hex=pub_hex)
    assert set(txt.keys()) == {"proto", "port", "auth", "mesh_fp"}
    assert txt["proto"] == "hive-v4"
    assert txt["port"] == "9123"
    assert txt["auth"] == "ed25519-pair-required"
    assert len(txt["mesh_fp"]) == 16
    joined = " ".join(txt.values()).lower()
    for leak in ("hostname", "rtx", "vram", "ram", "nvidia", "windows", "ollama", "qwen", "llama"):
        assert leak not in joined


@pytest.mark.parametrize("model_port", sorted(MODEL_SERVER_PORTS))
def test_model_ports_blocked_in_config_and_requests(tmp_path, model_port):
    with pytest.raises(PermissionError):
        load_mesh_lan_config({"HIVE_MESH_PORT": str(model_port)})
    store = DeviceMeshStore(tmp_path / "mesh.sqlite")
    signer, _ = _pair(store, "node-a", now_ts=1000.0)
    body = b"{}"
    sig = _sign_req(signer, "node-a", "POST", "/api/v4/mesh/report", body, "n1", 1002.0)
    with pytest.raises(PermissionError):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=True), peer_ip="192.168.1.50",
            target_port=model_port, method="POST", path="/api/v4/mesh/report", body_bytes=body,
            device_id="node-a", nonce="n1", ts=1002.0, signature_hex=sig, now_ts=1002.0,
        )


def test_authorize_lan_mesh_request_policy_ipv6_port_match_and_crypto(tmp_path):
    store = DeviceMeshStore(tmp_path / "mesh.sqlite")
    signer, _ = _pair(store, "node-1", now_ts=1000.0)
    body = b'{"ok":true}'

    # Disabled LAN rejects non-loopback peer even with valid signature.
    sig0 = _sign_req(signer, "node-1", "POST", "/api/v4/mesh/report", body, "nonce-0", 1005.0)
    with pytest.raises(PermissionError):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=False), peer_ip="192.168.1.50",
            target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
            device_id="node-1", nonce="nonce-0", ts=1005.0, signature_hex=sig0, now_ts=1005.0,
        )

    # Mismatched target_port refused even if not a model port.
    with pytest.raises(PermissionError, match="does not match"):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=True, port=9123), peer_ip="127.0.0.1",
            target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
            device_id="node-1", nonce="nonce-port", ts=1005.0, signature_hex=sig0, now_ts=1005.0,
        )

    # IPv4 and IPv6 loopback (::1) work with LAN disabled; untrusted Tailscale headers are ignored.
    res_loop = authorize_lan_mesh_request(
        store, config=MeshLanConfig(lan_enabled=False), peer_ip="::1",
        target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
        device_id="node-1", nonce="nonce-loop6", ts=1006.0,
        signature_hex=_sign_req(signer, "node-1", "POST", "/api/v4/mesh/report", body, "nonce-loop6", 1006.0),
        headers={"Tailscale-User-Login": "spoofed@example.com"},
        now_ts=1006.0,
    )
    assert res_loop["authenticated"] is True
    assert res_loop["peer_ip"] == "::1"
    assert "Tailscale-User-Login" in res_loop["untrusted_identity_headers_ignored"]
    assert res_loop["tailscale_headers_trusted"] is False

    # Opt-in LAN accepts private peer with valid Ed25519 signature.
    res_lan = authorize_lan_mesh_request(
        store, config=MeshLanConfig(lan_enabled=True, bind_host="192.168.1.10"), peer_ip="192.168.1.50",
        target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
        device_id="node-1", nonce="nonce-lan", ts=1007.0,
        signature_hex=_sign_req(signer, "node-1", "POST", "/api/v4/mesh/report", body, "nonce-lan", 1007.0),
        now_ts=1007.0,
    )
    assert res_lan["authenticated"] is True and res_lan["peer_ip"] == "192.168.1.50"

    # Bad signature, public peer IP, STOP latch, path traversal, and revoked device all refused.
    with pytest.raises(BadSignatureError):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=True), peer_ip="192.168.1.50",
            target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
            device_id="node-1", nonce="nonce-bad", ts=1008.0, signature_hex="00" * 64,
            headers={"Tailscale-User-Login": "owner@example.com"}, now_ts=1008.0,
        )
    with pytest.raises(PermissionError):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=True), peer_ip="8.8.8.8",
            target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
            device_id="node-1", nonce="nonce-pub", ts=1009.0,
            signature_hex=_sign_req(signer, "node-1", "POST", "/api/v4/mesh/report", body, "nonce-pub", 1009.0),
            now_ts=1009.0,
        )
    with pytest.raises(StopLatchedError):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=True), peer_ip="127.0.0.1",
            target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
            device_id="node-1", nonce="nonce-stop", ts=1009.0, signature_hex=sig0,
            now_ts=1009.0, stop_latched=True,
        )
    with pytest.raises(PermissionError, match="traversal"):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=True), peer_ip="127.0.0.1",
            target_port=8765, method="POST", path="/api/v4/../v1/models", body_bytes=body,
            device_id="node-1", nonce="nonce-trav", ts=1009.0,
            signature_hex=_sign_req(signer, "node-1", "POST", "/api/v4/../v1/models", body, "nonce-trav", 1009.0),
            now_ts=1009.0,
        )
    store.revoke_device("node-1", now_ts=1010.0)
    with pytest.raises(DeviceRevokedError):
        authorize_lan_mesh_request(
            store, config=MeshLanConfig(lan_enabled=True), peer_ip="127.0.0.1",
            target_port=8765, method="POST", path="/api/v4/mesh/report", body_bytes=body,
            device_id="node-1", nonce="nonce-rev", ts=1011.0,
            signature_hex=_sign_req(signer, "node-1", "POST", "/api/v4/mesh/report", body, "nonce-rev", 1011.0),
            now_ts=1011.0,
        )


def test_load_mesh_lan_config_and_dataclass_reject_bad_types():
    with pytest.raises(ValueError):
        MeshLanConfig(lan_enabled="0")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        MeshLanConfig(mdns_enabled="1")  # type: ignore[arg-type]
    with pytest.raises(PermissionError):
        MeshLanConfig(True, "0.0.0.0", True)
    with pytest.raises(PermissionError):
        MeshLanConfig(False, "192.168.1.10", False)
    with pytest.raises(ValueError):
        load_mesh_lan_config({"HIVE_MESH_LAN_ENABLED": "maybe"})
    with pytest.raises(ValueError):
        load_mesh_lan_config({"HIVE_MESH_PORT": "80"})
    with pytest.raises(ValueError):
        load_mesh_lan_config({"HIVE_MESH_PORT": "not-a-port"})
