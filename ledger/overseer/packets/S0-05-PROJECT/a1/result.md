# BUILT | S0-05-PROJECT a1 | EXTEND

Branch `hive/S0-05-PROJECT-a1` at `ce9fa904663fb5c41da55bbd191d83eac2b11693`.

Changed `ops/project_s0_05_routes.py`, `ops/test_s0_05_projection.py` and `docs/S0_05_ROUTES.md`. Exact staged list and whitespace checked. No changes to the checker, old tests or harness.

Logs relative to `ledger/overseer/packets/S0-05-PROJECT/a1/`.

| Command | Exit | Log |
| --- | --- | --- |
| python -IB ops/test_s0_05_projection.py test | 0 | builder-test.log |
| python -IB ops/test_s0_05_projection.py contract | 0 | builder-contract.log |
| python -IB ops/test_s0_05_projection.py security | 0 | builder-security.log |

1. The offline adapter binds all three raw digests before parsing and compares the full 29-field report to a materialized Inspect log. It verifies separate run and task identities, then calls the existing checker with the original streams and a reduced report.
2. Six positive tests cover synthetic Inspect 0.3.297 objects, SQL 5/11, mixed and direct controls, extraction, cache counts, nulls, repeatability and previous public results.
3. Eight contract and seven security tests cover identity, ordering, timing, deployments, scores, incomplete logs, retries, failed commands, malformed omitted data and canaries. No failed groups.

No live execution or acceptance. Host must authenticate and associate the raw log independently. S0-05 remains BLOCKED, fresh execution NOT_RUN.

Packet wall time about 8 minutes since dispatch. Token counters and peak RAM/VRAM unknown because no usage or resource meter was available. Paid usage unmetered on subscription. No paid API calls.
