"""Harmonia local SQLite schema and initialization.

Enforces Charter §3A (on-device state in local SQLite, Markdown, JSON) and §5.2
(exact seven Harmonia state, intent, proposal, provenance, scaffolding, weight,
and interruption budget tables). Zero telemetry, analytics, or cloud SDKs.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

HANDSFREE_LEVEL = "H0"  # Step H1 spine only; H2 voice layer comes in Focus 4

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS biological_state (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,                 -- ISO 8601 local time
  mode TEXT NOT NULL,               -- deep_focus | light_work | transition | fatigued | wind_down | rest | away
  solar_phase TEXT NOT NULL,        -- morning | day | evening | night
  cycle_minute INTEGER,             -- minutes since this focus cycle began
  fatigue_score REAL,               -- 0..1
  stress_score REAL,                -- 0..1, NULL without wearable data
  manual_lock INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS intent_anchor (
  id INTEGER PRIMARY KEY,
  started_ts TEXT NOT NULL,
  intent TEXT NOT NULL,             -- the user's own words
  done_when TEXT,
  ended_ts TEXT,
  outcome TEXT,                     -- done | paused | abandoned
  note_path TEXT                    -- Markdown snapshot file
);

CREATE TABLE IF NOT EXISTS proposal (
  id TEXT PRIMARY KEY,
  ts TEXT NOT NULL,
  source TEXT NOT NULL,             -- hive | harmonia | tool:<id>
  kind TEXT NOT NULL,               -- speak | show | act_env | ask_approval | nudge | digest_item
  interruption_class TEXT NOT NULL, -- critical | timely | batch | digest
  risk_tier INTEGER NOT NULL,       -- 0..3
  data_class TEXT NOT NULL,         -- P0 | P1 | P2
  payload_json TEXT NOT NULL,
  decision TEXT,                    -- delivered | batched | awaiting_confirm | dropped
  decided_ts TEXT
);

CREATE TABLE IF NOT EXISTS provenance_log (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  proposal_id TEXT REFERENCES proposal(id),
  action TEXT NOT NULL,
  why_plain TEXT NOT NULL,          -- one sentence, 25 words or fewer
  rule_id TEXT NOT NULL,
  signals_json TEXT NOT NULL,
  override TEXT,                    -- NULL | not_now | too_much | manual_mode | undo
  override_ts TEXT
);

CREATE TABLE IF NOT EXISTS scaffolding_level (
  habit_id TEXT PRIMARY KEY,
  level INTEGER NOT NULL,           -- 0 guide | 1 remind | 2 check in | 3 graduated
  unprompted_count INTEGER NOT NULL DEFAULT 0,  -- internal only, never displayed
  last_prompt_ts TEXT,
  graduated_ts TEXT
);

CREATE TABLE IF NOT EXISTS rule_weight (
  rule_id TEXT PRIMARY KEY,
  threshold REAL NOT NULL,
  updated_ts TEXT NOT NULL,
  updated_by TEXT NOT NULL          -- default | override:<provenance id> | user
);

CREATE TABLE IF NOT EXISTS interruption_budget (
  cycle_start_ts TEXT PRIMARY KEY,
  allowed INTEGER NOT NULL,
  used INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS proposal_provenance (
  proposal_id TEXT PRIMARY KEY REFERENCES proposal(id),
  provenance_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS deferred_rule (
  rule_id TEXT PRIMARY KEY,
  cycle_start_ts TEXT NOT NULL,
  ts TEXT NOT NULL
);
"""


def local_now_iso() -> str:
    """Return current local ISO-8601 timestamp to seconds."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def init_db(db_path: str | Path) -> sqlite3.Connection:
    """Open Harmonia SQLite DB in WAL mode, create §5.2 tables, and seed defaults."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.executescript(SCHEMA_SQL)

    now = local_now_iso()
    if conn.execute("SELECT COUNT(*) FROM biological_state").fetchone()[0] == 0:
        conn.execute(
            """
            INSERT INTO biological_state (
              ts, mode, solar_phase, cycle_minute, fatigue_score, stress_score, manual_lock
            ) VALUES (?, 'light_work', 'day', 0, 0.0, NULL, 0)
            """,
            (now,),
        )
    if conn.execute("SELECT COUNT(*) FROM interruption_budget").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO interruption_budget (cycle_start_ts, allowed, used) VALUES (?, 2, 0)",
            (now,),
        )
    conn.commit()
    return conn
