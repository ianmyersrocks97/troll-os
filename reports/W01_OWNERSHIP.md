# W01 | Existing source ownership

Use one owner per contract. REUSE means keep the existing implementation (REUSE_EXACT).
EXTEND means change that owner in place if later work requires it. No NEW implementation
is justified by this inventory. Neither disposition activates a route.

The [W01-ROOT source capture](../ledger/overseer/packets/W01-ROOT/a1/verified-symbols.json)
reflects the reviewed REC-05-ROOT change that binds the runner's ledger reader to
the active private collector. Since W01-FLUSH only the runner's full-file hash
changed. All symbol hashes and line ranges remain unchanged.

The [W01-FLUSH source capture](../ledger/overseer/packets/W01-FLUSH/a1/verified-symbols.json)
reflects the reviewed REC-05-FLUSH change to the runner's receipt snapshot.
The [original W01 capture](../ledger/overseer/packets/W01/a1/verified-symbols.json),
other historical inputs, contracts and authority remain unchanged. The new capture
records raw file hashes and 80 qualified definitions in 26 files. Read each row as
repository (section), owner path, then symbol and inclusive AST lines. The hashes
identify the observed bytes even in dirty checkouts. [W00](W00_BASELINE.md) records
checkout context. The [HI-00 map](HARNESS_OWNERSHIP_MAP.md) and its
[audit](../tools/audit_harness_owners.py) remain historical. Among the 14 overlapping
files only `run_workorder.py` changed. Use its ranges below for new work.

## HIVE | db59862b82d0

Incumbent implementation, 19 files and 65 definitions. The checker authenticates
the coordinator's capture here. The coordinator checked call relationships in the
external sources. This checkout contains the evidence only.

| Contract | Decision | Owner path | Definitions and lines | Boundary |
|---|---|---|---|---|
| Store | EXTEND | `src/hive/storage.py` | `Store 74-277, Store.put_artifact 84-96, Store.enqueue 107-116, Store.claim 117-133, Store.recover 166-191, Store.enqueue_once 137-150, Store.record_evidence 243-247, Store.events_after 248-250` | Canonical artifacts, queue, recovery and evidence. Events feed derived views. |
| Capability registry | EXTEND | `src/hive/capability_registry.py` | `append 148-158, versions 166-176, eligible_discovered 250-270, verify_sig 59-66, record_revocation 111-124, find_duplicate 286-302` | Signed admissions, versions, revocation, duplicate checks and eligibility for discovered capabilities. |
| Task graph | EXTEND | `src/hive/workflow_graph.py` | `validate_graph 102-144, submit_recipe 745-765, dispatch 901-928` | Typed recipe validation, submission and graph dispatch. Keep supervisor hooks here. |
| Work orders | EXTEND | `src/hive/work_orders.py` | `submit 372-457, run_job 774-1165, approve 604-616, control 1183-1241` | Ordered jobs on Store. Preserve the supervisor lease, approvals, attempts, control and handoffs. |
| Executor | EXTEND | `src/hive/orchestrator.py` | `Executor 150-773, Executor._decision 238-295, Executor.run_one 425-450, Executor._route_checks 189-236` | Bounded runtime execution. `_decision` is the executor selection boundary. Use `run_one` for runtime execution. |
| Route governance | REUSE | `src/hive/governor.py` | `decide 99-206, task_routes 52-56` | Filters routes before policy choice. The executor imports this decision as `govern`. |
| Selector adapter | EXTEND | `src/hive/selection_pipeline.py` | `evaluate 441-507, decide 510-528, incumbent_route_decision 590-596` | P08 evaluates frozen evidence. Its decision persists a comparison. Preserve the incumbent selection path. |
| Runtime verifier | REUSE | `src/hive/verifier.py` | `verify 99-169` | The orchestrator calls `verify(task, result)`. This delegates to `verify_code_task_output` or `verify_output`. |
| Capability contract | EXTEND | `src/hive/capcontract.py` | `validate 136-166, verify 465-481, contracts 197-199` | G1 schema, limits, evaluator and pins. Its capability verifier uses a separate bounded `python -I` oracle. |
| Permissions | EXTEND | `src/hive/decision_gateway.py` | `DecisionGateway 140-299, DecisionGateway.decide 144-148` | Typed decision entry for model, tool and permission policy. Keep work-order approval in its own scope. |
| Pantheon binding | EXTEND | `src/hive/pantheon_runtime.py` | `submit 435-467, execution_binding 505-546, inspect_bound 717-769, halt 906-914, resume 917-929` | Bind an immutable v4 task and recipe to one typed work order. Inspect and control through this bridge. |
| M2 model client | REUSE | `src/hive/m2_model.py` | `source_call 986-1141` | Existing local, fixed-sampling OpenAI-compatible research client. Preserve lease reservation and usage settlement. |
| Side advice | REUSE | `src/hive/side_tasks.py` | `advise 400-408, filter_routes 377-387` | Filter advice against eligible routes. Advice cannot grant eligibility. |
| UI command surface | REUSE | `src/hive/pantheon_cli.py` | `register 36-88, dispatch 91-167` | Thin CLI over Pantheon runtime. Command dispatch has no independent scheduling authority. |
| UI projection | REUSE | `src/hive/pantheon_projection.py` | `validate_projection 290-345, build_projection 348-393, export_projection 396-419` | Sanitized query-only v4 view. No Store, runtime or network access. New UI work belongs to W15. |
| Pantheon policy | REUSE | `src/hive/pantheon_policy.py` | `evaluate 74-129, authority 157-164, gate 167-181, require 184-189` | Confined v4 R0 Look and R1 Make output receipts only. Keep broader permissions at the gateway. |
| Pantheon verification | REUSE | `src/hive/pantheon_verification.py` | `verify 310-332, verify_bound_step 335-370, authority 389-413` | Bound-step verification calls the v4 verifier to journal a verdict over immutable Store artifacts. |
| Operator prototype | REUSE | `src/hive/operator_runtime.py` | `load_policy 32-32, resolve 216-258, independent_verify 317-336, contained 391-399` | Resolve retained M2 capabilities for owner inputs on the normal task path. Prototype verification checks the evaluator pin and runs a bounded evaluation. |
| Model bindings | REUSE | `src/hive/model_registry.py` | `discover 16-31, validate_binding 81-88, adapter_record 118-128, verify_candidate 162-185, Registry 188-239` | Cached loopback Ollama discovery and adapter bindings. `Registry` here cannot admit general capabilities. |

## continuation | f9d051c1bf8d

Development and infrastructure, 7 files and 15 definitions. These are checked
against the current checkout, including the corrected runner ranges.

| Contract | Decision | Owner path | Definitions and lines | Boundary |
|---|---|---|---|---|
| Development runner | EXTEND | `scaffold/runner/run_workorder.py` | `execute 392-415, run_order 288-377, _attempt_tokens 239-285, validate_verdict 98-114` | Class A CLI worktrees, attempts, paired review, fresh verdicts and receipts. This runner has no HIVE runtime execution authority. |
| Continuation | REUSE | `scaffold/runner/continuation.py` | `review_gate 118-147, Driver 186-435` | Bounded sandbox checkpoints and patch-bound independent review on Store and DBOS. |
| Direct pilot | REUSE | `scaffold/runner/harness_adapter.py` | `direct_step 23-75` | Submit one owned child per step. The runner retains admission, budget and verdicts. |
| Gateway launcher | REUSE | `scaffold/gateway/launch_gateway.py` | `start_gateway 68-75` | Class B transport via LiteLLM on loopback port 4000. Direct llama-swap port 8080 is reserved for labelled gateway tests. |
| Durable pipeline | EXTEND | `scaffold/durable/hive_pipeline.py` | `pipeline 192-197, execute_once 117-147, verify 151-154, store_receipt 158-188` | DBOS Transact steps, attributed gateway call, SQL check and write-once receipt. Stub routes stay NOT_RUN. DBOS state is private infrastructure. |
| Checkpoint bridge | REUSE | `scaffold/durable/executor_bridge.py` | `Bridge 110-120, load 123-222` | Reuse pinned project_run checkpoint and save functions. This bridge supplies no routing or task execution policy. |
| Usage projection | REUSE | `tools/ledger_rollup.py` | `rollup 124-196` | Deduplicate sanitized telemetry by work, class and run. Missing usage stays unknown. This ledger cannot replace Store. |

## Handoff to W02

Trace capability records to G1 and signed admissions, recipes to the task graph,
jobs and approvals to work orders, and evidence to Store. Runtime selection belongs
to `Executor._decision` with `_route_checks` and `governor.decide`. Keep it distinct
from `selection_pipeline.evaluate` when extending comparison schemas. Do not add
a second registry, graph, Store, selector, Executor or verdict authority. Keep
[adopted infrastructure](../docs/ACQUISITIONS.md) behind these contracts.

UNRESOLVED in this capture are VANTA ownership and HIVE-specific Ruflo retrieval.
Source identity alone does not prove an active routing choice, installed service
health or production deployment. Run `python -IB tools/check_ownership_map.py`
with `test`, `contract` and `security`. No studied module is executed.
