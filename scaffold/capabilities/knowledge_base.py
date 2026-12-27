"""Evidence-only helpers for isolated knowledge jobs. No production grants or policy writes."""
from __future__ import annotations

from functools import partial
import hashlib
import json
from pathlib import Path

from .core import Blocked
from .productivity_base import (digest, entries, key, load, records, report, require, source,
                                text, tools, write)

HANDSFREE_LEVEL = "H1"
DATA_CLASS_MAX = "P0"


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fingerprint(data):
    return sha(canonical(data))


def evidence(root, ref):
    require(type(ref) is dict and set(ref) == {"file", "sha256"})
    path = source(root, ref["file"], (".json",))
    require(digest(path) == ref["sha256"], "Evidence differs from the selected receipt.")
    return load(root, ref["file"])


def fixture(root, stem, data):
    name = report(root, stem, data)
    return {"file": name, "sha256": digest(Path(root) / name)}


def restrict(d):
    for flag in ("apply", "activate", "promote", "deploy", "production", "install", "background", "auto",
                 "autonomous", "gpu", "watch", "external", "schedule", "broadcast", "release", "checkout",
                 "credentials", "grant", "provider", "download", "online", "persistent", "privileged"):
        if flag in d and d[flag] is not False:
            raise Blocked("Only local evidence and staged artifacts are available. Live effects require their own authorization.")


def transform(raw):
    from scaffold.learning.compounding_harness import TransformRecipe
    require(isinstance(raw, dict) and set(raw) <= {"id", "params"})
    recipe = TransformRecipe(recipe_id=key(raw["id"]), params=raw["params"])
    return {"id": recipe.recipe_id, "params": dict(recipe.params)}


def run_recipe(recipe, raw):
    from scaffold.learning.compounding_harness import TransformRecipe
    rule = transform(recipe)
    result = TransformRecipe(params=rule["params"]).apply(text(raw, 2048, multiline=True))
    return text(result, 4096, multiline=True)


def steps(plan):
    tasks = records(plan, "id recipe needs", 24, unique="id")
    all_ids = {step["id"] for step in tasks}
    normalized = []
    for step in tasks:
        refs = [key(s) for s in entries(step["needs"], 8, empty=True)]
        require(len(set(refs)) == len(refs) and set(refs) <= all_ids)
        normalized.append({"id": step["id"], "recipe": transform(step["recipe"]), "needs": refs})
    ordered, done = [], set()
    while len(done) < len(all_ids):
        ready = [t for t in normalized if t["id"] not in done and set(t["needs"]) <= done]
        require(ready, "The workflow contains a dependency cycle.")
        for item in ready:
            done.add(item["id"])
            ordered.append(item)
    return ordered


def execute(plan, raw, *, count=None):
    ordered = steps(plan)
    state, events, previous = {}, [], fingerprint({"input": raw, "plan": ordered})
    for i, step in enumerate(ordered[:count]):
        value = "\n".join(state[k] for k in step["needs"]) if step["needs"] else raw
        result = run_recipe(step["recipe"], value)
        event = {"index": i, "step": step["id"], "recipe": fingerprint(step["recipe"]),
                 "input": sha(value.encode()), "output": sha(result.encode()), "previous": previous}
        previous = fingerprint(event)
        events.append({**event, "hash": previous})
        state[step["id"]] = result
    remaining = len(ordered) - len(events)
    return {"events": events, "checkpoint": previous, "remaining": remaining,
            "result": state[ordered[-1]["id"]] if not remaining else None}


def sample_plan():
    return [{"id": "clean", "needs": [], "recipe": {"id": "spaces", "params": {"strip": True, "collapse_ws": True}}},
            {"id": "caps", "needs": ["clean"], "recipe": {"id": "capitalize", "params": {"case": "upper"}}}]


def sample_cases():
    return [{"id": "garden", "input": "  red  rose ", "expected": "RED ROSE"},
            {"id": "paint", "input": " dark  blue", "expected": "DARK BLUE"},
            {"id": "food", "input": "small apple ", "expected": "SMALL APPLE"}]


def _artifact_files(prefix, n, data):
    info, extra = data
    return {f"{prefix}-{n}.json": json.dumps(info, ensure_ascii=False, allow_nan=False, indent=2) + "\n", **extra}


def _inputs(n, d, root):
    restrict(d)
    if "dataset_files" in d:
        from .knowledge_language_data import resolve
        d = resolve(n, d, root)
        restrict(d)
    return d


def _operation(render, prefix, n, d, root):
    d = _inputs(n, d, root)
    files = _artifact_files(prefix, n, render(n, d, root))
    return {"files": [write(root, name, body) for name, body in files.items()]}


def _verify(render, check, prefix, n, d, out, root):
    d = _inputs(n, d, root)
    expected = _artifact_files(prefix, n, render(n, d, root))
    if out["files"] != list(expected):
        return False
    for filename, content in expected.items():
        raw = content if type(content) is bytes else content.encode("utf-8")
        if sha(raw) != out["sha256"][filename]:
            return False
    return check(n, d, load(root, out["files"][0]), out["files"][1:], root)


def family(specs, render, example, check, *, prefix="knowledge"):
    """Require a completely reproducible execution plus a semantic check specific to the operation."""
    return tools(specs, partial(_operation, render, prefix), example, partial(_verify, render, check, prefix))
