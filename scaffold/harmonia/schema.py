"""Harmonia local SQLite schema and initialization.

Enforces Charter §3A (on-device state in local SQLite, Markdown, JSON) and §5.2
(exact seven Harmonia state, intent, proposal, provenance, scaffolding, weight,
and interruption budget tables). Zero telemetry, analytics, or cloud SDKs.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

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
  note_path TEXT,                   -- Markdown snapshot file
  profile_scope TEXT                -- NULL only for unassigned legacy notes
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

-- HV4-04: every deterministic firewall verdict, append-only.
CREATE TABLE IF NOT EXISTS firewall_audit (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  proposal_id TEXT NOT NULL,
  tool_id TEXT NOT NULL,
  effect_kind TEXT NOT NULL,
  risk_tier INTEGER NOT NULL,
  data_class TEXT NOT NULL,
  verdict TEXT NOT NULL,            -- ALLOW | MODIFY | ESCALATE | BLOCK
  rule_id TEXT NOT NULL,
  why_plain TEXT NOT NULL,
  narrowed_json TEXT NOT NULL
);

-- HV4-04/11: Stop latch, generation counter and Offline Switch. Latest row wins.
CREATE TABLE IF NOT EXISTS control_state (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  rotation TEXT NOT NULL DEFAULT 'ACTIVE',
  manual_lock INTEGER NOT NULL DEFAULT 0,
  stop_latched INTEGER NOT NULL DEFAULT 0,
  offline_switch INTEGER NOT NULL DEFAULT 0,
  generation INTEGER NOT NULL DEFAULT 0
);
"""

# HV4-01 vault: a random master key is wrapped (AES-256-GCM) by a PBKDF2-HMAC-SHA256 key derived from
# the passphrase and, optionally, from a recovery code. The vault file holds only salts + wrapped keys.
KDF_ITERATIONS = 600_000
VAULT_SUFFIX = ".vault.json"
_SQLITE_MAGIC = b"SQLite format 3\x00"


def local_now_iso() -> str:
    """Return current local ISO-8601 timestamp to seconds."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def _kek(secret: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, iterations, dklen=32)


def _wrap(master: bytes, secret: str) -> dict[str, Any]:
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    ct = AESGCM(_kek(secret, salt, KDF_ITERATIONS)).encrypt(nonce, master, b"harmonia-vault-v1")
    return {"salt": _b64(salt), "nonce": _b64(nonce), "ct": _b64(ct), "iterations": KDF_ITERATIONS}


def _unwrap(w: dict[str, Any], secret: str) -> bytes | None:
    try:
        key = _kek(secret, base64.b64decode(w["salt"]), int(w["iterations"]))
        return AESGCM(key).decrypt(base64.b64decode(w["nonce"]), base64.b64decode(w["ct"]), b"harmonia-vault-v1")
    except Exception:  # InvalidTag / malformed vault entry: fail closed
        return None


def vault_path(db_path: str | Path) -> Path:
    return Path(str(db_path) + VAULT_SUFFIX)


def derive_vault_keys(master: bytes) -> tuple[str, bytes]:
    """Return (SQLCipher raw-key hex, AES-GCM notes key) derived from the master key."""
    return master.hex(), hashlib.sha256(b"harmonia-notes-v1" + master).digest()


def unlock_vault(db_path: str | Path, passphrase: str | None, recovery_code: str | None) -> bytes:
    """Create (first use, passphrase required) or unlock the vault; wrong secret raises PermissionError."""
    vp = vault_path(db_path)
    if not vp.exists():
        if not passphrase:
            raise PermissionError("HV4-01: a passphrase is required to create an encrypted vault")
        master = secrets.token_bytes(32)
        doc: dict[str, Any] = {"version": 1, "kdf": "pbkdf2-hmac-sha256", "pass": _wrap(master, passphrase)}
        if recovery_code:
            doc["recovery"] = _wrap(master, recovery_code)
        from scaffold.stage6 import save_new
        try:
            save_new(vp, json.dumps(doc).encode("utf-8"))
            return master
        except FileExistsError:
            pass   # another process made the vault first: unlock that one
    doc = json.loads(vp.read_text(encoding="utf-8"))
    for secret, slot in ((passphrase, "pass"), (recovery_code, "recovery")):
        if secret and slot in doc:
            master = _unwrap(doc[slot], secret)
            if master is not None:
                return master
    raise PermissionError("HV4-01: vault unlock failed (wrong passphrase or recovery code)")


def init_vault_db_with_key(
    db_path: str | Path, passphrase: str | None = None, recovery_code: str | None = None
) -> tuple[Any, bytes | None, str | None]:
    """Open the Harmonia DB; return (connection, notes_key, db_key_hex).

    Each connection stays single-threaded (default ``check_same_thread=True``) so independent
    threads must open their own WAL connection instead of sharing an implicit SQLite transaction.
    """
    path = Path(db_path)
    if passphrase is None and recovery_code is None and not vault_path(path).exists():
        return init_db(path), None, None
    path.parent.mkdir(parents=True, exist_ok=True)
    if not vault_path(path).exists() and path.exists() and path.read_bytes()[:16] == _SQLITE_MAGIC:
        raise ValueError("HV4-01: refusing to encrypt over an existing plaintext Harmonia DB; export and recreate")
    master = unlock_vault(path, passphrase, recovery_code)
    import sqlcipher3.dbapi2 as sqlcipher  # local import: only the encrypted path needs the pinned driver

    key_hex, notes_key = derive_vault_keys(master)
    conn = sqlcipher.connect(str(path), timeout=30.0)
    try:
        conn.execute("PRAGMA cipher_log_level = NONE")
        conn.execute(f"PRAGMA key = \"x'{key_hex}'\"")
        conn.execute("PRAGMA cipher_compatibility = 4")
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()  # raises if key is wrong
        conn.row_factory = sqlcipher.Row
        _prepare(conn)
    except Exception as exc:
        conn.close()
        raise PermissionError("HV4-01: encrypted Harmonia DB could not be opened") from exc
    return conn, notes_key, key_hex


def open_isolated_db_connection(
    db_path: str | Path,
    db_key_hex: str | None = None,
    *,
    busy_timeout_ms: int = 150,
) -> Any:
    """Open a separate single-threaded WAL connection for isolated cross-thread writes (e.g. STOP latch)."""
    path = Path(db_path)
    timeout_ms = max(1, int(busy_timeout_ms))
    timeout_s = max(0.05, timeout_ms / 1000.0)
    if db_key_hex is not None:
        import sqlcipher3.dbapi2 as sqlcipher

        conn = sqlcipher.connect(str(path), timeout=timeout_s)
        try:
            conn.execute("PRAGMA cipher_log_level = NONE")
            conn.execute(f"PRAGMA key = \"x'{db_key_hex}'\"")
            conn.execute("PRAGMA cipher_compatibility = 4")
            conn.execute(f"PRAGMA busy_timeout = {timeout_ms}")
            conn.execute("PRAGMA foreign_keys = ON")
            conn.row_factory = sqlcipher.Row
        except Exception:
            conn.close()
            raise
        return conn
    conn = sqlite3.connect(str(path), timeout=timeout_s)
    try:
        conn.execute(f"PRAGMA busy_timeout = {timeout_ms}")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
    except Exception:
        conn.close()
        raise
    return conn


def init_vault_db(
    db_path: str | Path, passphrase: str | None = None, recovery_code: str | None = None
) -> tuple[Any, bytes | None]:
    """Open the Harmonia DB; return (connection, notes_key). notes_key is None when unencrypted."""
    conn, notes_key, _ = init_vault_db_with_key(db_path, passphrase, recovery_code)
    return conn, notes_key


def init_db(
    db_path: str | Path, *, passphrase: str | None = None, recovery_code: str | None = None
) -> sqlite3.Connection:
    """Open Harmonia SQLite DB in WAL mode, create §5.2 tables, and seed defaults.

    With no secrets (and no existing vault) this is the plain stock-sqlite3 behaviour. With a passphrase
    or recovery code the file is SQLCipher-encrypted (HV4-01) and opens fail closed.
    """
    if passphrase is not None or recovery_code is not None or vault_path(db_path).exists():
        return init_vault_db(db_path, passphrase, recovery_code)[0]
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    try:
        conn.row_factory = sqlite3.Row
        _prepare(conn)
    except Exception:
        conn.close()
        raise
    return conn


def _prepare(conn: Any) -> None:
    conn.execute("PRAGMA secure_delete = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.executescript(SCHEMA_SQL)

    # Preserve pre-profile rows in place. Opening the vault must never assign
    # them to whichever household member happens to use the computer first.
    def has_intent_scope():
        return any(r[1] == "profile_scope" for r in conn.execute("PRAGMA table_info(intent_anchor)"))

    if not has_intent_scope():
        try:
            conn.execute("ALTER TABLE intent_anchor ADD COLUMN profile_scope TEXT")
        except Exception:
            # Another connection can initialize the same old vault concurrently.
            if not has_intent_scope():
                raise
    conn.execute("CREATE INDEX IF NOT EXISTS intent_by_profile ON intent_anchor(profile_scope, ended_ts, id)")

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
    if conn.execute("SELECT COUNT(*) FROM control_state").fetchone()[0] == 0:
        conn.execute(
            "INSERT INTO control_state (ts, rotation, manual_lock, stop_latched, offline_switch, generation) "
            "VALUES (?, 'ACTIVE', 0, 0, 0, 0)",
            (now,),
        )
    conn.commit()
