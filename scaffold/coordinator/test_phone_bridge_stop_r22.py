"""Round 22 regressions: newest rev-0 sup_id retention, acks_sup_ids preservation across clear-stop interruptions/failures, and recency-ordered ack pruning."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN, _make_app_and_clients
from scaffold.v4_governance.safe_mode import SafeModeCoordinator
from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key


def _rebuild_clients(state_dir: Path):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=True, client=("127.0.0.1", 50123))


def _load_or_make_user_key(state_dir: Path):
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    return load_host_key(kp) if kp.exists() else generate_host_key(kp)


def _setup_g2_health_replace_failure(tmp_path: Path, name: str):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, name)
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

    real_stat = Path.stat
    real_replace = os.replace

    def _deny_pend_stat(self, *a, **kw):
        if self.name == "stop_pending.json":
            raise PermissionError(13, "pend stat denied")
        return real_stat(self, *a, **kw)

    def _deny_health_replace(src, dst, *a, **kw):
        if Path(dst).name == "stop_health.json":
            raise PermissionError(13, "health replace denied")
        return real_replace(src, dst, *a, **kw)

    with patch.object(Path, "stat", _deny_pend_stat):
        assert desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    sh1 = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    s1 = sh1["sup_id"]
    assert sh1.get("sup_rev", 0) == 0 and sh1.get("supersede_active_grant") is True and s1, sh1

    with patch("os.replace", _deny_health_replace):
        r2 = desktop.post("/api/stop", headers=USER_HDR)
    assert r2.status_code == 503 and r2.json()["safe_mode"]["generation"] == 2, r2.text
    sp2 = json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))
    assert sp2["sup_rev"] == 4 and s1 in sp2.get("acks_sup_ids", []), sp2
    return state_dir, s1


def test_r22_newer_stop_with_unreadable_pending_and_sm_mints_new_id_and_blocks_g2(tmp_path: Path):
    real_read_text = Path.read_text
    routes = (
        ("harmonia", "/api/harmonia/override", {"kind": "stop"}),
        ("voice", "/api/voice/command", {"text": "stop", "from_voice": False}),
        ("barge", "/api/voice/barge-in", {}),
        ("global", "/api/stop", None),
    )
    for name, route, body in routes:
        state_dir, s1 = _setup_g2_health_replace_failure(tmp_path, f"r22_new_id_{name}")
        uk = _load_or_make_user_key(state_dir)
        g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})

        def _deny_pend_and_sm(self, *a, **kw):
            if self.name in ("stop_pending.json", "v4_safe_mode.json"):
                raise PermissionError(13, "denied")
            return real_read_text(self, *a, **kw)

        with patch.object(Path, "read_text", _deny_pend_and_sm):
            _, d_un = _rebuild_clients(state_dir)
            rs = d_un.post(route, headers=USER_HDR, json=body)
        assert rs.status_code == 503, (name, rs.text)
        sh_after = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
        assert sh_after.get("sup_rev", 0) == 0 and sh_after.get("supersede_active_grant") is True, (name, sh_after)
        assert sh_after.get("sup_id") and sh_after["sup_id"] != s1, (name, s1, sh_after)

        _, d2 = _rebuild_clients(state_dir)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403, name
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, name


def test_r22_interrupted_or_failed_clear_stop_preserves_acks_sup_ids_for_g2_retry(tmp_path: Path):
    real_replace = os.replace

    # Variant A: interrupted right before exit_safe_mode (after _mark_stop_pending("clearing_stop")).
    sda, s1a = _setup_g2_health_replace_failure(tmp_path, "r22_clr_interrupt")
    uka = _load_or_make_user_key(sda)
    ga2 = uka.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, da = _rebuild_clients(sda)
    captured: dict[str, str] = {}
    orig_exit = SafeModeCoordinator.exit_safe_mode

    def _capture_and_abort(self, *a, **kw):
        captured["pending"] = (sda / "stop_pending.json").read_text(encoding="utf-8")
        raise RuntimeError("simulated interrupt before exit_safe_mode")

    try:
        with patch.object(SafeModeCoordinator, "exit_safe_mode", _capture_and_abort):
            da.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2})
    except RuntimeError:
        pass
    assert s1a in json.loads(captured["pending"]).get("acks_sup_ids", []), captured["pending"]
    (sda / "stop_pending.json").write_text(captured["pending"], encoding="utf-8")
    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2}).status_code == 200

    # Variant B: both exit_safe_mode and stop_health.json replace fail during clear-stop.
    sdb, s1b = _setup_g2_health_replace_failure(tmp_path, "r22_clr_dual_fail")
    ukb = _load_or_make_user_key(sdb)
    gb2 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, db = _rebuild_clients(sdb)

    def _deny_health_replace(src, dst, *a, **kw):
        if Path(dst).name == "stop_health.json":
            raise PermissionError(13, "health replace denied")
        return real_replace(src, dst, *a, **kw)

    with patch.object(SafeModeCoordinator, "exit_safe_mode", side_effect=OSError("sm fail")), patch("os.replace", _deny_health_replace):
        rc = db.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb2})
    assert rc.status_code == 503, rc.text
    spb = json.loads((sdb / "stop_pending.json").read_text(encoding="utf-8"))
    assert s1b in spb.get("acks_sup_ids", []), spb
    _, db2 = _rebuild_clients(sdb)
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb2}).status_code == 200


def test_r22_descending_sup_ids_across_33_cycles_never_evict_current_ack(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r22_desc_33")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

    real_stat = Path.stat
    real_replace = os.replace
    real_token_hex = secrets.token_hex
    counter = {"i": 0}

    def _desc_token_hex(nbytes: int = 32):
        if nbytes == 8:
            val = 0xFFFFFFFF - counter["i"]
            counter["i"] += 1
            return f"{val:016x}"
        return real_token_hex(nbytes)

    def _deny_pend_stat(self, *a, **kw):
        if self.name == "stop_pending.json":
            raise PermissionError(13, "pend stat denied")
        return real_stat(self, *a, **kw)

    def _deny_health_replace(src, dst, *a, **kw):
        if Path(dst).name == "stop_health.json":
            raise PermissionError(13, "health replace denied")
        return real_replace(src, dst, *a, **kw)

    with patch("scaffold.coordinator.server.secrets.token_hex", _desc_token_hex):
        for step in range(33):
            with patch.object(Path, "stat", _deny_pend_stat):
                assert desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
            with patch("os.replace", _deny_health_replace):
                r = desktop.post("/api/stop", headers=USER_HDR)
            assert r.status_code == 503 and r.json()["safe_mode"]["generation"] == step + 2, (step, r.text)

    sh_last = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    sp_last = json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))
    assert len(sp_last.get("acks_sup_ids", [])) <= 32, sp_last
    assert sh_last["sup_id"] in sp_last.get("acks_sup_ids", []), (sh_last, sp_last)

    uk = _load_or_make_user_key(state_dir)
    g33 = uk.sign_grant({"op": "exit_safe_mode", "generation": 33})
    g34 = uk.sign_grant({"op": "exit_safe_mode", "generation": 34})
    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g33}).status_code == 403
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g34}).status_code == 200
