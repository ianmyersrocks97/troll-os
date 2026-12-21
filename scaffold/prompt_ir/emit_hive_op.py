"""Stage 6, third target: Prompt-IR -> HIVE-OP/1.0 envelope (m:"ec" only). Deterministic, zero model calls.

Refuses unless lint() is clean (which includes missing_slots). Free text (constraints, guardrails,
descriptions, checks, payloads) is carried VERBATIM in d[] as data; p[] lines hold only fixed words and
«n» refs. The result is checked by scaffold/hive_op/validate.py before it is returned.

Opcode use follows the owner spec table: RQ hard invariant, NO red line, SP sub-task, IN/ED/RM by
side-effect level. Assumptions the spec does not settle are listed in docs/prompt-ir/BUILD_PLAN.md.
"""
from __future__ import annotations

from graphlib import TopologicalSorter
import importlib.util
import json
from pathlib import Path

from .linter import Finding, effective_origin, lint
from .registry import Registry
from .schema import PromptIR, PromptOrigin, SideEffectLevel

TEXT_KIND = "node"  # verbatim free text is data, not a diagnostic: 'err' would read as an error to consumers
_VALIDATE = Path(__file__).resolve().parents[1] / "hive_op" / "validate.py"
_LEVEL_OP = {SideEffectLevel.READ_ONLY: "IN", SideEffectLevel.MUTATING: "ED", SideEffectLevel.DESTRUCTIVE: "RM"}


class EmitRefused(Exception):
    def __init__(self, findings: list[Finding]):
        super().__init__("; ".join("%s %s" % (x.code, x.step or "-") for x in findings))
        self.findings = findings


def _validator():
    spec = importlib.util.spec_from_file_location("hive_op_validate", _VALIDATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def emit(ir: PromptIR, reg: Registry, guardrails: tuple[str, ...] = (), f: str = "U", t: str = "C2",
         origin: PromptOrigin = PromptOrigin.MID_CONVERSATION) -> dict:
    """origin is the trusted routing origin; default = strict (mid-conversation)."""
    found = lint(ir, reg, origin)
    if found:
        raise EmitRefused(found)
    d: list[dict] = []
    p: list[str] = []

    def put(kind: str, value: str) -> int:
        d.append({"k": kind, "v": value})
        return len(d) - 1

    for c in ir.constraints:
        p.append("RQ «%d»" % put(TEXT_KIND, c))
    for g in guardrails:
        p.append("NO «%d»" % put(TEXT_KIND, g))
    put("node", "origin | %s" % effective_origin(ir, origin).value)
    graph = {s.id: s.depends_on for s in ir.steps}  # tuples keep tie order stable
    byid = {s.id: s for s in ir.steps}
    for sid in TopologicalSorter(graph).static_order():
        s = byid[sid]
        refs = [put("node", " | ".join([s.id, s.type.value, "after:" + (",".join(s.depends_on) or "-"), s.description]))]
        b = s.software_binding
        if b:
            payload = json.dumps(b.auto_converted_payload, sort_keys=True, separators=(",", ":"))
            refs.append(put("node", " | ".join([s.id, "binding", "%s.%s" % (b.target_system, b.operation),
                                                 b.side_effect_level.value, payload])))
        p.append("%s %s" % ("SP" if not b else _LEVEL_OP[b.side_effect_level], " ".join("«%d»" % r for r in refs)))
        if s.requires_human_approval:
            p.append("RQ human approval «%d»" % refs[0])
        for chk in s.pre_checks + s.post_checks:
            p.append("RQ «%d»" % put(TEXT_KIND, "%s | %s" % (s.id, chk)))
    env = {"f": f, "t": t, "op": "SP", "m": "ec", "s": "ok", "g": " ".join(ir.raw_intent_summary.split()), "p": p, "d": d}
    res = _validator().validate_text(to_json(env))
    if not res["ok"] or res["errors"] or res["warnings"]:  # a bug in this emitter, never a user error
        raise AssertionError("emitter produced an invalid envelope: %r" % res)
    return env


def to_json(env: dict) -> str:
    """ASCII-escaped JSON, so raw « » inside d[].v become \\u00ab / \\u00bb as the validator requires."""
    return json.dumps(env, ensure_ascii=True)
