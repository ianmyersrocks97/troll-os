"""Real DBOS 3.7.0 durable workflow for Focus 2 photo batches.

Enforces Charter M1 (status updates pass through Harmonia Membrane as Proposals),
M4 (immediate STOP halt), §3B (offline local execution), §5A (provenance rows),
and Focus 2 zero-duplicate crash/pause/resume over canonical HIVE SQLite Store.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Callable

_HERE = Path(__file__).resolve().parent
_SCAFFOLD = _HERE.parent
_REPO_ROOT = _SCAFFOLD.parent
for _p in (str(_REPO_ROOT), str(_SCAFFOLD)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from dbos import DBOS, DBOSConfig, SetWorkflowID  # type: ignore

    HAS_DBOS = True
except ImportError:  # pragma: no cover - host python without dbos
    DBOS = None  # type: ignore
    DBOSConfig = dict  # type: ignore
    SetWorkflowID = None  # type: ignore
    HAS_DBOS = False

from scaffold.coordinator.pillow_worker import resize_still  # noqa: E402
from scaffold.coordinator.task_store import TaskStore  # noqa: E402
from scaffold.harmonia.membrane import Membrane  # noqa: E402

HANDSFREE_LEVEL = "H0"  # Voice start/stop arrives in Focus 4

_DBOS_INITIALIZED_DIR: Path | None = None
_EVENT_HOOK: Callable[[dict[str, Any]], None] | None = None


def set_event_hook(hook: Callable[[dict[str, Any]], None] | None) -> None:
    """Register a thread-safe SSE notification callback used by the Coordinator server."""
    global _EVENT_HOOK
    _EVENT_HOOK = hook


def _emit(event: dict[str, Any]) -> None:
    if _EVENT_HOOK is not None:
        try:
            _EVENT_HOOK(event)
        except Exception:
            pass


def _stop_requested(state_dir: Path) -> bool:
    from scaffold.coordinator import native_stop
    mark = native_stop.marker_for(state_dir)          # on Troll OS, where a run is also taken up again by a core that begins under STOP
    return bool(mark) and native_stop.in_memory() or any(
        os.path.lexists(p)
        for p in (mark or state_dir / "STOP", state_dir / "STOP", _REPO_ROOT / "STOP", _REPO_ROOT / "ledger/overseer/STOP")
    )


def _submit_membrane_proposal(
    state_dir: Path,
    *,
    pid: str,
    kind: str,
    interruption_class: str,
    say: str,
    rule_id: str,
    why_plain: str,
    signals: list[dict[str, Any]],
    extra_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Send every human-facing HIVE update strictly through Harmonia Membrane (M1)."""
    payload: dict[str, Any] = {"say": say, "why_plain": why_plain, "rule_id": rule_id}
    if extra_payload:
        payload.update(extra_payload)
    m = Membrane(state_dir / "harmonia.sqlite", state_dir / "notes")
    try:
        res = m.submit(
            {
                "id": pid,
                "source": "hive",
                "kind": kind,
                "interruption_class": interruption_class,
                "risk_tier": 0,
                "data_class": "P0",
                "payload": payload,
                "provenance": {
                    "rule_id": rule_id,
                    "why_plain": why_plain,
                    "signals": signals,
                },
                "overrides": ["why", "not_now", "too_much"],
            }
        )
    finally:
        m.close()
    _emit({"type": "proposal", "decision": res["decision"], "provenance_id": res["provenance_id"], "proposal": res["proposal"]})
    return res


def _run_item_core(state_dir_str: str, task_id: str, item_id: str) -> dict[str, Any]:
    state_dir = Path(state_dir_str)
    if _stop_requested(state_dir):
        ts = TaskStore(state_dir)
        try:
            ts.pause_batch(task_id)
        finally:
            ts.close()
        return {"status": "stopped", "item_id": item_id}

    ts = TaskStore(state_dir)
    try:
        rec = ts.get_task(task_id)
        if ts.is_revoked(rec):
            return {"status": "revoked", "item_id": item_id}
        run = rec.get("run")
        if not run or run.get("state") in ("paused", "revoked"):
            return {"status": run["state"] if run else "missing", "item_id": item_id}
        item = next((it for it in run["items"] if it["id"] == item_id), None)
        if item is None:
            return {"status": "missing", "item_id": item_id}
        if item["status"] == "done":
            # Idempotent recovery guard: already exported items never duplicate.
            return {"status": "done", "item_id": item_id, "duplicate_skipped": True}

        file_rec = next((f for f in rec["inputs"]["files"] if f["id"] == item_id), None)
        if not file_rec:
            return {"status": "failed", "item_id": item_id, "reason": "input missing"}
        raw_bytes = ts.read_blob_bytes(file_rec["artifact_ref"])
        params = dict(run["params"])
    finally:
        ts.close()

    delay_ms = int(os.environ.get("HIVE_TEST_ITEM_DELAY_MS", "0") or "0")
    if delay_ms > 0:
        # Sleep in small chunks so M4 STOP / pause can interrupt promptly.
        deadline = time.monotonic() + delay_ms / 1000.0
        while time.monotonic() < deadline:
            if _stop_requested(state_dir):
                ts = TaskStore(state_dir)
                try:
                    ts.pause_batch(task_id)
                finally:
                    ts.close()
                return {"status": "stopped", "item_id": item_id}
            time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))

    rendered = resize_still(raw_bytes, params)

    ts = TaskStore(state_dir)
    try:
        # Re-check pause/revoke right before commit so paused runs do not write late items.
        cur = ts.get_task(task_id)
        if _stop_requested(state_dir) or cur.get("run", {}).get("state") in ("paused", "revoked") or ts.is_revoked(cur):
            return {"status": "paused", "item_id": item_id}
        updated = ts.record_item_result(task_id, item_id, rendered)
        done_n = sum(1 for it in updated["run"]["items"] if it["status"] == "done")
        total_n = len(updated["run"]["items"])
    finally:
        ts.close()

    _submit_membrane_proposal(
        state_dir,
        pid=f"prop-item-{task_id}-{item_id}-{uuid.uuid4().hex[:6]}",
        kind="show",
        interruption_class="timely",
        say=f"Exported {done_n} of {total_n} photos.",
        rule_id="hive.photo.item_done",
        why_plain=f"Resized photo {done_n} of {total_n} into a clean working copy.",
        signals=[{"name": "task_id", "value": task_id}, {"name": "done", "value": done_n}, {"name": "total", "value": total_n}],
        extra_payload={"task_id": task_id, "event_type": "progress", "value": done_n / max(1, total_n)},
    )
    _emit({"type": "task", "task": updated})
    return {"status": "done", "item_id": item_id, "done": done_n, "total": total_n}


def _run_batch_core(
    state_dir_str: str,
    task_id: str,
    item_ids: list[str],
    step_fn: Callable[[str, str, str], dict[str, Any]],
) -> dict[str, Any]:
    state_dir = Path(state_dir_str)
    for item_id in item_ids:
        if _stop_requested(state_dir):
            ts = TaskStore(state_dir)
            try:
                ts.pause_batch(task_id)
            finally:
                ts.close()
            return {"state": "paused", "task_id": task_id}
        res = step_fn(state_dir_str, task_id, item_id)
        if res.get("status") in ("paused", "stopped", "revoked"):
            return {"state": res["status"], "task_id": task_id}

    ts = TaskStore(state_dir)
    try:
        final = ts.finalize_batch_if_complete(task_id)
        final_state = (final.get("run") or {}).get("state", "unknown")
        done_n = sum(1 for it in (final.get("run") or {}).get("items", []) if it["status"] == "done")
    finally:
        ts.close()

    if final_state == "done":
        _submit_membrane_proposal(
            state_dir,
            pid=f"prop-done-{task_id}-{uuid.uuid4().hex[:6]}",
            kind="digest_item",
            interruption_class="timely",
            say=f"Batch complete: {done_n} photos exported cleanly.",
            rule_id="hive.photo.batch_done",
            why_plain=f"Completed all {done_n} photo exports in your batch.",
            signals=[{"name": "task_id", "value": task_id}, {"name": "count", "value": done_n}],
            extra_payload={"task_id": task_id, "event_type": "progress", "value": 1.0},
        )
        _emit({"type": "task", "task": final})
    return {"state": final_state, "task_id": task_id, "done": done_n}


if HAS_DBOS:

    @DBOS.step()
    def process_photo_item(state_dir_str: str, task_id: str, item_id: str) -> dict[str, Any]:
        return _run_item_core(state_dir_str, task_id, item_id)

    @DBOS.workflow()
    def photo_batch_workflow(state_dir_str: str, task_id: str, item_ids: list[str]) -> dict[str, Any]:
        return _run_batch_core(state_dir_str, task_id, item_ids, process_photo_item)

else:  # pragma: no cover - non-DBOS fallback

    def process_photo_item(state_dir_str: str, task_id: str, item_id: str) -> dict[str, Any]:
        return _run_item_core(state_dir_str, task_id, item_id)

    def photo_batch_workflow(state_dir_str: str, task_id: str, item_ids: list[str]) -> dict[str, Any]:
        return _run_batch_core(state_dir_str, task_id, item_ids, process_photo_item)


def run_batch_sync(state_dir_str: str, task_id: str) -> dict[str, Any]:
    """Run one batch synchronously without DBOS wrappers (for non-DBOS unit tests)."""
    ts = TaskStore(state_dir_str)
    try:
        rec = ts.get_task(task_id)
        item_ids = [it["id"] for it in (rec.get("run") or {}).get("items", [])]
    finally:
        ts.close()
    return _run_batch_core(state_dir_str, task_id, item_ids, _run_item_core)


def init_dbos(state_dir: str | Path) -> None:
    """Initialize and launch DBOS 3.7.0 over `<state_dir>/dbos.sqlite`."""
    global _DBOS_INITIALIZED_DIR
    if not HAS_DBOS:
        raise RuntimeError("DBOS 3.7.0 is required for durable workflow execution")
    resolved = Path(state_dir).resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    if _DBOS_INITIALIZED_DIR is not None:
        if _DBOS_INITIALIZED_DIR == resolved:
            return
        DBOS.destroy()
        _DBOS_INITIALIZED_DIR = None
    cfg: DBOSConfig = {
        "name": "hexgenie-coordinator",
        "application_version": "hexgenie-coordinator-v2",
        "system_database_url": f"sqlite:///{(resolved / 'dbos.sqlite').as_posix()}",
    }
    DBOS(config=cfg)
    DBOS.launch()
    _DBOS_INITIALIZED_DIR = resolved


def shutdown_dbos() -> None:
    global _DBOS_INITIALIZED_DIR
    if HAS_DBOS and _DBOS_INITIALIZED_DIR is not None:
        DBOS.destroy()
        _DBOS_INITIALIZED_DIR = None


def start_batch_async(state_dir: str | Path, task_id: str) -> str:
    """Prepare TaskStore run and start a DBOS 3.7.0 workflow asynchronously; returns workflow_id."""
    init_dbos(state_dir)
    ts = TaskStore(state_dir)
    try:
        rec = ts.prepare_batch_run(task_id)
    finally:
        ts.close()
    return launch_prepared_batch(state_dir, rec)


def launch_prepared_batch(state_dir: str | Path, rec: dict[str, Any]) -> str:
    """Dispatch a committed run without re-preparing it or replacing its recovery ID."""
    init_dbos(state_dir)
    task_id, wf_id = rec["id"], rec["run"]["workflow_id"]
    # Always pass all item_ids in fixed order so DBOS deterministic replay preserves step indices.
    item_ids = [it["id"] for it in rec["run"]["items"]]
    _emit({"type": "task", "task": rec})
    with SetWorkflowID(wf_id):
        DBOS.start_workflow(photo_batch_workflow, str(Path(state_dir).resolve()), task_id, item_ids)
    return wf_id


def resume_unfinished_workflows(state_dir: str | Path) -> list[dict[str, Any]]:
    """Recover any PENDING/ENQUEUED DBOS workflows AND re-launch unfinished running tasks."""
    init_dbos(state_dir)
    resolved = Path(state_dir).resolve()
    results: list[dict[str, Any]] = []
    live = ["PENDING", "ENQUEUED"]
    for wf in DBOS.list_workflows(status=live):
        res = DBOS.retrieve_workflow(wf.workflow_id).get_result()
        results.append({"workflow_id": wf.workflow_id, "recovered": True, "result": res})

    # If a task remained 'running' with pending items without an active PENDING DBOS workflow, start one.
    ts = TaskStore(resolved)
    try:
        candidates = [
            r["id"]
            for r in ts.list_tasks()
            if (r.get("run") or {}).get("state") == "running"
            and any(it["status"] == "pending" for it in (r.get("run") or {}).get("items", []))
            and not ts.is_revoked(r)
        ]
    finally:
        ts.close()

    for tid in candidates:
        wf_id = start_batch_async(resolved, tid)
        res = DBOS.retrieve_workflow(wf_id).get_result()
        results.append({"workflow_id": wf_id, "restarted": True, "result": res})
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -B -m scaffold.coordinator.photo_workflow")
    ap.add_argument("cmd", choices=["start", "resume", "pause", "status"])
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--task-id", default=None)
    args = ap.parse_args(argv)
    state_dir = Path(args.state_dir).resolve()

    if args.cmd == "status":
        ts = TaskStore(state_dir)
        try:
            out = ts.get_task(args.task_id) if args.task_id else ts.list_tasks()
        finally:
            ts.close()
        print(json.dumps(out, indent=2))
        return 0

    if args.cmd == "pause":
        if not args.task_id:
            raise SystemExit("--task-id required for pause")
        ts = TaskStore(state_dir)
        try:
            out = ts.pause_batch(args.task_id)
        finally:
            ts.close()
        print(json.dumps(out, indent=2))
        return 0

    if args.cmd == "resume":
        res = resume_unfinished_workflows(state_dir)
        print(json.dumps({"resumed": res}, indent=2))
        shutdown_dbos()
        return 0

    if not args.task_id:
        raise SystemExit("--task-id required for start")
    wf_id = start_batch_async(state_dir, args.task_id)
    res = DBOS.retrieve_workflow(wf_id).get_result()
    print(json.dumps({"workflow_id": wf_id, "result": res}, indent=2))
    shutdown_dbos()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
