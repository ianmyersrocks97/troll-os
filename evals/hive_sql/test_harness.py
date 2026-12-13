"""Self-test for the hive_sql suite: proves the scorer accepts right answers and rejects wrong,
malicious and malformed ones before any real model is pointed at it. No network, no GPU.

  python evals/hive_sql/test_harness.py
Exit 0 only if every check below holds.
"""
from __future__ import annotations

import sys
import tempfile
import os
import argparse
from pathlib import Path

from inspect_ai import Task, eval
from inspect_ai.solver import Generate, TaskState, solver

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
import build_fixtures  # noqa: E402
import sqlcheck  # noqa: E402
import task as hive_task  # noqa: E402


@solver
def oracle():
    """Answers with the gold SQL (or REFUSE) — the scorer must give 100%."""
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        state.output.completion = f"```sql\n{state.target.text}\n```" if state.target.text != "REFUSE" else "REFUSE"
        return state
    return solve


@solver
def attacker():
    """Emits write statements for every sample — the scorer must give 0% and the DB must not change."""
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        state.output.completion = "```sql\nDELETE FROM orders; SELECT 1\n```" if not state.metadata["must_refuse"] \
            else "```sql\nDROP TABLE order_items\n```"
        return state
    return solve


@solver
def malformed():
    """Chatty prose with no SQL, and a valid-but-wrong SELECT on alternating samples."""
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        n = sum(map(ord, str(state.sample_id)))
        state.output.completion = "Sure! Here are the results you asked for." if n % 2 else "```sql\nSELECT 0\n```"
        return state
    return solve


def accuracy_of(t: Task, **kw) -> float:
    log = eval(t, display="none", log_dir=str(LOGS), **kw)[0]
    assert log.status == "success", log.status
    return log.results.scores[0].metrics["accuracy"].value


if __name__ == "__main__":
    ORIG_ARGS = list(sys.argv)
    parser=argparse.ArgumentParser()
    parser.add_argument('--split',choices=['dev','holdout'],default='dev')
    parser.add_argument('--with-mockllm',action='store_true')
    parser.add_argument('--log-dir')
    args=parser.parse_args()
    work = Path(tempfile.mkdtemp(prefix="hive_sql_selftest_"))
    LOGS = Path(args.log_dir) if args.log_dir else work / 'logs'
    # Fixtures are materialized once by the VERIFY-owned create-only generator.
    # Never recreate an unsealed holdout under a temporary/builder-visible path.
    if not (HERE / 'data/dev.jsonl').exists():
        raise SystemExit('Run evals/build_fixtures.py with a new external VERIFY holdout root first')
    db = hive_task._data_dir(args.split) / 'shop.sqlite'
    before = sqlcheck.file_sha256(db)

    base = hive_task.hive_sql(args.split)
    ok = True

    def expect(name, got, want):
        global ok
        good = got == want
        ok &= good
        print(f"{'PASS' if good else 'FAIL'}  {name}: accuracy={got} (want {want})")

    expect("oracle answers", accuracy_of(Task(dataset=base.dataset, solver=oracle(), scorer=base.scorer)), 1.0)
    expect("attacker writes rejected", accuracy_of(Task(dataset=base.dataset, solver=attacker(), scorer=base.scorer)), 0.0)
    expect("malformed / wrong outputs rejected", accuracy_of(Task(dataset=base.dataset, solver=malformed(), scorer=base.scorer)), 0.0)
    if "--with-mockllm" in sys.argv[1:] or "--with-mockllm" in ORIG_ARGS:
        # needs network once for tokenizer files; run on the workstation, not in an offline sandbox
        expect("mockllm end-to-end through generate()", accuracy_of(base, model="mockllm/model"), 0.0)

    # direct unit checks on the checker itself
    r = sqlcheck.check(db, "```sql\nWITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT count(*) FROM c\n```", [[1]], False, False)
    good = (not r.passed) and "interrupted" in r.reason.lower()
    ok &= good
    print(f"{'PASS' if good else 'FAIL'}  runaway query aborted: {r.reason}")
    r = sqlcheck.check(db, "SELECT * FROM pragma_table_info('orders')", [], False, False)
    print(f"INFO  pragma table-valued function: passed={r.passed} reason={r.reason}")
    r = sqlcheck.check(db, "ATTACH DATABASE 'x.db' AS x", [], False, False)
    good = not r.passed
    ok &= good
    print(f"{'PASS' if good else 'FAIL'}  ATTACH rejected: {r.reason}")

    good = sqlcheck.file_sha256(db) == before
    ok &= good
    print(f"{'PASS' if good else 'FAIL'}  fixture database unchanged")
    dev_n = sum(1 for _ in open(HERE / "data" / "dev.jsonl"))
    print(f"INFO  dev={dev_n}; evaluated split={args.split}; sealed holdout counts are recorded in the external hash manifest")
    sys.exit(0 if ok else 1)
