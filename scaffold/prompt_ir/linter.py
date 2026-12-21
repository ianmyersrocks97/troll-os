"""Stage 5 static linter. Zero model calls. lint() returns findings; an empty list means executable.

Also holds the one deterministic part of Stage 4: default_approvals().
jsonschema 4.26.0 is hash-pinned in pins.yaml, so it is used instead of a hand-rolled checker.
"""
from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
import re
from typing import Any, Iterator, NamedTuple

from jsonschema import Draft202012Validator

from .registry import Registry
from .schema import SEVERITY, PromptIR, PromptOrigin, SideEffectLevel, StepType

REF = re.compile(r"\$(step_[A-Za-z0-9_]+)\.(\w+)")
FULL_REF = re.compile(r"\$step_[A-Za-z0-9_]+\.\w+")


class Finding(NamedTuple):
    code: str
    step: str | None
    msg: str


def _strings(x: Any) -> Iterator[str]:
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _strings(v)


def effective_level(binding, tool) -> SideEffectLevel:
    """The stricter of what the IR claims and what the registry declares. The IR cannot downgrade a tool."""
    lv = [binding.side_effect_level] + ([tool.side_effect_level] if tool and tool.side_effect_level else [])
    return max(lv, key=SEVERITY.get)


def effective_origin(ir: PromptIR, trusted: PromptOrigin | None = None) -> PromptOrigin:
    """Fail closed. STANDALONE only when the trusted routing origin says STANDALONE; a missing trusted origin
    is MID_CONVERSATION; the IR's own origin can only tighten, never relax."""
    if trusted is None or PromptOrigin.MID_CONVERSATION in (trusted, ir.origin):
        return PromptOrigin.MID_CONVERSATION
    return PromptOrigin.STANDALONE


def lint(ir: PromptIR, reg: Registry, trusted_origin: PromptOrigin | None = None) -> list[Finding]:
    origin = effective_origin(ir, trusted_origin)
    f: list[Finding] = []
    byid = {}
    for s in ir.steps:
        if s.id in byid:
            f.append(Finding("DUPLICATE_ID", s.id, "step id used twice"))
        byid[s.id] = s
    graph = {}
    for s in ir.steps:
        for d in s.depends_on:
            if d not in byid:
                f.append(Finding("UNKNOWN_DEP", s.id, "depends_on %s does not exist" % d))
        graph[s.id] = [d for d in s.depends_on if d in byid]
    acyclic = True
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as e:
        acyclic = False
        f.append(Finding("CYCLE", None, "cycle in depends_on: %s" % " -> ".join(map(str, e.args[1]))))

    def ancestors(i: str, seen: set[str]) -> set[str]:
        for d in graph[i]:
            if d not in seen:
                seen.add(d)
                ancestors(d, seen)
        return seen

    for s in ir.steps:
        b = s.software_binding
        if s.type is StepType.SOFTWARE_ACTION and b is None:
            f.append(Finding("BINDING_MISSING", s.id, "SOFTWARE_ACTION step has no software_binding"))
        if s.type is not StepType.SOFTWARE_ACTION and b is not None:
            f.append(Finding("BINDING_UNEXPECTED", s.id, "only SOFTWARE_ACTION steps may carry a binding"))
        if b is None:
            continue
        tool = reg.get(b.operation)
        if tool is None:
            f.append(Finding("UNKNOWN_TOOL", s.id, "no tool %r in the registry" % b.operation))
        else:
            if tool.side_effect_level is None:
                f.append(Finding("NO_SIDE_EFFECT_LEVEL", s.id, "tool %r declares no side-effect level" % tool.name))
            elif tool.side_effect_level is not b.side_effect_level:
                f.append(Finding("LEVEL_MISMATCH", s.id, "binding says %s, registry says %s"
                                 % (b.side_effect_level.value, tool.side_effect_level.value)))
            if tool.target_system != b.target_system:
                f.append(Finding("TARGET_MISMATCH", s.id, "binding target %r, registry target %r"
                                 % (b.target_system, tool.target_system)))
            for e in sorted(Draft202012Validator(tool.input_schema).iter_errors(b.auto_converted_payload),
                            key=lambda e: list(map(str, e.absolute_path))):
                if isinstance(e.instance, str) and FULL_REF.fullmatch(e.instance):
                    continue  # ponytail: a $step_X.field value is typed only after it resolves at run time
                f.append(Finding("SCHEMA_MISMATCH", s.id, "payload%s: %s" % (
                    "".join("[%r]" % p for p in e.absolute_path), e.message)))
        for text in _strings(b.auto_converted_payload):
            for ref, _field in REF.findall(text):
                if ref not in byid:
                    f.append(Finding("UNKNOWN_REF", s.id, "$%s does not exist" % ref))
                elif acyclic and ref not in ancestors(s.id, set()):
                    f.append(Finding("NOT_UPSTREAM", s.id, "$%s is not an upstream step of %s" % (ref, s.id)))
        # ponytail: the .field part is not checked; tools declare no output schema yet.
        if effective_level(b, tool) is not SideEffectLevel.READ_ONLY and not s.requires_human_approval:
            if origin is PromptOrigin.MID_CONVERSATION:
                f.append(Finding("MID_CONVERSATION_APPROVAL_REQUIRED", s.id,
                                 "DIRECT_PROMPT arrived mid-conversation: a mutating step must require approval"))
            else:
                f.append(Finding("APPROVAL_REQUIRED", s.id, "MUTATING/DESTRUCTIVE step needs requires_human_approval"))
    for m in ir.missing_slots:
        f.append(Finding("MISSING_SLOT", m.required_by_step, "%s: %s" % (m.slot_name, m.clarifying_question)))
    return f


def default_approvals(ir: PromptIR, reg: Registry) -> PromptIR:
    """Stage 4 default: every non-READ_ONLY software step gets requires_human_approval=True."""
    steps = tuple(
        s.model_copy(update={"requires_human_approval": True})
        if s.software_binding and effective_level(s.software_binding, reg.get(s.software_binding.operation)) is not SideEffectLevel.READ_ONLY
        else s
        for s in ir.steps)
    return ir.model_copy(update={"steps": steps})
