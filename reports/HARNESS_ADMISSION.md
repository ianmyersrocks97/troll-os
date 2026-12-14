# Harness admission evidence

**24 filed and reviewed. Zero eligible, zero integrated for development,
zero newly activated.** Keep every incumbent. For each exact revision below,
runtime admission is withheld because safety and build evidence is incomplete.
Development integration is also withheld. No candidate has a verified
advantage, recovery result, tested fallback or independent runtime acceptance.
All candidate runs remain `NOT_RUN`. The reviews accepted static decisions.

This decision covers the reviewed inputs at `e31b623d92b11869e297188a008dd5150dc13b68`.
The [source inventory](../../acquisition/RESULTS.md) documents the authorized
24-source scope on 13 December 2026. It covers acquisition and identification.
It grants no installation, execution, registration or distribution rights.
On 14 December at 21:25 UTC the preflight had fourteen filed decisions.
`UNFILED` identifies the ten then missing. By 22:43 UTC the
[decision index](../ledger/overseer/packets/HX-NEXT-06/a1/s9-decisions.json)
linked all 24 reviews and integrations, using attempt 2 for 10 and attempt 1
elsewhere. The inventory states (nine BLOCKED, fourteen DEFERRED, one ARCHIVE)
remain historical. Local development is open under the
[current lane decisions](HARNESS_INTEGRATION_RESULTS.md). Old hold and retry
language in receipts, recipes and comparisons neither grants nor cancels work.

## Reproduction and limits

**EXTEND** `tools/audit_challengers.py`. From this integration root run
`python -IB tools/audit_challengers.py contract filed`. This checks the exact
target directory, every filed object against its full projection, the original
aggregate digest and the indexed receipts, reviews and integration records.
It uses the captured local bytes (CRLF targets, LF review and integration
records). A line-ending rewrite can invalidate a digest. The coordinator
checked Git history separately. This command reads no live queue or Git state.

`contract all` still reconstructs 24 unsigned projections only. Use a two-digit
ID for one object, plus its exact path such as `receipts/targets/TGT-04.json`
to compare one receipt. Omit the selector for the original 12 HI-09 rows.
`test` and `security` accept the same selectors. Security exercises corrupt
source, scan, metadata, scope, identity, permission and evidence fields.
`security filed` adds roster, link, store count and byte total refusals in
memory. The checker only reads evidence and reports decisions.

The checker binds the [preflight](../ledger/overseer/packets/HX-NEXT-06/a1/s9-target-coverage.json)
to the exact acquisition index, HI-09 inventory, admission evidence,
historical map and HI-00 owner list. It checks the 14 earlier stdout digests
without enlarging those evidence maps. In the sibling acquisition directory,
each ID selects `receipts/ID.json` (10 uses the successful `10-tree.json`),
`reports/ID.md` and `recipes/ID.md`. The index pins scan paths and SHA-256s.
The contract records exact upstream, ref, pin, owners, work orders, terms
leads, fallback and comparison. A source revision does not pin a runtime.

## Per-source decisions

The links give the exact pin, owner, fit, reason, comparison and fallback.
Bytes measure local source storage. Manifest counts come from source receipts.
The final column summarizes [historical package attribution](../ledger/overseer/packets/HX-NEXT-06/a1/s9-attribution.json)
and the proposed success measure if the incumbent exhibits the specified gap.

| Filed receipt | Inventory | Source bytes | Manifests | Inputs with package observations and comparison criterion |
| --- | --- | ---: | ---: | --- |
| [01 Raven](../receipts/targets/TGT-01.json) | BLOCKED | 100,780,624 | 18 | Python and JS locks. Zero DAG ordering errors |
| [02 Ruflo](../receipts/targets/TGT-02.json) | BLOCKED | 0 | 0 | Environment lock only. Higher scoped recall@5 |
| [03 Aden Hive](../receipts/targets/TGT-03.json) | BLOCKED | 36,088,616 | 11 | Core, tools and frontend locks. More recoveries, one effect per job |
| [04 Omnigent](../receipts/targets/TGT-04.json) | BLOCKED | 61,098,966 | 32 | pnpm, uv and action locks. Time to one cancelled receipt, no duplicate effects |
| [05 LongHorizon-Harness](../receipts/targets/TGT-05.json) | BLOCKED | 100,348,139 | 11 | Evaluation and frontend only. More completions without repeated steps |
| [06 Paperclip](../receipts/targets/TGT-06.json) | DEFERRED | 73,646,620 | 62 | JS locks including providers. More correct fields with zero writes or invented costs |
| [07 DeerFlow](../receipts/targets/TGT-07.json) | BLOCKED | 33,340,166 | 22 | Backend, frontend and tests. Higher citation recall with zero false citations |
| [08 Hermes Agent](../receipts/targets/TGT-08.json) | BLOCKED | 128,810,051 | 24 | Python, pnpm and npm locks. More exact actions after restart |
| [09 Gas City](../receipts/targets/TGT-09.json) | BLOCKED | 25,145,991 | 10 | Go and JS. More accepted patches without conflicts or self-review |
| [10 OpenClaw](../receipts/targets/TGT-10.json) | DEFERRED | 240,572,907 | 252 | pnpm, Go and release tools. Zero local event loss or duplicates |
| [11 Kiro Crew](../receipts/targets/TGT-11.json) | DEFERRED | 175,347,472 | 20 | Includes test adapters. Restore every file hash with less replay |
| [12 Agent Zero](../receipts/targets/TGT-12.json) | DEFERRED | 30,458,369 | 5 | Python and bridge. More matching artifact hashes with zero escapes |
| [13 Microsoft Agent Framework](../receipts/targets/TGT-13.json) | DEFERRED | 17,715,750 | 86 | Python, samples and UI. Zero misclassified handoffs |
| [14 LangGraph](../receipts/targets/TGT-14.json) | DEFERRED | 3,978,981 | 40 | Includes checkpoint libraries. Fewer repeated nodes, one join |
| [15 Letta](../receipts/targets/TGT-15.json) | DEFERRED | 8,539,025 | 7 | Includes tests and sandbox. Higher recall@5 with zero cross-user results |
| [16 Letta Code](../receipts/targets/TGT-16.json) | DEFERRED | 41,895,873 | 3 | Bun lock only. Recover more accepted edits with zero stale edits |
| [17 OpenHands](../receipts/targets/TGT-17.json) | BLOCKED | 13,066,849 | 4 | Root npm lock only. More verified repairs with zero scope violations |
| [18 Google ADK](../receipts/targets/TGT-18.json) | DEFERRED | 14,349,837 | 7 | Sample requirements only. Accept more valid chains, reject every denied variant |
| [19 OpenAI Agents SDK](../receipts/targets/TGT-19.json) | DEFERRED | 8,274,129 | 6 | uv lock only. Zero session or tool mismatches |
| [20 CrewAI](../receipts/targets/TGT-20.json) | DEFERRED | 114,577,326 | 15 | uv lock only. More required roles without self-review or duplication |
| [21 Google Harness²](../receipts/targets/TGT-21.json) | DEFERRED | 7,161,441 | 1 | Build and optional projection only. Higher blind pair accuracy |
| [22 MetaHarness](../receipts/targets/TGT-22.json) | DEFERRED | 16,003,954 | 104 | JS and Python observations. More valid bundles with zero invalid grants |
| [23 Temporal Agent Kit](../receipts/targets/TGT-23.json) | DEFERRED | 4,527,390 | 23 | Python, TypeScript and Go. Zero lost callbacks, one effect per approval |
| [24 Gas Town](../receipts/targets/TGT-24.json) | ARCHIVE | 5,303,040 | 7 | Go and evaluation JS. No pilot, route comparison to 09 |

**23 shallow Git object stores, 1,261,031,516 bytes.** The original receipts
record passing Git integrity checks without checkout. Their byte counts agree
with the acquisition reports, index and register. The generic zero-byte store
wording in report 02 means zero new transfer. No store was created for Ruflo.
10 uses the successful bounded fetch after the earlier deferral. Installed
footprint, runtime disk use, CPU, RAM, VRAM and latency remain unmeasured.

Seventeen stores record an unauthenticated commit signature. Six (03, 04,
07, 08, 12, 24) record none. Thirteen tags are lightweight. Seven (03, 08,
09, 11, 12, 20, 24) record no tag signature. Only 10 records a tag signature,
also unauthenticated. 21 and 23 are unreleased commit pins from `main`.
02 supplies no signature evidence. Hash agreement establishes local identity.
Upstream signer authentication remains open.

**26 scans, 773 inputs, 22,329 package entries, 3,624 advisory matches.**
The [manifest reconciliation](../ledger/overseer/packets/HX-NEXT-06/a1/s9-manifest-reconciliation.json)
accounts for 770 source manifests (769 ordinary, one via 12), two environment
inputs for 02 and one projection for 21. The historical Syft and Grype
results include optional, development and test dependencies. 670 inputs had
no attributed packages. No fresh scan or advisory refresh was performed.
Package and match counts can overlap. Historical manifest results establish
neither exploitability nor safety, including where counts are zero. Ordinary
scans bind to source receipt, project and revision. Three supplements bind
through the index and their own input hashes and scope.

* 02 has only an environment supplement. Its 547/0 covers installed package
  metadata and the environment lock.
* 12 has 242/179 plus 1/0 for skipped development requirements copied under
  the scanner filename. The source and supplemental file hashes agree.
* 21 has 0/0 plus 3/2 projected from build and optional declarations.
  Ranges remain unresolved. No required runtime dependencies were declared.

[A-02](../ledger/overseer/packets/A-02/a1/integration.json) and the
[Windows snapshot](../ledger/overseer/packets/HX-NEXT-06/a1/s9-windows-advisories.json)
identify affected cross-spawn versions in 17 lock files across 01, 04, 06,
07, 09, 10, 11, 16, 17 and 24. Retain quarantine. No tracked continuation
lock was identified for a patch. Direct edges alone cannot establish reachability.

Terms remain **REVIEW_REQUIRED** for all 24 rows. The stores contain 381
recorded term files. 02 has none. Source and API leads differ on ten records.
08 and 12 pair MIT with NOASSERTION. 13, 19 and 23 need exact SPDX verification
against MIT, 15 and 16 against Apache-2.0. 14 and 20 describe MIT core only,
and 17 limits MIT to the open edition. Component, asset, dependency and
redistribution terms still need review even where labels agree. No AGPL in
the image. No legal sign-off.

## Outstanding gates for every potential pilot

The [admission record](../ledger/overseer/packets/HX-NEXT-06/a1/admission.json)
groups the missing evidence by failure class.

* **Unsafe installation.** No S0-02 runtime pin for these revisions. Verify
  transitive build and runtime artifacts, versions, hashes, lifecycle hooks,
  applicable terms and current advisory exposure before use.
* **Isolation failure.** ToolHive and srt were pinned but absent at inventory.
  Demonstrate bounded processes and resource use, filesystem and routing
  limits, synthetic data, denied egress and no inherited credentials.
* **Missing dependency.** First reproduce a specific incumbent gap. Then
  require a bounded comparison on identical fixtures, measured resources,
  recovery under interruption and a tested return to the incumbent. Preserve
  Store and DBOS authority, S0-04 evaluation and S0-03 before real inference.
* **Missing review.** Require independent acceptance of actual runtime
  evidence before any integration. Static review leaves this gate open.

On failure stop the comparison, preserve its evidence, discard candidate
outputs from consideration and retain the named incumbent. Leave source
objects quarantined in place. No switch occurred and no rollback was tested.
24 stays archive-only regardless of pilot prerequisites.

A measurable next outcome for 05 is a reproducible wrong next step on the
interrupted W05 control, or a recorded absence of that gap on the same
fixtures. Without the gap, retain the control and skip candidate execution.

## Ten proposals unfiled at preflight, now reviewed

Counts below are package entries / advisory matches.

### HI-06 planning

* **01 Raven** `40e6276f587dbfc399724e481a32998c5287c450` (496/241).
  [A-01](../ledger/overseer/packets/A-01/a1/integration.json) reconciles
  41 direct core declarations. Windows Python 3.11.9 misses the floor.
  Linux 3.12.3 meets it but lacks an admitted Raven wheel set. Editable
  build requirements, affected locks and optional plugins need separate
  review. Keep run_job, pipeline and advise. If HI-02 exposes invalid
  ordering, compare identical fork/join jobs under W05. Require zero
  ordering errors without extra retries, new memory or self-promotion.
* **03 Aden Hive** `5ce5c5c218c97bd21f38f1d5baddf7ef009a3661` (679/913).
  Root, core, tools and frontend locks need closure. The local hive-local
  command supplies no Aden evidence. Keep run_job and pipeline. If HI-02
  loses parked work, interrupt delegation on either side of the handoff.
  Require more recovered jobs on one W06 lease and exactly one effect each.

### HI-03 retrieval

**02 Ruflo** `c509778f9c44eae601d848232682de4aa850a4b1` (547/0) names the
v3.87.0 upstream reference. REUSE_INSTALLED records eight earlier identifying
hashes and zero transferred bytes. There is no acquired Git tree or local
term file in this receipt. MIT is metadata. Keep the installation and
existing getEntry/advise boundary unchanged. The [02 review](../ledger/overseer/packets/TGT-02/a1/review.md)
flagged the present-tense "No retry" reason. It describes the three earlier
failures only. Scheduling has reopened. No live memory access is authorized.

The separate [3.88.0 observations](../ledger/overseer/packets/HX-NEXT-06/a1/ruflo-3.88-reconciliation-s8.json)
match 621 lock paths. Four direct cross-spawn edges resolve to 7.1.2,
outside the three recorded ranges. Never transfer the earlier zero-match
count. [A-03](../ledger/overseer/packets/A-03/a1/integration.json) covers
four additional native modules and five lock paths without declared terms.
Three local builds remain unverified. Matching one local prebuild supplies
no independent provenance.
[A-04](../ledger/overseer/packets/A-04/a1/integration.json) distinguishes
64 lifecycle declarations on 61 paths from ten install flags. Execution
is unproven. The [optional dependency check](../ledger/overseer/packets/HX-NEXT-06/a1/s9-optional-peers.json)
found two ruv-fann mismatches and one jose mismatch. Resolve those and
remaining ranges, provenance, terms and fresh advisories first.

Three earlier containment attempts failed. Prove filesystem, process,
credential, data and egress isolation before any memory operation. If scoped
recall falls short, compare identical labelled synthetic namespaces across
restart. Require higher recall@5, zero cross-scope results and no writes
outside the fixture. No live data, upgrade or second store.

### HI-02 recovery

**05 LongHorizon-Harness** `fb7e1b677d85b8dd7a03368f6c7d976c1d0c54bd`
(427/504). The [manifest breakdown](../ledger/overseer/packets/HX-NEXT-06/a1/s9-longhorizon.json)
attributes 420 packages and all matches to evaluation files, seven packages
to the frontend and zero to the main pyproject. The root remains unresolved.
The compared lock lacks lh-harness, hatchling, httptools and watchfiles.
Linux CPython also needs uvloop. No verified transitive wheel closure.

Keep run_order and DBOS pipeline. The [Windows control](HI02_BASELINE.md)
used a real DBOS workflow with a surviving supervisor. The interrupted job
used two contexts versus one, repeated zero accepted steps and retained one
receipt through replay. It proves neither host-loss recovery nor candidate
fallback. If context loss produces wrong next steps, compare identical W05
interruptions. Require better independent S0-04 completion, zero repeated
accepted work, one receipt and no lifetime budget reset. Local round files
and internal audits cannot authorize replay or acceptance.

### HI-05 specialist workers

* **07 DeerFlow** `58fc5bd5b8e6ea46538e9481ba06ca2a46e14e2a` (1509/138).
  [Review 07](../ledger/overseer/packets/TGT-07/a1/review.md) flags the bundled
  frontend-design and skill-creator Apache-2.0 licenses for individual review
  alongside the MIT lead. Isolate backend and frontend locks from extensions.
  Keep registry eligibility and run_order. For missing W08 citations, require higher
  independently verified recall on the same offline S0-04 bundle, with
  zero false citations or external calls.
* **08 Hermes Agent** `0d1146454c1f98757ec420f14ab480c29dc8367e` (2347/81).
  [Review 08](../ledger/overseer/packets/TGT-08/a1/review.md) flags the
  security-guidance plugin's Apache-2.0 license and notice and the root
  `package.json` lifecycle scripts. Resolve those, conflicting labels and
  Python and pnpm locks. Keep run_order and source_call. For a W11 restart
  losing required actions, recover more exact actions on identical S0-04 tasks
  with zero auto-promotions or memory writes.
* **17 OpenHands** `720355c9b4bab9f5b9ffad5f133d886819f193c8` (537/4).
  Four JavaScript inputs include Electron and a fixture. Establish open-edition
  component terms, sandbox ownership and repair artifact provenance. Keep
  run_order and registry eligibility. For W09 repair failures, pass more of
  the same S0-04 repairs with zero out-of-scope writes.

### HI-04 parallel coding

**09 Gas City** `bdce367a8a79f7496765a3744ba92f0c2ed1b469` (772/238).
Review Go module and checksum inputs alongside the affected Windows locks.
Keep run_order and run_job in charge of worktrees and attempts. If parallel
W11 coding loses a patch, compare identical disjoint edits in disposable
worktrees. Require more independently accepted S0-04 patches, zero conflicts
and zero self-review before considering W22. Gas Town stays archive-only.

### HI-08 offline evaluation

* **21 Google Harness²** `6868817518876de8fd170c6a8354daca273b6191` (3/2).
  Bind the exact commit even where the ref says main. Resolve projected build
  and optional ranges. Keep registry eligibility and run_job. If W11 misses
  a contrastive pair, improve blind accuracy on the same W25 pairs with
  zero sandbox exceptions or network access.
* **22 MetaHarness** `5706d0c757431a85214670d20873d70eb3c2cbab` (524/0).
  Resolve Cargo and npm inputs independently of any installed Ruflo packages.
  Keep registry eligibility and capcontract validation. If W11 lacks a skill,
  require more valid static bundles on identical W25 cases with zero invalid
  grants, execution, automatic promotion or publication.

## Fourteen decisions already filed at preflight

The original per-ID gates, exact ownership and fallback remain in
[the filed receipts](../receipts/targets). Counts use the same convention.
04 Omnigent (2507/73) keeps the HI-01 direct runner after synthetic cancellation
only. 06 Paperclip (2441/233) keeps the HI-07 HIVE summary after static and
synthetic projection only. Neither establishes live candidate parity.

The 12 HI-09 decisions retain the gateway for 10 OpenClaw (2221/76),
DBOS recovery for 11 Kiro Crew (1593/7), 14 LangGraph (1690/18) and 23
Temporal Agent Kit (1024/20), and scoped worker controls for 12 Agent Zero
(243/179). Keep typed handoff and dispatch for 13 Microsoft Agent Framework
(979/31), 18 Google ADK (8/0) and 19 OpenAI Agents SDK (214/62). Retain
retrieval and session ownership for 15 Letta (460/544) and 16 Letta Code
(441/66), and W11 recipes for 20 CrewAI (539/136). **24 Gas Town** (128/58)
is archive-only with no install, launch or pilot. Any useful coding comparison
belongs to 09.
