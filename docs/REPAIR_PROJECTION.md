# REC-01 private repair operations

**EXTEND** the [offline Inspect adapter](REPAIR_INSPECT_CANDIDATE.md) and its
[lease handling](REPAIR_LEASE_RELEASE.md). This is an unregistered verifier
helper. The built-in route, evaluation, scorer, fixtures and settings stay
unchanged. No live engine, real sample, model or VERIFY run was attempted.

## Host contract

The trusted host owns one lease, one exact Inspect 0.3.297 proxy and the
corresponding class from `repair_provider`. Bind them once with
`RepairProjection(provider, proxy)`. The host alone selects the class, proxy
and synthetic UTF-8 bytes. In order, call `perform` with these arguments.

| Call | Effect | Host result |
| --- | --- | --- |
| `Action.WRITE, data` | Write `FILES[1]` with the existing size limit and byte-for-byte readback | None |
| `Action.READ` | Read that file as strict UTF-8 | Text |
| `Action.EXEC` | Submit only `COMMANDS[0]` | Original validated ExecResult, including nonzero exits |

Keep those results in the trusted process. Export only `audit`, an immutable
snapshot of at most three action and success/failure pairs. Rejected input
cannot supply audit labels. Concurrent calls and retries on a stopped sequence
are refused before submission. Any failure ends the sequence. Nonzero exit
records failure. Malformed, inconsistent or uncertain results raise a fixed
error. Command output with a replacement character is conservatively rejected
because the adapter substitutes that character for invalid bytes. Cancellation
is re-raised without caller text after the adapter joins its worker.

The host must always await sample cleanup, including after cancellation.
Failed entry or release invalidates the run even if earlier operations
succeeded. Audit records describe individual operations only. Never resubmit
after ambiguous transport failure. The provider owns release and reconciliation.

## Evidence and limits

The pinned proxy normally records file input, file output and command output.
Each private call enters the proxy's public `no_events()` separately. The
helper checks the pinned proxy's event state before dispatch and on normal
return. The scope is task-local and can propagate to spawned tasks. The helper
creates none. Only the adapter's existing joined worker runs inside it.
The lease owner starts before these scopes. Independent tasks and unrelated
proxies keep their events. The host, provider and installed Python code are
trusted. This test gives no OS isolation or confidentiality guarantee about
other loggers, external consumers, prior runs or real data.

From the worktree root use the admitted Windows
`D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe`
with `-IB scaffold/transport/test_repair_projection.py <mode>`. Run each
mode separately. The wrapper checks interpreter, lock, Inspect RECORD and
proxy/transcript source hashes, then runs only itself in a temporary packet
profile. The synthetic engine uses private socket pairs and never executes argv.

| Mode | Observed offline controls |
| --- | --- |
| `test` | 3 ordinary events with generated text, 0 additional private events, 3 ordinary events after restoration. Nonzero exit remains visible as failure. |
| `contract` | Overlapping ordinary calls, lost transport, failed readback, repeated cancellation, one deletion and one release, entry and teardown faults. |
| `security` | Unsupported bindings and actions, absent or failing scopes, malformed contents and results, content-free errors and restored events. |

The controls use distinct in-memory markers so the private marker can be
checked against the entire transcript, attachments, audit and captured logs.
The command result is scripted. These controls do not establish engine
availability or score a repair.
