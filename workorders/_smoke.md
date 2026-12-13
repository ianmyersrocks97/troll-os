work_id: HX-S0-08-smoke
title: Runner smoke test (used by S0-08 only)
lane: BUILD

## Objective
In the worktree, create `.hive/smoke.txt` containing the single line `hello from <your model family>`. Commit nothing.

## Verifier
Check that `.hive/smoke.txt` exists with exactly one line naming a model family different from yours. Write `.hive/HX-S0-08-smoke.verdict.json` as `{"status": "PASS"|"FAIL", "evidence": ["cat .hive/smoke.txt"]}`.
