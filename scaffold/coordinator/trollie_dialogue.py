"""Slang-aware comprehension, 1-2 sentence summary readback, and iterative multi-turn
clarification for Trollie (all powered by loopback local LLMs + deterministic rules).

Charter M1-M7 / A9 / P0 invariants:
- Never executes any tool during understanding or clarification.
- Never mutates quoted literal payloads or text after a colon (`Summarize this note: ...`).
- Signed HMAC clarification tokens prevent cross-profile or stale-generation replay.
- Keeps asking focused questions across turns until the user's request makes sense, or
  cleanly aborts when the user says stop/cancel/nevermind.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from typing import Any

from scaffold.coordinator.operation_intent import command_only

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_CLARIFY_ROUNDS = 8
TOKEN_TTL_SECONDS = 900

_ABORT_RE = re.compile(
    r"^(?:never ?mind|nvm|forget it|cancel|stop|abort|nah|nope|nothing|drop it|skip it|leave it)[.!?\s]*$",
    re.I,
)

# Leading casual greetings, hype fillers, and colloquial request openers.
_SLANG_LEAD_RE = re.compile(
    r"^(?:(?:yo+|ayy+|ey+|hey+|sup|what(?:'s|s) up|bruh|bro|fam|homie|dawg|mate|chief|boss|trollie|trolley|troll os|tee|genie|hive)[\s,!.:-]+)+",
    re.I,
)

_SLANG_FILLER_RE = re.compile(
    r"\b(?:low[- ]?key|high[- ]?key|ngl|tbh|fr+|for real|real talk|no cap|deadass|literally|basically|like,)\s+",
    re.I,
)

# Targeted slang -> canonical intent phrases applied ONLY outside quoted strings and literal colon payloads.
_SLANG_PHRASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:finna|boutta|about to|fixin'? to)\s+", re.I), " "),
    (re.compile(r"\b(?:tryna|trying to|wanna|want to|gonna|going to)\s+(?:have you\s+)?", re.I), " "),
    (re.compile(r"\b(?:hook me up with|hit me with|slide me|drop me|lemme get|let me get|can i get|gimme)\s+(?:a\s+|an\s+|some\s+)?", re.I), "make "),
    (re.compile(r"\b(?:cook up|whip up|slap together|spin up|knock out|crank out|throw together)\s+", re.I), "create "),
    (re.compile(r"\b(?:give me |get me |make )?(?:a |the )?(?:quick |fast |short )?(?:rundown|tl;?dr|cliff ?notes|recap|spark ?notes|digest|summary) (?:on|of|for)\s+(?:this |these |the |my )?(?:notes?|text|doc|stuff|things?)?\b", re.I), "Summarize this note"),
    (re.compile(r"\b(?:boil down|break down|sum up)\s+(?:this |these |the |my )?(?:notes?|text|doc)\b", re.I), "Summarize this note"),
    (re.compile(r"\b(?:check|balance|audit|reconcile|count)\s+(?:my |the )?(?:bread|paper|cheddar|bankroll|cashflow|finances|books|ledger)\b", re.I), "reconcile bookkeeping"),
    (re.compile(r"\b(?:sick|dope|fire|fresh|clean|lit|cool)\s+(?:logo|wordmark|brand badge|brand)\b", re.I), "brand wordmark"),
    (re.compile(r"\b(?:logo|brand badge)\s+(?:for|named|called)\b", re.I), "brand wordmark for"),
    (re.compile(r"\b(?:chill|mellow|soft|lo[- ]?fi)\s+(?:beat|banger|track|jam|vibe|tune|type beat)\b", re.I), "gentle instrumental loop"),
    (re.compile(r"\b(?:hype|lit|fire|banger|energetic|fast)\s+(?:beat|track|jam|vibe|tune|type beat)\b", re.I), "upbeat instrumental loop"),
    (re.compile(r"\b(?:spooky|moody|gritty|hard)\s+(?:beat|track|jam|vibe|tune|type beat)\b", re.I), "dark instrumental loop"),
    (re.compile(r"\b(?:spacey|trippy|floaty|ambient)\s+(?:beat|track|jam|vibe|tune|type beat)\b", re.I), "dreamy instrumental loop"),
    (re.compile(r"\b(?:crunch|peep|check|analyze|run stats on)\s+(?:these |the |my )?(?:numbers|nums|data|digits|stats)\b", re.I), "data stats for"),
    (re.compile(r"\b(?:slap|throw|put|drop|pack|turn|export)\s+(?:it|that|this|everything|all of it)?\s*(?:in|into|as|to)\s+(?:a\s+)?(?:clean\s+|nice\s+)?pdf\b", re.I), "create a PDF"),
    (re.compile(r"\bpdf\s+(?:it|that|this)\b", re.I), "create a PDF"),
    (re.compile(r"\b(?:slap|throw|put|drop|pack|turn|export)\s+(?:it|that|this|everything)?\s*(?:in|into|as|to)\s+(?:a\s+)?(?:word doc|docx)\b", re.I), "create a docx"),
    (re.compile(r"\b(?:3d |solid )?(?:box|block|cube)\s+(?=\d)", re.I), "CAD box "),
    (re.compile(r"\b(?:game ?plan|roadmap)\s*:", re.I), "project schedule:"),
    (re.compile(r"\b(?:what(?:'s| is) |math |calc |do )?(\d+(?:\.\d+)?)\s*(?:times|x)\s*(\d+(?:\.\d+)?)\b", re.I), r"What is \1 * \2"),
)

_GIBBERISH_VOWELS = re.compile(r"[aeiouy]", re.I)
_VAGUE_NOUNS = re.compile(
    r"\b(?:stuff|things?|whatchamacallit|doohickey|whatever|something|somehow|idk|dunno|maybe)\b",
    re.I,
)

SLANG_INTERPRET_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["understood", "plain_english", "summary_readback", "clarifying_question", "canonical_prompt", "options"],
    "properties": {
        "understood": {"type": "boolean"},
        "plain_english": {"type": "string", "minLength": 1, "maxLength": 240},
        "summary_readback": {"type": "string", "minLength": 1, "maxLength": 360},
        "clarifying_question": {"type": "string", "maxLength": 420},
        "canonical_prompt": {"type": "string", "maxLength": 500},
        "options": {
            "type": "array",
            "maxItems": 4,
            "items": {"type": "string", "minLength": 1, "maxLength": 120},
        },
    },
}


_IMPERATIVE_CHAIN_RE = re.compile(
    r"(?:(?<=[.!?])\s+|\s+)(?:and then|then|followed by|afterwards?)\s+"
    r"(?=(?:reconcil\w*|check\s+(?:my|the)\s+(?:bread|paper|cheddar|bankroll|cashflow|finances|books|ledger)|"
    r"balance|audit|create|make|export|save|generate|build|slap|throw|put|drop|pack|turn|pdf|"
    r"summari[sz]\w*|prepare|compare|draw|sketch|compose|calculate|what\s+is|run|use\s+|"
    r"brand\b|cad\b|data\s+stats|studio\b|profession\b|project\s+schedule|"
    r"cook\s+up|whip\s+up|hook\s+me\s+up|drop\s+me|crunch|peep)\b)",
    re.I,
)


def _rewrite_segment(seg: str) -> str:
    """Apply slang normalization to a non-quoted, non-payload command segment."""
    out = seg.strip()
    out = _SLANG_LEAD_RE.sub("", out)
    out = _SLANG_FILLER_RE.sub("", out)
    for pat, repl in _SLANG_PHRASES:
        out = pat.sub(repl, out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    return out


_QUOTE_SPAN_RE = re.compile(r'("[^"]*"|“[^”]*”)')


def _mask_quotes(text: str) -> tuple[str, list[str]]:
    quotes: list[str] = []

    def _repl(m: re.Match[str]) -> str:
        idx = len(quotes)
        quotes.append(m.group(0))
        return f"\x00Q{idx}\x00"

    return _QUOTE_SPAN_RE.sub(_repl, text), quotes


def _unmask_quotes(text: str, quotes: list[str]) -> str:
    for idx, q in enumerate(quotes):
        text = text.replace(f"\x00Q{idx}\x00", q)
    return text


def _rewrite_unquoted(seg: str) -> str:
    """Rewrite slang only outside double-quoted or smart-quoted literal spans (byte-for-byte verbatim)."""
    masked, quotes = _mask_quotes(seg)
    parts = re.split(r"(\x00Q\d+\x00)", masked)
    out: list[str] = []
    for p in parts:
        if not p:
            continue
        if re.fullmatch(r"\x00Q\d+\x00", p):
            out.append(p)
        else:
            rw = _rewrite_segment(p)
            if rw:
                out.append(rw)
    rebuilt = " ".join(out)
    rebuilt = re.sub(r"\s+([.,!?;:])", r"\1", rebuilt)
    rebuilt = re.sub(r"\s{2,}", " ", rebuilt).strip()
    return _unmask_quotes(rebuilt, quotes)


def normalize_slang(text: str) -> tuple[str, bool]:
    """Translate casual/slang phrasing to clean English while preserving quoted strings & colon payloads.

    Returns (normalized_text, was_modified).
    """
    if not isinstance(text, str) or not text.strip():
        return text, False
    raw = text.strip()
    # Mask quotes BEFORE searching for ':' or chain cues so quoted strings never split or mutate (M-3, L-3).
    masked, quotes = _mask_quotes(raw)
    if ":" in masked:
        masked_head, _, masked_tail = masked.partition(":")
        norm_head = _rewrite_unquoted(masked_head)
        chain_m = _IMPERATIVE_CHAIN_RE.search(masked_tail)
        if chain_m:
            literal_part = masked_tail[:chain_m.start()].rstrip()
            chain_part = masked_tail[chain_m.start():]
            norm_chain = _rewrite_unquoted(chain_part)
            rebuilt_masked = (
                f"{norm_head}: {literal_part.strip()} {norm_chain}".strip()
                if literal_part.strip()
                else f"{norm_head}: {norm_chain}".strip()
            )
        else:
            rebuilt_masked = f"{norm_head}: {masked_tail.strip()}".strip()
    else:
        rebuilt_masked = _rewrite_unquoted(masked)

    rebuilt = _unmask_quotes(rebuilt_masked, quotes)
    changed = rebuilt.casefold() != raw.casefold()
    return rebuilt, changed


def looks_unintelligible(text: str) -> bool:
    """Detect keyboard smash, symbol noise, or near-empty nonsense that always requires clarification."""
    if not isinstance(text, str):
        return True
    s = text.strip()
    if len(s) < 3:
        return True
    words = re.findall(r"[A-Za-z0-9]+", s)
    if not words:
        return True
    alpha_words = [w for w in words if w.isalpha()]
    if alpha_words:
        # Check for keyboard smash / consonant-only strings / extreme repeated chars.
        weird = 0
        for w in alpha_words:
            low = w.lower()
            if len(low) >= 5 and not _GIBBERISH_VOWELS.search(low):
                weird += 1
            elif re.search(r"[bcdfghjklmnpqrstvwxz]{5,}", low):
                weird += 1
            elif re.search(r"(?:asdfg|sdfgh|dfghj|fghjk|ghjkl|qwert|werty|zxcvb)", low):
                weird += 1
            elif re.search(r"(.)\1{3,}", low):
                weird += 1
            elif len(low) >= 7 and len(set(low)) <= 2:
                weird += 1
        if weird >= max(1, (len(alpha_words) + 1) // 2):
            return True
    # Single bare slang word with no object or action (e.g. "yo", "bruh", "sup", "thing").
    if len(words) == 1 and words[0].lower() in {
        "yo", "bruh", "bro", "sup", "hey", "hi", "hmm", "uh", "um", "uhh", "idk", "stuff", "thing",
    }:
        return True
    return False


def build_readback_summary(
    original_text: str,
    recipe: dict[str, Any],
    schedule: list[dict[str, Any]],
) -> str:
    """Generate a crisp 1-2 sentence plain-English summary confirming what Trollie heard and who runs it."""
    if not schedule:
        return "Here's what I heard: you want me to run a local desk action on this PC. Confirm when you're ready and I'll get started."

    if len(schedule) == 1:
        s = schedule[0]
        lane = "using your GPU (pausing 3D briefly while it runs)" if s.get("gpu_heavy") else "on CPU so your 3D sandbox stays smooth"
        return (
            f"Here's what I heard: you want me to {s['plain_goal']}. "
            f"I'll hand this to {s['pantheon_seat']} at {s['desk_label']} using {s['software']} ({lane})."
        )

    goals = [s["plain_goal"] for s in schedule]
    if len(goals) == 2:
        goal_str = f"{goals[0]}, and then {goals[1]}"
    else:
        goal_str = ", ".join(goals[:-1]) + f", and finally {goals[-1]}"

    desks = []
    for s in schedule:
        tag = f"{s['desk_label']} ({s['pantheon_seat']} · {s['software']})"
        if tag not in desks:
            desks.append(tag)
    gpu_steps = [s["step"] for s in schedule if s.get("gpu_heavy")]
    pacing = (
        f"GPU step(s) {', '.join(map(str, gpu_steps))} will briefly pause 3D to protect VRAM and resume right after."
        if gpu_steps
        else "All steps run sequentially on CPU so your 3D sandbox stays at 60 FPS."
    )
    return (
        f"Here's what I heard: you want me to {goal_str}. "
        f"I'll run these {len(schedule)} steps in order across {' -> '.join(desks[:4])}. {pacing}"
    )


def _sign_session(secret: bytes, pid: str, gen: Any, payload: dict[str, Any]) -> str:
    body = json.dumps({"pid": pid, "gen": list(gen) if isinstance(gen, tuple) else gen, **payload},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def make_dialogue_token(
    secret: bytes,
    pid: str,
    gen: Any,
    *,
    original_text: str,
    history: list[dict[str, str]],
    round_num: int,
    partial_summary: str,
    ttl_seconds: int = TOKEN_TTL_SECONDS,
) -> dict[str, Any]:
    core = {
        "kind": "trollie_dialogue_v1",
        "original_text": original_text[:1000],
        "history": history[-MAX_CLARIFY_ROUNDS:],
        "round": int(round_num),
        "partial_summary": partial_summary[:320],
        "exp": int(time.time()) + int(ttl_seconds),
    }
    return {**core, "sig": _sign_session(secret, pid, gen, core)}


def verify_dialogue_token(raw: Any, secret: bytes, pid: str, gen: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or raw.get("kind") != "trollie_dialogue_v1":
        return None
    sig = raw.get("sig")
    if not isinstance(sig, str) or len(sig) != 64:
        raise ValueError("Invalid clarification session signature.")
    core = {
        "kind": "trollie_dialogue_v1",
        "original_text": raw.get("original_text"),
        "history": raw.get("history"),
        "round": raw.get("round"),
        "partial_summary": raw.get("partial_summary"),
        "exp": raw.get("exp"),
    }
    if (not isinstance(core["original_text"], str) or not isinstance(core["history"], list)
            or not isinstance(core["round"], int) or not 1 <= core["round"] <= MAX_CLARIFY_ROUNDS
            or not isinstance(core["partial_summary"], str)
            or not isinstance(core["exp"], int) or isinstance(core["exp"], bool)):
        raise ValueError("Malformed clarification session.")
    expected = _sign_session(secret, pid, gen, core)
    if not hmac.compare_digest(expected, sig):
        raise ValueError("Clarification session expired or does not match active profile.")
    if core["exp"] < int(time.time()):
        raise ValueError("Clarification session expired.")
    return core


def interpret_with_local_llm(
    combined_text: str,
    router: Any | None,
    *,
    data_class: str = "P0",
    prior_history: list[dict[str, str]] | None = None,
) -> tuple[dict[str, Any] | None, int]:
    """Ask the live local LLM to interpret slang/casual speech or generate targeted clarifying questions."""
    if router is None:
        return None, 0
    hist_block = ""
    if prior_history:
        lines = [f"Q: {h.get('q', '')}\nA: {h.get('a', '')}" for h in prior_history[-4:]]
        hist_block = "PRIOR_QA:\n" + "\n".join(lines) + "\n"
    prompt = (
        "You are Trollie, a helpful local PC assistant. The user may speak in slang, typos, or casual shorthand.\n"
        "Available local specialist desks: Bookshelf Nook (summarize notes, brief, PDF, DOCX), "
        "Ledger Desk (bookkeeping reconciliation, data stats), Light Table (2D rose art, SDXL image, Brand wordmark), "
        "Media Console (instrumental music loop, video, voice), Craft Workbench (CAD 3D box, 3D rose, code), "
        "Wall Board (project schedule, calendar, calculator, date math).\n"
        "If the user's request is clear enough to execute one or more concrete local desk actions, set understood=true, "
        "write a clear 1-2 sentence summary_readback ('Here is what I heard: ...'), and write canonical_prompt in plain English "
        "keeping all exact numbers/colors/notes.\n"
        "If the request is unintelligible, vague, or missing required inputs (like the note text, numbers, title, or what they want built), "
        "set understood=false, write a 1-sentence first-person summary_readback ('Here is what I heard so far: ...'), and ask 1 short plain-English "
        "question (under 200 characters) in clarifying_question with 2-4 concrete options.\n"
        f"{hist_block}"
        f"USER_MESSAGE={json.dumps(combined_text[:1200], ensure_ascii=False)}\n"
        "Reply ONLY with a valid JSON object matching the schema."
    )
    routed = router.route(
        prompt,
        payload_class=data_class,
        confidence=1.0,
        response_schema=SLANG_INTERPRET_SCHEMA,
        schema_name="trollie_slang_interpret",
    )
    calls = int(routed.get("model_calls", 0))
    if routed.get("mode") != "local-model":
        return None, calls
    try:
        parsed = json.loads(routed["result"])
        if isinstance(parsed, dict) and isinstance(parsed.get("understood"), bool):
            return parsed, calls
    except (ValueError, TypeError):
        pass
    return None, calls


def build_clarification_reply(
    *,
    original_text: str,
    latest_text: str,
    prior_history: list[dict[str, str]],
    round_num: int,
    secret: bytes,
    pid: str,
    gen: Any,
    router: Any | None = None,
    data_class: str = "P0",
) -> dict[str, Any]:
    """Produce a conversational 1-2 sentence readback + targeted follow-up question to keep clarifying."""
    if _ABORT_RE.match(latest_text.strip()):
        return {
            "status": "needs_input",
            "requires_approval": False,
            "why_line": "Got it — stopped and cancelled that request. Tell me whenever you want to start something new.",
            "readback_summary": "You asked me to cancel, so nothing was planned or started.",
            "clarification": None,
            "model_calls": 0,
        }

    unintelligible = looks_unintelligible(latest_text) and not prior_history
    combined = original_text if not prior_history else (
        original_text + " | Clarifications: " + "; ".join(f"{h['q']} -> {h['a']}" for h in prior_history)
    )

    llm_res = None
    model_calls = 0
    if not unintelligible and router is not None:
        llm_res, model_calls = interpret_with_local_llm(combined, router, data_class=data_class, prior_history=prior_history)

    if llm_res and llm_res.get("understood") and llm_res.get("canonical_prompt"):
        # Return resolved canonical prompt so routes_comp can plan it cleanly!
        return {
            "status": "resolved",
            "canonical_text": str(llm_res["canonical_prompt"]).strip(),
            "readback_summary": str(llm_res.get("summary_readback") or llm_res.get("plain_english") or "").strip(),
            "model_calls": model_calls,
        }

    if unintelligible:
        summary = "I couldn't make sense of that message yet, so I haven't started anything."
        question = (
            "Could you tell me in plain words what you want to build or check? "
            "For example: summarize a note, balance a budget, design a logo, generate art, compose music, or run a multi-step job."
        )
        options = [
            "Summarize a note and turn it into a PDF",
            "Check a bookkeeping balance or crunch numbers",
            "Design a brand wordmark or sketch 2D/3D art",
            "Compose a chill instrumental beat",
        ]
    elif llm_res and llm_res.get("clarifying_question"):
        summary = str(llm_res.get("summary_readback") or "I caught part of what you want, but I need one quick detail before I schedule the desks.").strip()
        question = str(llm_res["clarifying_question"]).strip()
        options = [str(o) for o in (llm_res.get("options") or [])[:4]]
    else:
        summary = f"I heard '{latest_text.strip()[:90]}', but I'm not sure which desk tool or exact inputs you want me to use yet."
        if _VAGUE_NOUNS.search(combined):
            question = "Which concrete deliverable should I build first, and what text, numbers, or style should I use?"
        else:
            question = "Could you give me the exact inputs (like the note text, numbers, color/title, or the steps in order) so I can line up the right desks?"
        options = [
            "Summarize this note: <paste text> then create a PDF",
            "Reconcile bookkeeping opening 100 entries 25, -10 closing 115",
            "Brand wordmark for MyStudio in #23534c",
            "Create a gentle instrumental loop at 96 BPM for 12 seconds",
        ]

    if round_num >= MAX_CLARIFY_ROUNDS:
        summary = "We reached the clarification limit for this thread, so I stopped without running anything."
        question = "Start a fresh request with one of the example formats when you're ready."
        return {
            "status": "needs_input",
            "requires_approval": False,
            "why_line": f"{summary} {question}".strip(),
            "readback_summary": summary,
            "clarifying_question": question,
            "clarification_round": round_num,
            "clarification": None,
            "model_calls": model_calls,
        }

    next_history = [*prior_history, {"q": question, "a": ""}]
    token = make_dialogue_token(
        secret, pid, gen,
        original_text=original_text,
        history=next_history,
        round_num=round_num + 1,
        partial_summary=summary,
    )
    why = f"{summary} {question}".strip()
    return {
        "status": "needs_input",
        "requires_approval": False,
        "why_line": why,
        "readback_summary": summary,
        "clarifying_question": question,
        "clarification_round": round_num,
        "clarification": {
            "kind": "trollie_dialogue",
            "round": round_num,
            "question": question,
            "summary": summary,
            "options": options,
            "context": token,
        },
        "model_calls": model_calls,
    }
