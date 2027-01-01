"""Closed-grammar voice command matcher ported from Troll OS `scaffold/voice/grammar.py`.

Zero model calls. Separates global STOP (`stop`) from speech-only pauses (`pause_speech`
like "wait" / "hold on") so casual pauses never latch a global PC emergency STOP.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional

COMMANDS: dict[str, tuple[str, ...]] = {
    "stop": (
        "stop",
        "do stop",
        "stop it",
        "stop that",
        "stop talking",
        "stop now",
        "halt",
        "stop speaking",
        "stop everything",
        "emergency stop",
    ),
    "pause_speech": (
        "wait",
        "wait a second",
        "wait a sec",
        "hold on",
        "hang on",
        "one second",
        "pause",
    ),
    "confirm_yes": (
        "yes",
        "yeah",
        "yep",
        "yup",
        "confirm",
        "confirmed",
        "approve",
        "approved",
        "do it",
        "go ahead",
        "yes do it",
        "affirmative",
    ),
    "confirm_no": (
        "no",
        "nope",
        "cancel",
        "reject",
        "rejected",
        "dont",
        "do not",
        "never mind",
        "nevermind",
        "dont do it",
        "negative",
    ),
    "go_quiet": ("go quiet", "go quiet mode", "quiet mode", "quiet", "hush", "speech off"),
    "speak_again": ("speak again", "you can speak again", "speech on", "speak up again"),
}

_PHRASE_INDEX: dict[str, str] = {ph: cmd for cmd, phs in COMMANDS.items() for ph in phs}
_FILLER = {
    "um", "uh", "uhh", "umm", "erm", "hmm", "please", "okay", "ok", "hey",
    "genie", "trollie", "troll", "so", "well", "just", "kindly", "like",
    "right", "alright", "thanks",
}
_LEAD_RE = re.compile(
    r"^(?:(?:can|could|would|will) you|i want you to|id like you to|i would like you to|"
    r"lets|let us|go ahead and)\s+",
    re.I,
)
_STOP_WORDS = {"stop", "halt"}


EXPLICIT_APPROVAL_PHRASES = frozenset({
    "confirm",
    "confirmed",
    "approve",
    "approved",
    "do it",
    "go ahead",
    "yes do it",
    "affirmative",
})

_TRAILING_STOP_PREV_BLOCKLIST = frozenset({
    "dont", "didnt", "doesnt", "not", "never", "cant", "wont", "couldnt", "shouldnt", "wouldnt",
    "ever", "will", "might", "may", "must", "to", "probably",
    "bus", "pit", "non", "full", "door", "truck", "train", "rest",
    "store", "shop", "next", "last", "first", "pitstop", "back", "short",
})

_QUESTION_LEAD_WORDS = frozenset({
    "what", "how", "when", "where", "why", "who", "did", "does",
    "is", "are", "will", "would", "can", "could", "should",
})

_QUESTION_OR_NEGATION_LEAD_RE = re.compile(
    r"^(?:do you know|did you|does anyone|have you|i couldnt|i cant|i wont|dont ever)\b", re.I
)
_STOP_PREFIX_RE = re.compile(
    r"^(?:(?:no|nope|yeah|yep|wait|hold on|hang on|hey|oh|actually|please|trollie|genie|i said|shut up|thats wrong|that is wrong|dont do that|do not do that|cancel that)\s+)+",
    re.I,
)
_CLAUSE_SPLIT_RE = re.compile(r"[,;.!?\u2014\u2013]+")


@dataclass(frozen=True)
class GrammarMatch:
    command: str
    matched_text: str
    explicit_approval: bool = False


def normalize(text: str) -> str:
    text = (text or "").replace("\u2019", "'").replace("'", "")
    return " ".join(re.sub(r"[^A-Za-z0-9 ]+", " ", text).split())


def _trim_fillers(words: list[str]) -> list[str]:
    while words and words[0].lower() in _FILLER:
        words = words[1:]
    while words and words[-1].lower() in _FILLER:
        words = words[:-1]
    return words


def _candidates(clean: str) -> list[str]:
    seen: list[str] = []

    def add(s: str) -> None:
        s = " ".join(_trim_fillers(s.split()))
        if s and s not in seen:
            seen.append(s)

    add(clean)
    add(_LEAD_RE.sub("", " ".join(_trim_fillers(clean.split()))))
    for s in list(seen):
        if s.lower().endswith(" now") and not s.lower().endswith("not now"):
            add(s[:-4])
    return seen


def match_closed_grammar(text: str) -> Optional[GrammarMatch]:
    raw = text or ""
    clean = normalize(raw)
    if not clean:
        return None

    # 1. R5 Blocker 3 (R4-3): Check EVERY punctuation-separated clause (not just the last!)
    clauses = [normalize(c) for c in _CLAUSE_SPLIT_RE.split(raw)]
    clauses = [c for c in clauses if c]
    if len(clauses) > 1:
        for clause in clauses:
            for cand in _candidates(clause):
                if _PHRASE_INDEX.get(cand.lower()) == "stop":
                    return GrammarMatch(command="stop", matched_text=clean)

    cands = _candidates(clean)
    for cand in cands:
        low = cand.lower()
        cmd = _PHRASE_INDEX.get(low)
        if cmd:
            return GrammarMatch(
                command=cmd,
                matched_text=clean,
                explicit_approval=(cmd == "confirm_yes" and low in EXPLICIT_APPROVAL_PHRASES),
            )
        stripped = _STOP_PREFIX_RE.sub("", low)
        if stripped != low:
            if _PHRASE_INDEX.get(stripped) == "stop" or (stripped and stripped.split()[0] in _STOP_WORDS):
                return GrammarMatch(command="stop", matched_text=clean)

    for cand in cands:
        low = cand.lower()
        toks = low.split()
        if not toks:
            continue
        if toks[0] in _STOP_WORDS:
            return GrammarMatch(command="stop", matched_text=clean)
        if toks[-1] in _STOP_WORDS:
            prev = toks[-2] if len(toks) >= 2 else ""
            if (
                toks[0] not in _QUESTION_LEAD_WORDS
                and not _QUESTION_OR_NEGATION_LEAD_RE.search(low)
                and prev not in _TRAILING_STOP_PREV_BLOCKLIST
            ):
                return GrammarMatch(command="stop", matched_text=clean)
    return None
