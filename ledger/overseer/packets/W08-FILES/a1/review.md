ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=29987667c0f9a76d65d62d0f7b3d6bbd600f7532

**C1 (typed family, real workflow): met.** `file_primitives.py:118-121` maps HIVE-021..026 to seven operations. The expected values do not come from producer logic: a hardcoded ABC SHA-256 (`test_file_primitives.py:453`), a separate `make_zip` writer (`:702`), `zipfile` readback (`:559-562`) and a hand-computed clean-room control in `before.json` (three varied inputs, 30 identity denials, 0 published). Duplicate grouping is byte-verified under a forced hash collision (`:574-578`).

**C2 (W04 authority, replay, fallback): met.**
- `_permit` (`:359-369`) sends the same PERMISSION_CHECK shape as W04 `_allowed`. It also checks kind, outcome, `inputs_sha256` and policy version.
- Each submit and each replay calls the gateway (`call_count == 2`, `:544`).
- Tests cover revocation (`:630`), expiry (`:627`), STOP (`:688`), policy replacement (`:659`), digest, scope and `vault_ref` mismatches (`:619`), and a result-path collision (`:809`).
- Output is in-memory only, so no duplicate effect is possible.
- The incumbent `NOT_RUN` receipt fallback works (`:602`), and the prior W04 tests pass (`before-prior-permissions.log`).

**C3 (path, link, size and archive safety): met.**
- Path names are checked at `:149` and the physical tree at `:268`.
- The tests cover count and size limits, hardlinks, aliases, type changes and unsafe archives (duplicates, aliases, traversal, forged sizes, repacking mismatch), and a result file left in the scope.
- Nothing in the code shells out, deletes, uses the network or runs untrusted code.
- Limits are documented in the report.

**Isolation:** I read only the allowed files and ran nothing.

**Objections (non-blocking):**
- Symlink, reparse and FIFO behaviour is simulated in these tests. Only the W04 tests use real symlinks.
- A hostile concurrent writer is out of scope, as the report states.
- `file_list` returns the approved manifest after physical verification, so it is not an independent listing.