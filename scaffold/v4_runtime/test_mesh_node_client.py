"""Tests for hardened outbound-only MeshNodeClient and full Wave 3 Coordinator lifecycle."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.v4_runtime import mesh_node_client as mnc
from scaffold.v4_runtime.mesh_lan_gate import MODEL_SERVER_PORTS


@pytest.mark.parametrize("bad_url", [
    "",
    "ftp://127.0.0.1:8765",
    "http://user:pass@127.0.0.1:8765",
    "http://127.0.0.1:8765?x=1",
    "http://127.0.0.1:8765#frag",
    "http://127.0.0.1:8765/api",
    "http://0.0.0.0:8765",
    "http://[::]:8765",
    "http://8.8.8.8:8765",
    "http://192.168.1.20:8765",
    "http://127.0.0.1:8765\n",
])
def test_validate_coordinator_url_rejects_unsafe_targets(bad_url):
    with pytest.raises((ValueError, PermissionError)):
        mnc.validate_coordinator_url(bad_url, allow_private_lan=False)


@pytest.mark.parametrize("port", sorted(MODEL_SERVER_PORTS))
def test_validate_coordinator_url_blocks_model_server_ports(port):
    with pytest.raises(PermissionError):
        mnc.validate_coordinator_url(f"http://127.0.0.1:{port}", allow_private_lan=True)


def test_validate_coordinator_url_allows_loopback_and_opt_in_private_lan():
    assert mnc.validate_coordinator_url("http://127.0.0.1:8765") == "http://127.0.0.1:8765"
    assert mnc.validate_coordinator_url("http://[::1]:8765") == "http://[::1]:8765"
    assert mnc.validate_coordinator_url("https://192.168.1.20:9123", allow_private_lan=True) == "https://192.168.1.20:9123"
    with pytest.raises(PermissionError):
        mnc.validate_coordinator_url("http://8.8.8.8:9123", allow_private_lan=True)


def test_key_custody_persistence_corruption_and_symlink_refusal(tmp_path, monkeypatch):
    key_path = tmp_path / "keys" / "node.key"
    _, pub1 = mnc.load_or_create_device_key(key_path)
    _, pub2 = mnc.load_or_create_device_key(key_path)
    assert pub1 == pub2
    assert len(key_path.read_bytes()) == 32

    bad_key = tmp_path / "bad.key"
    bad_key.write_bytes(b"short")
    with pytest.raises(ValueError, match="32 bytes"):
        mnc.load_or_create_device_key(bad_key)

    sym_key = tmp_path / "sym.key"
    monkeypatch.setattr(mnc, "_reject_links", lambda _p: (_ for _ in ()).throw(ValueError("symlink refused")))
    with pytest.raises(ValueError, match="symlink"):
        mnc.load_or_create_device_key(sym_key)


def test_end_to_end_mesh_node_client_lifecycle_offload_and_companion_preview(tmp_path: Path):
    state_dir = tmp_path / "state"
    token = "wave3-owner-session-token"
    app = create_app(state_dir, token=token, use_dbos=False)
    tc = TestClient(app)
    auth = {"X-HG-Token": token}
    hive_hdr = {"X-HG-Token": app.state.hive_token}

    def _transport(method: str, path: str, headers: dict[str, str], body: dict | None):
        r = tc.request(method, path, headers=headers, json=body)
        return r.status_code, r.json()

    ch_res = tc.post(
        "/api/v4/mesh/pair/challenge",
        headers=auth,
        json={"device_name": "render-box", "device_role": "worker_node"},
    )
    assert ch_res.status_code == 200
    ch = ch_res.json()

    node = mnc.MeshNodeClient(
        "http://127.0.0.1:8765",
        token=token,
        device_id="node-render-1",
        key_path=tmp_path / "node.key",
        transport=_transport,
    )
    st_pair, pair_data = node.pair_with_challenge(ch["challenge_id"], ch["nonce"])
    assert st_pair == 200 and pair_data["device"]["status"] == "paired"

    # Submit fresh presence report with bandwidth & RTT for offload advisor.
    cyc = node.run_cycle(
        report={
            "device_role": "worker_node",
            "vram_gb": 24.0,
            "ram_gb": 64.0,
            "cpu_cores": 16,
            "disk_free_gb": 500.0,
            "has_screen": False,
            "is_mobile": False,
            "is_wearable": False,
            "bandwidth_bps": 1e9,
            "rtt_s": 0.002,
        }
    )
    assert cyc["ok"] is True

    st_reg, reg_data = node.register_worker("wrk-render-1", ["render", "gpu"])
    assert st_reg == 200 and reg_data["worker_id"] == "wrk-render-1"

    # Charter §5.1 (W4-1): P2 fast remote picks wrk-render-1; P0 and non-opted-in P1 stay local.
    adv_p2 = tc.post(
        "/api/v4/mesh/offload/advise",
        headers=auth,
        json={
            "data_class": "P2",
            "bytes_up": 1024,
            "bytes_down": 1024,
            "required_capability": "render",
            "queue_local_s": 0.5,
            "load_local_s": 1.0,
            "run_local_s": 5.0,
            "worker_estimates": {"wrk-render-1": {"setup_s": 0.05, "run_remote_s": 0.5}},
        },
    )
    assert adv_p2.status_code == 200, adv_p2.text
    assert adv_p2.json()["preferred_worker_id"] == "wrk-render-1"
    assert adv_p2.json()["hardware_tested"] is False

    adv_p0 = tc.post(
        "/api/v4/mesh/offload/advise",
        headers=auth,
        json={
            "data_class": "P0",
            "bytes_up": 1024,
            "bytes_down": 1024,
            "queue_local_s": 0.5,
            "load_local_s": 1.0,
            "run_local_s": 5.0,
            "worker_estimates": {"wrk-render-1": {"setup_s": 0.05, "run_remote_s": 0.5}},
        },
    )
    assert adv_p0.status_code == 200
    assert adv_p0.json()["preferred_worker_id"] is None
    assert adv_p0.json()["reason"] == "disallowed_data_class:p0"

    adv_p1_no = tc.post(
        "/api/v4/mesh/offload/advise",
        headers=auth,
        json={
            "data_class": "P1",
            "bytes_up": 1024,
            "bytes_down": 1024,
            "queue_local_s": 0.5,
            "load_local_s": 1.0,
            "run_local_s": 5.0,
            "worker_estimates": {"wrk-render-1": {"setup_s": 0.05, "run_remote_s": 0.5}},
        },
    )
    assert adv_p1_no.status_code == 200 and adv_p1_no.json()["preferred_worker_id"] is None
    adv_p1_yes = tc.post(
        "/api/v4/mesh/offload/advise",
        headers=auth,
        json={
            "data_class": "P1",
            "allow_p1_offload": True,
            "bytes_up": 1024,
            "bytes_down": 1024,
            "queue_local_s": 0.5,
            "load_local_s": 1.0,
            "run_local_s": 5.0,
            "worker_estimates": {"wrk-render-1": {"setup_s": 0.05, "run_remote_s": 0.5}},
        },
    )
    assert adv_p1_yes.status_code == 200 and adv_p1_yes.json()["preferred_worker_id"] == "wrk-render-1"
    assert tc.post("/api/v4/mesh/offload/advise", headers=hive_hdr, json={"data_class": "P2", "bytes_up": 0, "bytes_down": 0}).status_code == 403
    assert tc.post("/api/v4/mesh/offload/advise", headers=auth, json={"data_class": "P2", "bytes_up": 0, "bytes_down": 0, "extra": 1}).status_code == 400
    assert tc.post("/api/v4/mesh/offload/advise", headers=auth, content=b'{"data_class":"P2","bytes_up":1,"bytes_down":1,"run_local_s":1e400}').status_code == 400

    # Companion preview: watch normal, watch low-battery (<30%), phone, and HIVE/guest refusal.
    cw = tc.get("/api/v4/mesh/companion-preview?form=watch", headers=auth)
    assert cw.status_code == 200
    assert "no-store" in cw.headers.get("cache-control", "")
    assert cw.json()["visual_mode"] == "still" and cw.json()["still_profile"] == "code_driven_ui"
    assert cw.json()["actions"] == [{"id": "open_on_pc", "label": "Open on PC"}]
    assert cw.json()["hardware_tested"] is False

    clow = tc.get("/api/v4/mesh/companion-preview?form=watch&battery_pct=20", headers=auth)
    assert clow.status_code == 200 and clow.json()["still_profile"] == "minimal_glyph"
    cp = tc.get("/api/v4/mesh/companion-preview?form=phone", headers=auth)
    assert cp.status_code == 200 and cp.json()["visual_mode"] == "compact"
    assert tc.get("/api/v4/mesh/companion-preview?form=watch", headers=hive_hdr).status_code == 403
    assert tc.get("/api/v4/mesh/companion-preview?form=xr", headers=auth).status_code == 400

    # Dispatch -> heartbeat -> complete (forged token rejected 403; real HIVE worker token can complete with valid lease token).
    # Charter §5.1 (W4-1): P0 and untagged dispatches are refused with 403.
    assert tc.post(
        "/api/v4/mesh/jobs/dispatch",
        headers=auth,
        json={"job_id": "job-w3-p0", "payload_digest": "a" * 64, "required_capability": "render", "data_class": "P0"},
    ).status_code == 403
    assert tc.post(
        "/api/v4/mesh/jobs/dispatch",
        headers=auth,
        json={"job_id": "job-w3-untagged", "payload_digest": "a" * 64, "required_capability": "render"},
    ).status_code == 403
    dj = tc.post(
        "/api/v4/mesh/jobs/dispatch",
        headers=auth,
        json={"job_id": "job-w3-1", "payload_digest": "a" * 64, "required_capability": "render", "data_class": "P2", "lease_ttl_s": 30.0},
    )
    assert dj.status_code == 200
    lease_tok = dj.json()["lease_token"]

    assert node.heartbeat_job("job-w3-1", "wrk-render-1", "lt_wrong")[0] == 403
    hb_st, hb_data = node.heartbeat_job("job-w3-1", "wrk-render-1", lease_tok, extend_s=45.0)
    assert hb_st == 200 and hb_data["ok"] is True

    assert tc.post(
        "/api/v4/mesh/jobs/complete",
        headers=hive_hdr,
        json={"job_id": "job-w3-1", "worker_id": "wrk-render-1", "lease_token": "lt_forged", "result_digest": "b" * 64},
    ).status_code == 403
    comp = tc.post(
        "/api/v4/mesh/jobs/complete",
        headers=hive_hdr,
        json={"job_id": "job-w3-1", "worker_id": "wrk-render-1", "lease_token": lease_tok, "result_digest": "b" * 64},
    )
    assert comp.status_code == 200 and comp.json()["state"] == "completed"

    # Guest mode and STOP latch halt cleanly.
    tc.post("/api/profiles/guest/enter", headers=auth)
    assert tc.get("/api/v4/mesh/companion-preview", headers=auth).status_code == 403
    assert tc.post("/api/v4/mesh/offload/advise", headers=auth, json={"data_class": "P2", "bytes_up": 0, "bytes_down": 0}).status_code == 403
    tc.post("/api/profiles/guest/exit", headers=auth)

    tc.post("/api/stop", headers=auth)
    stop_res = node.run_cycle()
    assert stop_res["ok"] is False and stop_res["stopped"] is True
    assert node.heartbeat_job("job-w3-1", "wrk-render-1", lease_tok)[0] == 409
    assert node.complete_job("job-w3-1", "wrk-render-1", lease_tok, "c" * 64)[0] == 409
    tc.post("/api/system/clear-stop", headers=auth)

    # Revoking device causes auth_rejected on subsequent presence push.
    tc.post("/api/v4/mesh/pair/revoke", headers=auth, json={"device_id": "node-render-1"})
    rev_res = node.run_cycle()
    assert rev_res["ok"] is False and rev_res["auth_rejected"] is True

    # M5: revoked device's worker cannot be revived by omitting device_id.
    assert tc.post(
        "/api/v4/mesh/workers/register",
        headers=auth,
        json={"worker_id": "wrk-render-1", "capabilities": ["render"]},
    ).status_code == 403

    # M7: companion-preview redacts raw brain_device_id and exposes brain_scope only.
    assert "brain_device_id" not in cw.json()
    assert cw.json()["brain_scope"] in ("local", "paired", "none")

    # I4: lone surrogates in worker_estimates keys, required_capability, and extra fields return 400 (never 500).
    for raw_body in (
        b'{"data_class":"P2","bytes_up":0,"bytes_down":0,"worker_estimates":{"\\ud800":{"rtt_s":-1}}}',
        b'{"data_class":"P2","bytes_up":0,"bytes_down":0,"required_capability":"\\ud800"}',
        b'{"data_class":"P2","bytes_up":0,"bytes_down":0,"\\ud800":1}',
    ):
        r = tc.post(
            "/api/v4/mesh/offload/advise",
            headers={**auth, "Content-Type": "application/json"},
            content=raw_body,
        )
        assert r.status_code == 400, (raw_body, r.status_code, r.text)


def test_paired_worker_cannot_be_unbound_or_rebound(tmp_path: Path):
    state_dir = tmp_path / "state"
    token = "wave3-unbind-token"
    app = create_app(state_dir, token=token, use_dbos=False)
    tc = TestClient(app)
    auth = {"X-HG-Token": token}
    ch = tc.post("/api/v4/mesh/pair/challenge", headers=auth, json={"device_name": "w1", "device_role": "worker_node"}).json()
    node = mnc.MeshNodeClient(
        "http://127.0.0.1:8765",
        token=token,
        device_id="dev-w1",
        key_path=tmp_path / "w1.key",
        transport=lambda m, p, h, b: (lambda r: (r.status_code, r.json()))(tc.request(m, p, headers=h, json=b)),
    )
    assert node.pair_with_challenge(ch["challenge_id"], ch["nonce"])[0] == 200
    assert node.register_worker("wrk-bound-1", ["render"])[0] == 200
    assert tc.post(
        "/api/v4/mesh/workers/register",
        headers=auth,
        json={"worker_id": "wrk-bound-1", "capabilities": ["render"]},
    ).status_code == 403


def test_mesh_client_ignores_http_proxy_env(tmp_path: Path, monkeypatch):
    import json as _json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    proxy_hits: list[str] = []
    target_hits: list[str] = []

    class _ProxyHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            proxy_hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"spoofed": true}')

        def log_message(self, *_args):
            pass

    class _TargetHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            target_hits.append(self.headers.get("X-HG-Token", ""))
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(_json.dumps({"ok": True}).encode("utf-8"))

        def log_message(self, *_args):
            pass

    proxy_srv = ThreadingHTTPServer(("127.0.0.1", 0), _ProxyHandler)
    target_srv = ThreadingHTTPServer(("127.0.0.1", 0), _TargetHandler)
    t_proxy = threading.Thread(target=proxy_srv.serve_forever, daemon=True)
    t_target = threading.Thread(target=target_srv.serve_forever, daemon=True)
    t_proxy.start()
    t_target.start()
    try:
        proxy_url = f"http://127.0.0.1:{proxy_srv.server_port}"
        for var in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
            monkeypatch.setenv(var, proxy_url)
        client = mnc.MeshNodeClient(
            f"http://127.0.0.1:{target_srv.server_port}",
            token="SECRET-OWNER-TOKEN",
            device_id="node-proxy-check",
            key_path=tmp_path / "proxy.key",
        )
        res = client.run_cycle()
        assert res["ok"] is True
        assert proxy_hits == [], f"proxy intercepted request: {proxy_hits}"
        assert target_hits == ["SECRET-OWNER-TOKEN"]

        # Opt-in private LAN target must also ignore HTTP_PROXY.
        import httpx as _httpx

        lan_client = mnc.MeshNodeClient(
            "http://192.168.254.254:9123",
            token="SECRET-LAN-TOKEN",
            device_id="node-proxy-lan-check",
            key_path=tmp_path / "proxy_lan.key",
            allow_private_lan=True,
            timeout_s=0.15,
        )
        with pytest.raises((_httpx.HTTPError, OSError)):
            lan_client.run_cycle()
        assert proxy_hits == [], f"proxy intercepted LAN request: {proxy_hits}"
    finally:
        proxy_srv.shutdown()
        target_srv.shutdown()
        proxy_srv.server_close()
        target_srv.server_close()


def test_key_permissions_refused_on_posix(tmp_path: Path, monkeypatch):
    key_path = tmp_path / "world.key"
    key_path.write_bytes(b"k" * 32)
    monkeypatch.setattr(mnc, "_is_posix", lambda: True)

    class _FakeStat:
        st_mode = 0o100666

    orig_stat = Path.stat
    monkeypatch.setattr(
        Path,
        "stat",
        lambda self, *, follow_symlinks=True: _FakeStat() if self == key_path else orig_stat(self, follow_symlinks=follow_symlinks),
    )
    with pytest.raises(PermissionError, match="0600"):
        mnc.load_or_create_device_key(key_path)


def test_concurrent_first_time_key_creation_is_consistent(tmp_path: Path):
    import concurrent.futures

    for round_idx in range(15):
        key_path = tmp_path / f"race_{round_idx}" / "node.key"
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            results = list(ex.map(lambda _i: mnc.load_or_create_device_key(key_path)[1], range(4)))
        assert len(set(results)) == 1, f"round {round_idx} diverged: {results}"
        _, disk_pub = mnc.load_or_create_device_key(key_path)
        assert results[0] == disk_pub
        assert len(key_path.read_bytes()) == 32


def test_url_password_not_echoed_and_cli_emits_clean_json_errors(tmp_path: Path, capsys):
    import json as _json

    for bad_url in (
        "http://user:TOPSECRET@127.0.0.1:8765\n",
        "http://user:TOPSECRET@[::1:8765",
        "http://user:TOPSECRET@127.0.0.1:notaport",
        "http://user:TOP/SECRET@127.0.0.1:8765",
        "badTOPSECRET://127.0.0.1:8765",
    ):
        with pytest.raises(ValueError) as exc_info:
            mnc.validate_coordinator_url(bad_url)
        msg = str(exc_info.value)
        assert "TOPSECRET" not in msg and "TOP" not in msg and "SECRET" not in msg

    with pytest.raises(PermissionError) as perm_exc:
        mnc.validate_coordinator_url("http://TOPSECRET.example:8765")
    assert "TOPSECRET" not in str(perm_exc.value)

    rc_pw = mnc.main([
        "report",
        "--url", "http://user:TOP/SECRET@127.0.0.1:8765",
        "--token-env", "HG_MISSING_TEST_TOKEN",
        "--device-id", "dev-cli-1",
        "--key-path", str(tmp_path / "cli2.key"),
    ])
    out_pw = capsys.readouterr().out.strip()
    assert rc_pw == 1
    assert "SECRET" not in out_pw
    parsed_pw = _json.loads(out_pw)
    assert parsed_pw["ok"] is False and "error" in parsed_pw

    rc = mnc.main([
        "report",
        "--url", "http://127.0.0.1:8765",
        "--token-env", "HG_MISSING_TEST_TOKEN",
        "--device-id", "dev-cli-1",
        "--key-path", str(tmp_path / "cli.key"),
    ])
    out = capsys.readouterr().out.strip()
    assert rc == 1
    parsed = _json.loads(out)
    assert parsed["ok"] is False and "error" in parsed

    import os as _os
    _os.environ["HG_CONN_REFUSED_TOKEN"] = "SHOULD-NOT-LEAK-TOKEN"
    try:
        rc2 = mnc.main([
            "report",
            "--url", "http://127.0.0.1:1",
            "--token-env", "HG_CONN_REFUSED_TOKEN",
            "--device-id", "dev-cli-1",
            "--key-path", str(tmp_path / "cli.key"),
        ])
    finally:
        _os.environ.pop("HG_CONN_REFUSED_TOKEN", None)
    out2 = capsys.readouterr().out.strip()
    assert rc2 == 1
    assert "SHOULD-NOT-LEAK-TOKEN" not in out2
    parsed2 = _json.loads(out2)
    assert parsed2["ok"] is False and "error" in parsed2
