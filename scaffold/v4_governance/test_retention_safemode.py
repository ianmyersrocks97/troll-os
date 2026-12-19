"""Focus 9 Wave 1 Lane 5: retention lifecycle, safe-mode drain, provenance invalidation, op tasks."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from . import provenance_invalidation as pi  # noqa: E402
from . import retention as rt  # noqa: E402
from . import safe_mode as sm  # noqa: E402
from . import trust_ladder as tl  # noqa: E402

DAY = 86400.0
T0 = 1_800_000_000.0


# -- retention (DEC-28 / U24) -----------------------------------------------------------------
def test_module_headers():
    assert (rt.HANDSFREE_LEVEL, rt.DATA_CLASS_MAX) == ("H3", "P0")
    assert (sm.HANDSFREE_LEVEL, sm.DATA_CLASS_MAX) == ("H3", "P0")
    assert (pi.HANDSFREE_LEVEL, pi.DATA_CLASS_MAX) == ("H0", "P0")
    assert rt.CONFIRM_PHRASE == "CONFIRM OBLIVION" and rt.DEFAULT_HOLD_DAYS == 30


def test_hold_30_days_then_restore(tmp_path):
    store = rt.RetentionStore(tmp_path / "ret.db")
    item = store.hold_item("note-1", "note", "store://notes/1", "user deleted", now_utc=T0)
    assert item["state"] == "P07_HOLDING" and item["hold_days"] == 30
    assert item["hold_until_utc"] == T0 + 30 * DAY
    with pytest.raises(PermissionError):
        store.hold_item("note-2", "note", "store://notes/2", "x", actor="hive", now_utc=T0)
    with pytest.raises(ValueError):
        store.hold_item("note-2", "note", "store://notes/2", "x", hold_days=0, now_utc=T0)
    with pytest.raises(ValueError):  # no silent re-hold that would reset the clock
        store.hold_item("note-1", "note", "store://notes/1", "again", now_utc=T0 + DAY)
    with pytest.raises(PermissionError):
        store.restore_item("note-1", actor="hive")
    restored = store.restore_item("note-1", now_utc=T0 + DAY)
    assert restored["state"] == "RESTORED" and restored["restored_utc"] == T0 + DAY
    assert store.get_item("note-1")["state"] == "RESTORED"
    assert store.get_item("missing") is None
    with pytest.raises(KeyError):
        store.restore_item("missing")
    # a restored item can be held again, from a fresh instance on the same file
    again = rt.RetentionStore(tmp_path / "ret.db").hold_item(
        "note-1", "note", "store://notes/1", "deleted again", hold_days=7, now_utc=T0 + 2 * DAY)
    assert again["state"] == "P07_HOLDING" and again["hold_until_utc"] == T0 + 9 * DAY


def test_advance_queues_expired_holds_with_zero_auto_erase(tmp_path):
    store = rt.RetentionStore(tmp_path / "ret.db")
    store.hold_item("old", "file", "store://f/old", "cleanup", now_utc=T0)
    store.hold_item("new", "file", "store://f/new", "cleanup", now_utc=T0 + 10 * DAY)
    early = store.advance_holding(now_utc=T0 + 29 * DAY)
    assert early["moved"] == [] and early["erased_count"] == 0
    out = store.advance_holding(now_utc=T0 + 30 * DAY)
    assert out["moved"] == ["old"] and out["moved_count"] == 1 and out["erased_count"] == 0
    assert store.get_item("old")["state"] == "P08_OBLIVION_QUEUE"
    assert store.get_item("new")["state"] == "P07_HOLDING"
    # however long it sits and however often advance runs, nothing is erased without the user
    for extra in (365, 3650):
        assert store.advance_holding(now_utc=T0 + extra * DAY)["erased_count"] == 0
    assert store.list_items("CONFIRMED_ERASED") == []
    assert [i["item_id"] for i in store.list_items("P08_OBLIVION_QUEUE")] == ["old", "new"]
    assert len(store.list_items()) == 2
    # the queue is still restorable
    assert store.restore_item("new", now_utc=T0 + 4000 * DAY)["state"] == "RESTORED"


def test_confirm_oblivion_refusals_and_success(tmp_path):
    store = rt.RetentionStore(tmp_path / "ret.db")
    store.hold_item("doomed", "file", "store://f/doomed", "cleanup", now_utc=T0)
    # cannot skip straight from P07_HOLDING
    with pytest.raises(ValueError):
        store.confirm_oblivion("doomed", confirm_phrase="CONFIRM OBLIVION", now_utc=T0 + DAY)
    assert store.get_item("doomed")["state"] == "P07_HOLDING"
    store.advance_holding(now_utc=T0 + 31 * DAY)
    with pytest.raises(PermissionError):
        store.confirm_oblivion("doomed", actor="hive", confirm_phrase="CONFIRM OBLIVION")
    for wrong in ("", "confirm oblivion", "CONFIRM OBLIVION ", "yes"):
        with pytest.raises(PermissionError):
            store.confirm_oblivion("doomed", confirm_phrase=wrong)
    with pytest.raises(KeyError):
        store.confirm_oblivion("missing", confirm_phrase="CONFIRM OBLIVION")
    assert store.get_item("doomed")["state"] == "P08_OBLIVION_QUEUE"
    done = store.confirm_oblivion("doomed", confirm_phrase="CONFIRM OBLIVION", now_utc=T0 + 32 * DAY)
    assert done["state"] == "CONFIRMED_ERASED" and done["erased_utc"] == T0 + 32 * DAY
    audit = store.audit_log("doomed")
    assert [(a["action"], a["actor"], a["to_state"]) for a in audit] == [
        ("hold", "user", "P07_HOLDING"),
        ("advance", "system", "P08_OBLIVION_QUEUE"),
        ("confirm_oblivion", "user", "CONFIRMED_ERASED"),
    ]
    with pytest.raises(ValueError):  # erased is final
        store.restore_item("doomed")
    with pytest.raises(ValueError):
        store.hold_item("doomed", "file", "store://f/doomed", "again")


@pytest.mark.parametrize("item_id,payload_ref", [
    ("x1", "D:/MOM Inc/site/index.html"),
    ("x2", "D:\\WSL\\MOM-Postiz\\data"),
    ("x3", "apps/alarm/clock.py"),
    ("x4", "b3/run.json"),
    ("x5", "D:/hive-work/b2/driver.py"),
    ("x6", "D:\\hive-work\\b4"),
    ("b2", "store://x"),
    ("b3", "store://x"),
    ("b4", "store://x"),
    ("x7", "data/workout_scores.json"),
    ("x8", "D:/owner-inputs-v2/brief.md"),
    ("apps/alarm", "store://x"),
])
def test_protected_assets_refused(tmp_path, item_id, payload_ref):
    store = rt.RetentionStore(tmp_path / "ret.db")
    with pytest.raises(PermissionError, match="protected_asset_refused"):
        store.hold_item(item_id, "file", payload_ref, "cleanup")
    assert store.list_items() == []


def test_benign_lookalike_is_allowed(tmp_path):
    store = rt.RetentionStore(tmp_path / "ret.db")
    assert store.hold_item("item-b20", "file", "store://files/item-b20", "cleanup")["state"] == "P07_HOLDING"
    assert store.hold_item("tab3", "file", "store://files/tab3-b4up.txt", "cleanup")["state"] == "P07_HOLDING"
    # the mandated "/b3" substring token deliberately over-refuses: fail closed on lookalike paths
    with pytest.raises(PermissionError, match="protected_asset_refused"):
        store.hold_item("x", "file", "store://files/b30.txt", "cleanup")


def test_retention_refuses_network_sqlite_path():
    with pytest.raises(Exception, match="sqlite path"):
        rt.RetentionStore("\\\\server\\share\\ret.db")
    with pytest.raises(Exception, match="sqlite path"):
        pi.ProvenanceInvalidationStore("\\\\server\\share\\prov.db")


# -- safe mode (U09 / T41 / §6.5) -------------------------------------------------------------
def test_safe_mode_drains_all_leases_even_when_one_callback_raises(tmp_path):
    path = tmp_path / "state" / "safe_mode.json"
    coord = sm.SafeModeCoordinator(path)
    assert coord.status()["active"] is False and coord.status()["generation"] == 0
    calls: list[str] = []

    def boom():
        calls.append("b")
        raise RuntimeError("worker hung")

    coord.register_lease("a", on_drain=lambda: calls.append("a"))
    coord.register_lease("b", on_drain=boom)
    coord.register_lease("c", on_drain=lambda: (calls.append("c"), 3)[1])
    coord.register_lease("d")  # no callback
    coord.register_lease("gone", on_drain=lambda: calls.append("gone"))
    coord.release_lease("gone")

    state = coord.enter_safe_mode(reason="user_stop", now_utc=T0)
    assert calls == ["a", "b", "c"]
    assert state["active"] is True and state["generation"] == 1
    assert state["night_jobs_paused"] is True
    assert state["drained_leases"] == ["a", "b", "c", "d"]
    assert [e["lease_id"] for e in state["drain_errors"]] == ["b"]
    assert "worker hung" in state["drain_errors"][0]["error"]
    assert state["reconciled_writes"] == 3
    assert state["entered_utc"] == T0 and state["reason"] == "user_stop"
    assert coord.active_leases() == []
    with pytest.raises(sm.SafeModeActiveError):
        coord.register_lease("late")

    # atomic persistence: a fresh instance reads the complete snapshot; no temp files left behind
    fresh = sm.SafeModeCoordinator(path)
    assert fresh.status() == state
    assert json.loads(path.read_text(encoding="utf-8")) == state
    assert [p.name for p in path.parent.iterdir()] == ["safe_mode.json"]


def test_safe_mode_exit_is_user_only_and_persists(tmp_path):
    path = tmp_path / "safe_mode.json"
    coord = sm.SafeModeCoordinator(path)
    coord.enter_safe_mode(reason="vram_pressure", actor="hive", now_utc=T0)
    assert "hive" in coord.status()["reason"]
    for actor in ("hive", "system", ""):
        with pytest.raises(PermissionError):
            coord.exit_safe_mode(actor=actor)
    assert sm.SafeModeCoordinator(path).status()["active"] is True
    out = coord.exit_safe_mode(now_utc=T0 + 60)
    assert out["active"] is False and out["night_jobs_paused"] is False
    assert out["cleared_by"] == "user" and out["cleared_utc"] == T0 + 60
    assert sm.SafeModeCoordinator(path).status() == out
    coord.register_lease("after")  # leases are allowed again
    assert coord.enter_safe_mode(now_utc=T0 + 120)["generation"] == 2


def test_safe_mode_exit_verifies_ed25519_user_grant(tmp_path):
    user = tl.generate_host_key(tmp_path / "keys" / "user.pem")
    other = tl.generate_host_key(tmp_path / "keys" / "other.pem")
    path = tmp_path / "safe_mode.json"
    coord = sm.SafeModeCoordinator(path)
    gen = coord.enter_safe_mode(now_utc=T0)["generation"]
    payload = {"op": "exit_safe_mode", "generation": gen}
    good = user.sign_grant(payload)

    def refused(exc_types, **kw):
        with pytest.raises(exc_types):
            coord.exit_safe_mode(user_verifier=user.verifier, **kw)
        assert coord.status()["active"] is True

    refused(PermissionError, require_grant=True)  # grant required, none given
    refused(PermissionError, grant_envelope=None)  # user_verifier given without grant fails closed
    with pytest.raises(PermissionError):  # grant given, no verifier
        coord.exit_safe_mode(grant_envelope=good)
    refused(tl.BadSignatureError, grant_envelope=other.sign_grant(payload))  # forged: wrong key
    refused(tl.BadSignatureError, grant_envelope={**good, "payload": {**payload, "generation": 99}})
    refused(tl.BadSignatureError, grant_envelope=user.sign_write(payload))  # wrong domain
    refused(tl.UnsignedWriteError, grant_envelope={"payload": payload, "ts": T0})
    refused(PermissionError, grant_envelope=user.sign_grant({"op": "exit_safe_mode", "generation": gen + 1}))
    refused(PermissionError, grant_envelope=user.sign_grant({"op": "grant_promotion", "generation": gen}))

    out = coord.exit_safe_mode(grant_envelope=good, user_verifier=user.verifier, require_grant=True)
    assert out["active"] is False and out["cleared_by"] == "user"
    # the old grant cannot clear a later safe-mode entry
    coord.enter_safe_mode(now_utc=T0 + 10)
    refused(PermissionError, grant_envelope=good)


# -- provenance invalidation (U19 / T36) ------------------------------------------------------
def test_provenance_register_invalidate_and_project_isolation(tmp_path):
    store = pi.ProvenanceInvalidationStore(tmp_path / "prov.db")
    first = store.register_derivation("src-1", "default", "claim-1", "claim")
    assert first["status"] == "valid" and first["invalidated_utc"] is None
    assert store.register_derivation("src-1", "default", "claim-1", "claim") == first  # idempotent
    store.register_derivation("src-1", "default", "summary-1", "summary")
    store.register_derivation("src-2", "default", "claim-2", "claim")
    store.register_derivation("src-1", "other", "claim-9", "claim")
    assert len(store.list_for_source("src-1")) == 2
    assert store.list_stale() == []
    assert store.derived_status("nope") is None

    out = store.invalidate_for_forgotten("src-1", now_utc=T0)
    assert out == {"source_key": "src-1", "project_id": "default", "invalidated_count": 2,
                   "derived_ids": ["claim-1", "summary-1"]}
    st = store.derived_status("claim-1")
    assert st["status"] == "stale_source_forgotten"
    assert st["invalidated_utc"] == T0 and st["reason"] == "source_forgotten"
    assert store.derived_status("claim-2")["status"] == "valid"
    assert store.derived_status("claim-9")["status"] == "valid"  # other project untouched
    assert [r["derived_id"] for r in store.list_stale()] == ["claim-1", "summary-1"]
    assert [r["status"] for r in store.list_for_source("src-1", "other")] == ["valid"]

    # replay is a no-op; re-registering never revives a stale row
    assert store.invalidate_for_forgotten("src-1", now_utc=T0 + 5)["invalidated_count"] == 0
    assert store.register_derivation("src-1", "default", "claim-1", "claim")["status"] == "stale_source_forgotten"
    assert store.derived_status("claim-1")["invalidated_utc"] == T0

    # one stale source makes a multi-source derivation stale
    store.register_derivation("src-2", "default", "claim-1", "claim")
    assert store.derived_status("claim-1")["status"] == "stale_source_forgotten"
    assert len(store.derived_status("claim-1")["sources"]) == 2

    other = store.invalidate_for_forgotten("src-1", "other", reason="user_forget", now_utc=T0 + 9)
    assert other["derived_ids"] == ["claim-9"]
    assert pi.ProvenanceInvalidationStore(tmp_path / "prov.db").derived_status("claim-9")["reason"] == "user_forget"


# -- TaskStore.record_operation_task ----------------------------------------------------------
def test_record_operation_task_round_trip_and_list_compat(tmp_path):
    from scaffold.coordinator.task_store import MODES, OPERATION_KINDS, TaskStore

    assert OPERATION_KINDS == ("stage6", "v4_route", "learning", "retention")
    ts = TaskStore(tmp_path / "state")
    try:
        photo = ts.create_task(goal="Resize photos")
        batch = ts.create_task(kind="batch")
        with pytest.raises(ValueError):  # photo|batch validation on create_task is unchanged
            ts.create_task(kind="retention")

        rec = ts.record_operation_task(kind="retention", goal="Hold 3 items for 30 days",
                                       summary={"held": 3, "ids": ["a", "b", "c"]})
        assert rec["v"] == 1 and rec["rev"] == 1 and rec["kind"] == "retention"
        assert rec["mode"] == "do" and rec["role_id"] == "plan" and rec["tile_id"] is None
        assert rec["summary"] == {"held": 3, "ids": ["a", "b", "c"]}
        assert rec["inputs"] == {"files": [], "params": {}}
        assert rec["outputs"] == [] and rec["authorized"] == [] and rec["run"] is None
        assert rec["recovery"] == {"mode": "do", "step": "recorded", "version": 1}
        assert [(e["seq"], e["kind"]) for e in rec["events"]] == [(1, "recorded")]
        assert rec["presenter"] == ts.roles.get_presenter()
        assert ts.get_task(rec["id"]) == rec

        for kind in OPERATION_KINDS:
            for mode in MODES:
                assert ts.record_operation_task(kind=kind, goal="op", mode=mode)["mode"] == mode
        with pytest.raises(ValueError):
            ts.record_operation_task(kind="photo", goal="x")
        with pytest.raises(ValueError):
            ts.record_operation_task(kind="stage6", goal="x", mode="yolo")
        with pytest.raises(Exception):
            ts.record_operation_task(kind="stage6", goal="x", role_id="no-such-role")

        listed = ts.list_tasks()
        assert len(listed) == 3 + len(OPERATION_KINDS) * len(MODES)
        ids = {t["id"] for t in listed}
        assert {photo["id"], batch["id"], rec["id"]} <= ids
        # the stop/pause sweep the server runs over every task tolerates operation records
        assert [t["id"] for t in listed if (t.get("run") or {}).get("state") == "running"] == []
        assert not ts.is_revoked(rec)
    finally:
        ts.close()

    reopened = TaskStore(tmp_path / "state")
    try:
        assert reopened.get_task(rec["id"]) == rec
    finally:
        reopened.close()


def test_retention_windows_backslash_and_oblivion_recheck_protected(tmp_path):
    import sqlite3

    bad_win = r"D:\repo\apps\alarm\clock.py"
    assert rt.is_protected(bad_win) is True
    store = rt.RetentionStore(tmp_path / "ret_win.db")
    with pytest.raises(PermissionError, match="protected_asset_refused"):
        store.hold_item("win-alarm", "note", bad_win, "try hold", now_utc=T0)

    # Even if a DB row is tampered into P08_OBLIVION_QUEUE with a protected payload_ref, confirm_oblivion refuses.
    store.hold_item("ok-item", "note", "store://notes/ok", "old", now_utc=T0)
    store.advance_holding(now_utc=T0 + 31 * DAY)
    conn = sqlite3.connect(str(tmp_path / "ret_win.db"))
    try:
        conn.execute("UPDATE retention_items SET payload_ref=? WHERE item_id=?", (bad_win, "ok-item"))
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(PermissionError, match="protected_asset_refused"):
        store.confirm_oblivion("ok-item", confirm_phrase="CONFIRM OBLIVION", now_utc=T0 + 32 * DAY)


def test_operation_task_update_revoke_and_photo_ops_refused(tmp_path):
    from scaffold.coordinator.task_store import TaskStore

    ts = TaskStore(tmp_path / "state_ops")
    try:
        rec = ts.record_operation_task(kind="retention", goal="Initial op")
        updated = ts.update_task(rec["id"], goal="Renamed op")
        assert updated["goal"] == "Renamed op"
        revoked = ts.revoke_task(rec["id"])
        assert revoked["id"] == rec["id"]

        for fn in (
            lambda: ts.add_input_bytes(rec["id"], "a.jpg", b"abc"),
            lambda: ts.prepare_batch_run(rec["id"]),
            lambda: ts.create_tile_from_task(rec["id"], "my-tile"),
        ):
            with pytest.raises(ValueError):
                fn()
    finally:
        ts.close()
