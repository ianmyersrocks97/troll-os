"""HIVE-681..685: what happened across runs, read with pandas.

History comes from a supplied JSON file, or from this device's flight recorder
("history": "recorder"), which holds only ids, numbers and fixed result words.
Too little history is said plainly and never filled in.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime

import pandas as pd

from scaffold.learning import flight_recorder

from .core import Blocked, Tool
from .planning import amount, given
from .productivity_base import entries, integer, key, load, records, report, require

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
# ponytail: newest rows only; page through the store if 30 days ever outgrows this.
RECORDER_ROWS = 5000
FAILED = ("error", "check_failed", "blocked", "refused")


def _connect():
    where = flight_recorder.root()
    if where is None:
        raise Blocked("Recording is switched off, so there is no run history to read.")
    path = where / "hive.sqlite3"
    if not path.is_file():
        raise Blocked("Too little history: the flight recorder has not recorded any runs yet.")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def recorder_rows(tools="*"):
    """The newest recorder rows, oldest first. `tools` is a glob such as "job:*"."""
    flight_recorder.flush()
    try:
        db = _connect()
        try:
            db.row_factory = sqlite3.Row
            rows = [dict(r) for r in db.execute("SELECT * FROM flight WHERE tool GLOB ? ORDER BY at DESC LIMIT ?",
                                                 (tools, RECORDER_ROWS))]
        finally:
            db.close()
    except sqlite3.Error:
        raise Blocked("Too little history: the flight recorder could not be read.") from None
    if not rows:
        raise Blocked("Too little history: the flight recorder has not recorded any runs yet.")
    return rows[::-1]


def _inputs(data, root):
    d = given(root, data)
    if "history" not in d:
        return d, None
    require(d["history"] == "recorder", 'Use "history": "recorder", or supply the records.')
    return d, recorder_rows()


def _finish(root, name, body, rows):
    if rows is not None:  # keep exactly the rows used, so the result can be checked later
        body = {**body, "recorder_rows": rows}
    return {"files": [report(root, name, body)]}


def _output(data, root, name):
    """The report, the settings, and recorder rows confirmed against the database."""
    d, out = given(root, data), load(root, name + ".json")
    rows = None
    if "history" in d:
        rows = out["recorder_rows"]
        db = _connect()
        try:
            for r in rows:
                found = db.execute("SELECT tool, result, run, at FROM flight WHERE id=?", (r["id"],)).fetchone()
                if found != (r["tool"], r["result"], r["run"], r["at"]):
                    raise ValueError("A reported recorder row is not in the database.")
        finally:
            db.close()
    return d, out, rows


def _seconds(value):
    """Epoch seconds, or an ISO time that names its time zone."""
    if type(value) in (int, float):
        return float(amount(value, 0, 1e11))
    require(type(value) is str, "Give times as seconds or as 2026-12-27T10:04:00+00:00.")
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(moment.tzinfo is not None, "Every time needs a time zone.")
    return moment.timestamp()


# 681 ----------------------------------------------------------------------
def snapshot_at_failure(data, root):
    d, rows = _inputs(data, root)
    fresh = amount(d.get("freshness_seconds", 300), 0, 86_400)
    if rows is None:
        failures = records(d["failures"], "id device at", 2000)
    else:
        failures = [{"id": r["id"], "device": "this-device", "at": r["at"], "tool": r["tool"]}
                    for r in rows if r["result"] in FAILED]
    if not failures:
        raise Blocked("Too little history: there are no failures to match.")
    if "samples" not in d:
        raise Blocked("The flight recorder keeps no hardware samples. Supply samples with a device and a time.")
    samples = records(d["samples"], "device at", 5000)
    left = pd.DataFrame([{"row": n, "device": key(f["device"]), "t": _seconds(f["at"])}
                         for n, f in enumerate(failures)]).sort_values("t", kind="stable")
    right = pd.DataFrame([{"sample": n, "device": key(s["device"]), "t": _seconds(s["at"]), "seen": _seconds(s["at"])}
                          for n, s in enumerate(samples)]).sort_values("t", kind="stable")
    joined = pd.merge_asof(left, right, on="t", by="device", direction="backward").sort_values("row")
    matched = []
    for line, failure in zip(joined.itertuples(), failures):
        age = None if pd.isna(line.sample) else line.t - line.seen
        known = age is not None and age <= fresh
        matched.append({"failure": failure["id"], "device": failure["device"],
                        "sample": samples[int(line.sample)] if known else None, "age_seconds": age,
                        "unknown_because": None if known else "no earlier sample" if age is None else "sample too old"})
    return _finish(root, "snapshots", {"freshness_seconds": fresh, "failures": matched}, rows)


def _check_snapshot(data, result, root):
    d, out, rows = _output(data, root, "snapshots")
    failures = d["failures"] if rows is None else [
        {"id": r["id"], "device": "this-device", "at": r["at"]} for r in rows if r["result"] in FAILED]
    if [x["failure"] for x in out["failures"]] != [f["id"] for f in failures]:
        return False
    for f, line in zip(failures, out["failures"]):
        earlier = [s for s in d["samples"] if s["device"] == f["device"] and _seconds(s["at"]) <= _seconds(f["at"])]
        latest = max((_seconds(s["at"]) for s in earlier), default=None)
        if latest is None or _seconds(f["at"]) - latest > out["freshness_seconds"]:
            if line["sample"] is not None or line["unknown_because"] is None:
                return False
        elif line["sample"] not in earlier or _seconds(line["sample"]["at"]) != latest:
            return False
    return True


# 682 ----------------------------------------------------------------------
def _queue(d, rows):
    """(id, queued, started or None) for every queue entry."""
    if rows is None:
        events = records(d["events"], "id queued", 5000, unique="id")
        return [(e["id"], _seconds(e["queued"]),
                 None if e.get("started") is None else _seconds(e["started"])) for e in events], 0
    waits = [r for r in rows if r["tool"] == "gpu:wait"]
    return ([(r["id"], r["at"] - r["wait_ms"] / 1000, r["at"]) for r in waits if r["result"] == "ok"],
            sum(r["result"] != "ok" for r in waits))


def queue_waits(data, root):
    d, rows = _inputs(data, root)
    window = integer(d.get("window_seconds", 300), 1, 86_400)
    events, gave_up = _queue(d, rows)
    started = sorted((s, s - q) for _, q, s in events if s is not None)
    if len(started) < 2:
        raise Blocked("Too little history: at least two started queue entries are needed.")
    require(all(wait >= -1e-3 for _, wait in started), "A job cannot start before it was queued.")
    frame = pd.DataFrame({"wait": [w for _, w in started]},
                         index=pd.to_datetime([s for s, _ in started], unit="s", utc=True))
    rolling = frame["wait"].rolling(f"{window}s")
    lines = [{"started": s, "wait_seconds": w, "in_window": int(c), "p50_seconds": a, "p90_seconds": b}
             for (s, w), c, a, b in zip(started, rolling.count(), rolling.quantile(.5), rolling.quantile(.9))]
    as_of = _seconds(d["as_of"]) if "as_of" in d else max(s for s, _ in started)
    body = {"window_seconds": window, "windows": lines, "as_of": as_of,
            "pending": [{"id": i, "age_seconds": as_of - q} for i, q, s in events if s is None],
            "gave_up_waiting": gave_up}
    if rows is not None:
        body["note"] = "The recorder holds finished GPU waits only; jobs still queued are not in it."
    return _finish(root, "queue", body, rows)


def _percentile(values, share):
    values = sorted(values)
    position = (len(values) - 1) * share
    low = int(position)
    high = min(low + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (position - low)


def _check_queue(data, result, root):
    d, out, rows = _output(data, root, "queue")
    if rows is None:
        entries_ = [(e["id"], _seconds(e["queued"]), e.get("started")) for e in d["events"]]
        started = [(_seconds(s), _seconds(s) - q) for _, q, s in entries_ if s is not None]
        waiting = [i for i, _, s in entries_ if s is None]
    else:
        started = [(r["at"], r["wait_ms"] / 1000) for r in rows if r["tool"] == "gpu:wait" and r["result"] == "ok"]
        waiting = []
    started.sort()
    if len(out["windows"]) != len(started) or [p["id"] for p in out["pending"]] != waiting:
        return False
    for n, (line, (at, wait)) in enumerate(zip(out["windows"], started)):
        inside = [w for t, w in started[:n + 1] if at - out["window_seconds"] < t]
        if (abs(line["wait_seconds"] - wait) > 1e-3 or line["in_window"] != len(inside)
                or abs(line["p50_seconds"] - _percentile(inside, .5)) > 1e-3
                or abs(line["p90_seconds"] - _percentile(inside, .9)) > 1e-3):
            return False
    return True


# 683 ----------------------------------------------------------------------
def _cells(snapshot):
    require(type(snapshot) is dict and 0 < len(snapshot) <= 500, "Each snapshot needs settings grouped by name.")
    cells = {}
    for group, settings in snapshot.items():
        require(type(settings) is dict, "Each group holds its own settings.")
        for name, value in settings.items():
            cells[group, name] = json.dumps(value, sort_keys=True)  # 1, 1.0 and true stay different
    return cells


def config_drift(data, root):
    d, rows = _inputs(data, root)
    if rows is not None:
        frame = pd.DataFrame(rows)
        frame["before"] = frame.groupby("tool")["fingerprint"].shift()
        if frame["before"].isna().all():
            raise Blocked("Too little history: no tool has been run twice yet.")
        changed = frame[frame["before"].notna() & (frame["before"] != frame["fingerprint"])]
        body = {"changes": [{"tool": r.tool, "at": r.at, "before": r.before, "after": r.fingerprint}
                            for r in changed.itertuples()],
                "note": "The recorder stores only a hash of settings, so it cannot name which setting changed."}
        return _finish(root, "drift", body, rows)
    before, after = _cells(d["before"]), _cells(d["after"])
    shared = sorted(before.keys() & after.keys())
    changes = []
    if shared:
        index = pd.MultiIndex.from_tuples(shared)
        table = pd.Series([before[c] for c in shared], index, dtype=object).compare(
            pd.Series([after[c] for c in shared], index, dtype=object))
        changes = [{"group": group, "setting": name, "before": json.loads(row["self"]), "after": json.loads(row["other"])}
                   for (group, name), row in table.iterrows()]
    return _finish(root, "drift", {"changes": changes,
                                   "missing_after": sorted(map(list, before.keys() - after.keys())),
                                   "added_after": sorted(map(list, after.keys() - before.keys()))}, None)


def _check_drift(data, result, root):
    d, out, rows = _output(data, root, "drift")
    if rows is not None:
        last, expected = {}, []
        for r in rows:
            if r["tool"] in last and last[r["tool"]] != r["fingerprint"]:
                expected.append((r["tool"], r["at"], last[r["tool"]], r["fingerprint"]))
            last[r["tool"]] = r["fingerprint"]
        return [(c["tool"], c["at"], c["before"], c["after"]) for c in out["changes"]] == expected
    flat = lambda snap: {(g, n): json.dumps(v, sort_keys=True) for g, s in snap.items() for n, v in s.items()}
    a, b = flat(d["before"]), flat(d["after"])
    return ({(c["group"], c["setting"]) for c in out["changes"]} == {k for k in a if k in b and a[k] != b[k]}
            and all(json.dumps(c["after"], sort_keys=True) == b[c["group"], c["setting"]] for c in out["changes"])
            and {tuple(x) for x in out["missing_after"]} == set(a) - set(b)
            and {tuple(x) for x in out["added_after"]} == set(b) - set(a))


# 684 ----------------------------------------------------------------------
def call_accounting(data, root):
    d, rows = _inputs(data, root)
    if rows is None:
        runs = records(d["runs"], "id calls", 2000, unique="id")
        for run in runs:
            for call in entries(run["calls"], 2000, empty=True):
                require(type(call) is dict and "tool" in call, "Each call names its tool.")
                key(call["tool"])
    else:
        grouped = {}
        for r in rows:
            grouped.setdefault(r["run"], []).append(r)
        runs = [{"id": run, "calls": calls} for run, calls in grouped.items()]
    frame = pd.DataFrame(runs)[["id", "calls"]].explode("calls").dropna(subset=["calls"])
    calls = pd.DataFrame([{**call, "parent": run} for run, call in zip(frame["id"], frame["calls"])],
                         columns=["parent", "tool"] + (["result", "run_ms", "tokens"] if rows is not None else []))
    per_run = {r["id"]: 0 for r in runs}
    per_run.update({k: int(v) for k, v in calls.groupby("parent").size().items()})
    tools = {}
    for tool, group in calls.groupby("tool"):
        line = {"calls": len(group), "most_in_one_run": int(group.groupby("parent").size().max())}
        if rows is not None:
            line.update(failed=int(group["result"].isin(FAILED).sum()), run_ms=round(float(group["run_ms"].sum()), 3),
                        tokens=int(group["tokens"].fillna(0).sum()))
        tools[tool] = line
    return _finish(root, "calls", {
        "tools": tools, "calls_per_run": per_run,
        "invocations": [{"parent": p, "tool": t} for p, t in zip(calls["parent"], calls["tool"])]}, rows)


def _check_calls(data, result, root):
    d, out, rows = _output(data, root, "calls")
    pairs = ([(run["id"], c["tool"]) for run in d["runs"] for c in run["calls"]] if rows is None
             else [(r["run"], r["tool"]) for r in rows])
    ids = {run["id"] for run in d["runs"]} if rows is None else {p for p, _ in pairs}
    counts, repeats = {}, {}
    for parent, tool in pairs:
        counts[tool] = counts.get(tool, 0) + 1
        repeats[parent, tool] = repeats.get((parent, tool), 0) + 1
    return (sorted((x["parent"], x["tool"]) for x in out["invocations"]) == sorted(pairs)
            and {t: v["calls"] for t, v in out["tools"].items()} == counts
            and all(v["most_in_one_run"] == max(n for (_, t), n in repeats.items() if t == tool)
                    for tool, v in out["tools"].items())
            and out["calls_per_run"] == {i: sum(p == i for p, _ in pairs) for i in ids})


# 685 ----------------------------------------------------------------------
EDGES = [0, .25, .5, .75, 1]
BANDS = ["0-25%", "over 25-50%", "over 50-75%", "over 75-100%"]


def _usage(d, rows):
    if rows is None:
        return records(d["runs"], "id role used allocated", 5000, unique="id")
    capacity = d.get("capacity")
    if capacity is None:
        raise Blocked("The flight recorder holds tokens used but no allocated size. "
                      "Supply capacity, such as {\"model-name\": 2048}.")
    require(type(capacity) is dict, "Give the allocated tokens for each model or tool.")
    found = [{"id": r["id"], "role": r["tool"], "used": r["tokens"], "allocated": capacity[r["tool"]]}
             for r in rows if r["tokens"] is not None and r["tool"] in capacity]
    if not found:
        raise Blocked("Too little history: no recorded run with a token count matches those names.")
    return found


def context_bands(data, root):
    d, rows = _inputs(data, root)
    runs = _usage(d, rows)
    for r in runs:
        integer(r["used"], 0, 100_000_000)
        integer(r["allocated"], 0, 100_000_000)
    zero = [r["id"] for r in runs if not r["allocated"]]
    over = [r["id"] for r in runs if r["allocated"] and r["used"] > r["allocated"]]
    usable = [r for r in runs if r["allocated"] and r["used"] <= r["allocated"]]
    roles = {key(r["role"]): dict.fromkeys(BANDS, 0) for r in runs}
    if usable:
        frame = pd.DataFrame(usable)
        frame["band"] = pd.cut(frame["used"] / frame["allocated"], EDGES, labels=BANDS, include_lowest=True)
        for (role, band), count in frame.groupby(["role", "band"], observed=True).size().items():
            roles[role][band] = int(count)
    return _finish(root, "context", {"bands": "each band includes its upper edge", "roles": roles,
                                     "zero_capacity": zero, "over_limit": over}, rows)


def _check_bands(data, result, root):
    d, out, rows = _output(data, root, "context")
    runs = d["runs"] if rows is None else [
        {"id": r["id"], "role": r["tool"], "used": r["tokens"], "allocated": d["capacity"][r["tool"]]}
        for r in rows if r["tokens"] is not None and r["tool"] in d["capacity"]]
    roles, zero, over = {r["role"]: dict.fromkeys(BANDS, 0) for r in runs}, [], []
    for r in runs:
        used, size = r["used"], r["allocated"]
        if not size:
            zero.append(r["id"])
        elif used > size:
            over.append(r["id"])
        else:  # whole-number comparisons, so exact edges cannot drift
            roles[r["role"]][BANDS[0 if 4 * used <= size else 1 if 2 * used <= size
                                   else 2 if 4 * used <= 3 * size else 3]] += 1
    return (out["roles"], out["zero_capacity"], out["over_limit"]) == (roles, zero, over)


# ----------------------------------------------------------------------
def _sample(name, body):
    return lambda root: {"source": report(root, name, body)}


TOOLS = (
    Tool(681, snapshot_at_failure, _sample("failures-in", {
        "failures": [{"id": "f1", "device": "desk", "at": "2026-12-27T10:05:00+00:00"}],
        "samples": [{"device": "desk", "at": "2026-12-27T10:04:00+00:00", "free_mib": 900},
                    {"device": "desk", "at": "2026-12-27T10:06:00+00:00", "free_mib": 8000}]}), _check_snapshot,
         scope="bounded", limits="Matches supplied hardware samples; the recorder keeps none. Newest 5,000 runs.",
         aliases=("show resource use at each failure", "what were resources at each failure")),
    Tool(682, queue_waits, _sample("queue-in", {"events": [
        {"id": "a", "queued": 0, "started": 1}, {"id": "b", "queued": 10, "started": 250},
        {"id": "c", "queued": 500, "started": 900}, {"id": "d", "queued": 700}]}), _check_queue,
         scope="bounded", limits="From the recorder, finished GPU waits only. Newest 5,000 runs.",
         aliases=("show queue wait times", "show queue congestion")),
    Tool(683, config_drift, _sample("settings-in", {
        "before": {"model": {"context": 2048, "threads": 8}}, "after": {"model": {"context": 4096, "threads": 8}}}),
         _check_drift, scope="bounded",
         limits="From the recorder, only that a tool's settings hash changed, not which setting. Newest 5,000 runs.",
         aliases=("show what settings changed", "report configuration drift")),
    Tool(684, call_accounting, _sample("runs-in", {"runs": [
        {"id": "r1", "calls": [{"tool": "search"}, {"tool": "search"}]}, {"id": "r2", "calls": []}]}), _check_calls,
         scope="bounded", limits="Counts recorded calls, not whether a call was needed. Newest 5,000 runs.",
         aliases=("count calls for each tool", "how many times was each tool called")),
    Tool(685, context_bands, _sample("usage-in", {"runs": [
        {"id": "u1", "role": "planner", "used": 512, "allocated": 2048},
        {"id": "u2", "role": "planner", "used": 3000, "allocated": 2048}]}), _check_bands,
         scope="bounded", limits="Token counts only. The recorder needs your allocated sizes. Newest 5,000 runs.",
         aliases=("show context waste", "report context utilization by role")),
)
