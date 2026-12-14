# W05 receipt reconciliation

**EXTEND** the existing S0-06 file effect. DBOS and the caller retain their own checks.

`write_once` validates the full incoming document before touching the filesystem.
Invalid input raises `ValueError`. A canonical match returns `exists_identical`.
Any different valid receipt, including a different work ID, raises `Conflict`.
Unreadable, ambiguous and malformed records stay in place. Duplicate keys at
any depth and non-finite numbers fail validation.

Recovery accepts only a truncated prefix of the intended canonical output,
including a zero-byte write and Windows CRLF. After syncing a private stage,
the writer hard-links the original as `<name>.partial.<mtime_ns>`, rechecks
identity and bytes, then frees the original name. Both evidence and publication
use create-only hard links. A new receipt returns `created` or
`reconciled_partial`. Cleanup touches only this call's files.

Use one driver per private sandbox on a filesystem supporting hard links.
A kill can strand a private stage or interrupt recovery between linking
evidence and freeing the name. A quarantine collision stops recovery for
inspection. The checks cannot fence hostile changes between checking and
unlinking, or establish power-loss durability.

Run from the worktree root with the `ledger/overseer/packets/W05-RECEIPT/a1`
scratch directory present. These tests use disposable fixtures and no model.

```powershell
python -IB scaffold/durable/test_receipt_effect.py test
python -IB scaffold/durable/test_receipt_effect.py contract
python -IB scaffold/durable/test_receipt_effect.py security
```
