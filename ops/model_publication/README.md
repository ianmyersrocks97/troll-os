# Verified Notes publication for developer fixtures

**Production admission is blocked.** This extension handles exactly `harbor-compare` and
`orchard-checklist-c1-c3`. It stages a new classified Markdown artifact in an isolated SQLite
profile. It never changes the underlying Notes archive, creates a HIVE job, calls a model,
starts a service, accepts a grant from a message or enables a route.

**EXTEND** the [existing Notes adapter](../g1_journey.py), [token gate](../g1_token_gate.py)
and [fixture verification](../../scaffold/runner/genie_notes.py). HIVE owns jobs, permissions,
policy, fencing, cancellation and dispatch. SQLite stores the derived publication and its
single acceptance. The original Notes workflow can still be deterministic. A replay of
classifier evidence on that workflow cannot establish a model-backed Notes run.

## Run the offline tests

From the development checkout on Windows, run the pinned interpreter.

```powershell
$py = 'D:/Plans/hexGenieOS/runtime/python-no-build-s0-02-fix/Scripts/python.exe'
& $py -IB ops/model_publication/test_ledger.py -v
```

The tests use real frozen synthetic sources, the original archive builder and verifier,
and disposable `g1pub-test-*` profiles under `D:/hive-work/genesis-checks-1217`. The only
permit creator in this package is in the test module. Its decisions, worker labels and
answers are simulated. One test binds the [pinned Harbor record](../../receipts/g1_harbor_primary.json)
to the reconstructed archive, request and answer hashes. It first checks that a matching
historical record still fails without current permission.

The tests force an isolated Python process to exit before and just after the delivery
commit. The first restart sees a private stage. The second sees an already delivered
artifact. Four simultaneous callers on separate connections must return one receipt
digest and exactly one `new_delivery=True`. Other tests cover mismatched source bytes,
bad selections and labels, privilege substitution, lost leases, scoped revocation during
delivery, a swallowed callback failure, STOP, tampered database rows and wrong models.
The harness checks database integrity and removes only the known test files.

## Integration with the trusted controller

Import [ledger.py](ledger.py) as `ops.model_publication.ledger`. The controller supplies
functions and an existing, dedicated absolute temporary directory beneath
`D:/hive-work/genesis-checks-1217`. Keep the same profile across restarts. A new directory
is a new ledger. Protect its ownership and prohibit other writers outside this code.

```python
from ops.model_publication.ledger import Ledger, Completion

store = Ledger(profile, reopen=open_verified_notes, authority=check_permission,
               fence=publication_lock)
binding = store.prepare(job, recipe)

# Independent broker work. Only the packet crosses the model boundary.
# Verify the final route and worker, token IDs, framing and response first.
completion = Completion(binding.request_id, final_decision_sha256, generation,
                        answer_bytes, trusted_stage_permit_sha256)
saved = store.publish(binding, completion)
assert store.reopen(job).receipt_sha256 == saved.receipt_sha256
```

All names in the example are trusted controller inputs. The ledger provides no live
broker, default permit, endpoint, arbitrary file selector or grant parser.

| Host boundary | Required behavior |
| --- | --- |
| `open_verified_notes(job)` | Check consent and current job ownership before each source access. Return the trusted Notes dictionary with the exact artifact, passages and verified recipe state. Stage and delivery read it again. A caller-supplied archive digest alone is insufficient. |
| `check_permission(action, binding)` | Read current HIVE state each time. Return an in-process `Permit` or deny. The lease owner must invalidate stale work on reboot or resume and fence each generation. Reject STOP, withdrawal, lost ownership or cancelled work. Never copy a permit, decision or generation from a model packet. |
| `publication_lock(job)` | Return a context manager sharing the controller's cross-process lock for consent and generation changes. SQLite first acquires its writer reservation. The fence then encloses the final source read, current permission, STOP and deadline checks, and synchronous COMMIT. Keep callbacks short and reentrant. Revocation updates controller state under that lock, releases it, then calls `withdraw`. Avoid taking the SQLite lock while holding the controller lock. Omitting the fence is suitable only for a serialized synthetic host. |
| Broker | Enforce an approved model, worker, resource lease, exact framed path, original token IDs and final HIVE decision. Send the request once under that independent authority. Reject an unverified route before constructing a completion. Publication cannot authorize or retry inference. |

### Identity and permission checks

- `binding.packet` is canonical ASCII JSON from `g1_journey.request`. `binding.inputs()`
  covers the job, exact recipe, request ID, archive, source and packet hashes.
  `source_inputs(recipe, opened["passages"])` rechecks the manifest, each file digest,
  complete line, byte offset and length. `binding.sha256` covers all the binding inputs.
- `route_inputs(binding, model, worker_sha256, decision_sha256, day)` returns the exact
  keyword arguments for `Route`. Use the trusted UTC `datetime.date` used by the worker,
  its observed executable digest and the **final** authorized launch decision.
  Compare the opened model's measured hash with `model_sha256`. The helper computes
  expected values from fixed pins and the formatted prompt. It cannot observe a running
  worker. `Route.inputs()` includes the matching tokenizer pin.
- The trusted callback returns `Permit(action, binding.sha256, route, generation,
  deadline_ns, consent_sha256, allowed, withdrawn)`. Generation is a positive integer.
  Use a monotonic nanosecond deadline. The consent hash must identify the approved scope.
  `stage`, `deliver` and `read` require explicit permission and no withdrawal.
  `withdraw` requires explicit permission for that operation and an observed withdrawal.
  The callback runs at entry and again immediately before commit.
- `Permit.inputs()` contains all inputs to `Permit.sha256`. Digests here use SHA-256 over
  compact ASCII JSON with sorted keys and no trailing newline. The digest correlates
  the trusted grant and broker output. A hash by itself confers no permission. The
  controller must supply the stage permit digest independently of the answer.
- `answer_bytes` must be the bounded, canonical classification object covered by
  `g1_journey.checked_answer`. Every label must match the verified differences.
  Markdown uses validated labels and local cited text only. A wrong, missing or
  malformed response produces no classified acceptance. The caller can explicitly
  offer the existing deterministic fallback under its original identity.

### Restart, delivery and withdrawal

`stage(binding, completion)` validates the full response and commits private content. It
returns only a stage digest. `deliver(job)` rechecks the stored content and authority,
then atomically makes the result and receipt visible. `publish` combines those calls
and rejects a superseded intermediate stage. A higher generation can replace an
undelivered attempt for the same job, binding and consent. A delivered job cannot
be replaced. Stage and delivery require the same original lease deadline.

`reopen(job)` requires a fresh read grant and the same recorded scope, route and
generation. Its deadline may be new. The method reconstructs the expected Markdown
and compares all bytes and the receipt. The `Publication` object provides `markdown`,
`artifact_sha256`, `receipt`, `receipt_sha256` and `new_delivery`. Receipts bind the
source, prompt, worker, authority, decision, answer and delivered artifact by digest.
They retain the production hold and contain no raw prompt, label payload or passage.

`withdraw(job)` checks authority without reopening withdrawn sources. It removes the
derived body, Markdown and receipt, leaving a terminal job-hash tombstone. The host
must independently revoke access to the original Notes job and its other stores.
This does not establish physical erasure. A denied operation rolls back the current
transaction. A private stage from an earlier successful transaction can remain until
authorized withdrawal or disposal of the temporary profile.

The delivery boundary is this SQLite commit. External sends and separate filesystem
exports would need their own idempotency contract. No result proves machine power-loss
behavior, cross-host deduplication, a production permission grant, or any live model
execution. The [release crosswalk](../route_readiness/README.md) remains in force.
