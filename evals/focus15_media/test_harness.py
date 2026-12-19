"""Deterministic oracle, dummy-solver rejection, holdout & verdict harness for evals/focus15_media."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for p in (str(REPO_ROOT), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import mediacheck
import task as f15_task


def test_focus15_eval_dev_and_holdout_with_verdict(tmp_path: Path | None = None):
    out_dir = tmp_path or Path(tempfile.mkdtemp(prefix="f15_verdict_"))
    for split, min_count in (("dev", 14), ("holdout", 6)):
        cases = f15_task.load_cases(split)
        assert len(cases) >= min_count
        rows = []
        dummy_hits = 0
        for c in cases:
            oracle = json.dumps(c["expected"])
            ok, reason = mediacheck.check_completion(c, oracle)
            assert ok, f"{c['id']} oracle failed: {reason}"
            rows.append({"id": c["id"], "kind": c["kind"], "ok": ok, "reason": reason})
            if mediacheck.check_completion(c, '{"pass": true}')[0]:
                dummy_hits += 1
            assert not mediacheck.check_completion(c, "not-json")[0]
        assert dummy_hits == 0
        verdict = mediacheck.write_verdict(split, rows, out_dir / f"verdict_{split}.json")
        assert verdict["pass"] is True and verdict["passed"] == len(cases)
