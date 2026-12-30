"""Private HIVE reviews on the existing quiet clock. No goals, models or automatic changes."""
from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, Response

from .intent_jobs import _tx

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
KEEP = 7 * 86400
LIMIT = 128
PREFIX = "idle-review/"
REASONS = ("error", "blocked", "cleanup")
LOG = logging.getLogger(__name__)


def _read(store, pid):
    try:
        row = store.get(PREFIX + pid, {})
    except ValueError:
        row = None  # isolate invalid JSON just like a damaged row below
    cutoff = time.time() - KEEP
    facts = row.get("facts", []) if isinstance(row, dict) else None
    if (not isinstance(facts, list) or len(facts) > LIMIT or type(row.get("enabled", False)) is not bool
            or any(not isinstance(f, list) or len(f) != 3 or type(f[0]) not in (int, float)
                   or not isinstance(f[1], str) or f[2] not in REASONS for f in facts)):
        LOG.warning("Discarded invalid HIVE review state")
        store.set(PREFIX + pid, {})
        return {}
    if any(f[0] < cutoff for f in facts):
        # A summary may include the oldest item. Rebuild it from surviving evidence only.
        row = {"enabled": row["enabled"], "facts": [f for f in facts if f[0] >= cutoff]}
        store.set(PREFIX + pid, row)
    return row


def record_failure(store, pid, tool, reason):
    """Part of the terminal job transaction. Never pass the recipe, goal, output or error text."""
    try:
        if reason not in REASONS or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", tool):
            return
        row = _read(store, pid)
        if row.get("enabled"):
            facts = row.setdefault("facts", [])
            facts.append([time.time(), tool, reason])
            if len(facts) > LIMIT:
                row = {"enabled": True, "facts": facts[-LIMIT:]}
            store.set(PREFIX + pid, row)
    except Exception as exc:
        if not store.db.in_transaction:
            raise  # SQLite may already have rolled back the job's terminal transition.
        LOG.warning("HIVE missed a failure category (%s)", type(exc).__name__)


class HiveWorkers:
    def __init__(self, tasks, profile, gates, busy, stopped, clock_status=lambda: None):
        self.tasks, self.profile, self.gates = tasks, profile, gates
        self.busy, self.stopped = busy, stopped
        self._single = threading.Lock()
        self.running = None
        self.epoch = 0
        self.notice = {}
        self.retry = {}
        self.next_purge = 0.
        self.clock_status = clock_status
        self.last_beat = time.monotonic()

    @contextmanager
    def guard(self, ticket):
        if self.stopped():
            raise HTTPException(423, "STOP is on.")
        with self.gates.bound_action(*ticket):
            yield

    def control(self, ticket, pid, action):
        guard = (lambda: self.guard(ticket)) if action in ("enable", "run") else (
            lambda: self.gates.bound_profile(ticket[0]))
        with closing(self.tasks()) as ts, _tx(ts, guard):
            row = _read(ts.store, pid)
            if action:
                if action == "clear":
                    row = {"enabled": bool(row.get("enabled"))}
                elif action == "run":
                    if not row.get("enabled"):
                        raise HTTPException(409, "Turn on HIVE first.")
                    row["requested"] = True
                else:
                    row["enabled"] = action == "enable"
                ts.store.set(PREFIX + pid, row)
                self.epoch += 1
                self.notice.pop(pid, None)
                self.retry.pop(pid, None)
            enabled = bool(row.get("enabled"))
            running = self.running == pid
            pending = max(0, len(row.get("facts", [])) - row.get("processed", 0))
            if not enabled:
                message = "HIVE is off."
            elif running:
                message = "Reviewing recent failures."
            elif pending or row.get("requested"):
                message = self.clock_status()
                if not message and time.monotonic() - self.last_beat > 180:
                    message = "The review clock has stopped responding. Restart Troll OS. If this comes back, self-tuning needs repair."
                message = message or self.notice.get(pid) or "Queued for the next quiet minute."
            else:
                message = "HIVE is on. No new failures to review."
            last = row.get("last", 0)
            return dict(ok=True, enabled=enabled, running=running, pending=pending, message=message,
                        processed=row.get("processed", 0), drafts=row.get("drafts", []), briefing=row.get("briefing", ""),
                        last_run=datetime.fromtimestamp(last, timezone.utc).isoformat() if last else "")

    def router(self, owner, read_json):
        router = APIRouter(prefix="/api/self-tune/hive")

        @router.get("")
        async def status(request: Request, response: Response):
            owner(request, "Only the user can see HIVE reviews.")
            response.headers["Cache-Control"] = "no-store, private"
            return await asyncio.to_thread(self.control, *self.profile(), None)

        @router.post("/{action}")
        async def change(action: str, request: Request, response: Response):
            owner(request, "Only the user can control HIVE.")
            ticket, pid = self.profile()
            if action not in ("enable", "disable", "run", "clear"):
                raise HTTPException(404, "Unknown HIVE control.")
            body = await read_json(request, max_bytes=512)
            fields = ("profile_generation", "stop_generation")
            if set(body) != set(fields) or any(type(body[k]) is not int for k in fields):
                raise HTTPException(400, "Use the controls in Trollie.")
            if tuple(body[k] for k in fields) != ticket:
                raise HTTPException(409, "The profile or STOP changed. Reopen HIVE.")
            response.headers["Cache-Control"] = "no-store, private"
            return await asyncio.to_thread(self.control, ticket, pid, action)

        return router

    def beat(self):
        self.last_beat = time.monotonic()

    def tick(self):
        self.beat()
        if not self._single.acquire(False):
            return
        try:
            if self.stopped():
                return
            if time.monotonic() >= self.next_purge:
                # Expire old summaries for inactive profiles too. Never load their text into another review.
                with closing(self.tasks()) as ts, _tx(ts):
                    keys = ts.store.db.execute("SELECT key FROM kv WHERE key GLOB ?", (PREFIX + "*",)).fetchall()
                    for key in keys:
                        _read(ts.store, key[0][len(PREFIX):])
                self.next_purge = time.monotonic() + 3600
            ticket, pid = self.profile()
            self._review(ticket, pid)
        except (HTTPException, InterruptedError):
            pass  # The same pending facts will be reconsidered on a later quiet beat.
        except Exception as exc:
            LOG.warning("HIVE review unavailable (%s)", type(exc).__name__)
            if self.running:
                self.notice[self.running] = "Review paused after an error. HIVE will retry in five minutes."
                self.retry[self.running] = time.monotonic() + 300
        finally:
            self.running = None
            self._single.release()

    def _review(self, ticket, pid):
        epoch = self.epoch
        with closing(self.tasks()) as ts, _tx(ts):
            row = _read(ts.store, pid)
        if not row.get("enabled") or time.monotonic() < self.retry.get(pid, 0):
            return
        facts = row.get("facts", [])
        if not row.get("requested") and len(facts) == row.get("processed", 0):
            return
        if reason := self.busy():
            self.notice[pid] = "Waiting because " + reason + "." + (
                " If this stays, log out and in again." if "cannot tell" in reason else "")
            return
        self.running = pid
        deadline = time.monotonic() + 30
        next_check = 0.

        def waiting():
            nonlocal next_check
            if epoch != self.epoch or ticket != (self.gates.profile_gen, self.gates.stop_gen):
                return True
            now = time.monotonic()
            if now >= deadline:
                raise TimeoutError
            if now >= next_check:
                next_check = now + .5
                return self.stopped() or bool(self.busy())
            return False

        from scaffold.learning.hive_cycle import run_cycle
        result = run_cycle([(tool, why) for _, tool, why in facts], waiting)
        if waiting() or self.busy():
            return
        with closing(self.tasks()) as ts, _tx(ts, lambda: self.guard(ticket)):
            current = _read(ts.store, pid)
            if epoch != self.epoch or current != row:
                return  # A clear, new evidence or a change of mind always wins.
            current.update(last=time.time(), requested=False, processed=result["processed"],
                           drafts=result["drafts"], briefing=result["briefing"])
            ts.store.set(PREFIX + pid, current)
        self.notice.pop(pid, None)
        self.retry.pop(pid, None)
