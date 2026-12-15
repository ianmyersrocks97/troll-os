ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=22e6f296e8388e4dbae93d4fa970d78f8df2b68d

**C1 (pass).** `preview_trial.py:470-490` runs one choice, build, `V`, save, `R`, `V`. `Keys` (`:324-363`) takes one short line per choice. The desk gets only the fixed key paths (`:229-273`). `s9-console.json` shows a Glass run and a Prints cancel through a PTY, not a physical keyboard. `before-test.log` and `before-security.log` show Prints and Glass with 65 entries. Verified text is checked against `cp.EXPECTED` (`contained_preview.py:220-225`).

**C2 (pass).** `visit(True)` (`:412-461`) opens a fresh PID. It checks the ticket, the tree and the archive, and requires a new `V`. `before-security.log` lines 6-7 and `test_preview_trial.py:659-725` cover stale ticket, forged ZIP, missing ledger, STOP and a stale reply. `before-fallback.log` shows zero replay steps and receipts.

**C3 (pass).** `contained_preview.py:43-92` applies Landlock. It denies two reads and one write open, with rlimits and a 7 s alarm. `relay` kills and reaps the child and removes its probe. The logs show `reaped 0 ok EACCES read x2 write x1`. The cancel and timeout cases in `before-prior-containment.log` show `-9`.

**Isolation and permission:** W15 audit hooks are in-process and bypassable by hostile code. The report says so, and the real boundary is the Linux reader. Grants last 32 s and are revoked in `finally` (`:406`).

**No duplication:** it reuses the pinned launcher, W15 and the reader.

**Objection (minor):** the first PTY run began before commit. The program bytes match.