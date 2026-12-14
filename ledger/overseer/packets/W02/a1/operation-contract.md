## 3. Standard operation contract
Implement these *logical fields* in actual existing schemas. Do not copy this example into a competing database.
```yaml
capability_id: HIVE-156
operation_id: query_readonly
contract_version: pinned
input_schema_ref: typed_question_and_dataset_scope
output_schema_ref: query_result_and_evidence
acceptance_contract_ref: independent_sql_result_contract
actor: hive_executes
action_mode: read
routes:
  - route_id: live_or_candidate_id
    adapter_refs: [resolved_existing_adapter]
    model_profile_ref: null_or_pinned_model_runtime_quant
    artifact_digest: measured_hash
    hardware_scope: measured_envelope
    authority_policy_ref: scoped_grant
    resource_profile_ref: measured_or_provisional
    verifier_bindings: [versioned_host_verifier]
    readiness: unverified_for_new_route_only
    availability: unknown_until_probe
    learning_state: incumbent_or_candidate
    trust_state: unknown_until_verified
    evidence_refs: []
    failure_policy_ref: structured_failure_and_recovery
    site_visible: false_until_intended_and_verified
```
Five independent state dimensions: readiness (functional quality), availability (here/now), learning/promotion, artifact trust/rights and operation authority. Keep historical verified evidence immutable; version drift changes current applicability, not history. Use versioned typed arguments and receipts. Health check isn't proof of correctness; passing a fixed recipe isn't proof of learning. Separate operations read, draft, simulate, staged write, live write, send, publish, sign, purchase, install, actuate, destroy. Grants enforce target, expiry, destination, identity, budget, credentials by reference, revocation, and effect mode. Routine steps inside a granted scope do not need new clicks.

### Job lifecycle
`queued → admitted → running → verifying → accepted / failed / paused / canceled / blocked`. Each attempt has stable run ID, attempt ID, owning lease, deadline, bounded input/output, version and digest. Persist checkpoints; actual status may include uncertain external effect (never blindly retry; reconcile or report). Requeue only eligible interrupted idempotent work. Store commit uses attempt/fencing identity to reject stale remote results. Every path releases owned resources. Receipt includes actual artifact, independent verdict, changed paths, source/runtime versions, failures, limitations, usage and undo/compensation where applicable.

### Verification and promotion
V0 smoke/prototype only; V1 exact; V2 schema or named exact semantics; V3 tests; V4 measured threshold; V5 anchored calibrated independent review; V6 simulation + authorized hardware-in-loop and safety; V7 all required child checks plus end-to-end oracle. Bind independent route-specific verifier versions to shared capability acceptance semantics. Run positive, negative, boundary, malformed and failure-injection fixtures. Holdout/evaluator unavailable to candidate workers. Fixed verified routes can run immediately under grants; learning promotion is a separate controlled experiment with matched retries, held-out transfer, critical regression checks, and rollback under owner policy.
