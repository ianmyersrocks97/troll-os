# W05 a1 BUILT

Branch `hive/W05-a1` at `c42268a8a762950ede6e6e8eac7ad3b5ca7cbacd`. EXTEND.
Changed `scaffold/durable/owned_pipeline.py`, `scaffold/durable/test_owned_pipeline.py`, `docs/W05_GAPS.md`. Staged exact paths and whitespace check passed.

Commands from the assigned worktree root, logs under `ledger/overseer/packets/W05/a1/`.

- `python -IB scaffold/durable/test_owned_pipeline.py test` exited 0, `builder-test.log`.
- `python -IB scaffold/durable/test_owned_pipeline.py contract` exited 0, `builder-contract.log`.
- `python -IB scaffold/durable/test_owned_pipeline.py security` exited 0, `builder-security.log`.

1. Test and security observed worker and grandchild handles before and after exit 83 or CANCEL. Unrelated control survived both. Cancellation stopped before publication.
2. Test rejected a simultaneous attempt and recovered HX-W05-a61d77ae7b1cefb2e3c05f84 from DBOS PENDING/4 to SUCCESS/5. HIVE preserved four checkpoints, recorded INTERRUPTED then OK, and matched the receipt digest. Exactly one receipt retained its bytes, file ID and timestamp through reconciliation and replay.
3. Contract verified normal execution, replay and rejection of changed question or answer. Security rejected a swapped store and invalid IDs. Pinned Windows runtime, public read-only SQL, stub NOT_RUN. Private trusted scratch required because DBOS automatically recovers at launch. No live route, controller or remote-effect claim.

Failure class none. Measured 451 s from initial authority check to commit. Token counters and peak RAM/VRAM unknown, unavailable in this session. Subscription cost unmetered.
