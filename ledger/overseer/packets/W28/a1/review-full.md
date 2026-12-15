ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=0c2531f67402bccf37c6e3cc9c62c6d95b11ca29

Limits of this review: I used Read only, so I could not recompute the diff SHA256 (12e0f43a…335aeaf) and I did not read `unique.py`. I did not read the builder result either.

**Criterion 1 (route and exports): met, as fixture engineering.**
- `genie_workflow.py` runs one job ID through HIVE `pan.submit/run`, a private DBOS job, then the Store checkpoint.
- Both recipes share `doc.render`/`doc.verify`.
- `genie_documents.py:151` (`verify`) re-reads the source bytes, recomputes offsets, parses the HTML and compares the Markdown without calling the ranker.
- `desk-verified.json` shows both jobs ACCEPTED with four-file hashes. `before-test.log` shows reopen and exports unchanged.
- The corpus is two pinned fixture pairs, and the report says so.

**Criterion 2 (recovery and idempotency): met.**
- `before-contract.log` shows exit 83 (before publication) and exit 84 (after publication). Both recover on the same job ID with attempts=2, and a duplicate submit returns `duplicate=True`.
- `crash2-recovery.json` shows a whole controller-and-worker kill at step 0. Recovery used the same job ID, and a second replay changed nothing.
- `before-no_duplicate_*.log` shows one directory with the same inode, mtime and sha across resubmit and restart. `evidence()` asserts one `genie.accepted`, one `pantheon.result_recorded` and attempts `[1,1]`.
- Fencing (`genie_workflow.py:271`, `fence`): the lease, spec, generation, monotonic and wall deadlines, and tombstone are all checked. The probe covers a stale result, a stale writer, an expired lease and a changed application digest.
- `publish` (about :64) is a create-only `MoveFileExW` with no replace flag. `create` refuses conflicting bytes.

**Criterion 3 (refusals and controls): met, with gaps.**
- Refused in the logs: missing verifier (`S05 unavailable`), invalid HTML, disk full, a torn checkpoint, STOP, an out-of-scope write, a withdrawn resubmit, and a modified export ("export drift").
- Pressure parks the job after two identical failures with no auto-wake.
- Withdrawal preserves edited files (`purge`, about :219).
- The W15 fallback passes in `before-fallback.log`, and test scope is recorded apart from release.

**Defects and gaps (none blocking this scope):**
1. Cancel is only exercised on a queued or held job (`test_genie.py:144`, `probe`). There is no mid-run cancel of a live worker. The `stale` fault only changes authority to HELD, not CANCELLED.
2. STOP is tested only through `home/STOP` on `journey.get`. A ledger STOP raised mid-dispatch (the `owned_run` callback) is not exercised.
3. Prompt injection is shown only statically: the `<script>` text is escaped, and `verify` fails on source mismatch. No hostile passage goes through the real ranker, so "injected passage" proves less than its label.
4. The desk test (`check_test`) drives piped stdin and never presses C or W. There is no confirmation prompt, and either key is terminal for that recipe on the desk profile, so one mistaken Enter permanently blocks it.
5. `seal` is not idempotent. A crash mid-seal leaves an orphan `files-*` folder. Only the proposal folder publishes, and withdrawal cleans the folders recorded in `stages`.
6. Security limits: the audit hook is not an OS sandbox, and hostile native code or concurrent writers are out of scope. Only the single-host trusted Windows foreground path is covered. Nothing here clears the real corpus, the full DB migration, W32 or release.

No unauthorized publication found: there is no network (audit hooks block socket and spawn), only profile-confined writes, and worker faults are refused on the desk profile.
