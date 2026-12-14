# REC-06-TEMP a1 result

- Status: BUILT
- Branch: hive/REC-06-TEMP-a1
- Commit: ad9ebdaab2b782a4e54976ddda05bb60ef29a69b (parent 1e776ca022c5e2186ef630dd9340ce8490f68a91); script index mode 100755, LF
- Files: os-image/scripts/image_gates.sh, os-image/tests/test_image_gate_temp.py, os-image/.gitattributes
- Commands: `python -IB os-image/tests/test_image_gate_temp.py test, contract, security` exit 0, 11/11 PASS (log: builder-test.log, same dir). Staged-diff `--check` exit 0. Git Bash SHA256 and original script SHA256 verified.

## Criteria
1. Scratch/export isolation: per run two fresh `mktemp -d` dirs under EVIDENCE_DIR: `.scratch-<rel>.*` (syft TMPDIR + fs tar, always removed, cleanup bound to that prefix) and `gate-<rel>.*` (reports, final basenames; path printed to stderr). The old shared `$ev/tmp` and `$ev/fs-<rel>.tar` are never touched. Tests: security_sentinels_survive, contract_repeat_same_release, contract_parallel_same_release (three same-ID parallel runs all succeed, distinct TMPDIRs).
2. Three licence gates always run; precedence line preserved exactly; hard-fail precedence matrix (12 cases); clean exit with no report counts as BLOCKED/FAIL; podman create/export/empty-export/syft failures exit with the tool's own code, remove only the container this run created, publish nothing (test_tool_failures_*). Scanner failure/crash exit 1. Stdout line unchanged; no publishing.
3. Real script run in fixture with fake tools only: sentinels incl. an old output symlink, repeat/parallel, injected failures, malformed IDs (15 cases, no effects before validation, exit 64), unset EVIDENCE_DIR.

## Notes
- Per the caller-evidence message, same-ID repeats succeed (no duplicate refusal). Reports are in a unique `gate-<rel>.XXXXXX/` subdir of EVIDENCE_DIR, not directly in it. Any caller that reads `$ev/<name>` directly (push_sign/workflow) needs to follow that subdir path (stderr line `image_gates: evidence in <dir>`); I did not modify them.
- The payload SBOMs are no longer reused across runs; each run regenerates its own.
- Failure class: none. Tokens, wall time, peak RAM: unknown (not exposed to me).
