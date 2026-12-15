BUILT W03-ROUTE a1
Branch hive/W03-ROUTE-a1
Commit cd0a92bb081507d2d224e1651eb90f9859b3b289

Changed scaffold/durable/verified_city_route.py, scaffold/durable/test_verified_city_route.py and reports/W03_ROUTE.md. Only these files committed. Clean status.

Run from the assigned root. Logs relative to ledger/overseer/packets/W03-ROUTE/a1.

| Command | Exit | Tests | Seconds | Log |
| --- | --- | --- | --- | --- |
| python -IB scaffold/durable/test_verified_city_route.py test | 0 | 2 | 13.368 | builder-test.log |
| python -IB scaffold/durable/test_verified_city_route.py contract | 0 | 5 | 24.651 | builder-contract.log |
| python -IB scaffold/durable/test_verified_city_route.py security | 0 | 5 | 7.087 | builder-security.log |

1. Scoring confirmed both real restricted executions. Inspect on originals measured the same literal at 11 and 12 as 1.0 and 0.0. Separate invalid output yielded None.
2. Security confirmed document-only delivery, pin checks, actual post-handshake cancellation, reaping, cleanup and a fresh successful job.
3. Contract and security denied stale, malformed, reordered and substituted evidence, including an authenticated wrong span. Positive replay used one scorer and zero producers. Direct fallback preserved.

12/12 passed. Test wall 45.106 s. Brief issuance to commit 617 s. Exact agent runtime, token counters and peak RAM/VRAM unknown because telemetry is unavailable. Subscription cost unmetered, no paid API. Development only. Live, hardware, human anchors, sealed acceptance and promotion NOT_RUN.
