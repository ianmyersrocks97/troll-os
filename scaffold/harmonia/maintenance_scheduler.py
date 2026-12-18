"""HV4-06 coprime maintenance scheduler for the Harmonia Store.

Charter §12 annotations:
- M6 (Voice has compute priority): when scaffold.gateway.vram_swap.is_voice_priority_active() is true,
  due jobs are deferred whole (never started, never half-run) and run on the first quiet tick.
- 1A (Finite containers): each tick runs each due job at most once; missed ticks coalesce, never pile up.
- 3A/3B: jobs touch only the local SQLite Store; no network, no model calls.
- 5A (Inspectable triggers): every run, deferral and failure writes a `maintenance:*` provenance row.

Cycles are pairwise coprime so jobs rarely collide: 2 WAL checkpoint, 3 TTL janitor, 5 FTS/vector tidy,
7 holdout replay batch, 11 integrity check + backup snapshot, 13 candidate promotion review. Intervals are
tunable (must stay pairwise coprime); the clock is injectable so tests are deterministic.
"""
from __future__ import annotations

import math
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta
from itertools import combinations
from pathlib import Path
from typing import Any, Callable

from scaffold.gateway.vram_swap import is_voice_priority_active

HANDSFREE_LEVEL = "H0"  # background upkeep; never speaks, defers to voice (M6)
DATA_CLASS_MAX = "P0"   # touches the local Store only

DEFAULT_CYCLES: dict[str, int] = {
    "wal_checkpoint": 2,
    "ttl_janitor": 3,
    "fts_vector_tidy": 5,
    "holdout_replay": 7,
    "integrity_backup": 11,
    "candidate_review": 13,
}
TTL_DAYS = 30


def validate_cycles(cycles: dict[str, int]) -> dict[str, int]:
    for name, n in cycles.items():
        if type(n) is not int or n < 1:
            raise ValueError(f"HV4-06: cycle for {name!r} must be a positive int")
    for (a, x), (b, y) in combinations(cycles.items(), 2):
        if math.gcd(x, y) != 1:
            raise ValueError(f"HV4-06: cycles {a}={x} and {b}={y} are not coprime")
    return dict(cycles)


# ---- default jobs (each takes the membrane, returns a small signals dict) -------------------------
def wal_checkpoint(m: Any) -> dict[str, Any]:
    row = m.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return {"busy": row[0], "log": row[1], "checkpointed": row[2]}


def ttl_janitor(m: Any, ttl_days: int = TTL_DAYS) -> dict[str, Any]:
    """Drop expired budget rows (latest always kept) and stale per-cycle deferrals; audit rows are never touched."""
    cutoff = (datetime.now().astimezone() - timedelta(days=ttl_days)).isoformat(timespec="seconds")
    with m.conn:
        latest = m.conn.execute("SELECT MAX(cycle_start_ts) FROM interruption_budget").fetchone()[0]
        b = m.conn.execute("DELETE FROM interruption_budget WHERE cycle_start_ts < ? AND cycle_start_ts != ?",
                           (cutoff, latest)).rowcount
        d = m.conn.execute("DELETE FROM deferred_rule WHERE cycle_start_ts != ?", (latest,)).rowcount
    return {"budget_rows_removed": b, "stale_deferrals_removed": d}


def fts_vector_tidy(m: Any) -> dict[str, Any]:
    tables = [r[0] for r in m.conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND sql LIKE 'CREATE VIRTUAL TABLE%USING fts5%'")]
    with m.conn:
        for t in tables:
            m.conn.execute(f'INSERT INTO "{t}"("{t}") VALUES (\'optimize\')')
    m.conn.execute("PRAGMA optimize")
    return {"fts_tables_optimized": len(tables)}


def holdout_replay(m: Any) -> dict[str, Any]:
    """Replay the recorded ActivityWatch day in a throwaway Store so live state is never touched."""
    from .membrane import Membrane
    from .state_engine import replay_activity_day

    with tempfile.TemporaryDirectory(prefix="hv4-06-replay-") as d:
        tmp = Membrane(Path(d) / "replay.sqlite", Path(d) / "notes")
        try:
            out = replay_activity_day(tmp)
        finally:
            tmp.close()
    return {"ticks": out.get("ticks"), "transitions": len(out.get("transitions", []))}


def integrity_backup(m: Any, backup_dir: Path | None = None) -> dict[str, Any]:
    result = m.conn.execute("PRAGMA integrity_check").fetchone()[0]
    out: dict[str, Any] = {"integrity": result, "backup": None}
    if result != "ok" or backup_dir is None:
        return out
    if getattr(m, "encrypted", False) or not isinstance(m.conn, sqlite3.Connection):
        out["backup"] = "skipped_encrypted"  # a plain backup would write the vault out in plaintext
        return out
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest_path = backup_dir / f"harmonia-{datetime.now().strftime('%Y%m%dT%H%M%S%f')}.sqlite"
    dest = sqlite3.connect(str(dest_path))
    try:
        m.conn.backup(dest)
    finally:
        dest.close()
    out["backup"] = str(dest_path)
    return out


def candidate_review(m: Any) -> dict[str, Any]:
    """Count promotion candidates waiting on the owner; review only, never promotes on its own (M3)."""
    n = m.conn.execute("SELECT COUNT(*) FROM proposal WHERE decision = 'awaiting_confirm'").fetchone()[0]
    return {"awaiting_confirm": n, "promoted": 0}


class MaintenanceScheduler:
    """Tick-driven coprime scheduler. Tick n runs every job whose cycle divides n (n starts at 1)."""

    def __init__(
        self,
        membrane: Any,
        *,
        cycles: dict[str, int] | None = None,
        jobs: dict[str, Callable[[Any], dict[str, Any]]] | None = None,
        tick_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        voice_active: Callable[[], bool] = is_voice_priority_active,
        backup_dir: str | Path | None = None,
    ):
        self.membrane = membrane
        self.cycles = validate_cycles(cycles or DEFAULT_CYCLES)
        bdir = Path(backup_dir) if backup_dir is not None else None
        defaults: dict[str, Callable[[Any], dict[str, Any]]] = {
            "wal_checkpoint": wal_checkpoint, "ttl_janitor": ttl_janitor, "fts_vector_tidy": fts_vector_tidy,
            "holdout_replay": holdout_replay, "integrity_backup": lambda mm: integrity_backup(mm, bdir),
            "candidate_review": candidate_review,
        }
        self.jobs = {**defaults, **(jobs or {})}
        missing = set(self.cycles) - set(self.jobs)
        if missing:
            raise ValueError(f"HV4-06: no job for cycles {sorted(missing)}")
        if tick_seconds <= 0:
            raise ValueError("HV4-06: tick_seconds must be positive")
        self.tick_seconds = tick_seconds
        self.clock = clock
        self.voice_active = voice_active
        self._start = clock()
        self.last_tick = 0
        self.pending: list[str] = []  # deferred by M6, run first on the next quiet tick

    def due(self, n: int) -> list[str]:
        return [name for name, c in self.cycles.items() if n % c == 0]

    def tick(self) -> list[dict[str, Any]]:
        """Process every tick elapsed on the clock since the last call; each job runs at most once."""
        now_tick = int((self.clock() - self._start) // self.tick_seconds)
        if now_tick <= self.last_tick:
            return []
        due: list[str] = list(self.pending)
        for n in range(self.last_tick + 1, now_tick + 1):
            due += [j for j in self.due(n) if j not in due]
        self.last_tick = now_tick
        if not due:
            return []
        if self.voice_active():
            self.pending = due
            self._log("deferred", "voice", "Voice has priority, so maintenance waits for the next quiet tick.",
                      {"tick": now_tick, "jobs": due})
            return [{"job": j, "status": "deferred", "tick": now_tick} for j in due]
        self.pending = []
        out = []
        for j in due:
            try:
                signals = self.jobs[j](self.membrane)
                status = "ran"
                self._log("ran", j, f"Scheduled maintenance {j} ran on its {self.cycles[j]}-tick cycle.",
                          {"tick": now_tick, **signals})
            except Exception as exc:  # noqa: BLE001 - one failed job must not stop the others
                status, signals = "failed", {"error": type(exc).__name__}
                self._log("failed", j, f"Scheduled maintenance {j} failed and will retry next cycle.",
                          {"tick": now_tick, **signals})
            out.append({"job": j, "status": status, "tick": now_tick, "signals": signals})
        return out

    def _log(self, outcome: str, job: str, why: str, signals: dict[str, Any]) -> None:
        self.membrane._log_action(f"maintenance:{outcome}", why, f"maintenance.{job}", [signals])
