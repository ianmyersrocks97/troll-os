# W08-PDF | Local vector diagrams

**EXTEND** the [W01 runner](W01_OWNERSHIP.md) using the [W02 masters](W02_CATALOG.md),
[W04 grant](W04_AUTHORITY.md), [W08 file host](W08_FILES.md) and
[media scope check](W08_MEDIA.md). The [adapter](../scaffold/runner/pdf_primitives.py)
uses the standard library. The document converters in [Acquisitions](../docs/ACQUISITIONS.md)
do not cover this in-memory, byte-exact vector profile. Windows renders synthetic
controls only in the [tests](../scaffold/runner/test_pdf_primitives.py).

| Master | Operation | Request beyond work_id, operation and capability | Ordered documents | Result |
|---|---|---|---|---|
| HIVE-043 | `pdf_create` | `pages` | Empty tuple | Canonical PDF bytes |
| HIVE-043 | `pdf_read` | None | One | Ordered tuple of pages, count by length |
| HIVE-044 | `pdf_split` | `start`, `end` | One | PDF of the zero-based interval [start, end) |
| HIVE-044 | `pdf_merge` | None | Two to eight | PDF in document order, preserving each page order |

## Trusted invocation

After the test preflight, use one pinned Windows process and an exclusive
absolute workspace Path with plain `policy.yaml` containing `policy_version: 1`
and a newline. The trusted driver independently approves all inputs. Expose
only the returned submit function to plain data. For example, to create the
first test document use this driver code.

```python
import secrets, time
from scaffold.runner import pdf_primitives as pdf, stage_receipt as stage

host = pdf.PdfHost(workspace)
directory = workspace / ("pdf-" + secrets.token_hex(8))
directory.mkdir()
request = dict(work_id="HX-W08", capability="HIVE-043", operation="pdf_create",
               pages=((1, 3, 5, 7), (8, 6, 4, 2)))
docs = ()
grant = stage.Grant("HX-W08", "pdf_create", directory / "result",
                    pdf.input_digest(directory, request, docs), time.time_ns() + 60_000_000_000)
submit = host.bind_pdf(directory=directory, grant=grant)
answer = submit(request, docs)
```

Use a fresh empty child and grant per step. Bind the scope name, exact request
and ordered list of document SHA-256s in compact key-sorted ASCII JSON under
`scope`, `request` and `documents_sha256`. The W04 grant carries its SHA-256
and exact logical destination. The latter stays vacant. Each submission and
replay requires a matching version 1 PERMISSION_CHECK ALLOW. The host checks
physical scope, policy, expiry, revocation, workspace and ledger STOP before
and after the gateway and before returning an immutable Result. An invalid
binding raises ValueError. Failed submissions return `"denied"`. W08 file and
W04 receipt approvals stay separate. There is no automatic alternative route.

## Bounds

Only this PDF 1.4 serialization is accepted. Each page is a 72-point square
with four black bars at x = 9, 24, 39, 54 points, y = 12, width 9 and height
six times the value. Each page is a tuple of four plain integers from 1 to 8.
Pages and documents are tuples. Limit each document to 1–8 pages and 4,096
bytes. Merge accepts at most 8 pages total. Require plain integer ranges with
0 ≤ start < end ≤ source count. A split extracts one interval per approval.

The reader extracts candidate bar heights from bounded streams. Exact
re-encoding checks every byte including geometry, stream lengths, object
numbers, references, tree order, cross-reference table, trailer and final LF.
Each emitted PDF must decode to the exact expected pages. The ten-second
deadline is checked at operation boundaries. Blocked system calls, hostile
concurrent mutation and arbitrary code in the trusted process are outside scope.

## Builder checks

At the integration root use system Python 3.11. The launcher verifies the W05
preflight, interpreter, RECORDs, lock, SQLite fixture, CSV and reused host files.
It starts a private pinned child with an 80-second timeout. Scratch and logs
stay under `ledger/overseer/packets/W08-PDF/a1/`.

| Command | Exit | Cases | Evidence |
|---|---|---|---|
| `python -IB scaffold/runner/test_pdf_primitives.py test` | 0 | 2 | `builder-test.log` |
| `python -IB scaffold/runner/test_pdf_primitives.py contract` | 0 | 5 | `builder-contract.log` |
| `python -IB scaffold/runner/test_pdf_primitives.py security` | 0 | 4 | `builder-security.log` |

The workflow compares all bytes to an independent fixture writer that locates
object offsets in the completed body. It checks input digests through replay,
reads a second document, extracts both halves, then merges the second before
the first. Only the three fixed two-page fixtures pass to Windows after
independent byte equality and five OS-file hashes from the pinned W08 evidence.
The fixed PowerShell verifier takes base64 over stdin, uses Windows.Data.Pdf
in memory and checks 96×96 dimensions, five white gap or margin pixels and
32 opaque black or white samples per page. Limits are 1,024 input bytes,
65,536 rendered bytes per page, 128 stdout bytes and 16 seconds per fixture.

| Control | Black samples per bar, in page order | Whole PDF SHA-256 |
|---|---|---|
| Reference | (1,3,5,7) (8,6,4,2) | `4783773b2ca7af2b3942975c01c66648dc0fc15ac0fa5cf36f1853ff2e7b3760` |
| Changed | (3,1,7,5) (2,4,6,8) | `86bfca198e798a2aaa653b7c0a187ff1c53eb93d4166d37cce6c848ab749da06` |
| Reordered | (8,6,4,2) (1,3,5,7) | `61bd8bda4996cda9bf1fb71bfa3c97c0a9937467bb8c7d4774eba70c0d378174` |

All three had 36 black samples. Both wrong answers differed from the reference
pixel sequence. Contract and security controls cover hidden or malformed
content, order and scope tampering, collisions, oversized data, decision faults,
revocation, real workspace STOP, simulated ledger STOP and policy drift.
Separately approved file listing worked twice.

One local builder run per group. Subscription usage counters and peak memory
were unavailable. No arbitrary files, user documents, general PDF viewer,
text, external resources, Linux rendering, registration, shipping, service or
live activity. Runtime occupancy is unknown. Independent review, Inspect
verdicts and the remaining W08 tasks stay open.
