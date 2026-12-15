# W03-COMPOSITE | Verified city index

**EXTEND** the [W03 host](W03_HOST.md) with a [development V7 check](../scaffold/durable/composite_verification.py)
for HIVE-429. A trusted host can count documents per city and follow each
citation to its source. [Existing owners](W01_OWNERSHIP.md) retain verification,
registration, DBOS and Store authority. The original single-document host
remains the fallback.

## Host contract

Call `run(job, expected, binding_key=key, cancel=event)` with detached stable
inputs and a private random 32-byte key retained for replay. Keep all results
private. The optional event is a host cancellation signal.

* Use `Job(work_id, "HIVE-429", "1", "city-index-v1", sources)`. Work IDs
  contain 1–64 ASCII letters, digits, hyphens or underscores. Supply an ordered
  tuple of 2–8 distinct `Source(source_id, document)` records with unique IDs
  matching `[A-Z][A-Z0-9]{0,15}`. Each document permits 4,096 Unicode
  characters, with 32 KiB total UTF-8. Use exact types throughout.
* Supply a dictionary keyed by those IDs with one [exact target](W03_EXTRACT.md)
  per document. A city needs one supported, nonblank, complete labelled value
  of at most 128 characters. An absent or disputed city has no usable verdict.
  The target JSON and combined completion bytes each have a 64 KiB limit.
* Each fixed [producer](../scaffold/durable/extract_host.py) receives only
  its document after the existing restriction handshake. The host requests
  one result per source, replays each pass, and authenticates any rejection
  with the same pinned verifier. One genuine rejection yields a bound
  `Result` with `passed=False` and no index. Malformed or unbound evidence,
  transport failures and cancellation yield `None`.
* The projection sees only source IDs and completion strings. An
  `Index(documents, distinct, cities)` contains `City(quote, count, citations)`
  rows sorted by exact quoted text in Unicode code point order. Each
  `Citation(source_id, start, end)` uses zero-based Unicode character offsets
  with exclusive end. Citations sort by source ID. Compact UTF-8 JSON for
  the index is limited to 2,048 bytes.
* `verify(job, expected, children, index, binding_key=key)` checks supplied
  evidence independently. The oracle takes each expected span from trusted
  source text and requires the index to consume every source exactly once
  with the correct quote, identity and offsets. It separately checks order,
  row counts and totals. A well-formed wrong answer yields a bound negative.
  Only a complete, freshly checked pass earns credit.
* Task, child and decision HMAC-SHA256 domains separate the ordered job,
  all targets, reference slices, verifier policies, code and catalog pins,
  position, identity, child evidence, final answer and decision. The host
  checks the assigned catalog, host and verifier SHA-256 pins, uses the
  incumbent LF-pinned scorer and binds the local adapter bytes at import.
  `replay(original, job, expected, binding_key=key)` verifies a prior pass
  and compares tags in constant time. No producer, projection or publication
  runs on replay.

## Unavailable decisions

The first post-merge scoring run for a1 exited 1. The two-batch check read
`passed` from `None`. Its log identified neither the batch nor the failed
stage. Six subsequent suites passed on the same source revision, three
with timing traces. The cause of the missing decision remains unknown.
See `failure.json`, `after-test.log` and
`post-diagnosis.json` in `ledger/overseer/packets/W03-COMPOSITE/a1/`.

In a2 the tests check availability before reading a result. A test can supply
a fresh private list to the evaluator to receive one fixed stage label on
failure. A failed positive batch reports its fixed label and the stage.
Only the pinned host's exact timeout and cancellation errors receive those
specific labels. Other host failures stay grouped. The public calls supply
no list and still return no decision on unavailable evidence. A genuine
rejection still returns a bound negative with no failure label.

The controlled timeout below proves how this path behaves under a known
fault. It cannot establish what caused the a1 failure. Neither the evaluator
nor the test retries a failed source or changes the deadline.

## Builder evidence

Run the [checks](../scaffold/durable/test_composite_verification.py) at the
assigned integration root with the private packets present.

```powershell
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_composite_verification.py test
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_composite_verification.py contract
wsl.exe --distribution hexgenie --user hexgenie --cd /mnt/d/hive-work/hx-resume-20261213/integration --exec /usr/bin/python3 -IB scaffold/durable/test_composite_verification.py security
```

All three a2 commands exited 0. Private logs are in
`ledger/overseer/packets/W03-COMPOSITE/a2/builder-<mode>.log`.

| Mode | Checks | Observed result |
| --- | ---: | --- |
| test | 4 | Two three-document batches matched hand-written complete indexes. The first had two cities with counts 1 and 2. Reordering and replacing a source produced three cities with one citation each. Each replay repeated three real scores with no observed write opens, publication links, renames or launches. A real earlier quote lost to a later correction. Swapping citations failed despite correct counts and three passing children. The direct host still passed. |
| contract | 5 | Eight records totaling 32 KiB passed. Invalid inputs, type substitutions, excess sizes, missing or substituted children and stale evidence failed, including a changed target that still scored correctly alone. |
| security | 5 | Captured input matched only document bytes. Cancellation after the second handshake killed the waiting child and prevented a third. Simulated STOP blocked launch and invalidated a pending decision. Pin drift, scorer and transport faults gave no decision. A generic error containing “timeout” yielded only the fixed host stage. |

The timeout test stopped only its second producer after confirming readiness
on that child's output pipe. The first producer succeeded. The second hit
the real four-second deadline and the host killed it. There was one attempt
per dispatched document, no third launch, no projection and no decision.
The test checked reaping, closed pipes, descriptor counts and scratch
removal before a separate changed batch produced its full expected index.

## Scope

[Inspect](W03_INSPECT.md) exercises V1 exact results, V2 schema and V4
single-sample accuracy 1.0. [Extraction](W03_EXTRACT.md) and the host
enforce V2 exact span semantics. [Receipt regression](W03_TEST.md) exercises
V3 tests. [Rubric rehearsal](W03_RUBRIC.md) leaves V5 unknown pending
independent human anchors and calibration. No V6 hardware authority.
This V7 check covers only synthetic HIVE-429 documents and the final index.

The host, checkout, key custody, interpreter and standard library are trusted.
The fixed incumbent retains its four-second exchange deadline, per-child
limits, file-open restrictions and scratch cleanup. These checks establish
no general sandbox or network isolation. Models, sealed evaluation, live
routes, hardware and wider W03 acceptance remain **NOT_RUN**.
