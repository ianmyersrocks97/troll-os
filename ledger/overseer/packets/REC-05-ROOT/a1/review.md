ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=6470c2c078010c1ee9cee55120503d1a733cb2da

**C1 (binding): pass.** The base `run_workorder.py` has one ledger reader. `_ledger_files` (base :138–151) feeds `_ledger_snapshot`, and `receipt_snapshot` is its only caller at :254. The patch calls `binding()` in `_ledger_files` before any `protected_path` or `scandir`, so no ambient read comes first. `binding()` checks the active flag, sender identity, endpoint, child handle and pid, listener ownership and directory identity. ROOT is untouched, and there is no new ledger, service or override. `_private_ledger` defaults to None, so default routing is unchanged. The new `_target()` also refuses stale copies in `environment`, `collector_config` and `codex_config_args`.

**C2 (counts): pass.** `test_scoped_reader.py:311-345` recounts from raw JSONL, independent of rollup. It checks the exact events [(0,17,9),(1,20,5),(2,3,2)], role-to-signal mapping per order, work ID, class and marker pairing. Both orders give 40/16 with a late log, and `before-test.log` and `before-contract.log` agree. Checkout attempts are 0, ambient listener and route are unchanged, and the canary is absent from the files and reasons. Unusable evidence returns nulls plus a reason.

**C3 (refusal, cleanup): pass, with gaps.** Tests cover directory identity changes (root, `ledger`, `ledger/otel`), a route mismatch, STOP, an extra file, a stale copy after exit and a host KeyboardInterrupt. W01 symbols are identical (15 symbols, only the runner file digest changed).

**Objections (non-blocking):**
1. No test kills the child or listener mid-scope. The RuntimeError path through `receipt_snapshot` becoming "unknown" is unproven here.
2. Raw marker checks only require the two markers to share a run ID. They don't tie it to the attempt.
3. The default path changed its error text from "ledger directory exceeds limit" to "unexpected or excessive ledger entries". Two blank lines before top-level defs were removed, apparently to keep symbol line anchors.
4. The runner's own ledger-limit tests are not in the evidence.
5. Swapping the ledger file itself and TOCTOU are left to the documented trusted-host assumption.