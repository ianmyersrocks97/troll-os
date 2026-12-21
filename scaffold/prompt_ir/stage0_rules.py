"""Stage 0 rules classifier: deterministic, local, no model. Implements schema.StreamClassifier.

FAIL-SAFE: DIRECT_PROMPT only when the segment STARTS with a wake phrase and a request follows it
(an imperative verb or a question word, after optional openers such as "please" or "can you").
Anything unsure goes to the read-only buffer. Cue lists are data (fixtures/stage0_rules.json).
The segment is untrusted data: it is only compared against frozen rules, never executed or parsed as
labels, and `context` is ignored, so buffer text cannot change a verdict either.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from .schema import BufferEntry, StreamClass, _M

RULES_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "stage0_rules.json"
_TOKEN = re.compile(r"[a-z']+")
_PUNCT = " ,:;.!?-\u2014\u2013"


class Rules(_M):
    wake_phrases: tuple[str, ...]
    openers: tuple[str, ...] = ()
    imperative_verbs: tuple[str, ...] = ()
    question_words: tuple[str, ...] = ()
    reported_markers: tuple[str, ...] = ()
    thinking_cues: tuple[str, ...] = ()
    max_direct_chars: int = 400


def _norm(s: str) -> str:
    # NFKC folds full-width forms. Zero-width characters and look-alike letters are NOT stripped or mapped:
    # they break a wake phrase, which fails safe (not DIRECT).
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


class RulesStreamClassifier:
    def __init__(self, rules: Rules | None = None):
        r = rules or Rules(**{k: v for k, v in json.loads(RULES_FIXTURE.read_text(encoding="utf-8")).items() if k[0] != "_"})
        self.rules = Rules(**{k: tuple(sorted({_norm(x) for x in v}, key=len, reverse=True)) if isinstance(v, tuple) else v
                              for k, v in r.model_dump().items()})

    def classify(self, segment: str, context: tuple[BufferEntry, ...] = ()) -> StreamClass:
        if not isinstance(segment, str):
            return StreamClass.AMBIENT_CHAT  # not text: buffer-only, never a prompt
        t = _norm(segment)
        if self._is_direct(t):
            return StreamClass.DIRECT_PROMPT
        # ponytail: ambient vs thinking is a keyword guess; both go to the buffer, so a mix-up is harmless.
        return StreamClass.THINKING_OUT_LOUD if any(c in t for c in self.rules.thinking_cues) else StreamClass.AMBIENT_CHAT

    def _is_direct(self, t: str) -> bool:
        r = self.rules
        if not t or len(t) > r.max_direct_chars or any(m in t for m in r.reported_markers):
            return False
        for w in r.wake_phrases:
            if t.startswith(w) and (not w[-1].isalnum() or not t[len(w):len(w) + 1].isalnum()):
                rest = t[len(w):].lstrip(_PUNCT)
                break
        else:
            return False
        stripped = True
        while stripped:  # "please can you ..."; each pass removes one opener, so this ends
            stripped = False
            for o in r.openers:
                if rest.startswith(o + " "):
                    rest, stripped = rest[len(o) + 1:].lstrip(_PUNCT), True
                    break
        m = _TOKEN.match(rest)
        # ponytail: 'wake phrase + request' cannot tell who said it, or whether it is quoted without a listed
        # marker, read from a document, or addressed to someone else. Known ceilings, see known_ceilings in
        # fixtures/stage0_segments.json. Upgrade path: speaker id upstream, or a local model behind this gate.
        return bool(m) and (m.group() in r.imperative_verbs or m.group() in r.question_words)
