# W02 a1 | BUILT

Branch `hive/W02-a1` at `fe590ebf60fcde8b4940f2762a1085f56237b6c7`.
Changed `tools/catalog_migration.py`, `tools/test_catalog_migration.py`, `reports/W02_CATALOG.md`.

Logs relative to `ledger/overseer/packets/W02/a1/`.

| Command | Exit | Log |
|---|---:|---|
| python -IB tools/test_catalog_migration.py test | 0 | builder-test.log |
| python -IB tools/test_catalog_migration.py contract | 0 | builder-contract.log |
| python -IB tools/test_catalog_migration.py security | 0 | builder-security.log |
| python -IB tools/catalog_migration.py dry-run | 0 | builder-dry-run.log |

1. Contract tests and manifest verify pinned S06/v2, S03 aliases, recorded S02 scope, all evidence, 48 families and 26 changes.
2. Both directions match 2,354 source pairs. SQL staged 802 records including 7 inactive proposals, then restored the exact initial snapshot. The saved JSON matched a second run. Report includes hashes.
3. Security tests reject collisions, malformed IDs, evidence and link changes, activation and injected rollback drift. Production and uninspected live entries remain out of scope.

No failure class. Elapsed about 5m 15s. Token counters and peak RAM/VRAM unknown, no telemetry available. Subscription builder, no paid API calls. Independent review pending.
