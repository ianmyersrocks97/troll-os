# Private Windows collector for Class A receipts

**EXTEND** S0-07 and S0-08, the [marker sender](SCOPED_RECEIPT_SENDER.md)
and the [snapshot contract](SCOPED_RECEIPT_FLUSH.md). On Windows CPython 3.11,
put `tools` on the trusted host import path so the host and runner import
the same `telemetry` module. Pass an absolute `Path` to a newly created,
empty, private directory on a fixed local drive. Use ordinary names without
redirects, control characters or environment substitutions.

```python
from scoped_collector import scoped_collector

with scoped_collector(private_root) as active:
    # Both exporters must finish before receipt reconciliation.
    result = host.run_and_reconcile(active.root)
```

`host.run_and_reconcile` stands for the host's existing execution and reader.
The reader must already use that same root. This API changes the current
context's endpoint and marker sender only. It does not rebase the runner,
change owner settings or enable a live CLI. Keep work in the calling context,
join exporters before reconciliation and never retain a copy of the context
for later sends. Use a fresh directory every time. The host is responsible
for exclusive access, filesystem permissions and retention.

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
* The runner requires fresh trace and log markers together in one snapshot.
  Unusable evidence stays unknown with a reason. Discard results if lifecycle
  checks fail. Never retry an uncertain send. This assumes trusted, ordered
  exports and cannot detect an event a client omitted or prove crash durability.

## Reproduce locally

From the assigned worktree with the pinned files present, run

```text
python -IB tools/tests/test_scoped_collector.py test
python -IB tools/tests/test_scoped_collector.py contract
python -IB tools/tests/test_scoped_collector.py security
```

Only the tests bind the runner reader to disposable roots. They compare the
owner listener identity read-only, send synthetic data to the verified private
collector and retain separate trials under
`ledger/overseer/packets/REC-05-LAUNCH/a1/`. Each successful role-order log
reports the relative JSONL path, SHA-256, attempt and role order. To verify
independently, check the digest and run `ledger_rollup.rollup` on that file
alone with work ID `REC-05-LAUNCH`, class `A` and run IDs made by appending
`-builder` and `-verifier` to the logged attempt. The trace contributes 17
input and 9 output. The two logs contribute 20/5 and 3/2. Reversing the
roles preserves the measured 40/16 fixture total. These figures describe
synthetic exports only.
