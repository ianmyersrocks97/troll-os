"""HIVE-621..625: questions about a work queue, answered from ids, dependencies and minutes.

Input is {"graph": <object or attached JSON file>}. The object holds "jobs"
[{id, depends, minutes}] or the "nodes" [{node_id, depends_on}] of an
exec_graph/graph.py execution graph. Stdlib graphlib, the same engine graph.py
orders with. Nothing is scheduled or changed.
"""
from __future__ import annotations

from graphlib import CycleError, TopologicalSorter
import json
import math

from .core import Blocked, Tool
from .productivity_base import load, report, require, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
MAX_JOBS = 2000


def _graph(d, root):
    """{id: [prerequisite ids]} and {id: minutes or None}."""
    require(type(d) is dict and "graph" in d, "Give a work queue: a list of jobs and what each one waits for.")
    g = load(root, d["graph"]) if isinstance(d["graph"], str) else d["graph"]
    require(type(g) is dict, "The work queue must be an object with a jobs list.")
    rows, key, deps = ((g["nodes"], "node_id", "depends_on") if "nodes" in g
                       else (g.get("jobs"), "id", "depends"))
    require(type(rows) is list and 0 < len(rows) <= MAX_JOBS, f"List 1 to {MAX_JOBS} jobs.")
    needs, minutes = {}, {}
    for row in rows:
        require(type(row) is dict and type(row.get(deps, [])) is list, "Each job needs an id and a list of prerequisites.")
        name = text(row.get(key), 128)
        require(name not in needs, "Two jobs share one id.")
        needs[name] = list(dict.fromkeys(text(x, 128) for x in row.get(deps, [])))
        value = row.get("minutes")
        require(value is None or type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1e6,
                "Minutes must be a number from 0 to one million.")
        minutes[name] = value
    require(all(x in needs for row in needs.values() for x in row), "A job waits for an id that is not in the queue.")
    return needs, minutes


def _cycle(needs):
    try:
        tuple(TopologicalSorter(needs).static_order())
    except CycleError as exc:
        return exc.args[1]  # each entry is a prerequisite of the next; first == last
    return None


def _acyclic(needs):
    if chain := _cycle(needs):
        raise Blocked("These jobs wait on each other in a circle: " + " → ".join(chain[:12]) + ". Fix that first.")
    return tuple(TopologicalSorter(needs).static_order())


def _out(root, name, data):
    return {"files": [report(root, name, data)]}


def _dependents(needs):
    after = {name: [] for name in needs}
    for name, row in needs.items():
        for before in row:
            after[before].append(name)
    return after


def _cycle_run(d, root):
    needs, _ = _graph(d, root)
    chain = _cycle(needs)
    # Jobs that could start now: no prerequisites, so no circle can hold them.
    return _out(root, "work-cycle", {
        "cycle": chain and [{"first": a, "then": b} for a, b in zip(chain, chain[1:])],
        "can_start_now": sorted(n for n, row in needs.items() if not row)})


def _batches_run(d, root):
    needs, _ = _graph(d, root)
    _acyclic(needs)
    sorter, batches = TopologicalSorter(needs), []
    sorter.prepare()
    while sorter.is_active():
        ready = sorted(sorter.get_ready())
        batches.append(ready)
        sorter.done(*ready)
    return _out(root, "work-batches", {"batches": batches, "note": "Hardware capacity is not checked."})


def _path_run(d, root):
    needs, minutes = _graph(d, root)
    missing = sorted(n for n, v in minutes.items() if v is None)
    if missing:
        raise Blocked("Measured minutes are missing for: " + ", ".join(missing[:8]) + ". No duration is guessed.")
    finish, via = {}, {}
    for name in _acyclic(needs):
        via[name] = max(needs[name], key=finish.__getitem__, default=None)
        finish[name] = minutes[name] + (finish[via[name]] if via[name] is not None else 0)
    name, chain = max(finish, key=finish.__getitem__), []
    total = finish[name]
    while name is not None:
        chain.append(name)
        name = via[name]
    return _out(root, "work-critical-path",
                {"chain": chain[::-1], "earliest_finish_minutes": total, "assumes": "unlimited workers"})


def _impact_run(d, root):
    needs, _ = _graph(d, root)
    changed = d.get("changed")
    require(type(changed) is list and changed and all(x in needs for x in changed),
            "Name what changes, using ids from the queue.")
    after, seen, queue = _dependents(needs), {}, [(x, x) for x in changed]
    for name, source in queue:
        for child in after[name]:
            if child not in seen and child not in changed:
                seen[child] = name
                queue.append((child, source))
    return _out(root, "work-impact", {"changed": sorted(set(changed)),
                                      "affected": [{"job": n, "because_of": seen[n]} for n in sorted(seen)]})


def _simplify_run(d, root):
    needs, _ = _graph(d, root)
    above = {}
    for name in _acyclic(needs):
        above[name] = set().union(*({x} | above[x] for x in needs[name]))
    # ponytail: full ancestor sets, O(n²) memory. Fine at 2000 jobs.
    shown, hidden = [], []
    for name, row in needs.items():
        for before in row:
            (hidden if any(before in above[other] for other in row if other != before) else shown).append(
                [before, name])
    return _out(root, "work-map", {"shown": shown, "hidden": hidden, "original_unchanged": True})


# --- independent checks: their own reading of the queue and their own graph walks ---
def _again(d, root):
    g = d["graph"]
    if isinstance(g, str):
        g = json.loads((root / g).read_text(encoding="utf-8-sig"))
    if "nodes" in g:
        return {r["node_id"]: set(r.get("depends_on", [])) for r in g["nodes"]}, {}
    return {r["id"]: set(r.get("depends", [])) for r in g["jobs"]}, {r["id"]: r.get("minutes") for r in g["jobs"]}


def _read(result, root):
    return json.loads((root / result["files"][0]).read_text(encoding="utf-8"))


def _reach(needs):
    """Everything each job waits for, directly or not, by repeated widening."""
    up = {n: set(row) for n, row in needs.items()}
    grew = True
    while grew:
        grew = False
        for name in up:
            wider = up[name].union(*(up[x] for x in up[name]))
            if wider != up[name]:
                up[name], grew = wider, True
    return up


def _cycle_check(d, result, root):
    needs, _ = _again(d, root)
    out = _read(result, root)
    looped = any(n in row for n, row in _reach(needs).items())
    edges = out["cycle"]
    closed = bool(edges) and all(e["first"] in needs[e["then"]] for e in edges) \
        and all(a["then"] == b["first"] for a, b in zip(edges, edges[1:] + edges[:1]))
    return (closed if looped else edges is None) and out["can_start_now"] == sorted(n for n in needs if not needs[n])


def _batches_check(d, result, root):
    needs, _ = _again(d, root)
    done, batches = set(), _read(result, root)["batches"]
    for batch in batches:
        # exactly the jobs whose prerequisites have all cleared, none held back
        if set(batch) != {n for n in needs if n not in done and needs[n] <= done} or len(batch) != len(set(batch)):
            return False
        done |= set(batch)
    return done == set(needs)


def _path_check(d, result, root):
    needs, minutes = _again(d, root)
    out = _read(result, root)
    best = dict(minutes)
    for _ in needs:
        for name, row in needs.items():
            best[name] = minutes[name] + max((best[x] for x in row), default=0)
    chain = out["chain"]
    return (math.isclose(out["earliest_finish_minutes"], max(best.values()))
            and math.isclose(sum(minutes[n] for n in chain), max(best.values()))
            and not needs[chain[0]] and all(a in needs[b] for a, b in zip(chain, chain[1:])))


def _impact_check(d, result, root):
    needs, _ = _again(d, root)
    out, up = _read(result, root), _reach(needs)
    changed = set(d["changed"])
    expected = {n for n in needs if up[n] & changed} - changed
    return ({r["job"] for r in out["affected"]} == expected
            and all(r["because_of"] in needs[r["job"]] for r in out["affected"]))


def _simplify_check(d, result, root):
    needs, _ = _again(d, root)
    out = _read(result, root)
    shown, hidden = {tuple(e) for e in out["shown"]}, {tuple(e) for e in out["hidden"]}
    if shown & hidden or shown | hidden != {(x, n) for n, row in needs.items() for x in row}:
        return False
    view = {n: {a for a, b in shown if b == n} for n in needs}
    up = _reach(view)
    return up == _reach(needs) and all(not any(a in up[x] for x in view[b] if x != a) for a, b in shown)


# --- examples ---
def _jobs(*rows):
    return {"jobs": [{"id": i, "depends": list(dep), "minutes": m} for i, dep, m in rows]}


def _cycle_example(root):
    return {"graph": _jobs(("A", "C", 1), ("B", "A", 1), ("C", "B", 1), ("D", "", 1))}


def _batches_example(root):
    return {"graph": _jobs(("A", "", 1), ("B", "", 1), ("C", ["A", "B"], 1))}


def _path_example(root):
    return {"graph": _jobs(("A", "", 4), ("B", "", 7), ("C", ["A", "B"], 2))}


def _impact_example(root):
    return {"graph": _jobs(("parser", "", 1), ("reports", ["parser"], 1), ("search", ["parser"], 1),
                           ("renderer", "", 1)), "changed": ["parser"]}


def _simplify_example(root):
    return {"graph": _jobs(("A", "", 1), ("B", "A", 1), ("C", ["A", "B"], 1))}


_BOUND = f"Reads at most {MAX_JOBS} jobs you supply. It does not read HIVE's live queue, schedule or change anything."

TOOLS = [
    Tool(621, _cycle_run, _cycle_example, _cycle_check, scope="bounded",
         limits=_BOUND + " It names one circle at a time.", aliases=("explain the work queue circle",)),
    Tool(622, _batches_run, _batches_example, _batches_check, scope="bounded",
         limits=_BOUND + " Batches ignore CPU, GPU and memory capacity.", aliases=("parallel work batches",)),
    Tool(623, _path_run, _path_example, _path_check, scope="bounded",
         limits=_BOUND + " Uses your measured minutes and assumes unlimited workers.",
         aliases=("critical path of my work queue",)),
    Tool(624, _impact_run, _impact_example, _impact_check, scope="bounded",
         limits=_BOUND + " Sees only the dependencies listed, not imports inside code.",
         aliases=("preview downstream impact",)),
    Tool(625, _simplify_run, _simplify_example, _simplify_check, scope="bounded",
         limits=_BOUND + " Hides arrows in the view only.", aliases=("simplify the work map",)),
]
