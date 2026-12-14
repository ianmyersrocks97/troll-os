ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=c42268a8a762950ede6e6e8eac7ad3b5ca7cbacd

**Criterion 1 (restart and cancel, cleanup, no duplicate effect):** Met.
- `test_owned_pipeline.py:152` (`interrupt`) watches the worker and grandchild through SYNCHRONIZE handles and checks that both exit.
- The same function checks that the unrelated control process stays alive.
- In `before-test.log`, the worker exits with code 83 after publishing. The rerun logs `receipt_exists_identical` with the same receipt digest.
- In `before-security.log`, cancel returns `CANCEL` with no receipt published.

**Criterion 2 (DBOS, checkpoint and process owner together):** Met.
- The work ID is checked by regex and by path (`owned_pipeline.py:80`).
- `owner.lock` byte 0 gives the exclusive attempt (`:100`). The attempt token (`:120`) and the byte-128 lock (`:159`) pair the worker with its owner and fence an overlapping worker during Job teardown.
- A concurrent `run()` raises `Busy` (test file `:152` onward).
- The proof (`:47`) finds the DBOS workflow PENDING with 4 steps, then SUCCESS with 5.
- HIVE history keeps its first four OK entries, then INTERRUPTED, then OK.
- The receipt is single, and the checkpoint digest matches the receipt.

**Criterion 3 (scope, rejection, NOT_RUN):** Met.
- The fixture is a public SQLite file checked by SHA-256 (`:55`). The receipt is `NOT_RUN` with stub routes only.
- Changed question and changed expected rows are rejected before launch (`before-contract.log`). A substituted store is rejected (`before-security.log`).
- The environment is allowlisted and cleared of inherited gateway variables.
- The diff touches only three W05 files.

**Objections (non-blocking):**
- The cancel path is not followed by an explicit retry that completes. The documentation claims cancelled work is recoverable on retry. The interrupt-after-publication path does prove recovery.
- The guarantees assume a private, trusted directory (the `W05_GAPS.md` notes say so).
- The reviewed logs show one run each.

**Security and isolation:** Acceptable for this scope. The pre-launch checks use only filesystem identity, so they cannot catch a malicious in-place write. I found no live-route, remote or protected-data access.