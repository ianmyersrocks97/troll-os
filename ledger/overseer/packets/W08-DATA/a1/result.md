BUILT | hive/W08-DATA-a1 | 833fc7e28d4d65351c041d247e763a313dfb2bf9
Base d40b9b60f81ea90da48e021d6255da95f5f25051, clean after commit.

Files
- scaffold/runner/data_primitives.py
- scaffold/runner/test_data_primitives.py
- reports/W08_DATA.md

Final commands use D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe -IB scaffold/runner/test_data_primitives.py from the integration root. Logs in ledger/overseer/packets/W08-DATA/a1/.
- test | exit 0 | builder-test.log | 4 passed
- contract | exit 0 | builder-contract.log | 6 passed
- security | exit 0 | builder-security.log | 7 passed

1. test exercises all seven operations for the six W02 IDs, real shop SQLite and both conversions. Report gives scope, host handoff, bounds and gaps.
2. security shows W04/W08-FILES checks before reading the pinned fixture, denial under changed decisions, scope, STOP, expiry or revocation and rejection of paths, SQL, formula cells and malformed payloads.
3. contract checks independent count and tie order, missing zeros, inflated cardinality, type and null drift, fallback to W08-FILES. test verifies identical retries with fresh decisions and no publication.

First test preflight exited 1 before the child because W04's raw digest was compared to LF-normalized bytes. Fixed launcher normalization for W08-FILES only. Final checks passed. No live activation or independent verdict.

Measured builder interval 418 s from first timestamp to commit. Last command runs took 1.78, 1.84 and 1.79 s. Token counters and peak RAM/VRAM unknown, no instruments exposed. Codex subscription cost unknown per call. No paid API usage.
