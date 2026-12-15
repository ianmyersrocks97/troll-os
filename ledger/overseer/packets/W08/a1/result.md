# W08 a1 BUILT

Branch `hive/W08-a1`, commit `34f43878b9330a5dc16f58bcc7eb551152c96d52`.
Only `scaffold/runner/test_native_workflow.py` and `reports/W08_NATIVE.md` changed.
Working tree clean. Staged path and whitespace checks passed.

From the integration root, with logs in `ledger/overseer/packets/W08/a1/`

| Command | Exit | Log | Seconds |
|---|---:|---|---:|
| `python -IB scaffold/runner/test_native_workflow.py test` | 0 | builder-test.log | 6.76 |
| `python -IB scaffold/runner/test_native_workflow.py contract` | 0 | builder-contract.log | 1.77 |
| `python -IB scaffold/runner/test_native_workflow.py security` | 0 | builder-security.log | 2.14 |

1. Contract and report reconcile 26 operations, 21 W02 IDs, five reviewed adapters and their limits. A separate Windows Job ran all four tool cases including W03-TEST regression.
2. Test records observed digests from the public 40-customer and changed 36-customer workflows. Verified fixed SQL counts, exact CSV/JSON and summaries, two page streams, ZIP bytes and unpack through the real gateway. Rebuilds matched.
3. Security refused equal-frequency false tables, tie and page swaps, bad index, changed source and ZIP, wrong task, revoked or expired grants and STOP. One private W04 NOT_RUN preview per sample survived W05 replay and conflict. Scratch removed. No activation or publishing.

No failure. Wall time from brief to commit 545 s. Token counters, peak RAM and VRAM unknown, no counters exposed. Subscription cost unknown, no paid API calls. Independent review pending.
