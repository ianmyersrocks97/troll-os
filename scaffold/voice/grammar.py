"""Deterministic closed-grammar matcher for always-available spoken commands.

Charter §3.3 (always-available spoken commands), M4 (stop: no model in the path), 5A (why),
5B (undo / not now / too much / manual / auto), 2B (go quiet / later / digest), 4B (show me how),
1B (wind down), 1A (intent set / read back; Step H3), Step H4 (morning digest), Step H5 (wind down),
3A (mic off), §3.4 (yes / no / read it back), §3.5 ("more" expands the speech budget).

Zero model imports; every match reports model_calls == 0. Case-insensitive; tolerant of punctuation
and leading/trailing filler ("um, hey genie, could you please stop"). HANDSFREE_LEVEL = "H3".
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Optional

HANDSFREE_LEVEL = "H3"

# command -> (principle, accepted phrases). Phrases are lowercase, apostrophes/punctuation removed.
COMMANDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "stop": ("M4", ("stop", "stop it", "stop that", "stop talking", "stop now", "halt", "stop speaking",
                    "stop everything")),
    "why": ("5A", ("why", "why that", "why did you do that", "why did you do it", "why did that happen",
                   "why was that", "why is that")),
    "undo": ("5B", ("undo", "undo that", "undo it", "undo the last one", "undo last")),
    "not_now": ("5B", ("not now", "not right now", "not at the moment")),
    "too_much": ("5B", ("too much", "thats too much", "this is too much", "it is too much")),
    "manual_mode": ("5B", ("manual mode", "go manual", "switch to manual mode", "lock automation")),
    "auto_mode": ("5B", ("auto mode", "automatic mode", "go auto", "switch to auto mode", "unlock automation")),
    # Self-tuning. "undo" and "stop" already mean something else, so these say what they act on.
    "tuning_undo": ("5B", ("roll back the last tuning", "roll back tuning", "roll back the tuning",
                           "put the last tuning back")),
    "tuning_pause": ("5B", ("pause tuning", "pause self tuning", "pause the tuning")),
    "tuning_resume": ("5B", ("resume tuning", "resume self tuning", "resume the tuning")),
    "tuning_status": ("5A", ("what have you tuned", "what did you tune", "how is the tuning going")),
    "answer_wrong": ("5B", ("that answer was wrong", "the last answer was wrong")),
    "answer_right": ("5B", ("that answer was right", "the last answer was right")),
    "go_quiet": ("2B", ("go quiet", "go quiet mode", "quiet mode", "speech off")),
    "speak_again": ("2B", ("speak again", "you can speak again", "speech on", "speak up again")),
    "later": ("2B", ("later", "do it later", "ask me later", "save it for later", "move it to the digest")),
    "confirm_yes": ("§3.4", ("yes", "yeah", "yep", "yup", "confirm", "confirmed", "do it", "go ahead",
                            "yes do it", "affirmative")),
    "confirm_no": ("§3.4", ("no", "nope", "cancel", "dont", "do not", "never mind", "nevermind",
                           "dont do it", "negative")),
    "read_back": ("§3.4", ("read it back", "read that back", "read back", "read it to me again")),
    "show_me_how": ("4B", ("show me how", "show me how to do that", "how do i do that", "explain the steps")),
    "wind_down": ("1B", ("wind down", "wind it down", "lets wind down", "start winding down", "wind down now")),
    "intent_readback": ("1A", ("what was i doing", "what are we doing", "what am i doing",
                               "what was i working on", "what are we working on")),
    "digest": ("2B", ("morning digest", "read the morning digest", "what happened while i was away",
                      "what did i miss", "read my digest", "digest")),
    "wake": ("3A", ("wake", "wake up", "wake the system")),
    "sleep": ("3A", ("sleep", "go to sleep", "sleep mode", "system sleep")),
    "mic_off": ("3A", ("mic off", "microphone off", "turn off the mic", "turn the mic off", "mute the mic",
                       "turn off the microphone", "mute the microphone", "mute mic")),
    "more": ("§3.5", ("more", "tell me more", "say more", "go on", "expand", "keep going", "say that in full")),
}

_PRINCIPLE = {cmd: p for cmd, (p, _) in COMMANDS.items()}
_PRINCIPLE["intent_set"] = "1A"
_PHRASE_INDEX: dict[str, str] = {ph: cmd for cmd, (_, phs) in COMMANDS.items() for ph in phs}

_FILLER = {"um", "uh", "uhh", "umm", "erm", "hmm", "please", "okay", "ok", "hey", "genie", "trollie", "troll", "so", "well",
           "just", "kindly", "like", "right", "alright", "thanks"}
_LEAD_RE = re.compile(r"^(?:(?:can|could|would|will) you|i want you to|id like you to|i would like you to|"
                      r"lets|let us|go ahead and)\s+", re.I)
_INTENT_RE = re.compile(
    r"^set (?:my |the |our )?(?:session )?intent(?: to| as| is| for)?\s+(?P<intent>.+?)"
    r"(?:\s+(?:and\s+)?(?:done|finished|complete|finish) when\s+(?P<done>.+))?$", re.I)
_STOP_WORDS = {"stop", "halt"}


@dataclass
class GrammarMatch:
    command: str
    args: dict[str, Any] = field(default_factory=dict)
    principle: str = ""
    elapsed_ms: float = 0.0
    model_calls: int = 0
    matched_text: str = ""


def normalize(text: str) -> str:
    """Punctuation-stripped, whitespace-collapsed, case-preserved text (apostrophes dropped)."""
    text = (text or "").replace("’", "'").replace("'", "")
    return " ".join(re.sub(r"[^A-Za-z0-9 ]+", " ", text).split())


def _trim_fillers(words: list[str]) -> list[str]:
    while words and words[0].lower() in _FILLER:
        words = words[1:]
    while words and words[-1].lower() in _FILLER:
        words = words[:-1]
    return words


def _candidates(clean: str) -> list[str]:
    """Candidate cleaned strings, most specific first (fillers, polite prefixes, trailing 'now')."""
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
    """Return a GrammarMatch for a Charter §3.3 command, or None for free text. Never calls a model."""
    t0 = time.perf_counter()
    clean = normalize(text)
    found: Optional[tuple[str, dict]] = None
    cands = _candidates(clean)
    for cand in cands:
        m = _INTENT_RE.match(cand)
        if m:
            found = ("intent_set", {"intent": m.group("intent").strip(),
                                    "done_when": (m.group("done") or "").strip()})
            break
        cmd = _PHRASE_INDEX.get(cand.lower())
        if cmd:
            found = (cmd, {})
            break
    if found is None:
        # "stop" works mid-sentence (§3.3): leading "stop ..." or a short utterance ending in "stop".
        for cand in cands:
            toks = cand.lower().split()
            if toks and (toks[0] in _STOP_WORDS or (len(toks) <= 3 and toks[-1] in _STOP_WORDS
                                                     and toks[0] not in {"why", "dont", "do"})):
                found = ("stop", {})
                break
    if found is None:
        return None
    cmd, args = found
    return GrammarMatch(cmd, args, _PRINCIPLE[cmd], (time.perf_counter() - t0) * 1000.0, 0, clean)
