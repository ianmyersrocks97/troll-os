"""Round 19 regressions: interrupted STOP preserving unresolved lease, corrupt safe-mode snapshot unable to erase durable drains, stale safe-mode unable to resurrect completed lease, rev-0 pending-only drain survival, and sup_rev lattice preventing stranded fresh grants."""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from scaffold.coordinator.server import create_app
from scaffold.coordinator.test_phone_bridge import HIVE_TOKEN, USER_HDR, USER_TOKEN, _make_app_and_clients
from scaffold.harmonia.membrane import Membrane
from scaffold.v4_governance.safe_mode import MAX_GENERATION, SafeModeCoordinator
from scaffold.v4_governance.trust_ladder import generate_host_key, load_host_key


def _rebuild_clients(state_dir: Path, *, raise_server_exceptions: bool = True):
    app = create_app(state_dir, token=USER_TOKEN, hive_token=HIVE_TOKEN, use_dbos=False)
    return app, TestClient(app, raise_server_exceptions=raise_server_exceptions, client=("127.0.0.1", 50123))


def _load_or_make_user_key(state_dir: Path):
    kp = state_dir / "v4_keys" / "user_ed25519.key"
    kp.parent.mkdir(exist_ok=True)
    return load_host_key(kp) if kp.exists() else generate_host_key(kp)


def test_r19_interrupted_stop_after_safe_mode_persist_preserves_unresolved_lease(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r19_interrupt_sm")
    assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
    assert desktop.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
    pre_health = (state_dir / "stop_health.json").read_text(encoding="utf-8")
    had_pending = (state_dir / "stop_pending.json").exists()
    pre_pending = (state_dir / "stop_pending.json").read_text(encoding="utf-8") if had_pending else None

    orig_enter = SafeModeCoordinator.enter_safe_mode

    def _seed_b(self, *a, **kw):
        self.register_lease("lease-b", on_drain=lambda: (_ for _ in ()).throw(RuntimeError("b fail")))
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_b):
        r2 = desktop.post("/api/stop", headers=USER_HDR)
    assert r2.status_code == 503 and r2.json()["safe_mode"]["generation"] == 2, r2.text

    # Simulate crash immediately after v4_safe_mode.json persisted (before health/pending updates).
    (state_dir / "stop_health.json").write_text(pre_health, encoding="utf-8")
    if pre_pending is not None:
        (state_dir / "stop_pending.json").write_text(pre_pending, encoding="utf-8")
    elif (state_dir / "stop_pending.json").exists():
        (state_dir / "stop_pending.json").unlink()

    _, d2 = _rebuild_clients(state_dir)
    with patch.object(Membrane, "clear_stop", side_effect=OSError("membrane clear fail")):
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 503

    _, d3 = _rebuild_clients(state_dir)
    r3 = d3.post("/api/stop", headers=USER_HDR)
    assert r3.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in r3.json()["errors"]), r3.text


def test_r19_corrupt_safe_mode_snapshot_cannot_erase_durable_drains(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r19_corrupt_sm_snap")
    orig_enter = SafeModeCoordinator.enter_safe_mode

    def _seed_b(self, *a, **kw):
        self.register_lease("lease-b", on_drain=lambda: (_ for _ in ()).throw(RuntimeError("b persist")))
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_b):
        r1 = desktop.post("/api/stop", headers=USER_HDR)
    assert r1.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in r1.json()["errors"]), r1.text

    (state_dir / "v4_safe_mode.json").write_text(
        json.dumps({
            "active": True,
            "generation": 2,
            "night_jobs_paused": True,
            "drained_leases": False,
            "drain_errors": [],
        }),
        encoding="utf-8",
    )

    _, d2 = _rebuild_clients(state_dir)
    rs = d2.post("/api/stop", headers=USER_HDR)
    assert rs.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in rs.json()["errors"]), rs.text
    assert "lease-b" in (state_dir / "stop_health.json").read_text(encoding="utf-8")
    assert "lease-b" in (state_dir / "stop_pending.json").read_text(encoding="utf-8")

    with patch.object(Membrane, "clear_stop", side_effect=OSError("mem clear down")):
        assert d2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 503
    assert "lease-b" in (state_dir / "stop_health.json").read_text(encoding="utf-8")
    assert "lease-b" in (state_dir / "stop_pending.json").read_text(encoding="utf-8")

    _, d3 = _rebuild_clients(state_dir)
    r3 = d3.post("/api/stop", headers=USER_HDR)
    assert r3.status_code == 503 and any("safe_mode_drain[lease-b]:" in e for e in r3.json()["errors"]), r3.text


def test_r19_stale_safe_mode_state_does_not_resurrect_completed_lease(tmp_path: Path):
    _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, "r19_stale_sm")
    orig_enter = SafeModeCoordinator.enter_safe_mode
    calls = {"n": 0}

    def _flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("a fail once")
        return 1

    def _seed(self, *a, **kw):
        if calls["n"] == 0:
            self.register_lease("lease-a", on_drain=_flaky)
        return orig_enter(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed):
        r1 = desktop.post("/api/stop", headers=USER_HDR)
        assert r1.status_code == 503 and r1.json()["safe_mode"]["generation"] == 1, r1.text
        gen1_sm = (state_dir / "v4_safe_mode.json").read_text(encoding="utf-8")
        r2 = desktop.post("/api/stop", headers=USER_HDR)
        assert r2.status_code == 200 and r2.json()["safe_mode"]["generation"] == 2, r2.text

    # Restore only the stale generation-1 v4_safe_mode.json.
    (state_dir / "v4_safe_mode.json").write_text(gen1_sm, encoding="utf-8")
    _, d2 = _rebuild_clients(state_dir)
    r3 = d2.post("/api/stop", headers=USER_HDR)
    assert r3.status_code == 200 and r3.json()["ok"] is True and r3.json()["safe_mode"]["generation"] == 3, r3.text
    assert not any("lease-a" in e for e in r3.json()["errors"]), r3.json()


def test_r19_revision_zero_pending_only_drain_survives_clean_gen1_stop(tmp_path: Path):
    for label, pend_doc in (
        ("explicit_zero", {"pending": True, "reason": "persist_failed", "drain_rev": 0, "unresolved_drains": [{"lease_id": "pend-rev0", "error": "boom"}]}),
        ("omitted_rev", {"pending": True, "reason": "persist_failed", "unresolved_drains": [{"lease_id": "pend-rev0", "error": "boom"}]}),
    ):
        _, desktop, _, _, state_dir = _make_app_and_clients(tmp_path, f"r19_rev0_{label}")
        assert desktop.post("/api/stop", headers=USER_HDR).status_code == 200
        (state_dir / "stop_pending.json").write_text(json.dumps(pend_doc), encoding="utf-8")

        _, d2 = _rebuild_clients(state_dir)
        rs = d2.post("/api/stop", headers=USER_HDR)
        assert rs.status_code == 503 and any("safe_mode_drain[pend-rev0]:" in e for e in rs.json()["errors"]), (label, rs.text)
        assert (state_dir / "stop_pending.json").exists(), label


def test_r19_partial_persistence_does_not_strand_fresh_generation_grants(tmp_path: Path):
    orig_enter = SafeModeCoordinator.enter_safe_mode
    real_replace = os.replace
    real_open = open
    real_read_text = Path.read_text

    # Variant A: transient safe-mode read denial + pending-marker sync failure with remaining drain.
    _, da, _, _, sda = _make_app_and_clients(tmp_path, "r19_sup_pend_sync")
    ca = {"a": 0, "seeded": False}

    def _aa():
        ca["a"] += 1
        if ca["a"] == 1:
            raise RuntimeError("a once")
        return 1

    def _seed_a(self, *a, **kw):
        if not ca["seeded"]:
            ca["seeded"] = True
            self.register_lease("lease-a", on_drain=_aa)
            self.register_lease("lease-b", on_drain=lambda: (_ for _ in ()).throw(RuntimeError("b stays")))
        return orig_enter(self, *a, **kw)

    sm_reads = {"n": 0}

    def _deny_first_sm(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            sm_reads["n"] += 1
            if sm_reads["n"] == 1:
                raise PermissionError("transient sm read denied")
        return real_read_text(self, *a, **kw)

    with patch.object(SafeModeCoordinator, "enter_safe_mode", _seed_a):
        assert da.post("/api/stop", headers=USER_HDR).status_code == 503
        with patch.object(Path, "read_text", _deny_first_sm):
            def _deny_second_pend_replace(src, dst):
                if Path(dst).name == "stop_pending.json" and (sda / "stop_pending.json").exists():
                    pm_cur = json.loads((sda / "stop_pending.json").read_text(encoding="utf-8"))
                    if pm_cur.get("supersede_active_grant") is True:
                        raise PermissionError("pend sync replace denied")
                return real_replace(src, dst)
            def _deny_second_pend_open(file, mode="r", *a, **kw):
                if "w" in str(mode) and Path(str(file)).name == "stop_pending.json":
                    if (sda / "stop_pending.json").exists():
                        pm_cur = json.loads(real_read_text(sda / "stop_pending.json", encoding="utf-8"))
                        if pm_cur.get("supersede_active_grant") is True:
                            raise PermissionError("pend sync open denied")
                return real_open(file, mode, *a, **kw)
            with patch("os.replace", _deny_second_pend_replace), patch("builtins.open", _deny_second_pend_open):
                ra2 = da.post("/api/stop", headers=USER_HDR)
    assert ra2.status_code == 503 and ra2.json()["safe_mode"]["generation"] == 2, ra2.text
    uka = _load_or_make_user_key(sda)
    ga1 = uka.sign_grant({"op": "exit_safe_mode", "generation": 1})
    ga2 = uka.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, da2 = _rebuild_clients(sda)
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga1}).status_code == 403
    assert da2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": ga2}).status_code == 200

    # Variant B: stale Harmonia-superseded health + health persist failure during fresh gen-2 entry.
    _, db, _, _, sdb = _make_app_and_clients(tmp_path, "r19_sup_health_stale")
    assert db.post("/api/stop", headers=USER_HDR).status_code == 200
    sm_reads_b = {"n": 0}

    def _deny_sm_once_b(self, *a, **kw):
        if self.name == "v4_safe_mode.json":
            sm_reads_b["n"] += 1
            if sm_reads_b["n"] == 1:
                raise PermissionError("harmonia sm read denied")
        return real_read_text(self, *a, **kw)

    def _deny_health(src, dst):
        if Path(dst).name == "stop_health.json":
            raise PermissionError("health replace denied")
        return real_replace(src, dst)

    with patch.object(Path, "read_text", _deny_sm_once_b):
        assert db.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    with patch("os.replace", _deny_health):
        rb2 = db.post("/api/stop", headers=USER_HDR)
    assert rb2.status_code == 503 and rb2.json()["safe_mode"]["generation"] == 2, rb2.text
    ukb = _load_or_make_user_key(sdb)
    gb1 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 1})
    gb2 = ukb.sign_grant({"op": "exit_safe_mode", "generation": 2})
    _, db2 = _rebuild_clients(sdb)
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb1}).status_code == 403
    assert db2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gb2}).status_code == 200

    # Variant C: post-gen-2 genuine Harmonia supersession blocks G2, and malformed sup_rev blocks grants.
    _, dc, _, _, sdc = _make_app_and_clients(tmp_path, "r19_sup_genuine_and_bad")
    assert dc.post("/api/stop", headers=USER_HDR).status_code == 200
    assert dc.post("/api/stop", headers=USER_HDR).status_code == 200
    ukc = _load_or_make_user_key(sdc)
    gc2 = ukc.sign_grant({"op": "exit_safe_mode", "generation": 2})
    with patch.object(Path, "read_text", lambda self, *a, **kw: (_ for _ in ()).throw(PermissionError("deny")) if self.name == "v4_safe_mode.json" else real_read_text(self, *a, **kw)):
        assert dc.post("/api/harmonia/override", headers=USER_HDR, json={"kind": "stop"}).status_code == 503
    _, dc2 = _rebuild_clients(sdc)
    assert dc2.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gc2}).status_code == 403
    assert dc2.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200

    for bad_sr in (None, True, -1, MAX_GENERATION * 2):
        (sdc / "stop_health.json").write_text(
            json.dumps({"incomplete": False, "errors": [], "stage_errors": {}, "sup_rev": bad_sr}),
            encoding="utf-8",
        )
        _, dcb = _rebuild_clients(sdc)
        assert dcb.post("/api/system/clear-stop", headers=USER_HDR, json={"grant_envelope": gc2}).status_code == 403
        assert dcb.post("/api/system/clear-stop", headers=USER_HDR, json={}).status_code == 200
