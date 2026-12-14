# W04 a1 | BUILT

Branch `hive/W04-a1`, commit `ac59e93a6a5f014f48abd9b61daf2d3ace0c13b2`.
Changed `scaffold/runner/stage_receipt.py`, `scaffold/runner/test_stage_receipt.py` and `reports/W04_AUTHORITY.md`.

Logs are relative to `ledger/overseer/packets/W04/a1/`.

- `python -IB scaffold/runner/test_stage_receipt.py test` exited 0, `builder-test.log` (2 tests).
- `python -IB scaffold/runner/test_stage_receipt.py contract` exited 0, `builder-contract.log` (5 tests).
- `python -IB scaffold/runner/test_stage_receipt.py security` exited 0, `builder-security.log` (6 tests).
- `git -c core.whitespace=cr-at-eol diff --cached --check` exited 0. Exact three paths committed, worktree clean.

1. Security denied traversal, protected paths, reparse points, real DrvFS file and ancestor links, hardlinks, unauthorized operations and egress. Synthetic canary and opaque reference stayed out of captured output, errors, gateway input and artifact.
2. Contract exercised exact trusted grant scope, expiry, revocation during authorization, real gateway STOP, refusals and malformed answers. Host binding uses the pinned bridge and private policy.
3. Test proved real PERMISSION_CHECK, write_once creation, identical replay and conflict preservation. Existing driver and direct effect unchanged. Synthetic Windows single-driver scope only. Live routes NOT_RUN.

No outstanding failure. Final groups took 5.479 s total. Measured builder interval 12:32:00 to 12:38:08 local (368 s through commit, excluding initial reads). Full wall time, actual token counters and peak RAM/VRAM unknown because no session metrics were exposed. Subscription cost unmetered. No paid API calls.
