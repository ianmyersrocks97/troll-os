ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=5c497f17f0da652d78f8950163286bf3a7772ce4

Static read only. I reran nothing. I relied on the builder and parent logs for runtime results.

**Exact question, protocol v1 and GTK**
- linux_genie.py:21 makes Ian's wording the compare question.
- linux_genie.py:30-32 `approved_question` accepts only exact `QUESTIONS[recipe]`. The original wording is accepted only for `compare`.
- linux_genie.py:107 applies it in `parse`. Unknown questions and non-str recipes are refused, and `unsupported_question` is returned.
- linux_pantheon.py:38,46,98 default to the new text and use the shared check.

**Original question and tests**
- test_linux_genie.py:111-116 cover trailing space, a missing period, and checklist with the compare text or the original wording. All must return `unsupported_question`.
- The earlier "open URL" negative test is kept.
- test_linux_genie.py:94 accepts both wordings through `parse`.
- test_linux_genie.py:171 replays the original wording and gets the same job (`duplicate`, same `task`, effects unchanged).
- builder-comparison.log shows job wo-9f5c292fbfb87f6a, offsets 54+57 and 52+59, a restart, `legacy_replay: true`, and a reopened edit.

**Startup fence**
- linux_genie.py:196-213 takes the lock and then sets up confinement and the notebook. `state_fd`, `identity` and `fingerprint` are published only after all of that succeeds.
- On any `BaseException` it sets `setup_failed`, closes the lock fd, and re-raises.
- linux_genie.py:216 refuses every later request with `restart_required`, before parsing.
- The pre-fix bug was that `state_fd` was set before `confine`, so a retry skipped confinement. That is closed.
- `lock_dir` failure sits outside the `try`, so "worker already running" stays a retryable `busy` and doesn't trip the fence.
- The service guards (`validate`, `release`, and the `confine` audit hook) are unchanged.
- test_linux_genie.py:81-102 injects a `confine` failure in a separate `-IB` interpreter. It checks `dependency`, then `restart_required`, no book or fd, an empty home, and a released lock.

**Pins and docs**
- Both pinned hashes in payload.json match the changed files.
- The new manifest SHA 424dd… equals the LF-normalized SHA-256 of payload.json.
- W14_DUAL.md has the new hashes and question text and a startup-failure paragraph.
- No stale 469e/634e hashes remain outside the packets.
- The diff touches only the five allowed files, so W28 and the Windows work are untouched.
- The before-security log and builder-security.log have identical JSON.

**Limits**
- Only a `confine` failure is injected. A failure after `confine`, such as in `connect`, takes the same `except` path but is not tested.
- The builder-security.log file is UTF-16 (a PowerShell redirect artifact), but its content matches.
- Not run: GTK display, guest, Windows, the full suite, model, DBOS.
