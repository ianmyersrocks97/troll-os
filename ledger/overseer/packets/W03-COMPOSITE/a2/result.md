# BUILT | W03-COMPOSITE a2

Branch `hive/W03-COMPOSITE-a2` at `6f393d8cb485f29e26fc007ac3ab7e955ffec064`.

Changed `scaffold/durable/composite_verification.py`, `scaffold/durable/test_composite_verification.py`, `reports/W03_COMPOSITE.md`.

Ran `wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_composite_verification.py <mode>`. Logs in `ledger/overseer/packets/W03-COMPOSITE/a2/`.

| Mode | Exit | Checks | Log |
|---|---:|---:|---|
| test | 0 | 4 | builder-test.log |
| contract | 0 | 5 | builder-contract.log |
| security | 0 | 5 | builder-security.log |

1. Scoring verified two real indexes, a wrong child and swapped citations with genuine passes.
2. Contract rejected malformed, substituted and stale evidence. Missing decisions now fail positive checks with fixed batch and stage labels. Security verified redaction and distinguished timeout from other errors. Genuine negatives retain their binding.
3. Scoring verified fallback and effect-free replay. Security verified document-only input, cancellation, simulated STOP and a real four-second timeout on the second owned child. Exactly two attempts, no projection or decision, clean reaping and scratch removal before an independent changed batch passed.

No a2 failures. The a1 missing decision remains unexplained. No retries or deadline changes. No live action.

Wall 229.5 s from owner-check timestamp to handoff. Token counters and peak RAM/VRAM unknown, no measurements available.