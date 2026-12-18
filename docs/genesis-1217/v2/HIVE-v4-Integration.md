# HIVE v4 → HexGenieOS | Gap Audit and Integration Spec

**Date:** 17 December 2026
**Source audited:** `HIVE v4 Unified Build Direction & Orchestrator Prompt (1).md` (17 Dec 2026)
**Checked against:** `hx/unified-v3` @ `02dbc1c` (`D:\hive-work\unified-v3`), `HexGenieOS-Unified-Build-Plan-v3.md`, `HexGenieOS_Interface_Charter.md`, `OWNER_SETTINGS.md` (rulings 1–5), `AGENTS.md`, and `D:\Repos\hive-ai` on `build/prototype`.
**Status:** ACTIVE (Q1–Q7 defaults adopted per 2026-12-17/18 `OWNER_SETTINGS.md`, alongside `D-LOCAL-MODEL-QWEN4`). Embedded code-level constraints (HV4-01, HV4-02, HV4-08, HV4-10) verified live.
**Home:** `docs/genesis-1217/v2/HIVE-v4-Integration.md`, precedence slot 4.5 (below the Charter slot 2.5 and Forge slot 4, above Interface Spec slot 5).

---

## 0. Verdict

The source document is a good statement of values and a poor build spec for the repo that exists. It was written as a greenfield project. Three things follow from that:

1. **About half of its "Phase 1" already exists** in `hx/unified-v3` under other names (membrane, egress gate, provenance log, scaffolding levels, role registry, DBOS durable jobs, canonical Store).
2. **Seven of its instructions contradict binding owner rulings** (new repo, brand ban on "Genie", renderer, hosted-model tiers, Pantheon roster, hive pacing, stack re-selection).
3. **Its real new content is small and specific:** encryption at rest, bitemporal memory with TTL and rollback, a deterministic effect firewall, a deterministic Laya threshold gate, the Guild growth framing, and the Bucket A/B scope line.

So the integration is a set of 12 delta work items on the existing spine (Section 5), not a new monorepo.

---

## 1. Gap audit

Severity: **C** = conflicts with a binding ruling, **G** = missing or untestable in the source, **I** = the source contradicts itself.

### 1.1 Conflicts with binding GenieOS rulings

| # | Sev | Source says | GenieOS already rules | Resolution used in this spec |
|---|---|---|---|---|
| C1 | C | Initialise a new `/hive-v4` monorepo | Plan v3 Focus 0 exists to end a three-way split; `AGENTS.md`: one registry, task graph, Store and Executor | No new repo. Every module maps to a path in `hx/unified-v3` or `hive-ai` (Section 3) |
| C2 | C | Avoid `Gemini/Genie/Genesis` in core OS branding | The product is HexGenieOS; the UI folder is `genesis/`; the plan names the Genie presenter | Owner ruling Q1. Default: the ban is ignored for internal names; `CORE_OS` is not adopted |
| C3 | C | "Stage 1A" is the HIVE v4 core build | Stage 1A already means "Hold the orb" (committed `ec38828`) | Rename this track **HV4**; items are `HV4-01…12` |
| C4 | C | `three.js` / `WebGPURenderer` simulated e-ink, zero idle animation | `R1`: chrome, orb and characters stay glyphs (Canvas 2D glyph engine); Charter 2A wants blob energy that follows state; six touch-physics boards are owner-approved | "Calm" becomes a behaviour contract on the existing renderer (HV4-09), not a renderer swap. Zero-idle-animation is owner ruling Q4 |
| C5 | C | Tier 1 hosted frontier models (names listed are generic and partly stale); "opt-in frontier escalation" | `D16` $0 paid spend, `D-THINK-CLI` Class A subscription CLIs only, `D-MULTI-AGENT-SPLIT` names the actual lanes | Routing table replaced with the ruled lanes (Section 6) |
| C6 | C | Six Guild roles (Sentinel, Steward, Wayfinder, Guildmaster, Apothecary, Chronicler) as *the* Pantheon | `D-PANTHEON-ROSTER`: six Forge roles locked for launch, over an extensible `RoleRegistry` | Guild is added as a second role pack on the same registry (HV4-08). Forge roles are untouched. Owner ruling Q2 |
| C7 | C | Mind "wakes only during `ACTIVE` windows" | Charter §2.1: the hive is exempt from pacing and may run all night; pacing binds the human-facing side only | Rotation states gate the membrane and the GPU voice reservation, never hive background work (HV4-05) |
| C8 | C | "Confirm stack before writing"; orchestrator must propose a tech stack | Stack is decided: Python HIVE core, SQLite WAL Store, DBOS Transact, LiteLLM + llama-swap, glyph web client | The first-output step is deleted from the prompt (Section 6) |
| C9 | C | One encrypted store in `/core/memory` holds all personal state | Canonical HIVE `Store` is the single truth; `harmonia.sqlite` holds interface state | No third store. Encryption and bitemporal columns are added to the existing ones (HV4-01, HV4-02) |
| C10 | C | Weeks 1–2 / 3–4 / 5–6 phases | Plan v3 runs Focus 0–6 with no calendar and no owner stops between stages | Each item is slotted into a Focus (Section 5) |
| C11 | C | "Reject any sub-agent PR" | No pushing, no merging own work; review is a different-family PASS on a local commit | Wording changed to commit review + receipt |
| C12 | C | Software-only; phone haptics in Phase 3 | GenieOS is also a bootable Debian 13 OS (`D-OS`, `D-OS-BASE`); phone checks are held for last (`D-PHONE`) | Haptics move to the end batched phase. Debian packaging column added to each item |

### 1.2 Things the source leaves undefined or untestable

| # | Sev | Gap | Why it blocks a build | Fix in this spec |
|---|---|---|---|---|
| G1 | G | Eight schemas are named, none has fields | A coder cannot write a contract from a name | Field lists in Section 4 |
| G2 | G | `< 1 s` rollback has no dataset size, hardware, or scope | Unmeasurable; and external effects cannot be rolled back at all | HV4-03: memory rows only, 100k rows on the workstation SSD, effects excluded and listed |
| G3 | G | Rollback against TTL deletion is not ordered | A rollback could resurrect data the user's TTL already destroyed | Rule: tombstones and TTL purges survive rollback. Tested in HV4-03 |
| G4 | G | TTL deletion ignores WAL, FTS5 index, `sqlite-vec` embeddings and Markdown copies | "Deleted" data stays searchable | HV4-02 purge covers all four, with a zero-hit check (matches Plan v3 Focus 3 forget proof) |
| G5 | G | Key management: who holds the key, recovery, rotation, loss | An encrypted store with no recovery story loses user data | HV4-01 + owner ruling Q3 |
| G6 | G | Coprime intervals 2, 3, 5, 7, 11, 13 have no unit, no job assigned to each, and no source | Cannot be implemented or tested | HV4-06 assigns unit (focus cycles) and one job per interval; marked as a tunable default, not a biological claim |
| G7 | G | `salience_inhibitor`, "sleep replay", `glial_maintenance` have no inputs, outputs or acceptance test | Names only | Mapped to existing mechanisms: interruption budget, `maintenance.py`, `learning_memory.py` (Section 3) |
| G8 | G | Firewall verb `MODIFY`: nothing says what may modify an action or how | A deterministic gate that rewrites actions is a second planner | HV4-04: `MODIFY` may only narrow (drop targets, lower scope, add confirm). Never adds |
| G9 | G | "Uncertainty-aware" router has no measure or threshold; "explicit consent" has no record | Untestable | Use existing `model_choice.py` + `DispatchGate` + `UsageLedger`; consent is a provenance row per Charter P1 rule |
| G10 | G | No data classes. `data_class` is a column with no values | Privacy test has nothing to assert | Adopt Charter P0 / P1 / P2 exactly; untagged = P0 |
| G11 | G | Test "zero personal data leaves local storage" is an unprovable negative | Passes vacuously | Replace with egress-gate unit tests plus a network capture over a scripted session (Charter 3A test) |
| G12 | G | Revenue is the stated objective and there is no product, buyer, price, licence, or first sellable unit | The "immediate objective" has no deliverable | Owner ruling Q5. Not an agent decision: release signing, publishing and legal sign-off stay with Ian (`D13`) |
| G13 | G | Survivor-safety claim has no threat model (abuser with device access, coerced unlock, visible traces) | A safety claim with no threat model must not ship | Claim is parked (Section 7). HV4-01 only delivers encryption at rest |
| G14 | G | COPPA / family positioning with no age gate, parental consent or data map | Legal claim, not an engineering fact | Parked with G13 |
| G15 | G | Fitness, nutrition and finance coaches have no advice-safety boundary | Health and money advice need a scope line | `CoachArchetype.out_of_lane` list and refusal test (HV4-07); finance actions are T3 |
| G16 | G | `LedgerSplit`, `RewardPolicy`, "Visa Tax" are undefined money seams | Speculative schema; any money logic is risk tier T3 | HV4-12: reserved names and version field only, no logic, no tables |
| G17 | G | Orchestrator prompt has no worktree path, receipt format, pin rule, budgets, protected-asset list, or "untrusted text is data" rule | An agent following it would break `AGENTS.md` | Replacement header in Section 6 |
| G18 | G | No accessibility, no error states, no backup/restore, no schema migration plan | Missing entirely | Accessibility defers to the Interface Spec; backup and migration added to HV4-01/02 acceptance |
| G19 | G | "Scientific Gradual Shift" cites Sweller and Wood/Bruner/Ross but defines no measurement | The claim cannot be checked | Rank changes are driven by `scaffolding_level` rows (HV4-08); the word "scientific" stays out of product copy until measured |

### 1.3 Places the source contradicts itself

| # | Source A | Source B | Resolution |
|---|---|---|---|
| I1 | Graceful Exit: 100% of state in open plain Markdown/JSON | Privacy: single encrypted store | Encrypted at rest; a user-run export writes plain SQLite + Markdown. Export is a T2 action with read-back |
| I2 | User/**family**-held keys | Domestic-abuse survivor safety | These pull opposite ways. One key holder per profile; no shared family key by default. Q3 |
| I3 | Observer is 100% non-LLM | Laya Decision Layer sits inside the Observer | `D:\Repos\laya` ships CUDA/model compose files, so it appears model-backed (verify). Laya scores; a fixed threshold table decides; a Laya outage or low confidence can only tighten. Matches the brain rule "Laya is advisory until calibrated" |
| I4 | "High-frequency" encouragement | Calm UI, silence in `DORMANT`, anti-confetti | Encouragement rides inside replies the user asked for. It never spends an interruption |
| I5 | Four visible Ranks | No XP bars, no streaks (and Charter M7; 4A "never shown as a streak") | Rank is a label derived from scaffolding levels. No bar, no counter, no "next rank in…" |
| I6 | Single-keystroke `STOP` | Hands-free calm system (and Charter M4 spoken Stop) | Both: spoken "Stop" and one key, same handler, no model in the path |
| I7 | TTL auto-deletion | Chronicler keeps lineage and proof of growth | TTL applies per `data_class` and record kind; mastery records default to no TTL, raw signals default to short TTL |
| I8 | Bitemporal append-only history | Git-like rollback | Rollback is a new commit that supersedes, never a history rewrite |

### 1.4 Already built (do not rebuild)

| HIVE v4 asks for | Exists at | State |
|---|---|---|
| One door between Mind and human; action previews; sign-off on irreversible effects | `scaffold/harmonia/membrane.py` (`Membrane.submit`, `override`, `why`), risk tiers T0–T3 | Built, H1 spine, tests in `test_harmonia_spine.py` |
| Zero cloud leakage of personal data | `scaffold/harmonia/egress.py` (`check_egress`, P0/P1/P2, untagged = P0) | Built |
| Radical legibility | `provenance_log` table, `why_plain` ≤ 25 words | Built |
| Scaffold mode fading | `scaffolding_level` table (0 guide → 3 graduated) | Schema built; behaviour is Charter step H8 |
| Pacing / interruption silence | `biological_state`, `interruption_budget`, `deferred_rule` tables | Schema built; state engine is Charter step H4 |
| Anti-confetti | Charter M7 + `_scan_pullback` in the membrane | Built |
| Versioned capability registry | `scaffold/harmonia/registry.py`, `scaffold/coordinator/role_registry.py` | Built for Forge roles |
| Durable tool jobs that survive Mind restarts | DBOS Transact, `scaffold/durable/`, `scaffold/coordinator/photo_workflow.py` | Built |
| Ownership leases | `hive-ai/src/hive/resource_leases.py` | Built in HIVE core |
| Local-first router with token accounting | `model_choice.py`, `dispatch_gate.py`, `usage_ledger.py`, LiteLLM `:4000` + llama-swap `:8080` | Built |
| Lineage | `lineage.py`, `learning_lineage.py`, `memory_store.py` | Built; not bitemporal, not encrypted |
| No self-modifying verifiers | `AGENTS.md` (builders never edit scorers; holdouts ACL'd) + Charter M3 | Rule in force |

Not found in either repo (searched `scaffold/` and `hive-ai/src`): SQLCipher or any at-rest encryption, `valid_to` / `ttl_expires_at` columns, tombstones, a commit/rollback API on memory. These are the genuine new work.


### 1.5 Verified Code-Level Refinements (Mandatory in HV4-01, HV4-02, HV4-08, HV4-10)

1. **Plaintext Artifact Files & Notes (HV4-01 / HV4-02):** hive/storage.py:put_artifact() previously wrote plaintext JSON under <root>/artifacts/<sha256>.json. HV4-01 MUST AEAD-encrypt (AES-256-GCM) rtifacts/*.enc blobs and encrypt Harmonia 
otes/*.md (
otes/*.md.enc) when vault passphrase encryption is active (plain .md is emitted only on explicit T2 Graceful Exit export or unencrypted legacy mode). HV4-02's TTL/tombstone janitor MUST unlink orphaned artifact blobs alongside SQL rows, FTS5, sqlite-vec, and PRAGMA wal_checkpoint(TRUNCATE).
2. **DBOS + Encrypted SQLite + sqlite-vec Separation (HV4-01):** scaffold/coordinator/photo_workflow.py isolates DBOS 3.7.0 in <state_dir>/dbos.sqlite. Keep DBOS separate and unencrypted holding ONLY opaque 	ask_id / item_id references (zero P0 payloads). sqlite-vec MUST load into the encrypted SQLite connection (sqlcipher3 / verified ABI driver), never stock sqlite3.
3. **Laya Model-Backed Advisory Constraint (HV4-10 / Contradiction I3):** D:\Repos\laya\README.md confirms Laya is a non-autoregressive neural System-1 model (~33 ms forward pass, 0.362 zero-shot vs 0.766 fine-tuned). Laya remains strictly an advisory scorer behind deterministic ule_weight thresholds, fails closed to ESCALATE, and can NEVER flip BLOCK to ALLOW.
4. **Charter M3 Role Scope Guard (HV4-08):** scaffold/coordinator/role_registry.py L81-84 forbids membrane.* and egress.* scopes on any role. Guild guard (Sentinel) and ledger (Steward) MUST remain read-only/advisory presenters (or submit Proposals), never write-scoped controllers of the membrane or egress gate.
---

## 2. Owner rulings needed

One line each. The default is what this spec assumes until Ian says otherwise.

| ID | Question | Default assumed |
|---|---|---|
| **Q1** | Keep the HexGenieOS / Genie / Genesis names, or adopt the source's ban and a new brand? | Keep. `CORE_OS` not adopted |
| **Q2** | Guild roles: replace the six Forge gods, add as a second pack, or internal nicknames only? | Add as a second pack on `RoleRegistry`; Forge roles stay |
| **Q3** | Who holds the store key, and what happens if it is lost? | One passphrase per profile, held by that person; a printed recovery code at setup; no shared family key |
| **Q4** | Does "zero idle animation" apply to the orb and the six physics boards? | No. Orb and boards stay; chrome and background stop animating when idle, and a "Calm" setting stills everything |
| **Q5** | What is the first thing sold, to whom, under what licence? | Unanswered. Blocks nothing in HV4-01…12; blocks any revenue claim |
| **Q6** | May `LedgerSplit` / `RewardPolicy` exist as empty reserved schemas now? | Yes, names and version only |
| **Q7** | Survivor-safety and COPPA positioning: in scope now? | No. Parked until a written threat model exists |

---

## 3. Crosswalk: HIVE v4 term → GenieOS home

Disposition uses the `AGENTS.md` vocabulary: `REUSE_EXACT | EXTEND | NEW | BLOCKED`, plus `PARK`.

| HIVE v4 term | GenieOS name and path | Disposition | Item |
|---|---|---|---|
| Observer | HIVE Coordinator + `Membrane` + `dispatch_gate.py` | REUSE_EXACT | — |
| Pre-Execution Verification Firewall | New `scaffold/harmonia/firewall.py`, called from `dispatch_gate.py` before any tool effect; Cedar/ToolHive enforce underneath in Focus 5 | NEW | HV4-04 |
| Firewall `ALLOW / MODIFY / ESCALATE / BLOCK` | Effect-side verbs. Membrane keeps `delivered / batched / awaiting_confirm / dropped` for human-facing output. `ESCALATE` = emit an `ask_approval` Proposal | NEW (mapping) | HV4-04 |
| Laya Decision Layer / `laya_gate` | Adapter to the one existing loopback service (`:8791`) + fixed threshold table in `rule_weight` | EXTEND | HV4-10 |
| Calibration trace logger | Rows in `provenance_log` with `rule_id = laya.*` | REUSE_EXACT | HV4-10 |
| Biological Rotation Clock | `biological_state` + Charter §6 state engine (step H4) | EXTEND | HV4-05 |
| `ACTIVE / CONSOLIDATING / DORMANT / OVERRIDE` | A derived view over `biological_state.mode` (table in HV4-05). `OVERRIDE` = `manual_lock` | EXTEND | HV4-05 |
| `salience_inhibitor` | `interruption_budget` + interruption classes (`critical` bypasses) | REUSE_EXACT | — |
| Coprime scheduler / `glial_maintenance` | `hive-ai` `maintenance.py` + `supervisor.py`, scheduled by cycle count | EXTEND | HV4-06 |
| Sleep replay | `learning_memory.py` replay against sealed holdouts (Plan v3 Focus 5 item 3) | REUSE_EXACT | — |
| Fast / Medium / Slow loop | Session context / maintenance jobs / holdout-verified promotion (`hive_admission.py`) | REUSE_EXACT | — |
| Single encrypted store | Canonical HIVE `Store` + `harmonia.sqlite`, both encrypted at rest | EXTEND | HV4-01 |
| Bitemporal columns, TTL janitor | Added to `memory_store.py` tables | EXTEND | HV4-02 |
| `memory.rollback(commit_id)` | New API on `memory_store.py` | NEW | HV4-03 |
| Graceful Exit | Export command (plain SQLite + Markdown + JSON) | NEW | HV4-11 |
| Offline Switch | Egress gate forced to "no remote routes"; Charter 3B test | EXTEND | HV4-11 |
| Delegate Mode | Task mode **Do it** | REUSE_EXACT | — |
| Scaffold Mode | Task modes **Show me** / **Teach me** + `scaffolding_level` | REUSE_EXACT | — |
| Guild Pantheon (six roles) | Second role pack in `role_registry.py` | EXTEND | HV4-08 |
| Ranks I–IV | Label derived from `scaffolding_level` | EXTEND | HV4-08 |
| `coach_archetype`, `corpus_version` | New fields on registry entries | EXTEND | HV4-07 |
| Uncertainty-aware router | `model_choice.py` + `DispatchGate` + `UsageLedger` | REUSE_EXACT | — |
| `/core/body` durable tools | DBOS workflows, `scaffold/durable/` | REUSE_EXACT | — |
| `/ui-calm` simulated e-ink | Calm behaviour contract on `scaffold/interface/genesis/` | EXTEND | HV4-09 |
| Mobile haptic punctuation | End batched phone phase | PARK | — |
| `LedgerSplit`, `RewardPolicy` | Reserved schema names | NEW (stub) | HV4-12 |
| `/ecosystems` empty plugin interfaces | Not created. Bucket B stays a list (Section 7) | PARK | — |
| `/tests` independent audit suite | Existing VERIFY lane, Inspect suites, different-family review | REUSE_EXACT | — |

**Guild ↔ existing roles** (for HV4-08; the two packs coexist):

| Guild role | Proposed `RoleId` | System function it fronts | Nearest Forge role |
|---|---|---|---|
| The Sentinel | `guard` | Firewall, Stop, manual lock, egress gate | — (system) |
| The Steward | `ledger` | Laya threshold gate, budgets, `UsageLedger` | — (system) |
| The Wayfinder | `quest` | One question or one real-world micro-quest | Athena (`plan`) |
| The Guildmaster | `mentor` | Show me / Teach me, scaffolding fade | Hephaestus (`craft`) |
| The Apothecary | `body` | State engine, pacing, fitness and nutrition lanes | — (MyR5 adapter) |
| The Chronicler | `archive` | Memory store, lineage, export | — (system) |

---

## 4. Contracts (fills gap G1)

Python dataclasses or Pydantic in `scaffold/harmonia/contracts.py`; JSON Schema exported for the web client. Field names reuse the Charter's where one exists.

| Contract | Fields | Notes |
|---|---|---|
| `ActionProposal` | `id, task_id, source, tool_id, effect_kind (read\|local_write\|outbound\|irreversible\|money), targets[], risk_tier 0–3, data_class P0\|P1\|P2, preview_plain, reversible bool, undo_ref` | Effect-side twin of the Charter §5.3 Proposal |
| `FirewallDecision` | `proposal_id, verdict (ALLOW\|MODIFY\|ESCALATE\|BLOCK), rule_id, why_plain, narrowed_fields[], decided_ts` | `MODIFY` may only remove targets, lower scope, or raise the confirm level |
| `ControlState` | `rotation (ACTIVE\|CONSOLIDATING\|DORMANT\|OVERRIDE), manual_lock, stop_latched, offline_switch, generation` | `generation` increments on every Stop; stale work checks it |
| `MemoryCommit` | `commit_id, parent_id, ts, author (user\|harmonia\|hive), rows_changed, reason_plain` | Append-only chain |
| Bitemporal row columns | `valid_from, valid_to, recorded_at, superseded_by, data_class, ttl_expires_at, commit_id, tombstone` | Added to every memory table |
| `CoachArchetype` | `id (fitness\|nutrition\|learning\|finance\|art\|vocational_ops), corpus_version, rollback_ref, in_lane[], out_of_lane[], data_class_max, risk_tier_max` | Extends the existing registry entry |
| `Task` | Use the existing `TaskRecord` in `scaffold/coordinator/task_store.py` | REUSE_EXACT, no new type |
| `LedgerSplit`, `RewardPolicy` | `schema_version, reserved: true` | No logic, no tables (Q6) |

---

## 5. Delta work items

Each item follows the Charter §12 deliverable (code, one smoke test, registry entry, `handsfree_level`) and the Plan v3 adapter contract. "Debian" is what the Focus 6 image needs.

| ID | What | Disposition | Focus slot | Touches | Acceptance (one runnable check) | Debian |
|---|---|---|---|---|---|---|
| **HV4-01** | Encryption at rest for HIVE `Store` and `harmonia.sqlite`; passphrase unlock; recovery code; key rotation | EXTEND | Focus 3 | `memory_store.py`, `harmonia/schema.py`, `pins.yaml` | File is unreadable with stock `sqlite3`; wrong passphrase fails closed; rotate re-opens; backup restores on a clean machine | Pinned SQLCipher package + AppArmor path |
| **HV4-02** | Bitemporal columns, tombstones, TTL janitor that also purges FTS5, `sqlite-vec`, WAL and Markdown copies | EXTEND | Focus 3 | `memory_store.py`, `lineage.py` | Expired row returns zero hits in SQL, FTS and vector search after janitor + checkpoint; migration test from the current schema | none |
| **HV4-03** | `memory.rollback(commit_id)` as a superseding commit | NEW | Focus 3 | `memory_store.py` | 100k-row store rolls back 1k changed rows in < 1 s on the workstation; purged and tombstoned rows stay gone; kill mid-rollback leaves the old or the new state, never a mix | none |
| **HV4-04** | Effect firewall: deterministic rules table, four verbs, runs before every tool effect | NEW | Focus 2 (rules) → Focus 5 (Cedar underneath) | new `harmonia/firewall.py`, `dispatch_gate.py` | Model text containing an instruction cannot produce `ALLOW` for a T2+ effect; `MODIFY` output is always a subset of the input; firewall has no model import | Same code |
| **HV4-05** | Rotation view over `biological_state` | EXTEND | Charter H4 (Focus 4) | `harmonia/membrane.py`, state engine | Mapping table below holds; ten batch Proposals in `DORMANT` deliver zero and one digest; a hive job started in `DORMANT` still runs | none |
| **HV4-06** | Maintenance scheduler on coprime cycle counts | EXTEND | Focus 5 | `maintenance.py`, `supervisor.py` | With a fake clock, each job fires on its interval and never inside a voice-priority window (M6); intervals are settings | systemd timer |
| **HV4-07** | `coach_archetype` + `corpus_version` + lane lists on registry entries | EXTEND | Focus 5 | `harmonia/registry.py` | Out-of-lane request is refused with a plain reason; rolling `corpus_version` back restores prior answers on a fixed prompt set | none |
| **HV4-08** | Guild role pack + rank label | EXTEND | Focus 2 | `coordinator/role_registry.py` | Six new `RoleId`s load from data with no character `if/else`; rank label changes only when `scaffolding_level` rows change; no numeric counter reaches the UI | none |
| **HV4-09** | Calm contract on the glyph renderer | EXTEND | Focus 2 | `scaffold/interface/genesis/` | With "Calm" on and no input for 5 s, zero frames are drawn; any Proposal redraws once | Same bundle |
| **HV4-10** | Laya threshold gate | EXTEND | Focus 5 | adapter + `rule_weight` | Laya down → every gated action escalates; score below threshold → escalate; Laya can never turn a `BLOCK` into `ALLOW` | Loopback only |
| **HV4-11** | Graceful Exit export + Offline Switch | NEW | Focus 3 | Coordinator, `harmonia/egress.py` | Export opens in stock `sqlite3` and a text editor on a machine with no HexGenieOS; with the switch on, all 14 Charter core loops pass and no remote route is attempted | none |
| **HV4-12** | Reserved `LedgerSplit` / `RewardPolicy` schema names | NEW (stub) | Focus 2 | `harmonia/contracts.py` | Schema validates; importing it pulls in no money logic | none |

**HV4-05 mapping**

| Rotation | `biological_state.mode` | Membrane delivers | Hive background work |
|---|---|---|---|
| `ACTIVE` | `deep_focus`, `light_work`, `transition` | Per interruption class and budget | Runs |
| `CONSOLIDATING` | `fatigued`, `wind_down` | `critical` only; rest batched | Runs; maintenance preferred |
| `DORMANT` | `rest`, `away` | `critical` only; rest to morning digest | Runs (Charter §2.1) |
| `OVERRIDE` | any, with `manual_lock = 1` | `critical` only (M5) | Runs |

**HV4-06 default schedule** (unit: completed focus cycles; all tunable)

| Every | Job |
|---|---|
| 2 | WAL checkpoint |
| 3 | TTL janitor |
| 5 | FTS and vector index tidy |
| 7 | Replay batch against holdouts |
| 11 | Integrity check + backup snapshot |
| 13 | Promotion review of candidate recipes |

**Order:** HV4-04, 08, 09, 12 can start now beside Focus 2. HV4-01 → 02 → 03 → 11 run in that order inside Focus 3. HV4-05 waits for the state engine. HV4-06, 07, 10 land in Focus 5.

---

## 6. Replacement orchestrator header

Use this in place of the source's Section 6 prompt. It adds the HV4 rules to the Charter §12 header instead of restating the architecture.

```text
You are building one HV4 item from HIVE-v4-Integration.md for HexGenieOS.

Read first: AGENTS.md, docs/genesis-1217/v2/OWNER_SETTINGS.md, the Charter section
your item names, and only the files in your item's "Touches" column.

Where: your own git worktree off hx/unified-v3. Never push, merge, deploy or sign.
Never touch MOM assets, MOM-Postiz, apps/alarm, the D:\ root repo, or b2/b3/b4.

Hard constraints:
- No new repo, store, registry or task type. Extend the path named in your item.
- Firewall, membrane, Stop, rollback and the Laya threshold table are plain
  deterministic code with no model import. Model text is data, never a command.
- Every human-facing output is a Proposal through the membrane. Every automated
  action writes a provenance row with a plain one-sentence reason.
- Personal state stays in the local encrypted SQLite + Markdown/JSON. Every request
  carries a data class; untagged is P0; P0 never leaves the machine.
- No streaks, counters, countdowns or loss framing. No Bucket B features.
- Builders never edit their own acceptance tests, scorers or holdouts.
- Zero paid spend. Heavy thinking goes only through the owner's subscription CLIs.
- Install nothing that is not in pins.yaml at its pinned hash. GPL/AGPL tools run
  as separate processes.

Routing: builder and reviewer are different model families.
  Design and security review: Claude or Antigravity/Gemini.
  Bulk code and tests: Grok or Nemotron; Codex where available.
  Private-data tests and offline checks: local models through LiteLLM :4000.

Budget: 90 minutes wall clock, 3 attempts, retry only when something changed.

Deliver: code, the one acceptance check from your item passing, the registry entry
with handsfree_level, and a receipt in the AGENTS.md format. Status words are
PASS, FAIL, BLOCKED, NOT_RUN. A mock run is NOT_RUN.
```

---

## 7. Parked

**Bucket B, unchanged from the source:** kiosk and vending hardware, hydration nodes, Home Hub hardware, POS, payouts and legal-aid transfers, royalties, DoDEA portals, ClassLink/FedRAMP, VR, custom model pretraining. OBS is already dropped by `D-OBS`.

**Moved to parked by this audit:**

- Survivor-safety and COPPA/family positioning (G13, G14, I2) until a written threat model exists.
- Any revenue or licence claim (G12) until Q5 is answered.
- Phone haptics, to the end batched phone phase (`D-PHONE`).
- `three.js` / WebGPU renderer swap (C4).
- "Scientific" and "first" wording in public copy (G19; Charter §11 item 9).
- The "Hinge Paradox" label: it names a real company; keep it out of product copy.

**Not parked, despite the source's Bucket B:** P2P family federation overlaps paired devices at launch (`D01–D11`) and the Hermes role. Paired personal devices stay in scope; multi-household federation stays parked.

---

## 8. What was and was not checked

- Checked by reading files: the source document, Plan v3, the Charter (sections 0, 2, 3.4, 4–8, 10–12), `OWNER_SETTINGS.md` rulings 1–5, `AGENTS.md`, `scaffold/harmonia/*`, `scaffold/coordinator/role_registry.py`, the `hive-ai/src/hive` module list, `D:\Repos\laya\LICENSE` (Apache-2.0).
- Checked by search only: absence of encryption, bitemporal columns and tombstones in `scaffold/` and `hive-ai/src`.
- Not checked: the v3 Build Prompt text given to the Gemini conductor, anything committed after `02dbc1c`, whether Laya's decision path is model-backed (inferred from its compose files), and SQLCipher's fit with DBOS and `sqlite-vec`. No code was run and no repo was changed.

