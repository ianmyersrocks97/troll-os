"""Focus 16 Game Forge & 3D Pipeline Inspect AI Task."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for p in (str(REPO_ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import gamecheck

try:
    from inspect_ai import Task, task
    from inspect_ai.dataset import MemoryDataset, Sample
    from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, scorer, stderr
    from inspect_ai.solver import TaskState, generate, system_message
    _HAS_INSPECT = True
except ImportError:  # pragma: no cover
    _HAS_INSPECT = False


def load_cases(split: str = "dev") -> list[dict]:
    if split == "holdout" and "HIVE_HOLDOUT_DIR" in os.environ:
        raw_dir = os.environ["HIVE_HOLDOUT_DIR"]
        holdout_dir = raw_dir.strip()
        if not holdout_dir:
            raise ValueError("HIVE_HOLDOUT_DIR is set but empty/whitespace")
        ext_path = Path(holdout_dir) / "focus16_game_forge" / "holdout.jsonl"
        if not ext_path.is_file():
            raise FileNotFoundError(
                f"HIVE_HOLDOUT_DIR is set ({holdout_dir!r}) but missing required holdout file: {ext_path}"
            )
        return [json.loads(line) for line in ext_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    path = HERE / "data" / f"{split}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


if _HAS_INSPECT:
    @scorer(metrics=[accuracy(), stderr()])
    def focus16_scorer():
        async def score(state: TaskState, target: Target):
            ok, reason = gamecheck.check_completion(state.metadata["case"], state.output.completion)
            return Score(value=CORRECT if ok else INCORRECT, explanation=reason)
        return score

    @task
    def focus16_game_forge(split: str = "dev"):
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
        prompt = "Return the exact expected JSON outcome object for this Focus 16 Game Forge & 3D Pipeline case."
        return Task(
            dataset=MemoryDataset(samples, name=f"focus16_game_forge_{split}"),
            solver=[system_message(prompt), generate()],
            scorer=focus16_scorer(),
        )
