"""Fixed-budget experiments over supplied, authorized observations. No live model dispatch."""
from __future__ import annotations

from collections import Counter
from datetime import date
import math
import re
import statistics
import unicodedata

from .core import Blocked
from .knowledge_base import (canonical, evidence, execute, family, fingerprint, fixture, run_recipe,
                             sample_cases, sample_plan, transform)
from .office_tools_utilities import number
from .productivity_base import entries, integer, key, load, read, records, require, text

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
_REPLAY = "Replay supplied, matched case records with a host-side exact scorer. "
SPECS = {
    561: ("make a task fixture|build a reproducible fixture", "Explicitly cleared, nonprivate text-transform traces only. Replays the reference locally. No agent history lookup."),
    562: ("make practice tasks|generate practice examples", "Deterministic combinations of supplied words and approved normalization recipes. No promotion."),
    563: ("partition a task corpus|split datasets by family", "Family-disjoint manifests with case hashes. Held-out payloads omitted. Physical verifier ACL is separate."),
    564: ("select a benchmark|match an evaluation suite", "Choose pilot tasks by family, measured pass band and model context. No runner or model is started."),
    565: ("compare equal-budget trials|measure a retry baseline", _REPLAY + "Compares final selections with a declared repeated-sampling control."),
    566: ("score an answer|score a task rubric", "Exact-match, word budget and explicitly supplied independent human scores. Missing human scores remain unknown."),
    567: ("test a prompt change|compare two prompts", _REPLAY + "Fixed model and procedure, prompt change only. No production gate."),
    568: ("evaluate a workflow change|test a procedure change", _REPLAY + "Fixed model and prompt, procedure change only."),
    569: ("search recorded workflow candidates|rank benchmark configurations", "Enumerate only provided configurations and matched run records. No model search calls or activation."),
    570: ("attribute a measured gain|compare component effects", _REPLAY + "Single-factor paired differences and approximate uncertainty. Does not establish causality."),
    571: ("compare ensemble methods|evaluate a majority vote", "Exact scoring of submitted independent responses, selections, synthesis and equal-budget retries."),
    572: ("compile a small model skill|fit a procedure to context", "Generate a text-only transform procedure within a supplied UTF-8 byte limit and replay fixed examples. No model deployment."),
    573: ("consolidate successful traces|summarize approved trace results", "One explicitly requested, budgeted local replay. Hash-only memory candidates. No idle worker or memory write."),
    574: ("measure skill retention|compare sequential task windows", "Dated observations, stable task references and first-window cohort comparisons. No background collection."),
    575: ("reject a failed candidate|record a learning failure", "Reproduce the failed text transformation and retain local proof. No change to the live champion."),
    576: ("test a candidate rollback|stage a version transition", "Version change in an isolated draft ledger with a local undo record. Real promotion requires separately verified authority."),
    577: ("calibrate routing uncertainty|measure abstention", "Fixed calibration and holdout sets with a risk ceiling. Recommendations only."),
    578: ("compare HIVE and outside runs|compare agent arms", _REPLAY + "Requires separately recorded environment IDs. Cannot independently attest isolation."),
    579: ("evaluate multilingual decomposition|compare languages and models", _REPLAY + "Supplied multilingual output compared against a single-language control with a shared answer key."),
    580: ("estimate adapter feasibility|estimate model modifier memory", "Rank and size estimate for supplied layer shapes only. No weights, training, model downloads or activation."),
}


def _approved(d):
    if d.get("approved_nonprivate") is not True:
        raise Blocked("Approve an explicitly selected nonprivate practice set. Private histories are unavailable.")


def _safe(raw):
    value = text(raw, 240)
    require(re.fullmatch(r"[^\W_]+(?:[ '-]+[^\W_]+)*", value.strip(), re.UNICODE)
            and not re.search(r"\d{5,}|[a-zA-Z0-9]{30,}", value),
            "Use a short, cleared practice phrase without addresses, paths, tokens or numbers.")
    return value


def _normal(value):
    return " ".join(unicodedata.normalize("NFKC",value).casefold().split())


def _fixture(d, root):
    _approved(d)
    item = evidence(root, d["trace"])
    raw, expected = _safe(item["input"]), _safe(d["reference"])
    output = execute(item["plan"], raw)
    require(output == item["trace"] and output["result"] == expected, "The selected run does not replay against the reference.")
    result = {"input": raw, "expected": expected, "plan": item["plan"], "trace_sha256": d["trace"]["sha256"]}
    require(all(set(step) == {"id","needs","recipe"} for step in item["plan"]))
    return {"fixture": result, "fixture_sha256": fingerprint(result), "activated": False}


def _practice(d):
    _approved(d)
    rule = transform(d["recipe"])
    banned = {_normal(_safe(s)) for s in entries(d["excluded"], 1000, empty=True)}
    examples, seen = [], set()
    for adjective in entries(d["modifiers"], 20):
        for noun in entries(d["subjects"], 20):
            raw = _safe(adjective) + " " + _safe(noun)
            ident = _normal(raw)
            if ident in banned or ident in seen:
                continue
            expected = run_recipe(rule,raw)
            seen.add(ident)
            examples.append({"input": raw, "expected": expected, "id": fingerprint([raw,expected])})
    require(examples, "All practice phrases repeat excluded examples.")
    return {"cases": examples, "source": "synthetic", "promotable": False}


def _split(d):
    from scaffold.learning.compounding_harness import case_split_hash
    salt = key(d["domain"])
    groups, fingerprints = {}, set()
    for item in records(d["cases"], "id group input expected", 1000, unique="id"):
        family_id = key(item["group"])
        value = _normal(text(item["input"], 1500, multiline=True))
        require(value not in fingerprints, "A repeated input could leak into another partition.")
        fingerprints.add(value)
        answer = text(item["expected"], 1500, multiline=True)
        groups.setdefault(family_id, []).append({"case": item["id"], "digest": fingerprint([value,answer])})
    require(len(groups) >= 4, "Use four or more independent task families.")
    labels = ["train", "dev", "holdout", "live"]
    assigned = {k: [] for k in labels}
    order = sorted(groups, key=lambda name: case_split_hash(salt, name, name))
    for i, name in enumerate(order):
        assigned[labels[i%4]].append({"family": name, "cases": sorted(groups[name], key=lambda x:x["case"])})
    return {"partitions": assigned, "split_sha256": fingerprint(assigned), "payloads_exported": False, "acl_applied": False}


def _bench(d):
    low, high = number(d["floor"],0,1), number(d["ceiling"],0,1)
    require(low < high)
    context, family = integer(d["context"],128,1_000_000), key(d["family"])
    scores = []
    for task in records(d["tasks"], "id family tokens correct attempts", 100, unique="id"):
        attempts = integer(task["attempts"], 3, 10000)
        rate = integer(task["correct"],0,attempts)/attempts
        if task["family"] == family and integer(task["tokens"],1,1_000_000) <= context and low < rate < high:
            scores.append({"id": task["id"], "rate": rate})
    return {"selected": sorted(scores,key=lambda x:(abs(.5-x["rate"]),x["id"])), "model": key(d["model"])}


def _rubric(d):
    answer = text(d["output"],4000,multiline=True)
    author = key(d["candidate"])
    points, total, rows = 0,0,[]
    for item in records(d["rubric"], "id type weight", 16, unique="id"):
        kind, weight = item["type"], integer(item["weight"],1,100)
        total += weight
        if kind == "exact":
            score = int(answer == text(item["reference"],4000,multiline=True))
        elif kind == "max_words":
            score = int(len(answer.split()) <= integer(item["words"],1,1000))
        elif kind == "human":
            require(key(item["reviewer"]) != author, "The candidate cannot score its own response.")
            score = number(item["score"],0,1) if "score" in item else None
        else:
            raise ValueError("Choose an exact, length or independent human rubric.")
        rows.append({"criterion": item["id"], "score": score, "weight": weight})
        points += (score or 0)*weight
    missing = [r["criterion"] for r in rows if r["score"] is None]
    return {"ratings": rows, "unknown": missing, "overall": points/total if not missing else None}


_KNOBS = ("model","prompt","procedure","language","agent")


def _arm(row, cases):
    required = set(_KNOBS) | {"id","runs","isolation"}
    require(set(row) == required)
    config = {k:key(row[k]) for k in _KNOBS}
    runs = {}
    for item in records(row["runs"], "case output calls tokens wall_ms", 200, unique="case"):
        ident = item["case"]
        used = [integer(item[k],1,10_000_000) for k in ("calls","tokens","wall_ms")]
        answer = text(item["output"],2048,multiline=True)
        runs[ident] = {"case_id": ident, "passed": answer == cases[ident], "budget": used,
                       "latency_s": used[2]/1000, "answer_sha256": fingerprint(answer)}
    require(set(runs) == set(cases), "The paired cases differ.")
    return {"id": key(row["id"]), "config": config, "runs": runs, "isolation": key(row["isolation"])}


def _matched(n, d, root):
    from scaffold.learning.trial_comparator import compare_against_null_arm
    answer_key = evidence(root, d["answers"])
    cases = {row["id"]: text(row["expected"],2048,multiline=True)
             for row in records(answer_key["cases"], "id expected", 200, unique="id")}
    require(len(cases) >= 2)
    trials = records(d["arms"], "id runs", 40, unique="id")
    require(len(trials) >= 2 and (len(trials) == 2 or n == 569))
    baseline, *alternatives = [_arm(r,cases) for r in trials]
    if n == 569:
        allowed = d["allowed"]
        require(set(allowed) == {"model","prompt","procedure"})
        for field in allowed:
            values = {key(v) for v in entries(allowed[field],20)}
            require(all(a["config"][field] in values for a in [baseline,*alternatives]))
    measurements, configs = [], {fingerprint(baseline["config"])}
    for arm in alternatives:
        changed = sorted(k for k in _KNOBS if baseline["config"][k] != arm["config"][k])
        if n in (567,568,578):
            require(changed == [{567:"prompt",568:"procedure",578:"agent"}[n]], "Keep all untested factors fixed.")
        if n == 565:
            require(baseline["config"]["procedure"] == "retry" and all(r["budget"][0] >= 2 for r in baseline["runs"].values()))
        if n == 569:
            require(set(changed) <= set(d["allowed"]) and fingerprint(arm["config"]) not in configs)
            configs.add(fingerprint(arm["config"]))
        if n == 570:
            require(changed == [key(d["factor"])])
        if n == 578:
            require(baseline["config"]["agent"] == "hive" and baseline["isolation"] != arm["isolation"])
        if n == 579:
            require("language" in changed and "model" in changed and baseline["config"]["agent"] == arm["config"]["agent"])
        deltas = []
        for ident in cases:
            old, new = baseline["runs"][ident], arm["runs"][ident]
            require(old["budget"] == new["budget"], "Calls, token budget and time envelope must match per case.")
            deltas.append(int(new["passed"])-int(old["passed"]))
        verdict = compare_against_null_arm(list(arm["runs"].values()),list(baseline["runs"].values()))
        variation = statistics.stdev(deltas)/math.sqrt(len(deltas))
        gain = statistics.fmean(deltas)
        measurements.append({"candidate": arm["id"], "changed": changed, "gain": gain,
                             "mean_delta_95_approx": [max(-1.,gain-1.96*variation),min(1.,gain+1.96*variation)],
                             "regressions": verdict["regressions"], "improvements": verdict["improvements"],
                             "score": verdict["candidate_pass_rate"], "baseline_score": verdict["null_pass_rate"],
                             "arm_sha256": fingerprint(arm)})
    eligible = [m for m in measurements if m["gain"]>0 and not m["regressions"]]
    winner = min(eligible,key=lambda m:(-m["score"],m["candidate"]))["candidate"] if eligible else baseline["id"]
    return {"baseline": baseline["id"], "baseline_sha256": fingerprint(baseline),
            "answer_key_sha256": d["answers"]["sha256"], "observations": measurements,
            "proposed": winner, "case_count": len(cases), "activated": False}


def _ensemble(d, root):
    reference = evidence(root,d["answers"])["reference"]
    candidates = records(d["responses"], "id group value", 12, unique="id")
    require(2 <= len(candidates) == len({key(r["group"]) for r in candidates}))
    require(len(candidates) == integer(d["retry_calls"],2,12) == integer(d["ensemble_calls"],2,12))
    votes = Counter(text(r["value"],500) for r in candidates)
    winner = next((v for v,count in votes.items() if 2*count > len(candidates)),None)
    chosen = {r["id"]:r["value"] for r in candidates}[d["selected"]]
    options = {"majority": winner, "selected": chosen, "synthesis": text(d["synthesis"],500),
               "retry": text(d["retry"],500)}
    return {"answers": options, "matches": {k:v == reference for k,v in options.items()}, "groups": len(candidates)}


def _compile(d, root):
    rule = transform(d["recipe"])
    defaults = transform({"id":"base","params":{}})["params"]
    selected = {k:v for k,v in rule["params"].items() if v != defaults[k]}
    require(selected, "Choose a nontrivial procedure.")
    instructions = "Apply these text normalization settings in the HIVE transform engine.\n" + canonical(selected).decode()
    budget = integer(d["max_bytes"],64,10000)
    require(len(instructions.encode()) <= budget, "The procedure exceeds the supplied model envelope.")
    cases = evidence(root,d["holdout"])["cases"]
    results = []
    for row in records(cases,"id input expected",150,unique="id"):
        compiled = run_recipe({"id":rule["id"],"params":selected},row["input"])
        require(compiled == run_recipe(rule,row["input"]))
        results.append({"id":row["id"], "passed":compiled == row["expected"]})
    return {"model":key(d["model"]), "bytes":len(instructions.encode()),"holdout":results,
            "activated":False}, {"procedure.txt":instructions}


def _consolidate(d, root):
    _approved(d)
    groups = {}
    traces = evidence(root,d["history"])["runs"]
    for row in records(traces, "input plan trace expected", 100):
        raw = _safe(row["input"])
        answer = execute(row["plan"],raw)
        require(answer == row["trace"] and answer["result"] == _safe(row["expected"]))
        groups.setdefault(fingerprint(row["plan"]),set()).add(answer["checkpoint"])
    order = sorted(groups,key=lambda name:(-len(groups[name]),name))
    keep = order[:integer(d["limit"],1,20)]
    return {"candidates":[{"plan_sha256":name,"checkpoints":sorted(groups[name])} for name in keep],
            "omitted_groups":len(order)-len(keep), "memory_written":False}


def _windows(d):
    first, earlier, history, previous = None, set(), {}, None
    rows = []
    for window in records(d["windows"], "date champion cases", 40):
        stamp = date.fromisoformat(window["date"])
        require(previous is None or previous < stamp)
        previous = stamp
        passed = set()
        selected = set()
        for case in records(window["cases"],"id expected output",300,unique="id"):
            ident, reference = case["id"], text(case["expected"],500)
            require(history.setdefault(ident,reference)==reference, "A task reference changed between windows.")
            selected.add(ident)
            if case["output"] == reference:
                passed.add(ident)
        if first is None:
            first = selected
        require(first <= selected, "Every window must include the original cohort.")
        new = selected-earlier
        rows.append({"date":stamp.isoformat(), "champion":key(window["champion"]),
                     "original_accuracy":len(first & passed)/len(first), "new_count":len(new),
                     "new_accuracy":len(new & passed)/len(new) if new else None})
        earlier.update(selected)
    require(len(rows)>=2)
    return {"windows":rows, "unique_tasks":len(earlier)}


def _transition(n, d, root):
    if d.get("scope") != "local_draft":
        raise Blocked("Changing the active champion requires the signed promotion path and a separate authority check.")
    current = transform(d["champion"])
    challenger = transform(d["candidate"])
    require(current["id"] != challenger["id"])
    gate = evidence(root,d["gate"])
    require(gate["candidate"] == fingerprint(challenger) and gate["champion"] == fingerprint(current))
    failed = []
    for row in records(gate["cases"], "id input expected",100,unique="id"):
        expected = text(row["expected"],2048)
        if run_recipe(challenger, row["input"]) != expected:
            failed.append(row["id"])
    if n == 575:
        require(failed, "This candidate has no reproducible failure.")
        return {"status":"rejected", "failures":failed, "champion_after":fingerprint(current),
                "gate_sha256":d["gate"]["sha256"],"production_changed":False}, {}
    require(not failed and d.get("draft_approved") is True, "A passing gate and approved local draft are required.")
    # Preserve an explicit undo, even when only testing a draft transition.
    chain = [fingerprint(current),fingerprint(challenger)]
    action = d["transition"]
    require(action in ("stage","test_rollback"))
    if action == "test_rollback":
        chain.append(fingerprint(current))
    selected = current if chain[-1] == fingerprint(current) else challenger
    return {"status":"draft","chain":chain,"gate_sha256":d["gate"]["sha256"],"production_changed":False}, {
        "draft.json":canonical(selected), "undo.json":canonical(current)}


def _calibrate(d):
    observed = records(d["predictions"],"id split confidence correct",2000,unique="id")
    for row in observed:
        number(row["confidence"],0,1)
        require(type(row["correct"]) is bool and row["split"] in ("calibration","holdout"))
    fit = [r for r in observed if r["split"] == "calibration"]
    test = [r for r in observed if r["split"] == "holdout"]
    require(fit and test)
    risk = number(d["risk_ceiling"],0,1)
    best = None
    for threshold in sorted({r["confidence"] for r in fit}):
        accepted = [r for r in fit if r["confidence"] >= threshold]
        if sum(not r["correct"] for r in accepted)/len(accepted) <= risk:
            best = threshold
            break
    accepted = [r for r in test if best is not None and r["confidence"] >= best]
    return {"threshold":best,"coverage":len(accepted)/len(test),
            "selective_risk":sum(not r["correct"] for r in accepted)/len(accepted) if accepted else None,
            "brier":statistics.fmean((r["confidence"]-int(r["correct"]))**2 for r in test),"activated":False}


def _estimate(d):
    if d.get("scope") != "estimate_only" or any(k in d for k in ("weights","model_path","train","load")):
        raise Blocked("Supply layer dimensions only. Model access, training and activation are unavailable.")
    rank = integer(d["rank"],1,256)
    size = integer(d["bytes_per_parameter"],1,8)
    base = adapter = 0
    for row in records(d["layers"],"id inputs outputs",300,unique="id"):
        inner, outer = integer(row["inputs"],1,1000000), integer(row["outputs"],1,1000000)
        require(rank <= min(inner,outer))
        base += inner*outer
        adapter += rank*(inner+outer)
    budget = integer(d["adapter_byte_budget"],1,10**12)
    return {"base_parameters":base,"added_parameters":adapter,"adapter_storage_bytes":adapter*size,
            "fits_storage":adapter*size<=budget, "training_memory_estimated":False,"weights_changed":False}


def render(n,d,root):
    if n in (565,567,568,569,570,578,579):
        return _matched(n,d,root), {}
    if n in (561,571,573):
        return {561:_fixture,571:_ensemble,573:_consolidate}[n](d,root), {}
    if n == 572:
        return _compile(d,root)
    if n in (575,576):
        return _transition(n,d,root)
    return {562:_practice,563:_split,564:_bench,566:_rubric,574:_windows,577:_calibrate,580:_estimate}[n](d), {}


def verify(n,d,row,extra,root):
    if n == 561:
        task = row["fixture"]
        return execute(task["plan"],task["input"])["result"] == task["expected"] == d["reference"]
    if n == 562:
        return all(run_recipe(d["recipe"],item["input"]) == item["expected"] for item in row["cases"])
    if n == 563:
        families = [g["family"] for bucket in row["partitions"].values() for g in bucket]
        return len(families) == len(set(families)) and set(families) == {r["group"] for r in d["cases"]}
    if n == 564:
        return all(d["floor"] < r["rate"] < d["ceiling"] for r in row["selected"])
    if n in (565,567,568,569,570,578,579):
        return (all(math.isclose(r["score"]-r["baseline_score"],r["gain"],abs_tol=1e-8) for r in row["observations"])
                and not row["activated"] and row["answer_key_sha256"] == d["answers"]["sha256"])
    if n == 566:
        return row["overall"] is None if row["unknown"] else 0 <= row["overall"] <= 1
    if n == 571:
        return row["groups"] == len(d["responses"]) and row["answers"]["synthesis"] == d["synthesis"]
    if n == 572:
        return len(read(root,extra[0]).encode()) == row["bytes"] <= d["max_bytes"]
    if n == 573:
        return len(row["candidates"]) <= d["limit"] and not row["memory_written"]
    if n == 574:
        return all(0 <= r["original_accuracy"] <= 1 for r in row["windows"])
    if n == 575:
        return row["champion_after"] == fingerprint(transform(d["champion"])) and bool(row["failures"])
    if n == 576:
        return (fingerprint(load(root,extra[0])) == row["chain"][-1]
                and fingerprint(load(root,extra[1])) == row["chain"][0] and not row["production_changed"])
    if n == 577:
        return 0 <= row["coverage"] <= 1 and ((row["selective_risk"] is None) == (row["coverage"] == 0))
    return row["adapter_storage_bytes"] == d["bytes_per_parameter"]*row["added_parameters"] and not row["weights_changed"]


def _paired_fixture(n, root):
    base = {"model":"model-a","prompt":"plain","procedure":"retry","language":"en","agent":"hive"}
    variants = {565:{"procedure":"verify"},567:{"prompt":"short"},568:{"procedure":"verify"},
                569:{"procedure":"verify","prompt":"short"},570:{"model":"model-b"},578:{"agent":"other"},
                579:{"language":"es","model":"model-b"}}
    cases = sample_cases()

    def arm(i, changes):
        return {**base,**changes,"id":"a"+str(i),"isolation":"local"+str(i),
                "runs":[{"case":case["id"],"output":case["expected"] if i or j else case["input"],
                         "calls":2,"tokens":300,"wall_ms":1000} for j,case in enumerate(cases)]}
    body = {"answers":fixture(root,"key",{"cases":cases}), "arms":[arm(0,{}),arm(1,variants[n])]}
    if n == 569:
        body["allowed"] = {"model":["model-a"],"prompt":["plain","short"],"procedure":["retry","verify"]}
        body["arms"].append(arm(2,{"prompt":"short"}))
    if n == 570:
        body["factor"] = "model"
    return body


def example(n, root):
    rule = {"id":"uppercase","params":{"strip":True,"case":"upper","collapse_ws":True}}
    unchanged = {"id":"identity","params":{}}
    cases = sample_cases()
    if n in (565,567,568,569,570,578,579):
        return _paired_fixture(n,root)
    if n in (561,573):
        runs = [{**r, "plan":sample_plan(),"trace":execute(sample_plan(),r["input"])} for r in cases]
        if n == 561:
            return {"approved_nonprivate":True,"reference":cases[0]["expected"],"trace":fixture(root,"trace",runs[0])}
        return {"approved_nonprivate":True,"history":fixture(root,"runs",{"runs":runs}),"limit":2}
    if n == 571:
        return {"answers":fixture(root,"key",{"reference":"Rose"}),"responses":[
                    {"id":str(i),"group":"g"+str(i),"value":value} for i,value in enumerate(["Rose","Rose","Lily"])],
                "selected":"0","synthesis":"Rose","retry":"Lily","retry_calls":3,"ensemble_calls":3}
    if n == 572:
        return {"recipe":rule,"holdout":fixture(root,"cases",{"cases":cases}),"model":"brief","max_bytes":400}
    if n in (575,576):
        champion, candidate = (rule, unchanged) if n == 575 else (unchanged,rule)
        gate = {"champion":fingerprint(transform(champion)), "candidate":fingerprint(transform(candidate)),"cases":cases}
        return {"scope":"local_draft","champion":champion,"candidate":candidate,"gate":fixture(root,"gate",gate),
                "draft_approved":True,"transition":"test_rollback"}
    return {
        562: {"recipe":rule,"modifiers":["red","blue"],"subjects":["rose","book"],"excluded":["red book"],"approved_nonprivate":True},
        563: {"domain":"labels","cases":[{"id":f"c{i}","group":f"g{i//2}","input":f"phrase {i}","expected":f"PHRASE {i}"}
                                         for i in range(16)]},
        564: {"model":"small","family":"labels","context":2048,"floor":.15,"ceiling":.85,"tasks":[
            {"id":str(i),"family":"labels","tokens":300,"correct":success,"attempts":10} for i,success in enumerate([1,5,9])]},
        566: {"candidate":"a","output":"Red rose","rubric":[{"id":"case","type":"exact","weight":3,"reference":"Red rose"},
              {"id":"tone","type":"human","weight":1,"reviewer":"reviewer"}]},
        574: {"windows":[{"date":"2026-01-01","champion":"v1","cases":[{"id":"a","expected":"A","output":"A"}]},
                         {"date":"2026-02-01","champion":"v2","cases":[{"id":"a","expected":"A","output":"A"},
                          {"id":"b","expected":"B","output":"B"}]}]},
        577: {"risk_ceiling":.2,"predictions":[{"id":str(i),"split":"calibration" if i < 3 else "holdout",
                 "confidence":v,"correct":v>.7} for i,v in enumerate([.3,.8,.9,.1,.35,.95])]},
        580: {"scope":"estimate_only","rank":4,"bytes_per_parameter":2,"adapter_byte_budget":5000,
              "layers":[{"id":"a","inputs":32,"outputs":64},{"id":"b","inputs":64,"outputs":48}]},
    }[n]


TOOLS = family(SPECS,render,example,verify)
