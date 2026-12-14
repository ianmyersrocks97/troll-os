status: BUILT
branch: hive/HI-01-a1
commit: ba8d6b7e7f916c301e4aea85c58014efa8d7cd83
changed:
- scaffold/runner/run_workorder.py
- scaffold/runner/harness_adapter.py
- scaffold/runner/test_harness_adapter.py

Checks
- python -IB scaffold/runner/test_harness_adapter.py MODE
- test 0 (11 tests), contract 0, security 0, fallback 0, no_duplicate_effects 0, no_duplicate_receipts 0
- git diff --cached --check and git diff --check HEAD~1 HEAD both 0. Exact-path git add and commit both 0.
- Logs on stdout/stderr only. Generated child raw logs and receipts under ledger/overseer/packets/HI-01/a1/<temporary>/receipts/ removed by fixture cleanup.

Evidence
1. contract exercises two fake executors. fallback and no_duplicate_effects run hidden Python -IB children through run_order, execute, direct_step and owned_run with mocked Git. Windows guard-to-receipt 0.047 s. Child reaped even with Job termination code 0.
2. security and fallback check identity, admission, family separation, guard, filtered environment and missing verdict rejection. Direct path retained. Omnigent has no admitted pin or verified closure. No live or candidate execution.
3. no_duplicate_effects and no_duplicate_receipts check cancellation, timeout, nonzero exit, ambiguous completion, repeated attempt ID and incomplete receipt. No retry by adapter.

failure class: none remaining. Initial cancellation assertion expected nonzero Windows code and was corrected to distinguish natural exit.
tokens: unknown
wall: 9.137 s for six final checks, 4.113 s full suite. Peak test process working set sampled at 31,207,424 bytes. Child peak, CPU and VRAM unknown.
