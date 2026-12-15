# BUILT | W03-INSPECT a1

Branch `hive/W03-INSPECT-a1`, commit `9c4b86c82ef13fc11e12a294341e628e90d0152b`.

Changed `scaffold/durable/inspect_verification.py`, `scaffold/durable/test_inspect_verification.py` and `reports/W03_INSPECT.md`. Clean status and staged whitespace check passed.

Logs relative to `ledger/overseer/packets/W03-INSPECT/a1/`

| Command | Exit | Log |
|---|---:|---|
| python -IB scaffold/durable/test_inspect_verification.py test | 0 | builder-test.log |
| python -IB scaffold/durable/test_inspect_verification.py contract | 0 | builder-contract.log |
| python -IB scaffold/durable/test_inspect_verification.py security | 0 | builder-security.log |

1. Scoring passed two tests covering six real Inspect 0.3.297 completions, two alternate valid forms and two plausible incorrect answers. Both negative cases had clean child exits. Host schema, exact semantics and accuracy jointly govern acceptance.
2. Four contract tests include genuine replay, alternative inputs, changed keys, incomplete and substituted evidence. Host controls target, pins, private metadata and HMAC. No producer or publication.
3. Four security tests and malformed contract cases cover policy refusal, drift, child faults, environment, cleanup, invalid metrics and disagreement. Existing checker fallback unchanged.

Failure class none. Approximately seven minutes wall time. Token counters and peak RAM/VRAM unknown because telemetry is unavailable. No paid API, model, live integration or holdout. Independent review pending. W03 still needs human anchors and separate engine context.
