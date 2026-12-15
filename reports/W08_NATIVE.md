# W08 | Native development proof

**REUSE_EXACT** for the existing owners. The [integration test](../scaffold/runner/test_native_workflow.py)
adds one offline report exercise and a separate supervised test of the existing tool family.
Five accepted suites cover **26 distinct operations on 21 W02 master IDs**. Count each executable
name once. Opposite conversions, packing and extraction have different inputs and outputs.
Arguments, replays, approval checks, tests and the preview receipt add no operations.

## Reproduce on the integration checkout

At `D:/hive-work/hx-resume-20261213/integration` use the existing system Python 3.11.9
at `C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe` as `python`.
Use the assigned local worktree with the prior packet evidence present. An arbitrary clone
lacks that evidence, the pinned runtime, Windows binaries and local Git history.

```text
python -IB scaffold/runner/test_native_workflow.py test
python -IB scaffold/runner/test_native_workflow.py contract
python -IB scaffold/runner/test_native_workflow.py security
```

| Group | Builder checks | Exit | Wall seconds | W08/a1 evidence |
|---|---:|---:|---:|---|
| test | 2 | 0 | 6.76 | `builder-test.log` |
| contract | 1 | 0 | 1.77 | `builder-contract.log` |
| security | 3 | 0 | 2.14 | `builder-security.log` |

Measured with a local stopwatch including launcher overhead. Each final log matched its
initial run byte for byte. One group has a 120 s child timeout, a 4 KiB stdout cap and
no permitted stderr. Each private workspace is removed and absence checked before success.
The launcher checks the W05 preflight digest, interpreter, lock, recorded RECORD files,
public database, SQL checker, catalog, owner files and reviewed test modules. The isolated
child uses only the admitted `python-no-build-s0-02-fix` interpreter, `-IB`, private home,
cache, state and temp paths and disabled telemetry. No model or paid API call in the tests.
Builder subscription cost, token counts and peak RAM/VRAM are unmetered here.

## Report and independent checks

The test computes the reference first. Two fixed read-only base-table selects through
[sqlcheck](../evals/hive_sql/sqlcheck.py) count orders by customer and retain every
customer, including those without an order. The separate `data_shop` join must match
every pair in descending count and ascending ID order. The second fixture assigns
consecutive IDs 1 through 36, with count *i* occurring *i + 1* times from 0 through 7,
then applies the same sort. Only this public fixture and synthetic data are in scope.

| Observed | Customers | Orders | Customers with 0, 1, 2, 3 orders | Customers with 4, 5, 6, 7 orders |
|---|---:|---:|---|---|
| Public SQLite | 40 | 120 | 6, 6, 6, 4 | 7, 6, 3, 2 |
| Changed | 36 | 168 | 1, 2, 3, 4 | 5, 6, 7, 8 |

1. Validate the typed rows with null tier. Require exact canonical CSV and JSON round trip,
   rational summary including mean and median, and all eight frequencies. The counter uses
   the returned JSON. Independent expectations use ordered pairs and per-bucket counts.
2. Feed those frequencies to `pdf_create`. Check the two-page tree, media boxes, object
   references, stream lengths, black fill and every rectangle. Bars start at x = 9, 24, 39,
   54 and y = 12, with width 9 and height six times the customer count. Check xref offsets,
   trailer and end of input. Require `pdf_read` to return the same ordered pages.
   Stream hashes cover exactly the declared bytes from `0 g` through the final drawing LF.
3. The ASCII index uses `page,bar,orders,customers`, one-based positions and final LF.
   Compare every byte to the reference. Pack only `chart.pdf`, `index.csv`, `orders.csv` in
   that order. Compare the entire ZIP to the separate FILES fixture writer, read every name
   and byte and check CRCs with stdlib zipfile. A new `file_unpack` scope must recover all
   three members. Rebuild with fresh grants and require identical output before preview.

The two JSON lines in `builder-test.log` contain the observed aggregate counts and full SHA-256
of the table, index, PDF, each stream, ZIP and private receipt. Public and changed ZIPs were
`ed965b1ae0011cddd28b3b71acd9b39d3ed0bc263d01c8ec827482851daf8472` and
`878d15db250a1315c3cac6fdd8865d144de418273b1cbdcc6c0f0715501e32a4`.
No customer rows, instructions or artifact contents are logged.

## Authority and failure controls

One test-only subclass combines DataHost and PdfHost over FileHost and the
[W04 ReceiptHost](W04_AUTHORITY.md). The existing pinned bridge loads the permission
owner. The trusted driver fixes a SHA-256 work ID over source identity, typed input,
canonical table and index hashes, required page values, names and output profile before
seeing answers. Only independently verified intermediate bytes can become inputs. It
owns fresh directories, expected digests, destinations and 60 s grants. Only bound submits
take data. Each original binding uses the same real DecisionGateway. A pass-through spy
checks the precise permission request, tool, allowed root, path and digest on every
successful step. Hosts require matching version 1 ALLOW. Revoked retries are denied.
No caller-selected SQL, command, external target, mutable policy or real Store is involved.

W04 stages one private `NOT_RUN` preview per sample through W05 `receipt_effect.write_once`.
Its input digest covers the stage request with that work ID. Routes remain stub and usage
empty. The independent artifact observations above supply the operation evidence.
Replay returned `exists_identical` with the same bytes and file identity. An independently
bound preflight at the same destination returned `conflict`, leaving the sole receipt intact.

Security controls rejected a table swapping all 0/1 assignments while conserving the
entire histogram, reversed ties, swapped plot pages, changed page tree and incorrect
index even inside freshly rebuilt ZIPs. Appended archive bytes also failed real unpack.
Changed private source bytes after binding, wrong task, expiry, revocation and real private
STOP denied the affected steps. No rejected preview left a receipt. The public fixture
stayed pinned. Stable trusted code, local paths, runtime and an exclusive driver are
assumptions. Hostile concurrent filesystem mutation and arbitrary code are outside scope.

## Accepted coverage and limits

[W01](W01_OWNERSHIP.md) retains the capability contract, registry, graph, Store, executor
and permission owners. [W02](W02_CATALOG.md) supplies offline names and IDs.
The contract group compares each actual `OPERATIONS` mapping to its separately pinned
family test expectations and checks each ID appears once in the pinned catalog.
For each packet below under `ledger/overseer/packets/`, it checks pinned `integration.json`,
the `review.md` ACCEPT and built commit, before/after exits and revisions, and the
`after-test.log` hash and actual case list. Full historical checks remain in those suites.

| Accepted packet | Integrated revision | Existing adapter and proof | Ceiling |
|---|---|---|---|
| W08-FILES/a1 | `a6d24a95fa99` | [FileHost](W08_FILES.md) | 32 entries, 4 levels, 40 characters per segment and 96 per name. 65,536 bytes per file, 262,144 total, 278,550 per input ZIP. |
| W08-DATA/a1 | `da7761c254b8` | [DataHost](W08_DATA.md) | 256 rows per table, 65,536 ASCII bytes, JSON depth 3. SQL uses the pinned public database, 257-row overflow probe, 5 million steps per query and 5 s lock timeout. |
| W08-MEDIA/a1 | `8a560e32c403` | [MediaHost](W08_MEDIA.md) | Synthetic mono WAV only, 8–48 kHz, 1–32,746 frames. PCM8 up to 32,790 bytes and PCM16LE up to 65,536. |
| W08-PDF/a1 | `1e7beb442295` | [PdfHost](W08_PDF.md) | Canonical 72-point square pages with four integers 1–8 each. 1–8 pages and 4,096 bytes per document. |
| W08-TOOLS/a1 | `99d2fa9ee8a5` | [ToolHost](W08_TOOLS.md) | Fixed local pins and arguments. 4 KiB input, 8 KiB output, zero stderr. 5 s per ordinary helper, 50 s around the W03 helper. |

| Owner | Executable operation | W02 ID | Reviewed check and scope |
|---|---|---|---|
| FILES | `file_list` | HIVE-021 | Physical verification of seven approved manifest entries. Browse only, no rename or move. |
| FILES | `file_find` | HIVE-022 | Two exact basename matches in scope, excluding partial names and siblings. |
| FILES | `file_pack` | HIVE-023 | Fixed metadata and canonical ZIP bytes against an independent fixture writer. |
| FILES | `file_unpack` | HIVE-023 | Exact in-memory recovery, traversal and noncanonical ZIP refusal. |
| FILES | `file_checksum` | HIVE-024 | SHA-256 known answer for abc. |
| FILES | `file_duplicates` | HIVE-025 | Byte comparison under forced hash collision. No deletion. |
| FILES | `file_usage` | HIVE-026 | 11 logical bytes. Allocation unknown, inaccessible input denies the whole scope. |
| DATA | `data_csv` | HIVE-070 | Three-field JSON to LF CSV with empty null tier. |
| DATA | `data_json` | HIVE-070 | Canonical CSV back to typed JSON. No spreadsheet support. |
| DATA | `data_active` | HIVE-141 | Positive counts in descending order with ID tie break, 34 public customers. |
| DATA | `data_shop` | HIVE-143 | Fixed read-only left join with explicit zero counts. SQL owner is sqlcheck. |
| DATA | `data_validate` | HIVE-145 | Ordered immutable rows, unique integer IDs 1–999999, counts 0–256, restricted tiers. |
| DATA | `data_join` | HIVE-146 | Two tables. Collapse exact repeats and refuse conflicts or orphans. |
| DATA | `data_summary` | HIVE-147 | Customer, order and zero counts, extrema, rational mean and median. |
| MEDIA | `audio_convert` | HIVE-323 | PCM8 to signed PCM16LE. Independent wave decoding of vector and changed tone. |
| MEDIA | `audio_trim` | HIVE-324 | Exact frame interval, including frames 8 through 71 of 96. |
| MEDIA | `audio_normalize` | HIVE-324 | Peak 1–32767, half ties away from zero, silence preserved. Tone output peak 10000. |
| PDF | `pdf_create` | HIVE-043 | Vector bar documents with independently checked pixels in the prior suite. |
| PDF | `pdf_read` | HIVE-043 | Ordered values and page count. Reject noncanonical content. |
| PDF | `pdf_split` | HIVE-044 | One nonempty zero-based half-open interval. |
| PDF | `pdf_merge` | HIVE-044 | Two to eight inputs, eight pages total maximum. Changed order checked. |
| TOOLS | `system_probe` | HIVE-501 | Only pinned Git 2.55.0.windows.3 and Python 3.11.9. |
| TOOLS | `git_inspect` | HIVE-164 | One fixed receipt merge, two parents, ancestry and three changed paths. |
| TOOLS | `source_locate` | HIVE-162 | AST spans and diff digests of write_once and validate_text only. |
| TOOLS | `library_build` | HIVE-171 | Reproducible 6,033-byte single-module ZIP with isolated import smoke check. |
| TOOLS | `test_regression` | HIVE-167 | W03-TEST owns replay_and_conflict. Original exit 1 and repaired exit 0, both replayed. |

DATA, MEDIA and PDF check 10 s deadlines at boundaries. They cannot interrupt blocked
calls. MEDIA evidence includes the actual vector and changed-tone measurements in its
accepted log. The PDF suite used Windows.Data.Pdf on three prior fixtures at 96×96.
This report checks its own chart bytes and geometry without starting a renderer.

## Process ownership and fallback

The separate tool test passes only the exact W08-TOOLS test launcher to the pinned
`processes.owned_run` with empty input. It checks a Windows kill-on-close Job assigned
before resume, no stop reason or stderr, exit zero, exactly four expected cases including
the real regression, and unchanged scratch directory identities. The outer Job polls
STOP and a 4 KiB output threshold and has a 95 s timeout. The inner accepted launcher
limits its own child to 80 s. Standalone helper timeouts do not supervise grandchildren.
[W05 cancellation evidence](../ledger/overseer/packets/W05/a1/after-security.log) at
`023d7b6e2f50` separately recorded worker and grandchild exit on CANCEL, an unrelated
control left alive and cancellation before receipt publication. No new cancellation
trial was run here.

Rollback is to stop this optional test and continue using the five independent family
entry points and W04 preview under their own approvals. Denials never trigger bypass.
No runtime installation, change of owner, registration or activation occurred.
Live occupancy, complete master capability coverage, W03 or W09 completion, sealed
verification, OS/device operation, real publication and production release remain
outside this proof.
