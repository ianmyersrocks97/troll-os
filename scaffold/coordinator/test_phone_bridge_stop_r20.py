"""Round 20 regressions: inactive safe-mode drain errors, malformed list elements, safe-mode OS read denial during clear-stop, and interrupted fresh-entry grant reconciliation."""
from __future__ import annotations

import json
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


def _rebuild_clients(state_dir: Path):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=True, client=("127.0.0.1", 50123))


def _load_or_make_user_key(state_dir: Path):
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    return load_host_key(kp) if kp.exists() else generate_host_key(kp)


def test_r20_inactive_safe_mode_with_drain_errors_blocks_phone_commands(tmp_path: Path):
    _, desktop, companion, _, state_dir = _make_app_and_clients(tmp_path, "r20_inactive_drain")
    signer, pub_hex = _new_device_key()
    _pair_device(desktop, companion, signer, pub_hex, "p-r20a")

    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    (state_dir / "v4_safe_mode.json").write_text(
        json.dumps({
            "active": False,
            "generation": 1,
            "night_jobs_paused": False,
            "drained_leases": [],
            "drain_errors": [{"lease_id": "leftover", "error": "boom"}],
        }),
        encoding="utf-8",
    )

    _, d2 = _rebuild_clients(state_dir)
    cmd = json.dumps({"text": "Blocked inactive drain", "idempotency_key": "r20-inact-1"}).encode()
    rc = d2.post(
        "/api/v4/phone/command",
        content=cmd,
        headers=_sign_headers(signer, "p-r20a", "POST", "/api/v4/phone/command", cmd, nonce="r20-inact-1"),
    )
    assert rc.status_code == 409 and rc.json()["error_code"] == "incomplete_stop", rc.text
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403
    r_clr = d2.post("/api/system/clear-stop", headers=USER_HDR, json={})
    assert r_clr.status_code == 200 and r_clr.json()["safe_mode"]["recovered_corrupt_state"] is True, r_clr.text
    rc_ok = d2.post(
        "/api/v4/phone/command",
        content=cmd,
        headers=_sign_headers(signer, "p-r20a", "POST", "/api/v4/phone/command", cmd, nonce="r20-inact-2"),
    )
    assert rc_ok.status_code == 200, rc_ok.text


def test_r20_malformed_safe_mode_list_elements_cannot_replace_or_erase_durable_drains(tmp_path: Path):
    orig_enter = SafeModeCoordinator.enter_safe_mode
    real_read_text = Path.read_text

    def _seed_b(self, *a, **kw):
        self.register_lease("lease-b", on_drain=lambda: (_ for _ in ()).throw(RuntimeError("b fail")))
        return orig_enter(self, *a, **kw)

    # Variant A: drain_errors: [None] must not replace durable lease-b with "unknown".
    _, da, _, _, sda = _make_app_and_clients(tmp_path, "r20_bad_drain_elem")
    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_b):
        ra1 = da.post("/api/stop", headers=USER_HDR)
    assert ra1.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in ra1.json()["errors"]), ra1.text

    (sda / "v4_safe_mode.json").write_text(
        json.dumps({
            "active": True,
            "generation": 2,
            "night_jobs_paused": True,
            "drained_leases": [],
            "drain_errors": [None],
        }),
        encoding="utf-8",
    )

    _, da2 = _rebuild_clients(sda)
    sm_reads = {"n": 0}

    def _deny_first_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            sm_reads["n"] += 1
            if sm_reads["n"] == 1:
                raise PermissionError("temp sm read denied")
        return real_read_text(self, *a, **kw)

    with patch.object(Path, "read_text", _deny_first_sm):
        rh = da2.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
    assert rh.status_code == 503, rh.text
    sh_txt = (sda / "stop_health.json").read_text(encoding="utf-8")
    sp_txt = (sda / "stop_pending.json").read_text(encoding="utf-8")
    assert "lease-b" in sh_txt and '"unknown"' not in sh_txt, sh_txt
    assert "lease-b" in sp_txt and '"unknown"' not in sp_txt, sp_txt

    # Variant B: drained_leases: [False] must not erase durable lease-b.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r20_bad_drained_elem")
    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_b):
        rb1 = db.post("/api/stop", headers=USER_HDR)
    assert rb1.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in rb1.json()["errors"]), rb1.text

    (sdb / "v4_safe_mode.json").write_text(
        json.dumps({
            "active": True,
            "generation": 2,
            "night_jobs_paused": True,
            "drained_leases": [False],
            "drain_errors": [],
        }),
        encoding="utf-8",
    )

    _, db2 = _rebuild_clients(sdb)
    rb2 = db2.post("/api/stop", headers=USER_HDR)
    assert rb2.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in rb2.json()["errors"]), rb2.text
    assert "lease-b" in (sdb / "stop_health.json").read_text(encoding="utf-8")
    assert "lease-b" in (sdb / "stop_pending.json").read_text(encoding="utf-8")


def test_r20_clear_stop_refuses_safe_mode_os_read_denial_preserving_interrupted_lease(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r20_clear_sm_os_err")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
    pre_health = (state_dir / "stop_health.json").read_text(encoding="utf-8")
    pre_pending = (state_dir / "stop_pending.json").read_text(encoding="utf-8") if (state_dir / "stop_pending.json").exists() else None

    orig_enter = SafeModeCoordinator.enter_safe_mode

    def _seed_b(self, *a, **kw):
        self.register_lease("lease-b", on_drain=lambda: (_ for _ in ()).throw(RuntimeError("b fail")))
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_b):
        r2 = desktop.post("/api/stop", headers=USER_HDR)
    assert r2.status_code == 503 and r2.json()["safe_mode"]["generation"] == 2, r2.text

    # Simulate crash immediately after v4_safe_mode.json persisted at generation 2.
    (state_dir / "stop_health.json").write_text(pre_health, encoding="utf-8")
    if pre_pending is not None:
        (state_dir / "stop_pending.json").write_text(pre_pending, encoding="utf-8")
    elif (state_dir / "stop_pending.json").exists():
        (state_dir / "stop_pending.json").unlink()

    real_read_text = Path.read_text
    sm_calls = {"n": 0}

    def _deny_startup_and_first_clear(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            sm_calls["n"] += 1
            if sm_calls["n"] <= 2:
                raise PermissionError("sm denied")
        return real_read_text(self, *a, **kw)

    with patch.object(Path, "read_text", _deny_startup_and_first_clear):
        _, d2 = _rebuild_clients(state_dir)
        with patch.object(Membrane, "clear_stop", side_effect=OSError("mem fail")):
            r_clr = d2.post("/api/system/clear-stop", headers=USER_HDR, json={})
    assert r_clr.status_code == 503 and r_clr.json()["error_code"] == "incomplete_stop", r_clr.text
    sm_after = json.loads((state_dir / "v4_safe_mode.json").read_text(encoding="utf-8"))
    assert sm_after["active"] is True and any(d["lease_id"] == "lease-b" for d in sm_after["drain_errors"]), sm_after

    _, d3 = _rebuild_clients(state_dir)
    r3 = d3.post("/api/stop", headers=USER_HDR)
    assert r3.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in r3.json()["errors"]), r3.text


def test_r20_interrupted_fresh_entry_accepts_current_grant_while_blocking_prior_and_subsequent_supersession(tmp_path: Path):
    real_read_text = Path.read_text

    # Variant A: Gen 1 -> Harmonia STOP (sm read denied, rev-0 + fresh sup_id) -> Gen 2 interrupted right after sm persist.
    _, da, _, _, sda = _make_app_and_clients(tmp_path, "r20_fresh_entry_g2")
    assert da.post("/api/stop", headers=USER_HDR).status_code == 200
    uka = _load_or_make_user_key(sda)
    ga1 = uka.sign_grant({"op": "exit_safe_mode", "generation": 1})

    with patch.object(
        Path,
        "read_text",
        lambda self, *a, **kw: (_ for _ in ()).throw(PermissionError("deny sm"))
        if self.name == "v4_safe_mode.json"
        else real_read_text(self, *a, **kw),
    ):
        assert da.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    snap_health = (sda / "stop_health.json").read_text(encoding="utf-8")
    snap_pending = (sda / "stop_pending.json").read_text(encoding="utf-8")
    sh_snap = json.loads(snap_health)
    sp_snap = json.loads(snap_pending)
    assert sh_snap.get("sup_rev", 0) == 0 and sh_snap.get("supersede_active_grant") is True and sh_snap.get("sup_id"), sh_snap
    assert sp_snap.get("sup_rev", 0) == 0 and sp_snap.get("supersede_active_grant") is True and sp_snap.get("sup_id"), sp_snap

    ra2 = da.post("/api/stop", headers=USER_HDR)
    assert ra2.status_code == 200 and ra2.json()["safe_mode"]["generation"] == 2, ra2.text
    ga2 = uka.sign_grant({"op": "exit_safe_mode", "generation": 2})

    # Restore both metadata files to the rev-0 snapshot while v4_safe_mode.json holds completed generation 2 (with acks_sup_ids).
    (sda / "stop_health.json").write_text(snap_health, encoding="utf-8")
    (sda / "stop_pending.json").write_text(snap_pending, encoding="utf-8")

    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga1}).status_code == 403
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2}).status_code == 200

    # Variant B: Interrupted Gen 2 (stop_pending.reason=="global_stop") followed by Harmonia STOP with sm read denied.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r20_post_g2_harmonia")
    assert db.post("/api/stop", headers=USER_HDR).status_code == 200
    orig_persist = SafeModeCoordinator._persist
    captured: dict[str, str] = {}

    def _persist_and_snapshot(self, state):
        if state.get("generation") == 2 and not captured:
            captured["pending"] = (sdb / "stop_pending.json").read_text(encoding="utf-8")
            captured["health"] = (sdb / "stop_health.json").read_text(encoding="utf-8")
        return orig_persist(self, state)

    with patch.object(SafeModeCoordinator, "_persist", _persist_and_snapshot):
        rb2 = db.post("/api/stop", headers=USER_HDR)
    assert rb2.status_code == 200 and rb2.json()["safe_mode"]["generation"] == 2, rb2.text
    assert json.loads(captured["pending"])["reason"] == "global_stop"
    ukb = _load_or_make_user_key(sdb)
    gb2 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 2})

    # Simulate SIGKILL immediately after SafeModeCoordinator._persist wrote generation 2.
    (sdb / "stop_pending.json").write_text(captured["pending"], encoding="utf-8")
    (sdb / "stop_health.json").write_text(captured["health"], encoding="utf-8")

    with patch.object(
        Path,
        "read_text",
        lambda self, *a, **kw: (_ for _ in ()).throw(PermissionError("deny sm"))
        if self.name == "v4_safe_mode.json"
        else real_read_text(self, *a, **kw),
    ):
        assert db.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503

    _, db2 = _rebuild_clients(sdb)
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb2}).status_code == 403
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
