"""EXTEND adapter: pipeline steps run across the LIVE HIVE executor's own checkpoint functions.

Disposition EXTEND. The live executor is C:/hive-work/cmp/scripts/project_run.py (frozen source SHA-256 pinned in
executor_bridge.py). When the bridge can load it (hash-pinned, audited, read-only import) every pipeline step:
  * persists the run state with the executor's real `save` (state.json, tmp + os.replace);
  * checks driver liveness with the executor's real `pid_alive` (Windows; it shells out to `tasklist`);
  * after each completed step calls the executor's real `checkpoint(run, st, allowed, clock)`, which writes
    <run>/checkpoints/c<n>.json (best_sha256 of the receipt, progress / new-route flags) and returns
    (go, progress, novel) exactly as in a build run: a completed step is "progress" (a new entry in passed_ever).
Rules reproduced at the boundary, not re-implemented inside the executor: a dead driver's `in_flight` becomes an
INTERRUPTED history entry (counted, redone by DBOS recovery); a live second driver aborts the start.
If the bridge cannot load (e.g. the owner repo is absent on this host) the SAME state shape is kept with local
helpers and state.json says `bridge.mode == "local-fallback"` with the reason: that mode is a labelled
degradation, never reported as the executor wrapper. State lives under the caller's HIVE_STATE_DIR (an
adaptation aid, not a second source of truth); the canonical store is never touched. Gaps: no process-tree
lease (W06), no fencing token (W19).
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

_BRIDGE = None
_BRIDGE_ERR = None


def get_bridge():
    """(bridge or None, reason or None); loaded once per process."""
    global _BRIDGE, _BRIDGE_ERR
    if _BRIDGE is None and _BRIDGE_ERR is None:
        if os.environ.get("HIVE_EXECUTOR_BRIDGE", "on") == "off":
            _BRIDGE_ERR = "disabled by HIVE_EXECUTOR_BRIDGE=off"
        else:
            try:
                import executor_bridge
                _BRIDGE = executor_bridge.load()
            except Exception as e:  # BridgeRefused, ImportError (owner module deps), anything: degrade loudly
                _BRIDGE_ERR = f"{type(e).__name__}: {str(e)[:300]}"
    return _BRIDGE, _BRIDGE_ERR


def _local_pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _local_save(path: Path, obj: dict) -> None:
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


class Boundary:
    def __init__(self, state_dir: Path, work_id: str):
        self.bridge, why = get_bridge()
        self._save = self.bridge.save if self.bridge else _local_save
        self._alive = (self.bridge.pid_alive if self.bridge and self.bridge.pid_alive else _local_pid_alive)
        self.dir = Path(state_dir) / "executor" / work_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "state.json"
        self.allowed: list[str] = []
        if self.path.is_file():
            st = json.loads(self.path.read_text(encoding="utf-8"))
            other = st.get("driver_pid")
            if other not in (None, os.getpid()) and self._alive(other):
                raise SystemExit(f"another driver (pid {other}) is running this task")
            if st.get("in_flight"):  # project_run.py: driver died during this invocation; counted, edits lost
                st["history"].append({"n": st["in_flight"], "status": "INTERRUPTED", "step": st["in_flight_step"],
                                      "note": "driver died during this step; counted, redone by DBOS recovery"})
                st["in_flight"] = st["in_flight_step"] = None
            self.allowed = st.get("allowed", [])
        else:
            st = {"task_id": work_id, "state": "running", "invocations": 0, "history": [], "in_flight": None,
                  "in_flight_step": None, "started_at": time.time(), "policy": "adaptive", "passed_ever": [], "best_passed": [],
                  "focus": None, "exhausted": {}, "tokens_in": 0, "tokens_out": 0, "allowed": [],
                  "win": {"foci": [], "fps": []}, "seen": {"passed": 0, "foci": [], "fps": []}}
        st["driver_pid"] = os.getpid()
        st["driver_epoch"] = st.get("driver_epoch", 0) + 1  # observability only; no fencing (W19)
        st["bridge"] = self.bridge.info if self.bridge else {"mode": "local-fallback", "reason": why}
        st["bridge_mode"] = "executor-functions" if self.bridge else "local-fallback"
        self.st = st
        self._save(self.path, st)

    @contextlib.contextmanager
    def invocation(self, step: str):
        st = self.st
        st["invocations"] += 1
        n = st["invocations"]
        st["in_flight"], st["in_flight_step"] = n, step
        self._save(self.path, st)
        yield n
        entry = {"n": n, "status": "OK", "step": step}
        if step not in st["passed_ever"]:
            st["passed_ever"].append(step)
        st["history"].append(entry)
        st["in_flight"] = st["in_flight_step"] = None
        self.checkpoint(entry)

    def checkpoint(self, entry: dict | None = None):
        """The executor's real checkpoint(); writes <run>/checkpoints/c<n>.json, updates st['seen'/'win'] in place."""
        st = self.st
        if self.bridge:
            go, progress, novel = self.bridge.checkpoint(self.dir, st, self.allowed, time.time)
            if entry is not None:
                entry["checkpoint"] = {"file": f"checkpoints/c{st['invocations']}.json", "go": go, "progress": progress, "novel_route": novel}
        self._save(self.path, st)

    def attach_best(self, receipt_path: Path) -> None:
        """Copy the stored receipt into <run>/best so the executor's checkpoint hashes it (best_sha256)."""
        best = self.dir / "best"
        best.mkdir(exist_ok=True)
        shutil.copyfile(receipt_path, best / "receipt.json")
        self.allowed = ["receipt.json"]
        self.st["allowed"] = self.allowed

    def finish(self, state: str) -> None:
        self.st["state"] = state
        self._save(self.path, self.st)


_OPEN: dict = {}


def open_boundary(state_dir: Path, work_id: str) -> Boundary:
    """One Boundary per (process, work_id); the first call takes the driver slot."""
    key = (str(state_dir), work_id)
    if key not in _OPEN:
        _OPEN[key] = Boundary(state_dir, work_id)
    return _OPEN[key]
