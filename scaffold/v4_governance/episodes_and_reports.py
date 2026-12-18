"""Episode logger, Phase 3 gate reporter (B16) and weekly capability report (B18).

Charter enforcement (Charter §12 / v4 §4 B1, B16, B18):
- B1: every accept, reject, edit and undo is logged as an Ed25519-signed, user-origin episode
  (task_id, capability_id, outcome, edit_diff, UTC timestamp) as a by-product of the action itself:
  the logger never asks the user anything.
- B16: the six gate measures are computed from the recorded episode/mission/interruption rows only;
  no rows means ``None`` for that measure, never a made-up number.
- B18: the weekly report is {learned, now_zero_model, retired, speech_text, estimated_seconds,
  word_count} and the spoken text is bounded to 129 words (< 60 s strictly at 130 wpm).
- No network, no paid spend.
"""
from __future__ import annotations

import json
import sqlite3
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

try:
    from .sqlite_ledger import assert_local_sqlite_path
    from .trust_ladder import DOMAIN_EPISODE, Ed25519Signer, Ed25519Verifier
except ImportError:  # imported as a top-level module
    from sqlite_ledger import assert_local_sqlite_path  # type: ignore
    from trust_ladder import DOMAIN_EPISODE, Ed25519Signer, Ed25519Verifier  # type: ignore

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P2"

OUTCOMES = ("accept", "reject", "edit", "undo")
INTERVENTION_OUTCOMES = ("reject", "edit", "undo")
SPEECH_WPM = 130
MAX_SPEECH_WORDS = 129  # strictly < 60.0 s at SPEECH_WPM (59.5 s)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS episodes (
    episode_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id       TEXT NOT NULL,
    capability_id TEXT NOT NULL,
    outcome       TEXT NOT NULL CHECK (outcome IN ('accept','reject','edit','undo')),
    edit_diff     TEXT,
    origin        TEXT NOT NULL DEFAULT 'user' CHECK (origin = 'user'),
    ts_utc        REAL NOT NULL,
    signature     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS missions (
    task_id          TEXT PRIMARY KEY,
    capability_id    TEXT NOT NULL,
    started_utc      REAL NOT NULL,
    first_output_utc REAL,
    ended_utc        REAL,
    zero_model       INTEGER NOT NULL DEFAULT 0 CHECK (zero_model IN (0,1))
);
CREATE TABLE IF NOT EXISTS interruptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc REAL NOT NULL, task_id TEXT, kind TEXT NOT NULL DEFAULT 'prompt'
);
"""


def _connect(path: str | Path) -> sqlite3.Connection:
    c = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    c.execute("PRAGMA busy_timeout=30000")
    c.execute("PRAGMA synchronous=FULL")
    return c


def _init(path: str | Path) -> None:
    c = _connect(path)
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(_SCHEMA)
    finally:
        c.close()


def _episode_message(task_id, capability_id, outcome, edit_diff, ts) -> dict:
    return {"task_id": task_id, "capability_id": capability_id, "outcome": outcome,
            "edit_diff": edit_diff, "origin": "user", "ts": ts}


class EpisodeLogger:
    def __init__(self, db_path: str | Path, signer: Ed25519Signer,
                 clock: Callable[[], float] = time.time, *, forbid_container_paths: bool = True):
        if forbid_container_paths:
            assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        self._signer = signer
        self._clock = clock
        _init(self.path)

    def log(self, task_id: str, capability_id: str, outcome: str, edit_diff: str | None = None,
            ts: float | None = None) -> int:
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {OUTCOMES}")
        ts = self._clock() if ts is None else float(ts)
        sig = self._signer.sign(DOMAIN_EPISODE,
                                _episode_message(task_id, capability_id, outcome, edit_diff, ts))
        c = _connect(self.path)
        try:
            return c.execute(
                "INSERT INTO episodes(task_id, capability_id, outcome, edit_diff, origin, ts_utc, signature)"
                " VALUES (?,?,?,?, 'user', ?, ?)",
                (task_id, capability_id, outcome, edit_diff, ts, sig)).lastrowid
        finally:
            c.close()

    def record_mission(self, task_id: str, capability_id: str, started_utc: float,
                       first_output_utc: float | None = None, ended_utc: float | None = None,
                       zero_model: bool = False) -> None:
        c = _connect(self.path)
        try:
            c.execute("INSERT OR REPLACE INTO missions(task_id, capability_id, started_utc, "
                      "first_output_utc, ended_utc, zero_model) VALUES (?,?,?,?,?,?)",
                      (task_id, capability_id, started_utc, first_output_utc, ended_utc, int(zero_model)))
        finally:
            c.close()

    def record_interruption(self, ts_utc: float, task_id: str | None = None, kind: str = "prompt") -> None:
        c = _connect(self.path)
        try:
            c.execute("INSERT INTO interruptions(ts_utc, task_id, kind) VALUES (?,?,?)",
                      (ts_utc, task_id, kind))
        finally:
            c.close()

    def episodes(self) -> list[dict]:
        c = _connect(self.path)
        try:
            rows = c.execute("SELECT episode_id, task_id, capability_id, outcome, edit_diff, origin, "
                             "ts_utc, signature FROM episodes ORDER BY episode_id").fetchall()
        finally:
            c.close()
        keys = ("episode_id", "task_id", "capability_id", "outcome", "edit_diff", "origin",
                "ts_utc", "signature")
        return [dict(zip(keys, r)) for r in rows]

    def verify_all(self, verifier: Ed25519Verifier) -> tuple[int, int]:
        """(valid, invalid) signature counts over every stored episode."""
        ok = bad = 0
        for e in self.episodes():
            try:
                verifier.verify(DOMAIN_EPISODE, _episode_message(
                    e["task_id"], e["capability_id"], e["outcome"], e["edit_diff"], e["ts_utc"]),
                    e["signature"])
                ok += 1
            except Exception:  # noqa: BLE001 - any failure is an invalid episode
                bad += 1
        return ok, bad


def _day(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


class GateReporter:
    """B16: six Phase 3 gate measures from real recorded rows."""

    def __init__(self, db_path: str | Path, *, forbid_container_paths: bool = True):
        if forbid_container_paths:
            assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        _init(self.path)

    def _rows(self, sql: str, args=()) -> list[tuple]:
        c = _connect(self.path)
        try:
            return c.execute(sql, args).fetchall()
        finally:
            c.close()

    def measures(self, since_utc: float | None = None, until_utc: float | None = None) -> dict:
        lo = -1e18 if since_utc is None else since_utc
        hi = 1e18 if until_utc is None else until_utc
        eps = self._rows("SELECT outcome, ts_utc FROM episodes WHERE ts_utc>=? AND ts_utc<?", (lo, hi))
        missions = self._rows("SELECT started_utc, first_output_utc, zero_model FROM missions "
                              "WHERE started_utc>=? AND started_utc<?", (lo, hi))
        ints = self._rows("SELECT ts_utc FROM interruptions WHERE ts_utc>=? AND ts_utc<?", (lo, hi))
        n_eps, n_m = len(eps), len(missions)
        interventions = sum(1 for o, _ in eps if o in INTERVENTION_OUTCOMES)
        ttfo = [f - s for s, f, _ in missions if f is not None]
        days = {_day(ts) for _, ts in eps} | {_day(s) for s, _, _ in missions} | {_day(t) for (t,) in ints}
        return {
            "interventions_per_mission": (interventions / n_m) if n_m else None,
            "time_to_first_useful_output_s": statistics.median(ttfo) if ttfo else None,
            "acceptance_rate": (sum(1 for o, _ in eps if o == "accept") / n_eps) if n_eps else None,
            "undo_rate": (sum(1 for o, _ in eps if o == "undo") / n_eps) if n_eps else None,
            "interruptions_per_day": (len(ints) / len(days)) if days else None,
            "zero_model_replay_share": (sum(z for _, _, z in missions) / n_m) if n_m else None,
            "basis": {"episodes": n_eps, "missions": n_m, "interruptions": len(ints),
                      "days": len(days)},
        }


class WeeklyReportBuilder:
    """B18: what HIVE learned, what now runs with zero model, what was retired - speakable in <60 s."""

    def __init__(self, db_path: str | Path, retire_min_negative: int = 3, *,
                 forbid_container_paths: bool = True):
        if forbid_container_paths:
            assert_local_sqlite_path(db_path)
        self.path = Path(db_path)
        self.retire_min_negative = retire_min_negative
        _init(self.path)

    @staticmethod
    def _phrase(label: str, items: list[str], cap: int) -> str:
        if not items:
            return ""
        shown = items[:cap]
        more = len(items) - len(shown)
        text = ", ".join(shown) + (f", and {more} more" if more else "")
        return f"{label}: {text}."

    def build(self, since_utc: float, until_utc: float | None = None) -> dict:
        until_utc = time.time() if until_utc is None else until_utc
        c = _connect(self.path)
        try:
            eps = c.execute("SELECT capability_id, outcome FROM episodes WHERE ts_utc>=? AND ts_utc<?",
                            (since_utc, until_utc)).fetchall()
            zero = c.execute("SELECT DISTINCT capability_id FROM missions WHERE zero_model=1 AND "
                             "started_utc>=? AND started_utc<?", (since_utc, until_utc)).fetchall()
        finally:
            c.close()
        per: dict[str, dict[str, int]] = {}
        for cap, outcome in eps:
            per.setdefault(cap, {o: 0 for o in OUTCOMES})[outcome] += 1
        learned = sorted(c_ for c_, m in per.items() if m["accept"] + m["edit"] > 0)
        retired = sorted(c_ for c_, m in per.items()
                         if m["accept"] == 0 and m["reject"] + m["undo"] >= self.retire_min_negative)
        now_zero = sorted({r[0] for r in zero})
        learned = [x for x in learned if x not in retired]

        for cap in (5, 3, 1, 0):
            parts = ["Weekly capability report."]
            if cap:
                parts += [self._phrase("Learned", learned, cap) or "Nothing new learned.",
                          self._phrase("Now running with no model", now_zero, cap) or "Nothing newly model-free.",
                          self._phrase("Retired", retired, cap) or "Nothing retired."]
            else:
                parts += [f"Learned {len(learned)}. Model-free {len(now_zero)}. Retired {len(retired)}."]
            text = " ".join(p for p in parts if p)
            words = len(text.split())
            if words <= MAX_SPEECH_WORDS:
                break
        return {"learned": learned, "now_zero_model": now_zero, "retired": retired,
                "speech_text": text, "estimated_seconds": round(words / SPEECH_WPM * 60.0, 1),
                "word_count": words}


__all__ = [
    "DATA_CLASS_MAX", "EpisodeLogger", "GateReporter", "HANDSFREE_LEVEL", "MAX_SPEECH_WORDS",
    "OUTCOMES", "SPEECH_WPM", "WeeklyReportBuilder",
]
