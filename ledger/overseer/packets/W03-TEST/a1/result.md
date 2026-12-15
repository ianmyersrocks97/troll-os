# W03-TEST a1 | BUILT

Branch `hive/W03-TEST-a1` at `f5ff07365b12bcb94a02a030fc9f73400612aa68`.
Changed `scaffold/durable/regression_verifier.py`, `scaffold/durable/test_regression_verifier.py` and `reports/W03_TEST.md`.

Logs under `ledger/overseer/packets/W03-TEST/a1/`

| Command | Exit | Log |
| --- | --- | --- |
| python -IB scaffold/durable/test_regression_verifier.py test | 0 | builder-test.log |
| python -IB scaffold/durable/test_regression_verifier.py contract | 0 | builder-contract.log |
| python -IB scaffold/durable/test_regression_verifier.py security | 0 | builder-security.log |

1. Two pair tests reproduced the exact missing work-ID conflict on the prior writer (exit 1, three assertions, two links, one rename) and the repaired pass (exit 0, six assertions, one link, no rename). Fresh replay reproduced the report hashes.
2. Three contract tests rejected altered inputs, claims, bad bindings, missing checks, stale replies and exit mismatches. Both revisions and the reviewed case are pinned.
3. Five security tests covered drift, limits, child timeout, early stop and cleanup. Parent hashes and scratch inventory remained unchanged. No external receipts or live activation.

No builder failure. Independent review pending. Final checks took 8.94 seconds combined. Approximate elapsed wall time from packet creation was 7 min 40 s. Input/output tokens and peak RAM/VRAM unknown because counters were unavailable. Class A subscription spend unmetered, no paid API use.
