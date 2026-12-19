"""Focus 10 Wave 1 Lane 3: B4 needs-you queue, DEC-31 quiet/night window, B15 sensor contract."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from . import needs_you_and_sensors as ns  # noqa: E402

DAY = 86400.0
T0 = 1_800_000_000.0 - (1_800_000_000.0 % DAY)  # a UTC midnight


def at(hour: float) -> float:
    return T0 + hour * 3600.0


def test_module_constants():
    assert (ns.HANDSFREE_LEVEL, ns.DATA_CLASS_MAX) == ("H3", "P0")
    assert ns.MAX_RETURN_DIGEST_ITEMS == 3 and ns.MAX_RETENTION_WINDOW_S == 300
    assert ns.VALID_NON_ACTING_DEFAULTS == ("defer", "skip", "pause")
    assert ns.VALID_STATES == ("pending", "resolved", "expired")
    assert ns.SENSOR_KINDS == ("camera", "microphone", "hand_pose", "room_sensor")
    banned = ("agpl", "affero", "mel" + "low")
    src = Path(ns.__file__).read_text(encoding="utf-8").lower()
    assert not any(b in src for b in banned)


# -- quiet / night window (DEC-31) --------------------------------------------------------------
def test_quiet_default_wraps_midnight(tmp_path):
    q = ns.NeedsYouQueue(tmp_path / "ny.db")
    assert q.get_quiet_hours() == {"start_hour": 22, "end_hour": 7}
    assert [q.is_quiet_or_night(at(h)) for h in (21.99, 22, 23.5, 0, 6.99, 7, 12)] == \
        [False, True, True, True, True, False, False]
    assert isinstance(q.is_quiet_or_night(), bool)  # default clock


def test_quiet_same_day_and_disabled(tmp_path):
    q = ns.NeedsYouQueue(tmp_path / "ny.db")
    assert q.set_quiet_hours(1, 5) == {"start_hour": 1, "end_hour": 5}
    assert [q.is_quiet_or_night(at(h)) for h in (0.5, 1, 4.99, 5, 23)] == \
        [False, True, True, False, False]
    q.set_quiet_hours(9, 9)
    assert not any(q.is_quiet_or_night(at(h)) for h in range(24))


def test_quiet_m3_validation_and_persistence(tmp_path):
    db = tmp_path / "ny.db"
    q = ns.NeedsYouQueue(db)
    with pytest.raises(PermissionError, match="M3"):
        q.set_quiet_hours(1, 5, actor="hive")
    for bad in ((True, 5), (1, False), (-1, 5), (1, 24), (1.0, 5), ("1", 5)):
        with pytest.raises(ValueError):
            q.set_quiet_hours(*bad)
    assert q.get_quiet_hours() == {"start_hour": 22, "end_hour": 7}
    q.set_quiet_hours(23, 6)
    assert ns.NeedsYouQueue(db).get_quiet_hours() == {"start_hour": 23, "end_hour": 6}


# -- needs-you queue (B4) -----------------------------------------------------------------------
def test_enqueue_and_validation(tmp_path):
    q = ns.NeedsYouQueue(tmp_path / "ny.db")
    item = q.enqueue("i1", mission_id="m1", question="Ship it?", now_utc=T0)
    assert item == {"item_id": "i1", "mission_id": "m1", "question": "Ship it?",
                    "default_action": "defer", "state": "pending", "decision": None,
                    "created_utc": T0, "expires_utc": T0 + DAY, "resolved_utc": None, "urgent": False}
    assert q.list_items() == [item]
    with pytest.raises(ValueError, match="duplicate"):
        q.enqueue("i1", mission_id="m1", question="again?", now_utc=T0)
    for kw in ({"item_id": ""}, {"mission_id": ""}, {"question": " "}):
        args = {"item_id": "i2", "mission_id": "m1", "question": "q?", **kw}
        with pytest.raises(ValueError):
            q.enqueue(args.pop("item_id"), **args, now_utc=T0)
    for acting in ("approve", "proceed", "send", ""):  # an acting default is never allowed
        with pytest.raises(ValueError, match="non-acting"):
            q.enqueue("i2", mission_id="m1", question="q?", default_action=acting, now_utc=T0)
    for bad in (0, -1):
        with pytest.raises(ValueError):
            q.enqueue("i2", mission_id="m1", question="q?", expires_in_s=bad, now_utc=T0)
    assert [i["item_id"] for i in q.list_items()] == ["i1"]


def test_expiry_never_acts(tmp_path):
    q = ns.NeedsYouQueue(tmp_path / "ny.db")
    q.enqueue("a", mission_id="m", question="q?", default_action="skip", expires_in_s=10, now_utc=T0)
    q.enqueue("b", mission_id="m", question="q?", default_action="pause", expires_in_s=20, now_utc=T0)
    q.enqueue("c", mission_id="m", question="q?", expires_in_s=1000, now_utc=T0)
    assert q.expire_due(now_utc=T0 + 9)["expired_count"] == 0
    out = q.expire_due(now_utc=T0 + 20)
    assert out == {"expired_count": 2, "expired_ids": ["a", "b"], "acted_count": 0, "now_utc": T0 + 20}
    expired = {i["item_id"]: i for i in q.list_items("expired")}
    assert {k: v["decision"] for k, v in expired.items()} == {"a": "skip", "b": "pause"}
    assert all(v["decision"] in ns.VALID_NON_ACTING_DEFAULTS for v in expired.values())
    assert [i["item_id"] for i in q.list_items("pending")] == ["c"]
    assert q.expire_due(now_utc=T0 + 20)["expired_count"] == 0  # idempotent
    with pytest.raises(ValueError):
        q.list_items("bogus")


def test_return_digest_cap_priority_and_marker(tmp_path):
    q = ns.NeedsYouQueue(tmp_path / "ny.db")
    for n in range(5):
        q.enqueue(f"n{n}", mission_id="m", question="q?", now_utc=T0 + n)
    q.enqueue("urgent", mission_id="m", question="q?", urgent=True, now_utc=T0 + 10)
    q.enqueue("stale", mission_id="m", question="q?", expires_in_s=1, now_utc=T0)
    d = q.return_digest(now_utc=at(12))
    assert [i["item_id"] for i in d["items"]] == ["urgent", "n0", "n1"]
    assert d["total_pending"] == 6 and d["deferred_count"] == 3  # stale one expired, not shown
    assert d["quiet_active"] is False and d["end_marker"] == "End of return digest."
    assert q.list_items("expired")[0]["item_id"] == "stale"
    for limit in (99, 3, 4):
        assert len(q.return_digest(now_utc=at(12), limit=limit)["items"]) == 3
    assert len(q.return_digest(now_utc=at(12), limit=2)["items"]) == 2
    for limit in (0, -5):
        assert len(q.return_digest(now_utc=at(12), limit=limit)["items"]) == 1
    assert q.return_digest(now_utc=at(23))["quiet_active"] is True


def test_empty_digest(tmp_path):
    d = ns.NeedsYouQueue(tmp_path / "ny.db").return_digest(now_utc=at(12))
    assert d["items"] == [] and d["total_pending"] == 0 and d["deferred_count"] == 0
    assert d["end_marker"] == "End of return digest."


def test_resolve_m3_and_persistence(tmp_path):
    db = tmp_path / "ny.db"
    q = ns.NeedsYouQueue(db)
    q.enqueue("i1", mission_id="m", question="q?", now_utc=T0)
    with pytest.raises(PermissionError, match="M3"):
        q.resolve("i1", decision="yes", actor="hive", now_utc=T0 + 1)
    with pytest.raises(ValueError):
        q.resolve("i1", decision="", now_utc=T0 + 1)
    with pytest.raises(KeyError):
        q.resolve("nope", decision="yes", now_utc=T0 + 1)
    assert q.list_items("pending")[0]["decision"] is None
    done = q.resolve("i1", decision="yes, ship", now_utc=T0 + 5)
    assert (done["state"], done["decision"], done["resolved_utc"]) == ("resolved", "yes, ship", T0 + 5)
    with pytest.raises(ValueError, match="not pending"):
        q.resolve("i1", decision="no", now_utc=T0 + 6)
    q.enqueue("i2", mission_id="m", question="q?", expires_in_s=1, now_utc=T0)
    q.expire_due(now_utc=T0 + 2)
    with pytest.raises(ValueError, match="not pending"):
        q.resolve("i2", decision="yes", now_utc=T0 + 3)
    reopened = ns.NeedsYouQueue(db)
    assert reopened.list_items("resolved") == [done]
    assert reopened.list_items("expired")[0]["decision"] == "defer"
    assert reopened.expire_due(now_utc=T0 + 10 * DAY)["expired_count"] == 0  # resolved never expires


# -- sensor privacy contract (B15) --------------------------------------------------------------
def test_sensor_defaults_all_off(tmp_path):
    path = tmp_path / "sensors.json"
    s = ns.SensorContract(path).status()
    assert set(s["sensors"]) == set(ns.SENSOR_KINDS)
    for cfg in s["sensors"].values():
        assert cfg == {"enabled": False, "ram_only": True, "retention_window_s": 0,
                       "hosted_egress_allowed": False, "keep_non_locked_speaker": False}
    assert s["indicator_visible"] is False and s["active_processes"] == []
    assert s["last_kill_switch_utc"] is None and s["audit_count"] == 0
    assert not path.exists()  # reading status writes nothing


def test_set_sensor_m3_retention_and_indicator(tmp_path):
    sc = ns.SensorContract(tmp_path / "sensors.json")
    with pytest.raises(PermissionError, match="M3"):
        sc.set_sensor("camera", enabled=True, actor="hive")
    with pytest.raises(ValueError):
        sc.set_sensor("lidar", enabled=True)
    for bad in (-1, 301, True, 1.5, "10"):
        with pytest.raises(ValueError):
            sc.set_sensor("camera", enabled=True, retention_window_s=bad)
    with pytest.raises(ValueError):
        sc.set_sensor("camera", enabled=1)
    assert sc.status()["audit_count"] == 0 and sc.status()["indicator_visible"] is False

    s = sc.set_sensor("camera", enabled=True, retention_window_s=300)
    cam = s["sensors"]["camera"]
    assert cam == {"enabled": True, "ram_only": True, "retention_window_s": 300,
                   "hosted_egress_allowed": False, "keep_non_locked_speaker": False}
    assert s["indicator_visible"] is True and s["audit_count"] == 1
    sc.set_sensor("microphone", enabled=True)
    assert sc.set_sensor("camera", enabled=False)["indicator_visible"] is True  # mic still on
    assert sc.set_sensor("microphone", enabled=False)["indicator_visible"] is False
    assert sc.audit()["pass"] is True


def test_audit_log_is_bounded(tmp_path):
    path = tmp_path / "sensors.json"
    sc = ns.SensorContract(path)
    for n in range(205):
        sc.set_sensor("hand_pose", enabled=bool(n % 2))
    assert sc.status()["audit_count"] == 200
    assert len(json.loads(path.read_text(encoding="utf-8"))["audit_log"]) == 200


def test_kill_switch_atomic_and_m3(tmp_path):
    path = tmp_path / "sensors.json"
    sc = ns.SensorContract(path)
    for kind in ns.SENSOR_KINDS:
        sc.set_sensor(kind, enabled=True, retention_window_s=60)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["active_processes"] = [{"pid": 4242, "kind": "camera"}]
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert sc.audit()["pass"] is False and sc.audit()["active_process_count"] == 1
    with pytest.raises(PermissionError, match="M3"):
        sc.kill_switch(actor="hive")
    assert sc.status()["indicator_visible"] is True  # refused kill changed nothing

    out = sc.kill_switch(now_utc=T0)
    assert out["killed"] is True and out["last_kill_switch_utc"] == T0
    assert all(not c["enabled"] and c["retention_window_s"] == 0 for c in out["sensors"].values())
    assert out["indicator_visible"] is False and out["active_processes"] == []
    assert json.loads(path.read_text(encoding="utf-8"))["audit_log"][-1] == \
        {"ts_utc": T0, "event": "kill_switch", "reason": "user_kill_switch"}
    assert sc.audit()["pass"] is True
    assert ns.SensorContract(tmp_path / "fresh.json").kill_switch(now_utc=T0)["killed"] is True


def test_hosted_egress_always_blocked(tmp_path):
    sc = ns.SensorContract(tmp_path / "sensors.json")
    sc.set_sensor("camera", enabled=True)
    for kind in (*ns.SENSOR_KINDS, "lidar", ""):
        assert sc.check_hosted_egress(kind) == \
            {"allowed": False, "kind": kind, "rule_id": "B15.no_hosted_sensor_egress"}


def test_filter_speaker_frame(tmp_path):
    sc = ns.SensorContract(tmp_path / "sensors.json")
    assert sc.filter_speaker_frame(speaker_locked=False, payload=b"pcm") == \
        {"kept": False, "payload": None, "rule_id": "B15.non_locked_speaker_dropped"}
    assert sc.filter_speaker_frame(speaker_locked=True, payload=b"pcm") == \
        {"kept": True, "payload": b"pcm", "rule_id": "B15.locked_speaker_ram_only"}
    assert sc.filter_speaker_frame(speaker_locked=None, payload=b"pcm")["kept"] is False
    assert not (tmp_path / "sensors.json").exists()  # frames never touch disk


def test_audit_integrity(tmp_path):
    path = tmp_path / "sensors.json"
    sc = ns.SensorContract(path)
    assert sc.audit() == {"pass": True, "any_enabled": False, "indicator_visible": False,
                          "indicator_consistent": True, "active_process_count": 0, "disk_writes": 0,
                          "outbound_sockets": 0, "hosted_egress_blocked": True,
                          "non_locked_speaker_dropped": True}
    sc.set_sensor("room_sensor", enabled=True)
    good = json.loads(path.read_text(encoding="utf-8"))
    assert sc.audit()["pass"] is True and sc.audit()["any_enabled"] is True

    def tampered(mutate) -> dict:
        state = json.loads(json.dumps(good))
        mutate(state)
        path.write_text(json.dumps(state), encoding="utf-8")
        return sc.audit()

    hidden = tampered(lambda s: s.update(indicator_visible=False))  # sensor on, light off
    assert hidden["pass"] is False and hidden["indicator_consistent"] is False
    for field, value in (("hosted_egress_allowed", True), ("keep_non_locked_speaker", True),
                         ("ram_only", False)):
        assert tampered(lambda s: s["sensors"]["camera"].update({field: value}))["pass"] is False
    # the next user write restores the immutable fields
    tampered(lambda s: s["sensors"]["camera"].update(hosted_egress_allowed=True))
    sc.set_sensor("camera", enabled=False)
    assert sc.status()["sensors"]["camera"]["hosted_egress_allowed"] is False
    assert sc.audit()["pass"] is True


def test_sensor_state_persists_atomically(tmp_path):
    path = tmp_path / "nested" / "sensors.json"
    ns.SensorContract(path).set_sensor("microphone", enabled=True, retention_window_s=30)
    again = ns.SensorContract(path).status()
    assert again["sensors"]["microphone"]["enabled"] is True
    assert again["sensors"]["microphone"]["retention_window_s"] == 30
    assert again["indicator_visible"] is True and again["audit_count"] == 1
    assert [p.name for p in path.parent.iterdir()] == ["sensors.json"]  # no temp file left behind
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):  # corrupt state fails closed instead of resetting silently
        ns.SensorContract(path).status()
    # Non-dict JSON and sensors:null fail with ValueError (never AttributeError/TypeError).
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupt sensor state"):
        ns.SensorContract(path).status()
    path.write_text('{"sensors": null}', encoding="utf-8")
    with pytest.raises(ValueError, match="corrupt sensor state"):
        ns.SensorContract(path).audit()
    # Kill switch recovers corrupt state atomically to all-off default.
    path.write_text("{not json", encoding="utf-8")
    recovered = ns.SensorContract(path).kill_switch(actor="user", reason="recover_test", now_utc=T0)
    assert recovered["killed"] is True and recovered["recovered_from_corrupt"] is True
    assert recovered["indicator_visible"] is False
    assert ns.SensorContract(path).audit()["pass"] is True
    # Tampered egress/speaker flags are accurately reflected in audit().
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["sensors"]["camera"]["hosted_egress_allowed"] = True
    raw["sensors"]["camera"]["keep_non_locked_speaker"] = True
    path.write_text(json.dumps(raw), encoding="utf-8")
    tampered_audit = ns.SensorContract(path).audit()
    assert tampered_audit["pass"] is False
    assert tampered_audit["hosted_egress_blocked"] is False
    assert tampered_audit["non_locked_speaker_dropped"] is False
    # enqueue rejects inf / overflow expires_in_s cleanly.
    q = ns.NeedsYouQueue(tmp_path / "ny_inf.sqlite")
    for bad in (float("inf"), float("-inf"), float("nan"), 10**400, "10", True, 0, -1):
        with pytest.raises(ValueError):
            q.enqueue("bad-exp", mission_id="m1", question="Q?", expires_in_s=bad)  # type: ignore[arg-type]
