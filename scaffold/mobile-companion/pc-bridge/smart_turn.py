"""Semantic End-of-Turn & Anti-Interruption Controller for Trollie PC Voice Gateway.

Wired into `pipecat_pipeline.py`'s `TurnGuardStage` and runnable standalone in unit tests.
Uses `grammar.py` (ported from Troll OS `scaffold/voice/grammar.py`) so:
- Global STOP matches "stop", "stop talking", "stop everything", "please stop", "halt".
- "wait" / "hold on" / "quiet" pause TTS ONLY (`barge_in_pause`) without latching global PC STOP.
- Mid-thought pauses wait patiently up to `thinking_pause_ms` (2.8s).
- Backchannels ("mm-hmm", "yeah", "uh-huh") and self-echoes are suppressed while Trollie speaks.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Literal

from grammar import match_closed_grammar

ActionKind = Literal[
    "wait",
    "commit",
    "ignore_backchannel",
    "ignore_echo",
    "barge_in_stop",
    "barge_in_pause",
    "barge_in_yield",
]

_BACKCHANNEL_RE = re.compile(
    r"^(?:uh[- ]?huh|mm[- ]?hmm|mhm|hmm+|yeah|yep|yup|ok(?:ay)?|right|sure|gotcha|cool|nice|ah+|oh+)[.!?,\s]*$",
    re.IGNORECASE,
)
_INCOMPLETE_END_RE = re.compile(
    r"(?:\b(?:um+|uh+|er+|hmm+|like|so|and|but|or|because|if|when|while|that|which|about|into|onto|over|under|through|without|to|for|with|from|the|a|an|my|your|let me think|hold on|wait)\s*$|[,;:-]\s*$)",
    re.IGNORECASE,
)


def _tokenize(text: str) -> list[str]:
    norm = re.sub(r"\be mail\b", "email", text.lower())
    return re.findall(r"[a-z0-9]+", norm)


@dataclass(frozen=True)
class SmartTurnConfig:
    base_silence_ms: int = 820
    thinking_pause_ms: int = 2800
    barge_in_min_speech_ms: int = 420
    barge_in_min_words: int = 2
    echo_window_s: float = 3.2
    echo_overlap_ratio: float = 0.70


@dataclass(frozen=True)
class TurnDecision:
    action: ActionKind
    reason: str
    command: str | None = None
    wait_ms: int = 0
    model_calls: int = 0


class SmartTurnController:
    def __init__(self, config: SmartTurnConfig | None = None) -> None:
        self.config = config or SmartTurnConfig()
        self.speaking = False
        self._spoken_history: list[tuple[set[str], float | None]] = []

    def begin_speaking(self, text: str, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self.speaking = True
        toks = set(_tokenize(text))
        if toks:
            self._spoken_history.append((toks, None))
        self._prune(ts)

    def end_speaking(self, now: float | None = None) -> None:
        ts = time.monotonic() if now is None else now
        self.speaking = False
        self._spoken_history = [
            (toks, ts if ended is None else ended)
            for toks, ended in self._spoken_history
        ]
        self._prune(ts)

    def _prune(self, now: float) -> None:
        self._spoken_history = [
            (toks, ended)
            for toks, ended in self._spoken_history
            if ended is None or (now - ended) <= self.config.echo_window_s
        ]

    def is_stop_command(self, text: str) -> bool:
        m = match_closed_grammar(text)
        return bool(m and m.command == "stop")

    def is_backchannel(self, text: str) -> bool:
        clean = text.strip()
        return not clean or bool(_BACKCHANNEL_RE.match(clean))

    def is_incomplete_thought(self, text: str) -> bool:
        clean = text.strip()
        if not clean:
            return True
        if clean[-1] in ".?!" and not _INCOMPLETE_END_RE.search(clean[:-1]):
            return False
        return bool(_INCOMPLETE_END_RE.search(clean))

    def is_self_echo(self, transcript: str, now: float | None = None) -> bool:
        if self.is_stop_command(transcript):
            return False
        ts = time.monotonic() if now is None else now
        self._prune(ts)
        toks = _tokenize(transcript)
        if not toks:
            return False
        speaking_now = any(ended is None for _, ended in self._spoken_history)
        if not speaking_now and len(toks) < 2:
            return False
        for spoken_toks, _ in self._spoken_history:
            overlap = sum(1 for t in toks if t in spoken_toks)
            if overlap / len(toks) >= self.config.echo_overlap_ratio:
                return True
        return False

    def evaluate(
        self,
        transcript: str,
        *,
        silence_ms: int,
        speech_ms: int = 500,
        is_final: bool = True,
        now: float | None = None,
    ) -> TurnDecision:
        clean = transcript.strip()
        if not clean:
            return TurnDecision(action="wait", reason="empty", wait_ms=self.config.base_silence_ms)

        gm = match_closed_grammar(clean)
        if gm and gm.command == "stop":
            self.end_speaking(now)
            return TurnDecision(action="barge_in_stop", command="stop", reason="closed_grammar_stop", model_calls=0)

        if self.is_self_echo(clean, now):
            return TurnDecision(action="ignore_echo", reason="self_echo_overlap", model_calls=0)

        if gm and gm.command in ("pause_speech", "go_quiet"):
            self.end_speaking(now)
            return TurnDecision(action="barge_in_pause", command=gm.command, reason="speech_pause_only", model_calls=0)

        if self.speaking:
            if self.is_backchannel(clean) or speech_ms < self.config.barge_in_min_speech_ms:
                return TurnDecision(action="ignore_backchannel", reason="suppressed_while_speaking", model_calls=0)
            if len(_tokenize(clean)) >= self.config.barge_in_min_words:
                self.end_speaking(now)
                return TurnDecision(action="barge_in_yield", reason="intentional_barge_in", model_calls=0)
            return TurnDecision(action="ignore_backchannel", reason="short_non_stop_utterance", model_calls=0)

        incomplete = self.is_incomplete_thought(clean)
        required_silence = self.config.thinking_pause_ms if incomplete else self.config.base_silence_ms
        if silence_ms < required_silence:
            return TurnDecision(
                action="wait",
                reason="thinking_pause_incomplete_clause" if incomplete else "awaiting_turn_end",
                wait_ms=required_silence - silence_ms,
                model_calls=0,
            )
        if not is_final:
            return TurnDecision(action="wait", reason="interim_transcript", wait_ms=250, model_calls=0)

        return TurnDecision(action="commit", command=gm.command if gm else None, reason="turn_complete", model_calls=0)
