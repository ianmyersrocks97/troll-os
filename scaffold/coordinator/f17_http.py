"""Focus 17 shared HTTP helpers (Rev 3, r3 fixes I17 + I19): one strict, capped JSON body reader, the F17 guard ladder, and
F17Gates, the single owner of every piece of Focus 17 transient server state.

Provided file (Wave 0). The conductor copies it byte-for-byte to scaffold/coordinator/f17_http.py in the
worktrees listed in FOCUS17-PLAN.md section 2 (input matrix); lanes import it and never edit it. Wave 2
owns it in the shared tree and creates exactly one F17Gates instance in create_app.

Charter 3B: no network, no model. 5A: every refusal names its reason in `detail`, never echoing input.
"""
from __future__ import annotations

import json
import re
import threading
from contextlib import contextmanager
from typing import Any, Callable, Iterable, Iterator

from fastapi import HTTPException, Request

MAX_JSON_DEPTH = 32
MAX_INT_DIGITS = 18
_PROFILE_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
_CONTENT_LENGTH_RE = re.compile(r"[0-9]{1,12}")  # ASCII digits only ("²".isdigit() is True)
_STRUCTURAL_RE = re.compile(rb'["\\\[\]{}]')  # the only bytes the depth scan has to look at

MOTION_CLOSED_DETAIL = "motion analysis is closed: turn the camera on to start again"
PROFILE_CHANGED_DETAIL = "the active profile changed during this request; nothing was saved"
NO_PROFILE_DETAIL = "no private profile is active"


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _no_constant(_name: str) -> Any:
    raise ValueError("non-finite number")


def _finite_float(text: str) -> float:
    v = float(text)
    if v != v or v in (float("inf"), float("-inf")):
        raise ValueError("non-finite number")
    return v


def _bounded_int(text: str) -> int:
    if len(text.lstrip("-")) > MAX_INT_DIGITS:
        raise ValueError("integer too long")
    return int(text)


def _depth_ok(raw: bytes, limit: int) -> bool:
    """Nesting depth counted on the raw bytes, outside strings, before the decoder can recurse.

    One pass with constant auxiliary space (GPT r3 I19): finditer yields one small match at a time and nothing
    copies or substitutes the input. Malformed input (an unterminated string, a stray backslash) is left for the
    decoder to reject; the scan only has to be right about depth for input the decoder would accept."""
    depth = 0
    in_str = False
    skip = -1  # index of a byte escaped by a backslash inside a string
    for m in _STRUCTURAL_RE.finditer(raw):
        i = m.start()
        if i == skip:
            continue
        c = raw[i]
        if in_str:
            if c == 0x5C:      # backslash: the next byte is escaped
                skip = i + 1
            elif c == 0x22:    # closing quote
                in_str = False
        elif c == 0x22:
            in_str = True
        elif c in (0x5B, 0x7B):
            depth += 1
            if depth > limit:
                return False
        elif c in (0x5D, 0x7D):
            depth -= 1
    return True


def _encodable(x: Any) -> None:
    """Reject lone surrogates ("\\ud800") in keys and values: they decode but cannot be encoded back (B18).
    Recursion depth is bounded by the depth scan above."""
    if isinstance(x, str):
        try:
            x.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("invalid unicode escape in body") from None
    elif isinstance(x, dict):
        for k, v in x.items():
            _encodable(k)
            _encodable(v)
    elif isinstance(x, list):
        for v in x:
            _encodable(v)


def parse_strict_json(raw: bytes, *, max_depth: int = MAX_JSON_DEPTH) -> Any:
    """UTF-8 JSON with no duplicate keys, no NaN/Infinity, no overflowing floats, bounded ints and depth and no
    lone surrogates. Raises ValueError for every malformed input (never RecursionError or UnicodeError)."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("body is not UTF-8") from exc
    if not _depth_ok(raw, max_depth):
        raise ValueError(f"JSON nesting deeper than {max_depth}")
    try:
        data = json.loads(text, object_pairs_hook=_unique_pairs, parse_constant=_no_constant,
                          parse_float=_finite_float, parse_int=_bounded_int)
    except RecursionError as exc:  # belt and braces: the depth scan should make this unreachable
        raise ValueError("JSON nesting too deep") from exc
    except ValueError as exc:
        raise ValueError(f"invalid JSON: {exc}"[:200]) from exc
    _encodable(data)
    return data


async def read_json(request: Request, *, max_bytes: int, allowed: Iterable[str] = (), required: Iterable[str] = (),
                    allow_empty: bool = False, any_keys: bool = False, max_depth: int = MAX_JSON_DEPTH) -> dict[str, Any]:
    """Stream the body with a hard byte cap (413 before any parse; Content-Length is checked but never trusted;
    the buffer never grows past max_bytes), then strict-parse it into an object whose keys are all in
    `allowed` and include every `required` key (400 otherwise, even for an empty body)."""
    allowed = frozenset(allowed)
    required = tuple(required)
    cl = request.headers.get("content-length")
    if cl is not None:
        if not _CONTENT_LENGTH_RE.fullmatch(cl):
            raise HTTPException(status_code=400, detail="invalid Content-Length")
        if int(cl) > max_bytes:
            raise HTTPException(status_code=413, detail=f"request body exceeds {max_bytes} bytes")
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > max_bytes:  # check before extending: peak stays at the cap
            raise HTTPException(status_code=413, detail=f"request body exceeds {max_bytes} bytes")
        buf += chunk
    raw = bytes(buf)
    if not raw.strip():
        if not allow_empty:
            raise HTTPException(status_code=400, detail="JSON body is required")
        data: Any = {}
    else:
        try:
            data = parse_strict_json(raw, max_depth=max_depth)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    if not any_keys:
        extra = sum(1 for k in data if k not in allowed)
        if extra:  # never echo a caller-chosen key
            raise HTTPException(status_code=400, detail=f"unsupported fields in body ({extra})")
    missing = [k for k in required if k not in data]  # server-defined names only
    if missing:
        raise HTTPException(status_code=400, detail="missing fields: " + ", ".join(missing))
    return data


def _flag(v: Any) -> bool:
    return bool(v() if callable(v) else v)


def guard_auth(request: Request, ctx: dict[str, Any]) -> None:
    """Origin + token (the coordinator middleware already does this; repeated so routers are unit-testable)."""
    ctx["check_origin"](request)
    ctx["check_token"](request)


def guard_user(request: Request, ctx: dict[str, Any], *, private: bool) -> None:
    """Reads: user actor only (worker token -> 403). Private reads are also sealed in a guest session."""
    guard_auth(request, ctx)
    ctx["require_user_actor"](request, "M3: HIVE cannot use this Focus 17 route")
    if private and _flag(ctx["is_guest"]):
        raise HTTPException(status_code=403, detail="guest session: private data is sealed")


def guard_mutating(request: Request, ctx: dict[str, Any]) -> None:
    """Mutations and sensor analysis, in the Focus 16 order: auth -> STOP latch 423 -> guest 403 -> user actor 403."""
    guard_auth(request, ctx)
    if _flag(ctx["is_stopped"]):
        raise HTTPException(status_code=423, detail="STOP is latched")
    if _flag(ctx["is_guest"]):
        raise HTTPException(status_code=403, detail="guest session: changes are sealed")
    ctx["require_user_actor"](request, "M3: HIVE cannot use this Focus 17 route")


def _profile_id(raw: Any) -> str:
    if type(raw) is not str or raw == "__guest__" or not _PROFILE_RE.fullmatch(raw):
        raise HTTPException(status_code=403, detail=NO_PROFILE_DETAIL)
    return raw


def active_profile(ctx: dict[str, Any]) -> str:
    """Server-derived profile id. Never read from the request; non-str values (True, 0, None) are refused."""
    return _profile_id(ctx["active_profile_id"]())


class GateClosed(HTTPException):
    """409: the state a request was admitted under no longer holds. Nothing was published or saved."""

    def __init__(self, detail: str) -> None:
        super().__init__(status_code=409, detail=detail)


class F17Gates:
    """The single owner of Focus 17 transient server state (Rev 3, FOCUS17-PLAN.md section 3).

    State: motion_open (bool, CLOSED at boot), motion_gen, profile_gen and stop_gen. No frames,
    no sessions, no buffers. Every transition runs under one lock with no I/O inside it. close_motion and
    profile_changing never raise, so a stop path can call them first, before any store I/O.

      CLOSED --enable_camera(token) store write OK, token still current--> OPEN
      OPEN   --close_motion(any reason) / profile_changing / a failed enable / admit sees the sensor off
               or unreadable--> CLOSED
      every close bumps motion_gen; profile_changing also bumps profile_gen.

    Generations are captured FIRST (GPT r3 I17): a handler calls motion_ticket() / enable_begin() /
    profile_snapshot() before its first await, so a close that lands while the body is still arriving, or while
    the sensor is being read, voids the request even if the camera is explicitly re-enabled in between.

    Two locks, one order: `store_lock` (a plain Lock owned here) serialises every sensor store mutation and may
    be held while the gate lock is taken briefly; the gate lock (the server's profile RLock) is NEVER held while
    the sensor store is written (enable_camera / disable_camera refuse that with RuntimeError).

    Wave 2 passes the server's profile lock (an RLock) so profile switches and these transitions serialise.
    """

    def __init__(self, lock: Any = None) -> None:
        self._lock = lock if lock is not None else threading.RLock()
        self.store_lock = threading.Lock()
        self.motion_open = False
        self.motion_gen = 0
        self.profile_gen = 0
        self.stop_gen = 0
        self.last_close_reason: str | None = "boot"

    # ---- transitions (never raise) ----
    def close_motion(self, reason: str, *, bump_stop: bool | None = None) -> None:
        with self._lock:
            # Clearing the persistent STOP latch can admit new work, never a
            # request, approval or worker that was in flight when STOP landed.
            should_bump = (
                reason in ("stop", "shutdown", "global_stop", "voice_stop", "barge_in_stop", "harmonia_stop")
                if bump_stop is None
                else bool(bump_stop)
            )
            if should_bump:
                self.stop_gen += 1
            self.motion_gen += 1
            self.motion_open = False
            self.last_close_reason = str(reason)[:64]

    def profile_changing(self, reason: str) -> None:
        with self._lock:
            self.profile_gen += 1
            self.motion_gen += 1
            self.motion_open = False
            self.last_close_reason = str(reason)[:64]

    def motion_ticket(self) -> int:
        """The generation a motion request runs under. Take it before the first await (before read_json)."""
        with self._lock:
            return self.motion_gen

    def enable_begin(self) -> int:
        """The token a camera-on toggle runs under. Take it before the first await (before reading the body)."""
        return self.motion_ticket()

    def enable_finish(self, token: int, ok: bool) -> bool:
        """Open only if the store write succeeded and no close happened since the token was taken. A failed
        write closes the gate even if it was OPEN (a failed repeat enable leaves the store state unknown)."""
        with self._lock:
            if ok and token == self.motion_gen:
                self.motion_open = True
                return True
            if not ok:
                self.motion_gen += 1
                self.motion_open = False
                self.last_close_reason = "enable_failed"
            return False

    def _refuse_store_io_under_gate_lock(self) -> None:
        owned = getattr(self._lock, "_is_owned", None)  # RLock in CPython; a plain Lock cannot tell
        if owned is not None and owned():
            raise RuntimeError("sensor store I/O must not run under the F17 gate (profile) lock")

    def enable_camera(self, token: int, write_on: Callable[[], Any], write_off: Callable[[], Any]) -> bool:
        """Camera-on toggle, serialised with every other camera store mutation (GPT r3 I17).

        Returns True if the gate opened. False means a close won (409, `stopped_during_enable`): either before
        the write (nothing is written) or during it (the write is undone with write_off, best effort; the gate
        stays CLOSED either way). A write_on exception closes the gate and propagates for the caller's 503/400."""
        self._refuse_store_io_under_gate_lock()
        with self.store_lock:
            if not self.motion_current(token):
                return False
            try:
                write_on()
            except BaseException:
                self.enable_finish(token, False)
                raise
            if self.enable_finish(token, True):
                return True
            try:
                write_off()
            except Exception:  # noqa: BLE001 - the gate is CLOSED regardless; admission re-reads the store
                pass
            return False

    def disable_camera(self, reason: str, write_off: Callable[[], Any], *, bump_stop: bool = False) -> Any:
        """Kill, camera off or hand_pose off: close first (never raises, no I/O), then write the store under
        store_lock, so no enable that started earlier can land its write after this one."""
        self.close_motion(reason, bump_stop=bump_stop)
        self._refuse_store_io_under_gate_lock()
        with self.store_lock:
            # Also invalidate any enable that raced the queue between intent and persistence.
            self.close_motion(reason, bump_stop=False)
            return write_off()

    def set_other_sensor(self, token: int, enabled: bool, write: Callable[[], Any]) -> Any:
        """All sensors share one JSON file. A toggle must not overwrite a later kill snapshot."""
        self._refuse_store_io_under_gate_lock()
        with self.store_lock:
            if enabled and not self.motion_current(token):
                raise GateClosed(MOTION_CLOSED_DETAIL)
            return write()

    # ---- motion admission and publication ----
    def admit_motion(self, sensor_enabled: Callable[[], Any], *, ticket: int) -> int:
        """Return the generation this request runs under (== ticket), or raise GateClosed. The sensor read (disk
        I/O) runs outside the lock; a read that fails or says off closes the gate (fail closed until an explicit
        enable). A close since `ticket` was taken refuses the request even if the gate was reopened since."""
        try:
            on = sensor_enabled() is True
        except Exception:  # noqa: BLE001 - an unreadable store counts as off
            on = False
        with self._lock:
            if ticket != self.motion_gen:
                raise GateClosed(MOTION_CLOSED_DETAIL)
            if not on:
                self.close_motion("sensor_off_or_unreadable")
            if not self.motion_open:
                raise GateClosed(MOTION_CLOSED_DETAIL)
            return ticket

    def motion_current(self, gen: int) -> bool:
        """Lock-free check between frames (an int read is atomic in CPython)."""
        return gen == self.motion_gen

    @contextmanager
    def publish_motion(self, gen: int) -> Iterator[None]:
        """Build the response inside this block. A close that returned before it is entered wins (409)."""
        with self._lock:
            if gen != self.motion_gen:
                raise GateClosed(MOTION_CLOSED_DETAIL)
            yield

    # ---- profile binding ----
    def action_snapshot(self, read_profile_id: Callable[[], Any]) -> tuple[tuple[int, int], str]:
        with self._lock:
            profile = _profile_id(read_profile_id())
            return (self.profile_gen, self.stop_gen), profile

    @contextmanager
    def bound_action(self, profile_gen: int, stop_gen: int) -> Iterator[None]:
        with self.bound_profile(profile_gen):
            if self.stop_gen != stop_gen:
                raise HTTPException(423, "STOP interrupted this action. Make a new request.")
            yield

    def profile_snapshot(self, read_profile_id: Callable[[], Any]) -> tuple[int, str]:
        with self._lock:
            profile = _profile_id(read_profile_id())
            return self.profile_gen, profile

    @contextmanager
    def bound_profile(self, gen: int) -> Iterator[None]:
        """Commit and build the response inside this block; a profile switch or guest change since the snapshot
        makes it raise GateClosed before anything is committed or returned."""
        with self._lock:
            if gen != self.profile_gen:
                raise GateClosed(PROFILE_CHANGED_DETAIL)
            yield

    def public_state(self) -> dict[str, Any]:
        with self._lock:
            return {"analysis_open": self.motion_open}
