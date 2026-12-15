# BUILT | W20-SOURCE a1

Branch `hive/W20-SOURCE-a1`, commit `893cdacca127fcfb68792b2f42104c3ae03ac6d8`. Clean local checkout. Changed `os-image/scripts/check_source_identity.py`, `os-image/tests/test_source_identity.py`, `reports/W20_SOURCE.md`.

Commands under the integration root. Logs are in `ledger/overseer/packets/W20-SOURCE/a1/`.

| Command | Exit | Log |
| --- | ---: | --- |
| python -IB os-image/tests/test_source_identity.py test | 0 | builder-test.log |
| python -IB os-image/tests/test_source_identity.py contract | 0 | builder-contract.log |
| python -IB os-image/tests/test_source_identity.py security | 0 | builder-security.log |

1. Complete read matched 59 historical inputs and five reviewed development files. The two overlaps were independently checked against the original, hypothetical gate-only and refused dual replacement IDs in the report.
2. Three inventory hashes, lengths, manifest identities and historical gates reconciled. The standalone checker exited 0 with decision BLOCKED. No rebuild, eligibility change, signing, installation, registration or release.
3. Replay twice produced SHA-256 `8fddf103d1afdce98e113a103309cddd5451fc7ab86c5fa2950d129610a2285d`. Six security tests used synthetic controls. Each full pass read 107,225,483 bytes in 0.212–0.220 s. Staged whitespace check exited 0.

Failure class none. Command wall times 0.380 / 0.603 / 0.395 s. Total worker wall time unknown, at least 356 seconds observed. Actual token counters and peak RAM/VRAM unavailable. Subscription only. Independent review pending.
