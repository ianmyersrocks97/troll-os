# BUILT | HI-02-BASE a1

Branch `hive/HI-02-BASE-a1` at `aa7ff189f70ca5b9996f0f482ed1dbae35fccdfd`.
Only `scaffold/durable/test_context_recovery.py` and `reports/HI02_BASELINE.md`
changed. Staged whitespace check passed. No failure.

From the integration root run `python -IB scaffold/durable/test_context_recovery.py`
with the argument shown. Logs are in `ledger/overseer/packets/HI-02-BASE/a1/`.

| Argument | Exit | Wall seconds | Log |
|---|---:|---:|---|
| test | 0 | 19.340 | builder-test.log |
| contract | 0 | 15.244 | builder-contract.log |
| security | 0 | 16.441 | builder-security.log |

1. Test and contract logs show pre-crash host assessment of 40 rows and
c1–c4, renewed context before DBOS launch, zero repeated accepted steps,
one receipt each and unchanged replay. Recovery took 13.156 s vs 8.266 s
before replay. The report lists all evidence run IDs.
2. Test log binds one Store job, two hosts and worker attempts, exit 83,
unchanged receipt identity and c4 hash through final c6. Debit stayed 0,
total cap null. The W05 owner and checkpoint bridge are unchanged.
3. Security log records nine refusals before retry, cancellation before
publication and worker/grandchild exit. Receipt status, model and
LongHorizon remain NOT_RUN.

Stub input/output counters null, no inference. No paid API call.
Builder tokens and full session wall unknown without session telemetry.
Peak RAM/VRAM unknown, no per-process sampling. Trusted host test only.
Different-family review pending.
