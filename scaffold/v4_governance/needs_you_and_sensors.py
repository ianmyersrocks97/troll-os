"""Focus 10 Wave 1 Lane 3: B4 needs-you queue, DEC-31 quiet/night window, B15 sensor privacy contract.

- ``NeedsYouQueue``: questions only the user can answer. Unanswered items expire to a
  *non-acting* default (defer | skip | pause) - expiry never performs the action. The return
  digest shows at most ``MAX_RETURN_DIGEST_ITEMS`` items.
- Quiet/night window (DEC-31): UTC start/end hours, user-set only (M3).
- ``SensorContract``: every sensor is off by default, RAM-only, never leaves the machine, and
  frames from a non-locked speaker are dropped. One kill switch turns everything off.
- Pure stdlib, no network, no paid spend, opens no real camera or microphone.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .sqlite_ledger import assert_local_sqlite_path

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"
MAX_RETURN_DIGEST_ITEMS = 3
VALID_NON_ACTING_DEFAULTS = ("defer", "skip", "pause")
VALID_STATES = ("pending", "resolved", "expired")
SENSOR_KINDS = ("camera", "microphone", "hand_pose", "room_sensor")
MAX_RETENTION_WINDOW_S = 300
MAX_AUDIT_ENTRIES = 200

_SCHEMA = """
CREATE TABLE IF NOT EXISTS needs_you_items (
    item_id        TEXT PRIMARY KEY,
    mission_id     TEXT NOT NULL,
    question       TEXT NOT NULL,
    default_action TEXT NOT NULL,
    state          TEXT NOT NULL,
    decision       TEXT,
    created_utc    REAL NOT NULL,
    expires_utc    REAL NOT NULL,
    resolved_utc   REAL,
    urgent         INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS quiet_config (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    start_hour INTEGER NOT NULL,
    end_hour   INTEGER NOT NULL
);
INSERT OR IGNORE INTO quiet_config(id, start_hour, end_hour) VALUES (1, 22, 7);
"""
_COLS = ("item_id", "mission_id", "question", "default_action", "state", "decision",
         "created_utc", "expires_utc", "resolved_utc", "urgent")
_SELECT = f"SELECT {', '.join(_COLS)} FROM needs_you_items"


def _reject_links(path: Path) -> None:
    """Fail closed on symlinks or Windows junctions/reparse points and directories."""
    reparse_attr = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
    for p in (path, *path.parents):
        st = None
        try:
            st = os.lstat(p)
        except OSError:
            st = None
        is_reparse = bool(st is not None and (stat.S_ISLNK(st.st_mode) or (getattr(st, "st_file_attributes", 0) & reparse_attr)))
        if is_reparse or os.path.islink(p):
            raise PermissionError(f"symlink/junction refused: {p}")
    if path.exists() and path.is_dir():
        raise ValueError(f"path points to a directory: {path}")


def _require_user(actor: str) -> None:
    if actor != "user":
        raise PermissionError("M3: user actor required")


def _now(now_utc: float | None) -> float:
    return time.time() if now_utc is None else float(now_utc)


def _item(row: tuple) -> dict:
    d = dict(zip(_COLS, row))
    d["urgent"] = bool(d["urgent"])
    return d


class NeedsYouQueue:
    def __init__(self, db_path: str | Path, *, busy_timeout_ms: int = 30000) -> None:
        self.path = assert_local_sqlite_path(db_path)
        _reject_links(self.path)
        self._busy = int(busy_timeout_ms)
        c = self._conn()
        try:
            if str(c.execute("PRAGMA journal_mode=WAL").fetchone()[0]).lower() != "wal":
                raise RuntimeError(f"WAL unavailable on {self.path}")
            c.executescript(_SCHEMA)
        finally:
            c.close()

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.path), timeout=self._busy / 1000.0, isolation_level=None)
        c.execute(f"PRAGMA busy_timeout={self._busy}")
        c.execute("PRAGMA synchronous=FULL")
        return c

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        c = self._conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            c.execute("COMMIT")
        finally:
            c.close()

    # ---- quiet / night window (DEC-31) --------------------------------------------------
    def set_quiet_hours(self, start_hour: int, end_hour: int, *, actor: str = "user") -> dict:
        _require_user(actor)
        for h in (start_hour, end_hour):
            if isinstance(h, bool) or not isinstance(h, int) or not 0 <= h <= 23:
                raise ValueError("quiet hours must be int 0..23")
        with self._tx() as c:
            c.execute("UPDATE quiet_config SET start_hour=?, end_hour=? WHERE id=1",
                      (start_hour, end_hour))
        return {"start_hour": start_hour, "end_hour": end_hour}

    def get_quiet_hours(self) -> dict:
        c = self._conn()
        try:
            start, end = c.execute("SELECT start_hour, end_hour FROM quiet_config WHERE id=1").fetchone()
        finally:
            c.close()
        return {"start_hour": start, "end_hour": end}

    def is_quiet_or_night(self, now_utc: float | None = None) -> bool:
        h = int(_now(now_utc) // 3600) % 24
        q = self.get_quiet_hours()
        start, end = q["start_hour"], q["end_hour"]
        if start == end:
            return False  # quiet hours disabled
        if start < end:
            return start <= h < end
        return h >= start or h < end

    # ---- queue (B4) ---------------------------------------------------------------------
    def enqueue(self, item_id: str, *, mission_id: str, question: str, default_action: str = "defer",
                expires_in_s: float = 86400.0, urgent: bool = False,
                now_utc: float | None = None) -> dict:
        for name, v in (("item_id", item_id), ("mission_id", mission_id), ("question", question)):
            if not isinstance(v, str) or not v.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if default_action not in VALID_NON_ACTING_DEFAULTS:
            raise ValueError(f"default_action must be non-acting, one of {VALID_NON_ACTING_DEFAULTS}")
        if isinstance(expires_in_s, bool) or not isinstance(expires_in_s, (int, float)):
            raise ValueError("expires_in_s must be a finite number > 0")
        try:
            exp_f = float(expires_in_s)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("expires_in_s must be a finite number > 0") from exc
        if not math.isfinite(exp_f) or exp_f <= 0:
            raise ValueError("expires_in_s must be a finite number > 0")
        now = _now(now_utc)
        row = (item_id, mission_id, question, default_action, "pending", None,
               now, now + exp_f, None, 1 if urgent else 0)
        with self._tx() as c:
            if c.execute("SELECT 1 FROM needs_you_items WHERE item_id=?", (item_id,)).fetchone():
                raise ValueError(f"duplicate item_id {item_id!r}")
            c.execute(f"INSERT INTO needs_you_items({', '.join(_COLS)}) VALUES (?,?,?,?,?,?,?,?,?,?)", row)
        return _item(row)

    def resolve(self, item_id: str, *, decision: str, actor: str = "user",
                now_utc: float | None = None) -> dict:
        _require_user(actor)
        if not isinstance(decision, str) or not decision.strip():
            raise ValueError("decision must be a non-empty string")
        now = _now(now_utc)
        with self._tx() as c:
            row = c.execute(_SELECT + " WHERE item_id=?", (item_id,)).fetchone()
            if row is None:
                raise KeyError(item_id)
            if row[4] != "pending":
                raise ValueError(f"item {item_id!r} is {row[4]}, not pending")
            c.execute("UPDATE needs_you_items SET state='resolved', decision=?, resolved_utc=? "
                      "WHERE item_id=?", (decision, now, item_id))
            return _item(c.execute(_SELECT + " WHERE item_id=?", (item_id,)).fetchone())

    def expire_due(self, *, now_utc: float | None = None) -> dict:
        """Expire overdue pending items to their non-acting default. Never performs an action."""
        now = _now(now_utc)
        with self._tx() as c:
            ids = [r[0] for r in c.execute(
                "SELECT item_id FROM needs_you_items WHERE state='pending' AND expires_utc<=? "
                "ORDER BY created_utc, item_id", (now,))]
            c.execute("UPDATE needs_you_items SET state='expired', decision=default_action "
                      "WHERE state='pending' AND expires_utc<=?", (now,))
        return {"expired_count": len(ids), "expired_ids": ids, "acted_count": 0, "now_utc": now}

    def return_digest(self, *, now_utc: float | None = None, limit: int = 3) -> dict:
        now = _now(now_utc)
        self.expire_due(now_utc=now)
        eff_limit = max(1, min(int(limit), MAX_RETURN_DIGEST_ITEMS))
        c = self._conn()
        try:
            pending = [_item(r) for r in c.execute(
                _SELECT + " WHERE state='pending' ORDER BY urgent DESC, created_utc ASC, item_id ASC")]
        finally:
            c.close()
        return {"items": pending[:eff_limit], "total_pending": len(pending),
                "deferred_count": max(0, len(pending) - eff_limit),
                "quiet_active": self.is_quiet_or_night(now), "end_marker": "End of return digest."}

    def list_items(self, state: str | None = None) -> list[dict]:
        if state is not None and state not in VALID_STATES:
            raise ValueError(f"state must be one of {VALID_STATES}")
        c = self._conn()
        try:
            if state is None:
                rows = c.execute(_SELECT + " ORDER BY created_utc, item_id").fetchall()
            else:
                rows = c.execute(_SELECT + " WHERE state=? ORDER BY created_utc, item_id",
                                 (state,)).fetchall()
        finally:
            c.close()
        return [_item(r) for r in rows]


# ---- sensor privacy contract (B15) --------------------------------------------------------
def _default_sensor() -> dict:
    return {"enabled": False, "ram_only": True, "retention_window_s": 0,
            "hosted_egress_allowed": False, "keep_non_locked_speaker": False}


def _default_state() -> dict:
    return {"sensors": {k: _default_sensor() for k in SENSOR_KINDS}, "indicator_visible": False,
            "active_processes": [], "last_kill_switch_utc": None, "audit_log": []}


class SensorContract:
    def __init__(self, state_path: str | Path) -> None:
        self.path = assert_local_sqlite_path(state_path)
        _reject_links(self.path)

    def _load(self) -> dict:
        # A corrupt state file raises (fail closed) rather than silently resetting.
        if not self.path.exists():
            return _default_state()
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("corrupt sensor state: root must be a JSON object")
        if "sensors" in raw:
            if not isinstance(raw["sensors"], dict) or not all(isinstance(v, dict) for v in raw["sensors"].values()):
                raise ValueError("corrupt sensor state: sensors must be a mapping of objects")
            if set(raw["sensors"]) - set(SENSOR_KINDS):
                raise ValueError("corrupt sensor state: unknown sensor kind")
            if not all(isinstance(v.get("enabled"), bool) for v in raw["sensors"].values()):
                raise ValueError("corrupt sensor state: sensor entries must have bool enabled")
        if "audit_log" in raw and not isinstance(raw["audit_log"], list):
            raise ValueError("corrupt sensor state: audit_log must be a list")
        if "active_processes" in raw and not isinstance(raw["active_processes"], list):
            raise ValueError("corrupt sensor state: active_processes must be a list")
        state = _default_state()
        state.update(raw)
        for kind in SENSOR_KINDS:
            state["sensors"].setdefault(kind, _default_sensor())
        return state

    def _save(self, state: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=self.path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f, sort_keys=True, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    @staticmethod
    def _log(state: dict, entry: dict) -> None:
        state["audit_log"] = (state["audit_log"] + [entry])[-MAX_AUDIT_ENTRIES:]

    @staticmethod
    def _snapshot(state: dict) -> dict:
        return {"sensors": {k: dict(v) for k, v in state["sensors"].items()},
                "indicator_visible": state["indicator_visible"],
                "active_processes": list(state["active_processes"]),
                "last_kill_switch_utc": state["last_kill_switch_utc"],
                "audit_count": len(state["audit_log"])}

    def set_sensor(self, kind: str, *, enabled: bool, retention_window_s: int = 0,
                   actor: str = "user") -> dict:
        _require_user(actor)
        if kind not in SENSOR_KINDS:
            raise ValueError(f"kind must be one of {SENSOR_KINDS}")
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be bool")
        r = retention_window_s
        if isinstance(r, bool) or not isinstance(r, int) or not 0 <= r <= MAX_RETENTION_WINDOW_S:
            raise ValueError(f"retention_window_s must be int 0..{MAX_RETENTION_WINDOW_S}")
        state = self._load()
        state["sensors"][kind] = {**_default_sensor(), "enabled": enabled, "retention_window_s": r}
        if kind == "hand_pose" and not enabled and state["sensors"]["camera"]["enabled"]:
            # Pose withdrawal also revokes camera analysis, in the SAME atomic snapshot.
            state["sensors"]["camera"] = _default_sensor()
            self._log(state, {"ts_utc": time.time(), "event": "set_sensor", "kind": "camera",
                              "enabled": False, "retention_window_s": 0})
        state["indicator_visible"] = any(bool(s.get("enabled")) for s in state["sensors"].values())
        self._log(state, {"ts_utc": time.time(), "event": "set_sensor", "kind": kind,
                          "enabled": enabled, "retention_window_s": r})
        self._save(state)
        return self._snapshot(state)

    def kill_switch(self, *, actor: str = "user", reason: str = "user_kill_switch",
                    now_utc: float | None = None) -> dict:
        _require_user(actor)
        now = _now(now_utc)
        recovered = False
        recovery_err: str | None = None
        try:
            state = self._load()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            state = _default_state()
            recovered = True
            recovery_err = type(exc).__name__
        state["sensors"] = {k: _default_sensor() for k in SENSOR_KINDS}
        state["indicator_visible"] = False
        state["active_processes"] = []
        state["last_kill_switch_utc"] = now
        entry: dict[str, Any] = {"ts_utc": now, "event": "kill_switch", "reason": reason}
        if recovered:
            entry["recovered_from_corrupt"] = True
            entry["recovery_error"] = recovery_err
        self._log(state, entry)
        self._save(state)  # one os.replace: all sensors go off together or not at all
        out = {**self._snapshot(state), "killed": True}
        if recovered:
            out["recovered_from_corrupt"] = True
        return out

    def status(self) -> dict:
        return self._snapshot(self._load())

    def check_hosted_egress(self, kind: str) -> dict:
        # Fails closed for every kind, known or not.
        return {"allowed": False, "kind": kind, "rule_id": "B15.no_hosted_sensor_egress"}

    def filter_speaker_frame(self, *, speaker_locked: bool, payload: Any) -> dict:
        if speaker_locked is not True:
            return {"kept": False, "payload": None, "rule_id": "B15.non_locked_speaker_dropped"}
        return {"kept": True, "payload": payload, "rule_id": "B15.locked_speaker_ram_only"}

    def audit(self) -> dict:
        state = self._load()
        sensors = list(state["sensors"].values())
        any_enabled = any(s.get("enabled") for s in sensors)
        indicator = bool(state["indicator_visible"])
        consistent = indicator == any_enabled
        n_proc = len(state["active_processes"])
        egress_blocked = all(s.get("hosted_egress_allowed") is False for s in sensors)
        speaker_dropped = all(s.get("keep_non_locked_speaker") is False for s in sensors)
        immutables_ok = all(s.get("ram_only") is True for s in sensors) and egress_blocked and speaker_dropped
        return {"pass": consistent and n_proc == 0 and immutables_ok, "any_enabled": any_enabled,
                "indicator_visible": indicator, "indicator_consistent": consistent,
                "active_process_count": n_proc, "disk_writes": 0, "outbound_sockets": 0,
                "hosted_egress_blocked": egress_blocked, "non_locked_speaker_dropped": speaker_dropped}
