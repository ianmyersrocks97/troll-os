"""Round 17 regressions: failed corrupt recovery supersession, pending metadata schema strictness, partial drain retry cleanup, in-memory exhausted max_generation reset, and transient safe-mode read denial reconciliation."""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN, _make_app_and_clients
from scaffold.v4_governance.safe_mode import MAX_GENERATION, SafeModeCoordinator
from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key


def _rebuild_clients(state_dir: Path, *, raise_server_exceptions: bool = True):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=raise_server_exceptions, client=("127.0.0.1", 50123))


def _load_or_make_user_key(state_dir: Path):
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    return load_host_key(kp) if kp.exists() else generate_host_key(kp)


def test_r17_failed_corrupt_recovery_preserves_supersession_and_blocks_consumed_grant_replay(tmp_path: Path):
    # Variant A: active gen-1 + Harmonia STOP + corrupt stop_health.json + failed unsigned clear.
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r17_corrupt_sup_a")
    rs = desktop.post("/api/stop", headers=USER_HDR)
    assert rs.status_code == 200 and rs.json()["safe_mode"]["generation"] == 1, rs.text
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert desktop.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 200
    (state_dir / "stop_health.json").write_text("{corrupt", encoding="utf-8")

    _, d2 = _rebuild_clients(state_dir)
    with patch.object(SafeModeCoordinator, "_persist", side_effect=PermissionError("sm persist denied")):
        rc_fail = d2.post("/api/system/clear-stop", headers=USER_HDR, json={})
    assert rc_fail.status_code == 503 and rc_fail.json()["error_code"] == "incomplete_stop", rc_fail.text

    _, d3 = _rebuild_clients(state_dir)
    assert d3.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403
    assert d3.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    # Variant B: consumed gen-1 + deleted v4_safe_mode.json + corrupt stop_health.json + failed unsigned clear.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r17_corrupt_sup_b")
    assert db.post("/api/stop", headers=USER_HDR).status_code == 200
    ukb = _load_or_make_user_key(sdb)
    gb1 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert db.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb1}).status_code == 200
    (sdb / "v4_safe_mode.json").unlink()
    (sdb / "stop_health.json").write_text("{corrupt", encoding="utf-8")

    _, db2 = _rebuild_clients(sdb)
    with patch.object(SafeModeCoordinator, "_persist", side_effect=PermissionError("sm persist denied")):
        rc_b_fail = db2.post("/api/system/clear-stop", headers=USER_HDR, json={})
    assert rc_b_fail.status_code == 503 and rc_b_fail.json()["error_code"] == "incomplete_stop", rc_b_fail.text

    _, db3 = _rebuild_clients(sdb)
    rs_b_blk = db3.post("/api/stop", headers=USER_HDR)
    assert rs_b_blk.status_code == 503 and not (sdb / "v4_safe_mode.json").exists(), rs_b_blk.text
    assert db3.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb1}).status_code == 403

    assert db3.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
    rs_b2 = db3.post("/api/stop", headers=USER_HDR)
    assert rs_b2.status_code == 200 and rs_b2.json()["safe_mode"]["generation"] >= 2, rs_b2.text
    assert db3.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb1}).status_code == 403


def test_r17_structurally_corrupt_pending_metadata_refuses_superseded_grant(tmp_path: Path):
    real_replace = os.replace

    def _deny_health(src, dst):
        if Path(dst).name == "stop_health.json":
            raise PermissionError("health denied")
        return real_replace(src, dst)

    malformed_pending = [
        "{}",
        '{"pending": true, "reason": "voice_stop", "superseded_generation": null}',
        '{"pending": true, "reason": "voice_stop", "generation_floor": null}',
        '{"pending": false, "reason": "voice_stop"}',
        '{"pending": true, "reason": ""}',
        '{"pending": true, "reason": "voice_stop", "unresolved_drains": [{}]}',
    ]
    for idx, raw in enumerate(malformed_pending):
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r17_pend_bad_{idx}")
        assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
        uk = _load_or_make_user_key(state_dir)
        g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
        with patch("os.replace", _deny_health):
            assert desktop.post("/api/voice/command", headers=USER_HDR, json={"text": "stop", "from_voice": False}).status_code == 503
        (state_dir / "stop_pending.json").write_text(raw, encoding="utf-8")

        _, d2 = _rebuild_clients(state_dir)
        rc = d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1})
        assert rc.status_code == 403, (idx, raw, rc.text)
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    # Also verify malformed stop_health.json (null superseded_generation) blocks superseded grant.
    _, dh, _, _, sdh = _make_app_and_clients(tmp_path, "r17_health_null_sup")
    assert dh.post("/api/stop", headers=USER_HDR).status_code == 200
    ukh = _load_or_make_user_key(sdh)
    gh1 = ukh.sign_grant({"op": "exit_safe_mode", "generation": 1})
    (sdh / "stop_health.json").write_text(
        json.dumps({"incomplete": False, "errors": [], "stage_errors": {}, "superseded_generation": None}),
        encoding="utf-8",
    )
    _, dh2 = _rebuild_clients(sdh)
    assert dh2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gh1}).status_code == 403
    assert dh2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r17_partial_drain_retry_removes_succeeded_leases_without_resurrection(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r17_partial_retry")
    orig_enter = SafeModeCoordinator.enter_safe_mode
    calls = {"a": 0, "b": 0, "seeded": False}

    def _drain_a():
        calls["a"] += 1
        if calls["a"] < 2:
            raise RuntimeError(f"a fail #{calls['a']}")
        return 1

    def _drain_b():
        calls["b"] += 1
        if calls["b"] < 3:
            raise RuntimeError(f"b fail #{calls['b']}")
        return 1

    def _enter_seeded(self, *a, **kw):
        if not calls["seeded"]:
            calls["seeded"] = True
            self.register_lease("lease-a", on_drain=_drain_a)
            self.register_lease("lease-b", on_drain=_drain_b)
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _enter_seeded):
        r1 = desktop.post("/api/stop", headers=USER_HDR)
        assert r1.status_code == 503, r1.text
        e1 = r1.json()["errors"]
        assert any("safe_mode_drain[lease-a]:" in e for e in e1) and any("safe_mode_drain[lease-b]:" in e for e in e1), e1

        r2 = desktop.post("/api/stop", headers=USER_HDR)
        assert r2.status_code == 503, r2.text
        e2 = r2.json()["errors"]
        assert not any("lease-a" in e for e in e2) and any("safe_mode_drain[lease-b]:" in e for e in e2), e2
        assert "lease-a" not in (state_dir / "stop_health.json").read_text(encoding="utf-8")
        assert "lease-a" not in (state_dir / "stop_pending.json").read_text(encoding="utf-8")

        r3 = desktop.post("/api/stop", headers=USER_HDR)
        assert r3.status_code == 200 and r3.json()["ok"] is True and r3.json()["incomplete"] is False, r3.text
        assert not (state_dir / "stop_pending.json").exists()
        assert calls["a"] == 2 and calls["b"] == 3

    # Verify restart after partial retry keeps only lease-b and never resurrects lease-a.
    _, dr, _, _, sdr = _make_app_and_clients(tmp_path, "r17_partial_retry_restart")
    calls_r = {"a": 0, "b": 0, "seeded": False}

    def _ra():
        calls_r["a"] += 1
        if calls_r["a"] < 2:
            raise RuntimeError("ra fail")
        return 1

    def _rb():
        calls_r["b"] += 1
        raise RuntimeError("rb fail")

    def _enter_r(self, *a, **kw):
        if not calls_r["seeded"]:
            calls_r["seeded"] = True
            self.register_lease("lease-a", on_drain=_ra)
            self.register_lease("lease-b", on_drain=_rb)
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _enter_r):
        assert dr.post("/api/stop", headers=USER_HDR).status_code == 503
        assert dr.post("/api/stop", headers=USER_HDR).status_code == 503
    _, dr2 = _rebuild_clients(sdr)
    r3r = dr2.post("/api/stop", headers=USER_HDR)
    assert r3r.status_code == 503, r3r.text
    e3r = r3r.json()["errors"]
    assert not any("lease-a" in e for e in e3r) and any("safe_mode_drain[lease-b]:" in e for e in e3r), e3r


def test_r17_corrupt_recovery_clears_exhausted_in_memory_max_generation(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r17_mem_ceil")
    (state_dir / "v4_safe_mode.json").write_text(
        json.dumps({
            "active": True,
            "generation": MAX_GENERATION - 1,
            "night_jobs_paused": True,
            "drain_errors": [],
        }),
        encoding="utf-8",
    )
    st = desktop.get("/api/v4/safe-mode", headers=USER_HDR)
    assert st.status_code == 200 and st.json()["generation"] == MAX_GENERATION - 1, st.text

    (state_dir / "v4_safe_mode.json").write_text("{corrupt", encoding="utf-8")
    rc = desktop.post("/api/system/clear-stop", headers=USER_HDR, json={})
    assert rc.status_code == 200, rc.text
    rec_gen = rc.json()["safe_mode"]["generation"]
    assert 0 < rec_gen < MAX_GENERATION - (1 << 20), rc.text

    rs1 = desktop.post("/api/stop", headers=USER_HDR)
    assert rs1.status_code == 200 and 0 < rs1.json()["safe_mode"]["generation"] < MAX_GENERATION, rs1.text
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
    rs2 = desktop.post("/api/stop", headers=USER_HDR)
    assert rs2.status_code == 200 and rs2.json()["safe_mode"]["generation"] < MAX_GENERATION, rs2.text


def test_r17_transient_safe_mode_read_denial_during_stop_allows_new_generation_grant(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r17_sm_transient")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 200

    real_read_text = Path.read_text
    calls = {"n": 0}

    def _deny_first_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError("transient safe_mode read denied")
        return real_read_text(self, *a, **kw)

    with patch.object(Path, "read_text", _deny_first_sm):
        rs2 = desktop.post("/api/stop", headers=USER_HDR)
    assert rs2.status_code == 200 and rs2.json()["safe_mode"]["generation"] == 2, rs2.text
    sh = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    assert sh.get("supersede_active_grant") is False and sh.get("superseded_generation") == 1, sh

    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403
    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})
    rc2 = d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2})
    assert rc2.status_code == 200, rc2.text
