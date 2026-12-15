# W03-TEST | HIVE-167 receipt regression

**EXTEND** the [W03 verify/replay contract](W03_INSPECT.md) with a
[host-only V3 check](../scaffold/durable/regression_verifier.py) for the
[W05 receipt writer](../docs/RECEIPT_RECONCILIATION.md). This tests one
historical pair. The [existing owners](W01_OWNERSHIP.md), Inspect scorers
and direct W05 tests remain unchanged. Rollback consists of continuing to
use the direct W05 tests. No registry or engine wiring changed.

## Result

Both trials ran `test_receipt_effect.Publication.test_replay_and_conflict`
from the reviewed revision. The LF test SHA-256 is
`441f9f7a1fdbb98cfb504c3cbd295d78f1131e917170a443597a38c8b2280a6f`.

| Writer revision | Tests | Assertions reached | Links | Renames | Exit | Result |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `4c00967e87a87ce4ae0ec2e1d6af29be9cfdf494` | 1 | 3 | 2 | 1 | 1 | FAIL as expected. A different work ID failed to raise Conflict. |
| `3b7f94fac0e037a74a08b2287929e246251d2780` | 1 | 6 | 1 | 0 | 0 | PASS. All three conflicts preserved one byte-identical receipt. |

The original report SHA-256 was
`a28dc3b209100a6a3ed67cdf5edbdaba22395187f80ae04afa4d090f77a19683`.
The repaired report SHA-256 was
`f0352e6afd90bafed5454f33431815c3b17f60696c30a039d3807168072e173d`.
Replay reproduced both. The private test log also records the full stdout
digests, which change with the request challenge.

## Host interface

Call `verify(job, out, policy="w05-receipt-conflict-v1", binding_key=key)`.
The host retains a private random 32-byte key and supplies a detached job.
Use only these fields.

| Field | Required value |
| --- | --- |
| work_id | 1 to 128 ASCII letters, digits, underscores or hyphens |
| route | `HIVE-167` |
| version | String `1` |
| artifact | `w05-receipt-writer` |
| revision | Full writer revision above |
| oracle | Exact test ID above |

The only producer field is `out["sha256"]`, the corresponding writer blob
digest. The host always fetches all three pinned Git blobs and runs the
original first. A matching digest alone confers no pass. The child reports
the observed assertions, result, case identity, revision, code hashes and
filesystem operations. The host requires exact canonical report bytes,
a matching request hash and the expected exit. Unexpected failures stop
the pair. Invalid evidence returns `None`. A reproduced regression returns
authenticated evidence with `passed=False` for the original and `passed=True` for
the repair.

`replay(original, job, out, policy=policy, binding_key=key)` accepts only a
prior pass after rerunning both trials with a fresh challenge. HMAC-SHA256
binds the earlier challenge, policy, host inputs, producer projection,
adapter, pins and both complete reports. Each child receives only the
challenge, fixed revision and pinned bytes.

## Reproduce

From `D:/hive-work/hx-resume-20261213/integration` under Windows Python
3.11 with the private packets present, run the [checks](../scaffold/durable/test_regression_verifier.py).

```powershell
python -IB scaffold/durable/test_regression_verifier.py test
python -IB scaffold/durable/test_regression_verifier.py contract
python -IB scaffold/durable/test_regression_verifier.py security
```

All three commands exited 0. Two pair tests cover real operation counts
and replay. Three contract tests reject altered identities, producer
claims, stale or incomplete reports and exit mismatches. Five security
tests cover source and root drift, output bounds, a simulated timeout on a
real child and early termination on corrupted output. Every test compares
the parent file hashes and packet scratch inventory before and after.
Logs stay in `ledger/overseer/packets/W03-TEST/a1/builder-<mode>.log`.

The verifier trusts the host, installed runtime, local Git installation
and private packet. Each process has a five-second wait limit. Pipe reads
allow 8 KiB of Git output or 1 KiB of test output and reject any stderr.
Each `-IB -S` trial has fresh packet-local scratch, a synthetic module path,
at most four write opens and at most two publication links to receipts
of up to 1 KiB. These guards apply to the fixed reviewed sources. General
code execution, sealed evaluation, live routes and DBOS remain **NOT_RUN**.
