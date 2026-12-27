"""Round 11 regressions: durable per-stage STOP health across restarts, drain retry, post-latch reporting, pair/complete gate, drain_errors:None, and unlatched resume detail."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.task_store import TaskStore
from scaffold.coordinator.test_phone_bridge import (
    HIVE_TOKEN,
    USER_HDR,
    USER_TOKEN,
    _make_app_and_clients,
    _new_device_key,
    _pair_device,
    _sign_headers,
)
from scaffold.v4_governance.safe_mode import SafeModeCoordinator
from scaffold.v4_runtime.device_mesh import DOMAIN_DEVICE_PAIR


def _rebuild_clients(state_dir: Path):
    app = create_app(
        state_dir,
        token=USER_TOKEN,
        hive_token=HIVE_TOKEN,
        use_dbos=False,
    )
    return app, TestClient(app, client=("127.0.0.1", 50123))


def test_r11_stop_health_persists_across_restart_and_corrupt_file_fails_closed(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r11_persist")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r11p")

    # Seed one active + one queued task, then trigger unlatched pre-latch STOP failure.
    b1 = json.dumps({"text": "Active before restart", "idempotency_key": "r11-a"}).encode()
    b2 = json.dumps({"text": "Queued before restart", "idempotency_key": "r11-q"}).encode()
    assert companion.post("/api/v4/phone/command", content=b1, headers=_sign_headers(signer, "p-r11p", "POST", "/api/v4/phone/command", b1, nonce="r11-p1")).status_code == 200
    assert companion.post("/api/v4/phone/command", content=b2, headers=_sign_headers(signer, "p-r11p", "POST", "/api/v4/phone/command", b2, nonce="r11-p2")).status_code == 200
    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("prelatch restart boom")):
        assert desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False}).status_code == 503

    # Build a fresh Coordinator over the same state_dir (simulating restart).
    _, desktop2 = _rebuild_clients(state_dir)
    # TestClient shares the desktop router for /api/v4/phone/state & /resume with signed phone headers.
    st_resp = desktop2.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11p", "GET", "/api/v4/phone/state", b"", nonce="r11-p3"))
    assert st_resp.status_code == 200, st_resp.text
    st = st_resp.json()
    assert st["stop_latched"] is False and st["stop_incomplete"] is True and st["stop_errors"], st
    rr = desktop2.post("/api/v4/phone/resume", content=b"{}", headers=_sign_headers(signer, "p-r11p", "POST", "/api/v4/phone/resume", b"{}", nonce="r11-p4"))
    jr = rr.json()
    assert rr.status_code == 409 and jr["error_code"] == "incomplete_stop", jr
    assert "STOP is latched" not in jr["detail"] and "incomplete" in jr["detail"].lower(), jr

    # Corrupt stop_health.json must fail closed on startup.
    (state_dir / "stop_health.json").write_text("{not-valid-json", encoding="utf-8")
    _, desktop3 = _rebuild_clients(state_dir)
    st_corrupt = desktop3.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11p", "GET", "/api/v4/phone/state", b"", nonce="r11-p5")).json()
    assert st_corrupt["stop_incomplete"] is True and any("corrupt" in e for e in st_corrupt["stop_errors"]), st_corrupt

    # Inconsistent stop_health.json (incomplete=true with empty stage_errors) must fail closed.
    (state_dir / "stop_health.json").write_text(
        json.dumps({"incomplete": True, "stage_errors": {}, "errors": ["stale err"]}),
        encoding="utf-8",
    )
    _, desktop4 = _rebuild_clients(state_dir)
    st_inconsistent = desktop4.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11p", "GET", "/api/v4/phone/state", b"", nonce="r11-p6")).json()
    assert st_inconsistent["stop_incomplete"] is True and "stale err" in st_inconsistent["stop_errors"], st_inconsistent

    # Clean stop_health.json alongside newer active v4_safe_mode.json with drain_errors must fail closed.
    (state_dir / "stop_health.json").write_text(
        json.dumps({"incomplete": False, "stage_errors": {}, "errors": []}),
        encoding="utf-8",
    )
    (state_dir / "v4_safe_mode.json").write_text(
        json.dumps({"active": True, "night_jobs_paused": True, "drain_errors": [{"lease_id": "crash-lease", "error": "boom"}]}),
        encoding="utf-8",
    )
    _, desktop5 = _rebuild_clients(state_dir)
    st_crash = desktop5.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11p", "GET", "/api/v4/phone/state", b"", nonce="r11-p7")).json()
    assert st_crash["stop_incomplete"] is True and "safe_mode_drain[crash-lease]: boom" in st_crash["stop_errors"], st_crash

    assert desktop5.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    st_ok = desktop5.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11p", "GET", "/api/v4/phone/state", b"", nonce="r11-p8")).json()
    assert not st_ok.get("stop_incomplete"), st_ok


def test_r11_failed_drain_retries_and_survives_harmonia_stop(tmp_path: Path):
    _, desktop, companion, _, _ = _make_app_and_clients(tmp_path, "r11_drain_retry")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r11d")

    orig_enter = SafeModeCoordinator.enter_safe_mode
    calls = {"n": 0}

    def _flaky_drain():
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError(f"drain fail #{calls['n']}")
        return 1

    def _enter_seeded(self, *a, **kw):
        if calls["n"] == 0:
            self.register_lease("lease-retry", on_drain=_flaky_drain)
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _enter_seeded):
        # 1) First STOP fails safe-mode drain (calls == 1).
        r1 = desktop.post("/api/stop", headers=USER_HDR)
        assert r1.status_code == 503 and any("safe_mode_drain[lease-retry]:" in e for e in r1.json()["errors"]), r1.text
        assert calls["n"] == 1

        # 2) Harmonia STOP does NOT execute safe_mode and MUST NOT erase the safe_mode failure!
        rh = desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
        assert rh.status_code == 503 and any("safe_mode_drain[lease-retry]:" in e for e in rh.json()["errors"]), rh.text
        assert calls["n"] == 1
        st_mid = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11d", "GET", "/api/v4/phone/state", b"", nonce="r11-d1")).json()
        assert st_mid["stop_incomplete"] is True, st_mid

        # 3) Second global STOP MUST actually re-invoke the failing drain callback (calls == 2, still 503).
        r2 = desktop.post("/api/stop", headers=USER_HDR)
        assert r2.status_code == 503 and any("drain fail #2" in e for e in r2.json()["errors"]), r2.text
        assert calls["n"] == 2

        # 4) Third global STOP succeeds (calls == 3) and clears incomplete STOP health.
        r3 = desktop.post("/api/stop", headers=USER_HDR)
        assert r3.status_code == 200 and r3.json()["ok"] is True and r3.json()["incomplete"] is False, r3.text
        assert calls["n"] == 3
    st_clean = companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11d", "GET", "/api/v4/phone/state", b"", nonce="r11-d2")).json()
    assert not st_clean.get("stop_incomplete"), st_clean


def test_r11_post_latch_failure_pair_complete_gate_and_null_drain_errors(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r11_misc")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r11m")

    # P2-3: Confirmed latch followed by TaskStore failure returns stop_latched=True (matching phone/state).
    with patch.object(TaskStore, "list_tasks", side_effect=RuntimeError("tasks down after latch")):
        rd = desktop.post("/api/stop", headers=USER_HDR)
        rp = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r11m", "POST", "/api/v4/phone/stop", b"{}", nonce="r11-m1"))
    for resp in (rd, rp):
        j = resp.json()
        assert resp.status_code == 503 and j["stop_latched"] is True and "Global STOP latched" in j["detail"], j
    assert companion.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r11m", "GET", "/api/v4/phone/state", b"", nonce="r11-m2")).json()["stop_latched"] is True
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200

    # P2-4: Outstanding pairing challenge cannot be completed during unlatched incomplete STOP.
    start = desktop.post("/api/v4/phone/pair/start", headers=USER_HDR, json={"device_name": "PendingPhone"}).json()["pairing_bundle"]
    s2, p2 = _new_device_key()
    sig = s2.sign(DOMAIN_DEVICE_PAIR, {
        "challenge_id": start["challenge_id"],
        "device_id": "p-r11-new",
        "nonce": start["nonce"],
    })
    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("pair gate boom")):
        assert desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False}).status_code == 503
    r_pc = companion.post("/api/v4/phone/pair/complete", json={
        "challenge_id": start["challenge_id"],
        "device_id": "p-r11-new",
        "pubkey_hex": p2,
        "signature_hex": sig,
        "pairing_secret": start["pairing_secret"],
    })
    assert r_pc.status_code == 409 and r_pc.json()["error_code"] == "incomplete_stop", r_pc.text
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200

    # P2-5: Malformed drain_errors: None is rejected with HTTP 503 on both STOP handlers.
    with patch.object(SafeModeCoordinator, "enter_safe_mode", return_value={"active": True, "night_jobs_paused": True, "drain_errors": None}):
        rdn = desktop.post("/api/stop", headers=USER_HDR)
        rpn = companion.post("/api/v4/phone/stop", content=b"{}", headers=_sign_headers(signer, "p-r11m", "POST", "/api/v4/phone/stop", b"{}", nonce="r11-m3"))
    for resp in (rdn, rpn):
        j = resp.json()
        assert resp.status_code == 503 and j["error_code"] == "incomplete_stop" and any("safe_mode_drain:" in e for e in j["errors"]), j


def test_r12_failed_latch_and_replace_blocks_phone_after_restart(tmp_path: Path):
    import os

    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r12_latch_replace")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r12l")

    real_replace = os.replace

    def _fail_health_replace(src, dst):
        if "stop_health" in str(dst):
            raise OSError("health replace denied")
        return real_replace(src, dst)

    with patch("scaffold.coordinator.server.Membrane", side_effect=OSError("latch boom")), \
            patch("scaffold.coordinator.server.os.replace", side_effect=_fail_health_replace):
        rs = desktop.post("/api/stop", headers=USER_HDR)
    assert rs.status_code == 503 and rs.json()["stop_latched"] is False, rs.text

    cmd = json.dumps({"text": "Run task while stopped", "idempotency_key": "r12-blk-1"}).encode()
    rc1 = companion.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r12l", "POST", "/api/v4/phone/command", cmd, nonce="r12-l1"))
    assert rc1.status_code == 409 and rc1.json()["error_code"] == "incomplete_stop", rc1.text

    # Restart against the same state_dir: pending marker + unconfirmed latch MUST keep blocking.
    _, desktop2 = _rebuild_clients(state_dir)
    st = desktop2.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r12l", "GET", "/api/v4/phone/state", b"", nonce="r12-l2")).json()
    assert st["stop_incomplete"] is True and st["stop_errors"], st
    rc2 = desktop2.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r12l", "POST", "/api/v4/phone/command", cmd, nonce="r12-l3"))
    assert rc2.status_code == 409 and rc2.json()["error_code"] == "incomplete_stop", rc2.text

    # Even without stop_pending.json, active safe mode with empty drain_errors and unlatched membrane MUST block.
    pending_path = state_dir / "stop_pending.json"
    if pending_path.exists():
        pending_path.unlink()
    (state_dir / "stop_health.json").write_text(json.dumps({"incomplete": False, "stage_errors": {}, "errors": []}), encoding="utf-8")
    (state_dir / "v4_safe_mode.json").write_text(
        json.dumps({"active": True, "night_jobs_paused": True, "drain_errors": []}),
        encoding="utf-8",
    )
    _, desktop3 = _rebuild_clients(state_dir)
    rc3 = desktop3.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r12l", "POST", "/api/v4/phone/command", cmd, nonce="r12-l4"))
    assert rc3.status_code == 409 and rc3.json()["error_code"] == "incomplete_stop", rc3.text

    assert desktop3.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    rc4 = desktop3.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r12l", "POST", "/api/v4/phone/command", cmd, nonce="r12-l5"))
    assert rc4.status_code == 200, rc4.text


def test_r12_restart_preserves_drain_errors_and_failed_exit_keeps_retries(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r12_drain_persist")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r12d")

    orig_enter = SafeModeCoordinator.enter_safe_mode
    calls = {"n": 0}

    def _always_fail_drain():
        calls["n"] += 1
        raise RuntimeError(f"persist drain fail #{calls['n']}")

    def _enter_seeded(self, *a, **kw):
        if calls["n"] == 0:
            self.register_lease("lease-persist", on_drain=_always_fail_drain)
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _enter_seeded):
        r1 = desktop.post("/api/stop", headers=USER_HDR)
        assert r1.status_code == 503 and any("safe_mode_drain[lease-persist]:" in e for e in r1.json()["errors"]), r1.text
        assert calls["n"] == 1

        # P2-3: Failed exit persistence MUST NOT clear _retry_drains.
        with patch.object(SafeModeCoordinator, "_persist", side_effect=OSError("disk full")):
            rc = desktop.post("/api/system/clear-stop", headers=USER_HDR)
        assert rc.status_code == 503 and rc.json()["error_code"] == "incomplete_stop", rc.text
        assert json.loads((state_dir / "v4_safe_mode.json").read_text(encoding="utf-8"))["active"] is True

        r2 = desktop.post("/api/stop", headers=USER_HDR)
        assert r2.status_code == 503 and any("persist drain fail #2" in e for e in r2.json()["errors"]), r2.text
        assert calls["n"] == 2

    # P1-2: Restart against same state_dir (empty in-memory _retry_drains) MUST keep unresolved drain_errors.
    _, desktop2 = _rebuild_clients(state_dir)
    st = desktop2.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r12d", "GET", "/api/v4/phone/state", b"", nonce="r12-d1")).json()
    assert st["stop_incomplete"] is True and any("safe_mode_drain[lease-persist]:" in e for e in st["stop_errors"]), st
    r3 = desktop2.post("/api/stop", headers=USER_HDR)
    assert r3.status_code == 503 and any("safe_mode_drain[lease-persist]:" in e for e in r3.json()["errors"]), r3.text

    assert desktop2.post("/api/system/clear-stop", headers=USER_HDR).status_code == 200
    r4 = desktop2.post("/api/stop", headers=USER_HDR)
    assert r4.status_code == 200 and r4.json()["ok"] is True and r4.json()["incomplete"] is False, r4.text


def test_r12_malformed_and_corrupt_safe_mode_json_fail_closed_and_recover(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r12_sm_corrupt")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r12c")

    # P2-4: active=1 with drain_errors AND active=true with night_jobs_paused=false MUST fail closed.
    bad_states = [
        {"active": 1, "night_jobs_paused": True, "drain_errors": [{"lease_id": "x", "error": "boom"}]},
        {"active": True, "night_jobs_paused": False, "drain_errors": []},
    ]
    for idx, bad in enumerate(bad_states):
        (state_dir / "stop_health.json").write_text(json.dumps({"incomplete": False, "stage_errors": {}, "errors": []}), encoding="utf-8")
        (state_dir / "v4_safe_mode.json").write_text(json.dumps(bad), encoding="utf-8")
        _, d_bad = _rebuild_clients(state_dir)
        st = d_bad.get("/api/v4/phone/state", headers=_sign_headers(signer, "p-r12c", "GET", "/api/v4/phone/state", b"", nonce=f"r12-cs{idx}")).json()
        assert st["stop_incomplete"] is True and st["stop_errors"], (bad, st)
        cmd = json.dumps({"text": f"Blocked malformed {idx}", "idempotency_key": f"r12-malf-{idx}"}).encode()
        rc = d_bad.post("/api/v4/phone/command", content=cmd, headers=_sign_headers(signer, "p-r12c", "POST", "/api/v4/phone/command", cmd, nonce=f"r12-cc{idx}"))
        assert rc.status_code == 409 and rc.json()["error_code"] == "incomplete_stop", (bad, rc.text)

    # P2-5: Corrupt JSON fails closed on phone commands and retry STOP, rejects HIVE/grant clear, allows user recovery.
    (state_dir / "v4_safe_mode.json").write_text("{corrupt-json", encoding="utf-8")
    _, d_cor = _rebuild_clients(state_dir)
    cmd_c = json.dumps({"text": "Blocked corrupt", "idempotency_key": "r12-cor-1"}).encode()
    rc_blk = d_cor.post("/api/v4/phone/command", content=cmd_c, headers=_sign_headers(signer, "p-r12c", "POST", "/api/v4/phone/command", cmd_c, nonce="r12-cor1"))
    assert rc_blk.status_code == 409 and rc_blk.json()["error_code"] == "incomplete_stop", rc_blk.text
    rs = d_cor.post("/api/stop", headers=USER_HDR)
    assert rs.status_code == 503 and rs.json()["error_code"] == "incomplete_stop", rs.text
    assert d_cor.post("/api/system/clear-stop", headers={"X-HG-Token": HIVE_TOKEN}).status_code == 403
    assert d_cor.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": {"payload": {}}}).status_code == 403
    r_ok = d_cor.post("/api/system/clear-stop", headers=USER_HDR, json={})
    assert r_ok.status_code == 200 and r_ok.json()["safe_mode"]["recovered_corrupt_state"] is True, r_ok.text
    rc_ok = d_cor.post("/api/v4/phone/command", content=cmd_c, headers=_sign_headers(signer, "p-r12c", "POST", "/api/v4/phone/command", cmd_c, nonce="r12-cor2"))
    assert rc_ok.status_code == 200, rc_ok.text
