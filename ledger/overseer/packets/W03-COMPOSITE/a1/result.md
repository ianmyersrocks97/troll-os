# BUILT | W03-COMPOSITE a1

Branch `hive/W03-COMPOSITE-a1` at `5ae4f99181b4847199615327d2f9046834962eea`.
Changed `scaffold/durable/composite_verification.py`,
`scaffold/durable/test_composite_verification.py` and `reports/W03_COMPOSITE.md`.
Staged whitespace check exited 0. Clean tree after local commit.

Ran `wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_composite_verification.py <mode>`.
Logs under `ledger/overseer/packets/W03-COMPOSITE/a1/`.

| Mode | Exit | Log | Checks |
| --- | ---: | --- | ---: |
| test | 0 | builder-test.log | 4 |
| contract | 0 | builder-contract.log | 5 |
| security | 0 | builder-security.log | 4 |

1. Real restricted HIVE-429 children produced both hand-checked indexes. Earlier valid quote rejected after correction. Independent final oracle detected swapped provenance with correct totals.
2. Domain-separated task, child and result checks rejected substitutions, stale replay, invalid order, malformed types, missing evidence and excess sizes. Eight records at 32 KiB passed.
3. Replay rescored each child without producer, write opens, links or renames. Checked document-only sends, STOP, cancellation during second handshake, reaping, scratch cleanup and direct host fallback.

Failure class none. Wall about 6 minutes. Token counters and peak RAM/VRAM unknown, no telemetry exposed. No paid API or GPU work. Development only. Independent review pending.
