# HI-03 and L16 | Synthetic HIVE keyword recall

**EXTEND** the [W04 authority check](W04_AUTHORITY.md) and reuse the
[W11 pinned launcher checks](W11_RECIPE.md). This is a local control for
[HI-03](HARNESS_ADMISSION.md#hi-03-retrieval). Independent review, runtime
admission, H3XC0RTEX, semantic HIVE-423 retrieval and live routes remain
`NOT_RUN`. Nothing is registered, installed, promoted or published.

## Reproduce

Run from the assigned integration root with the W04, W05, W11 and HI-03
preflights present. Each command creates one private fixture, starts fixed
children and removes the fixture after use. Builder logs sit beside the
HI-03-SCOPE a1 brief.

```powershell
python -IB scaffold/runner/test_scoped_recall.py test
python -IB scaffold/runner/test_scoped_recall.py contract
python -IB scaffold/runner/test_scoped_recall.py security
```

## Labelled keyword recall@5

The test fixes ten generated swatches and four synthetic namespaces before
opening the Store. For one query, `blue swatch`, the relevant labels are
slots 1 and 2 of `user/a`. Slot 3 is unrelated. Three earlier `agent/a`
keys and three earlier `persona/a` keys also match. The later `user/ab`
key repeats an exact matching value. The limit is five. No other scope
counts toward recall.

| Same Store after restart | Relevant hits | Recall@5 | Other scopes returned | One lookup |
| --- | ---: | ---: | ---: | ---: |
| HIVE global search, negative control | 0 of 2 | 0% | 5 | 2.656 ms |
| Approved exact keys, then keyword filter and cap | 2 of 2 | 100% | 0 | 40.419 ms |

The one global search ran with four separate synthetic approvals. Three
agent and two persona matches filled the limit. Filtering those five
afterwards would leave zero hits. The baseline times only the HIVE call.
The scoped timing includes binding, permission and integrity checks.
Both ran warm, in that order. This single counterexample estimates neither
typical latency nor general retrieval quality.

The separate hash-checked HI-03 a1 control saw all three verified matches
from two namespaces. Deindex of one namespace removed two retrieval rows,
leaving its similarly named sibling, four artifacts and six audit rows.
Expiry sweep removed zero and retained the scratch entry. This trial
offers no TTL guarantee.

## Checks and observations

- **Restart and replay.** One HIVE Store with its own MemoryStore wrote
  ten index rows, ten audit receipts and ten artifacts. A fresh child
  replayed all four creates with zero database changes. The in-memory
  export returned only slot, swatch, synthetic source and source digest
  (448 compact JSON bytes). Withdrawing one exact leaf left nine index
  rows, eleven receipts and all ten artifacts. Stale lookup and re-create
  were denied. A third interpreter repeated withdrawal with no new writes.
  The original HIVE exact-key fallback missed the withdrawn slot and found
  the survivor. Scoped lookup retained the sibling and export omitted the
  retired slot. The host never returns raw records, path references or
  audit bodies.
- **Contract.** All four independent label sets and the exact artifact
  opens matched. Nineteen malformed inputs were refused before any value
  read. Repeated submissions under one grant had no new effect. DDL was
  refused. An extra artifact invalidated the next launch before SQLite
  connection or payload access.
- **Authority.** The trusted launcher supplies a normal W04 grant with an
  exact destination, expiry and digest over the subject, namespace,
  operation, sink, fixed query and evidence. Evidence binds synthetic
  source, keys, values and applicable witnessed event times. Only an
  exact plain request can use the binding. The real gateway must return
  a matching version-1 `PERMISSION_CHECK` decision. Grants are rechecked
  around each operation, before value access, effects and commit or release.
  Index and audit bytes must match the reconstructed canonical records
  before an exact HIVE read. Its content-address check and a second payload
  comparison precede projection.
- **Faults.** Sixty-two denials made no artifact read or database change.
  Cases included wrong roles, substituted grants and decisions, expiry,
  revocation during a decision, actual fixture STOP, policy drift, path
  aliases, hard links and swapped artifacts. Revocation after one approved
  read prevented further reads and release. A changed equal-length swatch
  with restored timestamps needed one authorized read to detect corruption
  and returned nothing. Direct fixture faults substituted a sibling ref,
  removed an index row, inserted an extra descendant and changed an audit
  row. Separate evidence checks caught each fault inside the rollback.
- **Interruption.** A child exited with code 73 after actual deindex inside
  an uncommitted transaction. A fresh interpreter rejected the unsealed
  state before connecting or opening any payload. No recovery, retry or
  promotion followed. All three parent commands exited zero and confirmed
  cleanup.

## Limits and trust

The W05 interpreter, lock and package RECORD hashes, W11 checks, gateway
bridge and 118 pinned source and data files were checked before use.
The launcher uses isolated Windows Python 3.11, a private profile and
temporary directories, a 60-second timeout per child and no nested process,
network, extension load or external write route. SQLite permits a single
fixture connection, no attachments, 128 pages, 4 KiB values and fixed
queries. File checks cap the fixture at 2 MiB and 22 entries, each artifact
at 1 KiB and each projection at five rows and 1 KiB. Observed closed
test storage was 40,538 bytes and the interrupted fixture held 73,303 bytes.
Peak disk usage was unmeasured. The three commands took 8.390,
4.437 and 5.797 seconds. No paid API, inference or GPU work was requested.
Peak RAM and VRAM were unmeasured.

The trusted parent keeps receipt times and a closed database and file
identity digest in memory. It stores no second retrieval index. Losing
that evidence means refusing continuity. File identity checks do not hash
unrelated payloads. Each selected value must pass its content hash. Audit
hooks and filesystem checks assume one trusted driver with no hostile
concurrent writer. A peer with direct Store access can bypass the adapter,
read retained artifacts, change the SQLite index or overwrite audit rows.
Logical withdrawal cannot revoke a previous copy or promise secure erasure.
The experiment leaves the existing runtime, agent and memory boundaries
unchanged. It establishes no general user support or release eligibility.
