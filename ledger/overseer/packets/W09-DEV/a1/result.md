# BUILT | W09-DEV a1

Branch `hive/W09-DEV-a1` at `f96ffaa62d10b42b947148f2edf5fdf7403b1229`.
Files `scaffold/durable/checked_families.py`, `scaffold/durable/test_checked_families.py`,
`reports/W09_DEV.md`. Only those files changed. Staged whitespace check passed.

Commands from the assigned integration root. Logs relative to
`ledger/overseer/packets/W09-DEV/a1/`.

| Command | Exit | Log | Tests | Wall |
| --- | --- | --- | ---: | ---: |
| `python -IB scaffold/durable/test_checked_families.py test` | 0 | builder-test.log | 4 | 37.586 s |
| `python -IB scaffold/durable/test_checked_families.py contract` | 0 | builder-contract.log | 4 | 17.275 s |
| `python -IB scaffold/durable/test_checked_families.py security` | 0 | builder-security.log | 6 | 9.474 s |

1. Real read-only 40 vs 39 agreed with Inspect. Two document orders, missing facts and direct two-span conflict controls ran. The fixed HIVE-167 pair had exits 1 and 0 on one test. HIVE-173 rejected the unrelated cause and wrong line.
2. Contract covered fixed sources, nonce, signed host request, swapped outputs and authenticated replay without launches or publication.
3. Security exercised stale proofs, wrong pins, malformed projections, expiry, STOP, unavailable dependencies and timeout cleanup on a real child. Scope, pins, fallback and unrun gates are in the report.

No failure class. Final test wall 64.335 s. Full agent wall, token counters and peak RAM/VRAM unknown, no meters available. Codex subscription cost unmetered. No paid API, live activation, hidden or sealed evaluation. Independent review pending.
