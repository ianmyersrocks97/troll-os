ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=ba8d6b7e7f916c301e4aea85c58014efa8d7cd83

**C1: real bounded process events, cancellation, teardown**
- The tests use two fake adapters, `fake_builder` and `fake_reviewer` (test_harness_adapter.py:34-43, :118). They also use real `owned_run` children started by a launch wrapper that runs benign offline Python (:75-84).
- Cancel (:181), timeout (:201) and failure (:207) each leave exactly one effect.
- Cancel-to-receipt took 0.031 s (before-no_duplicate_effects.log).
- The cancel test checks `returncode != 87`, which is weak because Windows kill-on-close can exit 0. The single effect and the fast teardown make up for it.
- Events are published only after the child is reaped (harness_adapter.py:57-60).
- No live CLI or unadmitted executor appears. The wrapper asserts `OPENAI_API_KEY` is stripped (:80).

**C2: thin common harness, boundaries preserved**
- `direct_step` is called once at run_workorder.py:242-245, after the durable start.
- It checks role and a 32-hex attempt id (harness_adapter.py:26), and class A, enabled, stdin and `argv[0]` against the config command (:28-30).
- It checks the time budget (:31-32) and telemetry identity against `work_id`, lane and run id (:33-36).
- It requires a non-blank family (run_workorder.py:120). The differing-family rule at :118 is unchanged.
- `_validate_completion` (harness_adapter.py:7-20) accepts only the exact `owned_run` result shape. The forged-completion test (:152) shows a forged family or status is rejected, leaving the status FAIL and `steps` empty.
- Verdict authority is untouched: `validate_verdict` (:248) and the verdict-exists check are unchanged.
- The direct path stays the only path. `owned_run` is injected, so no Omnigent selector exists.

**C3: rejection, fallback, no duplicates**
- Rejection paths: security test (:137) covers bad family, class, enabled, stdin, test-only and budgets.
- `checked_guard` (harness_adapter.py:48-55) records a cancellation. A guard that `owned_run` ignored is caught at :63-65, and the test at :160 covers it.
- `test_no_duplicate_receipts` (:213) injects a lost `owned_run` result after one effect and shows no retry. The attempt-replay and incomplete-attempt tests (:224, :236) show no second receipt. `check_receipt` (:107-116) asserts there is one receipt, none in `recovered`, no canary text and null usage.

**Limits**
- I did not rerun anything. This rests on the before-logs, which show 11 tests passing for that SHA, and on reading the diff.
- `_validate_completion` checks the sha256 format only and does not recompute it. That is acceptable because `owned_run` is trusted.
- If the process exits naturally right after the guard fires, the step fails with "guard cancellation lost". That fails closed.
- On any failure after the process starts, the receipt has no step events, only the error. Evidence is lost, not duplicated.
- The fallback test never exercises a positive PASS verdict, only the missing-verdict FAIL.
- Nothing here covers Omnigent, live CLIs or model quality, as the pilot scope states.

**Isolation**
- I used Read only, on the listed packet files plus `processes.py` and `run_workorder.py`. I read no other `telemetry.py` and did not touch `result.md`. I used no shell, Git, network or delegation, and made no writes.
