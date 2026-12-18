"""Atomic SQLite hash-chained usage ledger + spend reservations + UTC heartbeat leases.

Charter enforcement (Charter §12 / v4 §4 items 1.2 and 1.4):
- One SQLite file is the only coordination point: WAL, ``PRAGMA busy_timeout`` and a
  ``BEGIN IMMEDIATE`` taken *before* the chain tip is read, so concurrent processes serialise on
  SQLite's own lock (no external file lock). ``prev_hash TEXT NOT NULL UNIQUE`` makes a fork
  impossible at the storage layer, and ``verify_chain()`` re-proves it on read.
- Spend is reserved (max cost) before any hosted call and ends settled | released | expired.
  Every reservation carries a UNIQUE idempotency key; replays return the original row.
- Fail closed: a locked or unreadable ledger raises ``LedgerUnavailableError`` - callers must not
  make the hosted call.
- Leases use UTC wall-clock epoch seconds (never ``time.monotonic``), so a sleep/resume jump
  expires them deterministically instead of drifting.
- No network, no paid spend.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

GENESIS_HASH = "0" * 64
RESERVATION_STATES = ("reserved", "settled", "released", "expired")
DEFAULT_BUSY_TIMEOUT_MS = 30_000
DRIVE_REMOTE = 4

# Container-mounted / network-translated / UNC paths where SQLite locking is not trustworthy.
_CONTAINER_PATH_RE = re.compile(
    r"^(?:"
    r"\\\\\?\\unc\\"
    r"|//\?/unc/"
    r"|\\\\wsl(?:\$|\.localhost)?(?:\\|$)"
    r"|//wsl(?:\$|\.localhost)?(?:/|$)"
    r"|\\\\[^?.\s\\][^\\]*\\[^\\]+"
    r"|//[^?.\s/][^/]*/[^/]+"
    r"|/mnt(?:/|$)"
    r"|\\mnt(?:\\|$)"
    r"|/host_mnt(?:/|$)"
    r"|/run/desktop(?:/|$)"
    r"|/var/lib/docker(?:/|$)"
    r"|/Volumes/\."
    r")",
    re.IGNORECASE,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    seq        INTEGER PRIMARY KEY,
    prev_hash  TEXT NOT NULL UNIQUE,
    entry_hash TEXT NOT NULL UNIQUE,
    kind       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    ts_utc     REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    idempotency_key TEXT NOT NULL UNIQUE,
    purpose         TEXT NOT NULL,
    max_cost_micro  INTEGER NOT NULL CHECK (max_cost_micro >= 0),
    settled_micro   INTEGER CHECK (settled_micro >= 0),
    state           TEXT NOT NULL CHECK (state IN ('reserved','settled','released','expired')),
    created_utc     REAL NOT NULL,
    expires_utc     REAL NOT NULL,
    closed_utc      REAL
);
CREATE TABLE IF NOT EXISTS leases (
    name          TEXT PRIMARY KEY,
    owner         TEXT NOT NULL,
    generation    INTEGER NOT NULL,
    acquired_utc  REAL NOT NULL,
    heartbeat_utc REAL NOT NULL,
    expires_utc   REAL NOT NULL
);
"""


class LedgerUnavailableError(RuntimeError):
    """The ledger is locked, unreadable or on an unsafe path: refuse the spend (fail closed)."""


class BudgetExceededError(RuntimeError):
    """A reservation would push held + settled spend over the configured budget."""


class ReservationStateError(RuntimeError):
    """Illegal reservation lifecycle transition."""


def _get_drive_type(drive_root: str) -> int | None:
    if sys.platform != "win32":
        return None
    try:
        return int(ctypes.windll.kernel32.GetDriveTypeW(str(drive_root)))
    except (OSError, AttributeError):
        return None


def _windows_drive_root(path_str: str) -> str | None:
    if path_str.startswith("\\\\?\\") and len(path_str) >= 6 and path_str[5] == ":":
        return f"{path_str[4]}:\\"
    if len(path_str) >= 2 and path_str[1] == ":" and path_str[0].isalpha():
        return f"{path_str[0]}:\\"
    return None


def is_container_mounted_path(path: str | Path) -> bool:
    raw = str(path)
    if _CONTAINER_PATH_RE.match(raw):
        return True
    try:
        resolved_str = str(Path(raw).resolve(strict=False))
    except OSError:
        resolved_str = os.path.abspath(raw)
    if _CONTAINER_PATH_RE.match(resolved_str):
        return True
    if resolved_str.replace("\\", "/").lower().startswith("/mnt/"):
        return True
    drive_root = _windows_drive_root(resolved_str) or _windows_drive_root(raw)
    if drive_root is not None and _get_drive_type(drive_root) == DRIVE_REMOTE:
        return True
    return False


def assert_local_sqlite_path(path: str | Path) -> Path:
    """Fail closed if a SQLite path is UNC, /mnt/, container-mounted, or on a remote Windows drive."""
    if is_container_mounted_path(path):
        raise LedgerUnavailableError(f"refusing container-mounted or network-mounted sqlite path: {path}")
    return Path(path)


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def entry_hash(prev_hash: str, seq: int, ts_utc: float, kind: str, payload: str) -> str:
    material = f"{prev_hash}|{seq}|{ts_utc!r}|{kind}|{payload}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def usd_to_micro(usd: float) -> int:
    return int(round(float(usd) * 1_000_000))


class SqliteUsageLedger:
    def __init__(
        self,
        db_path: str | Path,
        *,
        busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS,
        budget_usd: float | None = None,
        forbid_container_paths: bool = True,
        clock: Callable[[], float] = time.time,
    ):
        if forbid_container_paths:
            assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        self.busy_timeout_ms = int(busy_timeout_ms)
        self.budget_micro = None if budget_usd is None else usd_to_micro(budget_usd)
        self._clock = clock
        self._init_schema()

    # -- connection plumbing -------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(str(self.path), timeout=self.busy_timeout_ms / 1000.0,
                                   isolation_level=None)
            conn.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
            conn.execute("PRAGMA synchronous=FULL")
            return conn
        except sqlite3.Error as exc:
            raise LedgerUnavailableError(f"ledger open failed: {exc}") from exc

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
            if str(mode).lower() != "wal":
                raise LedgerUnavailableError(f"WAL unavailable on {self.path} (got {mode})")
            conn.executescript(_SCHEMA)
        except sqlite3.Error as exc:
            raise LedgerUnavailableError(f"ledger init failed: {exc}") from exc
        finally:
            conn.close()

    def _tx(self):
        """Context manager: BEGIN IMMEDIATE (before any read), commit/rollback, fail closed."""
        ledger = self

        class _Tx:
            def __enter__(self_inner):
                self_inner.conn = ledger._connect()
                try:
                    self_inner.conn.execute("BEGIN IMMEDIATE")
                except sqlite3.Error as exc:
                    self_inner.conn.close()
                    raise LedgerUnavailableError(f"ledger locked/unreadable: {exc}") from exc
                return self_inner.conn

            def __exit__(self_inner, exc_type, exc, tb):
                try:
                    if exc_type is None:
                        self_inner.conn.execute("COMMIT")
                    else:
                        self_inner.conn.execute("ROLLBACK")
                except sqlite3.Error as err:
                    if exc_type is None:
                        raise LedgerUnavailableError(f"ledger commit failed: {err}") from err
                finally:
                    self_inner.conn.close()
                return False

        return _Tx()

    def _guard(self, fn):
        """Map raw sqlite failures on reads/writes to fail-closed refusals."""
        try:
            return fn()
        except sqlite3.Error as exc:
            raise LedgerUnavailableError(f"ledger error: {exc}") from exc

    # -- chain ---------------------------------------------------------------------------
    @staticmethod
    def _append(conn: sqlite3.Connection, ts: float, kind: str, payload: dict) -> str:
        row = conn.execute("SELECT seq, entry_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
        seq, prev = (row[0] + 1, row[1]) if row else (1, GENESIS_HASH)
        body = _canon(payload)
        digest = entry_hash(prev, seq, ts, kind, body)
        conn.execute(
            "INSERT INTO ledger(seq, prev_hash, entry_hash, kind, payload, ts_utc) VALUES (?,?,?,?,?,?)",
            (seq, prev, digest, kind, body, ts),
        )
        return digest

    def append(self, kind: str, payload: dict) -> str:
        """Append one free-form entry; returns its hash."""
        with self._tx() as conn:
            return self._append(conn, self._clock(), kind, payload)

    def entries(self) -> list[dict]:
        def run():
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT seq, prev_hash, entry_hash, kind, payload, ts_utc FROM ledger ORDER BY seq"
                ).fetchall()
            finally:
                conn.close()
            return [dict(zip(("seq", "prev_hash", "entry_hash", "kind", "payload", "ts_utc"), r)) for r in rows]
        return self._guard(run)

    def chain_report(self) -> dict:
        rows = self.entries()
        problems: list[str] = []
        prev = GENESIS_HASH
        prev_hashes: set[str] = set()
        forks = 0
        for expected_seq, r in enumerate(rows, start=1):
            if r["seq"] != expected_seq:
                problems.append(f"seq gap at {expected_seq} (found {r['seq']})")
            if r["prev_hash"] in prev_hashes:
                forks += 1
                problems.append(f"fork: duplicate prev_hash at seq {r['seq']}")
            prev_hashes.add(r["prev_hash"])
            if r["prev_hash"] != prev:
                problems.append(f"prev_hash mismatch at seq {r['seq']}")
            want = entry_hash(r["prev_hash"], r["seq"], r["ts_utc"], r["kind"], r["payload"])
            if want != r["entry_hash"]:
                problems.append(f"entry_hash mismatch at seq {r['seq']}")
            prev = r["entry_hash"]
        return {"ok": not problems, "length": len(rows), "forks": forks,
                "tip": prev, "problems": problems}

    def verify_chain(self) -> bool:
        return self.chain_report()["ok"]

    # -- reservations --------------------------------------------------------------------
    @staticmethod
    def _res(row) -> dict | None:
        if row is None:
            return None
        keys = ("idempotency_key", "purpose", "max_cost_micro", "settled_micro", "state",
                "created_utc", "expires_utc", "closed_utc")
        return dict(zip(keys, row))

    _RES_COLS = ("idempotency_key, purpose, max_cost_micro, settled_micro, state, "
                 "created_utc, expires_utc, closed_utc")

    def _spend_micro(self, conn) -> int:
        held = conn.execute(
            "SELECT COALESCE(SUM(CASE state WHEN 'reserved' THEN max_cost_micro "
            "WHEN 'settled' THEN settled_micro ELSE 0 END),0) FROM reservations").fetchone()[0]
        return int(held)

    def reserve(self, idempotency_key: str, max_cost_usd: float, purpose: str = "",
                ttl_s: float = 300.0) -> dict:
        """Reserve the MAX cost before a hosted call. Replaying a live key returns the original row."""
        if not idempotency_key:
            raise ValueError("idempotency_key required")
        cost_f = float(max_cost_usd)
        if not math.isfinite(cost_f) or cost_f < 0:
            raise ValueError(f"max_cost_usd must be finite and non-negative, got {max_cost_usd!r}")
        micro = usd_to_micro(cost_f)
        with self._tx() as conn:
            now = self._clock()
            existing = conn.execute(
                f"SELECT {self._RES_COLS} FROM reservations WHERE idempotency_key=?",
                (idempotency_key,)).fetchone()
            if existing:
                res = self._res(existing)
                if res["state"] == "expired" or (
                    res["state"] == "reserved" and res["expires_utc"] <= now
                ):
                    raise ReservationStateError(
                        f"cannot replay reserve() on expired reservation {idempotency_key}"
                    )
                return res
            if self.budget_micro is not None and self._spend_micro(conn) + micro > self.budget_micro:
                raise BudgetExceededError(
                    f"reserve {micro} would exceed budget {self.budget_micro} micro-USD")
            conn.execute(
                "INSERT INTO reservations(idempotency_key, purpose, max_cost_micro, state, "
                "created_utc, expires_utc) VALUES (?,?,?,?,?,?)",
                (idempotency_key, purpose, micro, "reserved", now, now + float(ttl_s)))
            self._append(conn, now, "reserve", {"key": idempotency_key, "max_micro": micro,
                                                "purpose": purpose})
            return self._res(conn.execute(
                f"SELECT {self._RES_COLS} FROM reservations WHERE idempotency_key=?",
                (idempotency_key,)).fetchone())

    def _close(self, key: str, new_state: str, settled_micro: int | None = None) -> dict:
        if new_state == "settled" and (settled_micro is None or settled_micro < 0):
            raise ValueError(f"settled_micro must be non-negative, got {settled_micro!r}")
        with self._tx() as conn:
            row = conn.execute(
                f"SELECT {self._RES_COLS} FROM reservations WHERE idempotency_key=?", (key,)).fetchone()
            if row is None:
                raise ReservationStateError(f"unknown reservation {key}")
            cur = self._res(row)
            if cur["state"] == new_state:  # idempotent replay
                return cur
            allowed_from = ("reserved", "expired") if new_state == "settled" else ("reserved",)
            if cur["state"] not in allowed_from:
                raise ReservationStateError(f"{key} is {cur['state']}; cannot become {new_state}")
            if new_state == "settled" and settled_micro > cur["max_cost_micro"]:
                raise BudgetExceededError(
                    f"actual {settled_micro} exceeds reserved max {cur['max_cost_micro']}")
            now = self._clock()
            conn.execute(
                "UPDATE reservations SET state=?, settled_micro=?, closed_utc=? WHERE idempotency_key=?",
                (new_state, settled_micro, now, key))
            self._append(conn, now, new_state, {"key": key, "settled_micro": settled_micro})
            return self._res(conn.execute(
                f"SELECT {self._RES_COLS} FROM reservations WHERE idempotency_key=?", (key,)).fetchone())

    def settle(self, idempotency_key: str, actual_cost_usd: float) -> dict:
        cost_f = float(actual_cost_usd)
        if not math.isfinite(cost_f) or cost_f < 0:
            raise ValueError(f"actual_cost_usd must be finite and non-negative, got {actual_cost_usd!r}")
        micro = usd_to_micro(cost_f)
        if micro < 0:
            raise ValueError(f"settled_micro must be non-negative, got {micro}")
        return self._close(idempotency_key, "settled", micro)

    def release(self, idempotency_key: str) -> dict:
        return self._close(idempotency_key, "released", None)

    def expire_reservations(self, now: float | None = None) -> list[str]:
        """Move overdue 'reserved' rows to 'expired' (held cost is freed, chain records it)."""
        with self._tx() as conn:
            now = self._clock() if now is None else now
            keys = [r[0] for r in conn.execute(
                "SELECT idempotency_key FROM reservations WHERE state='reserved' AND expires_utc<=?",
                (now,)).fetchall()]
            for k in keys:
                conn.execute("UPDATE reservations SET state='expired', closed_utc=? "
                             "WHERE idempotency_key=?", (now, k))
                self._append(conn, now, "expired", {"key": k})
            return keys

    def get_reservation(self, idempotency_key: str) -> dict | None:
        def run():
            conn = self._connect()
            try:
                return self._res(conn.execute(
                    f"SELECT {self._RES_COLS} FROM reservations WHERE idempotency_key=?",
                    (idempotency_key,)).fetchone())
            finally:
                conn.close()
        return self._guard(run)

    def spend_micro(self) -> int:
        def run():
            conn = self._connect()
            try:
                return self._spend_micro(conn)
            finally:
                conn.close()
        return self._guard(run)

    # -- UTC heartbeat leases ------------------------------------------------------------
    @staticmethod
    def _lease(row) -> dict | None:
        if row is None:
            return None
        return dict(zip(("name", "owner", "generation", "acquired_utc", "heartbeat_utc",
                         "expires_utc"), row))

    def acquire_lease(self, name: str, owner: str, ttl_s: float = 30.0,
                      now: float | None = None) -> dict | None:
        """Take (or refresh own) lease. None if another owner holds an unexpired one."""
        with self._tx() as conn:
            now = self._clock() if now is None else now
            row = conn.execute("SELECT name, owner, generation, acquired_utc, heartbeat_utc, "
                               "expires_utc FROM leases WHERE name=?", (name,)).fetchone()
            cur = self._lease(row)
            if cur and cur["owner"] != owner and cur["expires_utc"] > now:
                return None
            if cur and cur["owner"] == owner and cur["expires_utc"] > now:
                conn.execute("UPDATE leases SET heartbeat_utc=?, expires_utc=? WHERE name=?",
                             (now, max(cur["expires_utc"], now + ttl_s), name))
            else:
                gen = (cur["generation"] + 1) if cur else 1
                conn.execute("INSERT OR REPLACE INTO leases(name, owner, generation, acquired_utc, "
                             "heartbeat_utc, expires_utc) VALUES (?,?,?,?,?,?)",
                             (name, owner, gen, now, now, now + ttl_s))
            return self._lease(conn.execute(
                "SELECT name, owner, generation, acquired_utc, heartbeat_utc, expires_utc "
                "FROM leases WHERE name=?", (name,)).fetchone())

    def heartbeat_lease(self, name: str, owner: str, ttl_s: float = 30.0,
                        now: float | None = None) -> bool:
        """True if still ours and unexpired (wall clock). False after sleep/resume expiry: re-acquire."""
        with self._tx() as conn:
            now = self._clock() if now is None else now
            row = conn.execute("SELECT owner, expires_utc FROM leases WHERE name=?", (name,)).fetchone()
            if row is None or row[0] != owner or row[1] <= now:
                return False
            # max(): a clock stepped backwards must never shorten a live lease.
            conn.execute("UPDATE leases SET heartbeat_utc=?, expires_utc=? WHERE name=?",
                         (now, max(row[1], now + ttl_s), name))
            return True

    def reap_expired_leases(self, now: float | None = None) -> list[str]:
        with self._tx() as conn:
            now = self._clock() if now is None else now
            names = [r[0] for r in conn.execute(
                "SELECT name FROM leases WHERE expires_utc<=?", (now,)).fetchall()]
            for n in names:
                conn.execute("DELETE FROM leases WHERE name=?", (n,))
            return names

    def get_lease(self, name: str) -> dict | None:
        def run():
            conn = self._connect()
            try:
                return self._lease(conn.execute(
                    "SELECT name, owner, generation, acquired_utc, heartbeat_utc, expires_utc "
                    "FROM leases WHERE name=?", (name,)).fetchone())
            finally:
                conn.close()
        return self._guard(run)


__all__ = [
    "BudgetExceededError", "DATA_CLASS_MAX", "DRIVE_REMOTE", "GENESIS_HASH", "HANDSFREE_LEVEL",
    "LedgerUnavailableError", "ReservationStateError", "SqliteUsageLedger",
    "assert_local_sqlite_path", "entry_hash", "is_container_mounted_path", "usd_to_micro",
]
