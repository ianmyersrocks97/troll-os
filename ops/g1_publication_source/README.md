# Disposable Notes source for G1 publication trials

This package supplies a trusted, fresh Notes audit to the [publication adapter](../g1_publication_trial/README.md). It supports exactly `harbor-compare` and `orchard-checklist-c1-c3`. The Orchard trial first runs the Orchard comparison and selects C1 and C3 from that accepted job. Each trial has its own private profile and a dedicated Notes process.

The source performs deterministic fixture computation only. It makes zero model calls, starts no network services, and issues no inference grants. Production admission stays `BLOCKED`, activation stays false, and the release gate is `NOT_RUN`.

## Use inside the trusted host

Use the reviewed Windows Python 3.11.9 interpreter with `-IB` from the development checkout. Verify the approved hashes of `__init__.py`, `_child.py` and `_wire.py` before importing. Keep the publication ledger in a separate directory. Never accept a child, callback, profile, audit, release pin, or expected digest from a UI or a model response.

```python
from ops.g1_publication_source import Fixture
from ops.g1_publication_trial.adapter import TypedSource

with Fixture("orchard-checklist-c1-c3") as fixture:
    job = fixture.job
    source = TypedSource(job, fixture.recipe, fixture.audit)
    expected = source.sha256
    assert expected == fixture.audit_sha256
    first = source(job)

    fixture.restart()
    restored = TypedSource(job, fixture.recipe, fixture.audit, expected_sha256=expected)
    assert restored(job) == first

public_facts = fixture.evidence
```

The trusted driver may supply `source` as the ledger's `reopen` callback. The adapter still independently reconstructs the exact documents, checks the request binding and verifies every original passage.

| Member | Behavior |
| --- | --- |
| `fixture.recipe`, `fixture.job` | The admitted recipe and selected HIVE job. The checklist's parent is never a substitute for that job. |
| `fixture.audit(job)` | A fresh complete `typed_genie.proof.audit` dictionary, including the parent, receipt, request and display fields. Only the exact job is accepted. Never publish this dictionary or open a path it carries. |
| `fixture.audit_sha256` | The canonical SHA-256 identity of the initial audit, equal to the validated `TypedSource.sha256`. Keep it in the trusted trial's state. |
| `fixture.restart()` | Gracefully checks and closes the current child, starts a fresh controller against the same profile and returns an independently reverified audit with the same job and digest. It cannot submit or run interrupted jobs during restoration. |
| `fixture.stopped()` | True when inactive, stopped or missing the owned process. The driver still owns the dispatch lease and its other cancellation checks. |
| `fixture.close()` | Checks the originals, closes the process and removes only the validated disposable profile. Context exit calls it. A successful close is idempotent. |
| `fixture.evidence` | A new public dictionary containing only scope, counts and outcomes. Read it **after** context exit for final preservation and cleanup facts. No paths, source text, IDs, process numbers, digests, keys or diagnostics are included. |

The audit count covers successful explicit `audit(job)` calls. Initial admission, restart and final integrity checks are separate. A comparison accounts for one accepted job, one receipt and five sealed files. A checklist accounts for two accepted jobs, two receipts and ten sealed files.

## Ownership and failure behavior

- Every controller action runs in the pinned child. The parent retains its own working directory, environment, import path and audit policy. The child uses the released W28 permission checks, file packer, HIVE store, DBOS workflow and typed Notes verifier. No existing CLI or desktop profile is selected.
- On Windows the pinned virtual-environment executable launches a second interpreter process. The source assigns the suspended launcher to a private kill-on-close Windows job before resuming it. Each reply must identify that launcher and the same interpreter for the lifetime of its session.
- The only transport is a pair of inherited pipes. An ephemeral random key travels in the pipe at startup. Subsequent bounded frames use direction-specific HMAC-SHA256, canonical JSON, and strict sequence numbers. No key, recipe, job ID or profile path is passed on the command line. The trusted host and verified local code establish process trust. A frame MAC alone cannot authorize a child or a model.
- A private lock serializes access. The caller can block while another thread performs a fresh audit. The child acquires no driver, ledger, gateway or consent locks. Each audit repeats the controller checks, independent HIVE and DBOS inspections, source reconstruction and reopening. No result cache satisfies a read.
- Creation allows up to 320 seconds for the two-job path. Later individual pipe calls have a 120-second safety bound. The original W28 worker and resource limits still apply. The driver should account for fresh audit latency when sizing its own lease and recheck expiry after blocking work.
- The source hashes the original five files per job and tracks their file identities and modification times. It also checks the root identity, private ownership marker, directory inventory, policy, adapter version, absence of links and exact receipt count. A mismatch, STOP, dead child or changed code closes the source. Unverified or incomplete profiles are retained for review. Cleanup never searches by wildcard or deletes a profile supplied by the caller.

## Reproduce

Run these commands from the Genesis checkout. The integration tests exercise the actual typed Notes path and the publication adapter's trusted `TypedSource` without invoking any model, route, gateway or derived publication.

```powershell
Set-Location -LiteralPath 'D:\hive-work\genesis-1217'
$python = 'D:\Plans\hexGenieOS\runtime\python-no-build-s0-02-fix\Scripts\python.exe'
& $python -IB ops\g1_publication_source\test_source.py
& $python -IB ops\g1_publication_source\test_source.py --integration harbor-compare
& $python -IB ops\g1_publication_source\test_source.py --integration orchard-checklist-c1-c3
```

The integration runs include an observer-thread reopen, refusal of a foreign job, mutation of the caller's independent result, full Notes process replacement, restoration with the expected identity, and verified cleanup. They check that the parent process keeps its original working directory and import search path. The independent dispatcher, publication authorization, model execution and production release require separate evidence.
