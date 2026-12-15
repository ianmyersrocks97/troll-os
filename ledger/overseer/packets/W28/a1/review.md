ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=0c2531f67402bccf37c6e3cc9c62c6d95b11ca29

Limits of this review: I used Read only, so I could not recompute the diff SHA256 (12e0f43a…335aeaf) and I did not read `unique.py`. I did not read the builder result either.

**Criterion 1 (route and exports): met, as fixture engineering.**
- `genie_documents.py:151` (`verify`) re-reads the source bytes, recomputes offsets, parses the HTML and compares the Markdown without calling the ranker.
- `desk-verified.json` shows both jobs ACCEPTED with four-file hashes. `before-test.log` shows reopen and exports unchanged.

**Criterion 2 (recovery and idempotency): met.**
- `before-contract.log` shows exit 83 (before publication) and exit 84 (after publication). Both recover on the same job ID with attempts=2, and a duplicate submit returns `duplicate=True`.
- `crash2-recovery.json` shows a whole controller-and-worker kill at step 0. Recovery used the same job ID, and a second replay changed nothing.
- Fencing (`genie_workflow.py:271`, `fence`): the lease, spec, generation, monotonic and wall deadlines, and tombstone are all checked. The probe covers a stale result, a stale writer, an expired lease and a changed application digest.

**Criterion 3 (refusals and controls): met, with gaps.**
- Refused in the logs: missing verifier (`S05 unavailable`), invalid HTML, disk full, a torn checkpoint, STOP, an out-of-scope write, a withdrawn resubmit, and a modified export ("export drift").
- Withdrawal preserves edited files (`purge`, about :219).
**Defects and gaps (none blocking this scope):**
6. Security limits: the audit hook is not an OS sandbox, and hostile native code or concurrent writers are out of scope. Only the single-host trusted Windows foreground path is covered. Nothing here clears the real corpus, the full DB migration, W32 or release.

[Full verbatim review with all six gaps and scope limits](review-full.md)
