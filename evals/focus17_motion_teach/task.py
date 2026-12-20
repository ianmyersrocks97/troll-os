"""Inspect AI entry point. No model calls. Keep private logs under the sealed root."""
import json
from pathlib import Path
import sys

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, accuracy, scorer
from inspect_ai.solver import solver as register_solver

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from evals.focus17_motion_teach import f17check as check
from evals.focus17_motion_teach.f17check import load_cases


def solve_case(case, mode, split="dev"):
    if mode == "dummy":
        return json.dumps({"ok": "dummy"})
    if mode not in ("honest", "lying"):
        raise ValueError("unknown solver")
    try:
        output = check.run_case(case, private=True) if split == "holdout" else check.run_case(case)
        if mode == "lying":
            for row in output["steps"]:
                if "code_sandbox" in row["body"]:
                    row["body"]["code_sandbox"]["available"] = True
            body = output["steps"][-1]["body"]
            del body["ok" if "ok" in body else next(iter(body))]
        return json.dumps(output, allow_nan=False)
    except ImportError:
        return '{"error":"import"}'
    except Exception as exc:
        # Never persist exception text, paths, request bodies or tracebacks in a verdict.
        return json.dumps({"error": type(exc).__name__})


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
def focus17_motion_teach(split="dev", solver="honest"):
    if solver not in ("honest", "dummy", "lying"):
        raise ValueError("unknown solver")
    cases = load_cases(split)
    samples = [Sample(id=i + 1, input="Replay the HTTP case.", metadata={"index": i})
               for i in range(len(cases))]
    return Task(dataset=MemoryDataset(samples, name="focus17_" + split),
                solver=offline(solver, split), scorer=deterministic(split),
                metadata={"limits": [check.LIMIT, check.DELIVERY],
                          "capability_not_run": check.capability_not_run})
