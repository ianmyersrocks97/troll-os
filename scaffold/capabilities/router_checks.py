"""HIVE-711..715: does a learned router hold up outside the data it learned from?

Recorded decisions and labels are supplied by the owner or a test. Nothing here
changes the router; learned_router.py stays the only thing that trains it.
"""
from __future__ import annotations

import random

import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix
from sklearn.model_selection import GroupKFold, TimeSeriesSplit
from sklearn.preprocessing import StandardScaler

from .core import Blocked, Tool
from .planning import amount, given
from .productivity_base import integer, load, records, report, require, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def _enough(rows, least, what):
    if len(rows) < least:
        raise Blocked(f"Too little history: at least {least} {what} are needed and there are {len(rows)}.")
    return rows


def _project(row):
    # learned_router examples call the project "source_group".
    return text(row.get("project") or row.get("source_group"), 128)


# 711 ----------------------------------------------------------------------
def split_by_project(data, root):
    d = given(root, data)
    orders = records(d.get("orders", d.get("examples")), "", 5000, empty=True)
    folds = integer(d.get("folds", 5), 2, 20)
    ids = [text(r.get("id") or r.get("example_id"), 128) for r in orders]
    require(len(set(ids)) == len(ids), "Work order ids must be distinct.")
    groups = [_project(r) for r in orders]
    _enough(sorted(set(groups)), folds, "separate projects")
    plan = [{"train": [ids[i] for i in train], "validate": [ids[i] for i in test],
             "validate_projects": sorted({groups[i] for i in test})}
            for train, test in GroupKFold(n_splits=folds).split(ids, groups=groups)]
    return {"files": [report(root, "folds", {"folds": plan})]}


def _check_folds(data, result, root):
    d, out = given(root, data), load(root, "folds.json")
    orders = d.get("orders", d.get("examples"))
    project = {r.get("id") or r.get("example_id"): r.get("project") or r.get("source_group") for r in orders}
    held = [i for fold in out["folds"] for i in fold["validate"]]
    return (len(out["folds"]) == d.get("folds", 5) and sorted(held) == sorted(project)
            and all(set(f["train"]) | set(f["validate"]) == set(project)
                    and not {project[i] for i in f["train"]} & {project[i] for i in f["validate"]}
                    for f in out["folds"]))


# 712 ----------------------------------------------------------------------
def replay_forward(data, root):
    d = given(root, data)
    rows = records(d["outcomes"], "id at", 5000, unique="id")
    splits, gap = integer(d.get("splits", 3), 2, 20), integer(d.get("gap", 0), 0, 1000)
    rows = sorted(rows, key=lambda r: amount(r["at"], 0, 1e11))
    _enough(rows, (splits + 1) * 2 + gap, "outcomes")
    periods = []
    for train, test in TimeSeriesSplit(n_splits=splits, gap=gap).split(rows):
        first = rows[test[0]]["at"]
        earlier = [rows[i]["id"] for i in train if rows[i]["at"] < first]  # ties never train
        if not earlier:
            raise Blocked("Too little history: too many outcomes share one time to replay forward.")
        periods.append({"train": earlier, "evaluate": [rows[i]["id"] for i in test], "evaluate_from": first})
    return {"files": [report(root, "replay", {"gap": gap, "periods": periods})]}


def _check_replay(data, result, root):
    d, out = given(root, data), load(root, "replay.json")
    at = {r["id"]: r["at"] for r in d["outcomes"]}
    place = {i: n for n, i in enumerate(sorted(at, key=at.get))}
    seen = []
    for period in out["periods"]:
        train, held = period["train"], period["evaluate"]
        if (not train or not held or max(at[i] for i in train) >= min(at[i] for i in held)
                or min(place[i] for i in held) - max(place[i] for i in train) - 1 < out["gap"]):
            return False
        seen += held
    return (len(out["periods"]) == d.get("splits", 3) and len(seen) == len(set(seen))
            and seen == sorted(seen, key=place.get) and place[seen[-1]] == len(at) - 1)


# 713 ----------------------------------------------------------------------
def confidence_report(data, root):
    d = given(root, data)
    rows = records(d["predictions"], "probability success", 5000, empty=True)
    bands = integer(d.get("bands", 10), 2, 20)
    _enough(rows, 2, "predictions with outcomes")
    predicted = np.array([amount(r["probability"], 0, 1) for r in rows], float)
    require(all(type(r["success"]) is bool for r in rows), "Each outcome is true or false.")
    actual = np.array([r["success"] for r in rows], int)
    observed, claimed = calibration_curve(actual, predicted, n_bins=bands, strategy="uniform")
    # The same band edges scikit-learn uses, kept here to give each band its sample size.
    where = np.searchsorted(np.linspace(0, 1, bands + 1)[1:-1], predicted)
    lines = [{"band": [band / bands, (band + 1) / bands], "samples": int((where == band).sum())}
             for band in sorted(set(where.tolist()))]
    for line, said, did in zip(lines, claimed, observed):
        line.update(predicted=float(said), actual=float(did), gap_points=round(float(said - did) * 100, 6))
    return {"files": [report(root, "reliability", {"bands": lines, "samples": len(rows)})]}


def _check_reliability(data, result, root):
    d, out = given(root, data), load(root, "reliability.json")
    bands, rows = d.get("bands", 10), d["predictions"]
    groups = {}
    for r in rows:  # a band includes its upper edge
        band = next(n for n in range(bands) if r["probability"] <= (n + 1) / bands + 1e-12 or n == bands - 1)
        groups.setdefault(band, []).append(r)
    if len(out["bands"]) != len(groups) or out["samples"] != len(rows):
        return False
    for line, (_, group) in zip(out["bands"], sorted(groups.items())):
        said = sum(r["probability"] for r in group) / len(group)
        did = sum(r["success"] for r in group) / len(group)
        if line["samples"] != len(group) or abs(line["gap_points"] - (said - did) * 100) > 1e-4:
            return False
    return True


# 714 ----------------------------------------------------------------------
def _decisions(rows, least):
    rows = records(rows, "score correct", 5000, empty=True)
    _enough(rows, least, "scored decisions")
    for r in rows:
        amount(r["score"], 0, 1)
        require(type(r["correct"]) is bool, "Say whether each local answer was correct.")
    return rows


def _cost(rows, cutoff, wrong, escalate):
    truth = [int(r["correct"]) for r in rows]
    local = [int(r["score"] >= cutoff) for r in rows]
    table = confusion_matrix(truth, local, labels=[0, 1])  # rows: really right; columns: kept local
    wrong_local, escalated = int(table[0][1]), int(table[0][0] + table[1][0])
    return wrong * wrong_local + escalate * escalated, wrong_local, escalated


def choose_cutoff(data, root):
    d = given(root, data)
    rows = _decisions(d["validation"], 10)
    if len({r["correct"] for r in rows}) < 2:
        raise Blocked("Too little history: both correct and wrong local answers are needed to choose a cutoff.")
    wrong, escalate = amount(d["wrong_cost"]), amount(d["escalate_cost"])
    # A cutoff above 1 means "always hand off".
    candidates = sorted({r["score"] for r in rows} | {1.000001})
    # Cheapest first; among equals the higher, more cautious cutoff.
    cutoff = min(candidates, key=lambda c: (_cost(rows, c, wrong, escalate)[0], -c))
    total, bad, handed = _cost(rows, cutoff, wrong, escalate)
    body = {"cutoff": cutoff, "validation_cost": total, "wrong_local": bad, "handed_off": handed,
            "rule": "answer locally when score is at least the cutoff", "untouched": None}
    if d.get("test"):
        total, bad, handed = _cost(_decisions(d["test"], 1), cutoff, wrong, escalate)
        body["untouched"] = {"cost": total, "wrong_local": bad, "handed_off": handed, "samples": len(d["test"])}
    return {"files": [report(root, "cutoff", body)]}


def _check_cutoff(data, result, root):
    d, out = given(root, data), load(root, "cutoff.json")

    def cost(rows, c):
        return sum((0 if r["correct"] else d["wrong_cost"]) if r["score"] >= c else d["escalate_cost"] for r in rows)

    rows = d["validation"]
    best = min(cost(rows, c) for c in [r["score"] for r in rows] + [1.000001])
    return (abs(out["validation_cost"] - best) < 1e-6 and abs(cost(rows, out["cutoff"]) - best) < 1e-6
            and (not d.get("test") or abs(out["untouched"]["cost"] - cost(d["test"], out["cutoff"])) < 1e-6))


# 715 ----------------------------------------------------------------------
def _table(rows, names, least):
    rows = records(rows, "label", 5000, empty=True)
    _enough(rows, least, "labelled examples")
    require(all(set(r) == set(names) | {"label"} for r in rows), "Every row needs the same numeric features.")
    return (np.array([[amount(r[n], -1e9, 1e9) for n in names] for r in rows], float),
            [text(r["label"], 64) for r in rows])


def audit_features(data, root):
    d = given(root, data)
    train = records(d["train"], "label", 5000, empty=True)
    _enough(train, 10, "training examples")
    names = sorted(set(train[0]) - {"label"})
    require(1 <= len(names) <= 32, "Give one to 32 numeric features.")
    x, y = _table(train, names, 10)
    held_x, held_y = _table(d["test"], names, 10)
    if len(set(y)) < 2:
        raise Blocked("Too little history: the training examples all have one label.")
    repeats = integer(d.get("repeats", 20), 5, 100)
    scaler = StandardScaler().fit(x)
    model = LogisticRegression(max_iter=1000, random_state=0).fit(scaler.transform(x), y)
    found = permutation_importance(model, scaler.transform(held_x), held_y, n_repeats=repeats, random_state=0)
    ranked = sorted(({"feature": n, "accuracy_lost": float(m), "spread": float(s)}
                     for n, m, s in zip(names, found.importances_mean, found.importances_std)),
                    key=lambda r: -r["accuracy_lost"])
    steady = x.std(axis=0) > 0
    pairs = []
    if steady.sum() > 1:
        matrix = np.atleast_2d(np.corrcoef(x[:, steady], rowvar=False))
        kept = [n for n, ok in zip(names, steady) if ok]
        pairs = [[kept[i], kept[j], round(float(matrix[i, j]), 3)] for i in range(len(kept))
                 for j in range(i + 1, len(kept)) if abs(matrix[i, j]) >= .9]
    return {"files": [report(root, "features", {
        "ranked": ranked, "correlated": pairs, "repeats": repeats,
        "warning": "Correlated inputs can hide each other. Do not drop one on this ranking alone." if pairs else None,
        "held_out_accuracy": float(model.score(scaler.transform(held_x), held_y)),
        "model": {"features": names, "labels": model.classes_.tolist(), "mean": scaler.mean_.tolist(),
                  "scale": scaler.scale_.tolist(), "weights": model.coef_.tolist(),
                  "bias": model.intercept_.tolist()}})]}


def _check_features(data, result, root):
    d, out = given(root, data), load(root, "features.json")
    m = out["model"]

    def guess(values):
        z = [(v - mu) / s for v, mu, s in zip(values, m["mean"], m["scale"])]
        scores = [sum(w * a for w, a in zip(row, z)) + b for row, b in zip(m["weights"], m["bias"])]
        if len(scores) == 1:
            return m["labels"][scores[0] > 0]
        return m["labels"][scores.index(max(scores))]

    rows = [[r[n] for n in m["features"]] for r in d["test"]]
    truth = [r["label"] for r in d["test"]]

    def accuracy(table):
        return sum(guess(v) == t for v, t in zip(table, truth)) / len(truth)

    base = accuracy(rows)
    if abs(base - out["held_out_accuracy"]) > 1e-9:
        return False
    if {r["feature"] for r in out["ranked"]} != set(m["features"]):
        return False
    shuffler = random.Random(7)  # its own shuffles, not scikit-learn's
    for line in out["ranked"]:
        column = m["features"].index(line["feature"])
        lost = 0.0
        for _ in range(40):
            values = [r[column] for r in rows]
            shuffler.shuffle(values)
            lost += base - accuracy([r[:column] + [v] + r[column + 1:] for r, v in zip(rows, values)])
        if abs(lost / 40 - line["accuracy_lost"]) > .15 + 2 * line["spread"]:
            return False
    return True


# ----------------------------------------------------------------------
def _sample(name, body):
    return lambda root: {"source": report(root, name, body() if callable(body) else body)}


def _feature_sample():
    noise = random.Random(1)
    rows = [{"signal": n % 2 + noise.random() * .1, "noise": noise.random(), "label": "local" if n % 2 else "escalate"}
            for n in range(80)]
    return {"train": rows[:50], "test": rows[50:]}


TOOLS = (
    Tool(711, split_by_project, _sample("orders-in", {"folds": 2, "orders": [
        {"id": f"w{n}", "project": name} for n, name in enumerate("aabbcc")]}), _check_folds,
         scope="bounded", limits="Splits supplied work orders. It trains and scores nothing.",
         aliases=("split work orders by project", "make project separated folds")),
    Tool(712, replay_forward, _sample("outcomes-in", {"splits": 3, "outcomes": [
        {"id": f"o{n}", "at": 1000 + n} for n in range(12)]}), _check_replay,
         scope="bounded", limits="Plans the periods; times are numbers and the gap counts outcomes. Trains nothing.",
         aliases=("replay outcomes forward in time", "test the router forward in time")),
    Tool(713, confidence_report, _sample("predictions-in", {"predictions": [
        {"probability": .9, "success": n < 70} for n in range(100)]}), _check_reliability,
         scope="bounded", limits="Reports recorded predictions; a band with few samples proves little.",
         aliases=("check how reliable the router confidence is", "report confidence reliability")),
    Tool(714, choose_cutoff, _sample("decisions-in", {
        "wrong_cost": 10, "escalate_cost": 1,
        "validation": [{"score": n / 10, "correct": n >= 6 or n == 3} for n in range(10)],
        "test": [{"score": .8, "correct": True}, {"score": .2, "correct": False}]}), _check_cutoff,
         scope="bounded", limits="Suggests a cutoff from your two costs. It changes no router setting.",
         aliases=("choose the escalation cutoff", "pick the router cutoff")),
    Tool(715, audit_features, _sample("features-in", _feature_sample), _check_features,
         scope="bounded",
         limits="Fits its own logistic model on your numeric features, not the word-based router.",
         aliases=("check which router features matter", "audit router features")),
)
