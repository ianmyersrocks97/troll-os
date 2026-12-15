ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=250d1c3f3adfa9367856ccfffdbd33e9b9faa0a1

I checked the root and found no STOP file in the integration root or `ledger/overseer`, and I made no writes. I did not re-run the tests. I relied on the recorded logs: both SHA-256 values match `before-checks.json`, and the exit code is 0. The packet `change.diff` is identical to `git diff 5c7f70a 250d1c3`. That diff is 11 added files, so no W28 file is modified. All 13 project hashes in `payload.json` match the files at the commit.

**Criterion 1 (real W28 path, pinned inputs, refusals): met.**
- `linux_journey.py:48-76` rebinds only platform operations onto the W28 Journey. Permission checks still go through the native `FileHost` check via `allow()` (`genie_workflow.py:133`). Evidence acceptance (S05) is unchanged (`genie_workflow.py:359`).
- The payload is pinned by `release()` (`linux_genie.py:66`), which refuses writable, extra or drifted files.
- Duplicate workers are refused by `lock_dir` (`linux_genie.py:166`).
- Path escapes, symlinks, hardlinks, STOP and missing state are refused by `validate()` (`linux_genie.py:44`).
- Unauthorized peers are refused by `SO_PEERCRED` (`linux_genie.py:92`).
- Strict request parsing is at `linux_genie.py:73-90`.
- `security()` in `test_linux_genie.py:80-107` covers these cases. `before-security.log` records them, and the full-run log has the same refusals.

**Criterion 2 (journey): met.**
- The `test_linux_genie.py` flow covers v1 compare and checklist from the same two notes, cited byte-range passages and the retrieval checkpoint.
- It covers a SIGKILL restart between requests, one resume (attempts==2), and replay returning the same task.
- It checks that envelope and receipt files and inodes are unchanged on replay.
- It covers a stale save refused, a save followed by a reopen after restart, a corrupted edit refused, and cancellation after restart.
- Errors carry actionable reasons (`linux_genie.py:191-199`).
- Model state and deterministic results are separate: `BASE` (`linux_genie.py:23`) reports `model=unavailable`, `model_calls=0` and `fallback=source_backed_recipe`.
- `create()` is idempotent, so a retried save is safe.

**Criterion 3 (GTK client, payload list, service wiring): met by source review only.**
- `linux_pantheon.py` has a mnemonic on every button, accessible names on the entry, combo and editor, a focus outline, an unsaved-edit prompt and a focus path.
- `payload.json` is an explicit whitelist, and `stage.py` writes read-only, create-only files.
- The service unit uses `AF_UNIX` only, `NoNewPrivileges`, and resource caps.
- `reports/W14_DUAL.md` states the GTK, systemd, guest, DBOS and model limits honestly.

**Defects: none blocking.** Limits and nits:
1. The recorded restarts are kills between requests. The fault injection exists but is unused here, so a crash between publish and ACCEPTED on Linux is untested.
2. The `sys.addaudithook` confinement (`linux_genie.py:140`) is in-process hardening, not a sandbox. The real boundary is payload integrity, the same-uid socket and the unit. `payload.json` is its own root of trust, so the image builder must check the manifest SHA `469e4192…` and payload SHA `634e7fe9…`.
3. `Worker.request` (`linux_genie.py:218-228`) sets `state_fd` before `confine()` runs. If setup fails in between, a retry skips the setup block. It fails closed only because of the import failure, so reorder it.
4. `model="unavailable"` is a constant, not a readiness probe.
5. A cancelled recipe is tombstoned for good, which is W28 behaviour.
6. WSL has PyYAML 6.0.1 where the pin is 6.0.3. The `PrivateTmp`, `MemoryMax` and `CPUQuota` settings may not apply in a user manager. Neither is tested.

NOT_RUN: GTK display and keyboard, guest boot, systemd activation, DBOS, models, power-loss durability, mounts.
