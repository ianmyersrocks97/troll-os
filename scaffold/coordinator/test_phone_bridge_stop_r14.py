"""Round 14 regressions: strict schema & empty-object recovery, inactive grant replay, huge ints, two-phase clear-stop, drain preservation, key-load 503, and stat fail-closed."""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import (
    HIVE_TOKEN,
    USER_HDR,
    USER_TOKEN,
    _make_app_and_clients,
    _new_device_key,
    _pair_device,
    _sign_headers,
)
from scaffold.harmonia.membrane import Membrane
from scaffold.v4_governance.safe_mode import SafeModeCoordinator
from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key


def _rebuild_clients(state_dir: Path, *, raise_server_exceptions: bool = True):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=raise_server_exceptions, client=("127.0.0.1", 50123))


def test_r14_empty_object_recovery_and_failed_second_stop_block_grant_replay(tmp_path: Path):
    # 1) Direct SafeModeCoordinator: {} on disk must be treated as corrupt and advance generation above prior grants.
    p = tmp_path / "safe.json"
    k = generate_host_key(tmp_path / "key.pem")
    sm = SafeModeCoordinator(p)
    g1 = k.sign_grant({"op": "exit_safe_mode", "generation": sm.enter_safe_mode()["generation"]})
    sm.exit_safe_mode(grant_envelope=g1, user_verifier=k.verifier)
    assert sm.enter_safe_mode()["generation"] == 2
    p.write_text("{}", encoding="utf-8")
    rec = SafeModeCoordinator(p).exit_safe_mode(recover_corrupt=True)
    assert rec["recovered_corrupt_state"] is True and rec["generation"] > 2
    nxt = SafeModeCoordinator(p).enter_safe_mode()
    assert nxt["generation"] > rec["generation"]
    try:
        SafeModeCoordinator(p).exit_safe_mode(grant_envelope=g1, user_verifier=k.verifier)
        raise AssertionError("gen-1 grant must never replay after {} recovery")
    except PermissionError:
        pass

    # 2) Live Coordinator: failed second STOP leaving active=False/generation=1 refuses replay of gen-1 grant (403).
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r14_failed_gen")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    keys_dir = state_dir / "v4_keys"
    keys_dir.mkdir(exist_ok=True)
    kp = keys_dir / "user_ed25519.key"
    uk = load_host_key(kp) if kp.exists() else generate_host_key(kp)
    grant1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": grant1}).status_code == 200
    with patch.object(SafeModeCoordinator, "_persist", side_effect=PermissionError("denied")):
        r_stop2 = desktop.post("/api/stop", headers=USER_HDR)
    assert r_stop2.status_code == 503 and r_stop2.json()["stop_latched"] is True, r_stop2.text
    _, d2 = _rebuild_clients(state_dir)
    r_replay = d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": grant1})
    assert r_replay.status_code == 403, r_replay.text
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r14_huge_integers_in_safe_mode_fail_closed_and_recover(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r14_huge_ints")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r14h")

    payloads = [
        '{"active":true,"generation":1,"night_jobs_paused":true,"drain_errors":[],"entered_utc":' + ("9" * 350) + "}",
        '{"generation":' + ("9" * 5000) + "}",
        '{"generation":999999999999999999,',
    ]
    for i, raw in enumerate(payloads):
        p = tmp_path / f"huge_{i}.json"
        p.write_text(raw, encoding="utf-8")
        rec = SafeModeCoordinator(p).exit_safe_mode(recover_corrupt=True)
        assert rec["recovered_corrupt_state"] is True and rec["generation"] > (1 << 48), (i, rec)

        (state_dir / "stop_health.json").write_text(json.dumps({"incomplete": False, "stage_errors": {}, "errors": []}), encoding="utf-8")
        (state_dir / "v4_safe_mode.json").write_text(raw, encoding="utf-8")
        _, d_huge = _rebuild_clients(state_dir, raise_server_exceptions=False)
        cmd = json.dumps({"text": f"Blocked huge {i}", "idempotency_key": f"r14-h-{i}"}).encode()
        rc = d_huge.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r14h", "POST", "/api/v4/phone/command", cmd, nonce=f"r14-hb{i}"))
        assert rc.status_code == 409 and rc.json()["error_code"] == "incomplete_stop", (i, rc.text)
        rcl = d_huge.post("/api/system/clear-stop", headers=USER_HDR, json={})
        assert rcl.status_code == 200 and rcl.json()["safe_mode"]["recovered_corrupt_state"] is True, (i, rcl.text)


def test_r14_interrupted_clear_stop_stays_blocked_after_restart(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r14_crash_clear")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r14c")

    rb = desktop.post("/api/voice/barge-in", headers={**USER_HDR, "Content-Type": "application/json"}, content=b"{bad")
    assert rb.status_code == 400, rb.text
    cmd = json.dumps({"text": "Must stay blocked", "idempotency_key": "r14-cc-1"}).encode()
    assert companion.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r14c", "POST", "/api/v4/phone/command", cmd, nonce="r14-cc1")).status_code == 409

    # Simulate process crash between health clear and exit_safe_mode.
    with patch.object(SafeModeCoordinator, "exit_safe_mode", side_effect=RuntimeError("simulated crash")):
        try:
            desktop.post("/api/system/clear-stop", headers=USER_HDR, json={})
        except RuntimeError:
            pass
    assert (state_dir / "stop_pending.json").exists(), "stop_pending.json must remain on disk until commit"

    _, d2 = _rebuild_clients(state_dir)
    rc2 = d2.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r14c", "POST", "/api/v4/phone/command", cmd, nonce="r14-cc2"))
    assert rc2.status_code == 409 and rc2.json()["error_code"] == "incomplete_stop", rc2.text
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
    rc3 = d2.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r14c", "POST", "/api/v4/phone/command", cmd, nonce="r14-cc3"))
    assert rc3.status_code == 200, rc3.text


def test_r14_malformed_barge_in_and_failed_membrane_clear_preserve_unresolved_drains(tmp_path: Path):
    real_replace = os.replace
    orig_enter = SafeModeCoordinator.enter_safe_mode

    def _deny_both(src, dst):
        if Path(dst).name in ("v4_safe_mode.json", "stop_health.json"):
            raise PermissionError("denied")
        return real_replace(src, dst)

    def _seed_drain(self, **kw):
        self.register_lease("lease14", on_drain=lambda: 1 / 0)
        return orig_enter(self, **kw)

    def _setup(name: str):
        _, d, _, _, s = _make_app_and_clients(tmp_path, name)
        with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_drain), patch("os.replace", _deny_both):
            r = d.post("/api/stop", headers=USER_HDR)
        assert r.status_code == 503 and any("lease14" in e for e in r.json()["errors"]), r.text
        assert "lease14" in (s / "stop_pending.json").read_text(encoding="utf-8")
        return s, _rebuild_clients(s)[1]

    # Case A: malformed barge-in must preserve unresolved_drains in stop_pending.json.
    s_a, d_a = _setup("r14_drain_barge")
    assert d_a.post("/api/voice/barge-in", headers={**USER_HDR, "Content-Type": "application/json"}, content=b"{bad").status_code == 400
    assert "lease14" in (s_a / "stop_pending.json").read_text(encoding="utf-8")
    r_retry_a = _rebuild_clients(s_a)[1].post("/api/stop", headers=USER_HDR)
    assert r_retry_a.status_code == 503 and any("safe_mode_drain[lease14]:" in e for e in r_retry_a.json()["errors"]), r_retry_a.text

    # Case B: failed membrane.clear_stop must preserve unresolved_drains in both stop_pending.json and stop_health.json.
    s_b, d_b = _setup("r14_drain_clear")
    with patch.object(Membrane, "clear_stop", side_effect=OSError("failed membrane clear")):
        rc = d_b.post("/api/system/clear-stop", headers=USER_HDR, json={})
    assert rc.status_code == 503, rc.text
    assert "lease14" in (s_b / "stop_pending.json").read_text(encoding="utf-8")
    assert "lease14" in (s_b / "stop_health.json").read_text(encoding="utf-8")
    _, d_b2 = _rebuild_clients(s_b)
    r_retry_b = d_b2.post("/api/stop", headers=USER_HDR)
    assert r_retry_b.status_code == 503 and any("safe_mode_drain[lease14]:" in e for e in r_retry_b.json()["errors"]), r_retry_b.text
    assert d_b2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
    assert d_b2.post("/api/stop", headers=USER_HDR).status_code == 200


def test_r14_key_load_permission_error_and_pending_stat_error_fail_closed(tmp_path: Path):
    app, d, c, _, state_dir = _make_app_and_clients(tmp_path, "r14_fs_errors")
    signer, pub_hex = _new_device_key()
    _pair_device(d, c, signer, pub_hex, "p-r14fs")
    dc = TestClient(app, raise_server_exceptions=False, client=("127.0.0.1", 50123))

    real_mkdir = Path.mkdir
    def _deny_keys_mkdir(self, *a, **kw):
        if self.name == "v4_keys":
            raise PermissionError("v4_keys denied")
        return real_mkdir(self, *a, **kw)
    with patch.object(Path, "mkdir", _deny_keys_mkdir):
        rk = dc.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": {}})
    assert rk.status_code == 503 and rk.json()["error_code"] == "incomplete_stop", rk.text

    real_exists = Path.exists
    def _deny_pending_exists(self):
        if self.name == "stop_pending.json":
            raise PermissionError("stat denied")
        return real_exists(self)
    with patch.object(Path, "exists", _deny_pending_exists):
        _, d_stat = _rebuild_clients(state_dir, raise_server_exceptions=False)
        cmd = json.dumps({"text": "Blocked on stat error", "idempotency_key": "r14-st-1"}).encode()
        rc = d_stat.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r14fs", "POST", "/api/v4/phone/command", cmd, nonce="r14-st1"))
        assert rc.status_code == 409 and rc.json()["error_code"] == "incomplete_stop", rc.text
