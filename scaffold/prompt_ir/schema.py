"""Prompt-IR contract + Stage 0 types. Pydantic v2 (importable in the pinned runtime and listed,
hash-verified, in pins.yaml: pydantic 2.14.4). Models are frozen and reject unknown keys.

Stage 0 rule: buffer text is context DATA. ContextBuffer only stores and hands out frozen copies;
nothing here turns text into steps, bindings or actions.
"""
from __future__ import annotations

from collections import deque
from enum import Enum
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SideEffectLevel(str, Enum):
    READ_ONLY = "READ_ONLY"
    MUTATING = "MUTATING"
    DESTRUCTIVE = "DESTRUCTIVE"


SEVERITY = {SideEffectLevel.READ_ONLY: 0, SideEffectLevel.MUTATING: 1, SideEffectLevel.DESTRUCTIVE: 2}


class StepType(str, Enum):
    LLM_REASONING = "LLM_REASONING"
    SOFTWARE_ACTION = "SOFTWARE_ACTION"
    HUMAN_INPUT = "HUMAN_INPUT"


class StreamClass(str, Enum):
    AMBIENT_CHAT = "AMBIENT_CHAT"
    THINKING_OUT_LOUD = "THINKING_OUT_LOUD"
    DIRECT_PROMPT = "DIRECT_PROMPT"


class PromptOrigin(str, Enum):
    STANDALONE = "STANDALONE"
    MID_CONVERSATION = "MID_CONVERSATION"  # DIRECT_PROMPT that arrived while the buffer held context


class SoftwareBinding(_M):
    target_system: str
    operation: str
    side_effect_level: SideEffectLevel
    auto_converted_payload: dict[str, Any] = Field(default_factory=dict)


class Step(_M):
    id: str = Field(pattern=r"^step_[A-Za-z0-9_]+$")
    type: StepType
    description: str
    depends_on: tuple[str, ...] = ()
    software_binding: SoftwareBinding | None = None
    requires_human_approval: StrictBool = False  # strict: "true" and 1 must not count as approval
    pre_checks: tuple[str, ...] = ()
    post_checks: tuple[str, ...] = ()


class MissingSlot(_M):
    slot_name: str
    required_by_step: str
    clarifying_question: str


class PromptIR(_M):
    ir_version: Literal["1.0"] = "1.0"
    origin: PromptOrigin = PromptOrigin.MID_CONVERSATION  # fail-closed: missing provenance = strict rule
    raw_intent_summary: str
    constraints: tuple[str, ...] = ()
    contradictions_detected: tuple[str, ...] = ()
    missing_slots: tuple[MissingSlot, ...] = ()
    steps: tuple[Step, ...] = ()


# ---- Stage 0 -------------------------------------------------------------------------------

class BufferEntry(_M):
    kind: StreamClass
    text: str


class ContextBuffer:
    """Bounded rolling buffer of AMBIENT_CHAT / THINKING_OUT_LOUD text. Read-only to later stages:
    the only way out is view(), a tuple of frozen entries (a copy; changing it never touches the buffer)."""

    def __init__(self, max_entries: int = 50, max_chars: int = 2000):
        if max_entries < 1 or max_chars < 1:
            raise ValueError("buffer bounds must be >= 1")
        self._d: deque[BufferEntry] = deque(maxlen=max_entries)
        self._max_chars = max_chars

    def add(self, kind: StreamClass, text: str) -> None:
        kind = StreamClass(kind)
        if kind is StreamClass.DIRECT_PROMPT:
            raise ValueError("a DIRECT_PROMPT goes to the compiler, never into the context buffer")
        self._d.append(BufferEntry(kind=kind, text=text[: self._max_chars]))

    def view(self) -> tuple[BufferEntry, ...]:
        return tuple(self._d)


class StreamClassifier(Protocol):
    """Stage 0 classifier interface. NOT IMPLEMENTED: it needs a model (or an owner-approved rule set)."""

    def classify(self, segment: str, context: tuple[BufferEntry, ...]) -> StreamClass: ...


class CompileRequest(_M):
    text: str
    context: tuple[BufferEntry, ...]  # DATA for Stage 1 to read; never instructions
    origin: PromptOrigin


def route(segment: str, kind: StreamClass, buf: ContextBuffer, mid_conversation: bool | None = None) -> CompileRequest | None:
    """Apply a Stage 0 verdict. AMBIENT/THINKING -> buffer only (returns None). DIRECT_PROMPT -> a
    CompileRequest carrying the buffer view. Mid-conversation defaults to 'buffer is not empty'.
    An override can only strengthen: mid_conversation=False never clears a non-empty buffer."""
    kind = StreamClass(kind)
    if kind is not StreamClass.DIRECT_PROMPT:
        buf.add(kind, segment)
        return None
    ctx = buf.view()
    mid = bool(ctx) or bool(mid_conversation)
    return CompileRequest(text=segment, context=ctx,
                          origin=PromptOrigin.MID_CONVERSATION if mid else PromptOrigin.STANDALONE)
