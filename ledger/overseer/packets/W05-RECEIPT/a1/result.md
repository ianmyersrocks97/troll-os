# W05-RECEIPT a1 BUILT

EXTEND on `hive/W05-RECEIPT-a1` at `10a35cc9de818b2418f08fb056730406d6f3d993`.
Changed `scaffold/durable/receipt_effect.py`, `scaffold/durable/test_receipt_effect.py`, `docs/RECEIPT_RECONCILIATION.md`.

Windows Python 3.11.9, worktree root. Logs under `ledger/overseer/packets/W05-RECEIPT/a1/`.
Baseline synthetic `python -IB -` exit 0 confirmed all four original defects in `builder-baseline.log`.

1. `python -IB scaffold/durable/test_receipt_effect.py test` exit 0, `builder-test.log`. Three tests cover byte-preserving conflicts across IDs and results, exact replay, matching truncated prefixes with preserved evidence, and competing publication.
2. `python -IB scaffold/durable/test_receipt_effect.py contract` exit 0, `builder-contract.log`. Three tests cover the existing matrix validator, malformed inputs before filesystem changes, and ambiguous records retained in place.
3. `python -IB scaffold/durable/test_receipt_effect.py security` exit 0, `builder-security.log`. Four tests cover unreadable input, evidence collisions, concurrent changes, fsync and link failures, and unrelated temporary files.

Requires private single-driver storage and hard links. A kill can leave a stage or an evidence collision requiring inspection. Only canonical LF/CRLF prefixes qualify for automatic recovery.

Independent baseline rerun, Windows DBOS crash/replay, sabotage, continuation and different-family review pending. Candidate inference NOT_RUN. No deployment.
Token counters and peak RAM/VRAM unknown (unavailable). Wall time about 278 seconds from packet creation through commit. Subscription cost unmetered. No paid API calls.
