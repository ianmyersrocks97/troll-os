"""Round 23 regressions: unreadable safe-mode on global STOP blocking interrupted gen-2 clear, and late health/pending read failure after fresh gen-2 preserving acks_sup_ids."""
from __future__ import annotations

import json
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


def test_r23_failed_global_stop_with_unreadable_safe_mode_blocks_interrupted_gen2_grant(tmp_path: Path):
    real_read_text = Path.read_text
    for repeat_count in (1, 2):
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r23_global_sm_unreadable_{repeat_count}")
        assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200

        orig_persist = SafeModeCoordinator._persist
        captured: dict[str, str] = {}

        def _capture(self, state, _cap=captured, _sd=state_dir):
            if state.get("generation") == 2 and not _cap:
                _cap["pending"] = (_sd / "stop_pending.json").read_text(encoding="utf-8")
                _cap["health"] = (_sd / "stop_health.json").read_text(encoding="utf-8")
            return orig_persist(self, state)

        with patch.object(SafeModeCoordinator, "_persist", _capture):
            r2 = desktop.post("/api/stop", headers=USER_HDR)
        assert r2.status_code == 200 and r2.json()["safe_mode"]["generation"] == 2, (repeat_count, r2.text)

        (state_dir / "stop_pending.json").write_text(captured["pending"], encoding="utf-8")
        (state_dir / "stop_health.json").write_text(captured["health"], encoding="utf-8")
        uk = _load_or_make_user_key(state_dir)
        g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})

        def _deny_sm(self, *a, **kw):
            if self.name == "v4_safe_mode.json":
                raise PermissionError(13, "sm read denied")
            return real_read_text(self, *a, **kw)

        with patch.object(Path, "read_text", _deny_sm):
            _, d_un = _rebuild_clients(state_dir)
            for _ in range(repeat_count):
                rf = d_un.post("/api/stop", headers=USER_HDR)
                assert rf.status_code == 503, (repeat_count, rf.text)

        _, d2 = _rebuild_clients(state_dir)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403, repeat_count
        sm_after = json.loads((state_dir / "v4_safe_mode.json").read_text(encoding="utf-8"))
        assert sm_after["active"] is True, (repeat_count, sm_after)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, repeat_count


def test_r23_late_health_or_pending_read_failure_after_fresh_gen2_preserves_ack(tmp_path: Path):
    real_read_text = Path.read_text
    for target_file in ("stop_health.json", "stop_pending.json"):
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r23_late_read_{target_file}")
        assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
        uk = _load_or_make_user_key(state_dir)
        g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})

        def _deny_health(self, *a, **kw):
            if self.name == "stop_health.json":
                raise PermissionError(13, "health read denied")
            return real_read_text(self, *a, **kw)

        with patch.object(Path, "read_text", _deny_health):
            rh = desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
        assert rh.status_code == 503, (target_file, rh.text)
        sp1 = json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))
        pend_sup_id = sp1["sup_id"]
        assert sp1.get("sup_rev", 0) == 0 and sp1.get("supersede_active_grant") is True and pend_sup_id, sp1

        orig_persist = SafeModeCoordinator._persist
        armed = {"fail_next": False}

        def _arm_after_gen2_persist(self, state, _orig=orig_persist, _armed=armed):
            res = _orig(self, state)
            if state.get("generation") == 2:
                _armed["fail_next"] = True
            return res

        def _maybe_deny_target(self, *a, _armed=armed, _target=target_file, **kw):
            if _armed["fail_next"] and self.name == _target:
                _armed["fail_next"] = False
                raise PermissionError(13, f"late {_target} read denied")
            return real_read_text(self, *a, **kw)

        with patch.object(SafeModeCoordinator, "_persist", _arm_after_gen2_persist), patch.object(Path, "read_text", _maybe_deny_target):
            r2 = desktop.post("/api/stop", headers=USER_HDR)
        assert r2.status_code == 503 and r2.json()["safe_mode"]["generation"] == 2, (target_file, r2.text)

        if target_file == "stop_health.json":
            sp2 = json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))
            assert sp2["reason"] == "stop_health_unreadable", sp2
            assert sp2.get("sup_rev") == 4 and not sp2.get("supersede_active_grant"), sp2
            assert pend_sup_id in sp2.get("acks_sup_ids", []), sp2

        g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
        _, d2 = _rebuild_clients(state_dir)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403, target_file
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 200, target_file
