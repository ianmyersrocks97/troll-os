"""SQLite persistence and single-Genie slot scheduler for `/api/v4/phone/*`."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

HARDWARE_NOTE_FALLBACK = "software protocol verified; physical Pixel 10 pairing deferred per D-PHONE"
APPROVAL_HINT_RE = re.compile(r"\b(?:approve|approval|delete|remove|publish|ship|send|transfer)\b", re.IGNORECASE)

TOOL_KEYWORDS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("tool-lens", "lens", re.compile(r"\b(?:photo|image|pic|crop|inspect|look|scan|zoom)\b", re.IGNORECASE)),
    ("tool-bench", "bench", re.compile(r"\b(?:code|script|test|debug|fix|refactor|build app|repo|git)\b", re.IGNORECASE)),
    ("tool-anvil", "anvil", re.compile(r"\b(?:forge|build|compile|make|craft|render|apk|mesh|3d)\b", re.IGNORECASE)),
    ("tool-desk", "desk", re.compile(r"\b(?:doc|note|write|summary|pdf|deck|email|draft|report)\b", re.IGNORECASE)),
    ("tool-lyre", "lyre", re.compile(r"\b(?:audio|music|song|voice|podcast|sound|hum|narration)\b", re.IGNORECASE)),
    ("tool-scale", "scale", re.compile(r"\b(?:compare|plan|schedule|budget|weigh|decide|rank)\b", re.IGNORECASE)),
    ("tool-chest", "chest", re.compile(r"\b(?:file|folder|archive|backup|vault|save|sync|dedupe)\b", re.IGNORECASE)),
    ("tool-hammer", "hammer", re.compile(r"\b(?:repair|patch|clean|broken|error|crash|lint)\b", re.IGNORECASE)),
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS phone_pairing_secrets (
    challenge_id TEXT PRIMARY KEY,
    secret_hash  TEXT NOT NULL,
    expires_at   REAL NOT NULL,
    consumed     INTEGER NOT NULL DEFAULT 0 CHECK (consumed IN (0, 1)),
    created_at   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS phone_tasks (
    task_id          TEXT PRIMARY KEY,
    effect_id        TEXT NOT NULL,
    revision         INTEGER NOT NULL DEFAULT 1,
    idempotency_key  TEXT NOT NULL UNIQUE,
    text             TEXT NOT NULL,
    tool_form        TEXT NOT NULL,
    active_form      TEXT NOT NULL,
    state            TEXT NOT NULL CHECK (state IN ('active','waiting_approval','queued','completed','rejected','stopped')),
    needs_approval   INTEGER NOT NULL DEFAULT 0 CHECK (needs_approval IN (0, 1)),
    result_digest    TEXT,
    result_summary   TEXT,
    device_id        TEXT,
    created_at       REAL NOT NULL,
    updated_at       REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_phone_tasks_state ON phone_tasks(state, created_at);
"""


def classify_tool_form(text: str) -> tuple[str, str]:
    for shape_id, tool_name, pat in TOOL_KEYWORDS:
        if pat.search(text):
            return shape_id, tool_name
    return "tool-bench", "bench"


def digest_result(task_id: str, effect_id: str, revision: int, decision: str, summary: str) -> str:
    payload = json.dumps(
        {"task_id": task_id, "effect_id": effect_id, "revision": revision, "decision": decision, "summary": summary},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class PhoneCompanionStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._conn()
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
        finally:
            conn.close()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def store_pairing_secret(self, challenge_id: str, secret_plain: str, expires_at: float) -> None:
        secret_hash = hashlib.sha256(secret_plain.encode("utf-8")).hexdigest()
        now = time.time()
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("DELETE FROM phone_pairing_secrets WHERE expires_at < ?", (now - 600.0,))
            conn.execute(
                "INSERT INTO phone_pairing_secrets(challenge_id, secret_hash, expires_at, consumed, created_at) "
                "VALUES (?, ?, ?, 0, ?)",
                (challenge_id, secret_hash, float(expires_at), now),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def verify_and_consume_secret(self, challenge_id: str, secret_plain: str) -> None:
        from scaffold.v4_runtime.device_mesh import PairingError
        if not secret_plain or not isinstance(secret_plain, str):
            raise PairingError("missing pairing_secret")
        supplied_hash = hashlib.sha256(secret_plain.encode("utf-8")).hexdigest()
        now = time.time()
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT secret_hash, expires_at, consumed FROM phone_pairing_secrets WHERE challenge_id = ?",
                (challenge_id,),
            ).fetchone()
            if row is None:
                raise PairingError("unknown pairing challenge")
            if int(row["consumed"]) != 0:
                raise PairingError("pairing_secret already used")
            if now > float(row["expires_at"]):
                raise PairingError("pairing_secret expired")
            if not hmac.compare_digest(str(row["secret_hash"]), supplied_hash):
                raise PairingError("invalid pairing_secret")
            conn.execute("UPDATE phone_pairing_secrets SET consumed = 1 WHERE challenge_id = ?", (challenge_id,))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _row_to_task(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "task_id": str(row["task_id"]),
            "effect_id": str(row["effect_id"]),
            "revision": int(row["revision"]),
            "idempotency_key": str(row["idempotency_key"]),
            "text": str(row["text"]),
            "tool_form": str(row["tool_form"]),
            "active_form": str(row["active_form"]),
            "state": str(row["state"]),
            "needs_approval": bool(row["needs_approval"]),
            "result_digest": row["result_digest"],
            "result_summary": row["result_summary"],
            "device_id": row["device_id"],
            "created_at": float(row["created_at"]),
            "updated_at": float(row["updated_at"]),
        }

    def enqueue_command(
        self,
        *,
        text: str,
        idempotency_key: str,
        device_id: str | None,
        requires_approval: bool = False,
    ) -> tuple[dict[str, Any], str, int]:
        """Insert or replay command under strict single-Genie slot enforcement."""
        now = time.time()
        shape_id, tool_name = classify_tool_form(text)
        needs_appr = bool(requires_approval or APPROVAL_HINT_RE.search(text))
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT * FROM phone_tasks WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            if existing is not None:
                task = self._row_to_task(existing)
                qpos = 0
                if task["state"] == "queued":
                    qpos = int(
                        conn.execute(
                            "SELECT COUNT(*) FROM phone_tasks WHERE state = 'queued' AND created_at <= ?",
                            (task["created_at"],),
                        ).fetchone()[0]
                    )
                conn.execute("COMMIT")
                return task, "duplicate", qpos

            busy = conn.execute(
                "SELECT COUNT(*) FROM phone_tasks WHERE state IN ('active', 'waiting_approval')"
            ).fetchone()[0]
            if int(busy) == 0:
                state = "waiting_approval" if needs_appr else "active"
                active_form = "tool-orb" if needs_appr else shape_id
                disposition = "active"
                qpos = 0
            else:
                state = "queued"
                active_form = "tool-orb" if needs_appr else shape_id
                disposition = "queued"
                qpos = int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state = 'queued'").fetchone()[0]) + 1

            task_id = str(uuid.uuid4())
            effect_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO phone_tasks("
                "task_id, effect_id, revision, idempotency_key, text, tool_form, active_form, "
                "state, needs_approval, device_id, created_at, updated_at"
                ") VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, effect_id, idempotency_key, text, tool_name, active_form, state, 1 if needs_appr else 0, device_id, now, now),
            )
            row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            conn.execute("COMMIT")
            return self._row_to_task(row), disposition, qpos
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def decide_task(self, *, task_id: str, decision: str, revision: int, summary: str = "") -> dict[str, Any]:
        now = time.time()
        clean_summary = str(summary or "").strip()[:240]
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            if row is None:
                raise KeyError(f"unknown task_id: {task_id}")
            cur_rev = int(row["revision"])
            if cur_rev != revision:
                raise ValueError(f"stale revision: expected {cur_rev}, got {revision}")
            cur_state = str(row["state"])
            if cur_state not in ("active", "waiting_approval", "queued"):
                raise ValueError(f"task already terminal: {cur_state}")

            if decision == "approve":
                if cur_state == "waiting_approval":
                    next_state, next_form, digest, res_sum = "active", "tool-" + str(row["tool_form"]), None, clean_summary or "Approved by user"
                else:
                    next_state, next_form = "completed", "joy"
                    digest = digest_result(task_id, str(row["effect_id"]), cur_rev + 1, decision, clean_summary)
                    res_sum = clean_summary or "Completed"
            elif decision == "complete":
                next_state, next_form = "completed", "joy"
                digest = digest_result(task_id, str(row["effect_id"]), cur_rev + 1, decision, clean_summary)
                res_sum = clean_summary or "Completed"
            elif decision == "reject":
                next_state, next_form = "rejected", "broken"
                digest = digest_result(task_id, str(row["effect_id"]), cur_rev + 1, decision, clean_summary)
                res_sum = clean_summary or "Rejected by user"
            else:
                raise ValueError(f"unsupported decision: {decision!r}")

            conn.execute(
                "UPDATE phone_tasks SET state = ?, active_form = ?, revision = ?, result_digest = ?, result_summary = ?, updated_at = ? WHERE task_id = ?",
                (next_state, next_form, cur_rev + 1, digest, res_sum, now, task_id),
            )
            if next_state in ("completed", "rejected"):
                self._promote_next_locked(conn, now)
            updated = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            conn.execute("COMMIT")
            return self._row_to_task(updated)
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def stop_active(self) -> int:
        now = time.time()
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            cur = conn.execute(
                "UPDATE phone_tasks SET state = 'stopped', active_form = 'tool-shield', revision = revision + 1, updated_at = ? "
                "WHERE state IN ('active', 'waiting_approval')",
                (now,),
            )
            conn.execute("COMMIT")
            return int(cur.rowcount or 0)
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _promote_next_locked(self, conn: sqlite3.Connection, now: float) -> None:
        if int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state IN ('active', 'waiting_approval')").fetchone()[0]) > 0:
            return
        nxt = conn.execute("SELECT * FROM phone_tasks WHERE state = 'queued' ORDER BY created_at ASC, rowid ASC LIMIT 1").fetchone()
        if nxt is None:
            return
        next_state = "waiting_approval" if int(nxt["needs_approval"]) else "active"
        next_form = "tool-orb" if next_state == "waiting_approval" else "tool-" + str(nxt["tool_form"])
        conn.execute(
            "UPDATE phone_tasks SET state = ?, active_form = ?, revision = revision + 1, updated_at = ? WHERE task_id = ?",
            (next_state, next_form, now, str(nxt["task_id"])),
        )

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        conn = self._conn()
        try:
            row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            return self._row_to_task(row) if row is not None else None
        finally:
            conn.close()

    def state_snapshot(self, *, stop_latched: bool, paired_devices_count: int, device_id: str | None) -> dict[str, Any]:
        conn = self._conn()
        try:
            active_row = conn.execute(
                "SELECT * FROM phone_tasks WHERE state IN ('active', 'waiting_approval') ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            queued_rows = conn.execute(
                "SELECT task_id, text, tool_form, state, needs_approval, created_at FROM phone_tasks "
                "WHERE state = 'queued' ORDER BY created_at ASC, rowid ASC LIMIT 8"
            ).fetchall()
            queue_depth = int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state = 'queued'").fetchone()[0])
            receipt_rows = conn.execute(
                "SELECT * FROM phone_tasks WHERE state IN ('completed', 'rejected', 'stopped') "
                "ORDER BY updated_at DESC LIMIT 5"
            ).fetchall()
        finally:
            conn.close()

        active_task = self._row_to_task(active_row) if active_row is not None else None
        if stop_latched:
            active_form, tool_form = "tool-shield", "shield"
        elif active_task is not None:
            active_form, tool_form = active_task["active_form"], active_task["tool_form"]
        else:
            active_form, tool_form = "breathe", "idle"
        return {
            "ok": True,
            "single_body": True,
            "active_task": active_task,
            "active_form": active_form,
            "tool_form": tool_form,
            "queue_depth": queue_depth,
            "queued_preview": [
                {"task_id": str(r["task_id"]), "text": str(r["text"])[:80], "tool_form": str(r["tool_form"]), "needs_approval": bool(r["needs_approval"])}
                for r in queued_rows
            ],
            "pending_approval": active_task if (active_task and active_task["state"] == "waiting_approval") else None,
            "recent_receipts": [self._row_to_task(r) for r in receipt_rows],
            "stop_latched": bool(stop_latched),
            "device_id": device_id,
            "paired_devices_count": int(paired_devices_count),
            "hardware_tested": False,
            "hardware_note": HARDWARE_NOTE_FALLBACK,
        }
