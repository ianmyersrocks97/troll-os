# G1 successor driver

The public entry point is `ops.g1_successor.driver.service`. It has no CLI,
lease issuer or approval fallback. This is a Windows x64 developer fixture path
for an independently reviewed host. The existing frozen dispatcher, worker,
C# launch and scoring code, tokenizers, HIVE policy and publication ledger stay
unchanged. Development evidence confers no permanent activation or production
admission.

## Host integration

Run from `D:/hive-work/genesis-1217` with the pinned isolated interpreter.
The host must verify its review, sources, approval scope and STOP conditions
before importing the driver. `identity.inventory()` returns normalized LF
SHA-256 values for the frozen dependencies, Notes source package and the
three executable successor files. Pin those three files externally as well
as the separate host, release, authority, source inventory, launcher and
supporting code. The driver checks legacy G1 evidence independently. The
host's aggregate release digest covers the expanded approved code.

The only accepted authority is the fixed
`ops/g1_publication_authority.py` module's exact `Lease` class. Its
`validate(lease, phase, scope)` must return exactly `True`, with the scope
unchanged. Use an opaque, live, single-use host registry and monotonic
expiry. Verify all bound context including approval, current controller,
endpoint, date, source, model, consent and release independently. Deny every
unexpected transition. Keep the lease and callbacks out of transport data.
The host owns cancellation, revocation and disposal on every exit, including
exceptions. A failed check ends this attempt.

| Phase | Additional keys in cumulative scope |
| --- | --- |
| `start` | `mode`, exactly `rehearse` or `complete` |
| `ready` | `endpoint`, the approved loopback gateway URL with `/v1` |
| `rehearse` | None. Rehearsal only |
| `invoke` | Completion only. `model`, `day` (ISO UTC), `recipe`, `job`, `audit_sha256`, `binding_sha256`, `request_id`, `release` |
| `grant` | Completion only. `manifest_sha256` and the initial `decision_sha256` |
| `launch` | Completion only. `worker_sha256` and `launch_decision_sha256` |
| `finished` | None. Last check of this invocation, before any private publication |

The rehearsal sequence is `start → ready → rehearse → finished`. Completion
is `start → ready → invoke → grant → launch → finished`. The endpoint thread
performs `grant` and `launch`. All others run on the host's calling thread.
Never hold a lock across a blocking gateway call that the endpoint needs to
acquire. The `launch` check follows the synchronous Trial observer and a
repeat staged-file check. The ledger's current stage, deliver, read and
withdraw permissions remain independent. Finishing an invocation does not
establish answer correctness, gateway cleanup or publication.

### Rehearsal

```python
from ops.g1_successor import driver

with driver.service(rehearsal_lease, mode="rehearse") as session:
    routes = session.rehearse()
teardown = session.teardown
```

The fixed synthetic packet goes through the disabled negative control and
a zero-tensor vocabulary probe for each approved CPU backend. This retains
the earlier admission and artifact reads, including GGUF verification.
No inference path is available in this mode. Control manifests use
`g1_dispatch.verify_evidence()` and `release=None`. The host must validate
the complete routes, measured inventory and teardown before pinning a
rehearsal. A separate independently issued completion lease is required.

### Completion

Use an active, exact `ops.g1_publication_source.Fixture`. The approved
recipes are `harbor-compare` and `orchard-checklist-c1-c3`. Supply the bound
`f.audit` method directly. Use the host's independent lease and consent
registry to bind `source.sha256` and the exact route to the active grant.

```python
from ops.g1_publication_trial import adapter
from ops.model_publication.ledger import Ledger
from ops.g1_successor import driver

source = adapter.TypedSource(f.job, f.recipe, f.audit)
store = Ledger(folder, reopen=source, authority=authority, fence=fence)
with driver.service(completion_lease, mode="complete") as session:
    trial = adapter.Trial(store, f.job, f.recipe, model=model, day=day,
                          endpoint=session.endpoint, release=release,
                          endorse=endorse)
    stage = session.stage(f, trial)
    refusal, trace = session.refusal, session.trace
teardown = session.teardown
```

`release` contains exactly `base` (reviewed 40-digit lowercase Git identity),
`evidence_sha256` (aggregate host evidence) and `rehearsal_sha256`. The
driver runs the disabled control against the selected job and backend,
checks a fresh audited source and makes exactly one controlled completion
attempt. The initial HIVE decision binds the full manifest. The second
decision adds the locked worker's executable digest. The live one-shot
observer in `Trial.stage` checks both, then calls the host's `endorse`.
The lower-level equivalent is
`trial.stage(lambda observer: session.invoke(f, trial, observer))`. The
driver refuses foreign, already used and inactive observers.

The endpoint retains the original slot and broker deadlines of 30 and 360
seconds. The owner's completion timeout is 590 seconds. Reserve enough
lease duration for admission hashes, controller restarts, all reopens and
the negative control. The source process must stay available to the endpoint
thread. `f.restart()` verifies the same audit before the result reaches
the ledger. Only the stage digest and redacted hashes are returned from
`session.stage`. There is no automatic delivery. The host must verify the
session exit, cleanup, retained stage digest and fresh authority before
using `adapter.deliver(store, f.job, stage["stage_sha256"])`. The original
Notes and derived publication have separate withdrawal requirements.

## Offline verification

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB -m unittest discover -s ops/g1_successor -p 'test_*.py' -v
```

The 2026-12-17 offline verification passed 13 tests with no skips in
184.301 seconds using one logical CPU for the isolated test process and
tokenizer parallelism disabled. The full positive matrix pairs each recipe
with both approved CPU model identities. The original acceptance limits
remain in force for actual launches.

The tests substitute only local driver dependencies. They use real pinned
tokenizer bytes, policy inputs, redacted fixtures, canonical publication
checks and disposable SQLite profiles. Network endpoints, authority,
decisions and worker resources are inert. A fake launcher emits framed IDs to
the real reply parser. Separate lifecycle tests verify endpoint shutdown
and thread joins after rejection, exception and success. The suite covers
missing, revoked and consumed grants,
crossed UTC dates, tampered executable, packet, token and offload evidence,
wrong classification, controller changes on restart, control refusal,
shutdown failures and cleanup. No test starts a gateway, network listener,
live Notes child, worker process, model or VM. Live rehearsal and completion
require separate host review and approval.
