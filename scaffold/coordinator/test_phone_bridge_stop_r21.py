"""Round 21 regressions: unstamped drain preservation on inactive/schema-errored safe-mode snapshots, causal sup_id acks for rev-0 supersessions, and strict sup_id/acks_sup_ids validation."""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN, _make_app_and_clients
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


def test_r21_inactive_or_corrupt_safe_mode_valid_drains_survive_failed_clear_stop(tmp_path: Path):
    for inactive in (True, False):
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r21_unstamped_{inactive}")
        assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
        assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

        sm_path = state_dir / "v4_safe_mode.json"
        obj = json.loads(sm_path.read_text(encoding="utf-8"))
        obj.update(
            generation=2,
            active=not inactive,
            night_jobs_paused=not inactive,
            drain_errors=[{"lease_id": "new-lease", "error": "busy"}],
        )
        if not inactive:
            obj["reason"] = False
        sm_path.write_text(json.dumps(obj), encoding="utf-8")

        _, d2 = _rebuild_clients(state_dir)
        with patch.object(Membrane, "clear_stop", side_effect=OSError("clear mem fault")):
            r_clr = d2.post("/api/system/clear-stop", headers=USER_HDR, json={})
        assert r_clr.status_code == 503, (inactive, r_clr.text)
        assert "new-lease" in (state_dir / "stop_health.json").read_text(encoding="utf-8")
        assert "new-lease" in (state_dir / "stop_pending.json").read_text(encoding="utf-8")

        _, d3 = _rebuild_clients(state_dir)
        r_stop = d3.post("/api/stop", headers=USER_HDR)
        assert r_stop.status_code == 503 and any("safe_mode_drain[new-lease]: busy" in e for e in r_stop.json()["errors"]), (inactive, r_stop.text)

        r_ok = d3.post("/api/system/clear-stop", headers=USER_HDR, json={})
        assert r_ok.status_code == 200, (inactive, r_ok.text)
        assert d3.post("/api/stop", headers=USER_HDR).status_code == 200


def test_r21_non_global_stops_with_unreadable_pending_and_sm_block_interrupted_gen2_grant(tmp_path: Path):
    real_read_text = Path.read_text
    routes = (
        ("harmonia", "/api/harmonia/override", {"kind": "stop"}),
        ("voice", "/api/voice/command", {"text": "stop", "from_voice": False}),
        ("barge", "/api/voice/barge-in", {}),
    )
    for name, route, body in routes:
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r21_ng_{name}")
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
        assert r2.status_code == 200 and r2.json()["safe_mode"]["generation"] == 2, (name, r2.text)
        assert json.loads(captured["pending"])["entering_generation_min"] == 2

        (state_dir / "stop_pending.json").write_text(captured["pending"], encoding="utf-8")
        (state_dir / "stop_health.json").write_text(captured["health"], encoding="utf-8")
        uk = _load_or_make_user_key(state_dir)
        g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})

        def _deny_sm_and_pend(self, *a, **kw):
            if self.name in ("v4_safe_mode.json", "stop_pending.json"):
                raise PermissionError(13, "denied")
            return real_read_text(self, *a, **kw)

        with patch.object(Path, "read_text", _deny_sm_and_pend):
            _, d_ng = _rebuild_clients(state_dir)
            rng = d_ng.post(route, headers=USER_HDR, json=body)
        assert rng.status_code == 503, (name, rng.text)

        _, d2 = _rebuild_clients(state_dir)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 403, name
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, name


def test_r21_fresh_gen2_with_health_persist_failure_after_rev0_supersession_accepts_g2(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r21_rev0_ack")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})

    real_stat = Path.stat
    real_replace = os.replace
    real_read_text = Path.read_text

    def _deny_pend_stat_once(self, *a, **kw):
        if self.name == "stop_pending.json":
            raise PermissionError(13, "pend stat denied")
        return real_stat(self, *a, **kw)

    with patch.object(Path, "stat", _deny_pend_stat_once):
        rh = desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"})
    assert rh.status_code == 503, rh.text
    sh1 = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    assert sh1.get("sup_rev", 0) == 0 and sh1.get("supersede_active_grant") is True and sh1.get("sup_id"), sh1

    def _deny_health_replace(src, dst, *a, **kw):
        if Path(dst).name == "stop_health.json":
            raise PermissionError("health replace denied")
        return real_replace(src, dst, *a, **kw)

    with patch("os.replace", _deny_health_replace):
        r2 = desktop.post("/api/stop", headers=USER_HDR)
    assert r2.status_code == 503 and r2.json()["safe_mode"]["generation"] == 2, r2.text
    sp2 = json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))
    assert sp2["reason"] == "persist_failed" and sp2["sup_rev"] == 4 and sh1["sup_id"] in sp2.get("acks_sup_ids", []), sp2

    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403

    # Second Harmonia STOP after gen-2 with stop_pending.json unreadable must mint a new sup_id and block G2.
    _, d2_check = _rebuild_clients(state_dir)
    assert d2_check.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2}).status_code == 200

    # Repeat fresh gen-2 + failed health persist, then trigger a newer rev-0 Harmonia STOP to confirm G2 is blocked.
    _, d3, _, _, sd3 = _make_app_and_clients(tmp_path, "r21_rev0_second_ng")
    assert d3.post("/api/stop", headers=USER_HDR).status_code == 200
    with patch.object(Path, "stat", _deny_pend_stat_once):
        assert d3.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    with patch("os.replace", _deny_health_replace):
        r3 = d3.post("/api/stop", headers=USER_HDR)
    assert r3.status_code == 503 and r3.json()["safe_mode"]["generation"] == 2, r3.text
    uk3 = _load_or_make_user_key(sd3)
    g3_2 = uk3.sign_grant({"op": "exit_safe_mode", "generation": 2})
    with patch.object(
        Path,
        "read_text",
        lambda self, *a, **kw: (_ for _ in ()).throw(PermissionError(13, "pend read denied"))
        if self.name == "stop_pending.json"
        else real_read_text(self, *a, **kw),
    ):
        assert d3.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    _, d3b = _rebuild_clients(sd3)
    assert d3b.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g3_2}).status_code == 403
    assert d3b.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r21_malformed_sup_id_and_acks_sup_ids_fail_closed(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r21_bad_sup_fields")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})

    bad_cases = (
        ("stop_health.json", "sup_id", 123),
        ("stop_health.json", "sup_id", True),
        ("stop_health.json", "sup_id", "ZZZZ"),
        ("stop_health.json", "sup_id", "a" * 65),
        ("stop_health.json", "acks_sup_ids", "abc"),
        ("stop_health.json", "acks_sup_ids", [None]),
        ("stop_health.json", "acks_sup_ids", [""]),
        ("stop_health.json", "acks_sup_ids", [False]),
        ("stop_health.json", "acks_sup_ids", ["a" * 65]),
        ("stop_pending.json", "sup_id", 123),
        ("stop_pending.json", "sup_id", "ZZZZ"),
        ("stop_pending.json", "acks_sup_ids", "abc"),
        ("stop_pending.json", "acks_sup_ids", [""]),
        ("stop_pending.json", "acks_sup_ids", ["a" * 65]),
    )
    for fname, field, bad_val in bad_cases:
        sh_path = state_dir / "stop_health.json"
        sp_path = state_dir / "stop_pending.json"
        sh_doc = {"incomplete": False, "errors": [], "stage_errors": {}, "generation_floor": 1}
        if fname == "stop_health.json":
            sh_doc[field] = bad_val
            sh_path.write_text(json.dumps(sh_doc), encoding="utf-8")
            if sp_path.exists():
                sp_path.unlink()
        else:
            sh_path.write_text(json.dumps(sh_doc), encoding="utf-8")
            sp_path.write_text(json.dumps({"pending": True, "reason": "global_stop", field: bad_val}), encoding="utf-8")
        _, d_bad = _rebuild_clients(state_dir)
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403, (fname, field, bad_val)
        assert d_bad.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200, (fname, field, bad_val)
