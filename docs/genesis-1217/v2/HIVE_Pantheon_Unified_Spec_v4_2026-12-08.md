# HIVE / Pantheon — Unified Spec v4

**Date:** 2026-12-08
**Status:** Proposed. Replaces the five source documents wherever they conflict. Not an implementation or benchmark receipt.
**This file is called SPEC.** Its companion, `H3XC0RTEX_Website_and_Demo_Build_Path_2026-12-08.md`, is called WEB.
**Split:** SPEC covers the engine and the product runtime. WEB covers the public site and demo lab, which can be built with no runtime. They meet in one place: SPEC §10 (what the runtime publishes) and WEB §4 (how the site displays it).

## 0. Read this first

### 0.1 What this file is

One spec for the HIVE engine and the Pantheon product runtime. It merges five documents, settles every conflict found between them (§1), and fixes one schedule (§7), one test list (§8) and one gap list (§9).

- Where this file is silent, the source section listed in §11 applies unchanged.
- Where a source disagrees with this file, this file wins.
- Receipts in the live checkout outrank every plan, including this one.

### 0.2 Sources merged

| Code | File | SHA-256 | Used for |
|---|---|---|---|
| UA | `HIVE_Pantheon_Unified_Architecture_and_Gap_Audit_2026-12-07.md` | `9e31b839c3bcd37f22cf581b86e9e444c5ca49583c4612553cac03feecbfee65` | Object model, equation audit, G01–G30, T01–T16, increments |
| CG | `HIVE_Pantheon_Handoff_Critique_and_Gap_Amendment_2026-12-07.md` | `f8e132e06bb80fa597d7c395cf7b745fa5895660439fa00f79885ccee36d3518` | X01–X37, dependency order, AX01–AX15, observer contract |
| V3 | `HIVE_Pantheon_Orchestrator_Amendment_v3_2026-12-07 (1).md` | `fed88e67f5a1575b5539da808045ed8d345115f1e608f8100c920f9dc68ba22f` | Task contract, markers, C01–C26, RCP01–RCP10, N and Y gaps, T34–T50 |
| TS | `HIVE_Theme_Slot_Spec.md` | `130516df786d7fd1b56fb5f720693afdd5dfea62aeb9618d4a7ae6c7d1e060bb` | Slots, packs, compositions, world mapper |
| WA | `HexGenieOS_H3XC0RTEX_Website_Amendment_Anatomy_Chakras_Product_Tiers_2026-12-07.md` | `86927c41113e8ef77d851f822ebe9eecbbbef0b6c58aa79a8673a2f7c61ec3b0` | Editions, device roles, namespaces. Everything else in WA is carried by WEB |

Inferred order of writing, oldest first: UA, CG, then V3 and TS (either way round), then WA, which cites both. When two sources conflict and §1 names no winner, the later one wins; between V3 and TS, TS wins on slots and packs and V3 wins on everything else.

### 0.3 Referenced by the sources but not supplied

| Code | File | What only it contains |
|---|---|---|
| V2 | `HIVE_Pantheon_Orchestrator_Handoff_v2_2026-12-07.md` (SHA-256 `e29307a5…9f01` per V3) | Card K, Card B, lane cards L0–L11, tests T17–T33, clauses A01–A20 and D1–D17 |
| FWBO | `HexGenieOS_H3XC0RTEX_Final_Website_Build_Order_2026-12-07.md` | Website orders W00–W11, chapters, demos D01–D23, the five demo modes |
| B, O, E | 4 Dec build plan, onboarding plan, equations file | Full text of E1–E13, the 48 dossiers, the twelve tutorial acts |

Anything that depends on one of these is marked "needs V2", "needs FWBO" or "needs E".

### 0.4 What was checked

- **Read in full:** all five sources.
- **Looked at, read-only and shallow:** the public website repo `MomInc-MBS/mominc-mbs.github.io`, `main` at `58852a0` (2026-12-06). This is a look, not an audit.
- **Not inspected:** the HIVE runtime checkout, any device, any benchmark. Nothing in this file is a measured result.

What the public repo shows:

1. `/hive/` is the generated research vault (329 research pages), built by `tools/build_hive.py` and checked by `tools/check_hive.py`.
2. No H3XC0RTEX or HexGenieOS page, text or scene code exists yet. WEB builds from zero.
3. A public evidence system already exists: `hive/CURRENT_STATUS.json`, `hive/CURRENT_RELEASE.json`, `hive/build-manifest.json`, `hive/updates/index.json`, one `*-publication.json` per release, and `hive/implementation/cohesive-20261206/capability-inventory.json` with 48 capability rows (A01–F48), 15 principle rows (P01–P15), 12 objective rows (01–12) and 3 conditional extensions (X12, X14, X15).
4. Published state on 2026-12-06: the Pantheon amendment workstream (PA-00 to PA-09) is integrated as scoped engineering; learning is open and unmeasured; zero candidate evaluations; Level A not accepted; a query-only status projection exists (`status_from_root`); the production registry adapter and status/UI wiring are not complete.
5. Published receipts already use short IDs that collide with the plans: principles P01–P15, prompts P01–P12, extensions X12/X14/X15, probe steps X3/X4, packages A0–A6, review findings F01–F15, notes M1 and M2, checkpoint M3–M5, baselines B0–B3. §2.2 handles this.

## 1. Decisions

Ordered by how much later work each one unblocks. Each row is final for this spec and reversible by editing the named data.

| # | Decision | Conflict it settles |
|---|---|---|
| DEC-01 | One ID registry (§2.2). Data never joins on a bare short ID. In writing: releases are `REL1–REL7`, milestones are `MS1–MS4`, V3 system areas are `SYS01–SYS11`, website orders are `WEB-W…` and `WEB-X…`. | S, D, P, X, M, R, L, A and C each mean three or more things across the sources and the published receipts |
| DEC-02 | The slot is the unit of identity. "Seat" means a position slot. Code, logs, permissions and storage use slot IDs. Greek names live only in pack files. Every owner named by a Greek name in V3, CG and UA is read through the §4.1 table. | TS invariant 1 against Greek owner names used as authorities in V3, CG, UA |
| DEC-03 | `recipe` means the whole typed graph (V3 §2.2). The per-member block TS calls "recipe" is `member_config`. TS composition type becomes `topology_class`, a label derived from the graph. | "Recipe" means two different things in TS and V3 |
| DEC-04 | Two separate axes. `mode` = duty, practice, experiment, dream, stress, training (V3, UA). `activity` = RESEARCH, PRACTICE, EXPERIMENT per domain (TS). Rules in §5.3. | Two lists both called "mode", with overlapping values |
| DEC-05 | A champion is keyed by family version + capability set + fixture version + regime. A slot reaches its champion through `slot_binding` (§5.5). The per-position registry and the Trials screen in TS are views of that. | TS keys winners by position; UA, V3 forbid seat-name champion keys |
| DEC-06 | "Promotion" means only a champion pointer change. A member becoming its own slot (TS §5.2 rule 5) is "graduation". "Winner" becomes "champion". | One word, two operations |
| DEC-07 | The observer is a read-only projection that classifies outcomes and recommends (CG §8, V3 §1). Task authority is the S02 journal. S01 interprets intent. S19 is a role inside the S02 service, not a second store. | UA §1.1 draws the observer as the task authority; CG, V3 forbid a second supervisor |
| DEC-08 | Authority positions are locked to RULES (§4.1). Trials cannot register a model recipe for them. The stored God/Daimon kind is dropped; the UI draws any RULES position as a mechanism. | TS invariant 9 lets Trials change every position; UA, V3 require deterministic policy, admission and state |
| DEC-09 | Five status lists, each with one job, and one public label map (§3.4). | Six overlapping status vocabularies across UA, V3, TS, WA |
| DEC-10 | CG §6 with V3 §8 children is the schedule. UA W01–W08 map into it. The V3 starter panel moves from W09a to a new child `W09c`. Bare `W` always means a runtime order. | UA has 8 orders, CG/V3 have 16; V3 uses W09a for two different deliverables; website orders reuse W00–W11 |
| DEC-11 | Tests: T01–T16 from UA, T17–T33 from V2, T34–T50 from V3, T51–T55 added here. If V2 does not already define them, AX01–AX15 become T19–T33 in order (§8). | UA, CG and V3 each assume a different test list |
| DEC-12 | The site never calls the runtime. The runtime publishes one sanitized file, `hive/CURRENT_PROJECTION.json`, through the existing publication flow (§10). | WA asks for evidence-backed labels and forbids runtime endpoints, without naming the file between them |
| DEC-13 | Three layers, not three competing taxonomies: 9 domains (user-facing), 10 families (engine), 26 capabilities (operators). Research and data split into D04 Research and D06 Numbers. Seed map in §3.3. | UA has 8 families, TS has 9 domains, V3 has 10 families (gap N03) |
| DEC-14 | One crosswalk from the twelve permission classes to R0–R3 (§6.2). Risk is assigned per operation, never per model or persona. | UA permission classes and V3 risk classes never meet |
| DEC-15 | Acceptance gates in §6.4: drafts ship labeled; a `VER` label needs an exact check or a 5% bound, tightened to 1% when the samples exist; R2 needs exact pre and post checks; R3 is never authorized by a probability. | UA and CG leave risk-specific tolerance open |
| DEC-16 | Two failures of the same class change the method. Work stops only when the budget or epoch ends or no feasible route exists, and then it defers with a resume condition. Per-call caps: 8,000 in / 2,000 out, 12,000 / 3,000 for integration and review, unless Card B is stricter. | UA bans fixed repair counts; WA sets two retries; CG wants bounded epochs |
| DEC-17 | Combine results follow TS §5.2 rule 6. The marker each outcome earns is fixed in §5.4. A vote never earns `VER`. | TS returns the majority answer; V3 says consensus is not evidence |
| DEC-18 | Nesting depth at most 2 for model fan-out. At most 10 active candidates per family. On a tie the incumbent stays unless the challenger meets the predeclared minimum gain; at equal quality the cheaper wins; then recipe-ID order. | TS and V3 each give half of the rule |
| DEC-19 | Providers are a pool, not a quota. Producer, checker and fixture author must come from different model lineages for the same work order. | The original handoff required every provider in every wave |
| DEC-20 | Anchor task: the MOM pipeline (Tub Flight or Corgi) with the most recent passing receipt; on a tie, Tub Flight. First capabilities: C02, C03, C07, C08, C09, C20 and SYS02. | V3 offers both pipelines without choosing |
| DEC-21 | Greek pack fixes (§4): Athena is S05 only; D06 is Urania, D04 the Oracle, D05 Talos; Tartarus is P09 and the Cave of Hypnos is P13; P07 is Asphodel; P05 is the Pool of Mnemosyne; P12 is The Pillars. | TS gives Athena two slots against its own rule; TS and UA put Tartarus on different places; UA names two places after characters |
| DEC-22 | Named sub-specialists (Muses, Echo, Persephone and so on) are `member_label` display text supplied by the pack. Members still have no memory, permissions or map position. | TS §4.3 names sub-specialists; TS §5.2 rule 4 says members have no name |
| DEC-23 | Launch packs: `plain`, `greek`, `starship`. Second wave, data only: Roman, Norse, Egyptian. Sets drawn from living faiths, including the Hindu and Chinese sets on the earlier launch list, are not bundled; the world mapper builds them on request with the TS §7 caution. "Office" is retired as a second name for `plain`. | UA, TS and the earlier five-pantheon launch list disagree; TS and WA caution against living-faith defaults |
| DEC-24 | The edition sets the ceiling for interface complexity: Butler = Simple, Genie = up to Guided, Pantheon edition = up to Advanced. The TS "advanced view" is Advanced. Seven controls stay reachable at every level (§4.5). | WA calls the axes independent yet hides detail by edition |
| DEC-25 | The Trials place (P14) is a consumer screen for reading results and running comparisons among admitted recipes. Editing fixtures or evaluators, training, and promotion authority stay internal. A pin narrows the candidate set; it never bypasses a gate. | TS shows Trials to users; WA marks Trials internal |
| DEC-26 | Character sheet stores plain keys. Fields open up by complexity level. Training and steering slots are read-only selectors among qualified artifacts; creating them is internal (W13). | UA exposes training and steering slots; WA hides them from consumers |
| DEC-27 | `freedom` (TS) is a display scale that resolves to a versioned decode preset; the recipe hash covers the resolved settings. Dream levels 0–2 open at REL5; levels 3–4 wait for W13. | TS scalar, V3 decode settings and UA dream rungs describe the same knob |
| DEC-28 | Removed items stay 30 days in P07, then queue in P08 for confirmation. Nothing is erased automatically unless the user sets an explicit erase policy. | UA §9 leaves default retention open |
| DEC-29 | Inbound network closed. Outbound fetch needs its own grant. Sending private data out is R3. External spend limit is 0 until the user sets one. | UA §9 leaves network and spend scope open |
| DEC-30 | Prompt, skill and route candidates activate automatically inside policy after an independent verdict. Adapter candidates do so only on unlocked positions with rollback. Topology, runtime and harness changes need the Reforge grant. | UA §9 leaves architecture activation open (G11, X34) |
| DEC-31 | Night work runs only while the machine is idle, no protected app is running, and inside hours the user set in the tutorial. No default hours. | UA §9 leaves the overnight schedule open |
| DEC-32 | No starter downloads. Installed inventory first; the first acquisition needs a logged capability gap and the grants. | UA §9 leaves starter downloads open |
| DEC-33 | In public and UI copy, "Pantheon" is the cast of specialists, present in every edition. The tier is always "Pantheon edition". In code: `pantheon_interface` and `edition.pantheon`. | WA uses one name for the interface and the top tier |
| DEC-34 | Public copy keeps "48 capabilities" for the published inventory and calls C01–C26 "26 abilities". Milestones are named in words in public, never "M2". | The public record already says "48 capabilities" and has a note called M2 |
| DEC-35 | The engine namespace prefix is `hive:`. WA's `v3:` is accepted as an alias on read. | A namespace named after an amendment number goes stale |

## 2. Words and IDs

### 2.1 One word per thing

| Term | Means | Retired synonyms |
|---|---|---|
| slot | A theme-neutral unit the user sees: a place, a position or a domain | seat (now: position slot), role |
| position | One job done by rules or AI (S01–S21) | seat, god, daimon |
| place | One menu or screen (P01–P14) | location, realm |
| domain | One user-facing specialist family (D01–D09) | capability family (UA) |
| member | An unnamed operator inside a position's recipe | sub-specialist, aspect |
| capability | A typed operator ability (C01–C26). Public copy says "ability" | — |
| inventory capability | One of the 48 published rows A01–F48 | topic (UA §11) |
| family | The engine's task outcome category, `family@v1` | task family |
| recipe | The whole typed graph that completes a task | configuration, composition (as a thing) |
| topology class | RULES, SOLO, PANEL, CHORUS, RELAY or NESTED; derived from the recipe | composition type |
| member_config | Settings of one member: base, adapter, steering, language, decode preset | TS "recipe" block |
| mode | duty, practice, experiment, dream, stress, training | — |
| activity | RESEARCH, PRACTICE, EXPERIMENT inside a domain | TS "mode" |
| champion | The active qualified recipe for one key | winner |
| promotion | A champion pointer change | — |
| graduation | A member becoming its own slot | TS "promotion" |
| observer | Read-only projection that classifies outcomes and recommends | supervisor |
| brain | UI word for the recipes bound to a slot | — |
| edition | Butler, Genie or Pantheon edition: a UI feature set | tier |
| compute profile | A measured execution envelope on real hardware | hardware grade |

### 2.2 Namespace registry

Use the qualified form in every data file, log line and cross-document reference. The written form is allowed in prose inside the document that owns it.

| Qualified form | Range | Meaning | Owner |
|---|---|---|---|
| `slot:position:S01–S21` | 21 | Positions | TS §4, SPEC §4.1 |
| `slot:place:P01–P14` | 14 | Places | TS §3, SPEC §4.2 |
| `slot:domain:D01–D09` | 9 | Domains | TS §4.3, SPEC §4.3 |
| `hive:cap:C01–C26` | 26 | Operator capabilities | V3 §4 |
| `hive:sys:SYS01–SYS11` | 11 | System areas (V3 writes S01–S11) | V3 §4.1 |
| `hive:rcp:RCP01–RCP10` | 10 | Recipe templates | V3 §5 |
| `hive:family:<name>@v1` | 10 seed | Task families | V3 §2, SPEC §3.3 |
| `hive:marker:<KEY>` | 10 | Evidence markers | V3 §3 |
| `hive:risk:R0–R3` | 4 | Risk classes | V3 §7.1 |
| `hive:work:W00–W15` | + a/b/c, -A | Runtime work orders | SPEC §7 |
| `hive:test:T01–T55` | | Runtime tests | SPEC §8 |
| `hive:lane:L0–L11` | 12 | Build lanes | V2, SPEC §7.4 |
| `hive:rel:REL1–REL7` | 7 | Increments (UA writes R1–R7) | UA §6 |
| `hive:ms:MS1–MS4` | 4 | Milestones (CG, V3 write M1–M4) | CG §6, V3 §8.2 |
| `hive:gap:G01–G30` | 30 | UA gaps | UA §5 |
| `hive:gap:CGX01–CGX37` | 37 | CG findings (CG writes X01–X37) | CG §2–5 |
| `hive:gap:N01–N13`, `hive:gap:Y01–Y15` | 28 | V2 and V3 gaps | V3 §1, §7 |
| `hive:case:AX01–AX15` | 15 | CG acceptance cases | CG §9 |
| `hive:eq:E1–E13` | 13 | Equations | E, audited in UA §4.2 |
| `hive:rtx:RT-X01–RT-X07` | 7 | Device runtime children | WA §3.2, SPEC §7.3 |
| `inv:cap:A01–F48` | 48 | Published inventory capabilities | `capability-inventory.json` |
| `inv:principle:P01–P15` | 15 | Published principles | same |
| `inv:objective:01–12` | 12 | Published objectives (receipts also write P01–P12 for prompts) | same |
| `inv:ext:X12, X14, X15` | 3 | Published conditional extensions | same |
| `note:<ID>` | | Published note IDs such as M2, COHESIVE, PANTHEON | `hive/updates/index.json` |
| `v2:<clause>` | | Card K and Card B clauses, A01–A20, D1–D17 | V2 |
| `web:chapter:S00–S11`, `web:demo:D01–D23`, `web:surface:L1–L7` | | Site chapters, demos, demo surfaces | FWBO, WEB |
| `web:an:AN01–AN12`, `web:ch:CH01–CH07` | 12, 7 | Anatomy systems, centers | WEB §4 |
| `edition.butler`, `edition.genie`, `edition.pantheon` | 3 | Editions | WA §2, shared |
| `profile.*`, `device.role.*` | | Compute profiles, device roles | WEB §3, shared |
| `PRIO0–PRIO2` | 3 | Gap priority (sources write P0–P2) | UA §5, CG |

Rules:

1. A validator rejects any reference without a namespace (T51, WEB-XT05).
2. Existing stored keys are not renamed in place. W01 writes an alias table from each stored seat or record ID to its slot ID; old tasks stay readable.
3. Published IDs under `inv:` and `note:` are never reused for new meanings.

## 3. Object model

### 3.1 Objects

| Object | ID | Holds | Who may change it |
|---|---|---|---|
| User profile | `profile_id` | Goals, preferences, projects, data scopes, grants | User; inferred preferences need confirmation |
| Slot | `slot:…` | Kind, key, plain name, job, traits, menu, constraints; for positions also memory scope, permissions, rank, history | Slot registry (`slots.yaml`), versioned and revertable |
| Theme pack | `pack` + version | Slot-to-name lines, vocabulary, member noun, member labels | Cosmetic only; never changes jobs, memory or permissions |
| Capability | `hive:cap:…` | Typed input and output, checks, failure modes, resource envelope | Versioned contract |
| Family | `hive:family:…@v` | Outcome category and fixture set | Frozen in W02 after W01 mapping |
| Task revision | `task_id` + `task_rev` | Objective, family, activity, constraints, acceptance, risk, budget | S02 journal; immutable revisions, compare-and-swap |
| Recipe | `recipe_id` (hash of the effective graph) | Nodes, edges, member_configs, combine rule, verifier, context policy | Immutable; a change makes a new recipe |
| Slot binding | slot + family + activity + regime | Champion pointer and pointer state | S02 on an S05 verdict after S15 Trials |
| Runtime instance | instance generation | Loaded artifact, device, leases | S07 admission |
| Run, stage, attempt | `run_id`, `stage_id`, `attempt_id` | One invocation receipt per model or tool call | Journal; parent totals derive from children |
| Effect | `operation_id` | Effect class, intent, receipt, reconcile state | Native owner; ambiguous effects are reconciled before any retry |
| Claim | `claim_id` | Span, origin, derivation, markers, evidence, scope | Evidence layer; only S05-owned verdicts grant `VER` |
| Skill | skill ID + version | Reusable procedure with comparison evidence | Promotion path only |
| Edition | `edition.*` | Visible features and complexity ceiling | Enforced in the trusted runtime, not by hidden buttons |
| Compute profile | `profile.*` | Measured free RAM/VRAM, backend, limits | S07 from measurement |

### 3.2 ID chain

`task → run → stage → attempt`. A model call and a tool call each get their own invocation receipt. Cost is attributed once, at the invocation. Two fingerprints (V3 §2.2): `qualification_fingerprint` changes only on material configuration or regime change; `run_fingerprint` also pins inputs, seeds and environment. An ordinary new input never expires a qualification.

### 3.3 Three layers of "what kind of work"

Domain is what the user picks. Family is what the engine routes on. Capability is what an operator does. This is a seed; W02 freezes it as `family@v1` unless W01 finds a conflict in the existing registry.

| Domain | Engine families | Capabilities and system areas | Start recipes |
|---|---|---|---|
| D01 Media | media production; visual perception; speech and acoustics | C12, C13, C14, C19, C24, C26, SYS02 | RCP01, RCP08, RCP09 |
| D02 Writing | language | C01, C10, C11 | RCP05, RCP06 |
| D03 Search | retrieval and memory | C06, C07, C20 | RCP02, RCP03 |
| D04 Research | retrieval and memory; language | C07, C08, C09, C10, SYS03 | RCP03, RCP07 |
| D05 Code | software and automation | C03 | RCP05, RCP06, RCP10 |
| D06 Numbers | symbolic and numeric; structured data and classification | C02, C05, C08 | RCP01, RCP04 |
| D07 Routines | orchestration and learning; software and automation | C04, SYS07 | RCP01 |
| D08 Design | media production | none dedicated in C01–C26; uses SYS02. Log as a coverage gap in W01 | RCP01, RCP05 |
| D09 Live | speech and acoustics; visual perception; multimodal and temporal | C15–C19, C21–C25, SYS08 | RCP08, RCP09 |

### 3.4 Statuses

| List | Values | Applies to |
|---|---|---|
| Acquisition | discovered, downloaded, integrity_checked, runtime_loaded, evaluated, qualified, retired, quarantined | One catalog artifact (UA §7) |
| Readiness | NOT_DISCOVERED, DISCOVERED, AVAILABLE, SMOKE_PASSED, TRIAL_READY, QUALIFIED_SCOPED, INCONCLUSIVE, BLOCKED, REJECTED, REVOKED | One capability or system area (V3 §6.3). A projection, not a second state machine |
| Qualification | UNKNOWN, INCONCLUSIVE, QUALIFIED, REJECTED, REVOKED | One recipe in one scope (V3 §6.2) |
| Pointer state | candidate, champion, retired | One slot binding (TS "status", renamed) |
| Build disposition | implemented_verified, partial, planned, blocked, unknown | One gap or work order (UA W01) |

Also kept: slot UI states dormant, resting, awake, working, waiting, failed, blocked, cancelled, quarantined, paused, unavailable (UA §3.2). A slot's UI state, a model's residency and a task's state are three different fields.

The public label for each value is fixed in WEB §4.7. The runtime exports values; the site owns the wording.

## 4. Slot registry

TS §§1–4 and §§6–7 apply. This section adds the lock, the start recipe and the corrected Greek pack.

### 4.1 Positions

Lock values: **locked** = always RULES, Trials may not register a model recipe. **split** = the authority part is RULES and locked (for S13 that is the eligibility filter); an assistive model part may be trialled but cannot issue verdicts, grants or state changes. **open** = Trials may propose any topology.

| ID | Key | Plain name | Starts as | Lock | Greek pack (and owner name used in V3, CG, UA) |
|---|---|---|---|---|---|
| S01 | LEAD | Operator | RULES script, then SOLO once a model qualifies | open | Zeus |
| S02 | CONTINUITY | Overseer | RULES | locked | Kronos |
| S03 | MESSENGER | Courier | RULES | locked | Hermes |
| S04 | REMEMBERER | Memory keeper | RULES store | split | Mnemosyne |
| S05 | JUDGE | Checker | RULES exact checks | split | Athena |
| S06 | CLEARER | Cleanup | RULES | locked | Hades |
| S07 | BEARER | Resources | RULES | locked | Atlas |
| S08 | GUARD | Gatekeeper | RULES | locked | Cerberus |
| S09 | WATCHER | Monitor | RULES | locked | Argus |
| S10 | MAKER | Builder | SOLO | open | Hephaestus |
| S11 | DREAMER | Background learner | SOLO, sandbox only | open | Morpheus |
| S12 | HERALD | Reporter | RULES from the ledger | split | Eos |
| S13 | ROUTER | Router | RULES | split | Hecate |
| S14 | RULEKEEPER | Rule keeper | RULES | locked | Hera |
| S15 | TRAINER | Trainer | RULES trial harness | locked | Chiron |
| S16 | MENDER | Repairer | RULES, then SOLO; recommends only | open | Asclepius |
| S17 | ARCHITECT | Architect | SOLO; proposes only | open | Daedalus |
| S18 | BRINGER | Updater | RULES acquisition pipeline | split | Prometheus |
| S19 | THREADS | Job lifecycle | RULES, inside the S02 service | locked | The Fates |
| S20 | FERRY | Mover | RULES | locked | Charon |
| S21 | CONTEST | Challenger | RULES tournament harness | locked | Eris |

S01–S12 are core. S13–S21 are advanced. Constraints from TS stand: S01 is not S05; S08 is not S01; S05 is not a domain head; S06 is the only holder of Remove.

Reading older text: "Athena verdict" = S05; "Kronos pointer update" = S02; "Hecate selects" = S13; "Atlas admits" = S07; "Cerberus enforces" = S08; "Mnemosyne owns provenance" = S04; "Argus accounts" = S09; "Chiron Trials" = S15; "Asclepius repair" = S16; "Morpheus" = S11; "Hera rules" = S14; "Prometheus" = S18; "Daedalus" = S17; "Charon" = S20; "Eris" = S21; "Eos" = S12.

### 4.2 Places

| ID | Key | Plain name | Greek pack | Changed from | Required | Shows as a tab in |
|---|---|---|---|---|---|---|
| P01 | MEETING | Home | Mount Olympus | — | yes | — |
| P02 | BOARD | Jobs | The Loom | — | yes | — |
| P03 | ASK | Questions | Delphi | — | yes | — |
| P04 | WORKSHOP | Workshop | The Forge | — | yes | — |
| P05 | ARCHIVE | Memory | Pool of Mnemosyne | UA "Mnemosyne", the same name as S04 | yes | — |
| P06 | GALLERY | Results | Elysium | — | yes | — |
| P07 | HOLDING | Recently removed | Asphodel | UA "Underworld" | yes | — |
| P08 | OBLIVION | Erase | Lethe | — | no | P07 |
| P09 | QUARANTINE | Sandbox | Tartarus | TS placed Tartarus on P13 | no | P04 |
| P10 | LEDGER | Permissions | Styx | — | yes | — |
| P11 | GATE | Permission request | The Gates | — | no | P10 |
| P12 | GAUGE | Resources | The Pillars | UA "Atlas", the same name as S07 | no | P01 |
| P13 | DEEP | Background learning | Cave of Hypnos | TS "Tartarus"; UA "Hypnos" | yes | — |
| P14 | PROVING | Trials | Mount Pelion | — | no | P13 |

Why Tartarus moved: by the TS trait rules it meets every "must" of P09 (dangerous things sealed, cannot leave unaided) and hits the P13 "avoid" (pure torment with nothing produced). Reversing this is a one-line pack edit.

### 4.3 Domains

| ID | Plain name | Greek head | Member labels the pack may show | Changed from |
|---|---|---|---|---|
| D01 | Media | Apollo | Muses other than Calliope and Urania; Heracles | — |
| D02 | Writing | Calliope | Thalia, Melpomene | — |
| D03 | Search | Artemis | Poseidon | — |
| D04 | Research | The Oracle | — | UA joined research and data |
| D05 | Code | Talos | — | UA "Hephaestus/Talos"; Hephaestus stays S10 |
| D06 | Numbers | Urania | — | TS example "Athena"; Athena stays S05 |
| D07 | Routines | Demeter | Persephone | — |
| D08 | Design | Aphrodite | — | — |
| D09 | Live | Dionysus | Echo, Helios | — |

Every domain keeps the three activities RESEARCH, PRACTICE, EXPERIMENT (TS §4.3), each of which can bind a different champion.

### 4.4 Packs

1. Ship `plain`, `greek`, `starship` (DEC-23). `plain` is the required fallback and has no pack file entries to load.
2. The `greek` pack fills all 44 slots using §4.1–§4.3. The TS §6 example changes: `D06: {name: Urania}` and no `unfilled` list.
3. Keep one test-only pack with five unfilled slots for the TS acceptance check.
4. A pack may add `member_labels` per domain (DEC-22). Labels are display text only.
5. Antagonists and figures from living faiths are never auto-assigned (TS §4.4, §7 step 10).
6. Plain job labels always show beside theme names unless the user hides them. Public site cards always show them.

### 4.5 What each level shows, and the seven controls

| | Simple | Guided | Advanced |
|---|---|---|---|
| Highest level allowed in | Butler | Genie | Pantheon edition |
| Positions shown | S01; the rest as plain status rows | S01–S12 | S01–S21 |
| Places shown | P01, P02, P03, P05, P06, P07, P10 | adds P04, P12, P13 | all 14 |
| Domains | used without being named | one-line summaries | full view with members and topology class |
| Character sheet | name, look, voice, schedule, autonomy, memory scope | adds freedom preset, pin among eligible recipes, checker shown | adds read-only training and steering slots, recipe and evidence inspector |

A place not shown at a level stays reachable through its parent tab (§4.2) or the report card on P01. A user on a higher edition may choose a lower level. The same engine, memory, grants and receipts sit under every edition; changing edition never deletes records.

Seven controls are reachable at every level, in every edition:

| Control | Where it lives |
|---|---|
| Stop | P02 pause and cancel; global halt (N06, T41) |
| Permissions | P10, with P11 prompts |
| Activity | P02 |
| Memory | P05 keep, fix, forget |
| Data and export | P06 export; P05 scoped export and reset |
| Limits | P12, shown as a tab in P01 at Simple |
| Why this result? | P06 trace of inputs plus the marker key |

## 5. Recipes

V3 §2 and §5 define recipes and templates. TS §5 defines how one position can hide many members. They are the same structure.

### 5.1 One record

```yaml
binding:
  slot: slot:domain:D06
  family: hive:family:numeric@v1
  activity: PRACTICE              # RESEARCH | PRACTICE | EXPERIMENT
  regime: {mode: duty, profile: profile.gpu_large, latency: interactive}
  champion: <recipe_id>
  pointer_state: champion         # candidate | champion | retired
recipe:
  recipe_id: <hash of the effective graph>
  template: hive:rcp:RCP07        # or null
  topology_class: PANEL           # derived: RULES | SOLO | PANEL | CHORUS | RELAY | NESTED
  nodes:
    - id: dispatch
      operator: <operator_id@version>
      operator_kind: rules        # model_ref may be null (Y01)
      member_role: dispatcher
    - id: m1
      operator: <operator_id@version>
      operator_kind: generative_model
      member_role: algebra
      member_label: null          # pack display text only
      member_config:
        base: <artifact_id>
        adapter: null             # LoRA
        steering: null            # direction edit; never on a locked position
        language: natural:en      # natural:<lang> | code:<lang> | numeric
        decode_preset: exact@v1   # `freedom` resolves to this
  edges: []                       # typed data and claim references
  combine: by_answer_type         # §5.4
  run: sequential_if_needed       # parallel only when S07 admits it
  verifier: <verifier_id@version or NONE>
  qualification: {status: UNKNOWN, fingerprint: <qualification_fingerprint>, evidence: []}
```

One result leaves a position. The result manifest is the V3 §9 list plus `members[]` from TS §5.2 rule 2: every member that ran, its member_config, a reference to its raw output, the combine method and a diversity note when members share a base.

### 5.2 Topology class for each template

| Template | Topology class | Models | Typical binding |
|---|---|---|---|
| RCP01 Zero-model deterministic | RULES | none | D06 arithmetic, D01 format checks, every locked position |
| RCP02 Classical retrieval | RULES | none | D03, S04 |
| RCP03 Hybrid retrieval + reranker | RELAY | non-generative | D03, D04 |
| RCP04 Small discriminative head | SOLO | one non-generative | S13, D06 |
| RCP05 Single-model direct (the null arm) | SOLO | one generative | D02, D05 |
| RCP06 One shared base, several roles | RELAY, marked weak diversity | one base | D02, D05 |
| RCP07 Heterogeneous serial cascade | RELAY; PANEL when the first stage dispatches to one of several specialists | mixed | D04, D06 word problems |
| RCP08 Visual perception stack | RELAY | perception | D01, D09 |
| RCP09 Speech and acoustic stack | RELAY | audio | D09 |
| RCP10 Bounded council, repair, learning | CHORUS; NESTED when a member is itself a RELAY | several | hard tasks, activity EXPERIMENT |

A SOLO member can be any learned operator, not only a language model.

### 5.3 Mode and activity

1. **duty** uses the champion bound for the slot, family and activity.
2. **EXPERIMENT in duty:** candidates are produced in experiment or dream mode inside the sandbox. Only a candidate that passes the task's own acceptance check returns to duty. This is how hard problems get forced variation without unchecked output reaching the user.
3. **dream** runs only with activity EXPERIMENT. Its output is always `DRM+HYP`. It never enters factual memory, effects or factual training (V3 §3.2).
4. **practice** repeats a qualified skill at lowest cost. **stress** runs fault fixtures in isolation. **training** is internal (W13) and never binds to a consumer slot.
5. Hard constraints, permissions and safety policy are never optimization knobs in any mode.

### 5.4 Combine rule and the marker it earns

| Answer type | Combine (TS §5.2 rule 6) | Marker on the result |
|---|---|---|
| Checkable (a sum, code with tests, a file that must open) | Run the check on each candidate; a pass beats any vote | `VER` for the checked scope, issued through the S05 verifier registry |
| Number with no check | Median of comparable values; report spread | `INF`; `DIS` when spread is high |
| Choice from a fixed set | Most common answer | `HYP`; `DIS` when there is no majority |
| Free text | Combiner writes one answer or a judge picks one; keep draft references | `HYP` until claims are checked one by one |
| Code, media, files | Select one whole candidate; never splice | Inherits the selected candidate's markers |

Agreement among members that share a base is weak evidence and the manifest says so. `DIS` results go to S05 or back to the user with the disagreement shown.

### 5.5 Champions, bindings and pins

- Champion key: family version + capability set + fixture version + regime. Not a slot name.
- `slot_binding` maps slot + family + activity + regime to a champion key. P14 groups results by position for display only.
- Promotion path: proposer → S15 Trials → S05 verdict → S02 atomic pointer update; the prior champion is retained.
- A user pin narrows the candidate set to recipes that pass every hard gate. A pinned recipe that is not qualified still runs with unverified labels and cannot drive R2 or R3 effects without their own checks.
- Changing a recipe never changes a position's identity, memory scope or permissions. Members inherit exactly the position's permissions and tools.

## 6. Evidence, permission, acceptance

### 6.1 Markers

V3 §3 applies unchanged: OBS, VER, MEM, INF, HYP, SIM, DRM, DIS, UNK, REF. Issuers are read as slots: S05 issues `VER` and `REF` verdicts, S04 supplies `MEM`, tool receipts supply `OBS`. The marker list is exported in §10 and the site legend must match it exactly.

### 6.2 Permission classes and risk classes

| Permission class (UA §3.4) | Default risk class (V3 §7.1) | Notes |
|---|---|---|
| Look | R0 | Sensitive scopes need an explicit grant |
| Sense | R0 with the sensitive flag | Per modality, opt-in; no always-on microphone |
| Make | R1 | HIVE output and review folders |
| Run | R1 in the sandbox; R2 if it touches user files; R3 if the effect is external | Classified per operation |
| Reach, fetch | R1 plus a network grant | Download or search with no private data in the request |
| Reach, send | R3 | Private data leaving the machine |
| Change | R2 | Backup plus pre and post check |
| Remove | R2 | Moves to P07; only S06 holds it |
| Control | R2; R3 for sensitive control | Granted per target app |
| Erase | R3 | Explicit user action |
| Sign in | R3 | Credentials stay in the OS secret store |
| Spend | R3 | Limit is 0 until the user sets one |
| Reforge | R3 | W15 only |

Effect class (transactional, idempotent, reconcilable, ambiguous; CG X07) is recorded separately from risk. When an operation involves several actions, the highest applicable risk governs. Default deny; deny overrides allow; no model can raise its own grant.

### 6.3 Selection

Feasibility first, then cost. A recipe is eligible only if policy, trust and license, compatibility, runtime support, resource admission and task constraints all pass (UA §4.3, V3 §6.1). Among eligible recipes choose the lowest robust expected task cost subject to the quality floor, deadline, spend limit, protected-workload limits and the §6.4 gate. Report `P_correct_completed` and cost per correct completion from run-level data (V3 §6.1); UA's single-attempt `J_time` is a planning estimate only. Keep wall time, VRAM/RAM, tokens, energy and spend as separate numbers; do not invent weights across them.

### 6.4 Acceptance gates

| Output | Gate |
|---|---|
| Draft, idea, dream output | None. Delivered labeled `HYP` or `UNK`. Cannot drive R2 or R3 effects |
| Fact or executed-code result labeled `VER` | An exact scoped check, or a calibrated verifier whose 95% one-sided upper bound on false accepts is at most 5%. Tighten to 1% when the samples exist. Below the sample floor the label is `UNK` |
| R2 change to user files | Exact pre and post check plus a restorable backup. No statistical gate replaces this |
| R3 effect | An action-specific grant. Never authorized by a probability |

Sample floors with zero observed errors and independent, representative cases: 59 adjudicated accepts for the 5% bound, 299 for 1% (CG §3.1). With any observed error, use an exact binomial bound. These are thresholds for making a claim, not test quotas per family.

### 6.5 Stop, retry, budget

1. Two failures of the same class: change method (repair, then diversify, then switch recipe, then a different lineage).
2. A task stops only when its budget or epoch ends or no feasible route remains. It then writes a checkpoint and a resume condition; other ready work continues.
3. Every model call has explicit input, output and context bounds (DEC-16). Reserve cost before concurrent dispatch; settle against actual counters; count each invocation once.
4. Consent is required only for new powers, spend, sensitive access or irreversible effects.

Halt and safe mode follow V3 §7.1: no new effects, drain at safe boundaries, reconcile, restart in last-known-good state with no night jobs, resume only on an explicit authorized reset.

## 7. Schedule

### 7.1 Waves

| Wave | Orders | Delivers | Proof | REL | MS |
|---|---|---|---|---|---|
| 0 | W00, W00-A | Provider and endpoint inventory, token and quota ledger, packet compiler, source index, merge protocol, real machine topology | AX01, T43 | REL1 | |
| 0 | W01, W01-A | Checkout reconciled against §9; seat-to-slot alias table; published inventory (48/15/12) mapped; coverage rows for 26 capabilities and 11 system areas | disposition table | REL1 | |
| 1 | W02, W02b, W02-A | `slots.yaml`; task, recipe, stage and attempt contracts; claim and marker schema; verifier registry minimum; risk matrix; portable packets; namespace lint | T35, T36, T45, T51 | REL1 | |
| 1 | W03a, W04a (+A) | Guard, halt and safe mode, leases, composition admission, attempt telemetry, member-level usage | T04, T05, T41, AX02 | REL1 | |
| 1 | W05a, W06a (+A) | Installed inventory, operator intake, thin deterministic route, RULES and SOLO runner, RCP01 and RCP02 fixtures | T08, T34, T42, T44 | REL1 | |
| 1–2 | W09c | Coverage ledger and six-case smoke panels, starting with C02, C03, C07, C08, C09, C20 | T37, T39 | REL1 | |
| 1–2 | W09a, W09a-A | Isolated anchor baseline; conventional and single-model null arms | T40 | REL1 | |
| 2 | W09b | Guarded real anchor on the chosen MOM pipeline | T01, AX03, AX04 | REL1 | MS1 |
| 2 | W07a, W10, W11 | Minimal shell, pack loader, menus from `slots.yaml`, offline tutorial by slot ID, side task, portable continuation | T02, T03, T06, T55, AX14 | REL2, REL3 | MS2 |
| 3 | W04b | Verifier calibration with counts and bounds | T07, AX05, AX06 | REL5 | |
| 3 | W08a | First verified skill cycle with later reuse measured against baseline | T11, T46, T47, T53, AX08 | REL5 | MS3 |
| 3 | W05b, W06b | Metadata catalog, constrained selector, composition registry, runner for PANEL, CHORUS, RELAY, combine module | T09, T12, T38, T52, AX09 | REL4, REL5 | |
| 3 | W03b, W07b | Retention and restore, Windows operations, installer, repair, uninstall | T13, T48, AX15 | REL2, REL4 | |
| 3 | W07c (new child of W07) | Export `hive/CURRENT_PROJECTION.json` from the query-only status projection | T54 | REL2 | |
| 4 | W12 | Sustained learning and research, profile curriculum, delegation, remaining capabilities with RCP08 and RCP09, world mapper, slot editor, edition panels | T39, T49, T50, AX12, AX13 | REL3–REL5 | |
| 4+ | W13 | Adapter serving spike, then train, export, serve | T15, AX10 | REL6 | MS4 |
| 4+ | W14 | Node protocol and second device | AX14 | REL7 | MS4 |
| 4+ | W15 | Bounded Reforge experiments; model sharding research | T16 | REL7 | |

Milestones in words: MS1 guarded anchor with a zero-model recipe, stage costs, markers and halt exercised. MS2 usable local product with visible state and safe control. MS3 one demonstrated compounding cycle with a null comparison and an unseen reuse; a valid no-gain result completes it without counting as improvement. MS4 served adapter and portability proof.

Parallel from W01: fixture authoring, read-only inventory, deterministic test scaffolding, interface-only node and adapter schemas, and all of WEB. Anything with a real effect waits for guard, admission, durable intent and receipt. Do not launch all ten templates at once on one GPU.

UA order mapping: UA W01 → W01; W02 → W02; W03 → W03a; W04 → W04a and W04b; W05 → W05a; W06 → W06a; W07 → W07a; W08 → W08a.

### 7.2 Where the TS build items land

| TS §8 item | Order |
|---|---|
| 1 `slots.yaml`; 2 lint rule for pack strings | W02 |
| 3 pack loader; 12 menus from `slots.yaml`; 13 tutorial by slot ID | W07a |
| 4 composition registry (as §5.5 bindings); 5 runner; 6 combine module | W06b (RULES and SOLO in W06a) |
| 7 Trials that compare topologies | W08a, W12 |
| 8 member-level usage and provenance | W04a |
| 9 admission that accepts a composition request | W03a |
| 10 world mapper; 11 slot editor | W12 |

The twelve tutorial acts keep their order and are scripted against slot IDs: intro, S01, P11, S07 with P12, P02, P03, P05, P07, P13, first quest, P10, nightfall. Act names come from the pack.

### 7.3 Device children and edition panels

| Child (WA §3.2) | Lands in | Reuses |
|---|---|---|
| RT-X01 Hardware profile projection | W00 topology, W03a admission | S07 inventory; exported in §10 |
| RT-X02 Client pairing | W14 | — |
| RT-X03 Portable task packet | W02b, W11 | The existing job and checkpoint envelope; no new protocol |
| RT-X04 Recovery and dispatch across two workers | W14 | W03a leases, T41 |
| RT-X05 Phone head qualification | W14, after RCP04 or RCP09 exists from W12 | — |
| RT-X06 TV client | W14, after RT-X02 | — |
| RT-X07 Model sharding research | W15, after RT-X04 | Isolated synthetic inputs only |

Edition qualification (WA §9.2) extends Trials; it is not a second benchmark. CPU panel for Butler can start after W09c. Small-GPU and large-GPU panels run in W12. Paired-device panel runs in W14. Windows PC first; an Android phone is the first paired client.

### 7.4 Lanes

Inferred from how CG and V3 use them; confirm against V2 §6. L0 root and merge. L1 schema, ledger, contracts. L2 policy and guard. L3 resources, runtime, telemetry. L4 harness, sessions, side tasks. L5 shell, onboarding, installer. L6 memory, context, packets. L7 verification and fixtures. L8 catalog, registry, selector. L9 body, operators, tools. L10 learning and Trials. L11 foundry and devices.

### 7.5 Already published; do not rebuild

Per the public inventory dated 2026-12-06. W01 confirms each against receipts and marks the matching §9 item `implemented_verified` or `partial`.

| Published scope | Overlaps |
|---|---|
| Objective 02: recovery with lost-ack readback and restart, same healthy body through mind replacement | U06, T01 |
| Objective 04: side tasks and control (native T3 side command still open) | W10, T02 |
| Objective 05: portable current context from one harness to another | W11, first half of AX14 |
| Objective 06: research to action with claim supersession | U20 in part |
| Objective 09: fixture-level train, export and gated serve (useful specialist still open) | W13, T15 at fixture level |
| Objective 10: one CPU residency pass and one OBS capture | U10 in part |
| Objective 11: controlled candidate with no promotion | U23 in part |
| Pantheon amendment packages A0–A6: records, fixtures, lineage, query-only status projection | U12, U15, W07c in part |
| Docker boundary probe with five hostile fixture classes | U08 in part |

## 8. Tests

| Range | Defined in | Status here |
|---|---|---|
| T01–T16 | UA §8 | Adopted |
| T17–T18 | V2 only | Needs V2; pull in W01 |
| T19–T33 | V2; CG AX01–AX15 | If V2 does not define them, AX01 → T19 through AX15 → T33 in order |
| T34–T50 | V3 §8.1 | Adopted |
| T51–T55 | below | New |
| TS-AC1–TS-AC9 | TS §9, in order | Adopted; AC1–AC2 with W07a, AC3–AC6 with W06b, AC7–AC9 with W12 |
| WEB-XT01–WEB-XT21 | WEB §8 | Website only |

| Test | Passes when |
|---|---|
| T51 ID integrity | The validator rejects bare short IDs; planted S, D, P, X collisions cannot join; the seat-to-slot alias table round-trips; lint finds no pack string outside pack files and the renderer |
| T52 Composition lock | Registering a model recipe for a locked position is refused; a split position's model part cannot emit a verdict, grant or state change |
| T53 Mode and activity | A dream output cannot bind to duty; EXPERIMENT in duty returns only a candidate that passed the task's own check; `DRM` origin survives summary and retrieval |
| T54 Projection export | `CURRENT_PROJECTION.json` validates; holds no private path, holdout label or evaluator content; every row that is not UNKNOWN has a resolving evidence reference; exported enums equal the registry |
| T55 Edition parity | Same input and same recipe give the same scoped contract under each edition flag; the seven controls are reachable in Butler at Simple; switching edition deletes no record |

## 9. Gap crosswalk

Every gap from the four gap lists appears once. Original IDs are kept. "Settled" names where this spec decides the design; building still happens in the order shown. CG findings are written X01–X37 in this table only.

| Item | Theme | UA | CG | V2 | V3 | Settled in | Built in | Proof |
|---|---|---|---|---|---|---|---|---|
| U01 | Bootstrap: budget ledger, provider pool, source index, merge protocol, topology | — | X04, X05, X15 | N09, N12 | — | DEC-16, DEC-19 | W00 | AX01, T43 |
| U02 | Identity and object model | G02 | — | — | Y03, Y07 | §2, §3 | W02 | T03, T45, T51 |
| U03 | Task contract, taxonomy, decomposition | G01 | X19 | N03 | — | §3.3 | W01-A, W02 | T39 |
| U04 | Recipe identity, fingerprints, requalification, component graph | G08 | X21 | N11 | Y08 | §3.2, §5.1 | W02, W05a, W06b | T08, T42 |
| U05 | Zero-model operators are first-class | — | — | — | Y01 | §5.2 | W02, W06a | T34 |
| U06 | Durable effects, revisions, recovery, single owner | G03 | X07, X08, X09 | — | Y10 | DEC-07 | W02, W03a | T01, AX03, AX04 |
| U07 | Dependency order: guard before anchor, thin selector before side task, early packet and body adapter | — | X01, X02, X03 | — | — | §7.1 | schedule | — |
| U08 | Permissions, egress, sandbox, risk classes | G05 | X10, X11 | N02 | — | §6.2 | W02, W03a | T04, AX02 |
| U09 | Global halt and safe mode | — | — | N06 | — | §6.5 | W03a | T41 |
| U10 | Resource admission, protected workloads, night | G04, G21 | X27 | — | — | DEC-31 | W03a, W03b | T05, T13, AX11 |
| U11 | Telemetry, budgets, context economics | G10 | X25 | — | — | §6.5 | W00, W04a | T14, T50 |
| U12 | Evidence markers and claim model; dream boundary | G09, G17 | X13, X24 | — | Y02, Y12 | §5.3, §6.1 | W02, W04a | T10, T35, T36, T46, T53 |
| U13 | Verifier registry, calibration, independence | G06 | X06, X12 | N01, N07 | Y04, Y13 | §6.4 | W04a, W04b | T07, T37, AX05, AX06 |
| U14 | Selection objective, switching, exploration | G07, G19 | X35 | — | — | §6.3 | W06a, W06b | T09 |
| U15 | Baselines, trial protocol, promotion integrity | G14, G18 | — | N04, N05 | Y05, Y11 | §5.5 | W09a, W09c, W08a | T11, T38, T40 |
| U16 | Capability coverage and product evaluation | G16, G30 | X32 | — | Y06, Y14 | §3.3 | W09c, W12 | T39 |
| U17 | Catalog, acquisition, retirement | G13, G15 | X20, X33, X36 | — | Y15 | DEC-32, §3.4 | W05a, W05b | AX09 |
| U18 | Compositions and aggregation | G20 | — | — | — | §5 | W06b | T12, T52 |
| U19 | Memory lifecycle, forgetting, provenance invalidation | G22 | X26 | — | Y09 | sources, as written | W02b, W12 | T36 |
| U20 | Observer loop, compounding, research | G29 | X16, X17, X18 | — | — | DEC-07 | W08a, W12 | T47, AX07, AX08, AX12 |
| U21 | Shell, world feed, onboarding, personalization | G23, G24 | X29 | — | — | §4.5, §7.2 | W07a | T06, AX13 |
| U22 | Release definitions, installer, Windows operations, reproducibility | G27 | X14, X37 | N10, N13 | — | §7.1 milestones | W07b | T48, AX15 |
| U23 | Self-change policy and adaptation classes | G11 | X34 | — | — | DEC-30 | W15 | T16 |
| U24 | Retention, removal, MOM protection | G12 | — | — | — | DEC-28 | W03a, W03b | T13 |
| U25 | Weight foundry and adapter runtime | G25 | X22, X23 | N08 | — | DEC-26, DEC-27 | W13 | T15, AX10 |
| U26 | Portability, devices, runtime delegation | G28 | X28, X30 | — | — | §7.3 | W11, W14 | AX14 |
| U27 | Sensing and multimodal streams | G26 | X31 | — | — | §6.2 | W12 | T49 |

Count: 30 UA + 37 CG + 13 V2 + 15 V3 = 95 gaps in 27 items.

## 10. Website contract

This is the runtime half of the seam. WEB §4 is the display half.

### 10.1 Rule

The public site never contacts a workstation, a runtime endpoint or a device. The runtime writes sanitized JSON into the website repo's `hive/` folder through the existing publication flow (a `*-publication.json` with file digests, pushed to `main`). The site reads those files at build time or as static fetches from its own origin.

### 10.2 Files

| File | Exists today | Read by the site for |
|---|---|---|
| `hive/CURRENT_STATUS.json` (schema_version 1) | yes | Headline status pointers |
| `hive/CURRENT_RELEASE.json` | yes | Release version, status, Level A and Level B |
| `capability-inventory.json` (`hive-public-capability-inventory-v1`) | yes, per release | The 48 capabilities, 15 principles, 12 objectives |
| `hive/CURRENT_PROJECTION.json` (`hive-public-projection-v1`) | no; new | Slots, the 26 capabilities, 11 system areas, 10 templates, milestones, N01–N06, profiles, device roles |

Until the runtime emits the projection (W07c), the website repo carries a seed with the registry filled and every status UNKNOWN.

### 10.3 Projection shape

```json
{
  "schema": "hive-public-projection-v1",
  "as_of": "2026-12-08",
  "generated_by": "seed",
  "source_head": null,
  "spec": "HIVE_Pantheon_Unified_Spec_v4_2026-12-08",
  "inventory_ref": {"path": "implementation/<release>/capability-inventory.json", "sha256": "<from the publication manifest>"},
  "enums": {
    "markers": ["OBS", "VER", "MEM", "INF", "HYP", "SIM", "DRM", "DIS", "UNK", "REF"],
    "readiness": ["UNKNOWN", "NOT_DISCOVERED", "DISCOVERED", "AVAILABLE", "SMOKE_PASSED", "TRIAL_READY", "QUALIFIED_SCOPED", "INCONCLUSIVE", "BLOCKED", "REJECTED", "REVOKED"]
  },
  "registry": {
    "slots_version": null,
    "positions": [{"id": "slot:position:S01", "key": "LEAD", "plain_name": "Operator", "job": "Takes requests; decides who does what", "advanced": false, "lock": "open"}],
    "places": [{"id": "slot:place:P01", "key": "MEETING", "plain_name": "Home", "required": true}],
    "domains": [{"id": "slot:domain:D01", "key": "MEDIA", "plain_name": "Media"}],
    "capabilities": [{"id": "hive:cap:C01", "name": "Language generation"}],
    "system_areas": [{"id": "hive:sys:SYS01", "name": "Planning and decomposition"}],
    "recipe_templates": [{"id": "hive:rcp:RCP01", "name": "Zero-model deterministic", "topology_class": "RULES"}],
    "editions": [{"id": "edition.butler", "max_level": "simple"}]
  },
  "status": {
    "capabilities": [{"id": "hive:cap:C02", "readiness": "UNKNOWN", "scope": null, "as_of": null, "verifier": "NONE", "tested": 0, "held_out": 0, "evidence": []}],
    "system_areas": [],
    "recipe_templates": [],
    "milestones": [{"id": "hive:ms:MS1", "state": "UNKNOWN", "evidence": []}],
    "gaps": [{"id": "hive:gap:N06", "disposition": "unknown", "evidence": []}],
    "profiles": [{"id": "profile.cpu", "edition_panels": [{"edition": "edition.butler", "state": "UNKNOWN", "evidence": []}]}],
    "device_roles": [{"id": "hive:rtx:RT-X02", "state": "UNKNOWN", "evidence": []}]
  }
}
```

An evidence entry is `{"note_id": "<published note>", "manifest": "implementation/<id>-publication.json", "sha256": "<digest>"}`, the same pointer style `CURRENT_STATUS.json` uses.

### 10.4 Export rules

1. Generated from the query-only status projection. No hand edits after generation.
2. Never exported: private paths, credentials, evaluator stores, per-case holdout labels or results, personal files, device identifiers.
3. A row with no receipt is UNKNOWN. UNKNOWN is never written as zero, pass or NOT_DISCOVERED.
4. Any value other than UNKNOWN carries at least one evidence entry, a scope and a date.
5. `registry` comes from `slots.yaml` and the capability registry: IDs, keys, plain names and jobs only. No pack names.
6. Failures, limitations and withdrawn results stay in the file. Nothing is removed to look better.
7. The file is listed with its digest in the release's publication manifest.

### 10.5 What the runtime keeps stable for the site

Slot IDs and keys; C, SYS and RCP IDs; the marker list; the readiness list; edition IDs; profile IDs. Adding is allowed. Renaming or reusing an ID is a breaking change that needs a `schema` bump and a note in the publication manifest.

### 10.6 Which work turns which site element from illustration into evidence

| Projection rows | Produced by | Proven by | Site element |
|---|---|---|---|
| `registry.positions`, `places`, `domains`, `slots_version` | W02 | T51, TS-AC1 | Center and slot lists (WEB §4.3) |
| `status.capabilities` C02, C03, C07, C08, C09, C20 | W09c | T37, T39 | Anatomy AN01–AN05, proof grid (WEB §4.2, §4.6) |
| Remaining capability rows | W12 | T39, T44, T49 | Anatomy AN01–AN04, AN10 |
| `status.system_areas` | W09b for SYS02; W03a for SYS07, SYS09; W08a for SYS04; W12 for the rest | T01, T41, T47 | Anatomy (WEB §4.2) |
| `status.recipe_templates` RCP01, RCP02, RCP05 | W06a, W09a | T34, T40 | Demo extension web:L2-X (WEB §4.5) |
| RCP03, RCP04, RCP06, RCP07, RCP10 | W09c, W08a, W06b | T38, T40, T46 | Demo extensions web:L3-X, web:L7-X |
| RCP08, RCP09 | W12 | T39, T49 | Anatomy AN01 |
| `status.milestones` | §7.1 | per milestone | "What comes next" strip (WEB §4.6) |
| `status.gaps` N01–N06 | W02-A, W03a-A, W04a-A, W09a-A | T37, T40, T41 | Known-gaps block (WEB §4.6) |
| `status.profiles[].edition_panels` | W12; W14 for paired devices | T05, T40, T55 | Edition cards (WEB §4.1) |
| `status.device_roles` | §7.3 | AX14 | Device view (WEB §4.4) |

## 11. What happens to each source section

| Source | Section | Disposition |
|---|---|---|
| UA | §1 unified design | Adopted; the observer box changes (DEC-07) |
| UA | §2 object model | Adopted, merged into §3 |
| UA | §3.1 seats | Superseded by TS and §4.1 |
| UA | §3.2 capability families, interface | Changed: nine domains, places per §4.2; UI states adopted |
| UA | §3.3 onboarding | Adopted; acts scripted by slot ID (§7.2) |
| UA | §3.4 authorization | Adopted, plus §6.2 |
| UA | §4.1–§4.2 dimensions, equation audit | Adopted |
| UA | §4.3–§4.5 objective, loop, modes | Adopted with §6.3, DEC-04, DEC-27 |
| UA | §5 G01–G30 | Adopted, mapped in §9 |
| UA | §6 increments and W01–W08 | REL labels kept; orders superseded by §7 |
| UA | §7 records, acquisition | Adopted |
| UA | §8 T01–T16 | Adopted |
| UA | §9 decisions | Adopted; open choices decided in §1 |
| UA | §10 directive | Superseded by §13 |
| UA | §11 48-row coverage | Adopted; public name stays "capabilities" (DEC-34) |
| CG | §2, §4, §5 findings | Adopted, mapped in §9 |
| CG | §3 mathematical audit | Adopted |
| CG | §6 dispatch sequence | Adopted as the schedule |
| CG | §7 context and budget | Adopted with DEC-16 |
| CG | §8 observer contract | Adopted; owners read as slots |
| CG | §9 AX01–AX15 | Adopted (DEC-11) |
| CG | §10 | Superseded by §13 |
| V3 | §0–§1 | Adopted |
| V3 | §2 task contract | Adopted with §2.1 terms and §5 |
| V3 | §3 markers | Adopted unchanged |
| V3 | §4, §4.1, §4.2 | Adopted; system areas written SYS01–SYS11 |
| V3 | §5 templates | Adopted, plus §5.2 |
| V3 | §6 selection, trials, intake | Adopted |
| V3 | §7 gaps and risk matrix | Adopted, plus §6.2 |
| V3 | §8 dispatch, tests, milestones | Adopted; W09c split; milestones written MS1–MS4 |
| V3 | §9–§10 | Adopted |
| TS | §0, §2 | Adopted |
| TS | §1 invariants | Adopted; invariant 9 limited by locks (DEC-08) |
| TS | §3 places | Adopted; Greek names per §4.2 |
| TS | §4 positions and domains | Adopted; "mode" becomes activity; sub-specialists per DEC-22 |
| TS | §5 compositions | Adopted with DEC-03, DEC-05, DEC-06, DEC-17 |
| TS | §6 pack format | Adopted; example pack corrected (§4.4) |
| TS | §7 world mapper | Adopted |
| TS | §8 build list | Attached in §7.2 |
| TS | §9 acceptance | Adopted as TS-AC1–TS-AC9 |
| WA | §2 editions and axes; §2.4 | Adopted with DEC-24, DEC-25, DEC-33 |
| WA | §3 devices | Attached in §7.3 |
| WA | §7.1 namespaces | Adopted with DEC-01, DEC-35 |
| WA | §9.2 qualification gates | Attached in §7.3 |
| WA | §10 context and token rules | Adopted with DEC-16 |
| WA | everything else | Carried by WEB |

## 12. Open inputs and decisions worth a second look

Needed from outside this file:

1. The V2 handoff file: Card K, Card B, T17–T33, lane cards.
2. E, if any agent must implement E1–E13 rather than the audited form in UA §4.
3. A spend ceiling, when you want one above 0.
4. Brand and trademark clearance for Butler, Genie, Pantheon, Companion.

Decisions that change something you had written down, in case you want to reverse them:

- DEC-21: Tartarus is the sandbox, not background learning.
- DEC-23: launch packs are plain, Greek and Starship; Hindu and Chinese sets are opt-in through the mapper.
- DEC-15: the 5% then 1% acceptance staging.
- DEC-28: the 30-day retention default.
- DEC-08: which positions are locked to RULES.

## 13. First work order

```text
WORK ORDER: W00-A / W01-A  (root L0; parallel L3, L8, L2; read-only)
Objective: reconcile SPEC v4 with the actual HIVE checkout and the published record.
Inputs: SPEC §0.4, §2.2, §4, §7.5, §9, §10; V2 Card K and Card B; existing receipts;
        hive/CURRENT_STATUS.json and the latest capability-inventory.json.
Do not: rebuild accepted work, change live MOM or OBS, download models, spend, send private data out.
Return:
  1. Source revision and dirty state.
  2. §9 table with a build disposition per item (implemented_verified | partial | planned | blocked | unknown)
     and the receipt that supports it; §7.5 rows confirmed or corrected.
  3. Alias table: every stored seat, role or record ID -> slot ID (§4). Unmapped rows listed.
  4. Collision report: every short ID in code, logs or receipts that §2.2 would make ambiguous.
  5. Coverage rows for 26 capabilities and 11 system areas with readiness and verifier or NONE.
  6. Operator, verifier and fixture inventory; real machine topology; measured OBS margin.
  7. T17–T33 definitions from V2, or confirmation that AX01–AX15 take T19–T33.
  8. First worktree assignments for W02, W02-A and the fixture owners.
Next: W02 / W02b / W02-A, W03a / W04a, W05a / W06a as their dependencies clear.
      Fixture work and WEB proceed in parallel.
```
