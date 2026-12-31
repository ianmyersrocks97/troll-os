"""Local creator jobs. The task index, output and Circle receipt share HIVE's store.

T2 is the sole dispatch authority. Capacity and inputs are checked before consuming it.
After a crash an interrupted task is visible, never automatically replayed.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path

from fastapi import HTTPException

from scaffold.coordinator.genie_actions import (
    ActionError, LABELS, checked_graph, describe, desk_drivers, portable_recipe, studio_drivers,
)
from scaffold.exec_graph import graph as eg
from scaffold.creative.design import ActionBlocked
from scaffold.capabilities.core import RecoveryRequired
from scaffold.learning.flight_recorder import safe_id
from scaffold.learning.self_tune import JOB_ORDER, WORKERS

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_OUTPUT = 32 * 1024 * 1024
TYPES = {".glb": "model/gltf-binary", ".png": "image/png", ".mp4": "video/mp4",
         ".html": "text/html", ".wav": "audio/wav", ".pdf": "application/pdf",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         ".txt": "text/plain", ".json": "application/json", ".md": "text/plain",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
         ".zip": "application/zip", ".mp3": "audio/mpeg", ".ics": "text/calendar", ".csv": "text/csv",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
         ".obj": "model/obj", ".stl": "model/stl"}
ACTIVE = ("queued", "running")


def _now():
    return int(time.time() * 1000)


@contextmanager
def _tx(tasks, commit_guard=nullcontext):
    db = tasks.store.db
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        with commit_guard():
            db.commit()
    except BaseException:
        db.rollback()
        raise


def _id(pid, prop_id, digest):
    return "genie-" + hashlib.sha256(f"{pid}/{prop_id}/{digest}".encode()).hexdigest()[:32]


def _transition(ts, task, state, message):
    task["state"] = task["run"]["state"] = task["recovery"]["step"] = state
    task["rev"] += 1
    task["run"]["error"] = message if state in ("cancelled", "failed") else None
    task["message"] = message
    ts._append_event(task, state, {})
    ts.store.set("task/" + task["id"], task)
    if state not in ACTIVE:
        key = "intent/active"
        ts.store.set(key, [t for t in ts.store.get(key, []) if t != task["id"]])


def _verify_ticket(ts, pid, spec):
    if spec.get("circle_use_id"):
        from scaffold.coordinator.circles import verify_circle_use
        try:
            verify_circle_use(ts, pid, spec["circle_use_id"], spec["recipe"])
        except (ValueError, PermissionError):
            raise ActionError("The shared version or membership changed. Reopen the tool in Circles.") from None


def job_kind(spec):
    """The registered action, never the request: it groups jobs that do the same work."""
    recipe = spec.get("recipe") or {"action": "desk", "params": {}}
    name = {"operation": "key", "engine": "engine"}.get(recipe["action"])
    return safe_id(recipe["params"][name] if name else recipe["action"])


def review_kind(spec, graph):
    if spec.get("recipe"):
        return job_kind(spec)
    # The last approved node is the text action. Never store the command template.
    name = graph["nodes"][-1]["layer3_execution"]["tool_name"]
    return name if name in LABELS else "document"


def result(task):
    return {"ok": task["state"] not in ("failed", "cancelled"), "task_id": task["id"],
            "message": task["message"], "task": task}


def cancel_active(ts):
    """Global STOP covers private jobs without publishing their IDs or contents."""
    if not ts.store.get("intent/active"):
        return
    with _tx(ts):
        for tid in ts.store.get("intent/active", []):
            task = ts.store.get("task/" + tid)
            if task and task.get("kind") == "intent" and task["state"] in ACTIVE:
                _transition(ts, task, "cancelled", "Stopped. No file was published.")


def verified_output(ts, task):
    if task["state"] != "done" or not task["outputs"]:
        raise HTTPException(409, "This job has no completed output.")
    item = task["outputs"][0]
    try:
        raw = base64.b64decode(ts.store.get("intent/output/" + task["id"]), validate=True)
        if len(raw) != item["bytes"] or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), item["sha256"]):
            raise ValueError
    except (TypeError, ValueError, KeyError):
        raise HTTPException(409, "The saved output failed verification. Recreate it from the approved settings.") from None
    return item, raw


class IntentJobs:
    def __init__(self, factory, stale, guard, changed=lambda: None, tuner=None):
        self.factory = factory
        self.stale = stale
        self.guard = guard
        self.pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="genie")
        self.tuner = tuner
        self._waiting = []
        self.slots = threading.BoundedSemaphore(8)
        self.session = secrets.token_hex(12)
        self.changed = changed
        self._cancels = {}
        self._lock = threading.Lock()
        # Serialize heavy GPU/media/sequential jobs so only one heavy job runs at a time on a 16 GB PC.
        self._heavy_lock = threading.Lock()

    def busy(self):
        with self._lock:
            return bool(self._cancels)

    def shutdown(self):
        with self._lock:
            for signal in self._cancels.values():
                signal.set()
        self.pool.shutdown(wait=True)

    def cancel(self, pid, tid, gen, gates):
        if not re.fullmatch(r"genie-[0-9a-f]{32}", tid):
            raise HTTPException(404, "Creator job not found.")
        with closing(self.factory()) as ts, _tx(ts, lambda: gates.bound_profile(gen)):
            try:
                task = ts.for_intents(pid).get_task(tid)
            except KeyError:
                raise HTTPException(404, "Creator job not found.") from None
            if task.get("kind") != "intent" or task.get("profile_id") != pid:
                raise HTTPException(404, "Creator job not found.")
            if task["state"] not in ACTIVE:
                raise HTTPException(409, "Only a queued or running job can be cancelled.")
            _transition(ts, task, "cancelled", "Cancelled. No file was published.")
        with self._lock:
            signal = self._cancels.get(tid)
            if signal is not None:
                signal.set()
        self.changed()
        return task

    def recover(self, stopped=False):
        """Single coordinator per state directory. In-flight private input never goes to disk. stopped: STOP ended the one before."""
        with closing(self.factory()) as ts:
            if not ts.store.get("intent/active"):
                return
            with _tx(ts):
                for tid in ts.store.get("intent/active", []):
                    task = ts.store.get("task/" + tid)
                    if task and task["kind"] == "intent" and task["state"] in ACTIVE:
                        _transition(ts, task, *(("cancelled", "Stopped. No file was published.") if stopped else
                                                ("failed", "Trollie restarted during this run. Review and approve it again.")))

    def lookup(self, pid, tid, output=False):
        if not isinstance(tid, str) or not re.fullmatch(r"genie-[0-9a-f]{32}", tid):
            raise HTTPException(404, "Creator job not found.")
        with closing(self.factory()) as ts:
            try:
                task = ts.for_intents(pid).get_task(tid)
            except KeyError:
                raise HTTPException(404, "Creator job not found.") from None
            if not output:
                return task
            return verified_output(ts, task)

    def check_ticket(self, pid, spec):
        """Refuse a stale or substituted shared version before showing approval.

        Admission is repeated during reservation, dispatch and publication, so
        a revocation after this check still prevents delivery and usage credit.
        """
        with closing(self.factory()) as ts:
            ts.for_intents(pid)
            _verify_ticket(ts, pid, spec)
            if ts.store.get(f"intent/ticket/{pid}/" + spec["circle_use_id"]):
                raise ActionError("This shared run was already approved. Reopen the tool in Circles.")

    def reserve(self, pid, prop_id, digest, graph, spec, consume, gen):
        if not self.slots.acquire(blocking=False):
            raise HTTPException(429, "Eight jobs are already waiting. Try this approval again shortly.")
        tid = _id(pid, prop_id, digest)
        try:
            recipe = spec.get("recipe")
            drivers = studio_drivers(recipe, lambda: False) if recipe else desk_drivers()
            g = checked_graph(spec.get("execution_graph", graph), drivers)
            goal = describe(recipe) if recipe else LABELS[g["nodes"][-1]["layer3_execution"]["tool_name"]]
            stamp = _now()
            task = {
                "v": 1, "id": tid, "kind": "intent", "rev": 0, "state": "queued", "goal": goal,
                "created": stamp, "updated": stamp, "profile_id": pid, "plan_sha256": digest,
                "role_id": "genie", "mode": "do", "inputs": {"files": [], "params": {}},
                "outputs": [], "authorized": [], "events": [], "trimmed": 0, "corrections": [],
                "versions": [], "teach_steps": [], "tile_id": None, "recovery": {"mode": "do", "version": 1},
                "run": {"state": "queued", "error": None}, "summary": {},
            }
            for key in ("circle_use_id", "parent_task_id"):
                if key in spec:
                    task[key] = spec[key]
            # Membrane owns a separate SQLite database. Its atomic one-shot
            # consume must never run under a Store writer lock or F17's gate.
            with closing(self.factory()) as ts:
                ts.for_intents(pid)
                _verify_ticket(ts, pid, spec)
                if ts.store.get("task/" + tid):
                    raise HTTPException(403, "This approval was already used.")
                if spec.get("circle_use_id") and ts.store.get(f"intent/ticket/{pid}/" + spec["circle_use_id"]):
                    raise HTTPException(409, "This shared run has already been approved.")
            with self.guard(gen):
                pass
            row = consume()
            with closing(self.factory()) as ts, _tx(ts, lambda: self.guard(gen)):
                ts.for_intents(pid)
                _verify_ticket(ts, pid, spec)
                if ts.store.get("task/" + tid):
                    raise HTTPException(403, "This approval was already used.")
                if spec.get("circle_use_id"):
                    key = f"intent/ticket/{pid}/" + spec["circle_use_id"]
                    if ts.store.get(key):
                        raise HTTPException(409, "This shared run has already been approved.")
                    ts.store.set(key, tid)
                task["presenter"] = ts.roles.get_presenter()
                key = "intent/index/" + pid
                ts.store.set(key, ts.store.get(key, []) + [tid])
                ts.store.set("intent/active", ts.store.get("intent/active", []) + [tid])
                _transition(ts, task, "queued", "Queued on this device.")
            return row, task, g
        except (ValueError, KeyError):
            self.slots.release()
            raise HTTPException(409, "This plan is no longer valid. Review the settings and try again.") from None
        except BaseException:
            self.slots.release()
            raise

    def dispatch(self, task, graph, spec, gen):
        signal = threading.Event()
        job = {"future": Future(), "kind": job_kind(spec), "queued": time.monotonic(),
               "arm": self.tuner and self.tuner.arm(JOB_ORDER),
               "args": (task["profile_id"], task["id"], graph, spec, gen, signal)}
        with self._lock:
            job["ahead"] = len(self._cancels)
            self._cancels[task["id"]] = signal
            self._waiting.append(job)
        try:
            self.changed()
            self.pool.submit(self._next)
            return job["future"]
        except RuntimeError:
            with self._lock:
                self._cancels.pop(task["id"], None)
                if job in self._waiting:
                    self._waiting.remove(job)
            self.slots.release()
            self._finish_error(task["profile_id"], task["id"], "failed", "Trollie could not start this job.")
            raise HTTPException(503, "The local job runner is closing.") from None

    def _next(self):
        """One free worker takes the job whose turn it is. First come, first served unless self-tuning proved a better order."""
        head_start = self.tuner.head_start if self.tuner else lambda kind: 0
        with self._lock:
            if not self._waiting:
                return
            job = min(self._waiting, key=lambda j: j["queued"] + head_start(j["kind"]))   # ties keep their order
            self._waiting.remove(job)
        started, outcome = time.monotonic(), "error"
        try:
            task = self._run(*job["args"])
            outcome = {"done": "ok", "failed": "blocked" if task["run"].get("blocked") else "error"}.get(task["state"], "stopped")
            job["future"].set_result(task)
        except BaseException as exc:  # noqa: BLE001 - the caller's future must always end
            job["future"].set_exception(exc)
        finally:
            if self.tuner:
                same = job["arm"] == self.tuner.arm(JOB_ORDER)   # queued under one order and started under another proves nothing
                self.tuner.job_done(job["kind"], job["ahead"], job["arm"] if same else None, outcome,
                                    (started - job["queued"]) * 1000, (time.monotonic() - started) * 1000)

    def _finish_error(self, pid, tid, state, message, *, blocked=False, recovery=False, kind=None):
        with closing(self.factory()) as ts, _tx(ts):
            task = ts.for_intents(pid).get_task(tid)
            # STOP may have recorded cancellation before the worker completed
            # its teardown. Preserve that terminal state while surfacing any
            # unresolved machine resource. Never attach an artifact or credit.
            if task["state"] in ACTIVE or (recovery and task["state"] == "cancelled"):
                if blocked:
                    task["run"]["blocked"] = True
                if recovery:
                    task["run"]["recovery_required"] = True
                    if task["state"] == "cancelled":
                        state = "cancelled"
                _transition(ts, task, state, message)
                if state == "failed" and kind:
                    from .hive_workers import record_failure
                    record_failure(ts.store, pid, kind, "cleanup" if recovery else "blocked" if blocked else "error")
            return task

    def _run(self, pid, tid, graph, spec, gen, signal):
        from scaffold.coordinator.desk_live_feed import build_artifact_preview, build_job_schedule, get_live_registry

        def stop():
            return signal.is_set() or self.stale(gen)

        live = get_live_registry()
        schedule = list(spec.get("schedule") or [])
        live_started = False
        try:
            with closing(self.factory()) as ts, _tx(ts, lambda: self.guard(gen)):
                task = ts.for_intents(pid).get_task(tid)
                if task["state"] != "queued":
                    return task
                _verify_ticket(ts, pid, spec)
                _transition(ts, task, "running", "Working locally…")
            self.changed()
            recipe = spec.get("recipe")
            if not schedule and recipe:
                schedule = build_job_schedule(recipe)
            if live and schedule:
                live.start_job(tid, task["goal"], schedule, str(spec.get("readback_summary") or ""))
                live_started = True
            code_state = None
            live_ctx = {"task_id": tid, "schedule": schedule}
            if recipe and recipe["action"] == "code_memory":
                from . import code_memory
                with closing(self.factory()) as ts:
                    code_state = {"prior": code_memory.snapshot(ts, pid)}
                drivers = studio_drivers(recipe, stop, code_state, live_ctx=live_ctx)
            else:
                drivers = studio_drivers(recipe, stop, live_ctx=live_ctx) if recipe else desk_drivers()
            is_heavy = bool(recipe and recipe["action"] in ("engine", "sequential_plan", "film", "sculta"))
            is_seq = bool(recipe and recipe["action"] == "sequential_plan")
            heavy_guard = self._heavy_lock if is_heavy else nullcontext()
            with heavy_guard:
                if stop():
                    raise ActionError("This run was interrupted.")
                if live_started and not is_seq and schedule:
                    aid = schedule[0]["archetype_id"]
                    live.update_step(
                        tid, 1,
                        status="running",
                        progress_pct=20,
                        status_line=f"Building at {schedule[0]['desk_label']} · {schedule[0]['software']}",
                        log_line=f"Started {schedule[0]['software']} ({schedule[0]['pantheon_seat']})",
                    )
                    if live.is_watching(aid):
                        live.update_step(
                            tid, 1,
                            status="running",
                            progress_pct=55,
                            status_line=f"Streaming live preview · {schedule[0]['software']} (slightly slower while watching)",
                            log_line="Live desk viewer open — capturing live build preview (slightly slower).",
                        )
                        time.sleep(0.12)
                        if stop():
                            raise ActionError("This run was interrupted.")
                with tempfile.TemporaryDirectory(prefix="hx-genie-", suffix="-") as root:
                    graph["agent"]["sandbox_root"] = root
                    report = eg.run(graph, drivers, should_stop=stop)
                    if stop() or graph.get("status") != "completed":
                        raise ActionError("This run was interrupted.")
                    last = eg.order(graph)[-1]
                    path = eg.finished(graph).get(last["node_id"])
                    if (not path or path.suffix not in TYPES or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}", path.name)
                            or not 0 < path.stat().st_size <= MAX_OUTPUT):
                        raise ActionError("The engine did not return a supported file under 32 MiB.")
                    raw = path.read_bytes()
                    digest = hashlib.sha256(raw).hexdigest()
                    if not hmac.compare_digest(digest, last["state"]["artifact_sha256"]):
                        raise ActionError("Output verification failed. No file was published.")
                    item = {"id": "result", "name": path.name, "type": TYPES[path.suffix],
                            "bytes": len(raw), "sha256": digest}
                    encoded = base64.b64encode(raw).decode("ascii")
                    if live_started and not is_seq and schedule:
                        live.update_step(
                            tid, 1,
                            status="done",
                            progress_pct=100,
                            status_line=f"Ready · {path.name}",
                            preview=build_artifact_preview(path),
                            log_line=f"Completed {path.name} ({len(raw):,} bytes)",
                        )
            # Construct a portable receipt only after the verified result exists.
            # Never place user input bytes, names or arbitrary fields in it.
            slot = None
            if recipe and recipe["action"] == "operation":
                from .circle_slots import from_operation
                slot = from_operation(recipe)
            with closing(self.factory()) as ts:
                ts.for_intents(pid)
                with _tx(ts, lambda: self.guard(gen)):
                    current = ts.get_task(tid)
                    if current["state"] != "running":
                        return current
                    _verify_ticket(ts, pid, spec)
                    if code_state is not None:
                        code_memory.publish(ts, pid, recipe["params"], code_state.get("update"))
                    ts.store.set("intent/output/" + tid, encoded)
                    current["outputs"] = [item]
                    current["summary"] = {"steps": len(report["ran"]), "engine": graph["agent"]["mcp_server"]}
                    if recipe:
                        current["summary"]["engine"] = {
                            "sculta": "Sculta 0.4.7", "rose": "Trimesh", "illustration": "Pillow",
                            "film": "FFmpeg", "game": "Night Garden", "music": "Instrumental",
                        }.get(recipe["action"], recipe["action"])
                        if recipe["action"] == "engine":
                            current["summary"]["engine"] = recipe["params"]["engine"]
                        elif recipe["action"] == "operation":
                            current["summary"]["engine"] = recipe["params"]["key"]
                            if slot is not None:
                                current["circle_recipe"] = slot
                        try:
                            current["recipe"] = portable_recipe(recipe)
                        except ActionError:
                            pass  # No notes, free text or private paths in a shareable recipe.
                    _transition(ts, current, "done", "Ready · " + item["name"])
                    if spec.get("circle_use_id"):
                        from scaffold.coordinator.circles import finish_circle_use
                        finish_circle_use(ts, pid, current)
                    if live_started:
                        live.finish_job(tid, "done", "Ready · " + item["name"])
                    return current
        except RecoveryRequired:
            from scaffold.gateway.creator import ERRORS
            if live_started:
                live.finish_job(tid, "cancelled" if stop() else "failed", ERRORS["cleanup"])
            return self._finish_error(pid, tid, "cancelled" if stop() else "failed",
                                      ERRORS["cleanup"], blocked=True, recovery=True, kind=review_kind(spec, graph))
        except Exception as exc:
            if stop() or isinstance(exc, HTTPException) and exc.status_code in (403, 409, 423):
                if live_started:
                    live.finish_job(tid, "cancelled", "Stopped or profile changed. No file was published.")
                return self._finish_error(pid, tid, "cancelled", "Stopped or profile changed. No file was published.")
            reason = (str(exc) if isinstance(exc, ActionError) else
                      f"The local engine stopped ({type(exc).__name__}). No verified output was saved.")
            if live_started:
                live.finish_job(tid, "failed", reason)
            return self._finish_error(pid, tid, "failed", reason, blocked=isinstance(exc, ActionBlocked), kind=review_kind(spec, graph))
        finally:
            with self._lock:
                self._cancels.pop(tid, None)
            self.slots.release()
            self.changed()
