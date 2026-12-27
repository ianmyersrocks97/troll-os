"""Encrypted-capable SQLite persistence and strict single-Genie slot scheduler for `/api/v4/phone/*`."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Callable

HARDWARE_NOTE_FALLBACK = "software protocol verified; physical Pixel 10 pairing deferred per D-PHONE"
APPROVAL_HINT_RE = re.compile(r"\b(?:approve|approval|delete|remove|publish|ship|send|transfer)\b", re.IGNORECASE)
_SQLITE_MAGIC = b"SQLite format 3\x00"


class PhoneStorageError(RuntimeError):
    """Normalized backend storage error covering both sqlite3 and sqlcipher3 exceptions."""


def is_db_error(exc: BaseException) -> bool:
    return isinstance(exc, (PhoneStorageError, sqlite3.Error, OSError)) or type(exc).__module__.startswith(("sqlite3", "sqlcipher3"))


ALLOWED_TRANSITIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("waiting_approval", "approve"): ("active", "__tool__"),
    ("waiting_approval", "reject"): ("rejected", "broken"),
    ("active", "complete"): ("completed", "joy"),
    ("active", "reject"): ("rejected", "broken"),
}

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
CREATE TABLE IF NOT EXISTS phone_tasks (
    task_id              TEXT PRIMARY KEY,
    effect_id            TEXT NOT NULL,
    revision             INTEGER NOT NULL DEFAULT 1,
    idempotency_key      TEXT NOT NULL UNIQUE,
    text                 TEXT NOT NULL,
    tool_form            TEXT NOT NULL,
    active_form          TEXT NOT NULL,
    state                TEXT NOT NULL CHECK (state IN ('active','waiting_approval','queued','completed','rejected','stopped')),
    needs_approval       INTEGER NOT NULL DEFAULT 0 CHECK (needs_approval IN (0, 1)),
    progress             REAL,
    coordinator_task_id  TEXT,
    firewall_proposal_id TEXT,
    sync_pending         INTEGER NOT NULL DEFAULT 1,
    last_decision        TEXT,
    promoted_task_id     TEXT,
    result_digest        TEXT,
    result_summary       TEXT,
    device_id            TEXT,
    created_at           REAL NOT NULL,
    updated_at           REAL NOT NULL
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
    def __init__(self, db_path: Path, *, get_db_key_hex: Callable[[], str | None] | None = None) -> None:
        self.db_path = Path(db_path)
        self._get_db_key_hex = get_db_key_hex
        self._header_checked = False
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = self._conn()
            try:
                conn.executescript(_SCHEMA)
                cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(phone_tasks)").fetchall()}
                for col, ddl in (
                    ("coordinator_task_id", "TEXT"), ("progress", "REAL"), ("firewall_proposal_id", "TEXT"),
                    ("sync_pending", "INTEGER NOT NULL DEFAULT 0"), ("last_decision", "TEXT"), ("promoted_task_id", "TEXT"),
                ):
                    if col not in cols:
                        conn.execute(f"ALTER TABLE phone_tasks ADD COLUMN {col} {ddl}")
            finally: conn.close()
        except PhoneStorageError: raise
        except BaseException as exc:
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise

    def _check_plaintext_header_once(self) -> None:
        if self._header_checked:
            return
        if self.db_path.exists():
            with self.db_path.open("rb") as fh:
                hdr = fh.read(16)
            if hdr == _SQLITE_MAGIC:
                raise ValueError("HV4-01: refusing to open plaintext phone_companion.sqlite under encrypted vault")
        self._header_checked = True

    def _conn(self) -> Any:
        try:
            key_hex = self._get_db_key_hex() if self._get_db_key_hex is not None else None
            if key_hex is not None:
                self._check_plaintext_header_once()
                import sqlcipher3.dbapi2 as sqlcipher

                conn = sqlcipher.connect(str(self.db_path), timeout=5.0, isolation_level=None)
                conn.execute("PRAGMA cipher_log_level = NONE")
                conn.execute(f"PRAGMA key = \"x'{key_hex}'\"")
                conn.execute("PRAGMA cipher_compatibility = 4")
                conn.execute("PRAGMA secure_delete = ON")
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA busy_timeout = 5000")
                conn.row_factory = sqlcipher.Row
                return conn
            conn = sqlite3.connect(str(self.db_path), timeout=5.0, isolation_level=None)
            conn.execute("PRAGMA secure_delete = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.row_factory = sqlite3.Row
            return conn
        except ValueError:
            raise
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise

    def _row_to_task(self, row: Any) -> dict[str, Any]:
        prog = row["progress"]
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
            "progress": float(prog) if prog is not None else None,
            "coordinator_task_id": row["coordinator_task_id"],
            "firewall_proposal_id": row["firewall_proposal_id"],
            "sync_pending": int(row["sync_pending"]) == 1,
            "sync_failed": int(row["sync_pending"]) < 0,
            "last_decision": row["last_decision"],
            "promoted_task_id": row["promoted_task_id"],
            "result_digest": row["result_digest"],
            "result_summary": row["result_summary"],
            "device_id": row["device_id"],
            "execution_mode": "governed_task_ledger",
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
        coordinator_task_id: str | None = None,
        firewall_proposal_id: str | None = None,
    ) -> tuple[dict[str, Any], str, int]:
        """Insert or replay command under strict single-Genie FIFO slot enforcement."""
        now = time.time()
        shape_id, tool_name = classify_tool_form(text)
        needs_appr = bool(requires_approval or APPROVAL_HINT_RE.search(text) or firewall_proposal_id)
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT rowid, * FROM phone_tasks WHERE idempotency_key = ?", (idempotency_key,)).fetchone()
            if existing is not None:
                task = self._row_to_task(existing)
                qpos = 0
                if task["state"] == "queued" and not task.get("sync_failed"):
                    qpos = int(conn.execute(
                        "SELECT COUNT(*) FROM phone_tasks WHERE state = 'queued' AND sync_pending >= 0 AND (created_at < ? OR (created_at = ? AND rowid <= ?))",
                        (task["created_at"], task["created_at"], int(existing["rowid"])),
                    ).fetchone()[0])
                conn.execute("COMMIT")
                return task, "duplicate", qpos

            busy = int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state IN ('active', 'waiting_approval') AND sync_pending >= 0").fetchone()[0])
            queued_count = int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state = 'queued' AND sync_pending >= 0").fetchone()[0])
            if busy == 0 and queued_count == 0:
                state = "waiting_approval" if needs_appr else "active"
                active_form = "tool-orb" if needs_appr else shape_id
                progress = 0.0 if needs_appr else None
                disposition, qpos = "active", 0
            else:
                state, active_form, progress, disposition, qpos = (
                    "queued", "tool-orb" if needs_appr else shape_id, 0.0, "queued", queued_count + 1
                )

            task_id, effect_id = str(uuid.uuid4()), str(uuid.uuid4())
            conn.execute(
                "INSERT INTO phone_tasks("
                "task_id, effect_id, revision, idempotency_key, text, tool_form, active_form, "
                "state, needs_approval, progress, coordinator_task_id, firewall_proposal_id, "
                "sync_pending, device_id, created_at, updated_at"
                ") VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                (
                    task_id, effect_id, idempotency_key, text, tool_name, active_form,
                    state, 1 if needs_appr else 0, progress, coordinator_task_id, firewall_proposal_id,
                    device_id, now, now,
                ),
            )
            row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            conn.execute("COMMIT")
            return self._row_to_task(row), disposition, qpos
        except BaseException as exc:
            try: conn.execute("ROLLBACK")
            except BaseException: pass
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def set_coordinator_task_id(self, task_id: str, coordinator_task_id: str) -> None:
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE phone_tasks SET coordinator_task_id = ? WHERE task_id = ?", (coordinator_task_id, task_id))
            conn.execute("COMMIT")
        except BaseException as exc:
            try: conn.execute("ROLLBACK")
            except BaseException: pass
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def decide_task(
        self,
        *,
        task_id: str,
        decision: str,
        revision: int,
        summary: str = "",
        stop_latched: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        if stop_latched and decision in ("approve", "complete"):
            raise PermissionError("STOP is latched; clear stop before advancing tasks")
        now = time.time()
        clean_summary = str(summary or "").strip()[:240]
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            if row is None:
                raise KeyError(f"unknown task_id: {task_id}")
            if int(row["sync_pending"]) < 0:
                raise ValueError("task is quarantined due to invalid data")
            cur_rev = int(row["revision"])
            if cur_rev != revision:
                raise ValueError(f"stale revision: expected {cur_rev}, got {revision}")
            cur_state = str(row["state"])
            if cur_state == "queued":
                raise ValueError("queued task must await promotion before decision")
            if cur_state not in ("active", "waiting_approval"):
                raise ValueError(f"task already terminal: {cur_state}")

            trans = ALLOWED_TRANSITIONS.get((cur_state, decision))
            if trans is None:
                raise ValueError(f"invalid transition: cannot {decision!r} task in state {cur_state!r}")
            next_state, form_spec = trans
            next_form = "tool-" + str(row["tool_form"]) if form_spec == "__tool__" else form_spec
            if next_state == "active":
                digest, progress, res_sum = None, None, clean_summary or "Approved by user"
            elif next_state == "completed":
                digest = digest_result(task_id, str(row["effect_id"]), cur_rev + 1, decision, clean_summary)
                progress, res_sum = 1.0, clean_summary or "Completed"
            else:
                digest = digest_result(task_id, str(row["effect_id"]), cur_rev + 1, decision, clean_summary)
                progress, res_sum = 0.0, clean_summary or "Rejected by user"

            conn.execute(
                "UPDATE phone_tasks SET state = ?, active_form = ?, revision = ?, progress = ?, "
                "sync_pending = 1, last_decision = ?, result_digest = ?, result_summary = ?, updated_at = ? WHERE task_id = ?",
                (next_state, next_form, cur_rev + 1, progress, decision, digest, res_sum, now, task_id),
            )
            promoted_id = self._promote_next_locked(conn, now) if (next_state in ("completed", "rejected") and not stop_latched) else None
            if promoted_id is not None:
                conn.execute("UPDATE phone_tasks SET promoted_task_id = ? WHERE task_id = ?", (promoted_id, task_id))
            updated = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            promoted_row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (promoted_id,)).fetchone() if promoted_id else None
            conn.execute("COMMIT")
            return self._row_to_task(updated), (self._row_to_task(promoted_row) if promoted_row else None)
        except BaseException as exc:
            try: conn.execute("ROLLBACK")
            except BaseException: pass
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def resume_queue(self, *, stop_latched: bool) -> dict[str, Any] | None:
        if stop_latched:
            raise PermissionError("STOP is latched; clear stop before resuming queue")
        now = time.time()
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            promoted_id = self._promote_next_locked(conn, now)
            row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (promoted_id,)).fetchone() if promoted_id else None
            conn.execute("COMMIT")
            return self._row_to_task(row) if row is not None else None
        except BaseException as exc:
            try: conn.execute("ROLLBACK")
            except BaseException: pass
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def stop_active(self) -> list[dict[str, Any]]:
        now = time.time()
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute("SELECT task_id FROM phone_tasks WHERE state IN ('active', 'waiting_approval') AND sync_pending >= 0").fetchall()
            ids = [str(r["task_id"]) for r in rows]
            stopped: list[dict[str, Any]] = []
            if ids:
                ph = ",".join("?" for _ in ids)
                conn.execute(
                    f"UPDATE phone_tasks SET state = 'stopped', active_form = 'tool-shield', progress = 0.0, "
                    f"sync_pending = 1, last_decision = 'stop', revision = revision + 1, updated_at = ? WHERE task_id IN ({ph})",
                    (now, *ids),
                )
                stopped = [self._row_to_task(r) for r in conn.execute(f"SELECT * FROM phone_tasks WHERE task_id IN ({ph})", tuple(ids)).fetchall()]
            conn.execute("COMMIT")
            return stopped
        except BaseException as exc:
            try: conn.execute("ROLLBACK")
            except BaseException: pass
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def _promote_next_locked(self, conn: Any, now: float) -> str | None:
        if int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state IN ('active', 'waiting_approval') AND sync_pending >= 0").fetchone()[0]) > 0:
            return None
        nxt = conn.execute("SELECT * FROM phone_tasks WHERE state = 'queued' AND sync_pending >= 0 ORDER BY created_at ASC, rowid ASC LIMIT 1").fetchone()
        if nxt is None:
            return None
        next_state = "waiting_approval" if int(nxt["needs_approval"]) else "active"
        next_form = "tool-orb" if next_state == "waiting_approval" else "tool-" + str(nxt["tool_form"])
        progress = 0.0 if next_state == "waiting_approval" else None
        tid = str(nxt["task_id"])
        conn.execute(
            "UPDATE phone_tasks SET state = ?, active_form = ?, progress = ?, sync_pending = 1, revision = revision + 1, updated_at = ? WHERE task_id = ?",
            (next_state, next_form, progress, now, tid),
        )
        return tid

    def get_by_idempotency_key(self, idempotency_key: str) -> tuple[dict[str, Any], int] | None:
        conn = self._conn()
        try:
            row = conn.execute("SELECT rowid, * FROM phone_tasks WHERE idempotency_key = ?", (idempotency_key,)).fetchone()
            if row is None:
                return None
            task = self._row_to_task(row)
            qpos = int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state = 'queued' AND sync_pending >= 0 AND (created_at < ? OR (created_at = ? AND rowid <= ?))", (task["created_at"], task["created_at"], int(row["rowid"]))).fetchone()[0]) if (task["state"] == "queued" and not task.get("sync_failed")) else 0
            return task, qpos
        except BaseException as exc:
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def list_unsynced_tasks(self) -> list[dict[str, Any]]:
        conn = self._conn()
        try:
            return [self._row_to_task(r) for r in conn.execute("SELECT * FROM phone_tasks WHERE sync_pending = 1 ORDER BY updated_at ASC, rowid ASC").fetchall()]
        except BaseException as exc:
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def mark_synced(self, task_id: str, expected_revision: int) -> None:
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE phone_tasks SET sync_pending = 0 WHERE task_id = ? AND revision = ?", (task_id, expected_revision))
            conn.execute("COMMIT")
        except BaseException as exc:
            try: conn.execute("ROLLBACK")
            except BaseException: pass
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def mark_sync_failed(self, task_id: str, expected_revision: int, reason: str) -> None:
        clean_reason = str(reason or "invalid task").strip()[:180]
        conn = self._conn()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE phone_tasks SET sync_pending = -1, result_summary = COALESCE(NULLIF(result_summary, ''), ?) WHERE task_id = ? AND revision = ?", (clean_reason, task_id, expected_revision))
            conn.execute("COMMIT")
        except BaseException as exc:
            try: conn.execute("ROLLBACK")
            except BaseException: pass
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        conn = self._conn()
        try:
            row = conn.execute("SELECT * FROM phone_tasks WHERE task_id = ?", (task_id,)).fetchone()
            return self._row_to_task(row) if row is not None else None
        except BaseException as exc:
            if is_db_error(exc): raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
        finally: conn.close()

    def state_snapshot(self, *, stop_latched: bool, paired_devices_count: int, device_id: str | None) -> dict[str, Any]:
        conn = self._conn()
        try:
            active_row = conn.execute(
                "SELECT * FROM phone_tasks WHERE state IN ('active', 'waiting_approval') AND sync_pending >= 0 ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            queued_rows = conn.execute(
                "SELECT task_id, text, tool_form, state, needs_approval, created_at FROM phone_tasks "
                "WHERE state = 'queued' AND sync_pending >= 0 ORDER BY created_at ASC, rowid ASC LIMIT 8"
            ).fetchall()
            queue_depth = int(conn.execute("SELECT COUNT(*) FROM phone_tasks WHERE state = 'queued' AND sync_pending >= 0").fetchone()[0])
            receipt_rows = conn.execute(
                "SELECT * FROM phone_tasks WHERE state IN ('completed', 'rejected', 'stopped') ORDER BY updated_at DESC LIMIT 5"
            ).fetchall()
        except BaseException as exc:
            if is_db_error(exc):
                raise PhoneStorageError(f"{type(exc).__name__}: {exc}") from exc
            raise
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
            "execution_mode": "governed_task_ledger",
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
