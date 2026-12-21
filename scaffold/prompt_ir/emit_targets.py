"""Stage 6 targets (1) structured prompt (Markdown) and (2) execution bundle (JSON). Target (3) is emit_hive_op.py.

Same gate as the HIVE-OP emitter: lint() first, EmitRefused on any finding. Free text (constraints, guardrails,
descriptions, checks, payloads) is carried verbatim as data. In the prompt every text line sits after a fixed
prefix, so text can never open a heading or a section of its own. The bundle holds payloads with `$step_X.field`
refs unresolved; there is no runner, nothing here executes anything.
"""
from __future__ import annotations

from graphlib import TopologicalSorter
import json

from .emit_hive_op import EmitRefused
from .linter import effective_origin, lint
from .registry import Registry
from .schema import PromptIR, PromptOrigin


def _ordered(ir: PromptIR):
    byid = {s.id: s for s in ir.steps}
    return [byid[i] for i in TopologicalSorter({s.id: s.depends_on for s in ir.steps}).static_order()]


def _gate(ir, reg, origin, guardrails):
    found = lint(ir, reg, origin)
    if found:
        raise EmitRefused(found)
    return effective_origin(ir, origin), list(guardrails)


def _line(prefix: str, text: str) -> str:
    """One list item; continuation lines of multi-line text get a visible prefix too."""
    return prefix + text.replace("\n", "\n      | ")


def emit_prompt(ir: PromptIR, reg: Registry, guardrails: tuple[str, ...] = (),
                origin: PromptOrigin = PromptOrigin.MID_CONVERSATION) -> str:
    org, guards = _gate(ir, reg, origin, guardrails)
    out = ["# Task", "", "## Objective", _line("- ", ir.raw_intent_summary), "", "## Origin", "- " + org.value, "",
           "## Constraints (hard)"]
    out += [_line("- ", c) for c in ir.constraints] or ["- none"]
    out += ["", "## Guardrails (never)"] + ([_line("- ", g) for g in guards] or ["- none"])
    if ir.contradictions_detected:
        out += ["", "## Contradictions noted"] + [_line("- ", c) for c in ir.contradictions_detected]
    out += ["", "## Steps (in order)"]
    for n, s in enumerate(_ordered(ir), 1):
        out.append(_line("%d. [%s] %s: " % (n, s.id, s.type.value), s.description))
        out.append("   - after: " + (", ".join(s.depends_on) or "none"))
        b = s.software_binding
        if b:
            out.append("   - tool: %s.%s (%s) payload %s" % (b.target_system, b.operation, b.side_effect_level.value,
                       json.dumps(b.auto_converted_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).replace("\n", " ")))
        if s.requires_human_approval:
            out.append("   - REQUIRES HUMAN APPROVAL before it runs")
        out += [_line("   - pre-check: ", c) for c in s.pre_checks] + [_line("   - post-check: ", c) for c in s.post_checks]
    return "\n".join(out) + "\n"


def emit_bundle(ir: PromptIR, reg: Registry, guardrails: tuple[str, ...] = (),
                origin: PromptOrigin = PromptOrigin.MID_CONVERSATION) -> dict:
    org, guards = _gate(ir, reg, origin, guardrails)
    steps = []
    for s in _ordered(ir):
        b = s.software_binding
        steps.append({"id": s.id, "type": s.type.value, "description": s.description, "depends_on": list(s.depends_on),
                      "binding": None if b is None else {"target_system": b.target_system, "operation": b.operation,
                                                         "side_effect_level": b.side_effect_level.value,
                                                         "payload": b.auto_converted_payload},
                      "gate": "HUMAN_APPROVAL" if s.requires_human_approval else "NONE",
                      "pre_checks": list(s.pre_checks), "post_checks": list(s.post_checks)})
    return {"bundle_version": "1.0", "origin": org.value, "intent": ir.raw_intent_summary,
            "constraints": list(ir.constraints), "guardrails": guards,
            "contradictions": list(ir.contradictions_detected), "steps": steps}


def bundle_json(b: dict) -> str:
    return json.dumps(b, sort_keys=True, indent=1, ensure_ascii=False)
