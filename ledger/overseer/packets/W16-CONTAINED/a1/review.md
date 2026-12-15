ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=b504fc21da521715763f4bc782c60a4a1eda95f1

**Criterion 1: workflow, restart, replay.** Met. In test_contained_preview.py:824-831, `launch` runs the `active` phase, then a new `reopen` process. The reopen opens the saved ZIP. before-test.log and before-security.log show attempts [1,1], one result and "HIVE calls and tokens 0". The Prints and Glass samples are different content. The same-size changed-content swap is rejected at lines 780-784. I read "include changed content" as the Glass sample plus these refusals, which is a mild ambiguity.

**Criterion 2: boundary and permission.**
- Met. contained_preview.py:164-172 applies Landlock only after positive reads of the probe and the sentinel. It then requires EACCES on 2 reads and 1 write-open. The isolation-control log repeats this.
- `permission` (324-336) needs a real gateway ALLOW. Lines 489-500 and 512-521 bind consent, operation and tree, and recheck them before and after the read.
- `negative()` (753-815) covers path swap, tampering, stale reply, extra state and STOP.

**Criterion 3: lifecycle.**
- Met. The security log shows stall (timeout, -9), revoke (cancel, sent 0) and bad_ready (cancel, sent 0), each with the PID reaped.
- Cleanup is checked at lines 268-269 and 834.
- The log of the original `test_pantheon_desk.py` fallback run (before-fallback.log) is listed in before.json, but I did not open it.
- The report limits its claims.

**Objections (non-blocking):**
- The network ban is only an audit hook. The Landlock ruleset handles no network rights, and the report discloses this.
- `except Exception: pass` (255-256) is safe only because the host regex rejects the resulting "error" status.
- The reader's 7-second alarm path was not exercised. Only the 0.25-second stall was.

**Isolation:** read-only review, with no execution or edits.