"""U09 / T41 / SPEC v4 §6.5 coordinated global safe-mode drain.

- ``enter_safe_mode`` drains every registered lease. Each ``on_drain`` callback runs inside its
  own try/except, so one failing callback is recorded and never stalls the rest of the drain.
- Night jobs are paused for as long as safe mode is active (DEC-31).
- State is one JSON file written atomically (temp file in the same directory + fsync +
  ``os.replace``), so a fresh process always sees a complete snapshot.
- Anyone may stop; only the user may clear (M3), optionally with an Ed25519 user grant bound to
  ``{"op": "exit_safe_mode", "generation": <current generation>}`` so a grant cannot be replayed
  against a later safe-mode entry.
- Leases and their callbacks live in this process; only the drain result is persisted.
- No network, no paid spend.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

EXIT_GRANT_OP = "exit_safe_mode"

_DEFAULT_STATE: dict[str, Any] = {
    "active": False,
    "generation": 0,
    "entered_utc": None,
    "reason": None,
    "night_jobs_paused": False,
    "drained_leases": [],
    "drain_errors": [],
    "reconciled_writes": 0,
    "cleared_by": None,
    "cleared_utc": None,
}


class SafeModeActiveError(RuntimeError):
    """A new lease was requested while safe mode is active."""


class SafeModeCoordinator:
    def __init__(self, state_path: str | Path):
        self.state_path = Path(state_path)
        self._lock = threading.RLock()
        self._leases: dict[str, Callable[[], Any] | None] = {}
        self._retry_drains: dict[str, Callable[[], Any]] = {}

    # -- persistence ---------------------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = {}
        if not isinstance(data, dict):
            raise ValueError(f"safe-mode state at {self.state_path} is not an object")
        state = {**json.loads(json.dumps(_DEFAULT_STATE)), **data}
        if type(state.get("active")) is not bool:
            raise ValueError("safe-mode state 'active' must be a bool")
        if type(state.get("night_jobs_paused")) is not bool:
            raise ValueError("safe-mode state 'night_jobs_paused' must be a bool")
        if not isinstance(state.get("drain_errors"), list):
            raise ValueError("safe-mode state 'drain_errors' must be a list")
        gen = state.get("generation")
        if type(gen) is not int or gen < 0:
            raise ValueError("safe-mode state 'generation' must be a non-negative int")
        return state

    def _persist(self, state: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=self.state_path.name + ".", suffix=".tmp",
                                   dir=str(self.state_path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(state, fh, sort_keys=True)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.state_path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- leases --------------------------------------------------------------------------
    def register_lease(self, lease_id: str, *, on_drain: Callable[[], Any] | None = None) -> None:
        if not lease_id:
            raise ValueError("lease_id required")
        with self._lock:
            if self._load()["active"]:
                raise SafeModeActiveError("safe mode is active; no new leases")
            self._leases[str(lease_id)] = on_drain

    def release_lease(self, lease_id: str) -> None:
        with self._lock:
            self._leases.pop(str(lease_id), None)
            self._retry_drains.pop(str(lease_id), None)

    def active_leases(self) -> list[str]:
        with self._lock:
            return sorted(self._leases)

    # -- safe mode -----------------------------------------------------------------------
    def enter_safe_mode(self, *, reason: str = "user_stop", actor: str = "user",
                        now_utc: float | None = None) -> dict:
        now = time.time() if now_utc is None else float(now_utc)
        with self._lock:
            state = self._load()
            drained: list[str] = []
            errors: list[dict] = []
            reconciled = 0
            succeeded: set[str] = set()
            failed: dict[str, Callable[[], Any]] = {}
            pending = {**self._retry_drains, **self._leases}
            for lease_id, on_drain in sorted(pending.items()):
                try:
                    result = on_drain() if on_drain is not None else None
                    if isinstance(result, int) and not isinstance(result, bool) and result > 0:
                        reconciled += result
                    succeeded.add(lease_id)
                except Exception as exc:  # one bad callback must never stall the drain
                    errors.append({"lease_id": lease_id, "error": f"{type(exc).__name__}: {exc}"})
                    if on_drain is not None:
                        failed[lease_id] = on_drain
                drained.append(lease_id)
            if state.get("active") is True:
                for prev in state.get("drain_errors") or []:
                    if isinstance(prev, dict):
                        prev_lid = str(prev.get("lease_id") or "")
                        if prev_lid and prev_lid in pending:
                            continue
                        errors.append(dict(prev))
                    else:
                        errors.append({"lease_id": "unknown", "error": str(prev)})
            self._retry_drains.update(failed)
            state.pop("recovered_corrupt_state", None)
            state.update(
                active=True,
                generation=int(state["generation"]) + 1,
                entered_utc=now,
                reason=f"{reason}" if actor == "user" else f"{reason} (by {actor})",
                night_jobs_paused=True,
                drained_leases=drained,
                drain_errors=errors,
                reconciled_writes=reconciled,
                cleared_by=None,
                cleared_utc=None,
            )
            self._persist(state)
            for lease_id in succeeded:
                self._retry_drains.pop(lease_id, None)
            self._leases.clear()
            return state

    def exit_safe_mode(self, *, actor: str = "user", grant_envelope: dict | None = None,
                       user_verifier=None, require_grant: bool = False,
                       recover_corrupt: bool = False,
                       now_utc: float | None = None) -> dict:
        if actor != "user":
            raise PermissionError("M3: only the user may clear safe mode")
        now = time.time() if now_utc is None else float(now_utc)
        with self._lock:
            recovered_corrupt = False
            try:
                state = self._load()
            except (json.JSONDecodeError, ValueError) as exc:
                if not recover_corrupt:
                    raise
                if require_grant or grant_envelope is not None or user_verifier is not None:
                    raise PermissionError("cannot verify generation-bound grant against corrupt safe-mode state") from exc
                state = json.loads(json.dumps(_DEFAULT_STATE))
                recovered_corrupt = True
            if require_grant or grant_envelope is not None or user_verifier is not None:
                if grant_envelope is None or user_verifier is None:
                    raise PermissionError("user grant and verifier required to clear safe mode")
                try:
                    from .trust_ladder import DOMAIN_USER_GRANT
                except ImportError:  # imported as a top-level module
                    from trust_ladder import DOMAIN_USER_GRANT  # type: ignore
                payload = user_verifier.verify_envelope(DOMAIN_USER_GRANT, grant_envelope)
                bound = {"op": EXIT_GRANT_OP, "generation": state["generation"]}
                if not isinstance(payload, dict) or {k: payload.get(k) for k in bound} != bound:
                    raise PermissionError("user grant is not bound to this safe-mode generation")
            state.pop("error", None)
            state.pop("errors", None)
            state.update(
                active=False,
                night_jobs_paused=False,
                drain_errors=[],
                cleared_by=actor,
                cleared_utc=now,
            )
            if recovered_corrupt:
                state["recovered_corrupt_state"] = True
            self._persist(state)
            self._retry_drains.clear()
            return state

    def status(self) -> dict:
        with self._lock:
            return self._load()


__all__ = ["DATA_CLASS_MAX", "EXIT_GRANT_OP", "HANDSFREE_LEVEL", "SafeModeActiveError",
           "SafeModeCoordinator"]
