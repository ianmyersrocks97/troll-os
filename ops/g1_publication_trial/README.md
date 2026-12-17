# G1 developer fixture publication handoff

This adapter accepts one trusted in-process invocation for `harbor-compare`
or `orchard-checklist-c1-c3`. It has no command line, network client, server,
model loading, grant creation or production admission path. The four possible
model and recipe combinations use the previously reviewed finite label grammars.
These tests exercise synthetic calls only. Production admission stays blocked,
permanent activation stays false and the release gate remains unrun.

## Trusted driver contract

The independently reviewed host owns code and artifact checks *before import*,
the approved UTC date, gateway endpoint, consent, resource controls, STOP,
worker and gateway isolation, cleanup, and the lifetime of the dispatch lease.
Never accept callbacks, launch evidence, a path, a lease, a release, an expected
digest or an audit through a user or model message. Equality of hashes checks
consistency. It cannot establish that a launch happened.

1. Obtain a fresh `typed_genie.proof.audit` result from a separate trusted Notes
   process. Its audit restrictions are process-wide. Authenticate that child
   and revalidate HIVE and DBOS on every read. Supply its *open* result without
   CLI wrappers via `audit(job)`. Checklist audit must also reopen the exact
   Orchard parent. `TypedSource(job, recipe, audit)` pins the entire audit, including
   parent, workflow, member hashes and receipt. Its `sha256` belongs in trusted
   host state and the consent scope. Restore with `expected_sha256=...` after a
   restart. `typed_open(job, recipe, audited)` is the stateless alternative when
   the host already holds and verifies that identity. Display path fields are
   inert. All source reads and archive reconstruction use fixed fixture paths.
2. Construct a dedicated `ops.model_publication.ledger.Ledger` under the approved
   isolated scratch root. Provide the source as `reopen`, a live `authority` and
   a real `fence(job)` serializing consent and generation changes with the
   commit. Under the fence, reopening and authority lookup must remain possible
   without reentering the ledger or waiting for the same lock from another
   process. Keep this profile distinct from the Notes controller's home.
3. Create `Trial(store, job, recipe, model=name, day=day, endpoint=endpoint,
   release=release, endorse=endorse)`. The endpoint is the verified gateway URL
   plus `/v1`. The release has exactly `base` (40 lowercase hex), `evidence_sha256`
   and `rehearsal_sha256`. Bind these independently approved inputs to this trial.
   The host should refuse a duplicate dispatch or a stale generation *before*
   calling `stage`. Use `trial.binding` and the fresh copy from `trial.packet`.
4. Call `trial.stage(call)` with a trusted `call(observer)` that runs a single
   complete invocation for this exact Notes job. The driver must abort before
   opening weights on any preliminary grant failure, validate the newly locked
   executable and run both real HIVE decisions. After the final successful
   decision and before releasing the worker, synchronously require

   ```python
   observer(name, packet, day, manifest, initial_decision,
            worker_sha256, launch_decision) is True
   ```

   Both decisions are the complete `g1_route_decision.decide` return dictionaries.
   The driver must abort on any error, recheck expiry and cancellation after
   observation, close its single-use grant and return the unchanged V2
   `(invoke_trace, answer_bytes)` pair before adding any classification.
   No extra trace keys are needed. The existing frozen comparison-only driver
   has no observer and imports its own grant functions in its worker. A
   separately reviewed successor must supply this integration explicitly.
5. During the callback, `endorse(binding, route)` must independently check the
   approved trial, model and actual worker identity, register its final HIVE
   decision, then return a `contracts.Permit` for `stage`. The current authority
   must serve the same permission, route, generation, consent digest and
   monotonic deadline. The host owns revocation and serialization. If a call
   fails, retire its grant regardless of whether the observer ran. A new
   attempt requires a newly authorized generation. An observer is valid once,
   only while its invocation is active.
6. Before the private SQL commit, the adapter checks the exact V2 response,
   frozen policy bindings, model revision, prompt and framed output IDs, worker
   limits, single completion and cleanup. The ledger reopens the source,
   checks every label and cited byte independently and verifies a current
   permit at commit. `stage` returns digest evidence and the unchanged hold.
   `decision_sha256` in this evidence means the initial manifest decision.
   `launch_decision_sha256` means the executable-bound decision recorded as
   `decision_sha256` in the ledger receipt. Keep `stage_sha256` in trusted state.
7. After the host has verified gateway teardown and refreshed permission,
   call `trial.deliver()` or `deliver(store, job, expected_stage)` following
   a restart. The latter uses the frozen ledger's atomic `_result` path to
   reject a superseded stage before delivery. Only `new_delivery=True` represents
   the first delivery. Later `store.reopen(job)` calls need fresh read grants.
   An authorized `store.withdraw(job)` tombstones the derived artifact. Use
   the controller's independent withdrawal path for the underlying Notes.

## Offline checks

Run from `D:/hive-work/genesis-1217` with the existing pinned interpreter.

```powershell
& 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe' -IB ops/g1_publication_trial/test_adapter.py -v
```

The fake driver uses the pinned V2 receipt solely for its structural shape and
the real hash-checked tokenizer JSON for both models. Tests synthesize the
decisions, worker digest, permits and answers. They exercise fresh isolated
SQLite profiles, a worker-thread observer, loss of the lease, tampered
decisions and citations, wrong labels with matching output IDs, altered
worker evidence, STOP, restart, withdrawal and duplicate invocation. A live
controlled trial, actual worker measurements and independent release review
remain separate evidence.
