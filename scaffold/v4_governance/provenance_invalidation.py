"""U19 / T36 downstream claim/provenance invalidation in local SQLite.

When a source is forgotten, everything derived from it in the same project is marked
``stale_source_forgotten``. Re-registering a derivation is idempotent and never revives a stale
row: the source it came from is still gone.
No network, no paid spend.
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

try:
    from .sqlite_ledger import DEFAULT_BUSY_TIMEOUT_MS, LedgerUnavailableError, assert_local_sqlite_path
except ImportError:  # imported as a top-level module
    from sqlite_ledger import (  # type: ignore
        DEFAULT_BUSY_TIMEOUT_MS, LedgerUnavailableError, assert_local_sqlite_path)

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P0"

STATUS_VALID = "valid"
STATUS_STALE = "stale_source_forgotten"

_COLS = ("source_key", "project_id", "derived_id", "derived_kind", "status", "registered_utc",
         "invalidated_utc", "reason")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS derivations (
    source_key      TEXT NOT NULL,
    project_id      TEXT NOT NULL,
    derived_id      TEXT NOT NULL,
    derived_kind    TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('valid','stale_source_forgotten')),
    registered_utc  REAL NOT NULL,
    invalidated_utc REAL,
    reason          TEXT,
    PRIMARY KEY (source_key, project_id, derived_id)
);
CREATE INDEX IF NOT EXISTS derivations_by_derived ON derivations(derived_id);
"""


class ProvenanceInvalidationStore:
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

    def _rows(self, where: str, args: tuple) -> list[dict]:
        conn = self._connect()
        try:
            return [dict(zip(_COLS, r)) for r in conn.execute(
                f"SELECT {', '.join(_COLS)} FROM derivations WHERE {where} "
                "ORDER BY source_key, project_id, derived_id", args)]
        finally:
            conn.close()

    def register_derivation(self, source_key: str, project_id: str, derived_id: str,
                            derived_kind: str) -> dict:
        if not (source_key and project_id and derived_id):
            raise ValueError("source_key, project_id and derived_id are required")
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "INSERT INTO derivations(source_key, project_id, derived_id, derived_kind, status,"
                    " registered_utc) VALUES (?,?,?,?,?,?) "
                    "ON CONFLICT(source_key, project_id, derived_id) DO UPDATE SET derived_kind=excluded.derived_kind",
                    (source_key, project_id, derived_id, str(derived_kind), STATUS_VALID, time.time()))
                row = conn.execute(
                    f"SELECT {', '.join(_COLS)} FROM derivations WHERE source_key=? AND project_id=? AND derived_id=?",
                    (source_key, project_id, derived_id)).fetchone()
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
            return dict(zip(_COLS, row))
        finally:
            conn.close()

    def invalidate_for_forgotten(self, source_key: str, project_id: str = "default", *,
                                 reason: str = "source_forgotten", now_utc: float | None = None) -> dict:
        now = time.time() if now_utc is None else float(now_utc)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                ids = [r[0] for r in conn.execute(
                    "SELECT derived_id FROM derivations WHERE source_key=? AND project_id=? AND status=? "
                    "ORDER BY derived_id", (source_key, project_id, STATUS_VALID)).fetchall()]
                conn.execute(
                    "UPDATE derivations SET status=?, invalidated_utc=?, reason=? "
                    "WHERE source_key=? AND project_id=? AND status=?",
                    (STATUS_STALE, now, str(reason), source_key, project_id, STATUS_VALID))
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()
        return {"source_key": source_key, "project_id": project_id,
                "invalidated_count": len(ids), "derived_ids": ids}

    def derived_status(self, derived_id: str) -> dict | None:
        """Aggregate over every source of a derived item: stale if any source was forgotten."""
        rows = self._rows("derived_id=?", (derived_id,))
        if not rows:
            return None
        stale = [r for r in rows if r["status"] == STATUS_STALE]
        head = stale[0] if stale else rows[0]
        return {"derived_id": derived_id, "derived_kind": head["derived_kind"],
                "status": STATUS_STALE if stale else STATUS_VALID,
                "invalidated_utc": head["invalidated_utc"], "reason": head["reason"],
                "sources": rows}

    def list_stale(self) -> list[dict]:
        return self._rows("status=?", (STATUS_STALE,))

    def list_for_source(self, source_key: str, project_id: str = "default") -> list[dict]:
        return self._rows("source_key=? AND project_id=?", (source_key, project_id))


__all__ = ["DATA_CLASS_MAX", "HANDSFREE_LEVEL", "ProvenanceInvalidationStore", "STATUS_STALE",
           "STATUS_VALID"]
