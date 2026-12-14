# REC-05-FLUSH a1 - BUILT

EXTEND on hive/REC-05-FLUSH-a1 at 2808c4d1d552e57c292b63da5df130ab20837a4d

Files changed: tools/telemetry.py, scaffold/runner/run_workorder.py (one CRLF line), tools/tests/test_receipt_flush.py, docs/SCOPED_RECEIPT_FLUSH.md.

All commands exited 0. Logs are beside this file.

1. python -IB tools/tests/test_receipt_flush.py test (3, builder-test.log). The synthetic early 37/14 became 40/16 only with both fresh markers in one snapshot. Repeated exports counted once. Reverse roles also passed.
2. Same command with contract (5, builder-contract.log) and security (3, builder-security.log). Missing sender, deadline, stale, split, malformed or duplicate markers and invalid usage leave both counts unknown. Context reset and verdict preservation passed.
3. python -IB tools/tests/test_collector_scope.py (7, builder-scope.log) and python -IB - invoking unittest.main on test_usage_receipts with PACKET redirected here (23, builder-receipts.log). Coordinator reports synthetic pinned collector preflight 37/14 to 40/16 in 2.062s. Independent final probe belongs to coordinator. No live CLI or provider calls.

git -c core.whitespace=cr-at-eol diff --cached --check exited 0. Verified exact staged paths and clean post-commit status.

No failure class. Builder input/output tokens, full wall time and peak RAM/VRAM unknown (no counters). Final offline command batch wall time 3.739s.
