ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=b01f97e152c2cdf39dba8454e10dd4824c7a3e0e

I reviewed the diff and the before.json metadata only. I did not open the before-*.log files, and I did not run the tests. The pass claims rest on before.json (exit 0 for each test group).

**Criterion 1: pass.**
- review-input.log:106-124 and 128-133: `gate()` returns `{}` unless the task is an INTEGRATED, runtime=False `TGT-NN` task.
- For those tasks it returns only `disposition`, `justification` and `evidence`, and `change()` merges them through `extra.update(gate(t))`. No other metadata is added.
- review-input.log:40-78: the receipt path and contract arguments come from the task ID. Candidate-supplied paths are never used, and the disposition set is limited to static outcomes.
- DONE tasks still hit `require(prev!='DONE')`. The runtime and non-target paths are unchanged (log:307-322).

**Criterion 2: pass.**
- review-input.log:64-74: the contract logs, the on-disk receipt and the receipt blobs at the built and merged commits must all match as canonical JSON.
- The tests cover BLOCKED, ARCHIVE, KEEP_INCUMBENT and DEFERRED, plus a previously released null disposition (log:290-302). Both `gate()` and `change()` are expected to fail closed (log:280-286).

**Criterion 3: pass.**
- Mismatch cases covered: ID, contract command, revision, branch, file content, duplicate keys, NaN, escalation fields, `..` and absolute paths, alternate stream names, links, hardlinks, and symlink-mode blobs.
- The tests use an in-memory fake path class and a fake `git`. They only read `queue.py` source, never import the live CLI, and write nothing.
- The existing protection, review and runtime gates are retained (log:433-453).

**Objections (non-blocking):** the `original-receipts` evidence reads real ledger data. That is coordinator evidence, not part of the test suite. I did not check `change()`'s handling of unknown extra keys, because it is outside the diff.