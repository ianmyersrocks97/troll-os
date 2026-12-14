ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=a826ff89e0472eeb70e97a37ad7343914a2a7898
Static read only; toplevel and branch hx/next03-20261213 confirmed.

C1 PASS. run_workorder.py:239-278 needs two Class A steps (exit 0, no stop, finish WAITING_VERIFICATION, exact attempt/work/run IDs), then runs rollup per run ID. It rechecks scope, unique identities across roles and sum==usage. :203-237 mirrors rollup skip rules, so a skipped usage event becomes null. Class B is skipped (:213); replays dedupe or raise ReplayConflict. No cost estimate.

C2 PASS. Every failure gives null counters and a constant reason (:279-284); no raw errors. paid_usd stays null with its reason (:363); wall time kept. `complete` is captured at :334; :360 never writes status, so verdict and stop logic are independent. A malformed or missing verdict gives null (conservative).

C3 PASS. test_usage_receipts.py runs real run_order, direct_step, dump and readback (record==result). It covers failed and cancelled runs, child failure, zero counts, no ledger, wrong IDs, cross-role identity, conflicting replay, invalid, unsupported or malformed events, re-exports, privacy canaries. Popen raises, so no provider runs; existing tests are unedited.

Security: PASS. :138-174 reads only ledger/otel/YYYY-MM-DD.jsonl; it refuses symlinks, junctions, hardlinks and private parts. Limits are 256 entries and 32 MiB, with an inode recheck and a single in-memory snapshot. Receipts hold counts only.

Notes (non-blocking):
1. Tests create temp dirs under the gitignored PACKET dir (test:15,56), so they break if that packet is removed.
2. The yaml shim persists in run_workorder if another test imports it first in the same process.
3. Partial export lag is undetectable and inherent.
4. One malformed unrelated ledger line nulls all receipts; this fails safe.
