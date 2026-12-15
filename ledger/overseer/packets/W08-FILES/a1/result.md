BUILT | hive/W08-FILES-a1 | 29987667c0f9a76d65d62d0f7b3d6bbd600f7532

Changed scaffold/runner/file_primitives.py, scaffold/runner/test_file_primitives.py and reports/W08_FILES.md. Local Windows developer subset only. No runtime admission. Independent review remains open.

Commands at the integration root. Logs under ledger/overseer/packets/W08-FILES/a1/.

- python -IB scaffold/runner/test_file_primitives.py test — exit 0, builder-test.log, 2 tests.
- python -IB scaffold/runner/test_file_primitives.py contract — exit 0, builder-contract.log, 6 tests.
- python -IB scaffold/runner/test_file_primitives.py security — exit 0, builder-security.log, 7 tests.
- git -c core.whitespace=cr-at-eol diff --cached --check — exit 0. Exact staged paths confirmed.

1. Workflow checks HIVE-021 through HIVE-026 on approved synthetic files, including exact name recall, ZIP bytes and round trip, abc SHA-256, forced digest collision, logical size and unchanged sibling.
2. Contract checks W02 pins, historical collisions, W04 grant binding, expiry, revocation, replaced policy and gateway, STOP, changed answers and incumbent receipt fallback. Workflow checks every real gateway request and replay.
3. Security checks physical scope replacement, aliases, hardlink, simulated reparse and type changes, inaccessible paths, count and byte limits, unsafe archives, collisions and inert requests. Report documents operating limits.

Failure class none. Known elapsed 464 seconds from first recorded local timestamp to commit. Full wall time, token counters, peak RAM/VRAM and per-call subscription cost unknown because unavailable.
