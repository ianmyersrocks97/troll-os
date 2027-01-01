"""Durable Home PC Job Manager (Hermes-Style Async Offloading + Background Persistence).

Safety & durability guarantees:
- No fake 50ms no-op execution: refuses dispatch when no real `executor` is configured.
- Handles executor exceptions cleanly via terminal `'failed'` state + promotes next queued job.
- Recovers orphaned `'active'` jobs at startup as `'failed'` (never blindly replaying side effects)
  and promotes any queued work cleanly when STOP is not latched.
- Cancels running asyncio task when an active job is rejected, completed remotely, or stopped.
- Uses `BEGIN IMMEDIATE` transactions so concurrent duplicate idempotency keys never raise IntegrityError.
- Runs UnifiedPush / ntfy notifications in `asyncio.to_thread` so slow pushes never block STOP or the event loop.
- Matches Troll OS STOP safety: `resume_queue()` refuses while STOP is latched; only `pc_clear_stop()`
  (PC-local user action) clears STOP.
"""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Awaitable, Callable, Iterator
import urllib.request
import uuid

APPROVAL_HINT_RE = re.compile(
    r"\b(?:approve|approval|delete|remove|publish|ship|send|transfer|wipe|overwrite)\b",
    re.IGNORECASE,
)

TOOL_KEYWORDS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("tool-lens", "lens", re.compile(r"\b(?:research|search|look up|photo|image|inspect|scan|check online)\b", re.IGNORECASE)),
    ("tool-bench", "bench", re.compile(r"\b(?:code|script|test|debug|fix|refactor|repo|git|terminal)\b", re.IGNORECASE)),
    ("tool-anvil", "anvil", re.compile(r"\b(?:forge|build|compile|make|craft|render|apk|mesh|3d)\b", re.IGNORECASE)),
    ("tool-desk", "desk", re.compile(r"\b(?:doc|note|write|summary|pdf|deck|email|draft|report)\b", re.IGNORECASE)),
    ("tool-lyre", "lyre", re.compile(r"\b(?:audio|music|song|voice|podcast|sound|narration)\b", re.IGNORECASE)),
    ("tool-scale", "scale", re.compile(r"\b(?:compare|plan|schedule|budget|weigh|decide|rank)\b", re.IGNORECASE)),
    ("tool-chest", "chest", re.compile(r"\b(?:file|folder|archive|backup|vault|save|sync)\b", re.IGNORECASE)),
    ("tool-hammer", "hammer", re.compile(r"\b(?:repair|patch|clean|broken|error|crash|lint)\b", re.IGNORECASE)),
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bridge_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS phone_jobs (
    task_id         TEXT PRIMARY KEY,
    effect_id       TEXT NOT NULL,
    revision        INTEGER NOT NULL DEFAULT 1,
    idempotency_key TEXT NOT NULL UNIQUE,
    text            TEXT NOT NULL,
    tool_form       TEXT NOT NULL,
    active_form     TEXT NOT NULL,
    state           TEXT NOT NULL CHECK (state IN ('active','waiting_approval','queued','completed','rejected','stopped','failed')),
    needs_approval  INTEGER NOT NULL DEFAULT 0,
    user_approved   INTEGER NOT NULL DEFAULT 0,
    coord_task_id   TEXT,
    coord_revision  INTEGER,
    coord_effect_id TEXT,
    pending_coord_reject INTEGER NOT NULL DEFAULT 0,
    progress        REAL,
    result_summary  TEXT,
    result_digest   TEXT,
    device_id       TEXT,
    created_at      REAL NOT NULL,
    updated_at      REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_phone_jobs_state ON phone_jobs(state, created_at);
"""


class ExecutorUnavailableError(RuntimeError):
    """Raised when dispatch is attempted without a configured real job executor."""


def classify_tool_form(text: str, override: str | None = None) -> tuple[str, str]:
    if override and override in ("lens", "bench", "anvil", "desk", "lyre", "scale", "chest", "hammer"):
        return f"tool-{override}", override
    for shape_id, tool_name, pat in TOOL_KEYWORDS:
        if pat.search(text):
            return shape_id, tool_name
    return "tool-lens", "lens"


def compute_result_digest(task_id: str, effect_id: str, revision: int, decision: str, summary: str) -> str:
    payload = json.dumps(
        {
            "task_id": task_id,
            "effect_id": effect_id,
            "revision": revision,
            "decision": decision,
            "summary": summary,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass
class PushConfig:
    ntfy_url: str | None = None
    bearer_token: str | None = None


def send_unified_push_sync(push: PushConfig, *, title: str, message: str, job_id: str) -> bool:
    """Blocking HTTP POST to self-hosted ntfy / UnifiedPush (call via asyncio.to_thread)."""
    if not push.ntfy_url:
        return False
    req = urllib.request.Request(
        push.ntfy_url,
        data=message.encode("utf-8"),
        method="POST",
        headers={
            "Title": title,
            "Tags": "trollie,pc-done",
            "X-Trollie-Job-Id": job_id,
            **({"Authorization": f"Bearer {push.bearer_token}"} if push.bearer_token else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


JobExecutor = Callable[[dict[str, Any]], Awaitable[str]]


class DurableJobManager:
    def __init__(
        self,
        db_path: Path,
        *,
        executor: JobExecutor | None = None,
        push_config: PushConfig | None = None,
        on_event: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        recover_on_startup: bool = True,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._executor = executor
        self._push = push_config or PushConfig()
        self._on_event = on_event
        self._running_tasks: dict[str, asyncio.Task[None]] = {}
        self._init_db()
        bind_cb = getattr(self._executor, "bind_ref_persister", None)
        if callable(bind_cb):
            bind_cb(self.record_coordinator_ref)
        if recover_on_startup:
            self._recover_interrupted_jobs()

    def record_coordinator_ref(self, task_id: str, coord_task_id: str, coord_revision: int, coord_effect_id: str) -> None:
        with self._conn(immediate=True) as conn:
            conn.execute(
                "UPDATE phone_jobs SET coord_task_id=?, coord_revision=?, coord_effect_id=? WHERE task_id=?",
                (coord_task_id, coord_revision, coord_effect_id, task_id),
            )

    @property
    def has_executor(self) -> bool:
        return self._executor is not None

    @contextmanager
    def _conn(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, isolation_level=None if immediate else "")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            if immediate:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._conn() as conn:
            conn.executescript(_SCHEMA)
            # Safe schema upgrade for existing DBs missing user_approved
            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(phone_jobs)").fetchall()}
            if "user_approved" not in cols:
                conn.execute("ALTER TABLE phone_jobs ADD COLUMN user_approved INTEGER NOT NULL DEFAULT 0")
            if "coord_task_id" not in cols:
                conn.execute("ALTER TABLE phone_jobs ADD COLUMN coord_task_id TEXT")
            if "coord_revision" not in cols:
                conn.execute("ALTER TABLE phone_jobs ADD COLUMN coord_revision INTEGER")
            if "coord_effect_id" not in cols:
                conn.execute("ALTER TABLE phone_jobs ADD COLUMN coord_effect_id TEXT")
            if "pending_coord_reject" not in cols:
                conn.execute("ALTER TABLE phone_jobs ADD COLUMN pending_coord_reject INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                "INSERT OR IGNORE INTO bridge_meta(key, value) VALUES ('stop_latched', '0')"
            )
            conn.execute(
                "INSERT OR IGNORE INTO bridge_meta(key, value) VALUES ('stop_incomplete', '0')"
            )

    def _recover_interrupted_jobs(self) -> int:
        """Mark orphaned in-flight 'active' jobs from a prior crash/restart as 'failed'
        so the queue never deadlocks and side-effectful jobs are never blindly replayed,
        then promote the next queued job if STOP is not latched."""
        now = time.time()
        with self._conn(immediate=True) as conn:
            rows = conn.execute(
                "SELECT task_id, effect_id, revision FROM phone_jobs WHERE state='active'"
            ).fetchall()
            for r in rows:
                next_rev = int(r["revision"]) + 1
                msg = "Interrupted by PC Bridge restart; not auto-replayed for safety."
                digest = compute_result_digest(r["task_id"], r["effect_id"], next_rev, "fail", msg)
                conn.execute(
                    """UPDATE phone_jobs
                       SET state='failed', active_form='broken', revision=?, progress=0.0,
                           result_summary=?, result_digest=?, updated_at=?
                       WHERE task_id=?""",
                    (next_rev, msg, digest, now, r["task_id"]),
                )
            if rows:
                self._promote_next_locked(conn, now)
            return len(rows)

    def start_pending_active_jobs(self) -> None:
        """Start any active job promoted during startup recovery once an event loop is running."""
        if not self._executor or self.stop_latched:
            return
        with self._conn() as conn:
            row = conn.execute(
                "SELECT task_id FROM phone_jobs WHERE state='active' ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
        if row is not None:
            self.start_background_job(str(row["task_id"]))

    @property
    def stop_latched(self) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM bridge_meta WHERE key='stop_latched'").fetchone()
            return bool(row and row["value"] == "1")

    @property
    def stop_incomplete(self) -> bool:
        with self._conn() as conn:
            row = conn.execute("SELECT value FROM bridge_meta WHERE key='stop_incomplete'").fetchone()
            return bool(row and row["value"] == "1")

    def _set_stop_latched(self, latched: bool) -> None:
        with self._conn(immediate=True) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO bridge_meta(key, value) VALUES ('stop_latched', ?)",
                ("1" if latched else "0",),
            )
            if not latched:
                conn.execute(
                    "INSERT OR REPLACE INTO bridge_meta(key, value) VALUES ('stop_incomplete', '0')"
                )

    def _set_stop_incomplete(self, incomplete: bool) -> None:
        with self._conn(immediate=True) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO bridge_meta(key, value) VALUES ('stop_incomplete', ?)",
                ("1" if incomplete else "0",),
            )

    def _row_to_dict(self, row: sqlite3.Row | None) -> dict[str, Any] | None:
        if row is None:
            return None
        d = dict(row)
        d["needs_approval"] = bool(d["needs_approval"])
        d["user_approved"] = bool(d.get("user_approved", 0))
        return d

    def get_job(self, task_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()
            return self._row_to_dict(row)

    def get_by_idempotency_key(self, key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM phone_jobs WHERE idempotency_key=?", (key,)).fetchone()
            return self._row_to_dict(row)

    def state_snapshot(self, device_id: str | None = None) -> dict[str, Any]:
        latched = self.stop_latched
        with self._conn() as conn:
            active_row = conn.execute(
                "SELECT * FROM phone_jobs WHERE state IN ('active','waiting_approval') ORDER BY created_at ASC LIMIT 1"
            ).fetchone()
            queued_rows = conn.execute(
                "SELECT task_id, text, tool_form FROM phone_jobs WHERE state='queued' ORDER BY created_at ASC"
            ).fetchall()
            recent_rows = conn.execute(
                "SELECT * FROM phone_jobs WHERE state IN ('completed','rejected','stopped','failed') ORDER BY updated_at DESC LIMIT 6"
            ).fetchall()

        active = self._row_to_dict(active_row)
        active_form = "tool-shield" if latched else (active["active_form"] if active else "breathe")
        return {
            "ok": True,
            "stop_latched": latched,
            "stop_incomplete": self.stop_incomplete,
            "executor_configured": self.has_executor,
            "active_task": active,
            "active_form": active_form,
            "queue_depth": len(queued_rows),
            "queued_preview": [dict(r) for r in queued_rows[:6]],
            "recent_receipts": [self._row_to_dict(r) for r in recent_rows],
            "device_id": device_id,
        }

    def enqueue(
        self,
        *,
        text: str,
        idempotency_key: str,
        device_id: str | None = None,
        tool_form_override: str | None = None,
        requires_approval: bool = False,
    ) -> tuple[dict[str, Any], str]:
        if not self.has_executor:
            raise ExecutorUnavailableError(
                "No Home PC job executor is configured; connect a real Troll OS / research executor before dispatching jobs."
            )
        if self.stop_latched:
            raise PermissionError("STOP is latched; clear stop on PC before dispatching new work")

        shape_id, tool = classify_tool_form(text, tool_form_override)
        needs_appr = bool(requires_approval or APPROVAL_HINT_RE.search(text))
        now = time.time()
        task_id = str(uuid.uuid4())
        effect_id = str(uuid.uuid4())

        # BEGIN IMMEDIATE serializes concurrent duplicate idempotency_key inserts without IntegrityError
        with self._conn(immediate=True) as conn:
            existing = conn.execute(
                "SELECT * FROM phone_jobs WHERE idempotency_key=?", (idempotency_key,)
            ).fetchone()
            if existing is not None:
                job = self._row_to_dict(existing)
                assert job is not None
                return job, "duplicate"

            busy = conn.execute(
                "SELECT 1 FROM phone_jobs WHERE state IN ('active','waiting_approval') LIMIT 1"
            ).fetchone()
            if busy:
                state = "queued"
                active_form = shape_id
                disposition = "queued"
            elif needs_appr:
                state = "waiting_approval"
                active_form = "tool-orb"
                disposition = "waiting_approval"
            else:
                state = "active"
                active_form = shape_id
                disposition = "active"

            conn.execute(
                """INSERT INTO phone_jobs
                   (task_id, effect_id, revision, idempotency_key, text, tool_form, active_form,
                    state, needs_approval, progress, device_id, created_at, updated_at)
                   VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task_id,
                    effect_id,
                    idempotency_key,
                    text,
                    tool,
                    active_form,
                    state,
                    1 if needs_appr else 0,
                    0.0 if state in ("queued", "waiting_approval") else 0.05,
                    device_id,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()

        job = self._row_to_dict(row)
        assert job is not None
        return job, disposition

    def start_background_job(self, task_id: str) -> None:
        if not self._executor or task_id in self._running_tasks:
            return
        job = self.get_job(task_id)
        if not job or job["state"] != "active" or self.stop_latched:
            return
        executor = self._executor

        async def _runner() -> None:
            try:
                summary = await executor(job)
                if self.stop_latched:
                    return
                current = self.get_job(task_id)
                if not current or current["state"] != "active":
                    return
                completed, promoted = self.decide(
                    task_id=task_id,
                    decision="complete",
                    revision=int(current["revision"]),
                    summary=summary,
                )
                if self._on_event:
                    await self._on_event({"type": "job_completed", "job": completed})
                # Run blocking ntfy webhook off the event loop so STOP is never delayed
                await asyncio.to_thread(
                    send_unified_push_sync,
                    self._push,
                    title="Trollie PC Result Ready",
                    message=summary[:240],
                    job_id=task_id,
                )
                if promoted and promoted["state"] == "active":
                    if self._on_event:
                        await self._on_event({"type": "job_updated", "job": promoted})
                    self.start_background_job(promoted["task_id"])
                elif promoted and self._on_event:
                    await self._on_event({"type": "job_updated", "job": promoted})
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                current = self.get_job(task_id)
                if current and current["state"] == "active":
                    # R4-2 & R5 Medium: Pop _running_tasks BEFORE broadcasting waiting_approval so an immediate
                    # phone approval during the broadcast can ALWAYS start the runner!
                    if type(exc).__name__ == "CoordinatorEscalationError":
                        self._running_tasks.pop(task_id, None)
                        escalated = self.escalate_to_waiting_approval(
                            task_id=task_id,
                            revision=int(current["revision"]),
                            reason=str(exc),
                        )
                        if self._on_event:
                            await self._on_event({"type": "job_updated", "job": escalated})
                        return
                    failed, promoted = self.fail_job(
                        task_id=task_id,
                        revision=int(current["revision"]),
                        error_summary=f"PC executor failed: {type(exc).__name__}: {exc}",
                    )
                    if self._on_event:
                        await self._on_event({"type": "job_failed", "job": failed})
                    if promoted and promoted["state"] == "active":
                        if self._on_event:
                            await self._on_event({"type": "job_updated", "job": promoted})
                        self.start_background_job(promoted["task_id"])
                    elif promoted and self._on_event:
                        await self._on_event({"type": "job_updated", "job": promoted})
            finally:
                # N5: Only remove _running_tasks[task_id] if it still points to THIS task
                # (never evict a newer runner started during escalation broadcast!).
                if self._running_tasks.get(task_id) is asyncio.current_task():
                    self._running_tasks.pop(task_id, None)

        self._running_tasks[task_id] = asyncio.create_task(_runner())

    def escalate_to_waiting_approval(self, *, task_id: str, revision: int, reason: str) -> dict[str, Any]:
        """Surface an upstream coordinator escalation to the phone without ever auto-approving."""
        now = time.time()
        with self._conn(immediate=True) as conn:
            row = conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown task_id: {task_id}")
            if int(row["revision"]) != revision:
                raise ValueError("Stale revision")
            conn.execute(
                """UPDATE phone_jobs
                   SET state='waiting_approval', active_form='tool-orb', needs_approval=1,
                       user_approved=0, revision=?, progress=0.0, result_summary=?, updated_at=?
                   WHERE task_id=?""",
                (revision + 1, reason, now, task_id),
            )
            updated = self._row_to_dict(
                conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()
            )
        assert updated is not None
        return updated

    def fail_job(self, *, task_id: str, revision: int, error_summary: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
        now = time.time()
        with self._conn(immediate=True) as conn:
            row = conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown task_id: {task_id}")
            if int(row["revision"]) != revision:
                raise ValueError("Stale revision")
            next_rev = revision + 1
            digest = compute_result_digest(task_id, row["effect_id"], next_rev, "fail", error_summary)
            conn.execute(
                """UPDATE phone_jobs
                   SET state='failed', active_form='broken', revision=?, progress=0.0,
                       result_summary=?, result_digest=?, updated_at=?
                   WHERE task_id=?""",
                (next_rev, error_summary, digest, now, task_id),
            )
            promoted = self._promote_next_locked(conn, now)
            updated = self._row_to_dict(
                conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()
            )
        assert updated is not None
        return updated, promoted

    def _promote_next_locked(self, conn: sqlite3.Connection, now: float) -> dict[str, Any] | None:
        stop_row = conn.execute("SELECT value FROM bridge_meta WHERE key='stop_latched'").fetchone()
        if stop_row and stop_row["value"] == "1":
            return None
        busy = conn.execute(
            "SELECT 1 FROM phone_jobs WHERE state IN ('active','waiting_approval') LIMIT 1"
        ).fetchone()
        if busy is not None:
            return None
        qrow = conn.execute(
            "SELECT * FROM phone_jobs WHERE state='queued' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        if qrow is None:
            return None
        p_needs = bool(qrow["needs_approval"])
        p_state = "waiting_approval" if p_needs else "active"
        p_form = "tool-orb" if p_needs else f"tool-{qrow['tool_form']}"
        conn.execute(
            "UPDATE phone_jobs SET state=?, active_form=?, revision=revision+1, updated_at=? WHERE task_id=?",
            (p_state, p_form, now, qrow["task_id"]),
        )
        return self._row_to_dict(
            conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (qrow["task_id"],)).fetchone()
        )

    def decide(
        self,
        *,
        task_id: str,
        decision: str,
        revision: int,
        summary: str = "",
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        if decision not in ("approve", "reject", "complete"):
            raise ValueError("Invalid decision")
        if self.stop_latched and decision in ("approve", "complete"):
            raise PermissionError("STOP is latched")

        now = time.time()
        with self._conn(immediate=True) as conn:
            row = conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                raise KeyError(f"Unknown task_id: {task_id}")
            if int(row["revision"]) != revision:
                raise ValueError(f"Stale revision: expected {row['revision']}, got {revision}")

            cur_state = str(row["state"])
            next_rev = revision + 1
            next_user_approved = int(row["user_approved"]) if "user_approved" in row.keys() else 0
            has_coord_reject = callable(getattr(self._executor, "forward_reject_async", None)) or callable(
                getattr(self._executor, "forward_reject_sync", None)
            )
            next_pending_reject = int(row["pending_coord_reject"]) if "pending_coord_reject" in row.keys() else 0
            if cur_state == "waiting_approval" and decision == "approve":
                next_state = "active"
                next_form = f"tool-{row['tool_form']}"
                next_user_approved = 1
                digest = None
                progress = 0.05
            elif cur_state in ("waiting_approval", "active") and decision == "reject":
                next_state = "rejected"
                next_form = "broken"
                digest = compute_result_digest(task_id, row["effect_id"], next_rev, "reject", summary)
                progress = 0.0
                # N4: Atomically persist pending_coord_reject=1 inside decide() whenever the job may exist on coordinator!
                if has_coord_reject and (cur_state == "active" or bool(row["coord_task_id"])):
                    next_pending_reject = 1
            elif cur_state == "active" and decision == "complete":
                next_state = "completed"
                next_form = "joy"
                digest = compute_result_digest(task_id, row["effect_id"], next_rev, "complete", summary)
                progress = 1.0
            else:
                raise ValueError(f"Cannot apply {decision} in state {cur_state}")

            conn.execute(
                """UPDATE phone_jobs
                   SET state=?, active_form=?, revision=?, user_approved=?, pending_coord_reject=?,
                       progress=?, result_summary=?, result_digest=?, updated_at=?
                   WHERE task_id=?""",
                (
                    next_state,
                    next_form,
                    next_rev,
                    next_user_approved,
                    next_pending_reject,
                    progress,
                    summary or row["result_summary"],
                    digest,
                    now,
                    task_id,
                ),
            )

            # Cancel running asyncio task whenever an active job terminates (rejected OR remotely completed)
            if next_state in ("rejected", "completed"):
                running = self._running_tasks.pop(task_id, None)
                if running and running is not asyncio.current_task():
                    running.cancel()

            promoted_dict = self._promote_next_locked(conn, now) if next_state in ("completed", "rejected") else None
            updated = self._row_to_dict(
                conn.execute("SELECT * FROM phone_jobs WHERE task_id=?", (task_id,)).fetchone()
            )
        assert updated is not None
        return updated, promoted_dict

    async def forward_rejection_to_executor(self, task_id: str) -> bool:
        """N4: Forward per-job rejection to downstream CoordinatorExecutor using persisted coord ref,
        and keep pending_coord_reject=1 until confirmed (with single backed-off durable loop)."""
        job = self.get_job(task_id)
        persisted_ref = None
        was_pending = bool(job and job.get("pending_coord_reject"))
        idem_key = str(job["idempotency_key"]) if job and job.get("idempotency_key") else None
        if job and job.get("coord_task_id"):
            persisted_ref = (
                str(job["coord_task_id"]),
                int(job.get("coord_revision") or 1),
                str(job.get("coord_effect_id") or ""),
            )
        fn_async = getattr(self._executor, "forward_reject_async", None)
        fn_sync = getattr(self._executor, "forward_reject_sync", None)
        ok = True
        if callable(fn_async):
            try:
                ok = bool(
                    await fn_async(
                        task_id,
                        persisted_ref=persisted_ref,
                        was_active=was_pending,
                        idempotency_key=idem_key,
                    )
                )
            except TypeError:
                ok = bool(await fn_async(task_id))
        elif callable(fn_sync):
            ok = bool(await asyncio.to_thread(fn_sync, task_id))
        self._set_pending_coord_reject(task_id, not ok)
        if not ok:
            self.start_pending_reject_retries()
        return ok

    def _set_pending_coord_reject(self, task_id: str, pending: bool) -> None:
        with self._conn(immediate=True) as conn:
            conn.execute(
                "UPDATE phone_jobs SET pending_coord_reject=? WHERE task_id=?",
                (1 if pending else 0, task_id),
            )

    def start_pending_reject_retries(self) -> None:
        """Single durable backed-off retry loop for pending coordinator rejects (survives restarts, never piles up!)."""
        existing = getattr(self, "_pending_reject_loop", None)
        if existing is not None and not existing.done():
            return
        if not (callable(getattr(self._executor, "forward_reject_async", None)) or callable(getattr(self._executor, "forward_reject_sync", None))):
            return

        async def _loop() -> None:
            delay = 0.5
            while True:
                with self._conn() as conn:
                    rows = conn.execute(
                        "SELECT task_id, idempotency_key, coord_task_id, coord_revision, coord_effect_id FROM phone_jobs WHERE pending_coord_reject=1"
                    ).fetchall()
                if not rows:
                    return
                any_cleared = False
                for r in rows:
                    tid = str(r["task_id"])
                    ref = (
                        (str(r["coord_task_id"]), int(r["coord_revision"] or 1), str(r["coord_effect_id"] or ""))
                        if r["coord_task_id"]
                        else None
                    )
                    fn_async = getattr(self._executor, "forward_reject_async", None)
                    ok = False
                    if callable(fn_async):
                        try:
                            ok = bool(
                                await fn_async(
                                    tid,
                                    persisted_ref=ref,
                                    retries=1,
                                    was_active=True,
                                    idempotency_key=str(r["idempotency_key"]),
                                )
                            )
                        except TypeError:
                            ok = bool(await fn_async(tid))
                    if ok:
                        self._set_pending_coord_reject(tid, False)
                        any_cleared = True
                delay = 0.5 if any_cleared else min(5.0, delay * 1.5)
                await asyncio.sleep(delay)

        try:
            self._pending_reject_loop = asyncio.create_task(_loop())
        except RuntimeError:
            pass

    def _stop_local_db(self) -> int:
        """N6: Atomically write stop_latched='1' AND stop_incomplete='1' (when a downstream coordinator exists)
        inside ONE single BEGIN IMMEDIATE SQLite transaction so CLI clear-stop can NEVER slip between writes!"""
        has_downstream_stop = callable(getattr(self._executor, "forward_stop_async", None)) or callable(
            getattr(self._executor, "forward_stop_sync", None)
        )
        for task in list(self._running_tasks.values()):
            task.cancel()
        self._running_tasks.clear()

        now = time.time()
        with self._conn(immediate=True) as conn:
            conn.execute("INSERT OR REPLACE INTO bridge_meta(key, value) VALUES ('stop_latched', '1')")
            if has_downstream_stop:
                conn.execute("INSERT OR REPLACE INTO bridge_meta(key, value) VALUES ('stop_incomplete', '1')")
            rows = conn.execute(
                "SELECT task_id, effect_id, revision FROM phone_jobs WHERE state IN ('active','waiting_approval')"
            ).fetchall()
            for r in rows:
                next_rev = int(r["revision"]) + 1
                digest = compute_result_digest(r["task_id"], r["effect_id"], next_rev, "stop", "Stopped by user")
                conn.execute(
                    """UPDATE phone_jobs
                       SET state='stopped', active_form='tool-shield', revision=?, result_digest=?, updated_at=?
                       WHERE task_id=?""",
                    (next_rev, digest, now, r["task_id"]),
                )
        return len(rows)

    def trigger_stop(self) -> int:
        """Synchronous STOP helper (updates DB first, then forwards downstream if applicable)."""
        count = self._stop_local_db()
        forward_stop = getattr(self._executor, "forward_stop_sync", None)
        if callable(forward_stop):
            ok = bool(forward_stop())
            self._set_stop_incomplete(not ok)
        else:
            self._set_stop_incomplete(False)
        return count

    async def trigger_stop_async(self) -> tuple[int, bool]:
        """R4-4: Update DB FIRST, forward downstream STOP off the event loop with retries,
        and honestly report whether downstream coordinator halt succeeded."""
        count = self._stop_local_db()
        forward_async = getattr(self._executor, "forward_stop_async", None)
        forward_sync = getattr(self._executor, "forward_stop_sync", None)
        confirmed = True
        if callable(forward_async):
            confirmed = bool(await forward_async())
        elif callable(forward_sync):
            confirmed = bool(await asyncio.to_thread(forward_sync))
        self._set_stop_incomplete(not confirmed)
        return count, confirmed

    def pc_clear_stop(self, *, force: bool = False) -> None:
        """N6: PC-local user operation to clear STOP latch. Refuses if stop_incomplete unless force=True."""
        if self.stop_incomplete and not force:
            raise PermissionError(
                "Downstream coordinator STOP is still incomplete; confirm coordinator halted or pass --force."
            )
        self._set_stop_latched(False)

    async def pc_clear_stop_async(self) -> None:
        """PC-local clear-stop that verifies any incomplete downstream coordinator STOP finished first."""
        if self.stop_incomplete:
            forward_async = getattr(self._executor, "forward_stop_async", None)
            forward_sync = getattr(self._executor, "forward_stop_sync", None)
            ok = True
            if callable(forward_async):
                ok = bool(await forward_async())
            elif callable(forward_sync):
                ok = bool(await asyncio.to_thread(forward_sync))
            if not ok:
                raise PermissionError(
                    "Downstream coordinator STOP is still incomplete; halt coordinator before clearing STOP."
                )
        self._set_stop_latched(False)

    def resume_queue(self) -> dict[str, Any] | None:
        """Promote the next queued job ONLY if STOP is already cleared on the PC and no job is active."""
        if self.stop_latched:
            raise PermissionError("STOP is latched; clear STOP on your home PC before resuming.")
        now = time.time()
        with self._conn(immediate=True) as conn:
            promoted = self._promote_next_locked(conn, now)
        if promoted and promoted["state"] == "active":
            self.start_background_job(promoted["task_id"])
        return promoted
