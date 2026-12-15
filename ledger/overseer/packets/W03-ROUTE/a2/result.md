BUILT W03-ROUTE a2 on hive/W03-ROUTE-a2 at 22f0fd86a2b149676c122652b796ae474b5da0c8

EXTEND reports/W03_ROUTE.md, scaffold/durable/verified_city_route.py and scaffold/durable/test_verified_city_route.py. Staged paths and whitespace checked. No merge or live release.

Logs under ledger/overseer/packets/W03-ROUTE/a2. Ran python -IB scaffold/durable/test_verified_city_route.py with these modes.

- test exited 0, builder-test.log. C1 used real restricted production and original-document Inspect for 1.0 and 0.0 at offsets 11 and 12, plus invalid None.
- security exited 0, builder-security-final.log. C2 verified pins, document-only delivery, real cancellation and reaping. Early exit, lost tail, corrupted receipt and expired wait each denied credit before scoring. Fragmented fresh exchange passed. Earlier builder-security.log exited 1 due to missing monotonic_ns in the test clock, now corrected.
- contract exited 0 three times, builder-contract.log, builder-contract-2.log, builder-contract-3.log. C3 covered nine fresh productions, held evidence, no producer on replay, reauthenticated wrong span and stale/altered controls. All 80 a1 assertions retained.

Prior implementation defect preserved. Probes builder-{a1,a2}-{loss,expiry}.log demonstrate receipt and deadline fixes. Historical failure did not recur. Its cause remains unknown. Development only.

Observed wall 467 s from first timestamp. Actual token counters and peak RAM/VRAM unknown, unavailable to builder. Subscription usage unmetered. No paid API.
