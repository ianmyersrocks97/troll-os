# REC-05-RECEIPT a1

Status BUILT. Disposition EXTEND. Failure class none.
Branch `hive/REC-05-RECEIPT-a1` at `a826ff89e0472eeb70e97a37ad7343914a2a7898`.
Changed `scaffold/runner/run_workorder.py` and `scaffold/runner/test_usage_receipts.py`.

Checks from worktree root, logs relative to this packet

- `python -IB scaffold/runner/test_usage_receipts.py test` exit 0, `builder-test-2.log` (4)
- `python -IB scaffold/runner/test_usage_receipts.py contract` exit 0, `builder-contract-2.log` (12)
- `python -IB scaffold/runner/test_usage_receipts.py security` exit 0, `builder-security-2.log` (7)
- Both staged and unstaged whitespace checks exited 0. Only the two named paths were staged.

Evidence by criterion

1. Test mode reads persisted receipts after real direct steps and per-role rollups over one snapshot. Cross-day reexports plus another operation yield 41 input and 11 output. Other work, prior runs and Class B excluded. Zero and explicit failed-verdict totals retained.
2. Contract mode checks missing roles, cancellation, failure, conflicting identities and replays, malformed and unsupported events, partial or inconsistent counts, and missing verdict or ledger. Both counters stay null with reasons. Every readback checks subscription cost, reason, measured wall time and outcome.
3. Security mode checks link and directory isolation, bounds, canary redaction, inconsistent tags and read failures. Only generated fixtures used. No CLI, collector or real ledger. Reader refuses more than 256 entries or 32 MiB of daily JSONL.

Builder input tokens, output tokens, elapsed time, peak RAM and VRAM unknown because task-level measurements were unavailable. Latest test durations 0.437 s, 1.072 s and 0.524 s.
