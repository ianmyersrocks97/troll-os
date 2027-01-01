"""Real pluggable Home PC job executors for Trollie Bridge.

Selected via `TROLLIE_EXECUTOR`:
- `llm`         : Read-only research/Q&A worker calling a local OpenAI-compatible LLM
                  at `TROLLIE_LLM_URL` (default `http://127.0.0.1:11434/v1`).
                  Refuses action/side-effect jobs explicitly (no filesystem/shell tools) while
                  allowing read-only questions like "what is the latest git commit about?".
- `coordinator` : Forwards tasks to a running local Troll OS Coordinator at
                  `TROLL_OS_COORDINATOR_URL` (default `http://127.0.0.1:8765`) using
                  `TROLL_OS_COORDINATOR_TOKEN`, forwarding ONLY explicitly `user_approved`
                  approvals, surfacing coordinator escalations to the phone, and forwarding STOP
                  off the event loop with honest incomplete-stop reporting.
- unset / `none`: Returns None so `/dispatch` honestly refuses with HTTP 503 instead of
                  faking completion.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any
import urllib.request

from job_manager import APPROVAL_HINT_RE, JobExecutor

_READ_ONLY_QUESTION_RE = re.compile(
    r"^\s*(?:what|who|when|where|why|how|explain|describe|summarize|tell\s+me\s+about|show\s+me\s+what)\b",
    re.IGNORECASE,
)

_SIDE_EFFECT_ACTION_RE = re.compile(
    r"\b(?:"
    r"delete|remove|wipe|overwrite|publish|ship|send|transfer|deploy|push|"
    r"execute|run\s+command|install|uninstall|kill|restart|shutdown|turn\s+off|power\s+off|"
    r"format|chmod|rename|clean\s+up|cleanup|empty\s+trash|"
    r"email\s+\w+|text\s+\w+|message\s+\w+|"
    r"move\s+(?:my|the|all|those|these)?\s*\w+|"
    r"commit\s+(?:my|the|all|these)?\s*(?:changes|files|code)"
    r")\b",
    re.IGNORECASE,
)


def _post_json_sync(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float = 45.0) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={"Content-Type": "application/json", **headers},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_json_sync(url: str, headers: dict[str, str], timeout: float = 15.0) -> dict[str, Any]:
    req = urllib.request.Request(url, method="GET", headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def is_side_effect_request(text: str, needs_approval: bool = False) -> bool:
    if needs_approval:
        return True
    clean = (text or "").strip()
    if not clean:
        return False
    # Allow clearly read-only questions like "What is the latest git commit about?" unless they contain explicit destructive verbs
    if _READ_ONLY_QUESTION_RE.match(clean) and not APPROVAL_HINT_RE.search(clean) and not _SIDE_EFFECT_ACTION_RE.search(clean):
        return False
    return bool(APPROVAL_HINT_RE.search(clean) or _SIDE_EFFECT_ACTION_RE.search(clean))


def make_local_llm_executor(
    *,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
) -> JobExecutor:
    endpoint = (base_url or os.environ.get("TROLLIE_LLM_URL", "http://127.0.0.1:11434/v1")).rstrip("/")
    chosen_model = model or os.environ.get("TROLLIE_LLM_MODEL", "qwen2.5:14b")
    key = api_key or os.environ.get("TROLLIE_LLM_API_KEY", "local")

    async def _run(job: dict[str, Any]) -> str:
        text = str(job.get("text") or "")
        if is_side_effect_request(text, bool(job.get("needs_approval"))):
            raise RuntimeError(
                "Local LLM executor is research/Q&A-only and has no PC filesystem, email, or shell tools. "
                "Switch TROLLIE_EXECUTOR=coordinator to execute side-effect actions."
            )

        payload = {
            "model": chosen_model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are Trollie's read-only Home PC research assistant. You have NO filesystem, "
                        "email, shell, or OS tools and must NEVER claim to have modified, deleted, sent, or run "
                        "anything on the PC. Answer concisely in 2-4 plain spoken sentences."
                    ),
                },
                {"role": "user", "content": text},
            ],
            "temperature": 0.3,
            "max_tokens": 256,
        }
        headers = {"Authorization": f"Bearer {key}"}
        data = await asyncio.to_thread(_post_json_sync, f"{endpoint}/chat/completions", payload, headers, 60.0)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("Local LLM returned no choices")
        content = str((choices[0].get("message") or {}).get("content") or "").strip()
        if not content:
            raise RuntimeError("Local LLM returned an empty answer")
        return f"[Answer only — no PC actions taken] {content}"

    return _run


class CoordinatorEscalationError(RuntimeError):
    """Raised when the upstream Troll OS Coordinator escalates an unapproved job to waiting_approval."""

    def __init__(self, coord_task_id: str, coord_revision: int, message: str = "Coordinator requires explicit user approval") -> None:
        super().__init__(message)
        self.coord_task_id = coord_task_id
        self.coord_revision = coord_revision


class CoordinatorExecutor:
    """Forwards jobs, ONLY explicit user_approved approvals, durable per-job rejects, and non-blocking STOP to Troll OS Coordinator."""

    def __init__(self, *, base_url: str | None = None, token: str | None = None, stop_timeout_s: float = 2.0) -> None:
        self.endpoint = (base_url or os.environ.get("TROLL_OS_COORDINATOR_URL", "http://127.0.0.1:8765")).rstrip("/")
        self.token = (token or os.environ.get("TROLL_OS_COORDINATOR_TOKEN", "")).strip()
        self.stop_timeout_s = stop_timeout_s
        # In-memory cache + optional SQLite persistence callback wired by DurableJobManager (survives restarts!)
        self._coord_jobs: dict[str, tuple[str, int, str]] = {}
        self._in_flight_tasks: dict[str, asyncio.Task[dict[str, Any]]] = {}
        self._rejected_before_submit: set[str] = set()
        self._pending_reject_tasks: set[asyncio.Task[None]] = set()
        self._persist_ref_cb: Any = None
        if not self.token:
            raise ValueError("TROLL_OS_COORDINATOR_TOKEN is required when TROLLIE_EXECUTOR=coordinator")

    def bind_ref_persister(self, cb: Any) -> None:
        self._persist_ref_cb = cb

    def _remember_coord_ref(self, bridge_task_id: str, coord_id: str, coord_rev: int, coord_eff: str) -> None:
        self._coord_jobs[bridge_task_id] = (coord_id, coord_rev, coord_eff)
        if callable(self._persist_ref_cb):
            try:
                self._persist_ref_cb(bridge_task_id, coord_id, coord_rev, coord_eff)
            except Exception:
                pass

    @property
    def _headers(self) -> dict[str, str]:
        return {"X-HG-Token": self.token}

    def forward_stop_sync(self) -> bool:
        """Forward global STOP to the Troll OS Coordinator. Returns False on HTTP 503 / network failure."""
        try:
            res = _post_json_sync(f"{self.endpoint}/api/v4/phone/stop", {}, self._headers, timeout=self.stop_timeout_s)
            if isinstance(res, dict) and res.get("stop_incomplete"):
                return False
            self._coord_jobs.clear()
            return True
        except Exception:
            return False

    async def forward_stop_async(self, retries: int = 2) -> bool:
        """Non-blocking STOP forwarding off the asyncio event loop with fast retries."""
        for attempt in range(max(1, retries)):
            ok = await asyncio.to_thread(self.forward_stop_sync)
            if ok:
                return True
            if attempt + 1 < retries:
                await asyncio.sleep(0.25)
        return False

    def _reject_coord_once_sync(self, coord_id: str, coord_rev: int, coord_eff: str) -> bool:
        # Refresh latest coordinator state & revision first
        try:
            cp = _get_json_sync(f"{self.endpoint}/api/v4/phone/checkpoint/{coord_id}", self._headers, timeout=5.0)
            st = str(cp.get("state") or "")
            if st in ("rejected", "stopped", "completed", "failed"):
                return True
            if st == "queued":
                # Coordinator refuses /approve reject on queued tasks — caller must retry/report incomplete!
                return False
            coord_rev = int(cp.get("revision") or coord_rev)
            coord_eff = str(cp.get("effect_id") or coord_eff)
        except Exception:
            pass
        try:
            _post_json_sync(
                f"{self.endpoint}/api/v4/phone/approve",
                {
                    "task_id": coord_id,
                    "decision": "reject",
                    "revision": coord_rev,
                    "effect_id": coord_eff,
                },
                self._headers,
                timeout=8.0,
            )
            return True
        except Exception:
            return False

    async def forward_reject_async(
        self,
        bridge_task_id: str,
        *,
        persisted_ref: tuple[str, int, str] | None = None,
        retries: int = 3,
        was_active: bool = False,
        idempotency_key: str | None = None,
    ) -> bool:
        """N4: Reject ONLY this specific coordinator job (works across restarts, retries transient 503s,
        and shields in-flight /command submissions). Durable retries are owned exclusively by
        DurableJobManager.start_pending_reject_retries() with backoff (no duplicate retry tasks!)."""
        info = self._coord_jobs.get(bridge_task_id) or persisted_ref
        if not info:
            in_flight = self._in_flight_tasks.get(bridge_task_id)
            if in_flight is not None:
                self._rejected_before_submit.add(bridge_task_id)
                try:
                    res = await asyncio.wait_for(asyncio.shield(in_flight), timeout=3.0)
                    coord_task = (res or {}).get("task") or {}
                    cid = coord_task.get("task_id")
                    if cid:
                        crev = int(coord_task.get("revision") or 1)
                        ceff = str(coord_task.get("effect_id") or "")
                        self._remember_coord_ref(bridge_task_id, cid, crev, ceff)
                        info = (cid, crev, ceff)
                        self._rejected_before_submit.discard(bridge_task_id)
                except asyncio.TimeoutError:
                    self._schedule_post_submit_reject(bridge_task_id, in_flight)
                    return False
                except Exception:
                    # Do NOT return True here: coordinator may return 503 after already queueing the job.
                    # Fall through to the /state idempotency_key lookup below!
                    self._rejected_before_submit.discard(bridge_task_id)
            if not info and was_active and idempotency_key:
                # Crash recovery mid-/command: inspect coordinator /state to see if our idempotency_key landed!
                try:
                    st = await asyncio.to_thread(_get_json_sync, f"{self.endpoint}/api/v4/phone/state", self._headers, 5.0)
                    active_t = st.get("active_task") or {}
                    if active_t.get("idempotency_key") == idempotency_key and active_t.get("task_id"):
                        cid = str(active_t["task_id"])
                        crev = int(active_t.get("revision") or 1)
                        ceff = str(active_t.get("effect_id") or "")
                        self._remember_coord_ref(bridge_task_id, cid, crev, ceff)
                        info = (cid, crev, ceff)
                except Exception:
                    return False
            if not info:
                return not was_active

        coord_id, coord_rev, coord_eff = info
        for attempt in range(max(1, retries)):
            ok = await asyncio.to_thread(self._reject_coord_once_sync, coord_id, coord_rev, coord_eff)
            if ok:
                self._coord_jobs.pop(bridge_task_id, None)
                return True
            if attempt + 1 < retries:
                await asyncio.sleep(0.25)

        return False

    def _schedule_post_submit_reject(self, bridge_task_id: str, submit_task: asyncio.Task[dict[str, Any]]) -> None:
        async def _finish() -> None:
            try:
                res = await submit_task
                coord_task = (res or {}).get("task") or {}
                cid = coord_task.get("task_id")
                if cid:
                    crev = int(coord_task.get("revision") or 1)
                    ceff = str(coord_task.get("effect_id") or "")
                    self._remember_coord_ref(bridge_task_id, cid, crev, ceff)
                    await self.forward_reject_async(bridge_task_id, persisted_ref=(cid, crev, ceff))
            except Exception:
                pass
            finally:
                self._rejected_before_submit.discard(bridge_task_id)

        t = asyncio.create_task(_finish())
        self._pending_reject_tasks.add(t)
        t.add_done_callback(self._pending_reject_tasks.discard)

    async def __call__(self, job: dict[str, Any]) -> str:
        bridge_task_id = str(job.get("task_id") or "")
        explicitly_approved = bool(job.get("user_approved"))

        # Recover persisted coordinator reference after bridge restart if present
        persisted_id = job.get("coord_task_id")
        if persisted_id and bridge_task_id not in self._coord_jobs:
            self._coord_jobs[bridge_task_id] = (
                str(persisted_id),
                int(job.get("coord_revision") or 1),
                str(job.get("coord_effect_id") or ""),
            )

        existing = self._coord_jobs.get(bridge_task_id)
        if existing and explicitly_approved:
            coord_id, coord_rev, coord_eff = existing
            await asyncio.to_thread(
                _post_json_sync,
                f"{self.endpoint}/api/v4/phone/approve",
                {
                    "task_id": coord_id,
                    "decision": "approve",
                    "revision": coord_rev,
                    "effect_id": coord_eff,
                },
                self._headers,
                15.0,
            )
        else:
            submit_task = asyncio.create_task(
                asyncio.to_thread(
                    _post_json_sync,
                    f"{self.endpoint}/api/v4/phone/command",
                    {"text": job["text"], "idempotency_key": job["idempotency_key"]},
                    self._headers,
                    20.0,
                )
            )
            self._in_flight_tasks[bridge_task_id] = submit_task
            try:
                res = await asyncio.shield(submit_task)
            except asyncio.CancelledError:
                # N4: Runner cancelled mid-submit; if user rejected it, forward_reject_async handles rejection via submit_task!
                if bridge_task_id in self._rejected_before_submit:
                    self._schedule_post_submit_reject(bridge_task_id, submit_task)
                raise
            finally:
                if self._in_flight_tasks.get(bridge_task_id) is submit_task:
                    self._in_flight_tasks.pop(bridge_task_id, None)

            coord_task = res.get("task") or {}
            coord_id = coord_task.get("task_id")
            if not coord_id:
                return f"Forwarded to Troll OS Coordinator ({res.get('disposition', 'accepted')})."

            coord_rev = int(coord_task.get("revision") or 1)
            coord_eff = str(coord_task.get("effect_id") or "")
            self._remember_coord_ref(bridge_task_id, coord_id, coord_rev, coord_eff)

            # N4: If the user rejected this job WHILE /command was in flight, immediately reject on coordinator!
            if bridge_task_id in self._rejected_before_submit:
                self._rejected_before_submit.discard(bridge_task_id)
                await self.forward_reject_async(bridge_task_id)
                raise asyncio.CancelledError("Rejected while coordinator submit was in flight")

            if coord_task.get("state") == "waiting_approval":
                if explicitly_approved:
                    await asyncio.to_thread(
                        _post_json_sync,
                        f"{self.endpoint}/api/v4/phone/approve",
                        {
                            "task_id": coord_id,
                            "decision": "approve",
                            "revision": coord_rev,
                            "effect_id": coord_eff,
                        },
                        self._headers,
                        15.0,
                    )
                else:
                    raise CoordinatorEscalationError(coord_id, coord_rev)

        try:
            for _ in range(120):
                await asyncio.sleep(1.0)
                cp = await asyncio.to_thread(
                    _get_json_sync,
                    f"{self.endpoint}/api/v4/phone/checkpoint/{coord_id}",
                    self._headers,
                    10.0,
                )
                st = cp.get("state")
                cur_rev = int(cp.get("revision") or 1)
                cur_eff = str(cp.get("effect_id") or "")
                self._remember_coord_ref(bridge_task_id, coord_id, cur_rev, cur_eff)

                if st == "waiting_approval":
                    if explicitly_approved:
                        await asyncio.to_thread(
                            _post_json_sync,
                            f"{self.endpoint}/api/v4/phone/approve",
                            {
                                "task_id": coord_id,
                                "decision": "approve",
                                "revision": cur_rev,
                                "effect_id": cur_eff,
                            },
                            self._headers,
                            15.0,
                        )
                        continue
                    raise CoordinatorEscalationError(coord_id, cur_rev)
                if st == "completed":
                    self._coord_jobs.pop(bridge_task_id, None)
                    return f"Troll OS Coordinator completed job {coord_id}."
                if st in ("rejected", "stopped", "failed"):
                    self._coord_jobs.pop(bridge_task_id, None)
                    raise RuntimeError(f"Troll OS Coordinator ended job in state: {st}")
        except asyncio.CancelledError:
            raise
        self._coord_jobs.pop(bridge_task_id, None)
        raise TimeoutError(f"Timed out waiting for Troll OS Coordinator job {coord_id}")


def make_coordinator_executor(
    *,
    base_url: str | None = None,
    token: str | None = None,
) -> CoordinatorExecutor:
    return CoordinatorExecutor(base_url=base_url, token=token)


def resolve_executor_from_env() -> JobExecutor | None:
    kind = os.environ.get("TROLLIE_EXECUTOR", "").strip().lower()
    if not kind or kind == "none":
        return None
    if kind == "llm":
        return make_local_llm_executor()
    if kind == "coordinator":
        return make_coordinator_executor()
    raise ValueError(f"Unknown TROLLIE_EXECUTOR={kind!r}; expected 'llm', 'coordinator', or 'none'")
