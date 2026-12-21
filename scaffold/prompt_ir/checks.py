"""Stage 4 Check Synthesizer. Deterministic, zero model calls. Derives pre/post checks and approval defaults
from the registry entry (not from the IR's own claim). It can only ADD: approvals are never cleared, existing
checks are kept in order, and a second run changes nothing.
"""
from __future__ import annotations

from .linter import REF, _strings, default_approvals, effective_level
from .registry import Registry
from .schema import PromptIR, SideEffectLevel, Step

_POST = {
    SideEffectLevel.READ_ONLY: "no side effects: the tool is READ_ONLY",
    SideEffectLevel.MUTATING: "read the changed object back and confirm the change took effect",
    SideEffectLevel.DESTRUCTIVE: "confirm the target is gone and record a receipt",
}


def _checks(s: Step, reg: Registry) -> tuple[tuple[str, ...], tuple[str, ...]]:
    b = s.software_binding
    if b is None:
        return (), ()
    tool = reg.get(b.operation)
    lv = effective_level(b, tool)
    pre = ["payload validates against the input schema of %s" % b.operation]
    for text in _strings(b.auto_converted_payload):
        pre += ["%s finished and returned field '%s'" % (ref, f) for ref, f in REF.findall(text)]
    if lv is not SideEffectLevel.READ_ONLY:
        pre.append("human approval recorded before this step runs")
    if lv is SideEffectLevel.DESTRUCTIVE:
        pre.append("target is one explicit id (no wildcard) and a way back is stated")
    return tuple(pre), (_POST[lv],)


def synthesize_checks(ir: PromptIR, reg: Registry) -> PromptIR:
    """Run default_approvals() (every non-READ_ONLY step), then also require approval for a software step whose
    tool is unknown or declares no level (fail-closed), then append the derived checks."""
    ir = default_approvals(ir, reg)
    steps = []
    for s in ir.steps:
        b = s.software_binding
        tool = reg.get(b.operation) if b else None
        unsure = bool(b) and (tool is None or tool.side_effect_level is None)
        pre, post = _checks(s, reg)
        steps.append(s.model_copy(update={
            "requires_human_approval": s.requires_human_approval or unsure,
            "pre_checks": s.pre_checks + tuple(c for c in pre if c not in s.pre_checks),
            "post_checks": s.post_checks + tuple(c for c in post if c not in s.post_checks)}))
    return ir.model_copy(update={"steps": tuple(steps)})
