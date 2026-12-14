# REC-05-SENDER a1

BUILT · EXTEND · `hive/REC-05-SENDER-a1` · `4b15871812b0500ed17a22674e31e3d880d90009`

Changed `tools/receipt_sender.py`, `tools/tests/test_receipt_sender.py`, `docs/SCOPED_RECEIPT_SENDER.md`.

Logs under `ledger/overseer/packets/REC-05-SENDER/a1/`

- `python -IB tools/tests/test_receipt_sender.py test` exited 0, `builder-test.log`
- `python -IB tools/tests/test_receipt_sender.py contract` exited 0, `builder-contract.log`
- `python -IB tools/tests/test_receipt_sender.py security` exited 0, `builder-security.log`

1. Security exercised a real child handle and Windows TCP rows. Injected wrong, duplicate and mismatched established rows left the peer with zero request bytes. Invalid and dead handles failed closed.
2. Contract exercised bounded HTTP acknowledgements including partial, malformed, truncated, oversized, redirect and slow failures. The scoped runner sent one marker per signal under one deadline. Failed or missing confirmation left both counts unknown.
3. Synthetic fixture totals matched 40 input and 16 output. The pinned collector, both role orders, canary absence and unchanged 4318 listener remain pending coordinator verification. Builder used only disposable child peers. Real exports and S0-05 remain separate.

Actual builder token counters and peak RAM/VRAM unknown, no instrumentation. Measured wall from first timestamp to commit 279.55 s. Total launch time unknown. Paid USD unknown, subscription not metered per call.
