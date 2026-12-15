BUILT
Branch hive/W20-SOURCE-a2 at 4baf5e97a781f26a3df7200366fbef8ca377cf62
Base 4a3e05e055cd0a1f263c48af918023cba10c0ea6

Changed os-image/scripts/check_source_identity.py, os-image/tests/test_source_identity.py and reports/W20_SOURCE.md. Applied the verified a1 patch before extending it. No a1 tests removed.

All logs are under ledger/overseer/packets/W20-SOURCE/a2/.
- python -IB os-image/tests/test_source_identity.py test exited 0, builder-test.log
- python -IB os-image/tests/test_source_identity.py contract exited 0, builder-contract.log
- python -IB os-image/tests/test_source_identity.py security exited 0, builder-security.log
- Additional python -IB - synthetic sensitivity run exited 0, builder-sensitivity.log. Two preliminary trials exposed overlapping checks. Isolated those cases before rerunning all tests.

1. Complete and replay independently reconcile both source IDs, five development files and separate policies. Each pass read 75 inputs and 107,225,483 bytes in 0.212 to 0.217 s. The 7,715-byte contract retained SHA-256 8fddf103d1afdce98e113a103309cddd5451fc7ab86c5fa2950d129610a2285d.
2. Named evidence pins, image triples and gate records preserve all historical counts. No proven rebuild, source link or release. All holds remain.
3. All 13 security tests passed. Direct historical and subject tests reject substitutions before output checks. Each of 16 individually omitted checks made the corresponding test fail on synthetic replay.

Failure class none for final run. Wall time about 7 minutes. Token counters and peak RAM/VRAM unknown, no telemetry available. Subscription, no paid API. No deployment.
