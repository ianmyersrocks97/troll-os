"""Pinned AG-UI 1.0 event emitter and STATE_SNAPSHOT resync broker.

Charter references:
- v4 §4 3.5, 5.2, B14, X28 (at most seven Orb states; deterministic event envelopes;
  STATE_SNAPSHOT resync over SSE with bounded reconnect catch-up).
- §5.1 (Data classes): Envelope metadata stays local/P1-max; declared DATA_CLASS_MAX = "P1".
- §12 (Module metadata): HANDSFREE_LEVEL = "H0", DATA_CLASS_MAX = "P1".
"""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from datetime import datetime, timezone
import json
import threading
from typing import Any, Callable, Optional

HANDSFREE_LEVEL = "H0"
DATA_CLASS_MAX = "P1"

AGUI_PROTOCOL = "ag-ui/1.0"

# B14: Strictly at most seven Orb states:
# idle, listening, thinking, working, needs-you, blocked, terminal (outcome: done | error).
ORB_STATES: tuple[str, ...] = (
    "idle",
    "listening",
    "thinking",
    "working",
    "needs-you",
    "blocked",
    "terminal",
)
assert len(ORB_STATES) <= 7, "B14 invariant: Orb must have at most 7 states"

VALID_OUTCOMES: tuple[Optional[str], ...] = ("done", "error", None)

AGUI_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "STATE_SNAPSHOT",
        "STATE_DELTA",
        "RUN_STARTED",
        "RUN_FINISHED",
        "RUN_ERROR",
        "STEP_STARTED",
        "STEP_FINISHED",
        "TEXT_MESSAGE_START",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_END",
        "CUSTOM",
    }
)

# Deterministic mapping from Coordinator / HIVE / future AVSR events ->
# (orb_state, outcome, agui_event_type)
SOURCE_EVENT_MAP: dict[str, tuple[str, Optional[str], str]] = {
    # AVSR / voice wake & stop events
    "lock": ("listening", None, "STATE_DELTA"),
    "avsr.lock": ("listening", None, "STATE_DELTA"),
    "unlock": ("idle", None, "STATE_DELTA"),
    "avsr.unlock": ("idle", None, "STATE_DELTA"),
    "stop": ("blocked", None, "STATE_DELTA"),
    "avsr.stop": ("blocked", None, "STATE_DELTA"),
    "barge_in": ("listening", None, "STATE_DELTA"),
    "avsr.barge_in": ("listening", None, "STATE_DELTA"),
    "voice.listening": ("listening", None, "STATE_DELTA"),
    "wake_ack": ("listening", None, "STATE_DELTA"),
    "stt.started": ("listening", None, "STATE_DELTA"),
    "tts.speaking": ("working", None, "STATE_DELTA"),
    "speaking": ("working", None, "STATE_DELTA"),
    # Coordinator / HIVE lifecycle events
    "idle": ("idle", None, "STATE_DELTA"),
    "ready": ("idle", None, "STATE_DELTA"),
    "reset": ("idle", None, "STATE_DELTA"),
    "task.cancelled": ("idle", None, "STATE_DELTA"),
    "listening": ("listening", None, "STATE_DELTA"),
    "thinking": ("thinking", None, "STATE_DELTA"),
    "thinking.easy": ("thinking", None, "STATE_DELTA"),
    "thinking.normal": ("thinking", None, "STATE_DELTA"),
    "thinking.hard": ("thinking", None, "STATE_DELTA"),
    "thinking:easy": ("thinking", None, "STATE_DELTA"),
    "thinking:normal": ("thinking", None, "STATE_DELTA"),
    "thinking:hard": ("thinking", None, "STATE_DELTA"),
    "plan.started": ("thinking", None, "STEP_STARTED"),
    "llm.thinking": ("thinking", None, "STATE_DELTA"),
    "route.deciding": ("thinking", None, "STATE_DELTA"),
    "working": ("working", None, "STATE_DELTA"),
    "run.started": ("working", None, "RUN_STARTED"),
    "task.running": ("working", None, "RUN_STARTED"),
    "step.started": ("working", None, "STEP_STARTED"),
    "tool.running": ("working", None, "STEP_STARTED"),
    "tool_running": ("working", None, "STEP_STARTED"),
    "needs_approval": ("needs-you", None, "STATE_DELTA"),
    "needs_you": ("needs-you", None, "STATE_DELTA"),
    "needs-you": ("needs-you", None, "STATE_DELTA"),
    "approval.required": ("needs-you", None, "STATE_DELTA"),
    "human.required": ("needs-you", None, "STATE_DELTA"),
    "blocked": ("blocked", None, "STATE_DELTA"),
    "paused": ("blocked", None, "STATE_DELTA"),
    "gate.rejected": ("blocked", None, "STATE_DELTA"),
    "estop": ("blocked", None, "STATE_DELTA"),
    "kill_switch": ("blocked", None, "STATE_DELTA"),
    # Terminal states (outcome distinguishes done vs error within 7 states)
    "done": ("terminal", "done", "RUN_FINISHED"),
    "completed": ("terminal", "done", "RUN_FINISHED"),
    "task.completed": ("terminal", "done", "RUN_FINISHED"),
    "run.finished": ("terminal", "done", "RUN_FINISHED"),
    "error": ("terminal", "error", "RUN_ERROR"),
    "failed": ("terminal", "error", "RUN_ERROR"),
    "task.failed": ("terminal", "error", "RUN_ERROR"),
    "run.error": ("terminal", "error", "RUN_ERROR"),
    # Live Coordinator hub event types (Fable C1), each folded onto the <= 7 Orb states
    "task": ("working", None, "RUN_STARTED"),
    "proposal": ("needs-you", None, "STATE_DELTA"),  # a proposal awaits the human
    "override": ("blocked", None, "STATE_DELTA"),  # human override halts autonomous action
    "voice": ("listening", None, "STATE_DELTA"),
    "intent": ("thinking", None, "STATE_DELTA"),
    "flush": ("idle", None, "STATE_DELTA"),  # queues/buffers cleared
    "wind_down": ("terminal", "done", "RUN_FINISHED"),  # orderly end of session
    # Presentation / telemetry events: no Orb transition; emit() keeps the current state
    "biological_state": ("idle", None, "CUSTOM"),
    "roles": ("idle", None, "CUSTOM"),
    "presenter": ("idle", None, "CUSTOM"),
    "tile": ("idle", None, "CUSTOM"),
    "export": ("idle", None, "CUSTOM"),
    "arena": ("idle", None, "CUSTOM"),
}

# Events that carry no Orb transition: emit() re-uses the gateway's current (orb_state, outcome).
STATE_PRESERVING_EVENTS: frozenset[str] = frozenset(
    {"biological_state", "roles", "presenter", "tile", "export", "arena"}
)

# Optional namespace prefixes on hub events ("coordinator.task" == "task").
_SOURCE_PREFIXES: tuple[str, ...] = ("coordinator.", "hub.", "hive.")

# Normalized source aliases that carry deterministic effort or presentation hints
# while strictly keeping the B14 Orb state set at <= 7 states (zero emotion states).
_THINKING_EFFORT_ALIASES: dict[str, str] = {
    "thinking.easy": "easy",
    "thinking.normal": "normal",
    "thinking.hard": "hard",
    "thinking:easy": "easy",
    "thinking:normal": "normal",
    "thinking:hard": "hard",
}
_EVENT_HINT_ALIASES: dict[str, str] = {
    "wake_ack": "waking",
    "speaking": "speaking",
    "tts.speaking": "speaking",
    "tool.running": "acting",
    "tool_running": "acting",
}


def _normalize_source_key(source_event: str) -> str:
    key = source_event.strip().lower()
    if key not in SOURCE_EVENT_MAP:
        for prefix in _SOURCE_PREFIXES:
            if key.startswith(prefix) and key[len(prefix):] in SOURCE_EVENT_MAP:
                return key[len(prefix):]
    return key


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def validate_orb_state(orb_state: str, outcome: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Enforce the <=7 Orb state invariant and terminal outcome pairing."""
    if orb_state not in ORB_STATES:
        raise ValueError(
            f"Invalid orb_state {orb_state!r}; must be one of {ORB_STATES}"
        )
    if outcome not in VALID_OUTCOMES:
        raise ValueError(
            f"Invalid outcome {outcome!r}; must be one of {VALID_OUTCOMES}"
        )
    if orb_state == "terminal":
        if outcome not in ("done", "error"):
            raise ValueError(
                "orb_state='terminal' requires outcome='done' or outcome='error'"
            )
    elif outcome is not None:
        raise ValueError(
            f"Non-terminal orb_state {orb_state!r} must have outcome=None, got {outcome!r}"
        )
    return orb_state, outcome


def map_source_event(
    source_event: str,
    *,
    payload: Optional[dict[str, Any]] = None,
    stop_to_idle: bool = False,
) -> tuple[str, Optional[str], str]:
    """Deterministically map a Coordinator / HIVE / AVSR event name to AG-UI 1.0 tuple.

    Returns ``(orb_state, outcome, agui_event_type)``.
    """
    if not isinstance(source_event, str) or not source_event.strip():
        raise ValueError("source_event must be a non-empty string")
    key = _normalize_source_key(source_event)
    if key not in SOURCE_EVENT_MAP:
        raise ValueError(f"Unmapped source event: {source_event!r}")

    orb_state, outcome, event_type = SOURCE_EVENT_MAP[key]
    if key in ("stop", "avsr.stop"):
        target = (payload or {}).get("stop_target") if isinstance(payload, dict) else None
        if stop_to_idle or target == "idle":
            orb_state = "idle"
    validate_orb_state(orb_state, outcome)
    return orb_state, outcome, event_type


def format_sse(event: dict[str, Any]) -> str:
    """Format a validated AG-UI 1.0 envelope as an SSE wire frame."""
    if not isinstance(event, dict):
        raise TypeError("event must be a dict")
    if event.get("protocol") != AGUI_PROTOCOL:
        raise ValueError(
            f"Expected protocol={AGUI_PROTOCOL!r}, got {event.get('protocol')!r}"
        )
    seq = event.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise ValueError(f"Invalid seq in AG-UI envelope: {seq!r}")
    event_type = event.get("type")
    if not isinstance(event_type, str) or event_type not in AGUI_EVENT_TYPES:
        raise ValueError(f"Invalid AG-UI event type: {event_type!r}")
    validate_orb_state(event.get("orb_state", ""), event.get("outcome"))

    data_json = json.dumps(event, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
    return f"id: {seq}\nevent: {event_type}\ndata: {data_json}\n\n"


class AgUiGateway:
    """Thread-safe AG-UI 1.0 event broker with bounded ring buffer and STATE_SNAPSHOT resync."""

    def __init__(
        self,
        *,
        max_buffer: int = 256,
        initial_state: str = "idle",
        clock: Optional[Callable[[], str]] = None,
    ) -> None:
        if max_buffer < 1:
            raise ValueError("max_buffer must be >= 1")
        validate_orb_state(initial_state, None)
        self._lock = threading.Lock()
        self._seq: int = 0
        self._orb_state: str = initial_state
        self._outcome: Optional[str] = None
        self._state_meta: dict[str, Any] = {}
        self._buffer: deque[dict[str, Any]] = deque(maxlen=max_buffer)
        self._max_buffer: int = max_buffer
        self._clock: Callable[[], str] = clock or _utc_now_iso
        self._subscribers: list[Callable[[dict[str, Any]], None]] = []

    @property
    def max_buffer(self) -> int:
        return self._max_buffer

    @property
    def seq(self) -> int:
        with self._lock:
            return self._seq

    @property
    def current_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "protocol": AGUI_PROTOCOL,
                "seq": self._seq,
                "orb_state": self._orb_state,
                "outcome": self._outcome,
                "meta": deepcopy(self._state_meta),
            }

    def subscribe(self, callback: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        """Register an in-process listener; returns an unsubscribe callable."""
        with self._lock:
            self._subscribers.append(callback)

        def _unsubscribe() -> None:
            with self._lock:
                try:
                    self._subscribers.remove(callback)
                except ValueError:
                    pass

        return _unsubscribe

    def emit(
        self,
        source_event: str,
        payload: Optional[dict[str, Any]] = None,
        *,
        stop_to_idle: bool = False,
    ) -> dict[str, Any]:
        """Map a Coordinator/HIVE/AVSR source event and emit an AG-UI 1.0 envelope."""
        orb_state, outcome, event_type = map_source_event(
            source_event, payload=payload, stop_to_idle=stop_to_idle
        )
        norm_key = _normalize_source_key(source_event)
        if norm_key in STATE_PRESERVING_EVENTS:
            with self._lock:
                orb_state, outcome = self._orb_state, self._outcome
        merged_payload = deepcopy(payload) if payload is not None else {}
        merged_payload.setdefault("source_event", source_event)
        if norm_key in _THINKING_EFFORT_ALIASES:
            merged_payload["effort"] = _THINKING_EFFORT_ALIASES[norm_key]
        if norm_key in _EVENT_HINT_ALIASES:
            merged_payload["hint"] = _EVENT_HINT_ALIASES[norm_key]
        return self.emit_raw(
            event_type,
            orb_state,
            outcome=outcome,
            payload=merged_payload,
        )

    def emit_raw(
        self,
        event_type: str,
        orb_state: str,
        *,
        outcome: Optional[str] = None,
        payload: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Validate and emit a direct AG-UI 1.0 envelope with monotonic sequence number."""
        if event_type not in AGUI_EVENT_TYPES:
            raise ValueError(f"Unsupported AG-UI event type: {event_type!r}")
        validate_orb_state(orb_state, outcome)

        safe_payload = deepcopy(payload) if payload is not None else {}
        with self._lock:
            self._seq += 1
            self._orb_state = orb_state
            self._outcome = outcome
            if isinstance(safe_payload.get("meta"), dict):
                self._state_meta.update(safe_payload["meta"])
            envelope: dict[str, Any] = {
                "protocol": AGUI_PROTOCOL,
                "seq": self._seq,
                "type": event_type,
                "orb_state": self._orb_state,
                "outcome": self._outcome,
                "ts_utc": self._clock(),
                "payload": safe_payload,
            }
            self._buffer.append(envelope)
            subs = list(self._subscribers)

        for cb in subs:
            cb(deepcopy(envelope))
        return deepcopy(envelope)

    def state_snapshot(self, payload: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Build an authoritative STATE_SNAPSHOT envelope at the current sequence number."""
        with self._lock:
            snap_payload: dict[str, Any] = {
                "orb_state": self._orb_state,
                "outcome": self._outcome,
                "last_seq": self._seq,
                "buffer_size": len(self._buffer),
                "buffer_oldest_seq": self._buffer[0]["seq"] if self._buffer else None,
                "meta": deepcopy(self._state_meta),
            }
            if payload:
                snap_payload.update(deepcopy(payload))
            return {
                "protocol": AGUI_PROTOCOL,
                "seq": self._seq,
                "type": "STATE_SNAPSHOT",
                "orb_state": self._orb_state,
                "outcome": self._outcome,
                "ts_utc": self._clock(),
                "payload": snap_payload,
            }

    def resync(self, last_seen_seq: Optional[int] = None) -> list[dict[str, Any]]:
        """Return reconnect catch-up envelopes from the bounded ring buffer.

        - If ``last_seen_seq`` is None, invalid, ahead of current seq, or older than
          the oldest retained event (evicted), returns ``[STATE_SNAPSHOT]``.
        - If ``last_seen_seq == current seq``, returns ``[]`` (client is caught up).
        - Otherwise returns the exact missed events in strictly increasing ``seq`` order.
        """
        with self._lock:
            if last_seen_seq is None or not isinstance(last_seen_seq, int) or isinstance(last_seen_seq, bool):
                return [self._snapshot_unlocked(reason="initial_sync")]
            if last_seen_seq < 0 or last_seen_seq > self._seq:
                return [self._snapshot_unlocked(reason="seq_out_of_range")]
            if last_seen_seq == self._seq:
                return []
            if not self._buffer:
                return [self._snapshot_unlocked(reason="empty_buffer")]

            oldest_seq = self._buffer[0]["seq"]
            # Client needs event (last_seen_seq + 1); if oldest_seq > last_seen_seq + 1,
            # at least one intermediate event was evicted from the ring buffer.
            if oldest_seq > last_seen_seq + 1:
                return [self._snapshot_unlocked(reason="buffer_evicted")]

            return [deepcopy(ev) for ev in self._buffer if ev["seq"] > last_seen_seq]

    def _snapshot_unlocked(self, *, reason: str) -> dict[str, Any]:
        return {
            "protocol": AGUI_PROTOCOL,
            "seq": self._seq,
            "type": "STATE_SNAPSHOT",
            "orb_state": self._orb_state,
            "outcome": self._outcome,
            "ts_utc": self._clock(),
            "payload": {
                "orb_state": self._orb_state,
                "outcome": self._outcome,
                "last_seq": self._seq,
                "resync_reason": reason,
                "buffer_size": len(self._buffer),
                "buffer_oldest_seq": self._buffer[0]["seq"] if self._buffer else None,
                "meta": deepcopy(self._state_meta),
            },
        }

    def buffered_events(self) -> list[dict[str, Any]]:
        """Return a snapshot copy of the bounded ring buffer."""
        with self._lock:
            return [deepcopy(ev) for ev in self._buffer]


__all__ = [
    "HANDSFREE_LEVEL",
    "DATA_CLASS_MAX",
    "AGUI_PROTOCOL",
    "ORB_STATES",
    "VALID_OUTCOMES",
    "AGUI_EVENT_TYPES",
    "SOURCE_EVENT_MAP",
    "STATE_PRESERVING_EVENTS",
    "validate_orb_state",
    "map_source_event",
    "format_sse",
    "AgUiGateway",
]
