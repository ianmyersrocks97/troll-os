# HI-10 | Keep the direct runner

**KEEP_INCUMBENT · PRODUCTION_UNCHANGED · local proposal only.** Adopt no replacement. Reuse the HI-00 references in W01/W02 and retain HI-01's thin wrapper around the existing executor for local development. Defer every external wrapper and replacement. Retire no file, planned implementation, fixture or acceptance test. No new IDs, registry bindings, runtime selection, plan or catalog edits.

This extends the [December 12 draft](../../../hexgenie-continuation-20261212/reports/HARNESS_PLAN_DELTA.md), [historical map](../../../hexgenie-continuation-20261212/reports/HARNESS_OWNERSHIP_MAP.md) and [historical results](../../../hexgenie-continuation-20261212/reports/HARNESS_INTEGRATION_RESULTS.md) under the December 12 integration proposal §§4–8. The earlier source gaps now have pins. The earlier runner-only evidence now has one reviewed local transport pilot. Neither change establishes replacement eligibility. See the coordinator's [map](HARNESS_OWNERSHIP_MAP.md), [results](HARNESS_INTEGRATION_RESULTS.md) and [receipt index](../receipts/README.md) for evolving status.

## Decision by work order

| Order | Proposal | Evidence boundary and reason to revisit |
|---|---|---|
| HI-00 | REUSE inventory | The [owner audit](../ledger/overseer/packets/HI-00/a1/after-contract.log) reconciled 24 receipts and 23 files. Bindings, VANTA ownership and HIVE-specific Ruflo retrieval remain unresolved. Recheck drift before ownership sign-off. |
| HI-01 | WRAP direct only | Retain the bounded event wrapper below. Omnigent lacks S0-02 admission. No provider switch, restart comparison or paired fallback was exercised. |
| HI-02 | DEFER inner loop | LongHorizon needs S0-02 and S0-04, plus S0-03 for real local inference. Compare context refresh and crash recovery from an independently accepted checkpoint against the runner and DBOS. |
| HI-03 | KEEP installed Ruflo | Three earlier contained attempts failed, including denied fsync and parent config access. No recall, scoped write or restart proof. No retry, relaxed containment, upgrade, replacement store or live access. |
| HI-04 | DEFER formula | Gas City needs S0-02 and S0-04. Compare one disposable parallel job with disjoint worktrees and independent review before considering any W22 campaign. |
| HI-05 | DEFER worker wrappers | Require a distinct missing task, S0-02 and S0-04, plus S0-03 for real inference. Compare one local research artifact or repair at a time. Check terms, sandbox ownership and artifact provenance. |
| HI-06 | KEEP outer lifecycle | Raven and Aden need HI-02, S0-02 and a measured delegation gap. Raven also lacks an admitted Python 3.12 dependency set. Compare one bounded feature, with no parent retries. |
| HI-07 | REUSE HIVE projection | The coordinator records a source and synthetic check of the current task summary. Paperclip stays deferred. Real UI parity, cost accuracy and any unmet need for a second service remain unknown. |
| HI-08 | DEFER generators | W11/W25 and S0-02 first. Restrict Raven Evolver, Harness² and MetaHarness to offline proposals against held-out tasks. Never run unsafe defaults or generated commands automatically. |
| HI-09 | DEFER or archive | The [challenger matrix](../ledger/overseer/packets/HI-09/a1/challengers.json) supplies static scope only. Keep its independent review gate separate. Require an unmet capability and admission before a pilot. Gas Town is archive-only. |
| HI-10 | KEEP all owners | Require a read-only different-family PASS on this exact build before local integration. The HI-01 verdict covers its own patch only. No production approval follows. |

## What the pilot established

The [HI-01 pilot](../ledger/overseer/packets/HI-01/a1/pilot.json) and [integration receipt](../ledger/overseer/packets/HI-01/a1/integration.json) bind build `ba8d6b7e7f916c301e4aea85c58014efa8d7cd83` to local merge `76ebed965a45feacc934ffc25c0175b4266db773`. The [Claude review](../ledger/overseer/packets/HI-01/a1/review.md) accepted the build from the diff and logs without an independent rerun. The baseline was Class A `processes.py / owned_run`. Two fake roles used simulated Git, test identities and real bounded local Python children. The coordinator reports one build effect, one review effect and one fresh-verdict receipt on each positive path. Those counts come from its summary. The reviewed fallback test covered a missing verdict only.

| Direct cancellation sample | Guard to receipt | Events | Usage |
|---|---|---|---|
| Task build | 0.031 s | RUNNING → CANCELLING → CANCELLED | unknown |
| Local merge | 0.063 s | RUNNING → CANCELLING → CANCELLED | unknown |

One observation per revision. Both are the wrapped incumbent. These intervals do not measure replacement speed. The [11 integrated tests](../ledger/overseer/packets/HI-01/a1/after-test.log) and [contract check](../ledger/overseer/packets/HI-01/a1/after-contract.log) cover identity, rejection of forged completions, cancellation, failure, timeout and replay. Cancelled children can exit zero. The fixture provider pin is UNKNOWN. The wrapper trusts owned process digests after format checks. A lost result can leave an error without step events. No general exactly-once guarantee.

[run_workorder.py](../scaffold/runner/run_workorder.py) retains `load_config` 113–124, `run_order` 125–211, durable attempt marker 151, `persist_attempt` 213–224 and `execute` 226–249. Line 242 calls [harness_adapter.py](../scaffold/runner/harness_adapter.py) `direct_step` 23–75 once per invoked role. It submits once via `owned_run`, checks completion at 7–20 and returns events after reap. Natural success waits for verification. Only the fresh verdict at 248 via `validate_verdict` 96–112 can accept. Keep family, permission, pin, budget, worktree and guard checks.

No live CLI smoke, model, acquired runtime or paired comparison ran here. Quality, security equivalence, cancellation during retry, recovery, cold/warm latency, throughput, CPU, peak RAM/VRAM, operating footprint, token totals, metered cost and code or maintenance savings remain unknown. No paid API calls. Unknown usage stays unknown.

## Proposed annotations to the existing plan

B references [BUILD_PLAN.md](../BUILD_PLAN.md) lines and A references [docs/ACQUISITIONS.md](../docs/ACQUISITIONS.md) lines. Keep B84–115 sequencing, B121 quality floor and B193 exclusions. These are proposed cross-references only.

| Orders | Proposed annotation | Preserve |
|---|---|---|
| S0-01 / W00–W02 | B95,109 · Link the inventory and comparison IDs below. Reconcile source drift and unresolved interfaces. | One registry and canonical Store. No second inventory or new aliases in the catalog on this evidence. |
| S0-02 / W04 / W10 | B96,109–110 · A17–20 · Keep pins separate from runtime admission. | Existing Cedar, isolation, signing, tamper checks, provenance and terms gates. No substitute security framework. |
| S0-03 / S0-05 / W07 | B97,99,110 · A8–10 · Retain gateway and fault tests. Compare one admitted route at a time. | Class B via LiteLLM, documented llama-swap break-glass only, LM Studio frozen, Laya advisory. No second router. |
| S0-04 / W03 / W09 | B98,109–110 · A11 · Keep Inspect SQL, repair and extract fixtures, Docker file/exec boundary and scorers unchanged. | Synthetic transport is insufficient. Require exclusive engine lease, separate VERIFY and hidden suite acceptance. |
| S0-06 / W05 | B100,109 · A12 · Retain DBOS pipeline, private state and receipt path. | Preserve executor pin checks, cache collision, LF and worktree-local WSL checks. No parallel durable engine. |
| S0-07 / S0-08 / W06 | B101–102,109 · A13,15–16 · Link direct transport evidence only. Keep the usage collector and governor. | Keep new jobs disabled pending ledger correction, fresh grant and real smoke. Reconcile one accepted receipt without duplicating usage. |
| S0-09 / W14–W20 | B103,111 · A22–23 · Keep digest-pinned bootc, VM, signing, privacy, update and rollback evidence. | No harness in the image. Prior payload evidence and private image exception stay narrowly scoped. Physical boot held. |
| W08–W11 / W22 | B110,112,144 · A25 · Keep on-demand primitives and Agent Skills with sidecar. Compare disposable jobs before real campaigns. | Two sightings create a candidate. Five passes, holdout and different-family verification precede promotion. |
| W12–W13 / W15–W17 | B111 · A30,34,43 · Keep build123d, Open-LLM-VTuber, VRM/Inochi2D, Pantheon and scoped previews. | No renderer replacement, workforce backend, autonomous scheduler or unrestricted desktop access. |
| W18–W19 / W21–W24 | B111–112 · A23 · Keep paid routes disabled, Android paired client and existing website manifests. | All L01–L20 checks, resources, provenance, licensing and owner launch authority remain. No publication. |
| W25–W27 | B113 · A38,42 · Keep existing optimization research and separate distributed compute work. | Quarantine generated packs. No automatic promotion, publication or steering changes. |

## Source decisions

The [admission record](../ledger/overseer/packets/HX-NEXT-06/a1/admission.json) holds full commits and receipt hashes. Of 24 targets, 23 are acquired sources and 02 denotes installed metadata. Nine are BLOCKED, fourteen DEFERRED and one ARCHIVE. All candidate comparisons and candidate fallbacks are NOT_RUN. KEEP the indicated incumbent in every row. The last column identifies duplicate designs to avoid under B193, with no removals or measured savings implied.

Each row gives the source pin prefix, primary lane, work and HI-00 reference lines, [catalog](../catalog/HIVE_catalog_620_flagged_v2.csv) comparison IDs and incumbent file/symbol spans. Spans use the HI-00 evidence except for the current `run_order` above. Ruflo's implementation span remains unknown. B147 is only a control-plane analogy for 24. No catalog match is established for that archive. All 32 comparison IDs are references only.

| Target and pin | Lane and gate | Work and lines | Catalog | Incumbent anchors | Work to avoid |
|---|---|---|---|---|---|
| 01 Raven `40e6276f587d` | HI-06 BLOCKED | W05/W07/W11/W15/W25 (A12 A38 B110) | HIVE-508, HIVE-437 | work_orders.py / run_job 774-1165<br>scaffold/durable/hive_pipeline.py / pipeline 192-197<br>side_tasks.py / advise 400-408 | Avoid a second graph dispatcher, recipe optimizer or ranking authority |
| 02 Ruflo `c509778f9c44` | HI-03 BLOCKED | W01/W07/W11/W25 (A39 A25) | HIVE-423, HIVE-425 | Ruflo 3.87.0 / getEntry unknown<br>side_tasks.py / advise 400-408 | Reuse installed Ruflo and Laya filtering. No second memory service |
| 03 Aden Hive `5ce5c5c218c9` | HI-06 BLOCKED | S0-06/W05/W06 (A12 A16) | HIVE-510, HIVE-512 | work_orders.py / run_job 774-1165<br>scaffold/durable/hive_pipeline.py / pipeline 192-197 | Avoid a parallel job ledger, lease manager and park/resume engine |
| 04 Omnigent `19841e211897` | HI-01 BLOCKED | S0-08/W07/W08 (A15 A13) | HIVE-426, HIVE-535 | scaffold/runner/run_workorder.py / run_order 125-211<br>m2_model.py / source_call 986-1141 | Avoid another CLI launcher, session receipt or model accounting path |
| 05 LongHorizon-Harness `fb7e1b677d85` | HI-02 BLOCKED | S0-06/S0-08/W05/W25 (A12 A15) | HIVE-510, HIVE-531 | scaffold/runner/run_workorder.py / run_order 125-211<br>scaffold/durable/hive_pipeline.py / pipeline 192-197 | Keep checkpoints and review independent of the inner planner |
| 06 Paperclip `89c6e38ad182` | HI-07 DEFERRED | W06/W15 (A13 B111) | HIVE-581, HIVE-582 | pantheon_runtime.py / execution_binding 505-546<br>storage.py / Store 74-277 | Keep Pantheon and Store authoritative. No new UI scheduler or cost ledger |
| 07 DeerFlow `58fc5bd5b8e6` | HI-05 BLOCKED | W08/W09/W11/W22 (A17 B110) | HIVE-060, HIVE-507 | capability_registry.py / eligible_discovered 250-270<br>scaffold/runner/run_workorder.py / run_order 125-211 | Avoid bypassing registry eligibility, runner or artifact storage |
| 08 Hermes Agent `0d1146454c1f` | HI-05 BLOCKED | W08/W11/W13/W25 (A25 A15) | HIVE-419, HIVE-425 | scaffold/runner/run_workorder.py / run_order 125-211<br>m2_model.py / source_call 986-1141 | Avoid a second session dispatcher, skill registry and promotion path |
| 09 Gas City `bdce367a8a79` | HI-04 BLOCKED | S0-08/W11/W22 (A15 B144) | HIVE-164, HIVE-425 | scaffold/runner/run_workorder.py / run_order 125-211<br>work_orders.py / run_job 774-1165 | Keep coding worktrees, attempt budgets and independent review in HIVE |
| 10 OpenClaw `0f68edcaed4a` | HI-09 DEFERRED | W08/W15/W19 (A8 B111) | HIVE-412, HIVE-513 | pantheon_runtime.py / execution_binding 505-546<br>scaffold/gateway/launch_gateway.py / start_gateway 68-75 | Keep the local gateway and Pantheon binding. No channel authority or public listener |
| 11 Kiro Crew `744a5d68bf75` | HI-09 DEFERRED | S0-08/W05 (A12 A15) | HIVE-510, HIVE-589 | scaffold/runner/run_workorder.py / run_order 125-211<br>scaffold/durable/hive_pipeline.py / pipeline 192-197 | Avoid another workspace bridge or resume controller |
| 12 Agent Zero `2b0b3a416d80` | HI-09 DEFERRED | W08/W09/W16/W17 (A17 A43) | HIVE-516, HIVE-541 | capability_registry.py / eligible_discovered 250-270<br>scaffold/runner/run_workorder.py / run_order 125-211 | Avoid a second privilege broker or arbitrary shell |
| 13 Microsoft Agent Framework `5aac71c017b4` | HI-09 DEFERRED | W05/W08 (A12 B110) | HIVE-502, HIVE-509 | work_orders.py / run_job 774-1165<br>capcontract.py / validate 136-166 | Avoid another typed handoff schema or executor |
| 14 LangGraph `288f4046d72b` | HI-09 DEFERRED | S0-06/W05 (A12) | HIVE-427, HIVE-510 | scaffold/durable/hive_pipeline.py / pipeline 192-197<br>work_orders.py / run_job 774-1165 | Avoid parallel durable state and retry graphs |
| 15 Letta `1131535716e8` | HI-09 DEFERRED | W01/W11/W25 (A39) | HIVE-423, HIVE-430 | Ruflo 3.87.0 / getEntry unknown<br>storage.py / Store 74-277 | Keep retrieval separate from canonical persistence. No competing memory store |
| 16 Letta Code `17026e2fb2f4` | HI-09 DEFERRED | W08/W11/W22 (A15 A39) | HIVE-426, HIVE-589 | scaffold/runner/run_workorder.py / run_order 125-211<br>Ruflo 3.87.0 / getEntry unknown | Keep runner session records and incumbent retrieval. No coding memory daemon |
| 17 OpenHands `720355c9b4ba` | HI-05 BLOCKED | W08/W09/W22 (A15 A17) | HIVE-162, HIVE-541, HIVE-507 | scaffold/runner/run_workorder.py / run_order 125-211<br>capability_registry.py / eligible_discovered 250-270 | Avoid a parallel code launcher, admission path or artifact store |
| 18 Google ADK `cac3311a4e3c` | HI-09 DEFERRED | W08/W11 (A25 B110) | HIVE-502, HIVE-505 | capcontract.py / validate 136-166<br>capability_registry.py / eligible_discovered 250-270 | Avoid a second contract and tool composition registry |
| 19 OpenAI Agents SDK `3da5edaaaf56` | HI-09 DEFERRED | W08/W11 (A8 B110) | HIVE-411, HIVE-509 | capcontract.py / validate 136-166<br>m2_model.py / source_call 986-1141 | Preserve pinned tool handoffs, local leases and usage accounting |
| 20 CrewAI `a9ede40f0bf3` | HI-09 DEFERRED | W08/W11 (A25 B144) | HIVE-425 | work_orders.py / run_job 774-1165<br>scaffold/runner/run_workorder.py / run_order 125-211 | Avoid another role recipe format, dispatcher and review policy |
| 21 Google Harness² `686881751887` | HI-08 DEFERRED | W25 (A11 A38 B113) | HIVE-568, HIVE-570 | capability_registry.py / eligible_discovered 250-270<br>work_orders.py / run_job 774-1165 | Keep offline analysis outside eligibility and promotion decisions |
| 22 MetaHarness `5706d0c75743` | HI-08 DEFERRED | W11/W25/W26 (A25 B144) | HIVE-572, HIVE-593 | capability_registry.py / eligible_discovered 250-270<br>capcontract.py / validate 136-166 | Keep generated skills in quarantine. No automatic registration or promotion |
| 23 Temporal Agent Kit `51121b2f8559` | HI-09 DEFERRED | W05 (A12) | HIVE-531, HIVE-510, HIVE-544 | scaffold/durable/hive_pipeline.py / pipeline 192-197<br>work_orders.py / run_job 774-1165 | Avoid a second recovery, retry and approval service |
| 24 Gas Town `319d33a91b2d` | HI-09 ARCHIVE | W11/W22 (A15 B147) | Unresolved | scaffold/runner/run_workorder.py / run_order 125-211<br>work_orders.py / run_job 774-1165 | Archive only. No duplicate coding control plane or worktree manager |

## Conditions and rollback

- **Admission.** Every source still requires S0-02 dependency closure, provenance, lifecycle hook, license and isolation checks. ToolHive and srt were pinned only in the gate evidence. Resolve ten differing license labels, including NOASSERTION for 08 and 12 and component scope for 17. Resolve dependency advisories and prove applicability before use. No AGPL ships. Counsel before W20. No legal sign-off.
- **Acceptance.** Keep Slice 0 exit unchanged at B91. Require three suites on two routes with receipts, one recovered injected fault, one resumed crash, a booted signed VM image with rollback receipt and every spine tool pinned. Optional challengers add no exit gates. Keep independent Inspect and different-family review. A worker's own success cannot advance accepted state.
- **Comparison.** Require an admitted single challenger against the same fixture, model, reasoning, tools, isolation and stop policy. Record non-equivalence, varied samples, repeats, failures, cold/warm latency, completed work, CPU, peak memory, disk, services, token categories and cost. Require unchanged quality floor, holdouts, denial tests, child teardown, restart from verified checkpoint, no duplicate effects or receipts and a demonstrated rollback. Require a declared measurable improvement with no unacceptable regression. Ties and unknowns keep the incumbent.
- **Budget and access.** $0 paid API. Existing authorized Class A Codex and Claude subscriptions only. Grok unavailable. NVIDIA API and unverified costs disabled. No new accounts, keys, payment, cloud fallback, telemetry uploads, connectors, public ports, privileged installs, unrestricted shell or service registration. Keep owner-started runner only, D18 nightly worktree and stop rules, no automatic activation. Preserve acquisition limits separately from build usage logging and schema-bounded caps.
- **Protection.** Preserve D12–D23 grants and holds, including protected repositories, archives, MOM Inc, MOM-Postiz, OBS, models, memory, owner files and existing branches. Keep isolated user-level environments, D22 host restrictions, D23 storage limits and streaming HOLD. No repeated D21 snapshots, physical boot, push, production merge, deployment or release.
- **Rollback.** Leave every candidate inactive and its source quarantined in place. Keep the named incumbent per row. If the local wrapper is withdrawn, use the prior direct `owned_run` path on the original base. Preserve pins, attempt markers, accepted state, logs, receipts and verdict checks. Reconcile uncertain effects before any separately authorized attempt. No deletion, migration or automatic retry. A future switch requires fixture disable/restore evidence and separate production authority.

## Offline verification

Run from the integration checkout with the preserved packet and archive files. The audit uses pinned evidence, checks the decision rows and exercises only in-memory mutations. Rolling summaries remain coordinator references. The audit grants no approval.

```text
python -IB tools/audit_harness_delta.py test
python -IB tools/audit_harness_delta.py contract
python -IB tools/audit_harness_delta.py security
```
