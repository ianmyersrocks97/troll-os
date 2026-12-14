# REC-05-ROLLUP a1

BUILT by Codex on hive/REC-05-ROLLUP-a1 at 311fe8ee7081888419eeab37831567a21d3d42b3.
EXTEND tools/ledger_rollup.py with regression coverage in tools/test_ledger_rollup.py. No other staged paths. Staged and worktree whitespace checks exited 0.

## Evidence

Log paths are relative to ledger/overseer/packets/REC-05-ROLLUP/a1/. Python 3.11.9, generated disposable data only. The original revision failed all three initial regression groups with exit 1 (builder-base-test.log, builder-base-contract.log, builder-base-security.log).

1. python -IB tools/test_ledger_rollup.py test exited 0 (builder-final-test.log). Interleaved events measured A 19/5 and B 17/3 for one run, B 22/5 across runs. Checked Codex review and cache, Claude incremental caches, missing or conflicting tags, gateway precedence, aliases, null reasons, subscription policy and overlapping versus adjacent GPU windows.
2. python -IB tools/test_ledger_rollup.py contract exited 0 (builder-final-contract.log). The API and unchanged CLI in a disposable tree rejected differing cache splits, outputs, work IDs, runs, classes and providers in either file order. Identical exports counted once. Conflicts emitted no totals or receipt. Also tested a Codex conflict in one file.
3. python -IB tools/test_ledger_rollup.py security exited 0 (builder-final-security.log). Tested missing fields, malformed and nonfinite measurements, bad windows, private canaries, malformed JSON and sanitized errors.

Historical raw Class A loss remains unresolved. S0-07 live recomputation and privacy checks, S0-08 live CLI and runner gates remain open. No collector, gateway, GPU sampler or agent CLI was launched. Independent review pending.

Failure class none in final runs. Final test command elapsed time about 1.94 s including shell guards. Total builder elapsed time, input and output tokens, peak RAM and VRAM unknown because no task telemetry was available.
