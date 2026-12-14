# W03-EXTRACT a1

BUILT · EXTEND · hive/W03-EXTRACT-a1
Commit `6d8ac0e9bd1589ed701aa80a19339b4e75d00136`

Changed `scaffold/durable/extract_verifier.py`, `scaffold/durable/test_extract_verifier.py`, `reports/W03_EXTRACT.md`.

Ran `python -IB scaffold/durable/test_extract_verifier.py <mode>`. Logs are relative to this packet.

| Mode | Exit | Log |
|---|---|---|
| test | 0 | builder-test.log |
| contract | 0 | builder-contract.log |
| security | 0 | builder-security.log |
| demo | 0 | builder-demo.log |

1. Host adapter binds HIVE-429 local version 1, job, input, expected facts, scorer pin, policy, durable completion and decision with keyed HMAC. Contract tests verify replay changes.
2. Strict completion projection and bounds prevent producer overrides. Security tests verify rejection, no callback and redaction.
3. Real scorer accepts correct and rejects a different supported quotation at valid offsets. Ten tests include missing, conflicts, malformed, boundary, tamper and fault controls. Report embeds the actual demo.

Exact staging and whitespace checks exited 0. No failure class. Live route and holdout NOT_RUN. Pending independent review. Input/output token counters, total wall time and peak RAM/VRAM unknown (no counters). Local timestamps show at least 242 s through commit. Class A cost unknown (subscription), no paid API use.
