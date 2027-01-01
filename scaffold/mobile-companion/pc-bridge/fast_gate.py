"""Layer 0 Fast Decision / Triage Gate (Sub-100ms Python counterpart to src/os/fastDecisionGate.ts)."""
from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Callable, Optional

from grammar import match_closed_grammar

MAX_TINY_CLASSIFIER_MB = 50.0

_WAKE_RE = re.compile(r"\b(?:hey\s+)?trollie\b", re.IGNORECASE)
_FALSE_POS_RE = re.compile(r"^(?:uh+|um+|hmm+|hm+|ah+|oh+|cough|noise|static|\.+|\s*)$", re.IGNORECASE)
_NATIVE_TIME_RE = re.compile(r"\b(?:what\s+time\s+is\s+it|current\s+time|tell\s+me\s+the\s+time)\b", re.IGNORECASE)
_NATIVE_TIMER_RE = re.compile(r"\b(?:set\s+(?:a\s+)?timer\s+for\s+(\d+\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)))\b", re.IGNORECASE)
_NATIVE_FLASHLIGHT_RE = re.compile(r"\b(?:turn\s+(on|off)\s+(?:the\s+)?(?:flashlight|torch))\b", re.IGNORECASE)
# Require explicit morph verb ("turn into", "transform into", "morph into") so "I want to become a doctor" never triggers a morph!
_NATIVE_MORPH_RE = re.compile(r"\b(?:turn\s+into|transform\s+into|morph\s+into)\s+(?:a|an|the)?\s*([a-z0-9 -]{2,32})", re.IGNORECASE)
_PC_HEAVY_RE = re.compile(r"\b(?:render\s+video|generate\s+video|train\s+lora|deep\s+research|search\s+my\s+pc|compile\s+repo|run\s+pytest)\b", re.IGNORECASE)
_SLOT1_RE = re.compile(r"\b(?:write\s+(?:a\s+)?(?:function|script|code)|prove|solve\s+equation|refactor|analyze\s+architecture|compare\s+tradeoffs)\b", re.IGNORECASE)


@dataclass(frozen=True)
class GateDecision:
    route: str
    woke_llm: bool
    latency_ms: float
    native_tool: Optional[dict[str, str]] = None
    reason: str = ""


def triage_fast_gate(
    text: str,
    *,
    require_wake_word: bool = False,
    tiny_classifier: Optional[Callable[[str], tuple[str, float]]] = None,
    tiny_classifier_mb: float = 0.0,
) -> GateDecision:
    if tiny_classifier is not None and tiny_classifier_mb > MAX_TINY_CLASSIFIER_MB:
        raise ValueError(f"Layer 0 classifier exceeds {MAX_TINY_CLASSIFIER_MB} MB limit ({tiny_classifier_mb} MB)")

    t0 = time.perf_counter()

    def _done(route: str, woke: bool, tool: Optional[dict[str, str]] = None, reason: str = "") -> GateDecision:
        return GateDecision(
            route=route,
            woke_llm=woke,
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            native_tool=tool,
            reason=reason,
        )

    raw = (text or "").strip()
    if not raw or _FALSE_POS_RE.match(raw):
        return _done("false_positive_block", False, reason="empty_or_noise")

    gm = match_closed_grammar(raw)
    if gm and gm.command == "stop":
        return _done("stop", False, reason="closed_grammar_stop")
    if gm and gm.command in ("pause_speech", "go_quiet"):
        return _done("pause_speech", False, reason="speech_pause")

    if require_wake_word and not _WAKE_RE.search(raw):
        return _done("false_positive_block", False, reason="missing_wake_word")

    clean = _WAKE_RE.sub("", raw).strip()
    if _NATIVE_TIME_RE.search(clean):
        return _done("native_tool", False, {"name": "clock_read_time"}, "native_clock")
    tm = _NATIVE_TIMER_RE.search(clean)
    if tm:
        return _done("native_tool", False, {"name": "clock_set_timer", "duration": tm.group(1).strip()}, "native_timer")
    fl = _NATIVE_FLASHLIGHT_RE.search(clean)
    if fl:
        return _done("native_tool", False, {"name": "device_flashlight", "state": fl.group(1).lower()}, "native_flashlight")
    m = _NATIVE_MORPH_RE.search(clean)
    if m:
        return _done("native_tool", False, {"name": "trollie_morph_shape", "target": m.group(1).strip()}, "native_morph")
    if _PC_HEAVY_RE.search(clean):
        return _done("pc_offload", False, reason="heavy_pc_offload")
    if _SLOT1_RE.search(clean):
        return _done("slot1_heavy_worker", True, reason="slot1_reasoning")

    if tiny_classifier is not None:
        intent, conf = tiny_classifier(clean)
        if conf >= 0.72:
            return _done(intent, intent in ("slot0_orchestrator", "slot1_heavy_worker"), reason="tiny_onnx_classifier")

    return _done("slot0_orchestrator", True, reason="slot0_chat")
