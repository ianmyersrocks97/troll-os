"""Local-LLM sequential multi-step orchestrator across all attached specialist desks.

Connects Trollie's `/api/comp/intent/plan` & `/confirm` pipeline to every local specialist desk:
  - desk: built-in text operations (summarize_note, compare_docs, prepare_brief)
  - studio: creative & document recipes (pdf, docx, rose, illustration, film, game, music, sculta)
  - f18: all 16 local Profession Studios (brand, video, audio, game, tutor, research,
         executive, bookkeeping, data, marketing, project, software, it, cad, legal, health)
  - operation: all installed HIVE-001..HIVE-720 capabilities
  - engine: all 11 admitted local creator engines (SDXL, Juggernaut, LTX, ACE-Step,
            TripoSR, Kokoro, Tesseract, Qwen3.5-4B, Gemma-4-E4B, Gemma-4-26B, Reranker)

Charter M1-M7 / A9 / P0 invariants:
  - Planning NEVER executes any tool or modifies any user file; it emits a T2-gated proposal.
  - Strictly loopback local LLMs only (via DirectRouter -> llama-swap :8080 / LM Studio :1234).
  - Dangerous side-effect chains (shell, upload, email, delete, install, exfil) are refused.
  - Execution runs strictly sequentially (step 1 -> step 2 -> ... -> step N), checking STOP
    and live PC VRAM/memory budgets between every step, with Sandbox GPU pre-yield notifications.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
import textwrap
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

from scaffold.creative.design import ActionBlocked, ActionError, RequestHint
from scaffold.gateway import creator, local_llm_fallback, vram_swap
from scaffold.coordinator import profession_studios

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_STEPS = 6
PLAN_TRIES = 3

# Hard security fence: multi-step plans may NEVER include shell execution, network egress,
# destructive host deletion, or external publishing/sharing.
_FORBIDDEN_MULTI_EFFECT = re.compile(
    r"\$\(|\b(?:powershell|cmd(?:\.exe)?|bash|sh\s+-c)\b|"
    r"\b(?:upload|download|send|publish|post|submit|install|execute|overwrite|delete|erase|"
    r"launch|grant|authori[sz]e|pay|wire|forward|tweet|connect|go live|start streaming|"
    r"e-?mail (?:it|this|them)|share (?:it|this|them))\b",
    re.I,
)

_COMPOUND_CUE = re.compile(
    r"(?:\b(?:and then|then|afterwards?|followed by|next,?)\b|"
    r"\b(?:step\s*1\b.*\bstep\s*2\b)|"
    r"(?:^|\s)1[.)]\s+.+\s+2[.)]\s+|"
    r"\bfirst\b.+\b(?:then|second|finally)\b|"
    r"\bmulti[- ]?step\b|\bsequential(?:ly)?\b|\b[2-6][- ]step\b)",
    re.I | re.S,
)

_PENDING_PREV_SENTINEL = "__TROLLIE_PENDING_PREVIOUS_OUTPUT__"

_TEXT_CONSUMING_ACTIONS = frozenset({"pdf", "docx", "summarize_note", "prepare_brief"})
_NON_TEXT_ACTIONS = frozenset({"illustration", "rose", "sculta", "film", "music", "game", "pdf", "docx"})
_NON_TEXT_ENGINES = frozenset({
    "sdxl-base-1.0", "juggernaut-xl", "ltx-2.5-22b-dev-int8",
    "ace-step-1.5-turbo", "triposr", "voicebox-kokoro-82m",
})

_EXPLICIT_NON_F18_HEAD_RE = re.compile(
    r"^(?:please\s+)?(?:summari[sz]e|compare|prepare\s+(?:a\s+)?brief|"
    r"(?:create|make|export|save|generate|build)\s+(?:a\s+|an\s+|the\s+)?(?:pdf|docx|word\s+doc(?:ument)?)|"
    r"draw|sketch|paint|compose|render|"
    r"calculate\s+(?!(?:data|stats?|statistics|outliers?|quartiles?|bookkeeping|reconcil))|"
    r"what\s+is|use\s+)\b",
    re.I,
)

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

_PAYLOAD_CHAIN_RE = re.compile(
    r"(?:\s*;\s*|\s*(?:(?<=[.!?])\s+|\s+)(?:and\s+then|then|next,?|followed\s+by|afterwards?|finally,?)\s+)"
    r"(?=(?:reconcil\w*|check\s+(?:my|the)\s+(?:bread|paper|cheddar|bankroll|cashflow|finances|books|ledger)|"
    r"balance|audit|create|make|export|save|generate|build|slap|throw|put|drop|pack|turn|pdf|"
    r"summari[sz]\w*|prepare|compare|draw|sketch|compose|render|calculate|what\s+is|run|use\s+|"
    r"brand\b|cad\b|data\s+stats|studio\b|profession\b|project\s+schedule|"
    r"cook\s+up|whip\s+up|hook\s+me\s+up|drop\s+me|crunch|peep)\b)",
    re.I,
)

_CLAUSE_SPLIT = re.compile(
    r"(?:\s*;\s*|\s*\band then\b\s*|\s*,?\s*\bthen\b\s*|\s*,?\s*\bfollowed by\b\s*|"
    r"\s*,?\s*\bafterwards?\b\s*|\s*,?\s*\bnext,?\s+|\s*,?\s*\bfinally,?\s+|"
    r"(?:^|\s)(?:step\s*)?[1-6][.):]\s+)",
    re.I,
)

SEQUENTIAL_PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["steps"],
    "properties": {
        "steps": {
            "type": "array",
            "minItems": 2,
            "maxItems": MAX_STEPS,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["desk", "action", "prompt", "uses_previous_output"],
                "properties": {
                    "desk": {
                        "type": "string",
                        "enum": ["desk", "studio", "f18", "operation", "engine"],
                    },
                    "action": {"type": "string", "minLength": 1, "maxLength": 64},
                    "prompt": {"type": "string", "minLength": 1, "maxLength": 600},
                    "uses_previous_output": {"type": "boolean"},
                },
            },
        },
    },
}


def specialist_desk_inventory() -> dict[str, Any]:
    """Read-only summary of every attached specialist desk reachable by Trollie."""
    from scaffold.capabilities import operations as ops
    from scaffold.coordinator.genie_actions import LABELS, TEXT_ACTIONS

    f18_list = [s["id"] for s in profession_studios.catalog()["studios"]]
    op_avail = sum(1 for t in ops.OPERATIONS.values() if not ops.unavailable(t))
    eng_avail = [k for k in creator.ENGINES if not creator.blocked_reason(k)]
    return {
        "desk": list(TEXT_ACTIONS),
        "studio": [k for k in LABELS if k not in TEXT_ACTIONS],
        "f18": f18_list,
        "engine": eng_avail,
        "operation_total": len(ops.OPERATIONS),
        "operation_available": op_avail,
        "gpu_heavy_engines": sorted(creator.CARD_MIB.keys()),
    }


def has_forbidden_side_effects(text: str) -> bool:
    """Return True when unquoted command text asks for shell, egress, or destructive host effects."""
    from scaffold.coordinator.operation_intent import command_only

    return bool(_FORBIDDEN_MULTI_EFFECT.search(command_only(text)))


def looks_multi_clause(text: str) -> bool:
    """True when the prompt structurally asks for 2+ sequential clauses (even if one contains a forbidden verb)."""
    if not isinstance(text, str) or len(text.strip()) < 10:
        return False
    from scaffold.coordinator.operation_intent import command_only

    if len(_split_clauses_raw(text)) >= 2:
        return True
    cmd = command_only(text)
    head = cmd.split(":", 1)[0] if ":" in cmd else cmd
    return bool(re.search(r"\b(?:multi[- ]?step|sequential(?:ly)?|[2-9][- ]step)\b", head, re.I))


def is_compound_request(text: str) -> bool:
    """True when the prompt clearly asks for 2+ sequential steps without forbidden side effects."""
    if not looks_multi_clause(text):
        return False
    if has_forbidden_side_effects(text):
        return False
    return True


def _f18_studio_map() -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in profession_studios.catalog()["studios"]}


def _validate_f18_recipe(studio_id: str, inputs: dict[str, str], mode: str = "do") -> dict[str, Any]:
    """Validate F18 Profession Studio inputs deterministically without persisting anything."""
    studios = _f18_studio_map()
    if studio_id not in studios:
        raise ActionError(f"Unknown profession studio '{studio_id}'.")
    if mode not in profession_studios.MODES:
        mode = "do"
    # Dry-run validate inputs through profession_studios.run (pure in-memory computation, zero side effects).
    try:
        preview = profession_studios.run({"studio": studio_id, "mode": mode, "inputs": inputs})
    except profession_studios.InvalidDraft as exc:
        raise ActionError(f"Check inputs for {studio_id} studio: {exc}") from None
    return {
        "version": 1,
        "action": "f18_studio",
        "params": {
            "studio": studio_id,
            "mode": mode,
            "inputs": dict(inputs),
            "preview_summary": preview.get("summary", ""),
        },
    }


def recognize_f18_studio(text: str) -> dict[str, Any] | None:
    """Recognize direct natural-language or JSON prompts for all 16 F18 Profession Studios."""
    if not isinstance(text, str) or not text.strip():
        return None
    from scaffold.coordinator.conversational import request_words

    try:
        words = request_words(text).strip()
    except ActionError:
        return None
    low = words.lower()

    # 1. Explicit JSON syntax: "profession <studio>: { ... }" or "studio <studio>: { ... }"
    if m := re.match(r"^(?:profession|studio|desk)\s+([a-z]{2,20})\s*:\s*(\{.+\})$", words, re.I | re.S):
        sid = m[1].lower()
        if sid in _f18_studio_map():
            try:
                raw_inputs = json.loads(m[2])
            except ValueError:
                raise ActionError(f"Check the JSON settings for the {sid} studio.") from None
            if not isinstance(raw_inputs, dict):
                raise ActionError(f"Supply a JSON object of fields for the {sid} studio.")
            str_inputs = {str(k): str(v) for k, v in raw_inputs.items()}
            return _validate_f18_recipe(sid, str_inputs)

    # Scan only the command head before ':' so literal note/document payloads never hijack routing.
    head = words.split(":", 1)[0].strip() if ":" in words else words
    head_low = head.lower()
    if _EXPLICIT_NON_F18_HEAD_RE.match(head_low):
        return None

    # 2. Bookkeeping reconciliation: "reconcile bookkeeping opening 100 entries 25, -10 closing 115"
    # Trigger keyword is matched only in head_low so literal note payloads never hijack routing;
    # once triggered, parameters may appear after ':' ("reconcile bookkeeping: opening 100 ...").
    if re.search(r"\b(?:bookkeeping|reconcil(?:e|iation)|ledger)\b", head_low):
        op = re.search(r"\bopening\s+([+-]?\d+(?:\.\d{1,2})?)", low)
        cl = re.search(r"\bclosing\s+([+-]?\d+(?:\.\d{1,2})?)", low)
        en = re.search(r"\bentries?\s+([+-]?\d+(?:\.\d{1,2})?(?:\s*[,;\n]\s*[+-]?\d+(?:\.\d{1,2})?)*)", low)
        if op and cl and en:
            lines = "\n".join(x.strip() for x in re.split(r"[,;\n]+", en[1]) if x.strip())
            return _validate_f18_recipe("bookkeeping", {"opening": op[1], "entries": lines, "closing": cl[1]})

    # 3. Brand wordmark: "brand wordmark for Acme in #23534c"
    if re.search(r"\b(?:brand|wordmark|logo)\b", head_low):
        color = re.search(r"(#[0-9a-f]{6})\b", low)
        name_m = re.search(r"\b(?:for|named|called)\s+([A-Za-z0-9 _&-]{1,40}?)(?:\s+(?:in|with|using|#)|[.,!?]|$)", words, re.I)
        if color and name_m:
            return _validate_f18_recipe("brand", {"name": name_m[1].strip(), "color": color[1]})

    # 4. Data outlier & summary stats: "data stats for 10, 20, 30, 100" or "data stats: 10, 20, 30, 100"
    if re.search(r"\b(?:data|stats?|statistics|outliers?|quartiles?)\b", head_low):
        nums = re.findall(r"(?<![A-Za-z#])[+-]?\d+(?:\.\d+)?(?![A-Za-z])", low)
        if len(nums) >= 3:
            return _validate_f18_recipe("data", {"values": "\n".join(nums[:512])})

    # 5. Project schedule / critical path: "project schedule: Design 3, Build 5 Design, Test 2 Build"
    if re.search(r"\b(?:project schedule|critical path|project plan)\b", head_low) and ":" in words:
        tail = words.split(":", 1)[1].strip()
        rows = [r.strip() for r in re.split(r"[;\n]+", tail) if r.strip()]
        formatted: list[str] = []
        for row in rows:
            if "," in row:
                formatted.append(row)
            else:
                parts = row.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    formatted.append(", ".join(parts))
        if formatted:
            return _validate_f18_recipe("project", {"tasks": "\n".join(formatted)})

    # 6. CAD solid box: "cad box 100 x 50 x 25 tolerance 0.5" or "cad box: 100 x 50 x 25 tolerance 0.5"
    if re.search(r"\b(?:cad|watertight|solid box)\b", head_low):
        dims = re.search(r"(\d+(?:\.\d+)?)\s*(?:x|by|×)\s*(\d+(?:\.\d+)?)\s*(?:x|by|×)\s*(\d+(?:\.\d+)?)", low)
        tol = re.search(r"\btolerance\s+(\d+(?:\.\d+)?)", low)
        if dims:
            return _validate_f18_recipe("cad", {
                "width": dims[1], "depth": dims[2], "height": dims[3],
                "tolerance": tol[1] if tol else "0.5",
            })

    # 7. Tutor linear algebra problem: "tutor problem seed 7"
    if m := re.search(r"\b(?:tutor|algebra|math practice)\b.*\bseed\s+(\d{1,6})\b", low if re.search(r"\b(?:tutor|algebra|math practice)\b", head_low) else ""):
        return _validate_f18_recipe("tutor", {"seed": m[1]})

    # 8. Game playtest level: "game playtest seed 4 normal"
    if m := re.search(r"\b(?:game playtest|platformer playtest)\b.*\bseed\s+(\d{1,6})\b", low if re.search(r"\b(?:game playtest|platformer playtest)\b", head_low) else ""):
        diff = next((d for d in ("easy", "normal", "hard") if re.search(rf"\b{d}\b", low)), "normal")
        return _validate_f18_recipe("game", {"seed": m[1], "difficulty": diff})

    # 9. Marketing copy draft: "marketing copy: Product | Audience | Benefit | Action"
    if re.search(r"\bmarketing\b", head_low) and ":" in words:
        parts = [p.strip() for p in words.split(":", 1)[1].split("|")]
        if len(parts) == 4 and all(parts):
            return _validate_f18_recipe("marketing", {
                "product": parts[0], "audience": parts[1], "benefit": parts[2], "action": parts[3],
            })

    # 10. Executive agenda: "executive agenda 09:30: Kickoff, 15; Review, 30"
    if m := re.search(r"\b(?:executive|meeting)\s+agenda\s+([0-2]\d:[0-5]\d)\s*:\s*(.+)$", words, re.I):
        rows = [r.strip() for r in re.split(r"[;\n]+", m[2]) if r.strip()]
        if rows:
            return _validate_f18_recipe("executive", {"start": m[1], "agenda": "\n".join(rows)})

    return None


def describe_f18(params: dict[str, Any]) -> str:
    studio = params["studio"]
    mode = params.get("mode", "do")
    summary = params.get("preview_summary")
    base = f"Profession Studio ({studio}, {mode})"
    return f"{base} · {summary}" if summary else base


def run_f18(params: dict[str, Any], out: Path, stop: Callable[[], bool]) -> Path:
    if stop():
        raise InterruptedError
    result = profession_studios.run({
        "studio": params["studio"],
        "mode": params.get("mode", "do"),
        "inputs": dict(params["inputs"]),
    })
    dest = out / f"studio-{params['studio']}.json"
    dest.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return dest


def _step_gpu_heavy(recipe: dict[str, Any]) -> bool:
    if recipe.get("action") == "engine":
        return recipe.get("params", {}).get("engine") in creator.CARD_MIB
    return False


def _is_non_text_producer(recipe: dict[str, Any]) -> bool:
    action = recipe.get("action")
    if action in _NON_TEXT_ACTIONS:
        return True
    if action == "engine":
        return str((recipe.get("params") or {}).get("engine") or "") in _NON_TEXT_ENGINES
    return False


def _resolve_single_clause(
    clause: str,
    body: dict[str, Any],
    *,
    inherited_text: str | None = None,
    expected_desk: str | None = None,
    expected_action: str | None = None,
) -> dict[str, Any] | None:
    """Resolve one sub-step prompt against all attached specialist desks (F18, HIVE ops, engines, studio, desk)."""
    from scaffold.coordinator.operation_intent import resolve_request

    clean = clause.strip(" .;,")
    if not clean:
        return None
    if has_forbidden_side_effects(clean):
        raise ActionError("Multi-step plans stay local and cannot include upload, send, delete, install, or shell actions.")

    low = clean.lower()
    explicit_tail = clean.split(":", 1)[1].strip() if ":" in clean else ""
    seed_text = explicit_tail or inherited_text or _PENDING_PREV_SENTINEL

    # Honor explicit desk/action intent from the local LLM when targeting pdf/docx/brief/summary.
    if expected_desk == "studio" and expected_action in ("pdf", "docx"):
        title_m = re.search(r"\b(?:called|titled|named)\s+[\"“]?([A-Za-z0-9 _-]{1,48})[\"”]?", clean, re.I)
        title = title_m[1].strip() if title_m else "Plan Output"
        return {"version": 1, "action": expected_action, "params": {"title": title, "text": seed_text}}

    # Direct F18 Profession Studio match (only when not explicitly routed to studio/desk/operation/engine).
    if expected_desk in (None, "f18"):
        if f18 := recognize_f18_studio(clean):
            return f18

    # Try full deterministic operation / creator engine / creative studio / desk parser.
    try:
        recipe = resolve_request(clean, {k: v for k, v in body.items() if k in ("input_files", "arguments")})
        if recipe is not None:
            return recipe
    except (ActionError, RequestHint):
        pass

    # Check docx/word document BEFORE pdf/report/document so "make a word document" produces docx (L2).
    if re.search(r"\b(?:docx|word\s+doc(?:ument)?)\b", low) and re.search(r"\b(?:create|make|export|save|generate|build)\b", low):
        title_m = re.search(r"\b(?:called|titled|named)\s+[\"“]?([A-Za-z0-9 _-]{1,48})[\"”]?", clean, re.I)
        title = title_m[1].strip() if title_m else "Plan Output"
        return {"version": 1, "action": "docx", "params": {"title": title, "text": seed_text}}
    if re.search(r"\b(?:pdf|report|document)\b", low) and re.search(r"\b(?:create|make|export|save|generate|build)\b", low):
        title_m = re.search(r"\b(?:called|titled|named)\s+[\"“]?([A-Za-z0-9 _-]{1,48})[\"”]?", clean, re.I)
        title = title_m[1].strip() if title_m else "Plan Output"
        return {"version": 1, "action": "pdf", "params": {"title": title, "text": seed_text}}
    if re.search(r"\b(?:brief|briefing|memo)\b", low) and re.search(r"\b(?:prepare|make|create|draft|write|turn)\b", low):
        return {"version": 1, "action": "prepare_brief", "params": {"text": seed_text}}
    if re.search(r"\bsummari[sz]e\b", low):
        return {"version": 1, "action": "summarize_note", "params": {"text": seed_text}}
    return None


def _llm_decompose(
    text: str,
    router: Any,
    *,
    data_class: str = "P0",
) -> tuple[list[dict[str, Any]] | None, int, str | None]:
    """Use the local LLM (with up to PLAN_TRIES self-repair retries) to decompose a compound prompt."""
    inv = specialist_desk_inventory()
    catalog_summary = {
        "desk": inv["desk"],
        "studio": inv["studio"],
        "f18": inv["f18"],
        "engine": inv["engine"],
        "operation": ["HIVE-001 (calc)", "HIVE-002 (units)", "HIVE-010 (qr)", "HIVE-011 (date_diff)", "HIVE-012..HIVE-720"],
    }
    base_prompt = (
        "Break the user request into 2 to 6 sequential local steps using ONLY the allowed desks below.\n"
        "For each step return: desk (desk|studio|f18|operation|engine), action (exact tool/studio/engine name), "
        "prompt (self-contained plain English command for that step, keeping exact user text/numbers), "
        "and uses_previous_output (true if this step consumes the previous step's text output).\n"
        f"DESKS={json.dumps(catalog_summary, separators=(',', ':'))}\n"
        f"REQUEST={json.dumps(text, ensure_ascii=False)}\n"
        "Reply with ONLY a JSON object matching {\"steps\": [...]}."
    )
    refused = ""
    total_calls = 0
    target_model = None
    for _ in range(PLAN_TRIES):
        prompt = base_prompt if not refused else f"{base_prompt}\nPrevious JSON was refused: {refused}\nFix it now."
        routed = router.route(
            prompt,
            payload_class=data_class,
            confidence=1.0,
            response_schema=SEQUENTIAL_PLAN_SCHEMA,
            schema_name="trollie_sequential_plan",
        )
        total_calls += int(routed.get("model_calls", 0))
        target_model = routed.get("target") or target_model
        if routed.get("mode") != "local-model":
            refused = str(routed.get("schema_error") or routed.get("reason") or "local model unavailable")
            if routed.get("reason") != "schema_validation_failed":
                break
            continue
        try:
            parsed = json.loads(routed["result"])
            steps = parsed.get("steps")
            if not isinstance(steps, list) or not 2 <= len(steps) <= MAX_STEPS:
                refused = "steps must contain 2 to 6 items"
                continue
            return steps, total_calls, target_model
        except (ValueError, TypeError) as exc:
            refused = str(exc)[:200]
    return None, total_calls, target_model


def _split_clauses_raw(text: str) -> list[str]:
    """Split a compound request into ordered sub-clauses WITHOUT truncating at MAX_STEPS.

    Handles colons in step 1 AND in later steps (e.g. 'data stats ... then summarize this note: ... Then create a PDF'),
    masking quoted spans first so punctuation/conjunctions inside quotes never split a clause.
    """
    cleaned = re.sub(r"^(?:hey\s+)?(?:trollie|troll os|tee|genie|hive|hexgenie)\b[\s,!.:-]*", "", text.strip(), flags=re.I)
    cleaned = re.sub(r"^plan (?:a )?(?:\d[- ]step )?(?:project|job|workflow)\s*:\s*", "", cleaned, flags=re.I)
    masked, quotes = _mask_quotes(cleaned)
    raw_clauses: list[str] = []
    rest = masked.strip()
    while rest:
        if ":" not in rest:
            raw_clauses.extend(p.strip(" ,;.") for p in _CLAUSE_SPLIT.split(rest) if p and p.strip(" ,;."))
            break
        before_colon, _, after_colon = rest.partition(":")
        pieces = [p.strip(" ,;.") for p in _CLAUSE_SPLIT.split(before_colon) if p and p.strip(" ,;.")]
        if not pieces:
            raw_clauses.append(rest.strip(" ,;."))
            break
        raw_clauses.extend(pieces[:-1])
        colon_head = pieces[-1]
        chain_m = _PAYLOAD_CHAIN_RE.search(after_colon)
        if chain_m is None:
            payload = after_colon.strip(" ,;")
            raw_clauses.append(f"{colon_head}: {payload}" if payload else colon_head)
            break
        payload = after_colon[:chain_m.start()].strip(" ,;")
        raw_clauses.append(f"{colon_head}: {payload}" if payload else colon_head)
        rest = after_colon[chain_m.end():].strip()

    out: list[str] = []
    for raw_c in raw_clauses:
        unmasked = _unmask_quotes(raw_c, quotes)
        unmasked = re.sub(r"^(?:first|second|third|fourth|fifth|finally)\s+", "", unmasked, flags=re.I).strip()
        if len(unmasked) >= 3:
            out.append(unmasked)
    return out


def _split_clauses_deterministic(text: str) -> list[str]:
    """Public clause splitter returning every parsed clause without silently truncating."""
    return _split_clauses_raw(text)


def _extract_shared_note(text: str) -> str | None:
    """Extract supplied note content from the first clause after ':' without cutting at prose 'then'/'next'."""
    clauses = _split_clauses_deterministic(text)
    if not clauses or ":" not in clauses[0]:
        return None
    _, _, tail = clauses[0].partition(":")
    note = tail.strip(" .;")
    return note[:2000] if len(note) >= 8 else None


def _validate_step_chaining(resolved_steps: list[dict[str, Any]]) -> None:
    for idx, step in enumerate(resolved_steps):
        if idx == 0:
            continue
        recipe = step["recipe"]
        if step.get("uses_previous_output") and recipe["action"] in _TEXT_CONSUMING_ACTIONS:
            prev_recipe = resolved_steps[idx - 1]["recipe"]
            if _is_non_text_producer(prev_recipe):
                raise ActionError(
                    "Cannot chain a non-text output directly into a PDF, Word doc, brief, or summary step."
                )
        if recipe.get("params", {}).get("text") == _PENDING_PREV_SENTINEL and not step.get("uses_previous_output"):
            raise ActionError(f"Step {idx + 1} ({recipe['action']}) is missing input text.")


def plan_sequential(
    text: str,
    body: dict[str, Any],
    router: Any | None,
    *,
    data_class: str = "P0",
) -> dict[str, Any] | None:
    """Plan a multi-step sequential job across attached specialist desks using local LLMs.

    Returns a validated `sequential_plan` recipe (ready for T2 approval via `studio_plan`),
    or None if any clause cannot be resolved into a valid local step.
    """
    if has_forbidden_side_effects(text):
        raise ActionError("Multi-step plans stay local and cannot include upload, send, delete, install, or shell actions.")

    clauses = _split_clauses_raw(text)
    if len(clauses) > MAX_STEPS:
        raise ActionError(
            f"Sequential plans support at most {MAX_STEPS} steps at a time (got {len(clauses)}). "
            "Split the request into smaller batches."
        )

    shared_note = _extract_shared_note(text)
    raw_steps: list[dict[str, Any]] | None = None
    model_calls = 0
    planner_model = "deterministic"

    if router is not None:
        raw_steps, model_calls, used_model = _llm_decompose(text, router, data_class=data_class)
        if raw_steps and used_model:
            planner_model = str(used_model)
        if raw_steps and len(raw_steps) > MAX_STEPS:
            raise ActionError(
                f"Sequential plans support at most {MAX_STEPS} steps at a time (got {len(raw_steps)}). "
                "Split the request into smaller batches."
            )

    resolved_steps: list[dict[str, Any]] = []
    if raw_steps:
        for idx, item in enumerate(raw_steps):
            sub_prompt = str(item.get("prompt") or "").strip()
            uses_prev = bool(item.get("uses_previous_output")) and idx > 0
            recipe = _resolve_single_clause(
                sub_prompt,
                body,
                inherited_text=_PENDING_PREV_SENTINEL if uses_prev else shared_note,
                expected_desk=str(item.get("desk") or "") or None,
                expected_action=str(item.get("action") or "") or None,
            )
            if recipe is None:
                resolved_steps = []
                break
            resolved_steps.append({
                "desk": str(item.get("desk") or recipe["action"]),
                "recipe": recipe,
                "uses_previous_output": uses_prev,
                "gpu_heavy": _step_gpu_heavy(recipe),
            })

    # Fallback: deterministic clause decomposition — fail closed (never silently drop an unresolved step).
    if len(resolved_steps) < 2:
        fallback_steps: list[dict[str, Any]] = []
        complete = len(clauses) >= 2
        for idx, clause in enumerate(clauses):
            has_colon_payload = ":" in clause and bool(clause.split(":", 1)[1].strip())
            clause_head = clause.split(":", 1)[0]
            uses_prev = (not has_colon_payload) and idx > 0 and bool(
                re.search(r"\b(?:it|that|this|the (?:summary|brief|result|output|notes?))\b", clause_head, re.I)
                or re.search(r"\b(?:pdf|docx|word\s+doc(?:ument)?|brief)\b", clause_head, re.I)
            )
            recipe = _resolve_single_clause(
                clause,
                body,
                inherited_text=_PENDING_PREV_SENTINEL if uses_prev else shared_note,
            )
            if recipe is None:
                complete = False
                fallback_steps = []
                break
            fallback_steps.append({
                "desk": "f18" if recipe["action"] == "f18_studio" else recipe["action"],
                "recipe": recipe,
                "uses_previous_output": uses_prev,
                "gpu_heavy": _step_gpu_heavy(recipe),
            })
        if complete and len(fallback_steps) >= 2:
            resolved_steps = fallback_steps
            if planner_model == "deterministic" or not raw_steps:
                planner_model = "local-llm+deterministic" if model_calls > 0 else "deterministic"

    if len(resolved_steps) < 2:
        return None

    _validate_step_chaining(resolved_steps)

    return {
        "version": 1,
        "action": "sequential_plan",
        "params": {
            "steps": resolved_steps,
            "planner_model": planner_model,
            "model_calls": model_calls,
            "gpu_heavy_count": sum(1 for s in resolved_steps if s["gpu_heavy"]),
        },
    }


def describe_sequential(params: dict[str, Any]) -> str:
    from scaffold.coordinator.genie_actions import describe

    steps = params.get("steps") or []
    parts = [f"Step {i}: {describe(s['recipe'])}" for i, s in enumerate(steps, start=1)]
    gpu_n = int(params.get("gpu_heavy_count") or 0)
    pacing = f" ({gpu_n} GPU-paced)" if gpu_n else " (local sequential)"
    return f"{len(steps)}-step plan{pacing}: " + " -> ".join(parts)


def step_labels(params: dict[str, Any]) -> list[str]:
    from scaffold.coordinator.genie_actions import describe

    return [f"Step {i}: {describe(s['recipe'])}" for i, s in enumerate(params.get("steps") or [], start=1)]


def _safe_vram() -> dict[str, int] | None:
    try:
        return vram_swap.sample_vram_mib()
    except Exception:  # noqa: BLE001
        return None


def _inject_previous_text(recipe: dict[str, Any], prev_text: str) -> dict[str, Any]:
    """Bind previous step's verified text output into a downstream doc/brief/summary step."""
    action = recipe.get("action")
    params = dict(recipe.get("params") or {})
    if action in ("pdf", "docx", "summarize_note", "prepare_brief"):
        params["text"] = prev_text[:30000]
        return {**recipe, "params": params}
    return recipe


def run_sequential(
    params: dict[str, Any],
    out: Path,
    stop: Callable[[], bool],
    *,
    task_id: str | None = None,
    schedule: list[dict[str, Any]] | None = None,
) -> Path:
    """Execute a validated multi-step specialist-desk plan strictly sequentially (1 -> 2 -> ... -> N)."""
    from scaffold.coordinator.desk_live_feed import assign_recipe_step, build_artifact_preview, get_live_registry
    from scaffold.coordinator.genie_actions import describe, studio_drivers

    steps = params.get("steps") or []
    if not 2 <= len(steps) <= MAX_STEPS:
        raise ActionError("Sequential plan must contain 2 to 6 steps.")

    records: list[dict[str, Any]] = []
    artifacts: list[tuple[str, Path]] = []
    prev_text: str | None = None
    any_gpu = any(bool(s.get("gpu_heavy")) for s in steps)
    live = get_live_registry()

    if any_gpu:
        local_llm_fallback.notify_gpu_lease("requested", engine="sequential_plan", need_mib=10240)
    try:
        for idx, step in enumerate(steps, start=1):
            if stop():
                raise InterruptedError
            recipe = step["recipe"]
            if step.get("uses_previous_output"):
                if prev_text:
                    recipe = _inject_previous_text(recipe, prev_text)
                elif recipe.get("action") in _TEXT_CONSUMING_ACTIONS:
                    raise ActionError(
                        f"Step {idx} ({recipe['action']}) requires text output from Step {idx - 1}, which produced no text."
                    )
            if recipe.get("params", {}).get("text") == _PENDING_PREV_SENTINEL:
                raise ActionError(f"Step {idx} ({recipe['action']}) is missing input text.")

            step_meta = (
                schedule[idx - 1]
                if (schedule and idx <= len(schedule))
                else assign_recipe_step(recipe, step_num=idx)
            )
            step_label = describe(recipe)
            aid = step_meta["archetype_id"]
            if live and task_id:
                start_pct = int(((idx - 1) * 100) / len(steps))
                live.update_step(
                    task_id, idx,
                    status="running",
                    progress_pct=start_pct,
                    status_line=f"Running Step {idx}/{len(steps)}: {step_meta['software']}",
                    log_line=f"Started Step {idx}/{len(steps)} at {step_meta['desk_label']} ({step_meta['pantheon_seat']})",
                )

            v_before = _safe_vram()
            t0 = time.perf_counter()
            step_dir = out / f"step_{idx:02d}"
            step_dir.mkdir(parents=True, exist_ok=True)

            drivers = studio_drivers(recipe, stop)
            action_fn = drivers["studio"][recipe["action"]].fn
            produced = action_fn({}, [], step_dir)
            if stop():
                raise InterruptedError
            if not produced or not produced.is_file():
                raise ActionError(f"Step {idx} did not produce a verified output file.")

            raw = produced.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            ms = round((time.perf_counter() - t0) * 1000, 1)
            v_after = _safe_vram()

            # Extract text output for downstream chaining only if text/JSON; clear otherwise so stale text cannot leak.
            preview = ""
            if produced.suffix.lower() in (".txt", ".md", ".json", ".csv"):
                decoded = raw.decode("utf-8", errors="replace").strip()
                prev_text = decoded or None
                preview = decoded[:240]
            else:
                prev_text = None

            if live and task_id:
                art_preview = build_artifact_preview(produced)
                live.update_step(
                    task_id, idx,
                    status="done",
                    progress_pct=100,
                    status_line=f"Completed Step {idx}/{len(steps)} · {produced.name}",
                    preview=art_preview,
                    log_line=f"Finished Step {idx}: {produced.name} ({len(raw):,} B in {ms} ms)",
                )

            arc_name = f"step_{idx:02d}_{produced.name}"
            artifacts.append((arc_name, produced))
            records.append({
                "step": idx,
                "desk": step.get("desk", recipe["action"]),
                "archetype_id": aid,
                "desk_label": step_meta["desk_label"],
                "pantheon_seat": step_meta["pantheon_seat"],
                "software": step_meta["software"],
                "action": recipe["action"],
                "label": step_label,
                "gpu_heavy": bool(step.get("gpu_heavy")),
                "duration_ms": ms,
                "vram_before_mib": v_before["used_mib"] if v_before else None,
                "vram_after_mib": v_after["used_mib"] if v_after else None,
                "output_name": arc_name,
                "output_bytes": len(raw),
                "output_sha256": sha,
                "preview": preview,
            })
    finally:
        if any_gpu:
            local_llm_fallback.notify_gpu_lease("released", engine="sequential_plan", need_mib=0)

    manifest = {
        "schema": "trollie.sequential_result.v1",
        "planner_model": params.get("planner_model", "local"),
        "model_calls": int(params.get("model_calls") or 0),
        "step_count": len(records),
        "all_completed": len(records) == len(steps),
        "steps": records,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    # Package all step artifacts + manifest into a single verified ZIP so every piece is preserved.
    bundle = out / "sequential-plan-result.zip"
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", manifest_bytes)
        for arc_name, path in artifacts:
            zf.write(path, arcname=arc_name)
    return bundle
