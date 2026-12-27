"""Plain English for local study, simulation, evidence review and shared tools.

Planning binds only scalar choices and selected basenames. The approved job
reads its private copies. No command here starts an agent or changes a group.
"""
from __future__ import annotations

from datetime import date, datetime
import re

from .knowledge_language_data import selection
from .office_language import _Q, _Request, _Unrecognized, _bounded, _check, _match

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"

_ID = r"[a-z0-9][a-z0-9_.-]{0,63}"
_NUM = r"-?(?:\d{1,9}(?:\.\d{1,9})?|\.\d{1,9})"
_STAMP = r"\d{4}-\d\d-\d\dt\d\d:\d\d:\d\dz"

# Exact, declarative data operations. A second JSON file is always an
# independently selected reference, never a path supplied by the first one.
_DATA = {
    424: "Build a knowledge graph from this JSON|Check the relationships in this graph file",
    426: "Record the text workflow in this JSON|Trace this local text workflow",
    431: "Train a small classifier from these labeled rows|Test a classifier on this JSON",
    432: "Fit a low rank linear adapter from this JSON|Fit an adapter to these training rows",
    433: "Calibrate these model predictions|Calibrate a specialist from this JSON",
    435: "Check these claims against their sources|Check factual grounding in this JSON",
    436: "Compare routing policies from this JSON|Compare these recorded routing decisions",
    437: "Find a reusable workflow from these transfer cases and history|Check workflow reuse with these cases and traces",
    438: "Compare these text transforms on the selected holdout|Evaluate this change against the held out cases",
    439: "Compare the specialist answers in this JSON|Check these specialist votes",
    443: "Estimate the uniform moment from this JSON|Run a Monte Carlo simulation from this JSON",
    444: "Model exponential decay from this JSON|Solve this decay equation",
    445: "Simulate the pendulum in this JSON|Model this pendulum",
    446: "Model the axial bar in this JSON|Simulate this bar under axial load",
    447: "Simulate channel flow from this JSON|Model this channel flow",
    448: "Simulate the RC circuit in this JSON|Plot this RC response",
    449: "Lay out a test board from this JSON|Check the spacing in this test board layout",
    450: "Find the dominant frequency in these samples|Analyze the spectrum in this JSON",
    453: "Total the archive inventory counts in this JSON|Summarize these aggregate archive counts",
    454: "Model this temperature grid|Simulate heat diffusion from this JSON",
    456: "Check these measurements against the limits|Check the tolerances in this JSON",
    457: "Build a test matrix from these requirements|Make a test matrix from this JSON",
    458: "Compare these design alternatives|Rank the designs in this JSON",
    459: "Repeat the experiment in this JSON|Check this simulation for reproducibility",
    460: "Simulate this coupled thermal model|Model resistor heating from this JSON",
    563: "Split this dataset by group|Partition these practice cases",
    564: "Select a benchmark from these tasks|Choose benchmarks from this JSON",
    565: "Compare these equal budget trials with the answer key|Compare these matched runs with the answer key",
    566: "Score this response with its rubric|Evaluate the answer in this JSON",
    567: "Test this prompt change with the answer key|Compare these prompts against the answer key",
    568: "Test this workflow change with the answer key|Compare these procedures against the answer key",
    569: "Rank the recorded workflows against the answer key|Evaluate these workflow candidates with the answer key",
    570: "Attribute the gain in these trials with the answer key|Measure this factor against the answer key",
    571: "Compare these ensembles with the answer key|Evaluate the group answers with the reference file",
    572: "Check this small model skill on the selected holdout|Test the proposed skill with the holdout file",
    574: "Measure skill retention in this JSON|Compare these retention windows",
    577: "Calibrate these routing confidence scores|Check routing uncertainty in this JSON",
    578: "Compare these HIVE and outside runs with the answer key|Score these recorded agent runs against the answer key",
    579: "Compare these language trials with the answer key|Evaluate these multilingual runs with the answer key",
    590: "Build accessible controls from this JSON|Make an accessible controls page for these panels",
    591: "Preview this theme pack|Stage a preview of the selected theme",
    593: "Quarantine this community skill for review|Inspect this skill in quarantine",
    595: "Compare the older and newer skills with these tests|Check these two skill revisions against the test file",
    598: "Audit the author claim on this skill|Check this community tool's attribution",
}
_LOOKUP = {phrase.casefold(): n for n, variants in _DATA.items() for phrase in variants.split("|")}


def _time(literal):
    value = literal.upper()
    datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


def _caps():
    return {"id": "uppercase", "params": {"strip": True, "case": "upper", "collapse_ws": True}}


def _selected(r):
    w = r.words
    names = r.names
    if n := _LOOKUP.get(w.casefold()):
        return selection(n, names)
    if m := _match(rf"search (?:this|my) memory export for ({_Q}) as of (\d{{4}}-\d\d-\d\d),? "
                   r"i have permission to read every selected entry", w):
        return selection(423, names, query=r.value(m[1], 100), as_of=date.fromisoformat(m[2]).isoformat(),
                         selected_approved=True, limit=10)
    if m := _match(r"resume this text workflow from the selected checkpoint for (\d{1,2}) steps?", w):
        return selection(427, names, step_budget=_bounded(m[1], 1, 24))
    if _match(r"generate (?:uppercase|upper case) training examples from these seeds", w):
        return selection(434, names, recipe=_caps())
    if m := _match(rf"run one local workflow step allowing ({_ID}(?:, ?{_ID}){{0,23}})", w):
        approved = re.split(r", ?", m[1])
        _check(len(approved) == len(set(approved)))
        return selection(440, names, allowed=approved)
    if m := _match(rf"measure (?:the )?star in this png with background (\d{{1,3}}),? "
                   rf"center ({_NUM}) by ({_NUM}) degrees and ({_NUM}) degrees per pixel", w):
        return 455, {"source": r.one("this PNG", ".png"), "background_level": _bounded(m[1], 0, 254),
                     "ra0": float(m[2]), "dec0": float(m[3]), "degrees_per_pixel": float(m[4])}
    if m := _match(rf"make a test fixture from this trace with reference ({_Q}),? i approve this nonprivate trace", w):
        return selection(561, names, reference=r.value(m[1], 240), approved_nonprivate=True)
    if _match(r"make uppercase practice tasks from this json,? i approve this nonprivate practice set", w):
        return selection(562, names, recipe=_caps(), approved_nonprivate=True)
    if m := _match(r"consolidate up to (\d{1,2}) successful traces,? i approve this nonprivate history", w):
        return selection(573, names, limit=_bounded(m[1], 1, 20), approved_nonprivate=True)
    if _match(r"check this local candidate for rejection against the gate", w):
        return selection(575, names, scope="local_draft")
    if _match(r"rehearse rollback of this candidate against the gate,? i approve this local draft", w):
        return selection(576, names, scope="local_draft", transition="test_rollback", draft_approved=True)
    if _match(r"estimate (?:the )?adapter memory (?:from this json|for these layers)", w):
        return selection(580, names, scope="estimate_only")
    if m := _match(rf"show (?:the )?timeline for task ({_ID}) in scope ({_ID}) from this (?:json|record)", w):
        return selection(581, names, run_id=m[1], scope=m[2])
    if m := _match(rf"compare (?:the )?usage for task ({_ID}) at rate ({_ID}) of (\d{{1,9}}) microcents per unit "
                   r"with an estimate of (\d{1,9}) to (\d{1,9}) units", w):
        _check(int(m[4]) <= int(m[5]))
        return selection(582, names, task=m[1], rate_id=m[2], microcents_per_unit=int(m[3]),
                         minimum_units=int(m[4]), maximum_units=int(m[5]))
    if m := _match(rf"(resume|pause) (?:the )?workflow copy ({_ID}) for owner ({_ID}),? i approve this local copy", w):
        return selection(583, names, scope="job_copy", approved=True, run_id=m[2], owner=m[3], transition=m[1].lower())
    if m := _match(rf"explain routing decision ({_ID}) from this (?:json|record|file)", w):
        return selection(584, names, decision_id=m[1])
    if m := _match(rf"format ({_Q}(?:, ?{_Q}){{0,9}}) using (?:the )?selected preferences for ({_ID})", w):
        return selection(587, names, scope=m[2], lines=[r.value(item, 600) for item in re.split(", ?", m[1])])
    if m := _match(rf"export a copy of (?:the )?selected preferences for ({_ID})", w):
        return selection(588, names, scope=m[1], action="export")
    if m := _match(rf"create an encrypted project named ({_ID}) from these notes with the selected key,? "
                   r"i approve this local archive", w):
        _check(len(names) >= 2 and names[-1].lower().endswith(".key") and
               all(name.lower().endswith((".txt", ".md")) for name in names[:-1]))
        return 589, {"approved": True, "privacy": "encrypted", "project": m[1], "files": names[:-1], "key_file": names[-1]}
    if m := _match(rf"package this skill and its tests for local review with notice ({_Q}),? "
                   r"i have redistribution rights", w):
        return selection(594, names, redistribution_authorized=True, license_notice=r.value(m[1], 512))
    if m := _match(rf"catch me up on ({_ID}) activity from ({_STAMP}) to ({_STAMP})", w):
        return selection(596, names, scope=m[1], last_seen=_time(m[2]), as_of=_time(m[3]))
    if m := _match(rf"check progression eligibility for ({_ID}) from these receipts", w):
        return selection(597, names, actor=m[1])
    if _match(r"rehearse adding and revoking this skill with the selected tests,? i approve an empty draft", w):
        return selection(600, names, previous={}, approved_draft=True)


def _spoken(r):
    w = r.words
    if m := _match(rf"graph ({_Q}) as (?:an? )?({_ID}) that ({_ID}) ({_Q}) as (?:an? )?({_ID}) "
                   rf"in ({_ID}) revision (\d{{1,6}})", w):
        origin = {"store": m[6], "revision": _bounded(m[7], 1, 999999)}
        return 424, {**origin, "nodes": [
            {**origin, "id": "a", "type": m[2], "label": r.value(m[1], 120)},
            {**origin, "id": "b", "type": m[5], "label": r.value(m[4], 120)}],
            "edges": [{**origin, "subject": "a", "relation": m[3], "object": "b"}],
            "schema": [{"subject": m[2], "relation": m[3], "object": m[5]}]}
    if m := _match(rf"record a trim and uppercase workflow for ({_Q})", w):
        return 426, {"input": r.value(m[1], 1800), "plan": [
            {"id": "trim", "needs": [], "recipe": {"id": "trim", "params": {"strip": True}}},
            {"id": "upper", "needs": ["trim"], "recipe": {"id": "upper", "params": {"case": "upper"}}}]}
    if m := _match(rf"test the positive quote ({_Q}) and negative quote ({_Q}) against ({_Q})", w):
        return 435, {"sources": [{"id": "text", "body": r.value(m[3], 2500)}],
                     "claims": [{"id": label, "source": "text", "quote": r.value(m[pos], 600), "supported": expected}
                                for label, pos, expected in (("positive", 1, True), ("negative", 2, False))]}
    if m := _match(rf"estimate (?:the )?(mean|second moment) from ({_NUM}) to ({_NUM}) "
                   r"with (\d{3,5}) uniform samples and seed (\d{1,9})", w):
        return 443, {"low": float(m[2]), "high": float(m[3]), "moment": 1 if m[1].casefold() == "mean" else 2,
                     "count": _bounded(m[4], 100, 50000), "seed": int(m[5])}
    if m := _match(rf"(?:model|simulate) exponential decay from ({_NUM}) at rate ({_NUM}) "
                   rf"for ({_NUM}) seconds in (\d{{1,3}}) steps", w):
        return 444, {"initial": float(m[1]), "rate": float(m[2]), "duration": float(m[3]), "steps": _bounded(m[4], 4, 500)}
    if m := _match(rf"simulate (?:a )?pendulum at ({_NUM}) degrees with ({_NUM}) kg and length ({_NUM}) m "
                   rf"for ({_NUM}) seconds in (\d{{1,5}}) steps", w):
        return 445, {"angle_degrees": float(m[1]), "mass_kg": float(m[2]), "length_m": float(m[3]),
                     "seconds": float(m[4]), "steps": int(m[5])}
    if m := _match(rf"(?:model|simulate) (?:an? )?rc circuit with ({_NUM}) ohms,? ({_NUM}) microfarads and ({_NUM}) volts", w):
        return 448, {"ohms": float(m[1]), "microfarads": float(m[2]), "volts": float(m[3])}
    if m := _match(rf"check ({_ID}) of ({_NUM}) ([a-z]{{1,12}}) against ({_NUM}) to ({_NUM}) \3", w):
        _check(float(m[4]) <= float(m[5]))
        return 456, {"measurements": [{"id": m[1], "value": float(m[2]), "unit": m[3]}],
                     "criteria": [{"id": m[1], "min": float(m[4]), "max": float(m[5]), "unit": m[3]}]}
    if m := _match(rf"make a (low|medium|high) risk test matrix for ({_ID}) from ({_NUM}) to ({_NUM}) "
                   rf"([a-z]{{1,12}}) with a margin of ({_NUM}) \5", w):
        _check(float(m[3]) < float(m[4]) and float(m[6]) > 0)
        return 457, {"requirements": [{"id": m[2], "unit": m[5], "low": float(m[3]), "high": float(m[4]),
                                        "risk": m[1].lower(), "delta": float(m[6])}]}
    if m := _match(rf"score the answer ({_Q}) against ({_Q}) for an exact match", w):
        return 566, {"candidate": "response", "output": r.value(m[1], 3000),
                     "rubric": [{"id": "match", "type": "exact", "weight": 1, "reference": r.value(m[2], 3000)}]}
    if m := _match(rf"draft a (short|normal|detailed) response preference for ({_ID}) at ({_STAMP})", w):
        return 586, {"scope": m[2], "action": "set", "source": "explicit", "field": "brevity",
                     "value": m[1].lower(), "at": _time(m[3])}
    if m := _match(r"estimate rank (\d{1,3}) adapter storage for (\d{1,7}) inputs and (\d{1,7}) outputs "
                   r"at (\d) bytes per parameter with a (\d{1,12}) byte limit", w):
        inputs, outputs = (_bounded(m[pos], 1, 1_000_000) for pos in (2, 3))
        return 580, {"scope": "estimate_only", "rank": _bounded(m[1], 1, min(inputs, outputs, 256)),
                     "bytes_per_parameter": _bounded(m[4], 1, 8), "adapter_byte_budget": _bounded(m[5], 1, 10**12),
                     "layers": [{"id": "layer", "inputs": inputs, "outputs": outputs}]}
    if m := _match(rf"build accessible controls showing history ({_Q}) and usage ({_Q})", w):
        return 590, {"controls": [{"id": "history", "content": r.value(m[1], 800)},
                                  {"id": "usage", "content": r.value(m[2], 800)}]}
    if m := _match(rf"draft a (neutral|friendly|formal) (maker?|plan(?:ner)?|research(?:er)?|do) persona (?:named|called) ({_Q})", w):
        label = r.value(m[3], 40)
        _check(_match("[a-z][a-z -]{0,39}", label))
        role = m[2].lower()
        role = {"maker": "make", "planner": "plan", "researcher": "research"}.get(role, role)
        return 592, {"role": role, "name": label, "tone": m[1].lower()}
    if m := _match(r"estimate local compute cost for (\d{1,6}) runs at (\d{1,5}) seconds each "
                   r"and (\d{1,9}) microcents per second", w):
        return 599, {"scope": "compute_only", "runs": _bounded(m[1], 1, 100000),
                     "measured_seconds": _bounded(m[2], 1, 86400), "microcents_per_second": int(m[3])}


def parse(text: str, names: list[str]) -> tuple[int, dict] | None:
    """Choose one bounded local job. Never infer a permission or a file."""
    try:
        request = _Request(text, names)
        return _selected(request) if names else _spoken(request)
    except (_Unrecognized, ValueError):
        return None
