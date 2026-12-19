"""Deterministic oracle, dummy-solver rejection, holdout & verdict test harness for evals/focus13_everyday."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import everydaycheck
import task as f13_task


def test_focus13_eval_dev_and_holdout_with_verdict(tmp_path: Path | None = None):
    out_dir = tmp_path or Path(tempfile.mkdtemp(prefix="f13_verdict_"))
    for split, min_count in (("dev", 14), ("holdout", 6)):
        cases = f13_task.load_cases(split)
        assert len(cases) >= min_count
        rows = []
        dummy_hits = 0
        for c in cases:
            oracle = json.dumps(c["expected"])
            ok, reason = everydaycheck.check_completion(c, oracle)
            assert ok, f"{c['id']} oracle failed: {reason}"
            rows.append({"id": c["id"], "kind": c["kind"], "ok": ok, "reason": reason})

            # Dummy solver {"pass": true} MUST fail every single case
            dummy_ok, _ = everydaycheck.check_completion(c, '{"pass": true}')
            if dummy_ok:
                dummy_hits += 1

            # Malformed completion MUST fail
            mal_ok, _ = everydaycheck.check_completion(c, "not-json")
            assert not mal_ok, f"{c['id']} malformed completion must fail"

        assert dummy_hits == 0, f"dummy solver unexpectedly passed {dummy_hits} cases in {split}"
        verdict = everydaycheck.write_verdict(split, rows, out_dir / f"verdict_{split}.json")
        assert verdict["pass"] is True and verdict["passed"] == len(cases)
        assert (out_dir / f"verdict_{split}.json").is_file()


if __name__ == "__main__":
    test_focus13_eval_dev_and_holdout_with_verdict()
    print("focus13_everyday dev + holdout + verdict harness OK")
