# W08-FILES | Private Windows development run

**EXTEND** the [W01 capability contract](W01_OWNERSHIP.md) using the
[W02 identifiers](W02_CATALOG.md), stdlib operations and the
[W04 host](W04_AUTHORITY.md). This is the file subset of W08. The offline
catalog and historical inventory establish ID and operation spelling and
check for past collisions. Current occupancy, runtime admission and production
behavior remain unknown. No registry, executor, Store or live route changed.

| Catalog ID | Operation | Result and fixture proof |
|---|---|---|
| HIVE-021 | `file_list` | Sorted relative names with SHA-256 for files and `None` for directories. Seven entries, including an empty directory. Browse only. |
| HIVE-022 | `file_find` | Exact basename search for files only. Both approved `alpha.txt` paths, no sibling or partial match. |
| HIVE-023 | `file_pack`, `file_unpack` | Canonical ZIP bytes, then ordered relative names with bytes or `None`. An independent fixture writer, ZIP reader and original member hashes check the round trip. |
| HIVE-024 | `file_checksum` | SHA-256 hex. The fixed `abc` result starts with `ba7816bf`. A changed digest, operation or ID fails the answer check. |
| HIVE-025 | `file_duplicates` | Sorted groups of matching paths. A forced hash collision still separates unequal bytes. No deletion. |
| HIVE-026 | `file_usage` | The approved folder totals 11 logical bytes. Allocation is unknown. Any inaccessible path refuses the entire request. |

## Driver handoff

Use one fresh pinned interpreter and a stable private local workspace with
a single trusted driver. The driver supplies a plain `policy.yaml` containing
`policy_version: 1` and starts `FileHost(workspace)`. The derived W04 host loads
the pinned gateway once. It retains the original `bind` for receipt previews.

1. Create a private child named `files-` plus 16 random lowercase hex digits.
   Only its `source` directory may exist inside. Reserve `<child>/result` as
   the logical destination. A collision refuses the binding or replay.
2. Independently approve the ordered manifest of relative names and lowercase
   SHA-256 digests, using `None` for explicit directories. The four request
   strings are `operation`, `capability`, `work_id` and `argument`. Use the exact
   basename for find, the relative file path for checksum and `""` otherwise.
   `input_digest(child, manifest, approved_request)` hashes the compact,
   key-sorted ASCII JSON of `scope` (child name), `manifest` and `request`.
3. Supply a W04 `Grant` with the matching work ID, operation, absolute logical
   destination, digest and Unix nanosecond expiry. No vault slot is accepted.
   Call `host.bind_files(directory=child, grant=grant, manifest=manifest, argument=argument)`.
   Expose only the returned submit function to plain request data. Never make
   a grant from that data or provide an untrusted Python execution surface.
4. Each accepted request and replay requires its own matching version 1
   `PERMISSION_CHECK` ALLOW from HIVE. The host checks physical identities,
   exact names and content digests. Revocation, expiry, policy replacement,
   workspace STOP or `ledger/overseer/STOP` cancel access. Failure returns
   `"denied"` without details. Invalid host bindings raise a generic ValueError.
   Success returns immutable `Result(capability, operation, value)` in memory.
   The test driver feeds pack output into a fresh approved scope containing
   only `archive.zip`. Neither operation publishes or extracts to disk.

## Bounds and verification

Only canonical lowercase ASCII segments, at most 40 characters each, 96 per
relative name and four levels. At most 32 entries, 65,536 bytes per file and
262,144 total. Unpack separately bounds its sole ZIP input at 278,550 bytes,
checks central directory limits before parsing and requires byte-identical
repacking. Only the pinned runtime's canonical deflate output and explicit
directory records are supported. No general archive interchange, rename,
move, indexed search, platform portability or protection against a hostile
concurrent writer or compromised host is claimed.

Run at the assigned integration root with the historical W02 and W05 files
present. The isolated launcher checks W05 preflight bytes, interpreter,
RECORDs, lock and SQLite fixture before loading W04 in a bounded child.
All scratch and logs stay under `ledger/overseer/packets/W08-FILES/a1/`.

| Command | Builder result | Evidence |
|---|---|---|
| `python -IB scaffold/runner/test_file_primitives.py test` | 2 passed, exit 0 | `builder-test.log` |
| `python -IB scaffold/runner/test_file_primitives.py contract` | 6 passed, exit 0 | `builder-contract.log` |
| `python -IB scaffold/runner/test_file_primitives.py security` | 7 passed, exit 0 | `builder-security.log` |

The tests use a real Windows hardlink and physical directory replacement.
Reparse, symlink, FIFO, access faults and ledger STOP are simulated. Scratch
workspace STOP is real. Unsafe names, duplicate members, forged sizes,
unsupported types, changed inputs, output collisions and injected authority
are refused. The unchanged W04 binding creates and replays a validated
`NOT_RUN` receipt as a fallback. A denied file request never gains an
alternative route. Independent review and the remaining W08 families are open.
