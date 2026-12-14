ACCEPT
family=claude model=claude-sonnet-5-5 built_sha=10a35cc9de818b2418f08fb056730406d6f3d993

**Criterion 1 (PASS).** The old code compared only against the incoming `work_id`, so a receipt for a different work ID was not treated as a conflict. `receipt_effect.py` `_inspect` now compares the whole canonical document. A different ID or a different result raises `Conflict`, and the file bytes and name stay unchanged (`test_replay_and_conflict`, `before-reproduction.log` foreign_action=Conflict). Exact replay returns `exists_identical`. A truncated prefix, including a zero-byte file, CRLF or a cut between CR and LF, is hard-linked as `.partial.<mtime_ns>` with the original bytes intact (`test_prefix_recovery`, `before-replay-control.log`).

**Criterion 2 (PASS).** `write_once` validates the incoming receipt before `mkdir` or any other filesystem write. The following are refused: bad status types, missing fields, duplicate keys at any depth, NaN, Infinity and 1e999, and malformed JSON (`test_invalid_incoming_never_mutates`). Stub receipts pass validation. Non-UTF8 or non-prefix content in an existing file raises `Conflict`. `PermissionError` propagates and nothing is displaced (`test_unreadable_and_collision`).

**Criterion 3 (PASS).**
- Publication uses create-only `os.link`.
- Cleanup removes only this call's own stage file. Sentinel and foreign `.tmp` files survive, including after injected fsync and link failures.
- The two-writer and six-writer races each give one `created` and no stray partial files.
- The durable validator, DBOS torn matrix and continuation controls, and the Windows owned-restart check all passed. The restart check shows two replays and a refused conflict, with a single receipt.

**Objections (non-blocking).**
- No Linux execution evidence. Linux behavior is reasoned from hard-link semantics only.
- `_quarantine` calls `path.samefile(evidence)` inside its exception handler. That call can itself raise and hide the original `Conflict`.
- Recovery can free the name before the final link. This is documented, and the next run takes the `created` path.
- The unlink checks can be raced by a hostile writer, and power-loss durability is unproven. Both are documented limits.
- Single-driver scope only. Candidate inference stays NOT_RUN.