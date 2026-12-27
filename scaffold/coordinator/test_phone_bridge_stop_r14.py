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


def test_r15_concurrent_stop_blocks_held_clear_stop(tmp_path: Path):
    import asyncio
    import httpx

    app, desktop, companion, _, _ = _make_app_and_clients(tmp_path, "r15_conc_stop")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r15s")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

    async def _run():
        entered = asyncio.Event()
        release = asyncio.Event()
        async def _slow_body():
            entered.set()
            await release.wait()
            yield b"{}"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8765") as ac:
            clr_task = asyncio.create_task(ac.post("/api/system/clear-stop", headers={**USER_HDR, "Content-Type": "application/json"}, content=_slow_body()))
            await entered.wait()
            r_stop = await ac.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r15s", "POST", "/api/v4/phone/stop", b"{}", nonce="r15-st1"))
            assert r_stop.status_code == 200, r_stop.text
            release.set()
            r_clr = await clr_task
            assert r_clr.status_code == 409 and r_clr.json()["error_code"] == "stop_intervened", r_clr.text
            cmd = json.dumps({"text": "Must stay stopped", "idempotency_key": "r15-c1"}).encode()
            r_cmd = await ac.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r15s", "POST", "/api/v4/phone/command", cmd, nonce="r15-c1"))
            assert r_cmd.status_code == 409 and r_cmd.json()["error_code"] == "stop_latched", r_cmd.text

    asyncio.run(_run())


def test_r15_generation_floor_survives_state_loss_repeated_corrupt_and_failed_second_stop(tmp_path: Path):
    # P1-2: Consumed gen-1 grant must not clear after v4_safe_mode.json deletion + restart + STOP.
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r15_gen_loss")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    uk = load_host_key(kp) if kp.exists() else generate_host_key(kp)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 200
    (state_dir / "v4_safe_mode.json").unlink()
    _, d2 = _rebuild_clients(state_dir)
    rs = d2.post("/api/stop", headers=USER_HDR)
    assert rs.status_code == 200 and rs.json()["safe_mode"]["generation"] >= 2, rs.text
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403

    # P1-3: Repeated recovery of identical truncated 18-digit generation produces distinct generations.
    p = tmp_path / "r15_trunc.json"
    k = generate_host_key(tmp_path / "r15_k.pem")
    p.write_text('{"generation":999999999999999999,', encoding="utf-8")
    r1 = SafeModeCoordinator(p).exit_safe_mode(recover_corrupt=True)
    nxt1 = SafeModeCoordinator(p).enter_safe_mode()["generation"]
    g_rec = k.sign_grant({"op": "exit_safe_mode", "generation": nxt1})
    assert SafeModeCoordinator(p).exit_safe_mode(grant_envelope=g_rec, user_verifier=k.verifier)["active"] is False
    p.write_text('{"generation":999999999999999999,', encoding="utf-8")
    r2 = SafeModeCoordinator(p).exit_safe_mode(recover_corrupt=True)
    nxt2 = SafeModeCoordinator(p).enter_safe_mode()["generation"]
    assert nxt2 != nxt1 and r2["generation"] != r1["generation"]
    try:
        SafeModeCoordinator(p).exit_safe_mode(grant_envelope=g_rec, user_verifier=k.verifier)
        raise AssertionError("consumed recovery grant must not replay")
    except PermissionError:
        pass

    # P1-4: Active gen-1 followed by failed second STOP supersedes gen-1 grant across restart.
    _, da, ca, _, sda = _make_app_and_clients(tmp_path, "r15_active_superseded")
    sk, pk = _new_device_key()
    _pair_device(da, ca, sk, pk, "p-r15a")
    assert da.post("/api/stop", headers=USER_HDR).status_code == 200
    kpa = sda / "v4_keys" / "user_ed25519.key"
    kpa.parent.mkdir(exist_ok=True)
    uka = load_host_key(kpa) if kpa.exists() else generate_host_key(kpa)
    ga1 = uka.sign_grant({"op": "exit_safe_mode", "generation": 1})
    with patch.object(SafeModeCoordinator, "_persist", side_effect=PermissionError("denied")):
        assert da.post("/api/stop", headers=USER_HDR).status_code == 503
    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga1}).status_code == 403
    cmd = json.dumps({"text": "Still stopped", "idempotency_key": "r15-a1"}).encode()
    assert da2.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(sk, "p-r15a", "POST", "/api/v4/phone/command", cmd, nonce="r15-a1")).status_code == 409


def test_r15_pending_drains_survive_failed_unlink_and_startup_read_denial(tmp_path: Path):
    real_replace = os.replace
    orig_enter = SafeModeCoordinator.enter_safe_mode
    def _deny_both(src, dst):
        if Path(dst).name in ("v4_safe_mode.json", "stop_health.json"):
            raise PermissionError("denied")
        return real_replace(src, dst)
    def _seed(self, **kw):
        self.register_lease("lease15", on_drain=lambda: 1 / 0)
        return orig_enter(self, **kw)
    def _mk(name: str):
        _, d, _, _, s = _make_app_and_clients(tmp_path, name)
        with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed), patch("os.replace", _deny_both):
            assert d.post("/api/stop", headers=USER_HDR).status_code == 503
        assert "lease15" in (s / "stop_pending.json").read_text(encoding="utf-8")
        return s, _rebuild_clients(s)[1]

    # P1-5a: Failed final stop_pending.json unlink keeps drain error for next STOP.
    sa, da = _mk("r15_unlink_fail")
    real_unlink = Path.unlink
    def _deny_unlink(self, *a, **kw):
        if self.name == "stop_pending.json":
            raise PermissionError("unlink denied")
        return real_unlink(self, *a, **kw)
    with patch.object(Path, "unlink", _deny_unlink):
        assert da.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 503
    rs = da.post("/api/stop", headers=USER_HDR)
    assert rs.status_code == 503 and any("safe_mode_drain[lease15]:" in e for e in rs.json()["errors"]), rs.text

    # P1-5b: Transient startup read denial on stop_pending.json still preserves drain on next STOP.
    sb, _ = _mk("r15_read_deny")
    real_read_text = Path.read_text
    def _deny_pend_read(self, *a, **kw):
        if self.name == "stop_pending.json":
            raise PermissionError("read denied")
        return real_read_text(self, *a, **kw)
    with patch.object(Path, "read_text", _deny_pend_read):
        _, db = _rebuild_clients(sb)
    rs2 = db.post("/api/stop", headers=USER_HDR)
    assert rs2.status_code == 503 and any("safe_mode_drain[lease15]:" in e for e in rs2.json()["errors"]), rs2.text


def test_r15_retry_callback_survives_membrane_clear_fail_int_bounds_safe_mode_503_and_empty_health(tmp_path: Path):
    # P2-6: Retry callback stays registered when Membrane.clear_stop fails after exit_safe_mode.
    _, d, c, _, s = _make_app_and_clients(tmp_path, "r15_misc")
    sk, pk = _new_device_key()
    _pair_device(d, c, sk, pk, "p-r15m")
    orig_enter = SafeModeCoordinator.enter_safe_mode
    calls = {"n": 0}
    def _flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient drain")
        return 1
    def _seed_flaky(self, **kw):
        if calls["n"] == 0:
            self.register_lease("lease-flaky", on_drain=_flaky)
        return orig_enter(self, **kw)
    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_flaky):
        assert d.post("/api/stop", headers=USER_HDR).status_code == 503 and calls["n"] == 1
        with patch.object(Membrane, "clear_stop", side_effect=OSError("mem clear fail")):
            assert d.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 503
        r_ok = d.post("/api/stop", headers=USER_HDR)
    assert r_ok.status_code == 200 and calls["n"] == 2, r_ok.text
    assert d.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    # P2-7: generation == 2^63 and {} fail GET /api/v4/safe-mode with 503 (never 500) and block STOP.
    for raw in (json.dumps({"active": True, "generation": 1 << 63, "night_jobs_paused": True, "drain_errors": []}), "{}"):
        (s / "v4_safe_mode.json").write_text(raw, encoding="utf-8")
        _, dm = _rebuild_clients(s, raise_server_exceptions=False)
        assert dm.get("/api/v4/safe-mode", headers=USER_HDR).status_code == 503
        assert dm.post("/api/stop", headers=USER_HDR).status_code == 503
        assert dm.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    # P2-8: Empty stop_health.json ({}) fails closed across restart.
    (s / "stop_health.json").write_text("{}", encoding="utf-8")
    _, dh = _rebuild_clients(s)
    cmd = json.dumps({"text": "Blocked empty health", "idempotency_key": "r15-eh-1"}).encode()
    rc = dh.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(sk, "p-r15m", "POST", "/api/v4/phone/command", cmd, nonce="r15-eh1"))
    assert rc.status_code == 409 and rc.json()["error_code"] == "incomplete_stop", rc.text
