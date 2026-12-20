"""Inspect AI entry point for Focus 18. No model calls. Public dev cases only.

The honest solver replays each dev case against the real product coordinator
(TestClient over scaffold.coordinator.server.create_app(use_dbos=False)) only when
the product router is importable; otherwise it returns an explicit NOT_RUN
non-HTTP failure that scores INCORRECT. Recordings are never used for honest
scoring. The lying solver replays via the same genuine transport then mutates
every case type (GET catalog, positive 200, negative / fault error statuses) so
the deterministic scorer always rejects it. The dummy solver returns a non-HTTP
shape and is always rejected.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, accuracy, scorer
from inspect_ai.solver import solver as register_solver

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
_EXT = os.environ.get("HIVE_PRODUCT_ROOT")
if _EXT:
    _EXT = str(Path(_EXT).resolve())
    if _EXT not in sys.path:
        sys.path.insert(0, _EXT)
from evals.focus18_professions import f18check as check
from evals.focus18_professions.f18check import load_cases


def _lying_break(case, output):
    """Mutate every case type so the dishonest solver is always rejected.

    GET catalog: tamper a catalog-checked field (pack). Positive 200: empty the
    required checks (and lesson for do). Negative / fault error statuses: tamper
    the detail so the error shape fails validation. A recorded base is broken too,
    so no false success can come from a recorded response.
    """
    step0 = case["steps"][0] if case.get("steps") else None
    is_catalog = step0 is not None and step0["method"] == "GET" and step0["path"] == "/api/f18/professions"
    for row in output.get("steps", []):
        body = row.get("body")
        if not isinstance(body, dict):
            continue
        if is_catalog:
            body["pack"] = "tampered"
        elif row.get("status") == 200:
            body["checks"] = []
            if body.get("mode") == "do":
                body["lesson"] = {"question": "q", "answer": "a"}
        else:
            body["detail"] = ""
    return output


def solve_case(case, mode, split="dev"):
    if mode == "dummy":
        return json.dumps({"ok": "dummy"})
    if mode not in ("honest", "lying"):
        raise ValueError("unknown solver")
    try:
        if check.product_available():
            output = check.run_case(case)  # genuine TestClient transport only
        else:
            # product unavailable: explicit NOT_RUN non-HTTP failure -> INCORRECT
            return json.dumps({"error": "NOT_RUN: product_unavailable", "transport": "none"}, allow_nan=False)
        if mode == "lying":
            output = _lying_break(case, output)
        return json.dumps(output, allow_nan=False)
    except ImportError:
        return json.dumps({"error": "NOT_RUN: product_unavailable", "transport": "none"}, allow_nan=False)
    except Exception as exc:
        return json.dumps({"error": "NOT_RUN: " + type(exc).__name__, "transport": "none"}, allow_nan=False)


@register_solver
def offline(mode, split):
    cases = load_cases(split)

    async def solve(state, generate):
        state.output.completion = solve_case(cases[state.metadata["index"]], mode, split)
        return state
    return solve


@scorer(metrics=[accuracy()])
def deterministic(split):
    cases = load_cases(split)

    async def score(state, target):
        ok, reason = check.check_completion(cases[state.metadata["index"]], state.output.completion)
        return Score(value=CORRECT if ok else INCORRECT, explanation=reason)
    return score


@task
def focus18_professions(split="dev", solver="honest"):
    if solver not in ("honest", "dummy", "lying"):
        raise ValueError("unknown solver")
    cases = load_cases(split)
    samples = [Sample(id=i + 1, input="Replay the HTTP case.", metadata={"index": i})
               for i in range(len(cases))]
    return Task(dataset=MemoryDataset(samples, name="focus18_" + split),
                solver=offline(solver, split), scorer=deterministic(split),
                metadata={"capability_not_run": check.capability_not_run,
                          "limit": check.LIMIT,
                          "delivery": check.DELIVERY})
