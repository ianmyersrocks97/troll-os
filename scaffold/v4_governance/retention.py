"""DEC-28 / U24 30-day retention lifecycle in local SQLite.

Lifecycle: ``P07_HOLDING`` (Asphodel, default 30 days) -> ``P08_OBLIVION_QUEUE`` (Lethe) ->
``CONFIRMED_ERASED``, with ``RESTORED`` reachable from either waiting state.

- Nothing is ever erased automatically. ``advance_holding`` only moves expired holds into the
  queue; erasure needs the user, the exact confirm phrase, and an item already in the queue.
- Only the user may hold, restore or confirm. Protected owner assets are refused outright.
- This store records lifecycle state and an audit trail; it never touches the payload itself.
- No network, no paid spend.
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

try:
    from .sqlite_ledger import DEFAULT_BUSY_TIMEOUT_MS, LedgerUnavailableError, assert_local_sqlite_path
except ImportError:  # imported as a top-level module
    from sqlite_ledger import (  # type: ignore
        DEFAULT_BUSY_TIMEOUT_MS, LedgerUnavailableError, assert_local_sqlite_path)

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

STATE_HOLDING = "P07_HOLDING"
STATE_OBLIVION_QUEUE = "P08_OBLIVION_QUEUE"
STATE_RESTORED = "RESTORED"
STATE_CONFIRMED_ERASED = "CONFIRMED_ERASED"
STATES = (STATE_HOLDING, STATE_OBLIVION_QUEUE, STATE_RESTORED, STATE_CONFIRMED_ERASED)

CONFIRM_PHRASE = "CONFIRM OBLIVION"
DEFAULT_HOLD_DAYS = 30
PROTECTED_TOKENS = ("mom inc", "mom-postiz", "apps/alarm", "owner-inputs-v2", "workout_scores",
                    "/b2", "\\b2", "/b3", "\\b3", "/b4", "\\b4", "b2/", "b3/", "b4/")
_PROTECTED_SEGMENTS = frozenset(("b2", "b3", "b4"))

_COLS = ("item_id", "kind", "payload_ref", "reason", "state", "hold_days", "held_utc",
         "hold_until_utc", "queued_utc", "restored_utc", "erased_utc", "updated_utc")

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS retention_items (
    item_id        TEXT PRIMARY KEY,
    kind           TEXT NOT NULL,
    payload_ref    TEXT NOT NULL,
    reason         TEXT NOT NULL,
    state          TEXT NOT NULL CHECK (state IN {STATES!r}),
    hold_days      INTEGER NOT NULL CHECK (hold_days >= 1),
    held_utc       REAL NOT NULL,
    hold_until_utc REAL NOT NULL,
    queued_utc     REAL,
    restored_utc   REAL,
    erased_utc     REAL,
    updated_utc    REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS retention_audit (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id    TEXT NOT NULL,
    action     TEXT NOT NULL,
    actor      TEXT NOT NULL,
    from_state TEXT,
    to_state   TEXT NOT NULL,
    ts_utc     REAL NOT NULL
);
"""


def is_protected(*texts: str) -> bool:
    """True if any text names a protected owner asset (substring token or exact b2/b3/b4 segment)."""
    for text in texts:
        low = str(text or "").lower()
        norm = low.replace("\\", "/")
        if any(tok in low or tok in norm for tok in PROTECTED_TOKENS):
            return True
        if _PROTECTED_SEGMENTS.intersection(s.strip() for s in re.split(r"[\\/]", low)):
            return True
    return False


def _require_user(actor: str) -> None:
    if actor != "user":
        raise PermissionError("user_only")


class RetentionStore:
    def __init__(self, db_path: str | Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS):
        self.path = assert_local_sqlite_path(db_path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        conn = self._connect()
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise LedgerUnavailableError(f"WAL unavailable on {self.path} (got {mode})")
            conn.executescript(_SCHEMA)
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=self.busy_timeout_ms / 1000.0,
                               isolation_level=None)
        conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
        conn.execute("PRAGMA synchronous=FULL")
        return conn

    def _write(self, fn):
        """Run fn(conn) inside BEGIN IMMEDIATE; commit on success, roll back on any error."""
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                out = fn(conn)
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
            return out
        finally:
            conn.close()

    @staticmethod
    def _get(conn: sqlite3.Connection, item_id: str) -> dict | None:
        row = conn.execute(
            f"SELECT {', '.join(_COLS)} FROM retention_items WHERE item_id=?", (item_id,)).fetchone()
        return dict(zip(_COLS, row)) if row else None

    @staticmethod
    def _audit(conn, item_id: str, action: str, actor: str, frm: str | None, to: str, ts: float) -> None:
        conn.execute("INSERT INTO retention_audit(item_id, action, actor, from_state, to_state, ts_utc)"
                     " VALUES (?,?,?,?,?,?)", (item_id, action, actor, frm, to, ts))

    def hold_item(self, item_id: str, kind: str, payload_ref: str, reason: str, *,
                  actor: str = "user", hold_days: int = DEFAULT_HOLD_DAYS,
                  now_utc: float | None = None) -> dict:
        _require_user(actor)
        if not item_id:
            raise ValueError("item_id required")
        if is_protected(item_id, kind, payload_ref):
            raise PermissionError("protected_asset_refused")
        hold_days = int(hold_days)
        if hold_days < 1:
            raise ValueError("hold_days must be >= 1")
        now = time.time() if now_utc is None else float(now_utc)

        def run(conn):
            cur = self._get(conn, item_id)
            if cur and cur["state"] != STATE_RESTORED:
                raise ValueError(f"item already {cur['state']}")
            conn.execute(
                "INSERT OR REPLACE INTO retention_items(item_id, kind, payload_ref, reason, state,"
                " hold_days, held_utc, hold_until_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?)",
                (item_id, str(kind), str(payload_ref), str(reason), STATE_HOLDING, hold_days, now,
                 now + hold_days * 86400, now))
            self._audit(conn, item_id, "hold", actor, cur["state"] if cur else None, STATE_HOLDING, now)
            return self._get(conn, item_id)
        return self._write(run)

    def restore_item(self, item_id: str, *, actor: str = "user", now_utc: float | None = None) -> dict:
        _require_user(actor)
        now = time.time() if now_utc is None else float(now_utc)

        def run(conn):
            cur = self._get(conn, item_id)
            if cur is None:
                raise KeyError(f"unknown item {item_id!r}")
            if cur["state"] not in (STATE_HOLDING, STATE_OBLIVION_QUEUE):
                raise ValueError(f"cannot restore from {cur['state']}")
            conn.execute("UPDATE retention_items SET state=?, restored_utc=?, updated_utc=? WHERE item_id=?",
                         (STATE_RESTORED, now, now, item_id))
            self._audit(conn, item_id, "restore", actor, cur["state"], STATE_RESTORED, now)
            return self._get(conn, item_id)
        return self._write(run)

    def advance_holding(self, *, now_utc: float | None = None) -> dict:
        """Move expired holds into the oblivion queue. Never erases anything."""
        now = time.time() if now_utc is None else float(now_utc)

        def run(conn):
            ids = [r[0] for r in conn.execute(
                "SELECT item_id FROM retention_items WHERE state=? AND hold_until_utc<=? ORDER BY item_id",
                (STATE_HOLDING, now)).fetchall()]
            for item_id in ids:
                conn.execute("UPDATE retention_items SET state=?, queued_utc=?, updated_utc=? WHERE item_id=?",
                             (STATE_OBLIVION_QUEUE, now, now, item_id))
                self._audit(conn, item_id, "advance", "system", STATE_HOLDING, STATE_OBLIVION_QUEUE, now)
            return {"moved": ids, "moved_count": len(ids), "erased_count": 0, "now_utc": now}
        return self._write(run)

    def confirm_oblivion(self, item_id: str, *, actor: str = "user", confirm_phrase: str,
                         now_utc: float | None = None) -> dict:
        _require_user(actor)
        if confirm_phrase != CONFIRM_PHRASE:
            raise PermissionError("confirm_phrase_mismatch")
        now = time.time() if now_utc is None else float(now_utc)

        def run(conn):
            cur = self._get(conn, item_id)
            if cur is None:
                raise KeyError(f"unknown item {item_id!r}")
            if cur["state"] != STATE_OBLIVION_QUEUE:
                raise ValueError(f"not in oblivion queue (state {cur['state']})")
            if is_protected(cur["item_id"], cur["kind"], cur["payload_ref"]):
                raise PermissionError("protected_asset_refused")
            conn.execute("UPDATE retention_items SET state=?, erased_utc=?, updated_utc=? WHERE item_id=?",
                         (STATE_CONFIRMED_ERASED, now, now, item_id))
            self._audit(conn, item_id, "confirm_oblivion", actor, STATE_OBLIVION_QUEUE,
                        STATE_CONFIRMED_ERASED, now)
            return self._get(conn, item_id)
        return self._write(run)

    def get_item(self, item_id: str) -> dict | None:
        conn = self._connect()
        try:
            return self._get(conn, item_id)
        finally:
            conn.close()

    def list_items(self, state: str | None = None) -> list[dict]:
        if state is not None and state not in STATES:
            raise ValueError(f"invalid state {state!r}")
        sql = f"SELECT {', '.join(_COLS)} FROM retention_items"
        args: tuple = ()
        if state is not None:
            sql, args = sql + " WHERE state=?", (state,)
        conn = self._connect()
        try:
            return [dict(zip(_COLS, r)) for r in conn.execute(sql + " ORDER BY held_utc, item_id", args)]
        finally:
            conn.close()

    def audit_log(self, item_id: str | None = None) -> list[dict]:
        cols = ("id", "item_id", "action", "actor", "from_state", "to_state", "ts_utc")
        sql = f"SELECT {', '.join(cols)} FROM retention_audit"
        args: tuple = ()
        if item_id is not None:
            sql, args = sql + " WHERE item_id=?", (item_id,)
        conn = self._connect()
        try:
            return [dict(zip(cols, r)) for r in conn.execute(sql + " ORDER BY id", args)]
        finally:
            conn.close()


__all__ = [
    "CONFIRM_PHRASE", "DATA_CLASS_MAX", "DEFAULT_HOLD_DAYS", "HANDSFREE_LEVEL", "PROTECTED_TOKENS",
    "RetentionStore", "STATES", "STATE_CONFIRMED_ERASED", "STATE_HOLDING", "STATE_OBLIVION_QUEUE",
    "STATE_RESTORED", "is_protected",
]
