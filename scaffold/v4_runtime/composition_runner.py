"""V4 composition runner (Spec v4 §5.4; DEC-08, DEC-17, DEC-18).

Charter §12 annotations:
- 3A/3B: pure standard library, no network; executors are supplied by the caller.
- 5A (Inspectable triggers): every result lists each member's marker so a reader can see how the final
  marker was reached.
- DEC-08: locked authority positions (policy, admission, firewall, ...) accept rules members only.
- DEC-17: evidence markers. VER comes only from an exact deterministic check that reported verified=True
  with no dream-origin input; a vote never earns VER; any DRM input keeps DRM on the output (T53).
- DEC-18: composition nests at most MAX_NESTING_DEPTH levels; the whole spec is validated before any
  executor runs.

Spec shape: {"topology": T, "position": str?, "input": any, "input_markers": [M]?,
             "members": [{"id": str, "kind": "rules"|..., "executor": key?, "spec": {...}?}]}
An executor is `fn(input) -> value | {"output", "markers"?, "verified"?}`. NESTED members carry a sub-`spec`.
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Any, Callable

HANDSFREE_LEVEL = "H0"  # no voice path; composition is pure logic
DATA_CLASS_MAX = "P1"   # inputs may be local-path bearing; nothing leaves the machine

VALID_TOPOLOGIES = ("RULES", "SOLO", "PANEL", "CHORUS", "RELAY", "NESTED")
LOCKED_AUTHORITY_POSITIONS = frozenset({"policy", "admission", "firewall", "membrane", "store_auth", "stop", "egress"})
VALID_MARKERS = frozenset({"OBS", "VER", "HYP", "DRM", "REF"})
MAX_NESTING_DEPTH = 2

Executor = Callable[[Any], Any]


def combine_markers(inputs: list[str], *, mode: str, verified: bool = False) -> dict[str, Any]:
    """DEC-17 combine rules. mode: 'exact' (one deterministic check), 'vote' (panel/chorus), 'merge' (relay/nested)."""
    bad = [m for m in inputs if m not in VALID_MARKERS]
    if bad or mode not in ("exact", "vote", "merge"):
        raise ValueError(f"invalid_marker_or_mode: {bad or mode}")
    seen = sorted(set(inputs))
    vote_flag = mode == "vote"
    if "DRM" in inputs:  # dream origin survives every combine and blocks VER (T53)
        marker, markers = "DRM", sorted(set(seen) - {"VER"})
    elif mode == "exact":
        marker = "VER" if verified else ("HYP" if "HYP" in inputs else "OBS")
        markers = [marker]
    elif mode == "vote":
        marker = "HYP" if ("HYP" in inputs or "VER" in inputs) else "OBS"  # VER inputs are capped, never kept
        markers = [marker]
    else:
        marker = "VER" if inputs and all(m == "VER" for m in inputs) else ("HYP" if "HYP" in inputs else "OBS")
        markers = [marker]
    return {"marker": marker, "markers": markers, "vote_never_earns_ver": vote_flag}


def _depth(spec: dict, level: int = 0) -> int:
    if level > MAX_NESTING_DEPTH:
        raise ValueError(f"nesting_depth_exceeded: max {MAX_NESTING_DEPTH}")
    deepest = level
    members = spec.get("members") if isinstance(spec, dict) else None
    if not isinstance(members, list):
        return deepest
    for m in members:
        if isinstance(m, dict) and isinstance(m.get("spec"), dict):
            deepest = max(deepest, _depth(m["spec"], level + 1))
    return deepest


def _validate(spec: dict, executors: dict[str, Executor], inherited: str | None = None) -> None:
    if not isinstance(spec, dict):
        raise ValueError("spec_must_be_dict")
    topo = spec.get("topology")
    if topo not in VALID_TOPOLOGIES:
        raise ValueError(f"invalid_topology: {topo!r}")
    members = spec.get("members")
    if not isinstance(members, list) or not members:
        raise ValueError("members_required")
    for m in spec.get("input_markers") or []:
        if m not in VALID_MARKERS:
            raise ValueError(f"invalid_marker: {m!r}")
    if inherited in LOCKED_AUTHORITY_POSITIONS:
        if "position" in spec and spec["position"] != inherited:
            raise PermissionError(
                f"cannot_downgrade_locked_position: inherited={inherited} got={spec['position']!r}"
            )
    position = spec.get("position", inherited)
    locked = (position in LOCKED_AUTHORITY_POSITIONS) or (inherited in LOCKED_AUTHORITY_POSITIONS)
    if topo == "SOLO" and len(members) != 1:
        raise ValueError("solo_needs_exactly_one_member")
    for m in members:
        if not isinstance(m, dict) or not isinstance(m.get("id"), str):
            raise ValueError("member_needs_id")
        nested = isinstance(m.get("spec"), dict)
        if nested and topo != "NESTED":
            raise ValueError(f"spec_only_allowed_in_nested: {m['id']}")
        if topo == "NESTED" and not nested:
            raise ValueError(f"nested_member_needs_spec: {m['id']}")
        if nested:
            _validate(m["spec"], executors, position)
            continue
        kind = m.get("kind", "model")
        if (locked or topo == "RULES") and kind != "rules":
            if locked:
                raise PermissionError(f"locked_position_requires_rules_member: {position}/{m['id']} kind={kind}")
            raise ValueError(f"rules_topology_requires_rules_member: {m['id']}")
        if m.get("executor", m["id"]) not in executors:
            raise ValueError(f"executor_missing: {m.get('executor', m['id'])}")


def _member_result(m: dict, raw: Any) -> dict[str, Any]:
    structured = isinstance(raw, dict) and any(k in raw for k in ("output", "markers", "marker", "verified"))
    output = raw.get("output") if structured else raw
    given = list(raw.get("markers") or []) if structured else []
    if structured and raw.get("marker"):
        given.append(raw["marker"])
    bad = [g for g in given if g not in VALID_MARKERS]
    if bad:
        raise ValueError(f"invalid_marker: {bad[0]!r}")
    kind = m.get("kind", "model")
    verified = bool(structured and raw.get("verified"))
    if "DRM" in given:
        marker = "DRM"
    elif kind == "rules" and verified and "HYP" not in given:
        marker = "VER"
    elif "VER" in given or "HYP" in given:
        marker = "HYP"  # only a verified rules member keeps VER
    elif "REF" in given and "OBS" not in given:
        marker = "REF"
    else:
        marker = "OBS"
    return {"id": m["id"], "kind": kind, "output": output, "marker": marker, "verified": verified and kind == "rules"}


def _key(v: Any) -> str:
    return json.dumps(v, sort_keys=True, default=repr)


def _run(spec: dict, executors: dict[str, Executor], level: int, inherited: str | None) -> dict[str, Any]:
    topo = spec["topology"]
    position = spec.get("position", inherited)
    payload = spec.get("input")
    in_markers = list(spec.get("input_markers") or [])
    members = spec["members"]
    results: list[dict[str, Any]] = []
    children: list[dict[str, Any]] = []
    extra: dict[str, Any] = {}

    def call(m: dict, value: Any) -> dict[str, Any]:
        return _member_result(m, executors[m.get("executor", m["id"])](m.get("input", value)))

    if topo == "NESTED":
        for m in members:
            child = _run({**m["spec"], "input": m["spec"].get("input", payload)}, executors, level + 1, position)
            children.append(child)
            results.append({"id": m["id"], "kind": "nested", "output": child["output"], "marker": child["marker"], "verified": False})
        output: Any = [r["output"] for r in results]
    elif topo == "RELAY":
        value = payload
        for m in members:
            r = call(m, value)
            results.append(r)
            value = r["output"]
        output = value
    else:  # RULES / SOLO / PANEL / CHORUS: every member sees the same input
        results = [call(m, payload) for m in members]
        output = results[-1]["output"]

    markers_in = in_markers + [r["marker"] for r in results]
    if topo in ("RULES", "SOLO"):
        ver = all(r["verified"] for r in results)
        combined = combine_markers(markers_in, mode="exact", verified=ver) if topo == "RULES" else combine_markers(markers_in, mode="merge")
    elif topo in ("PANEL", "CHORUS"):
        votes = Counter(_key(r["output"]) for r in results)
        top_key, top_n = votes.most_common(1)[0]
        majority = top_n * 2 > len(results)
        combined = combine_markers(markers_in, mode="vote")
        if not majority and combined["marker"] != "DRM":
            combined = {**combined, "marker": "OBS", "markers": ["OBS"]}
        winner = next(r["output"] for r in results if _key(r["output"]) == top_key)
        extra = {"majority": majority, "votes": top_n}
        output = winner if topo == "PANEL" else [r["output"] for r in results]
        if topo == "CHORUS":
            extra["consensus"] = winner if majority else None
    else:
        combined = combine_markers(markers_in, mode="merge")
    out = {"topology": topo, "position": position, "depth": level, "output": output, "marker": combined["marker"],
           "markers": combined["markers"], "vote_never_earns_ver": combined["vote_never_earns_ver"],
           "members": results, **extra}
    if children:
        out["children"] = children
    return out


def run_composition(spec: dict, executors: dict[str, Executor]) -> dict[str, Any]:
    """Validate the whole spec (topology, depth, locked positions, executors), then run it."""
    _depth(spec if isinstance(spec, dict) else {})
    _validate(spec, executors)
    return _run(spec, executors, 0, None)
