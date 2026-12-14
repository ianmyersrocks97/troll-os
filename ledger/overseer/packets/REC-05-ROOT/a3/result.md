# REC-05-ROOT a3 result

Status: BUILT
Branch: hive/REC-05-ROOT-a3
Commit: 97b4d67be5db232c813dade2dd067a74b334cecb (base fe788ea6a04c27ea16bfb77dab72089f2fa3790a, no push)

Changed files (only the four named): scaffold/runner/run_workorder.py, tools/telemetry.py, tools/tests/test_scoped_reader.py, docs/SCOPED_COLLECTOR.md.

## What was done
- Applied a2 candidate.patch (sha256 d9f70a45...a0c5 verified, four files only) with git apply --check then apply.
- Fixed the a2 failure (direct `_ledger_snapshot()` at setup overlapping real flushes): production reader is unchanged and stays strict on direct reads. The test setup now calls `stable_early()`. It waits, within a 5 s deadline, until the file ends in a newline, is byte-identical across two reads, and an independent raw scan (`scan()`, shared with `raw_counts`) shows exactly the two prior events (17/9 and 20/5) and no markers. Only then does it make one strict direct read.
- New `test_early_append_stays_strict_then_stable` (real collector): a real export lands after the first metadata and bytes are taken. The direct snapshot raises "changing ledger", and after stability it succeeds. This keeps the strict early read and rejects changing data.
- a2's verified-growth-only marker polling, one marker pair per reconciliation, the 5 s deadline and every negative control are retained. Packet path now a3. Doc updated.

## Commands (exit, log in ledger/overseer/packets/REC-05-ROOT/a3/)
- test 0 builder-test.log; contract 0 builder-contract.log; security 0 builder-security.log (7 tests)
- repeat x4 of test and contract, all 0 (builder-repeat{1-4}-{test,contract}.log)
- usage receipts test/contract/security 0; test_scoped_collector test/contract/security 0; test_receipt_flush test 0; test_receipt_sender test 0 (builder-usage-*, builder-collector-*, builder-flush-test, builder-sender-test)
- W01 check: 4 run_workorder.py symbols match captured ranges and sha256 in W01-FLUSH verified-symbols.json (HEAD and work tree). Pin not changed.
- git -c core.whitespace=cr-at-eol diff --cached --check: clean. Branch clean after commit.

## Criteria
1. Reader bound to the active private collector through the existing context and `_ledger_files`; ROOT is untouched, and the protected_path guard recorded 0 checkout attempts.
2. Both role orders on the real pinned collector, 40/16 with the late correction and replay. The raw counts, role, work and marker checks match the sender calls. The test prints no canary and tearDown checks for leaks.
3. Substitution, shrink, mtime, prefix, missing, malformed, oversize, expiry, link, stale copied context and default-route recovery are covered in security. Limits and fallback are documented.

## Limits
Observation-based checks cannot detect a change made and undone between observations. Setup stability is test-side; direct production reads remain strict by design.

Counters: tokens unknown (not metered); wall time about 25 min; peak RAM/VRAM unknown. Failure class: none.
