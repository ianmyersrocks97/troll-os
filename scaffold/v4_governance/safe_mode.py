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
import math
import os
import re
import secrets
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

HANDSFREE_LEVEL = "H3"
DATA_CLASS_MAX = "P0"

EXIT_GRANT_OP = "exit_safe_mode"
MAX_GENERATION = 1 << 60
_GENERATION_RESET_THRESHOLD = MAX_GENERATION - (1 << 20)
MAX_JSON_INT = 1 << 62
_RECOVER_RAND_SPAN = 1 << 44

_DEFAULT_STATE: dict[str, Any] = {
    "active": False,
    "generation": 0,
    "entered_utc": None,
    "reason": None,
    "night_jobs_paused": False,
    "drained_leases": [],
    "drain_errors": [],
    "reconciled_writes": 0,
    "entry_token": None,
    "acks_sup_ids": [],
    "cleared_by": None,
    "cleared_utc": None,
}


class SafeModeActiveError(RuntimeError):
    """A new lease was requested while safe mode is active."""


class SafeModeAuthorizationError(PermissionError):
    """M3 actor or Ed25519 grant authorization failure."""


class SafeModeCorruptError(ValueError):
    """Persisted safe-mode state is corrupt, non-finite, excessively nested, or schema-invalid."""


def _reject_non_finite(val: str) -> Any:
    raise SafeModeCorruptError(f"non-finite JSON constant: {val}")


def _has_surrogate(text: str) -> bool:
    return any(0xD800 <= ord(ch) <= 0xDFFF for ch in text)


def _is_valid_token(val: Any) -> bool:
    return isinstance(val, str) and 1 <= len(val) <= 64 and all(c in "0123456789abcdef" for c in val)


def _assert_valid_json_tree(root: Any) -> None:
    stack: list[Any] = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if not isinstance(k, str) or _has_surrogate(k):
                    raise SafeModeCorruptError("invalid or lone-surrogate JSON key")
                stack.append(v)
        elif isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, float):
            if not math.isfinite(node):
                raise SafeModeCorruptError(f"non-finite float in safe-mode state: {node!r}")
        elif isinstance(node, int) and not isinstance(node, bool):
            if abs(node) > MAX_JSON_INT:
                raise SafeModeCorruptError(f"out-of-range integer in safe-mode state: {node!r}")
        elif isinstance(node, str):
            if _has_surrogate(node):
                raise SafeModeCorruptError("lone surrogate in safe-mode state string")


class SafeModeCoordinator:
    def __init__(self, state_path: str | Path):
        self.state_path = Path(state_path)
        self._lock = threading.RLock()
        self._leases: dict[str, Callable[[], Any] | None] = {}
        self._retry_drains: dict[str, Callable[[], Any]] = {}
        self._max_generation: int = 0
        self._unpersisted_drain_errors: list[dict[str, str]] = []

    def _extract_generation_floor(self) -> int:
        floor = self._max_generation
        try:
            raw = self.state_path.read_text(encoding="utf-8", errors="ignore")[:262_144]
            for m in re.findall(r'"generation"\s*:\s*(\d{1,18})', raw):
                val = int(m)
                if 0 <= val <= MAX_GENERATION - _RECOVER_RAND_SPAN - 16:
                    floor = max(floor, val)
        except OSError:
            pass
        return floor

    def _next_recovered_generation(self, *, min_generation: int = 0) -> int:
        floor = max(self._extract_generation_floor(), int(min_generation))
        rand_low = (1 << 48) + secrets.randbelow(1 << 48)
        if floor < _GENERATION_RESET_THRESHOLD and floor <= MAX_GENERATION - _RECOVER_RAND_SPAN - 16:
            above_floor = floor + 1 + secrets.randbelow(_RECOVER_RAND_SPAN)
            return max(above_floor, rand_low)
        return rand_low

    def clear_retry_drains(self) -> None:
        with self._lock:
            self._retry_drains.clear()
            self._unpersisted_drain_errors = []

    def unresolved_drain_errors(self) -> list[dict[str, str]]:
        with self._lock:
            return [dict(e) for e in self._unpersisted_drain_errors]

    # -- persistence ---------------------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        file_existed = True
        try:
            raw_text = self.state_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            file_existed = False
            data: Any = {}
        except UnicodeDecodeError as exc:
            raise SafeModeCorruptError(f"corrupt UTF-8 in safe-mode state: {exc}") from exc
        else:
            try:
                data = json.loads(raw_text, parse_constant=_reject_non_finite)
            except (json.JSONDecodeError, RecursionError, ValueError, OverflowError) as exc:
                raise SafeModeCorruptError(f"corrupt safe-mode state JSON: {type(exc).__name__}: {exc}") from exc
        if not isinstance(data, dict):
            raise SafeModeCorruptError(f"safe-mode state at {self.state_path} is not an object")
        _assert_valid_json_tree(data)
        if file_existed:
            required = ("active", "generation", "night_jobs_paused", "drain_errors")
            missing = [k for k in required if k not in data]
            if missing:
                raise SafeModeCorruptError(f"missing required keys in safe-mode state: {sorted(missing)}")
        state = {**json.loads(json.dumps(_DEFAULT_STATE)), **data}
        if type(state.get("active")) is not bool:
            raise SafeModeCorruptError("safe-mode state 'active' must be a bool")
        if type(state.get("night_jobs_paused")) is not bool:
            raise SafeModeCorruptError("safe-mode state 'night_jobs_paused' must be a bool")
        if state["active"] is True and state["night_jobs_paused"] is not True:
            raise SafeModeCorruptError("active safe-mode state must have night_jobs_paused=True")
        if state["active"] is False and state["night_jobs_paused"] is True:
            raise SafeModeCorruptError("inactive safe-mode state cannot have night_jobs_paused=True")
        de = state.get("drain_errors")
        if not isinstance(de, list) or not all(
            isinstance(x, dict)
            and isinstance(x.get("lease_id"), str)
            and bool(x["lease_id"])
            and isinstance(x.get("error"), str)
            for x in de
        ):
            raise SafeModeCorruptError("safe-mode state 'drain_errors' must be a list of {lease_id, error} objects")
        if state["active"] is False and len(de) > 0:
            raise SafeModeCorruptError("inactive safe-mode state cannot have drain_errors")
        dl = state.get("drained_leases")
        if not isinstance(dl, list) or not all(isinstance(x, str) and bool(x) for x in dl):
            raise SafeModeCorruptError("safe-mode state 'drained_leases' must be a list of non-empty strings")
        gen = state.get("generation")
        if type(gen) is not int or gen < 0 or gen >= MAX_GENERATION:
            raise SafeModeCorruptError("safe-mode state 'generation' must be an int in [0, MAX_GENERATION)")
        if state["active"] is True and gen < 1:
            raise SafeModeCorruptError("active safe-mode state must have generation >= 1")
        rw = state.get("reconciled_writes")
        if type(rw) is not int or rw < 0:
            raise SafeModeCorruptError("safe-mode state 'reconciled_writes' must be a non-negative int")
        for ts_key in ("entered_utc", "cleared_utc"):
            val = state.get(ts_key)
            if val is not None:
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise SafeModeCorruptError(f"safe-mode state '{ts_key}' must be null or a finite number")
                if isinstance(val, float) and not math.isfinite(val):
                    raise SafeModeCorruptError(f"safe-mode state '{ts_key}' must be null or a finite number")
                if isinstance(val, int) and abs(val) > 10**18:
                    raise SafeModeCorruptError(f"safe-mode state '{ts_key}' integer out of range")
        for s_key in ("reason", "cleared_by"):
            val = state.get(s_key)
            if val is not None and not isinstance(val, str):
                raise SafeModeCorruptError(f"safe-mode state '{s_key}' must be null or a string")
        et = state.get("entry_token")
        if et is not None and not _is_valid_token(et):
            raise SafeModeCorruptError("safe-mode state 'entry_token' must be null or a 1-64 lowercase hex string")
        acks = state.get("acks_sup_ids")
        if not isinstance(acks, list) or len(acks) > 32 or not all(_is_valid_token(x) for x in acks):
            raise SafeModeCorruptError("safe-mode state 'acks_sup_ids' must be a list of up to 32 valid hex tokens")
        self._max_generation = max(self._max_generation, gen)
        return state

    def _persist(self, state: dict[str, Any]) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=self.state_path.name + ".", suffix=".tmp",
                                   dir=str(self.state_path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(state, fh, sort_keys=True, allow_nan=False, ensure_ascii=True)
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
                        carry_unresolved: list[dict[str, Any]] | None = None,
                        min_generation: int = 0,
                        drain_rev_floor: int = 0,
                        entry_token: str | None = None,
                        acks_sup_ids: list[str] | None = None,
                        now_utc: float | None = None) -> dict:
        if entry_token is not None and not _is_valid_token(entry_token):
            raise ValueError("entry_token must be a 1-64 lowercase hex string")
        clean_acks: list[str] = []
        if acks_sup_ids is not None:
            if not isinstance(acks_sup_ids, list) or len(acks_sup_ids) > 32 or not all(_is_valid_token(x) for x in acks_sup_ids):
                raise ValueError("acks_sup_ids must be a list of up to 32 valid hex tokens")
            clean_acks = list(acks_sup_ids)
        now = time.time() if now_utc is None else float(now_utc)
        with self._lock:
            state = self._load()
            drained: list[str] = []
            errors: list[dict[str, str]] = []
            seen_errs: set[tuple[str, str]] = set()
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
                    item = {"lease_id": lease_id, "error": f"{type(exc).__name__}: {exc}"}
                    key = (item["lease_id"], item["error"])
                    if key not in seen_errs:
                        seen_errs.add(key)
                        errors.append(item)
                    if on_drain is not None:
                        failed[lease_id] = on_drain
                drained.append(lease_id)
            carried_sources: list[Any] = []
            if state.get("active") is True and int(state["generation"]) >= int(drain_rev_floor):
                carried_sources.extend(state.get("drain_errors") or [])
            if carry_unresolved:
                carried_sources.extend(carry_unresolved)
            for prev in carried_sources:
                if isinstance(prev, dict):
                    prev_lid = str(prev.get("lease_id") or "")
                    if prev_lid and prev_lid in pending:
                        continue
                    item = {"lease_id": prev_lid or "unknown", "error": str(prev.get("error", prev))}
                else:
                    item = {"lease_id": "unknown", "error": str(prev)}
                key = (item["lease_id"], item["error"])
                if key not in seen_errs:
                    seen_errs.add(key)
                    errors.append(item)
            self._retry_drains.update(failed)
            self._unpersisted_drain_errors = [dict(e) for e in errors]
            next_gen = max(int(state["generation"]), self._max_generation, int(min_generation)) + 1
            if next_gen >= MAX_GENERATION:
                raise SafeModeCorruptError("safe-mode generation reached upper bound")
            clean_state: dict[str, Any] = {
                k: json.loads(json.dumps(v)) for k, v in _DEFAULT_STATE.items()
            }
            clean_state.update(
                active=True,
                generation=next_gen,
                entered_utc=now,
                reason=f"{reason}" if actor == "user" else f"{reason} (by {actor})",
                night_jobs_paused=True,
                drained_leases=drained,
                drain_errors=errors,
                reconciled_writes=reconciled,
                entry_token=entry_token,
                acks_sup_ids=clean_acks,
                cleared_by=None,
                cleared_utc=None,
            )
            self._persist(clean_state)
            self._max_generation = max(self._max_generation, next_gen)
            self._unpersisted_drain_errors = []
            for lease_id in succeeded:
                self._retry_drains.pop(lease_id, None)
            self._leases.clear()
            return clean_state

    def _prepare_exit_locked(self, *, actor: str, grant_envelope: dict | None,
                             user_verifier: Any, require_grant: bool,
                             recover_corrupt: bool,
                             min_generation: int = 0,
                             superseded_generation: int = 0) -> tuple[dict[str, Any], bool]:
        if actor != "user":
            raise SafeModeAuthorizationError("M3: only the user may clear safe mode")
        recovered_corrupt = False
        try:
            state = self._load()
        except SafeModeCorruptError as exc:
            if not recover_corrupt:
                raise
            if require_grant or grant_envelope is not None or user_verifier is not None:
                raise SafeModeAuthorizationError("cannot verify generation-bound grant against corrupt safe-mode state") from exc
            state = json.loads(json.dumps(_DEFAULT_STATE))
            state["generation"] = self._next_recovered_generation(min_generation=min_generation)
            recovered_corrupt = True
        if require_grant or grant_envelope is not None or user_verifier is not None:
            if grant_envelope is None or user_verifier is None:
                raise SafeModeAuthorizationError("user grant and verifier required to clear safe mode")
            try:
                from .trust_ladder import DOMAIN_USER_GRANT
            except ImportError:  # imported as a top-level module
                from trust_ladder import DOMAIN_USER_GRANT  # type: ignore
            payload = user_verifier.verify_envelope(DOMAIN_USER_GRANT, grant_envelope)
            bound = {"op": EXIT_GRANT_OP, "generation": state["generation"]}
            if not isinstance(payload, dict) or {k: payload.get(k) for k in bound} != bound:
                raise SafeModeAuthorizationError("user grant is not bound to this safe-mode generation")
            if state.get("active") is not True:
                raise SafeModeAuthorizationError("safe mode is not active; exit grant cannot be replayed against an already-cleared generation")
            if int(state["generation"]) <= int(superseded_generation):
                raise SafeModeAuthorizationError("safe mode generation is superseded by a newer STOP; older grant cannot clear it")
        return state, recovered_corrupt

    def verify_exit_authorization(self, *, actor: str = "user", grant_envelope: dict | None = None,
                                  user_verifier=None, require_grant: bool = False,
                                  recover_corrupt: bool = False,
                                  min_generation: int = 0,
                                  superseded_generation: int = 0) -> None:
        with self._lock:
            self._prepare_exit_locked(
                actor=actor,
                grant_envelope=grant_envelope,
                user_verifier=user_verifier,
                require_grant=require_grant,
                recover_corrupt=recover_corrupt,
                min_generation=min_generation,
                superseded_generation=superseded_generation,
            )

    def exit_safe_mode(self, *, actor: str = "user", grant_envelope: dict | None = None,
                       user_verifier=None, require_grant: bool = False,
                       recover_corrupt: bool = False,
                       min_generation: int = 0,
                       superseded_generation: int = 0,
                       clear_retries: bool = True,
                       force_recover_generation: bool = False,
                       now_utc: float | None = None) -> dict:
        now = time.time() if now_utc is None else float(now_utc)
        with self._lock:
            state, recovered_corrupt = self._prepare_exit_locked(
                actor=actor,
                grant_envelope=grant_envelope,
                user_verifier=user_verifier,
                require_grant=require_grant,
                recover_corrupt=recover_corrupt,
                min_generation=min_generation,
                superseded_generation=superseded_generation,
            )
            candidate_gen = int(state["generation"]) if recovered_corrupt else max(int(state["generation"]), self._max_generation, int(min_generation))
            exhausted = (
                candidate_gen >= _GENERATION_RESET_THRESHOLD
                or self._max_generation >= _GENERATION_RESET_THRESHOLD
                or int(min_generation) >= _GENERATION_RESET_THRESHOLD
            )
            if exhausted:
                gen = (1 << 48) + secrets.randbelow(1 << 48)
            elif force_recover_generation and not recovered_corrupt and grant_envelope is None:
                gen = self._next_recovered_generation(min_generation=candidate_gen)
            else:
                gen = candidate_gen
            clean_state: dict[str, Any] = {
                k: state.get(k, json.loads(json.dumps(v))) for k, v in _DEFAULT_STATE.items()
            }
            clean_state.update(
                active=False,
                generation=gen,
                night_jobs_paused=False,
                drain_errors=[],
                entry_token=None,
                acks_sup_ids=[],
                cleared_by=actor,
                cleared_utc=now,
            )
            if recovered_corrupt:
                clean_state["recovered_corrupt_state"] = True
            if exhausted:
                clean_state["generation_exhausted_reset"] = True
            self._persist(clean_state)
            if exhausted:
                self._max_generation = gen
            else:
                self._max_generation = max(self._max_generation, gen)
            if clear_retries:
                self._retry_drains.clear()
                self._unpersisted_drain_errors = []
            return clean_state

    def status(self) -> dict:
        with self._lock:
            return self._load()


__all__ = ["DATA_CLASS_MAX", "EXIT_GRANT_OP", "HANDSFREE_LEVEL", "SafeModeActiveError",
           "SafeModeAuthorizationError", "SafeModeCoordinator", "SafeModeCorruptError"]
