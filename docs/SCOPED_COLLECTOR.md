# Private Windows collector for Class A receipts

**EXTEND** S0-07 and S0-08, the [marker sender](SCOPED_RECEIPT_SENDER.md)
and the [snapshot contract](SCOPED_RECEIPT_FLUSH.md). On Windows CPython 3.11,
put `tools` on the trusted host import path so the host and runner import
the same `telemetry` module. Pass an absolute `Path` to a newly created,
empty, private directory on a fixed local drive. Use ordinary names without
redirects, control characters or environment substitutions.

```python
from scoped_collector import scoped_collector

with scoped_collector(private_root):
    # Both exporters must finish before receipt reconciliation.
    result = host.run_and_reconcile()
```

`host.run_and_reconcile` stands for the host's existing execution and reader.
The private scope binds the exporter endpoint, marker sender and runner's
existing receipt reader together. The host supplies no reader path. The
runner's checkout root, receipts, CLI settings and service defaults stay
unchanged. Keep work in the calling context. Join exporters before
reconciliation. The host owns filesystem permissions, exclusive access and
retention. Use a fresh directory for every attempt.

## What the host can rely on

* The only launched executable is the installed 0.167.0 collector. Both
  validation and startup check the exact `pins.yaml`, archive and installed
  hashes plus the unique regular archive member in memory. Read locks deny
  writes and replacement while each process uses its inputs.
* The S0-07 configuration fixes the IPv4 loopback receiver, file-only exporter,
  privacy transforms and disabled internal metrics server. The template hash
  covers canonical sorted compact JSON with only the endpoint normalized to
  `127.0.0.1:49152` and the output to `ledger.jsonl`. A pin or template change
  needs separate review. Configuration, process logs and profile paths use
  `scratch/`. The sole ledger is `ledger/otel/YYYY-MM-DD.jsonl` for the UTC
  start day.
* A private Windows job owns each suspended child before it resumes.
  Validation has 30 seconds and listener readiness has 15 seconds. The host
  receives the route only after unique listener and process handle checks.
  Shutdown restores the previous route and closes the job, with up to five
  seconds each for process and listener release. Exceptions also trigger
  cleanup. No shutdown flush is assumed.
* Before each snapshot enumeration the reader verifies the active scope,
  sender and endpoint, live child handle and listener, and directory identities
  from the private root through `ledger/otel`. It admits only the launch day's
  file. The runner retains its reparse, link, size and snapshot checks.
  A `STOP` entry in the private root interrupts the scope at its next check.
  The host must still stop any work it owns.
* The runner requires fresh trace and log markers together in one snapshot.
  Both sends and all polls share one five-second monotonic deadline. Each
  signal is sent once per reconciliation. If the private file grows during
  sampling, the runner discards that sample and polls again within the same
  deadline. Both observations must agree before the runner uses a snapshot.
  Across polls, the same file must retain the entire observed byte prefix and
  stay within 32 MiB. Replacement, shrinkage, same-size changes, link or
  workspace drift, a missing file and invalid records fail closed. Direct
  snapshots and standalone marker scopes keep their strict change checks. Test
  setup therefore waits for the independent raw prior values to stay
  unchanged across two reads before its one direct read; a direct read that
  overlaps a real append still fails.
* Unusable evidence stays unknown with a reason. Discard results if lifecycle
  checks fail. Never retry an uncertain send. This assumes trusted, ordered
  exports and cannot detect an event a client omitted or prove crash durability.
  The checks compare observations. They cannot detect a change made and
  undone entirely between observations.

## Failure and fallback

Do not reuse a copied context after exit. Its binding expires even on an
exception. Route mismatches, stale copies, changed directories and failed
checks give unknown usage with a reason, without consulting the checkout
ledger. Discard the attempt if shutdown fails. The calling context regains
its previous route on exit. Outside a private scope the runner keeps its
checkout-relative reader. A standalone marker scope does not select a root.
These checks assume a trusted host and private workspace throughout. They
cannot make a writable shared workspace safe.

## Reproduce locally

From the assigned worktree with the pinned files present, run

```text
python -IB tools/tests/test_scoped_collector.py test
python -IB tools/tests/test_scoped_collector.py contract
python -IB tools/tests/test_scoped_collector.py security
```

The launch tests retain their original fixtures under
`ledger/overseer/packets/REC-05-LAUNCH/a1/`. To exercise the actual reader
with the runner's checkout root untouched, run

```text
python -IB tools/tests/test_scoped_reader.py test
python -IB tools/tests/test_scoped_reader.py contract
python -IB tools/tests/test_scoped_reader.py security
```

These tests use the same synthetic exporter and work ID, with fresh trials
under `ledger/overseer/packets/REC-05-ROOT/a3/`. They compare the owner
listener only via the Windows socket table, guard against any fallback
before directory access, and check redaction and cleanup. Each successful
role-order log reports the relative JSONL path, SHA-256, attempt and role
order. To verify independently, check the digest and run
`ledger_rollup.rollup` on that file alone with work ID `REC-05-LAUNCH`,
class `A` and run IDs made by appending `-builder` and `-verifier` to the
logged attempt. The trace contributes 17 input and 9 output. The first
log contributes 20/5 and a late log adds 3/2. Both role orders yield
40/16 on both independent reads. On the second read the test waits for real
marker growth after the first enumeration, then requires a fresh stable
snapshot. The tests verify the three raw events and two distinct marker pairs
against the actual sender calls. Each reconciliation contributes one marker
per pipeline. These are synthetic exports only.
