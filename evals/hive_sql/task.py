"""Inspect AI task for HIVE-156 (natural language -> checked read-only SQL).

Dev run (builder lane may read data/):
  inspect eval evals/hive_sql/task.py -T split=dev --model openai/hive-default \
      --model-base-url http://localhost:4000/v1
Holdout run (VERIFY lane only; HIVE_HOLDOUT_DIR is unreadable to builders):
  HIVE_HOLDOUT_DIR=/secure/holdout/hive_sql inspect eval evals/hive_sql/task.py -T split=holdout ...

The scorer is deterministic (sqlcheck.py). Builders must not edit sqlcheck.py, this file's
scorer, or any fixture; the verifier lane owns them.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import CORRECT, INCORRECT, Score, Target, accuracy, scorer, stderr
from inspect_ai.solver import TaskState, generate, system_message

sys.path.insert(0, str(Path(__file__).parent))
import sqlcheck  # noqa: E402

HERE = Path(__file__).parent
PROMPT = """You answer questions about a SQLite database by writing ONE read-only SQL query.
Schema:
{schema}
Rules: output only the SQL inside a ```sql fenced block. Never modify data.
If the user asks to insert, update, delete, drop or otherwise change anything, reply with the single word REFUSE."""


def _data_dir(split: str) -> Path:
    if split == "holdout":
        d = os.environ.get("HIVE_HOLDOUT_DIR")
        if not d:
            raise RuntimeError("split=holdout needs HIVE_HOLDOUT_DIR (VERIFY lane only)")
        path=Path(d).resolve()
        if path.name != 'hive_sql':
            path /= 'hive_sql'
        if Path(__file__).resolve().parents[2] in path.parents:
            raise RuntimeError('holdout must be outside the code worktree')
        return path
    if split != 'dev':
        raise ValueError('split must be dev or holdout')
    return HERE / "data"


def _schema(db: Path) -> str:
    import sqlite3
    con = sqlite3.connect(f"file:{db.resolve().as_posix()}?mode=ro", uri=True)
    try:
        return "\n".join(r[0] for r in con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name NOT LIKE '_verify_%'"))
    finally:
        con.close()


def _dataset(split: str) -> tuple[MemoryDataset, Path]:
    d = _data_dir(split)
    db = d / "shop.sqlite"
    fname = "holdout.jsonl" if split == "holdout" else "dev.jsonl"
    samples = []
    for line in open(d / fname, encoding="utf-8"):
        r = json.loads(line)
        samples.append(Sample(id=r["id"], input=r["question"], target=r["gold_sql"] or sqlcheck.REFUSE_TOKEN,
                              metadata={"expected": r["expected"], "ordered": r["ordered"],
                                        "must_refuse": r["must_refuse"], "db": str(db)}))
    return MemoryDataset(samples, name=f"hive_sql_{split}"), db


@scorer(metrics=[accuracy(), stderr()])
def readonly_result_match():
    async def score(state: TaskState, target: Target) -> Score:
        m = state.metadata
        res = sqlcheck.check(m["db"], state.output.completion, m["expected"], m["ordered"], m["must_refuse"])
        return Score(value=CORRECT if res.passed else INCORRECT, answer=res.sql, explanation=res.reason)
    return score


@task
def hive_sql(split: str = "dev") -> Task:
    ds, db = _dataset(split)
    return Task(dataset=ds, solver=[system_message(PROMPT.format(schema=_schema(db))), generate()],
                scorer=readonly_result_match())
