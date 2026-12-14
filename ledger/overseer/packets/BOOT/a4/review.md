ACCEPT
family=claude model=claude-sonnet-5-5 sha256=69d514d4a0f018051e78f3076559ca4a6a3b0cca09119d114bf7fddfb22aef3a

I read only `retained-attempt.diff`, `checks.json` and `tools/overseer/queue.py`. I can't hash files, so I did not check the diff hash (`05648bb4…`) or recompute the candidate hash. `checks.json` line 4 does carry the candidate hash above. `queue.py` is the unpatched live file.

**Findings against your five requirements**
- **Exact built SHA only (diff 9–11).**
  - `retired` is built as `"hive/<id>-a<n>\t<sha>"` strings. They match the `for-each-ref` format `refname:short<TAB>objectname` (queue.py 67).
  - The filter at diff 11 drops a ref only when the whole `branch\tsha` string is in `retired`. A ref at a different SHA stays in `refs`, so it still causes a mismatch.
  - The SHA comes from `built_commit`. The dispatch guard (diff 21–23) only records it after `built_commit == rev-parse --verify <a(N) branch>` (and the branch name and `N+1` checks), so it is the exact built tip.
- **Fails on deletion or change (diff 10).**
  - `require(retired.issubset(refs))` runs on the unfiltered list, so a missing ref or a moved SHA both raise "Retired attempt changed".
  - `require` raises `ValueError` (queue.py 13–15), which `compare` catches and reports against the repo (queue.py 79–80). So it fails closed rather than crashing.
  - `checks.json` shows "moved" and "missing" both giving that message.
- **Owner refs stay protected.** The `in expected` clause at diff 11 is unchanged, and the owner-ref rewrite and merge-base check at queue.py 73–75 are untouched.
- **Unknown branches stay protected.** An unknown or non-retired branch still passes the filter and is compared against the baseline. `checks.json` "other" shows `hive/UNKNOWN-a1\tbad` surviving.
- **Task scope and gates stay protected.**
  - The insert at diff 21–23 sits after the unchanged scope check (queue.py 193) and before the isolation checks (queue.py 194–202).
  - `gate()`, the baseline SHA pins (queue.py 83) and the REVIEWED/INTEGRATED receipts are untouched.

**Ordering is correct.** At the dispatch-time `protect()` (queue.py 202), `t['attempt']` is still the old value. So `n < attempt` leaves the old branch in `allowed` and out of `retired`, as before. After `t.update(extra)` (queue.py 215) the attempt is N+1. The old branch then leaves `allowed` and enters `retired` at its pinned SHA.

**Limits (none blocking)**
1. `retired_attempts` lives in mutable queue state. Anyone who can rewrite `QUEUE.json` could pin an arbitrary `hive/<id>-aN` ref at its current SHA. The change is exact-name and exact-SHA only, so the exposure is narrow. It does not stand on an independent baseline.
2. Liveness is fail-closed. If attempt N never reached BUILT, or `built_commit` is stale, the diff 22 guard refuses the redispatch ("Prior attempt changed"). That can strand a retry until someone repairs the state by hand.
3. `retired_attempts` is mutated in memory at diff 23, before the later `require`s at queue.py 196–202. It is harmless if state isn't saved on failure. If it is saved, a stale entry is excluded by `n < attempt` and overwritten on retry. I did not read `save()` or the dispatch caller to confirm which.
4. `checks.json` is a synthetic filter exercise. It lists outputs only, not input ref lists, and there is no Git. It never runs `protect()`, the dispatch guard (diff 21–23) or a real attempt 1→2 switch. Before relying on it, run one real attempt-2 dispatch and check `protect()['matched']` is true. Then move and delete the a1 ref in a scratch state and check it flips to false.
