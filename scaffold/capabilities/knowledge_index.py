"""Local knowledge retrieval, trace replay and bounded candidate experiments."""
from __future__ import annotations

from collections import Counter
from contextlib import closing
from datetime import date
import math
import re
import sqlite3
import statistics

from .core import Blocked
from .knowledge_base import (canonical, evidence, execute, family, fingerprint, fixture, run_recipe,
                             sample_cases, sample_plan, sha, steps, transform)
from .office_tools_data import _classifier
from .office_tools_sources import _evidence
from .office_tools_utilities import number
from .productivity_base import (digest, entries, input_text, integer, key, load, read, records, require, source, text, write)
from .productivity_personal import _selected

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"
SPECS = {
    421: ("index a text corpus|build a text search index", "SQLite FTS5 on selected UTF-8 files. Exact single terms and offsets. No background scan."),
    422: ("create document vectors|refresh a vector index", "Sparse CPU TF-IDF on the current selection. Refresh is an explicit rebuild with a change inventory."),
    423: ("find related memories|retrieve relevant notes", "Alias-aware TF-IDF on permitted, dated notes only. No global or agent memory access."),
    424: ("build a knowledge graph|link structured facts", "Typed snapshot projection of supplied records from one declared Store revision. No Store writes."),
    425: ("version a prompt|save a skill revision", "Append-only local prompt or skill archive with checksums. No activation or Git operations."),
    426: ("record a workflow trace|record an execution trace", "Reproducible local text-transform executions and linked event digests. No third-party agent invocation."),
    427: ("resume a workflow|run a workflow state machine", "Dependency-ordered approved text transforms with per-call step budgets, replay validation and manual resume."),
    428: ("answer a question from my documents|ask my local corpus", "Extractive answer with word-overlap threshold and document spans. Abstains if no qualifying sentence."),
    429: ("extract document facts|extract cited fields", "Exact labeled fields on explicitly selected text. Missing labels reported and duplicate labels rejected."),
    430: ("summarize a conversation|compress conversation notes", "Keep original turns under a word budget or extract up to 10 English sentence spans from one TXT or Markdown file. No private history lookup or invented prose."),
    431: ("train a small classifier|train a supervised classifier", "Numeric nearest-centroid candidate with explicit held-out rows and class metrics. No model deployment."),
    432: ("fit a low rank adapter|test a LoRA candidate", "Rank-one CPU fit to a built-in two-input linear layer only. No LLM training, downloaded weights or activation."),
    433: ("train a specialist adapter|calibrate model outputs", "Scalar affine calibration on local predictions, a separate holdout and explicit model version. No weight changes."),
    434: ("generate training examples|filter synthetic examples", "Checkable local text-transform examples only. Excludes duplicate and held-out inputs. Synthetic data ineligible for promotion."),
    435: ("evaluate factual grounding|score unsupported assertions", "Exact source quotes and manually labeled claim support. No semantic entailment or truth certification."),
    436: ("compare routing policies|evaluate route selection", "Replay matched-budget outcomes on fixed cases, preserving exact-task routing. No live router changes."),
    437: ("extract a reusable workflow|discover a workflow recipe", "Replay submitted text-transform histories against their checkpoints and check transfer to novel examples."),
    438: ("evaluate a learning experiment|test an improvement with rollback", "Isolated paired transform experiment with a supplied fixed holdout. No production promotion or self-modification."),
    439: ("combine specialist answers|vote on verified outputs", "Group-independent exact text votes validated by deterministic recipe replay. Ties abstain."),
    440: ("continue a local task loop|resume a pending goal", "One explicitly requested observation and bounded text-transform step at a time. Checkpoint file only. No unattended agent."),
}


def _docs(root, d):
    selected = _selected(d, "documents")
    require(len(selected) <= 60)
    result, size = [], 0
    for row in selected:
        path = source(root, row["file"], (".txt", ".md"), 50000)
        body = text(path.read_bytes().decode("utf-8"), 50000, multiline=True)
        size += len(body.encode())
        require(size <= 300_000)
        result.append({"id": key(row["id"]), "text": body, "sha256": digest(path)})
    return result


def _fts(root, d):
    docs = _docs(root, d)
    word = text(d["term"], 80)
    require(re.fullmatch(r"[a-zA-Z0-9]+", word), "Choose one letter or digit search term.")
    with closing(sqlite3.connect(":memory:")) as db:
        try:
            db.execute('CREATE VIRTUAL TABLE corpus USING fts5(id UNINDEXED,body,tokenize="unicode61 remove_diacritics 0")')
        except sqlite3.OperationalError:
            raise Blocked("This runtime needs the SQLite FTS5 module.") from None
        db.executemany("INSERT INTO corpus VALUES (?,?)", ((row["id"], row["text"]) for row in docs))
        db.commit()
        found = []
        for ident, body in db.execute("SELECT id, body FROM corpus WHERE corpus MATCH ? ORDER BY rank,id", ('"'+word+'"',)):
            hits = [{"start": m.start(), "end": m.end(), "quote": m.group()}
                    for m in re.finditer(r"(?<![^\W_])" + re.escape(word) + r"(?![^\W_])", body, re.I)]
            if hits:
                found.append({"id": ident, "spans": hits})
        return {"term": word, "hits": found, "sources": {r["id"]: r["sha256"] for r in docs}}, {"corpus.sqlite": db.serialize()}


def _vectors(n, d, root):
    from scaffold.learning.learned_router import _fit_tfidf, _tokenize, _vectorize_text
    skipped = []
    mapping = d.get("aliases", {})
    require(type(mapping) is dict and len(mapping) <= 200)
    mapping = {key(k).casefold(): key(v).casefold() for k,v in mapping.items()}

    def expand(raw):
        return " ".join(mapping.get(token, token) for token in _tokenize(raw))

    if n == 423:
        now = date.fromisoformat(d["as_of"])
        docs = []
        for row in _selected(d, "memories"):
            if row.get("authorized") is not True:
                raise Blocked("Select only memories explicitly authorized for this lookup.")
            if not date.fromisoformat(row["from"]) <= now < date.fromisoformat(row["expires"]) or row.get("revoked"):
                skipped.append(row["id"])
                continue
            body = text(row["text"], 4000, multiline=True)
            docs.append({"id": row["id"], "text": body, "sha256": sha(body.encode())})
        require(len(docs) <= 80)
        if not docs:
            return {"ranked": [], "excluded": skipped}, {}
    else:
        docs = _docs(root, d)
    corpus = [expand(row["text"]) for row in docs]
    require(0 < len(set(" ".join(corpus).split())) <= 4000, "Use a smaller vocabulary.")
    vocab, idf, vectors = _fit_tfidf(corpus)
    query = _vectorize_text(expand(text(d["query"], 180)), vocab, idf)
    ranking, index = [], {}
    for row, vector in zip(docs, vectors):
        score = math.fsum(v*q for v, q in zip(vector, query))
        index[row["id"]] = {"sha256": row["sha256"], "values": [[i,x] for i, x in enumerate(vector) if x]}
        if score > 0:
            ranking.append({"id": row["id"], "score": round(score, 9), "sha256": row["sha256"],
                            "excerpt": row["text"][:240]})
    ranking.sort(key=lambda item: (-item["score"], item["id"]))
    meta = {"ranked": ranking[:integer(d["limit"], 1, 50)], "excluded": skipped}
    if n == 423:
        return meta, {}
    old = evidence(root, d["previous"])["documents"] if "previous" in d else {}
    current = {"format": "tfidf-1", "vocabulary": vocab, "idf": idf, "documents": index}
    meta.update(changed=sorted(k for k in index if index[k]["sha256"] != old.get(k, {}).get("sha256")),
                removed=sorted(set(old)-set(index)), dimension=len(vocab))
    return meta, {"vectors.json": canonical(current)}


def _graph(d):
    origin, rev = key(d["store"]), integer(d["revision"], 1)
    vertices, outgoing = {}, {}
    for row in records(d["nodes"], "id type label store revision", 300, unique="id"):
        require(row["store"] == origin and integer(row["revision"], 1) == rev, "Mixing Store slices is unavailable.")
        vertices[row["id"]] = {"type": key(row["type"]), "label": text(row["label"], 120)}
        outgoing[row["id"]] = []
    allowed = {(key(r["subject"]), key(r["relation"]), key(r["object"]))
               for r in records(d["schema"], "subject relation object", 80)}
    edges = set()
    for edge in records(d["edges"], "subject relation object store revision", 500):
        lhs, rel, rhs = key(edge["subject"]), key(edge["relation"]), key(edge["object"])
        require(edge["store"] == origin and integer(edge["revision"], 1) == rev)
        require((vertices[lhs]["type"], rel, vertices[rhs]["type"]) in allowed)
        require((lhs, rel, rhs) not in edges)
        edges.add((lhs, rel, rhs))
        outgoing[lhs].append({"relation": rel, "target": rhs})
    return {"store": origin, "revision": rev, "nodes": vertices, "outgoing": outgoing, "edge_count": len(edges)}


def _library(d, root):
    history = evidence(root, d["previous"])["versions"] if "previous" in d else []
    ident, kind = key(d["id"]), d["kind"]
    require(kind in ("prompt", "skill"))
    last = None
    for i, old in enumerate(records(history, "id kind version text previous sha256", 100, empty=True), 1):
        require(old["id"] == ident and old["kind"] == kind and old["version"] == i and old["previous"] == last
                and old["sha256"] == fingerprint({k:v for k,v in old.items() if k != "sha256"}))
        last = old["sha256"]
    content = text(d["text"], 12000, multiline=True)
    require(not history or history[-1]["text"] != content, "This version is unchanged.")
    entry = {"id": ident, "kind": kind, "version": len(history)+1, "text": content, "previous": last}
    entry["sha256"] = fingerprint(entry)
    return {"versions": [*history, entry], "activated": False}, {f"version-{entry['version']}.txt": content}


def _run_trace(n, d, root):
    raw, plan = text(d["input"], 1800, multiline=True), steps(d["plan"])
    if n == 426:
        return execute(plan, raw), {}
    previous = evidence(root, d["previous"]) if "previous" in d else None
    done = 0
    if previous:
        done = len(entries(previous["events"], len(plan), empty=True))
        require(previous == execute(plan, raw, count=done), "The checkpoint does not replay under this workflow.")
    if n == 440:
        approved = {key(item) for item in entries(d["allowed"], 24)}
        if any(s["recipe"]["id"] not in approved for s in plan):
            raise Blocked("A planned transform is outside the selected allowlist.")
        budget = 1
    else:
        budget = integer(d["step_budget"], 1, 24)
    state = execute(plan, raw, count=min(len(plan), done+budget))
    file = f'checkpoint-{len(state["events"])}.json'
    return {"state": "paused" if state["remaining"] else "done", "completed": len(state["events"]),
            "advanced": len(state["events"]) - done, "result": state["result"], "background": False}, {file: canonical(state)}


def _answer(root, d):
    from scaffold.learning.learned_router import _tokenize
    ignore = {"where", "which", "when", "that", "have", "what", "this", "does", "are", "the", "how", "and"}
    tokens = {s for s in _tokenize(text(d["question"], 200)) if len(s) > 2 and s not in ignore}
    minimum = integer(d["minimum_terms"], 1, 12)
    candidates = []
    for row in _docs(root, d):
        for match in re.finditer(r"[^.!?\n]+[.!?]?", row["text"]):
            span = match.group().strip()
            hits = sorted(tokens & set(_tokenize(span)))
            if len(hits) < minimum or len(span) > 1200:
                continue
            start = row["text"].index(span, match.start())
            candidates.append({"answer": span, "source": row["id"], "start": start, "end": start + len(span),
                               "sha256": row["sha256"], "matched": hits})
    best = max(candidates, key=lambda r: len(r["matched"]), default=None)
    return {"quote": best, "abstained": best is None}


def _summary(d):
    from scaffold.docs_pipeline.local_summary import extractive_summary_contract
    budget = integer(d["max_words"], 8, 2000)
    turns = records(d["turns"], "id text", 120, unique="id")
    required = {key(value) for value in entries(d["required_ids"], 120, empty=True)}
    require(required <= {r["id"] for r in turns})
    chosen = {}
    for turn in sorted(reversed(turns), key=lambda r: r["id"] not in required):
        raw = text(turn["text"], 4000, multiline=True)
        if turn["id"] in required:
            quote = raw
        else:
            brief = extractive_summary_contract(raw, max_sentences=1, max_chars=360)
            if not brief["ok"]:
                continue
            quote = brief["summary"]
        if len(quote.split()) <= budget:
            chosen[turn["id"]] = quote
            budget -= len(quote.split())
    require(required <= set(chosen), "The required turns exceed the word budget. Raise the budget or narrow the selection.")
    kept = [{"id": r["id"], "text": chosen[r["id"]]} for r in turns if r["id"] in chosen]
    require(kept, "No turn fits the word budget.")
    return {"retained": kept, "words": d["max_words"]-budget, "source_words": sum(len(t["text"].split()) for t in turns)}


def _selected_summary(root, d):
    from scaffold.docs_pipeline.local_summary import extractive_summary_contract
    require(set(d) == {"source", "max_sentences"})
    raw = input_text(root, d["source"], maximum=120_000)
    count = integer(d["max_sentences"], 1, 10)
    summary = extractive_summary_contract(raw, max_sentences=count, max_chars=6000)
    require(summary["ok"], "Use shorter sentences. No complete excerpt fit the 6,000-character limit.")
    offsets = []
    start = len(raw) - len(raw.lstrip())
    # Use the same boundaries as the extractor. A repeated sentence still
    # points to the selected occurrence, including after CRLF separators.
    for match in re.finditer(r"(?<=[.!?])\s+", raw):
        offsets.append((start, match.start()))
        start = match.end()
    offsets.append((start, len(raw.rstrip())))
    excerpts = []
    for i in summary["source_indices"]:
        begin, end = offsets[i]
        excerpts.append({"sentence": i + 1, "start": begin, "end": end, "quote": raw[begin:end]})
    require(" ".join(x["quote"] for x in excerpts) == summary["summary"])
    result = {"excerpts": excerpts, "source_sha256": digest(source(root, d["source"])),
              "offset_unit": "decoded characters", "method": "extractive"}
    return result, {"excerpts.txt": "\n\n".join(x["quote"] for x in excerpts)}


def _classification(d):
    result = _classifier(d)
    labels = set(result["model"])
    require(all(row["actual"] in labels for row in result["holdout"]))
    report = {}
    for label in sorted(labels):
        tp = sum(p["predicted"] == label == p["actual"] for p in result["holdout"])
        true = sum(p["actual"] == label for p in result["holdout"])
        predicted = sum(p["predicted"] == label for p in result["holdout"])
        report[label] = {"support": true, "recall": tp / true if true else None, "precision": tp / predicted if predicted else None}
    return {**result, "class_metrics": report, "split_sha256": fingerprint(sorted(d["test_ids"])), "deployed": False}


def _linear_adapter(d):
    """Fit a rank-one residual to an immutable identity layer, using independent input pairs."""
    if d["base"] != "identity-linear-2" or d.get("weights") is not None or d["rank"] != 1:
        raise Blocked("Only the built-in two-input identity layer accepts this offline rank-one recipe.")
    integer(d["rank"], 1, 1)
    import numpy as np
    train = records(d["train_rows"], "x y", 200)
    test = records(d["holdout"], "x y", 100)
    require(len(train) >= 3 and len(test) >= 2)
    seen = set()
    for row in train + test:
        for col in ("x", "y"):
            values = entries(row[col], 2)
            require(len(values) == 2)
            for v in values:
                number(v, -100, 100)
        require(tuple(row["x"]) not in seen, "Training and held-out inputs must be distinct.")
        seen.add(tuple(row["x"]))
    x, y, xt, yt = [np.array([r[k] for r in data], dtype=float) for data in (train,test) for k in ("x","y")]
    require(np.linalg.cond(x) < 1000, "The training vectors must span two independent directions.")
    # Reduced-rank least squares on the residual. The base remains an identity map.
    residual = y - x
    fitted = x @ np.linalg.lstsq(x, residual, rcond=None)[0]
    _, _, right = np.linalg.svd(fitted, full_matrices=False)
    b = right[:1]
    if b[0, np.argmax(np.abs(b[0]))] < 0:
        b = -b
    a = np.linalg.lstsq(x, residual @ b.T, rcond=None)[0]
    prediction = xt + (xt @ a) @ b
    return {"base": "identity-linear-2", "rank": 1, "a": a.tolist(), "b": b.tolist(),
            "fit_count": len(train), "holdout_count": len(test), "adapter_bytes": a.nbytes+b.nbytes,
            "base_mse": float(np.mean((xt-yt)**2)), "candidate_mse": float(np.mean((prediction-yt)**2)),
            "holdout_sha256": fingerprint(test), "activated": False}


def _calibrate(d):
    train = records(d["train_rows"], "id predicted actual", 500, unique="id")
    test = records(d["holdout"], "id predicted actual", 500, unique="id")
    require(not {r["id"] for r in train}.intersection(r["id"] for r in test) and len(train) >= 3)
    for row in train+test:
        number(row["predicted"])
        number(row["actual"])
    predicted = [r["predicted"] for r in train]
    require(len(set(predicted)) >= 2)
    fit = statistics.linear_regression(predicted, [r["actual"] for r in train])
    rows = []
    for row in test:
        updated = fit.slope * row["predicted"] + fit.intercept
        rows.append({"id": row["id"], "original_error": abs(row["predicted"] - row["actual"]),
                     "adapted_error": abs(updated-row["actual"])})
    return {"model": key(d["model"]), "version": key(d["version"]), "scale": fit.slope, "offset": fit.intercept,
            "holdout": rows, "regressions": [r["id"] for r in rows if r["adapted_error"] > r["original_error"]+1e-9],
            "activated": False}


def _generate(d):
    recipe = transform(d["recipe"])
    exclusions = {text(v, 220).strip().casefold() for v in entries(d["excluded_inputs"], 1000, empty=True)}
    rows, seen = [], set()
    removed = {"excluded": 0, "duplicates": 0}
    for seed in entries(d["seeds"], 200):
        seed = text(seed, 150)
        value = seed.strip().casefold()
        if value in exclusions:
            removed["excluded"] += 1
            continue
        if value in seen:
            removed["duplicates"] += 1
            continue
        seen.add(value)
        for variation in ("  " + seed + " ", seed.upper(), seed.lower()):
            answer = run_recipe(recipe, variation)
            sample = {"input": variation, "expected": answer, "source_sha256": sha(seed.encode())}
            if not any(r["input"] == variation for r in rows):
                rows.append(sample)
    return {"recipe": recipe, "examples": rows, "removed": removed, "provenance": "synthetic", "promotion_eligible": False}


def _ground(d):
    references = {r["id"]: text(r["body"], 25000, multiline=True)
                  for r in records(d["sources"], "id body", 80, unique="id")}
    rows = []
    for r in records(d["claims"], "id source quote supported", 300, unique="id"):
        body, quote = references[r["source"]], text(r["quote"], 600, multiline=True)
        start = body.find(quote)
        require(type(r["supported"]) is bool)
        rows.append({"id": r["id"], "supported_label": r["supported"], "has_exact_quote": start >= 0,
                     "source": r["source"], "span": [start, start+len(quote)] if start >= 0 else None})
    flags = sum(not r["has_exact_quote"] for r in rows)
    errors = sum(not r["supported_label"] for r in rows)
    found = sum(not r["supported_label"] and not r["has_exact_quote"] for r in rows)
    return {"claims": rows, "flags": flags, "error_precision": found/flags if flags else None,
            "error_recall": found/errors if errors else None}


def _route(d):
    from scaffold.learning.trial_comparator import compare_against_null_arm
    dev, test = {}, []
    rows = records(d["observations"], "id family split exact original routes", 400, unique="id")
    for row in rows:
        family = key(row["family"])
        require(type(row["exact"]) is bool and row["split"] in ("dev", "holdout"))
        routes = records(row["routes"], "id passed units", 12, unique="id")
        require(all(type(r["passed"]) is bool for r in routes)
                and len({integer(r["units"], 1, 1_000_000) for r in routes}) == 1)
        require(row["original"] in {r["id"] for r in routes})
        if row["exact"]:
            require(row["original"] == "zero_model")
        if row["split"] == "dev" and not row["exact"]:
            group = dev.setdefault(family, {})
            require(not group or set(group) == {r["id"] for r in routes})
            for r in routes:
                group.setdefault(r["id"], []).append(int(r["passed"]))
        if row["split"] == "holdout":
            test.append(row)
    require(dev and test)
    policy = {k: min(scores, key=lambda r: (-statistics.fmean(scores[r]),r)) for k,scores in dev.items()}
    baseline, candidate, record = [], [], []
    for row in test:
        options = {r["id"]: r for r in row["routes"]}
        choice = "zero_model" if row["exact"] else policy[row["family"]]
        for dst, label in ((baseline, row["original"]), (candidate, choice)):
            dst.append({"case_id": row["id"], "passed": options[label]["passed"]})
        record.append({"case": row["id"], "choice": choice, "exact": row["exact"]})
    comparison = compare_against_null_arm(candidate, baseline)
    return {"policy": policy, "decisions": record, "gain": comparison["delta_pass_rate"],
            "regressions": comparison["regressions"], "activated": False}


def _discover(d, root):
    history = evidence(root, d["history"])
    grouped, old_inputs = {}, set()
    for row in records(history["runs"], "input plan trace expected", 100):
        require(row["input"].strip().casefold() not in old_inputs, "Repeated traces are not independent.")
        plan = steps(row["plan"])
        result = execute(plan, row["input"])
        require(result == row["trace"] and result["result"] == row["expected"],
                "A historical result did not reproduce.")
        old_inputs.add(row["input"].strip().casefold())
        grouped.setdefault(fingerprint(plan), []).append(plan)
    chosen = min(grouped, key=lambda k: (-len(grouped[k]), k))
    require(len(grouped[chosen]) >= 2, "A reusable candidate needs two independent successful traces.")
    plan = grouped[chosen][0]
    checks = []
    for case in records(d["transfer"], "id input expected", 30, unique="id"):
        require(case["input"].strip().casefold() not in old_inputs)
        result = execute(plan, case["input"])
        checks.append({"id": case["id"], "passed": result["result"] == case["expected"]})
    return {"plan": plan, "matching_traces": len(grouped[chosen]), "transfer": checks, "activated": False}


def _experiment(d, root):
    from scaffold.learning.trial_comparator import compare_against_null_arm
    cases = records(evidence(root, d["holdout"])["cases"], "id input expected", 100, unique="id")
    baseline, candidate = transform(d["base"]), transform(d["candidate"])
    runs = [[{"case_id": r["id"], "passed": run_recipe(recipe, r["input"]) == text(r["expected"], 2048, multiline=True)}
             for r in cases] for recipe in (baseline, candidate)]
    comp = compare_against_null_arm(runs[1], runs[0])
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE selected (recipe TEXT NOT NULL)")
        db.execute("INSERT INTO selected VALUES (?)", (fingerprint(baseline),))
        db.commit()
        db.execute("UPDATE selected SET recipe=?", (fingerprint(candidate),))
        require(db.execute("SELECT recipe FROM selected").fetchone()[0] == fingerprint(candidate))
        db.rollback()
        after = db.execute("SELECT recipe FROM selected").fetchone()[0]
    return {"gain": comp["delta_pass_rate"], "regressions": comp["regressions"], "holdout_sha256": d["holdout"]["sha256"],
            "after_rollback": after, "restored": after == fingerprint(baseline), "promoted": False}


def _vote(d):
    results = records(d["outputs"], "id group recipe value", 20, unique="id")
    groups = {key(row["group"]) for row in results}
    require(2 <= len(groups) == len(results), "Each vote needs a distinct group.")
    votes, failures = Counter(), []
    for row in results:
        if run_recipe(row["recipe"], d["input"]) == row["value"]:
            votes[row["value"]] += 1
        else:
            failures.append(row["id"])
    winner = next((k for k, v in votes.items() if 2*v > len(results)), None)
    return {"selected": winner, "abstained": winner is None, "disagreement": len(votes)>1,
            "votes": dict(votes), "failed_verification": failures}


def render(n, d, root):
    if n == 421:
        return _fts(root, d)
    if n in (422, 423):
        return _vectors(n, d, root)
    if n == 425:
        return _library(d, root)
    if n in (426, 427, 440):
        return _run_trace(n, d, root)
    if n == 428:
        return _answer(root, d), {}
    if n == 429:
        labels = [text(x, 80) for x in entries(d["fields"], 20)]
        require(len(set(k.casefold() for k in labels)) == len(labels))
        facts = [{"id": r["id"], "sha256": r["sha256"], "facts": _evidence(r["text"], labels)} for r in _docs(root, d)]
        return {"documents": facts}, {}
    if n == 437:
        return _discover(d, root), {}
    if n == 430 and "source" in d:
        return _selected_summary(root, d)
    if n == 438:
        return _experiment(d, root), {}
    handler = {424: _graph, 430: _summary, 431: _classification, 432: _linear_adapter, 433: _calibrate,
               434: _generate, 435: _ground, 436: _route, 439: _vote}[n]
    return handler(d), {}


def verify(n, d, row, extra, root):
    if n == 421:
        docs = {x["id"]: x["text"] for x in _docs(root, d)}
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(source(root, extra[0]).read_bytes())
            require(dict(db.execute("SELECT id,body FROM corpus")) == docs)
        return all(docs[h["id"]][s["start"]:s["end"]].casefold() == d["term"].casefold()
                   for h in row["hits"] for s in h["spans"])
    if n in (422, 423):
        if n == 422:
            index = load(root, extra[0])
            for document in index["documents"].values():
                if document["values"]:
                    require(math.isclose(sum(v*v for _, v in document["values"]), 1.0))
        return all(r["id"] in d["selected_ids"] and r["id"] not in row["excluded"] and 0 <= r["score"] <= 1
                   for r in row["ranked"])
    if n == 424:
        return sum(map(len, row["outgoing"].values())) == len(d["edges"]) == row["edge_count"]
    if n == 425:
        return read(root, extra[0]) == row["versions"][-1]["text"] == d["text"] and not row["activated"]
    if n in (426, 427, 440):
        trace = row if n == 426 else load(root, extra[0])
        for event in trace["events"]:
            require(fingerprint({k:v for k,v in event.items() if k != "hash"}) == event["hash"])
        return trace["events"][-1]["hash"] == trace["checkpoint"] and len(trace["events"])+trace["remaining"] == len(d["plan"])
    if n == 428:
        answer = row["quote"]
        if answer is None:
            return row["abstained"]
        docs = {x["id"]: x["text"] for x in _docs(root, d)}
        return docs[answer["source"]][answer["start"]:answer["end"]] == answer["answer"]
    if n == 429:
        docs = {x["id"]: x["text"] for x in _docs(root, d)}
        return all(docs[r["id"]][v["start"]:v["end"]] == v["quote"]
                   for r in row["documents"] for v in r["facts"].values() if v)
    if n == 430:
        if "source" in d:
            raw = input_text(root, d["source"])
            return (0 < len(row["excerpts"]) <= d["max_sentences"] and
                    all(raw[x["start"]:x["end"]] == x["quote"] for x in row["excerpts"]) and
                    read(root, extra[0]) == "\n\n".join(x["quote"] for x in row["excerpts"]))
        return row["words"] <= d["max_words"] and set(d["required_ids"]) <= {x["id"] for x in row["retained"]}
    if n == 431:
        return sum(s["support"] for s in row["class_metrics"].values()) == len(d["test_ids"]) and not row["deployed"]
    if n == 432:
        errors = []
        for item in d["holdout"]:
            delta = sum(x*a[0] for x, a in zip(item["x"], row["a"]))
            errors.extend((x + delta*b-y)**2 for x, b, y in zip(item["x"], row["b"][0], item["y"]))
        return math.isclose(statistics.fmean(errors), row["candidate_mse"], abs_tol=1e-9) and not row["activated"]
    if n == 433:
        return {x["id"] for x in row["holdout"]} == {x["id"] for x in d["holdout"]} and not row["activated"]
    if n == 434:
        return all(run_recipe(d["recipe"], r["input"]) == r["expected"] for r in row["examples"]) and not row["promotion_eligible"]
    if n == 435:
        return row["flags"] == sum(not r["has_exact_quote"] for r in row["claims"])
    if n == 436:
        return all(not r["exact"] or r["choice"] == "zero_model" for r in row["decisions"]) and not row["activated"]
    if n == 437:
        return row["matching_traces"] >= 2 and len(row["transfer"]) == len(d["transfer"]) and not row["activated"]
    if n == 438:
        return row["restored"] and not row["promoted"] and row["after_rollback"] == fingerprint(transform(d["base"]))
    return sum(row["votes"].values()) + len(row["failed_verification"]) == len(d["outputs"])


def example(n, root):
    if n in (421, 422, 428, 429):
        docs = [{"id": name, "file": write(root, name + ".txt", body)} for name, body in [
            ("a", "The rose garden opens at noon.\nColor: red"), ("b", "The sketch class starts at nine.\nColor: blue")]]
        request = {"documents": docs, "selected_ids": ["a", "b"]}
        request.update({421: {"term": "rose"}, 422: {"query": "rose garden", "limit": 2},
                        428: {"question": "When does the rose garden open?", "minimum_terms": 2},
                        429: {"fields": ["Color", "Size"]}}[n])
        return request
    if n == 423:
        memory = {"authorized": True, "from": "2026-01-01", "expires": "2027-01-01"}
        return {"selected_ids": ["current", "old"], "as_of": "2026-02-12", "query": "flower", "limit": 3,
                "aliases": {"flower": "rose"}, "memories": [
                    {**memory, "id": "old", "text": "Rose at noon", "expires": "2026-02-11"},
                    {**memory, "id": "current", "text": "Rose garden at one"}]}
    if n == 424:
        origin = {"store": "sample", "revision": 8}
        return {**origin, "nodes": [{**origin, "id": "a", "type": "place", "label": "Garden"},
                                    {**origin, "id": "b", "type": "plant", "label": "Rose"}],
                "edges": [{**origin, "subject": "a", "relation": "contains", "object": "b"}],
                "schema": [{"subject": "place", "relation": "contains", "object": "plant"}]}
    recipe = {"id": "clean", "params": {"strip": True, "collapse_ws": True, "case": "upper"}}
    if n in (426, 427, 440):
        plan, raw = sample_plan(), sample_cases()[0]["input"]
        d = {"plan": plan, "input": raw}
        if n == 427:
            d.update(previous=fixture(root, "prior", execute(plan, raw, count=1)), step_budget=1)
        if n == 440:
            d.update(allowed=["spaces", "capitalize"])
        return d
    if n == 436:
        return {"observations": [{"id": "c"+str(i), "family": "labels", "split": split, "exact": i == 3,
                 "original": "zero_model", "routes": [{"id": "zero_model", "passed": i == 3, "units": 10},
                                                     {"id": "reader", "passed": True, "units": 10}]}
                for i, split in enumerate(["dev", "dev", "holdout", "holdout"])]}
    if n == 437:
        cases = sample_cases()
        runs = [{**c, "plan": sample_plan(), "trace": execute(sample_plan(), c["input"])} for c in cases[:2]]
        return {"history": fixture(root, "history", {"runs": runs}), "transfer": cases[2:]}
    if n == 438:
        return {"base": {"id": "basic", "params": {}}, "candidate": recipe,
                "holdout": fixture(root, "holdout", {"cases": sample_cases()})}
    return {
        425: {"id": "summarize", "kind": "prompt", "text": "List the three main points with quotations."},
        430: {"max_words": 10, "required_ids": ["start"], "turns": [{"id": "start", "text": "Use a red rose."},
                 {"id": "other", "text": "Draft a larger illustration."}, {"id": "end", "text": "Use fourteen petals."}]},
        431: {"rows": [{"id": "s"+str(i), "x": [i, i*3], "label": "low" if i < 4 else "high"} for i in range(8)],
              "test_ids": ["s1", "s6"]},
        432: {"base": "identity-linear-2", "rank": 1, "train_rows": [{"x": [x,y], "y": [2*x,y+x]} for x,y in [(1,0),(0,1),(2,1),(-1,2)]],
              "holdout": [{"x": [x,y], "y": [2*x,y+x]} for x,y in [(4,1),(3,-1)]]},
        433: {"model": "sample", "version": "v1", "train_rows": [
                  {"id": str(i), "predicted": i, "actual": 2*i+1} for i in range(4)],
              "holdout": [{"id": "h", "predicted": 5, "actual": 11}]},
        434: {"recipe": recipe, "seeds": ["orange", "apple", "orange", "pear"], "excluded_inputs": ["pear"]},
        435: {"sources": [{"id": "a", "body": "The event starts at noon."}], "claims": [
            {"id": "c1", "source": "a", "quote": "starts at noon", "supported": True},
            {"id": "c2", "source": "a", "quote": "starts at ten", "supported": False}]},
        439: {"input": " Red  rose ", "outputs": [
            {"id": "a", "group": "one", "recipe": recipe, "value": "RED ROSE"},
            {"id": "b", "group": "two", "recipe": recipe, "value": "RED ROSE"},
            {"id": "c", "group": "three", "recipe": {"id": "lower", "params": {"case": "lower", "strip": True}},
             "value": "red  rose"}]},
    }[n]


TOOLS = family(SPECS, render, example, verify)
