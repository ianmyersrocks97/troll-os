"""Focus 13 Everyday Suite Inspect AI Task (Audit B2 + Imp #8)."""
from __future__ import annotations

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import everydaycheck

try:
    from inspect_ai import Task, task
    from inspect_ai.dataset import MemoryDataset, Sample
    from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, scorer, stderr
    from inspect_ai.solver import TaskState, generate, system_message
    _HAS_INSPECT = True
except ImportError:  # pragma: no cover
    _HAS_INSPECT = False


def load_cases(split: str = "dev") -> list[dict]:
    path = HERE / "data" / f"{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


if _HAS_INSPECT:
    @scorer(metrics=[accuracy(), stderr()])
    def focus13_scorer():
        async def score(state: TaskState, target: Target):
            ok, reason = everydaycheck.check_completion(state.metadata["case"], state.output.completion)
            return Score(value=CORRECT if ok else INCORRECT, explanation=reason)
        return score

    @task
    def focus13_everyday(split: str = "dev"):
        cases = load_cases(split)
        samples = [
            Sample(
                id=c["id"],
                input=json.dumps({k: v for k, v in c.items() if k != "expected"}, sort_keys=True),
                target=json.dumps(c["expected"], sort_keys=True),
                metadata={"case": c},
            )
            for c in cases
        ]
        prompt = (
            "Evaluate the Focus 13 Everyday Suite security/functional/fault-injection case and return "
            "a JSON object matching the exact expected outcome keys (never a generic {\"pass\": true})."
        )
        return Task(
            dataset=MemoryDataset(samples, name=f"focus13_everyday_{split}"),
            solver=[system_message(prompt), generate()],
            scorer=focus13_scorer(),
        )
