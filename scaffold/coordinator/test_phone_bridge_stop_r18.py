"""Round 18 regressions: drain_rev freshness reconciliation after health persist failure, partial retry sync/crash variants, malformed drain_rev rejection, and transient safe-mode read denial supersession sync with remaining drains."""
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


def test_r18_completed_drain_not_resurrected_after_health_persist_failure_and_restarts(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r18_drain_rev_complete")
    orig_enter = SafeModeCoordinator.enter_safe_mode
    calls = {"n": 0}

    def _flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("first drain boom")
        return 1

    def _enter_seeded(self, *a, **kw):
        if calls["n"] == 0:
            self.register_lease("lease-a", on_drain=_flaky)
        return orig_enter(self, *a, **kw)

    real_replace = os.replace

    def _deny_health(src, dst):
        if Path(dst).name == "stop_health.json":
            raise PermissionError("health replace denied")
        return real_replace(src, dst)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _enter_seeded):
        r1 = desktop.post("/api/stop", headers=USER_HDR)
        assert r1.status_code == 503 and any("safe_mode_drain[lease-a]:" in e for e in r1.json()["errors"]), r1.text
        with patch("os.replace", _deny_health):
            r2 = desktop.post("/api/stop", headers=USER_HDR)
        assert r2.status_code == 503, r2.text

    sm = json.loads((state_dir / "v4_safe_mode.json").read_text(encoding="utf-8"))
    pm = json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))
    assert sm["generation"] == 2 and sm["drain_errors"] == [], sm
    assert pm.get("drain_rev") == 2 and not pm.get("unresolved_drains"), pm

    _, d2 = _rebuild_clients(state_dir)
    r3 = d2.post("/api/stop", headers=USER_HDR)
    assert r3.status_code == 200 and r3.json()["ok"] is True and r3.json()["incomplete"] is False, r3.text
    assert not (state_dir / "stop_pending.json").exists()

    _, d3 = _rebuild_clients(state_dir)
    r4 = d3.post("/api/stop", headers=USER_HDR)
    assert r4.status_code == 200 and r4.json()["ok"] is True and r4.json()["incomplete"] is False, r4.text


def test_r18_partial_retry_survives_health_deny_pending_sync_fail_and_interruption(tmp_path: Path):
    orig_enter = SafeModeCoordinator.enter_safe_mode
    real_replace = os.replace

    # Variant A: health replace denied during partial 2-lease retry (A succeeds, B fails).
    _, da, _, _, sda = _make_app_and_clients(tmp_path, "r18_part_health_deny")
    ca = {"a": 0, "b": 0, "seeded": False}

    def _aa():
        ca["a"] += 1
        if ca["a"] == 1:
            raise RuntimeError("a1")
        return 1

    def _ab():
        ca["b"] += 1
        if ca["b"] < 3:
            raise RuntimeError(f"b{ca['b']}")
        return 1

    def _seed_a(self, *a, **kw):
        if not ca["seeded"]:
            ca["seeded"] = True
            self.register_lease("lease-a", on_drain=_aa)
            self.register_lease("lease-b", on_drain=_ab)
        return orig_enter(self, *a, **kw)

    def _deny_health(src, dst):
        if Path(dst).name == "stop_health.json":
            raise PermissionError("health denied")
        return real_replace(src, dst)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_a):
        assert da.post("/api/stop", headers=USER_HDR).status_code == 503
        with patch("os.replace", _deny_health):
            assert da.post("/api/stop", headers=USER_HDR).status_code == 503
    _, da2 = _rebuild_clients(sda)
    ra3 = da2.post("/api/stop", headers=USER_HDR)
    assert ra3.status_code == 503, ra3.text
    assert not any("lease-a" in e for e in ra3.json()["errors"]) and any("safe_mode_drain[lease-b]:" in e for e in ra3.json()["errors"]), ra3.json()

    # Variant B: pending-marker sync fails during partial 2-lease retry.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r18_part_pend_deny")
    cb = {"a": 0, "b": 0, "seeded": False}

    def _ba():
        cb["a"] += 1
        if cb["a"] == 1:
            raise RuntimeError("ba1")
        return 1

    def _bb():
        cb["b"] += 1
        if cb["b"] < 3:
            raise RuntimeError(f"bb{cb['b']}")
        return 1

    def _seed_b(self, *a, **kw):
        if not cb["seeded"]:
            cb["seeded"] = True
            self.register_lease("lease-a", on_drain=_ba)
            self.register_lease("lease-b", on_drain=_bb)
        return orig_enter(self, *a, **kw)

    def _deny_pend_sync(src, dst):
        if Path(dst).name == "stop_pending.json":
            raise PermissionError("pending sync denied")
        return real_replace(src, dst)

    real_open = open

    def _deny_pend_open(file, mode="r", *a, **kw):
        if "w" in str(mode) and Path(str(file)).name == "stop_pending.json":
            raise PermissionError("pending fallback denied")
        return real_open(file, mode, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_b):
        assert db.post("/api/stop", headers=USER_HDR).status_code == 503
        orig_pending_raw = (sdb / "stop_pending.json").read_text(encoding="utf-8")
        with patch("os.replace", _deny_pend_sync), patch("builtins.open", _deny_pend_open):
            rb2 = db.post("/api/stop", headers=USER_HDR)
        assert rb2.status_code == 503 and "lease-a" in orig_pending_raw, rb2.text
        rb3_live = db.post("/api/stop", headers=USER_HDR)
        assert rb3_live.status_code == 200 and rb3_live.json()["ok"] is True, rb3_live.text

    # Variant C: simulated crash leaving stop_pending.json at drain_rev=1 [A,B] behind health/sm at drain_rev=2 [B].
    _, dc, _, _, sdc = _make_app_and_clients(tmp_path, "r18_crash_stale_pend")
    cc = {"a": 0, "b": 0, "seeded": False}

    def _ca():
        cc["a"] += 1
        if cc["a"] == 1:
            raise RuntimeError("ca1")
        return 1

    def _cb():
        cc["b"] += 1
        raise RuntimeError("cb fail")

    def _seed_c(self, *a, **kw):
        if not cc["seeded"]:
            cc["seeded"] = True
            self.register_lease("lease-a", on_drain=_ca)
            self.register_lease("lease-b", on_drain=_cb)
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_c):
        assert dc.post("/api/stop", headers=USER_HDR).status_code == 503
        stale_pend = (sdc / "stop_pending.json").read_text(encoding="utf-8")
        assert dc.post("/api/stop", headers=USER_HDR).status_code == 503
    (sdc / "stop_pending.json").write_text(stale_pend, encoding="utf-8")
    _, dc2 = _rebuild_clients(sdc)
    rc = dc2.post("/api/stop", headers=USER_HDR)
    assert rc.status_code == 503, rc.text
    assert not any("lease-a" in e for e in rc.json()["errors"]) and any("safe_mode_drain[lease-b]:" in e for e in rc.json()["errors"]), rc.json()

    # Variant D: malformed drain_rev in stop_pending.json and stop_health.json must block grant clear (403).
    bad_revs = [None, True, -1, MAX_GENERATION]
    for target in ("stop_pending.json", "stop_health.json"):
        for idx, bad_rev in enumerate(bad_revs):
            _, dd, _, _, sdd = _make_app_and_clients(tmp_path, f"r18_badrev_{target}_{idx}")
            assert dd.post("/api/stop", headers=USER_HDR).status_code == 200
            uk = _load_or_make_user_key(sdd)
            g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
            if target == "stop_pending.json":
                doc = {"pending": True, "reason": "voice_stop", "drain_rev": bad_rev}
            else:
                doc = {"incomplete": False, "errors": [], "stage_errors": {}, "drain_rev": bad_rev}
            (sdd / target).write_text(json.dumps(doc), encoding="utf-8")
            _, dd2 = _rebuild_clients(sdd)
            assert dd2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403
            assert dd2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200


def test_r18_transient_safe_mode_read_denial_with_remaining_drain_accepts_new_grant(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r18_sm_transient_drain")
    orig_enter = SafeModeCoordinator.enter_safe_mode
    calls = {"a": 0, "b": 0, "seeded": False}

    def _da():
        calls["a"] += 1
        if calls["a"] == 1:
            raise RuntimeError("a fail once")
        return 1

    def _db():
        calls["b"] += 1
        raise RuntimeError("b keeps failing")

    def _seed(self, *a, **kw):
        if not calls["seeded"]:
            calls["seeded"] = True
            self.register_lease("lease-a", on_drain=_da)
            self.register_lease("lease-b", on_drain=_db)
        return orig_enter(self, *a, **kw)

    real_read_text = Path.read_text
    sm_reads = {"n": 0}

    def _deny_first_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            sm_reads["n"] += 1
            if sm_reads["n"] == 1:
                raise PermissionError("transient safe_mode read denied")
        return real_read_text(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed):
        r1 = desktop.post("/api/stop", headers=USER_HDR)
        assert r1.status_code == 503 and r1.json()["safe_mode"]["generation"] == 1, r1.text
        with patch.object(Path, "read_text", _deny_first_sm):
            r2 = desktop.post("/api/stop", headers=USER_HDR)
    assert r2.status_code == 503 and r2.json()["safe_mode"]["generation"] == 2, r2.text
    assert not any("lease-a" in e for e in r2.json()["errors"]) and any("safe_mode_drain[lease-b]:" in e for e in r2.json()["errors"]), r2.json()

    sh = json.loads((state_dir / "stop_health.json").read_text(encoding="utf-8"))
    pm = json.loads((state_dir / "stop_pending.json").read_text(encoding="utf-8"))
    assert sh.get("supersede_active_grant") is False and sh.get("superseded_generation") == 1, sh
    assert not pm.get("supersede_active_grant") and pm.get("drain_rev") == 2, pm

    uk = _load_or_make_user_key(state_dir)
    g1 = uk.sign_grant({"op": "exit_safe_mode", "generation": 1})
    g2 = uk.sign_grant({"op": "exit_safe_mode", "generation": 2})

    _, d2 = _rebuild_clients(state_dir)
    assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g1}).status_code == 403
    rc2 = d2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": g2})
    assert rc2.status_code == 200, rc2.text
