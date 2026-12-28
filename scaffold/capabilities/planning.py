"""HIVE-676..680: small planning problems solved by SciPy on this device's CPU.

Every solve has a time limit and reports whether the answer is proven best or
only the best found. Inputs are supplied settings or one selected JSON file.
"""
from __future__ import annotations

from itertools import combinations, permutations

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linear_sum_assignment, milp

from .core import Blocked, Tool
from .productivity_base import entries, integer, key, load, records, report, require, source

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
TIME_LIMIT_S = 10
NUMBER_LIMIT = 1_000_000


def given(root, data):
    """Settings, plus the selected JSON file named by "source". Typed settings win."""
    if "source" not in data:
        return data
    source(root, data["source"], (".json",))
    loaded = load(root, data["source"])
    require(type(loaded) is dict and loaded, "The selected file needs a JSON object with the named inputs.")
    return {**loaded, **{k: v for k, v in data.items() if k != "source"}}


def amount(value, low=0, high=NUMBER_LIMIT):
    require(type(value) in (int, float) and low <= value <= high, f"Expected a number from {low} to {high}.")
    return value


def _solve(cost, constraints, upper=1, integers=True):
    result = milp(np.asarray(cost, float), constraints=constraints, integrality=1 if integers is True else integers,
                  bounds=Bounds(0, upper), options={"time_limit": TIME_LIMIT_S, "mip_rel_gap": 0})
    if result.x is None:
        if result.status == 2:
            raise Blocked("No plan satisfies every limit that was given.")
        raise Blocked("The solver found no plan within its time limit. Give it a smaller problem.")
    return result.x, "optimal" if result.status == 0 else "best found within the time limit"


# 676 ----------------------------------------------------------------------
def _passages(d):
    rows = records(d["passages"], "id tokens score", 200, unique="id")
    cap = integer(d["token_cap"], 1, 20_000)
    for row in rows:
        integer(row["tokens"], 1, NUMBER_LIMIT)
        amount(row["score"])
    return rows, cap


def select_passages(data, root):
    rows, cap = _passages(given(root, data))
    x, status = _solve([-r["score"] for r in rows], LinearConstraint([[r["tokens"] for r in rows]], 0, cap))
    chosen = [r for r, take in zip(rows, x) if take > 0.5]
    return {"files": [report(root, "passages", {
        "chosen": [r["id"] for r in chosen], "tokens": sum(r["tokens"] for r in chosen), "token_cap": cap,
        "score": sum(r["score"] for r in chosen), "status": status, "time_limit_s": TIME_LIMIT_S})]}


def _check_passages(data, result, root):
    d, out = given(root, data), load(root, "passages.json")
    by_id = {r["id"]: r for r in d["passages"]}
    best = [0] * (d["token_cap"] + 1)  # its own dynamic programme, no solver
    for r in by_id.values():
        for c in range(d["token_cap"], r["tokens"] - 1, -1):
            best[c] = max(best[c], best[c - r["tokens"]] + r["score"])
    chosen = [by_id[i] for i in out["chosen"]]
    total = sum(r["score"] for r in chosen)
    return (len(set(out["chosen"])) == len(chosen) and sum(r["tokens"] for r in chosen) <= d["token_cap"]
            and abs(total - out["score"]) < 1e-6
            and (out["status"] != "optimal" or abs(total - best[d["token_cap"]]) < 1e-6))


# 677 ----------------------------------------------------------------------
def _fleet(d):
    jobs = records(d["jobs"], "id needs", 8, unique="id")
    workers = records(d["workers"], "id has cost", 8, unique="id")
    for job in jobs:
        entries(job["needs"], 16, empty=True)
    for worker in workers:
        entries(worker["has"], 64, empty=True)
        require(type(worker["cost"]) is dict, "Each worker needs measured costs by job id.")
        for value in worker["cost"].values():
            amount(value)
    return jobs, workers


def _eligible(job, worker):
    return set(job["needs"]) <= set(worker["has"]) and job["id"] in worker["cost"]


def assign_devices(data, root):
    jobs, workers = _fleet(given(root, data))
    # A missed job costs more than any full set of real assignments, so most jobs win first.
    miss = 1 + 8 * NUMBER_LIMIT
    table = np.array([[w["cost"][j["id"]] if _eligible(j, w) else miss * 2 for w in workers]
                      + [miss] * len(jobs) for j in jobs], float)
    rows, columns = linear_sum_assignment(table)
    plan = {jobs[r]["id"]: workers[c]["id"] for r, c in zip(rows, columns) if c < len(workers)}
    waiting = {j["id"]: ("no worker has the required runtime and a measured cost"
                         if not any(_eligible(j, w) for w in workers) else "every eligible worker has another job")
               for j in jobs if j["id"] not in plan}
    cost = {w["id"]: w["cost"] for w in workers}
    return {"files": [report(root, "assignment", {
        "assigned": plan, "waiting": waiting, "status": "optimal",
        "total_cost": sum(cost[w][j] for j, w in plan.items())})]}


def _check_assignment(data, result, root):
    d, out = given(root, data), load(root, "assignment.json")
    jobs, workers = d["jobs"], d["workers"]
    best = (0, 0)
    slots = list(workers) + [None] * len(jobs)
    for choice in permutations(range(len(slots)), len(jobs)):  # every possible round
        pairs = [(j, slots[c]) for j, c in zip(jobs, choice) if slots[c]]
        if all(_eligible(j, w) for j, w in pairs):
            best = min(best, (-len(pairs), sum(w["cost"][j["id"]] for j, w in pairs)))
    by_job, by_worker = {j["id"]: j for j in jobs}, {w["id"]: w for w in workers}
    plan = out["assigned"]
    return (len(set(plan.values())) == len(plan)
            and all(_eligible(by_job[j], by_worker[w]) for j, w in plan.items())
            and set(plan) | set(out["waiting"]) == set(by_job)
            and -len(plan) == best[0] and abs(out["total_cost"] - best[1]) < 1e-6)


# 678 ----------------------------------------------------------------------
def _pipeline(d):
    jobs = records(d["jobs"], "id stages", 8, unique="id")
    ops = []
    for job in jobs:
        for step, stage in enumerate(records(job["stages"], "resource seconds", 4)):
            ops.append((key(job["id"]), step, key(stage["resource"]), integer(stage["seconds"], 1, 86_400)))
    return ops


def reserve_pipeline(data, root):
    ops = _pipeline(given(root, data))
    pairs = [(a, b) for a, b in combinations(range(len(ops)), 2)
             if ops[a][2] == ops[b][2] and ops[a][0] != ops[b][0]]
    horizon = sum(op[3] for op in ops)
    size, end = len(ops) + len(pairs) + 1, len(ops) + len(pairs)  # starts, order flags, finish time
    rows, low = [], []

    def at_least(terms, bound):
        row = np.zeros(size)
        for index, value in terms:
            row[index] = value
        rows.append(row)
        low.append(bound)

    for i, (job, step, _, seconds) in enumerate(ops):
        at_least([(end, 1), (i, -1)], seconds)
        if step:
            at_least([(i, 1), (i - 1, -1)], ops[i - 1][3])
    for flag, (a, b) in enumerate(pairs, len(ops)):
        at_least([(b, 1), (a, -1), (flag, -horizon)], ops[a][3] - horizon)  # flag 1: a before b
        at_least([(a, 1), (b, -1), (flag, horizon)], ops[b][3])
    cost = np.zeros(size)
    cost[end] = 1
    upper = np.array([horizon] * len(ops) + [1] * len(pairs) + [horizon])
    whole = np.array([0] * len(ops) + [1] * len(pairs) + [0])
    x, status = _solve(cost, LinearConstraint(np.array(rows), low, np.inf), upper, whole)
    # Rebuild exact whole-second slots in the solver's order, so no rounding can double-book.
    free, ready, slots = {}, {}, []
    for i in sorted(range(len(ops)), key=lambda i: (round(x[i], 3), ops[i][1])):
        job, step, resource, seconds = ops[i]
        start = max(free.get(resource, 0), ready.get(job, 0))
        free[resource] = ready[job] = start + seconds
        slots.append({"job": job, "stage": step, "resource": resource, "start": start, "finish": start + seconds})
    return {"files": [report(root, "reservations", {
        "slots": sorted(slots, key=lambda s: (s["start"], s["job"])),
        "finish": max(s["finish"] for s in slots), "one_at_a_time": horizon,
        "status": status, "time_limit_s": TIME_LIMIT_S})]}


def _check_pipeline(data, result, root):
    d, out = given(root, data), load(root, "reservations.json")
    wanted = {(j["id"], n): (s["resource"], s["seconds"]) for j in d["jobs"] for n, s in enumerate(j["stages"])}
    got = {(s["job"], s["stage"]): s for s in out["slots"]}
    if set(got) != set(wanted) or len(got) != len(out["slots"]):
        return False
    for which, (resource, seconds) in wanted.items():
        slot = got[which]
        if slot["resource"] != resource or slot["finish"] - slot["start"] != seconds or slot["start"] < 0:
            return False
        if which[1] and slot["start"] < got[which[0], which[1] - 1]["finish"]:
            return False
    for a, b in combinations(got.values(), 2):
        if a["resource"] == b["resource"] and a["start"] < b["finish"] and b["start"] < a["finish"]:
            return False
    floor = max(max(sum(s for r, s in wanted.values() if r == name) for name, _ in wanted.values()),
                max(sum(s["seconds"] for s in j["stages"]) for j in d["jobs"]))
    return floor <= out["finish"] == max(s["finish"] for s in got.values()) <= out["one_at_a_time"]


# 679 ----------------------------------------------------------------------
def _files(d):
    rows = records(d["items"], "id size", 24, unique="id")
    capacity = amount(d["capacity"], 1e-9)
    for row in rows:
        amount(row["size"], 1e-9)
    return rows, capacity


def pack_drives(data, root):
    rows, capacity = _files(given(root, data))
    oversize = [r["id"] for r in rows if r["size"] > capacity]
    fits = sorted((r for r in rows if r["size"] <= capacity), key=lambda r: -r["size"])
    drives = []  # first-fit, then ask the solver whether fewer drives can do it
    for row in fits:
        home = next((d for d in drives if sum(r["size"] for r in d) + row["size"] <= capacity), None)
        drives.append([row]) if home is None else home.append(row)
    status = "optimal"
    if len(drives) > 1:
        n, m = len(fits), len(drives)
        matrix, low, high = [], [], []
        for i in range(n):  # each file on exactly one drive
            row = np.zeros(n * m + m)
            row[i * m:(i + 1) * m] = 1
            matrix.append(row), low.append(1), high.append(1)
        for j in range(m):  # a used drive holds at most its capacity
            row = np.zeros(n * m + m)
            row[j:n * m:m] = [r["size"] for r in fits]
            row[n * m + j] = -capacity
            matrix.append(row), low.append(-np.inf), high.append(0)
        for j in range(m - 1):  # use drives in order, which removes mirrored plans
            row = np.zeros(n * m + m)
            row[n * m + j], row[n * m + j + 1] = 1, -1
            matrix.append(row), low.append(0), high.append(1)
        x, status = _solve([0] * (n * m) + [1] * m, LinearConstraint(np.array(matrix), low, high))
        packed = [[fits[i] for i in range(n) if x[i * m + j] > 0.5] for j in range(m)]
        drives = [d for d in packed if d]
    return {"files": [report(root, "drives", {
        "drives": [[r["id"] for r in d] for d in drives], "count": len(drives), "capacity": capacity,
        "oversize": oversize, "status": status, "time_limit_s": TIME_LIMIT_S})]}


def _fewest(sizes, capacity):
    best = len(sizes)

    def place(i, loads):
        nonlocal best
        if len(loads) >= best:
            return
        if i == len(sizes):
            best = len(loads)
            return
        for j in sorted({load: j for j, load in enumerate(loads)}.values()):
            if loads[j] + sizes[i] <= capacity:
                place(i + 1, loads[:j] + [loads[j] + sizes[i]] + loads[j + 1:])
        place(i + 1, loads + [sizes[i]])

    place(0, [])
    return best


def _check_drives(data, result, root):
    d, out = given(root, data), load(root, "drives.json")
    size, capacity = {r["id"]: r["size"] for r in d["items"]}, d["capacity"]
    placed = [i for drive in out["drives"] for i in drive]
    big = {i for i, s in size.items() if s > capacity}
    fits = sorted((s for s in size.values() if s <= capacity), reverse=True)
    if (set(out["oversize"]) != big or sorted(placed) != sorted(set(size) - big) or out["count"] != len(out["drives"])
            or any(sum(size[i] for i in drive) > capacity + 1e-9 for drive in out["drives"])):
        return False
    # An exhaustive second search is only affordable for small sets.
    return len(fits) > 12 or out["status"] != "optimal" or out["count"] == (_fewest(fits, capacity) if fits else 0)


# 680 ----------------------------------------------------------------------
def _errands(d):
    stops = records(d["stops"], "id visit_minutes required penalty", 8, unique="id")
    allowance = amount(d["allowance_minutes"], 0, 100_000)
    travel = d["travel_minutes"]
    n = len(stops) + 1  # place 0 is where the trip starts and ends
    require(type(travel) is list and len(travel) == n and all(type(r) is list and len(r) == n for r in travel),
            "Give travel minutes as a square table: the start first, then each stop in order.")
    for row in travel:
        for value in row:
            amount(value, 0, 100_000)
    for stop in stops:
        require(type(stop["required"]) is bool)
        amount(stop["visit_minutes"], 0, 100_000)
        integer(stop["penalty"], 0, 10_000)
    return stops, travel, allowance


def choose_stops(data, root):
    stops, travel, allowance = _errands(given(root, data))
    n = len(stops) + 1
    arcs = [(i, j) for i in range(n) for j in range(n) if i != j]
    size = len(arcs) + n - 1 + n - 1  # arcs, visited flags, visit order
    seen, order = len(arcs) - 1, len(arcs) + n - 2  # add the place number (1..n-1)
    matrix, low, high = [], [], []

    def limit(terms, lower, upper):
        row = np.zeros(size)
        for index, value in terms:
            row[index] += value
        matrix.append(row), low.append(lower), high.append(upper)

    for place in range(n):
        for end in (0, 1):  # leave once and arrive once, exactly when visited
            used = [(a, 1) for a, arc in enumerate(arcs) if arc[end] == place]
            if place:
                limit(used + [(seen + place, -1)], 0, 0)
            else:
                limit(used, 0, 1)
    for a, (i, j) in enumerate(arcs):
        if i and j:
            limit([(order + i, 1), (order + j, -1), (a, n)], -np.inf, n - 1)
    for i in range(1, n):  # any trip at all must pass through the start
        limit([(seen + i, 1)] + [(a, -1) for a, arc in enumerate(arcs) if arc[0] == 0], -np.inf, 0)
    cost_of_time = [travel[i][j] + (stops[j - 1]["visit_minutes"] if j else 0) for i, j in arcs]
    limit(list(enumerate(cost_of_time)), 0, allowance)
    for i, stop in enumerate(stops, 1):
        if stop["required"]:
            limit([(seen + i, 1)], 1, 1)
    # Deferred penalties decide first; total minutes only breaks ties.
    weight = 1 / (1 + allowance)
    cost = [t * weight for t in cost_of_time] + [-s["penalty"] for s in stops] + [0] * (n - 1)
    upper = np.array([1] * (len(arcs) + n - 1) + [n - 1] * (n - 1))
    x, status = _solve(cost, LinearConstraint(np.array(matrix), low, high), upper)
    after = {i: j for a, (i, j) in enumerate(arcs) if x[a] > 0.5}
    route, place = [], after.get(0, 0)
    while place and len(route) < n:
        route.append(place)
        place = after[place]
    names = [stops[i - 1]["id"] for i in route]
    minutes = sum(travel[i][j] for i, j in zip([0] + route, route + [0]) if i != j)
    return {"files": [report(root, "errands", {
        "route": names, "deferred": [s["id"] for s in stops if s["id"] not in names],
        "minutes": minutes + sum(stops[i - 1]["visit_minutes"] for i in route),
        "allowance_minutes": allowance, "status": status, "time_limit_s": TIME_LIMIT_S})]}


def _check_errands(data, result, root):
    d, out = given(root, data), load(root, "errands.json")
    stops, travel = d["stops"], d["travel_minutes"]
    index = {s["id"]: n for n, s in enumerate(stops, 1)}

    def minutes(route):
        if not route:
            return 0
        return (sum(travel[a][b] for a, b in zip((0,) + route, route + (0,)))
                + sum(stops[i - 1]["visit_minutes"] for i in route))

    best = None
    for count in range(len(stops) + 1):
        for route in permutations(index.values(), count):  # every possible trip
            if (minutes(route) <= d["allowance_minutes"]
                    and all(index[s["id"]] in route for s in stops if s["required"])):
                missed = sum(s["penalty"] for s in stops if index[s["id"]] not in route)
                best = missed if best is None else min(best, missed)
    route = tuple(index[i] for i in out["route"])
    return (len(set(route)) == len(route) and set(out["route"]) | set(out["deferred"]) == set(index)
            and all(s["id"] in out["route"] for s in stops if s["required"])
            and abs(minutes(route) - out["minutes"]) < 1e-6 and out["minutes"] <= d["allowance_minutes"] + 1e-6
            and (out["status"] != "optimal"
                 or sum(s["penalty"] for s in stops if s["id"] in out["deferred"]) == best))


# ----------------------------------------------------------------------
def _sample(name, body):
    return lambda root: {"source": report(root, name, body)}


TOOLS = (
    Tool(676, select_passages, _sample("passages-in", {"token_cap": 10, "passages": [
        {"id": "long", "tokens": 9, "score": 10}, {"id": "a", "tokens": 5, "score": 6},
        {"id": "b", "tokens": 5, "score": 6}]}), _check_passages,
         scope="bounded", limits="At most 200 passages and a 20,000 token cap. Scores are yours; meaning is not judged.",
         aliases=("pick passages under a token cap", "select evidence under a token limit")),
    Tool(677, assign_devices, _sample("fleet-in", {
        "jobs": [{"id": "transcribe", "needs": ["whisper"]}],
        "workers": [{"id": "phone", "has": [], "cost": {"transcribe": 1}},
                    {"id": "desk", "has": ["whisper"], "cost": {"transcribe": 9}}]}), _check_assignment,
         scope="bounded", limits="One round of at most 8 jobs and 8 workers. Plans only; nothing is started.",
         aliases=("assign jobs to devices", "which device runs which job")),
    Tool(678, reserve_pipeline, _sample("pipeline-in", {"jobs": [
        {"id": name, "stages": [{"resource": "cpu", "seconds": 5}, {"resource": "gpu", "seconds": 5}]}
        for name in ("first", "second")]}), _check_pipeline,
         scope="bounded", limits="At most 8 jobs of 4 stages, whole seconds. Plans only; nothing is reserved or run.",
         aliases=("schedule pipeline stages", "plan cpu gpu and disk slots")),
    Tool(679, pack_drives, _sample("files-in", {"capacity": 10, "items": [
        {"id": name, "size": size} for name, size in (("a", 6), ("b", 6), ("c", 4), ("d", 4))]}), _check_drives,
         scope="bounded", limits="At most 24 files and equal drive sizes in one unit. No files are copied.",
         aliases=("pack files onto drives", "how many drives do these files need")),
    Tool(680, choose_stops, _sample("errands-in", {
        "allowance_minutes": 25, "travel_minutes": [[0, 10, 10], [10, 0, 10], [10, 10, 0]],
        "stops": [{"id": "post", "visit_minutes": 2, "required": False, "penalty": 1},
                  {"id": "pharmacy", "visit_minutes": 2, "required": False, "penalty": 9}]}), _check_errands,
         scope="bounded", limits="At most 8 stops and your own travel table. No maps, traffic or locations.",
         aliases=("plan my errands", "choose optional stops")),
)
