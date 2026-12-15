# W08-TOOLS | Windows development proof

**EXTEND** the [W01 capability contract](W01_OWNERSHIP.md) with five
[W02](W02_CATALOG.md) IDs. [ToolHost](../scaffold/runner/tool_primitives.py)
inherits [FileHost](W08_FILES.md), the [W04](W04_AUTHORITY.md) gateway
and its receipt fallback. [W03-TEST](W03_TEST.md) owns the regression
verdict. No registry, Store, executor, catalog, policy or live route changed.
Runtime admission, current occupancy and production operation remain unverified.

## Measured results

| ID | Operation | Approved argument | Evidence |
|---|---|---|---|
| HIVE-501 | `system_probe` | `git_python` | Both pinned executables exited 0 with Git 2.55.0.windows.3 and Python 3.11.9. No broader inventory. |
| HIVE-164 | `git_inspect` | `receipt_merge` | Verified the two parents, local branch ancestry and exactly three path changes below. Read-only. |
| HIVE-162 | `source_locate` | `write_once` or `validate_text` | AST ranges moved from 58–94 to 120–156 and from 31–48 to 45–70. Unified diffs over each function have 31 additions and 31 removals, then 14 additions and 6 removals. Returns counts and a digest. No source editing. |
| HIVE-171 | `library_build` | `receipt_effect` | Built two identical 6,033-byte ZIPs. Each temporary zipimport installation loaded `receipt.zip/receipt_effect.py` from the fresh child’s private path and was removed. |
| HIVE-167 | `test_regression` | `replay_and_conflict` | One test per revision. The original missed the work ID conflict and exited 1 after 3 checks, 2 links and 1 rename. The repair exited 0 after 6 checks, 1 link and no rename. Both reproduced on replay. |

The fixed merge `3b7f94fac0e037a74a08b2287929e246251d2780` is an ancestor
of `refs/heads/hx/next03-20261213`. Parents in order are
`4c00967e87a87ce4ae0ec2e1d6af29be9cfdf494` and
`10a35cc9de818b2418f08fb056730406d6f3d993`.
The first-parent comparison added `docs/RECEIPT_RECONCILIATION.md` and
`scaffold/durable/test_receipt_effect.py`, and modified
`scaffold/durable/receipt_effect.py`. Only the fixed reviewed blobs are used.

The repaired writer SHA-256 is
`bd6eb0425f2de148b1d4a194193fe6e898cfd603238df3469bcc4241d23676c8`.
The single stored ZIP member yields archive SHA-256
`62f73a8c4f477957464f5fcc75aae47a4f0663fbcabad85e6638f031838a2537`.
The parent and isolated child check both before import. The child verifies
the loader and origin, then returns the canonical serialization digest and
actual validation results for the approved and mismatched work IDs.
No package manager, persistent install, native build or system path change.

## Host handoff

Use a fresh, trusted Windows driver with one exclusive private workspace
under `ledger/overseer/packets/W08-TOOLS/a1` at the assigned integration
checkout. Supply the W04 version 1 policy, then construct `ToolHost(workspace)`.
For each step create a new empty child named `tools-` plus 16 random hex
digits in lowercase. Independently approve exactly four plain strings
`work_id`, `operation`, `capability` and `argument` from the table and W04
work ID rules. `input_digest(child, approved)` hashes sorted compact ASCII
JSON with `scope` equal to the child name and `request` equal to that approval.
Create a W04 `Grant` with this digest, work ID, operation, logical destination
`child / "result"`, expiry in Unix nanoseconds and no vault reference.

Call `submit = host.bind_tools(directory=child, grant=grant, argument=argument)`.
Expose only `submit(request)` to plain data. Invalid bindings raise ValueError.
Use and replay each require the matching DecisionGateway ALLOW. Denials
return `"denied"`. Success returns `files.Result(capability, operation, value)`
with immutable canonical JSON bytes. Only the host retains the per-binding
W03 key and prior proof. Private stdin carries the key to the pinned helper.
A fresh nonce binds each reply, including a replay through W03. Only verified
sensor results leave the binding. No request selects code, paths, revisions,
tools, flags, test IDs or credentials.

## Checks and limits

Run the [test driver](../scaffold/runner/test_tool_primitives.py) with pinned
system Python at `D:/hive-work/hx-resume-20261213/integration`. The launcher
verifies W05 preflight, interpreter, lock, RECORD hashes and SQLite fixture
before the isolated gateway run. Logs are local to this task packet.

| Invocation | Builder result | Log |
|---|---|---|
| `python -IB scaffold/runner/test_tool_primitives.py test` | 4 passed, exit 0 | `builder-test.log` |
| `python -IB scaffold/runner/test_tool_primitives.py contract` | 5 passed, exit 0 | `builder-contract.log` |
| `python -IB scaffold/runner/test_tool_primitives.py security` | 5 passed, exit 0 | `builder-security.log` |

Controls cover wrong selectors, stale grants, expiry, revocation at the
gateway, STOP, hardlinks, redirects, changed pins, altered parents and
paths, mismatched evidence, empty tests, a damaged private archive and a
replaced archive. A forced wait timeout exercises cleanup on a real Git
process. The inherited receipt preview still creates one validated
`NOT_RUN` file and replays without duplicating it.

The host assumes a stable filesystem, reviewed code, installed runtimes,
trusted local Git metadata and a single driver. The pinned Git installation
has four links for the binary and two for the W03 wrapper. Root and
worktree pointer checks, isolated environment, disabled external config,
lazy fetching, protocols and optional locks guard local Git reads. W03
retains its own pins, subprocess settings and disposable scratch. No
hostile concurrent writer, arbitrary-code containment or network sandbox
is claimed. Grant and STOP checks apply before launches and on return.
They do not preempt a running trusted child. A detected replacement is
left for inspection.

Operation pipes cap input at 4 KiB and output at 8 KiB and reject stderr.
Git, version and smoke waits are at most five seconds each. The W03 helper
has a 50-second wait around its own five-second child waits. The test driver
allows 80 seconds per group and 4 KiB of sanitized status output.
Independent review and all production activation remain **NOT_RUN**.
