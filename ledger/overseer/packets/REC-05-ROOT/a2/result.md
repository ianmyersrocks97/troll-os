# REC-05-ROOT a2 | BUILT | EXTEND

Branch `hive/REC-05-ROOT-a2` at `c199770870234f13f5f4a82dcaa8a8785728cf8d`.
Changed `scaffold/runner/run_workorder.py`, `tools/telemetry.py`,
`tools/tests/test_scoped_reader.py` and `docs/SCOPED_COLLECTOR.md`.

Logs relative to this a2 packet. All commands ran at the assigned integration root.

| Command | Exit | Log | Wall |
|---|---|---|---|
| python -IB tools/tests/test_scoped_reader.py test | 0 | builder-test.log | 11.68 s |
| python -IB tools/tests/test_scoped_reader.py contract | 0 | builder-contract.log | 11.58 s |
| python -IB tools/tests/test_scoped_reader.py security | 0 | builder-security.log | 50.16 s |

1. Both positive logs show zero checkout attempts with the real pinned private collector. Stable reads follow verified growth from 3188 to 4358 and 3185 to 4355 bytes. One shared five-second deadline. The four W01 symbol ranges match the base.
2. Each role order produced 40 input and 16 output tokens twice, including the late 3/2 log. Raw private JSONL agrees on work, roles, three events and one trace/log marker pair per reconciliation. Canary, default route and listener checks passed.
3. Security checks refused drift, expiry, hard links, missing, malformed, oversized or incomplete evidence, stale context, STOP and non-private growth. Failures retained nulls and reasons. Cleanup and route restoration passed.

Synthetic only. No CLI or activation. Trusted exclusive workspace required. Actual builder token counters and peak RAM/VRAM are unknown because no meters were available. Required commands took 73.42 s total. Independent review pending.
