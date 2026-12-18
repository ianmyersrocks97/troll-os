# HexGenieOS + HIVE + Pantheon | Unified Build Plan v3

**Date:** 17 December 2026  
**Status:** Active unified execution plan (supersedes the unjoined split between `MASTER_BUILD_PLAN.md` and `HexGenieOS-Build-Plan-v2.md`)  
**Audience:** Build conductor, coding agents, different-family reviewers, and owner (Ian)

This document establishes one coherent engineering sequence joining HIVE's proven core runtime (`C:\hive-work\cmp`, `build/prototype`), the `HexGenieOS_Master_Experience.md` v2 web/presence stages (`Stages 0–6`), the Pantheon & Hephaestus Forge composition layer, and the standalone Linux OS track (`D-OS` / `D-OS-BASE`) around one shared architecture and one on-disk software integration factory.

> **Pin preservation rule:** Do not alter the five SHA-256-locked v2 owner inputs indexed in `owner-inputs-v2.sha256`. Amendments from 17 December 2026 live in `OWNER_SETTINGS.md` and this build plan (`HexGenieOS-Unified-Build-Plan-v3.md`).

---

## Document Precedence Order

When documents disagree, resolve in this strict top-down order:

| Priority | Document | Authority |
|---:|---|---|
| **1** | `docs/genesis-1217/v2/OWNER_SETTINGS.md` (+ `decisions/D12–D23`, `OWNER_2026-12-12.md`, `OWNER_2026-12-13_*.md`) | Binding owner rulings (`D-OBS`, `D-PHONE`, `D-THINK-CLI`, `D-OS`, `D-OS-BASE`, `D-PANTHEON-ROSTER`, `D-LOCAL-ROOTS-ALL`, `D-MULTI-AGENT-SPLIT`, `D-GPU-FREE`, `Q-H`, `R1–R7`, hard limits). |
| **2** | `docs/genesis-1217/v2/HexGenieOS-Unified-Build-Plan-v3.md` *(this file)* | Joined architecture, contradiction resolutions, anti-ceremony rules, integration factory, and Focus 0–6 build sequence. |
| **2.5** | `docs/genesis-1217/v2/HexGenieOS_Interface_Charter.md` *(binding per `D-CHARTER`)* | Harmonia principles `1A–5B`, Membrane rules `M1–M7`, Step H1 Spine, Proposal gate, provenance log, immediate overrides, P0/P1/P2 egress gate, H0–H3 audit loops, and §10 amendments. |
| **3** | `docs/genesis-1217/v2/HexGenieOS_Master_Experience.md` | Target product outcomes: 40 ranked abilities, 100 interactions, Genie Presence, four-mode task model (`Do it / Show me / Teach me / Make this reusable`). |
| **4** | `docs/interface-20261216/HexGenieOS_Pantheon_and_Hephaestus_Forge.md` & `HexGenieOS_Unified_Experience.md` | Forge composition hierarchy, 6 launch Pantheon roles (extensible), 7 zoom depths, 5 pause states, C1–C8 contracts (amended by `D-PANTHEON-ROSTER` and `D-OBS`). |
| **4.5** | `docs/genesis-1217/v2/HIVE-v4-Integration.md` *(active delta overlay)* | `HV4-01…12` delta items: encryption at rest (`SQLCipher` + AEAD blobs), bitemporal memory + TTL/tombstone purge, `<1 s` rollback, deterministic Firewall, Guild role pack, Calm contract, Laya threshold gate, Graceful Exit, Offline Switch, and Bucket B parking. |
| **5** | `docs/genesis-1217/HexGenieOS-Interface-Spec.md` | Glyph Word Engine baseline constants, cell/size caps, accessibility rules (amended by `R1–R7`, `Q-H`, and `D-PANTHEON-ROSTER`). |
| **6** | `docs/genesis-1217/v2/HexGenieOS-Source-Manifest.md` & `docs/ACQUISITIONS.md` | Reuse-first lookup rules, pinned dependencies, and license boundaries (expanded to all local PC software roots by `D-LOCAL-ROOTS-ALL`). |
| **7** | `MASTER_BUILD_PLAN.md` & `docs/genesis-1217/v2/HexGenieOS-Build-Plan-v2.md` | Historical reference details, A2 journey definition, and stage/gate checklists where not superseded by this plan. |

---

## 1. Consolidated Owner Decisions & Permanent Non-Negotiables

### 1.1 Active Owner Rulings Summary

| Era & IDs | Ruling / Policy | Operational Effect |
|---|---|---|
| **Dec 11 (`D01–D11`)** | Combined public launch (OS + desktop preview + reworked MOM website); simple HIVE setup; Make/Plan/Research/Do neutral workspace; local AI workstation default + user-opt-in cloud; desktop preview supports contained + host-integrated modes; paired personal devices at launch; Game Pass/Dreaming & untrusted community compute strictly post-core. | Preserves full product scope in `vision.md` while keeping launch execution focused on local-first, single-user + paired-device value. |
| **Dec 12–13 (`D12–D23`, CLI repin, full access)** | `D12` adopt-first; `D13` third-party GPL external processes only, nothing AGPL in OS image, counsel signs license list before release; `D14` Android is paired client/controller at launch; `D15` VRM + Inochi2D avatars; `D16` **$0 paid spend across all Class B API lanes** (no API keys unless Ian adds one); `D17` no `.wslconfig` edits / `wsl --shutdown` (protects MOM-Postiz), private GH packages only, no physical drive partitioning; `D18` nightly worktrees; `D19` Tub Flight `b2/b3/b4` archived stalled; `D20` `D:\` root `.git` strictly read-only; `D22` dedicated WSL distro `D:\WSL\hexgenie` (never touch MOM-Postiz); `D23` `C:` small hot-set models ≤ 20 GB / ≥ 50 GB free floor. | Protects workstation stability, MOM-Postiz, `D:\` root repo, and zero-spend guarantee while allowing autonomous worktree execution. |
| **Dec 16 (`R1–R7`)** | `R1` Chrome/orb/characters stay glyphs while user media shows as pixels inside glyph frames; `R2` no unapproved runtime internet calls (authenticated paired LAN allowed); `R3` web client first; `R4` Master stages over Phase 1 foundation; `R5` mock coordinator until HIVE UI wiring lands; `R6` Deskflow deferred (1 PC); `R7` use owner's 6 `coach-app` touch-physics modules. | Governs web/presence client design until bridged into HIVE in Focus 2. |
| **Dec 17 #1 (`OWNER_SETTINGS.md`)** | Installs approved (pinned version + hash + license + removal); inter-stage owner stops lifted (different-family commit review still mandatory); local GPU models may be unloaded during work and LM Studio state restored afterward. | Removes administrative friction between coding focuses while preserving supply-chain and independent review gates. |
| **Dec 17 #2 (`D-OBS`, `D-PHONE`, `D-THINK`, `D-OS`, `Q-H`)** | `D-OBS`: **OBS coexistence dropped**; remove OBS frame-drop and OBS-VRAM gates. `D-PHONE`: owner visually tested phone functionality; **hold all phone and APK checks for last**. `D-THINK`: heavy reasoning may be outsourced. `D-OS`: standalone Linux OS track continues. `Q-H`: approved bundling owner's own AGPL-headered `coach-app` files (`portal-board-jelly.mjs`, `character-phone-sensor.mjs`) into client; confirmed 6 materials (`Jelly=jelly, Pond=water, Paper=paper, Quilt=cloth, Wood=fire, Ice=crystal`); old Dec 21 Codex thread cancelled. | Eliminates artificial OBS VRAM throttling, unlocks bundling of owner's 6 physics boards, and batches mobile/APK tests until end-of-build. |
| **Dec 17 #3 (`D-OS-BASE`, `D-THINK-CLI`, `D-PANTHEON-ROSTER`, `D-LOCAL-ROOTS-ALL`)** | 1. **`D-OS-BASE` (Yes):** Standardize on **Debian 13** first as standalone Linux OS base; park **Fedora `bootc`** until Debian 13 boots with live GUI + HIVE.<br>2. **`D-THINK-CLI` (Option B):** Keep `$0` paid spend (`D16`); outsource heavy thinking through existing **$0-marginal-spend Class A subscription CLIs** (Claude Code, Codex CLI, Antigravity/Gemini) and authorized free-tier harnesses (amended by `D-MULTI-AGENT-SPLIT` below) alongside local models.<br>3. **`D-PANTHEON-ROSTER` (Extensible 6 roles):** Lock 6 Forge roles (`Hephaestus/craft, Poseidon/image, Daedalus/model3d, Athena/plan, Hermes/device, Apollo/sound`) for launch over an extensible declarative `RoleId` registry so more characters/trees can be added later.<br>4. **`D-LOCAL-ROOTS-ALL` (Authorize any and all):** Authorize reading, auditing, and wiring adapters across all local software roots on PC while keeping third-party GPL/AGPL tools strictly out-of-process. | Closes the four structural blockers identified in the 2026-12-17 full-system audit and authorizes full reuse of the PC's 160-directory software inventory. |
| **Dec 17 #4 (`D-MULTI-AGENT-SPLIT`, `D-GPU-FREE`)** | 1. **`D-MULTI-AGENT-SPLIT`:** Explicitly authorizes task splitting across **Claude**, **Grok** (`cursor/grok-4.7`), and **Nemotron** (`opencode` free tier) alongside Antigravity/Gemini (with Codex CLI already covered under `D-THINK-CLI`), keeping `$0` paid spend and different-family verification.<br>2. **`D-GPU-FREE`:** Any local model (LM Studio, Ollama, `llama-swap`) may either be used or unloaded from GPU for VRAM headroom; restore LM Studio state afterward. | Expands `$0` parallel multi-agent execution and formalizes GPU VRAM eviction/restore during build and media workloads. |

### 1.2 Spec Contradictions Closed by This Plan

| Spec Tension Found in Audit | Previous Conflict | Binding Resolution in Unified Build Plan v3 |
|---|---|---|
| **Two unjoined build plans & two UI shells** | `MASTER_BUILD_PLAN.md` (`P0–P8`, `WO-01–36`, `HexGenie.html`) vs. `Build-Plan-v2.md` (`Stages 0–6`, `genesis/HexGenieOS.html`). | **Single Focus 0–6 spine** merging `genesis/` UI (Stage 1A/1B) + `pantheon-gates` Forge/SQLite projection (`forge_desk.py`, `grid05a/forge.mjs`) over one HIVE Coordinator, targeting Windows + **Debian 13** together (`Section 6`). |
| **Three Pantheon rosters & two menu layouts** | `S09` (*Zeus/Hera/Hades/Hercules*) vs. `Interface-Spec` (`PAN-04` *Zeus/Kronos/Hades/Hermes/Hephaestus* + 4 budding lobes) vs. `Pantheon_and_Forge` (6 Forge roles + 6-way wheel). | **`D-PANTHEON-ROSTER`:** Canonical 6 launch roles (`craft, image, model3d, plan, device, sound`) in an extensible declarative `RoleId` registry (future gods/trees addable without breaking IDs/history). Radial wheel hosts the 6 Forge workspaces (`Map, Forge, Skills, Resources, Work orders, Controls`), with Settings/Messages/Phone/Clock accessible as pinned utility views/lobes so neither workflow is lost. |
| **`D-THINK` vs. `D16` ($0) & `R2` (no runtime internet)** | Outsourced thinking allowed on Dec 17, but paid API keys and unapproved internet calls prohibited. | **`D-THINK-CLI`:** Local models + deterministic tools stay 100% offline default; when heavy outsourced reasoning is invoked, it routes solely through explicit user-visible **$0-marginal-spend Class A subscription CLIs and authorized free-tier harnesses** (`claude`, `codex`, Antigravity/Gemini, plus `Grok`/Cursor and `Nemotron`/OpenCode free tier per `D-MULTI-AGENT-SPLIT`) with `$0` paid Class B API spend. |
| **Single HIVE truth (`A4`) vs. `R5` Mock Coordinator (`M06`)** | Browser IndexedDB `task-store.mjs` diverged from HIVE SQLite `Store`. | **`R5` expires in Focus 2:** Replace browser-only mock with a thin local Unix-socket / `127.0.0.1` token-authenticated **HIVE Coordinator** backed by canonical HIVE SQLite `Store` + DBOS Transact. |
| **Stale constraints & toolchain churn** | Obsolete OBS VRAM caps, 2,000/4,000-token caps smaller than the glyph shader (~5,000 tokens), and 4 OS toolchains (`NixOS` → `mkosi` → `bootc` → dual `Fedora/Debian`). | **Drop OBS gates (`D-OBS`)**; reserve strict `≤2,048/768` token caps only for small-context HIVE local model probes while allowing task-scoped `code-review-graph`/`graphify` context packets for Class A coding CLIs; standardize on **Debian 13 (`D-OS-BASE`)**. |

### 1.3 Permanent Non-Negotiables (Still Strictly Enforced)
- **Zero paid spend / zero paid API keys** (`D16`, `OWNER_SETTINGS.md`).
- **No pushing existing repos, no live deployments, no altering `mominc.online/HexGenieOS/`, no release signing, and no agent legal sign-off** (`OWNER_2026-12-12.md`, `D13`).
- **Protected assets untouched:** MOM Inc. products, **MOM-Postiz** WSL distro (`D22`), `apps/alarm/` + tests, `D:\` drive-root `.git` (`D20`), Tub Flight `b2/b3/b4` archives (`D19`), and historical workout scores.
- **Independent verification & safety:** Different-family model review gates every commit; untrusted content is always data and never grants permissions; voice may always stop/pause immediately but never authorizes privileged grants or destructive writes; never infer emotion, mood, or identity from faces; third-party GPL/AGPL binaries run strictly as external processes (`D13`).

---

## 2. Verified Baseline Audit Snapshot (2026-12-17)

### 2.1 Repository & Branch Split-Brain

| Repository / Worktree | Branch @ HEAD | Scale / State | Audit Finding |
|---|---|---|---|
| `D:\Repos\hive-ai` *(host editable `hive-local`)* | `build/working-prototype` @ `cc50630` | 75 `src/` `.py` (17,191 LOC), 1,114 pytest @ C6 | **Obsolete Nov 25 snapshot** — **160 commits behind `build/prototype`**. |
| `C:\hive-work\cmp` | `build/prototype` @ `db59862` | **164 `src/` `.py` (63,520 LOC), 3,188 tests, 115+ CLI cmds** | **True HIVE superset** (contains 100% of `compounding`, `p-a`..`p-e`, `coop-c3`, `p3-image`, `c5d-s2` + 43 commits). Proved M0–M2, C1–C6, G2 autonomous GitHub→Docker acquisition, G3 3-cap DAG composition, hosted/local `model_choice.py`, `c5d` `supervisor.py`/`maintenance.py`, `harness_proxy.py`, 13 `pantheon_*.py` modules. |
| `D:\Plans\hexGenieOS` | `plan/owner-20261212` @ `bf4461a` | 7 commits (18 dirty items) | Frozen planning root (591 commits behind `genesis-1217`). |
| `D:\hive-work\approved-20261216` | `hx/approved-20261216` @ `54b9cf1` | 545 commits | Exact merge-base where Track A and Track B split. |
| `D:\hive-work\genesis-1217` *(Track A)* | `hx/genesis-1217` @ `583a9f4` | 598 commits (**+53** vs `54b9cf1`) + **37 dirty items** | **0 commits** to `scaffold/{runner,durable,workspace,gateway,transport}`. 71.7% commits in Debian/Fedora probes & C# logit-trie G1 verifiers; 18.9% in standalone Canvas 2D glyph/orb/photo web UI (`Stage 1A` committed + `Stage 1B` uncommitted). |
| `D:\hive-work\pantheon-gates` *(Track B)* | `hive/pantheon-gates` @ `99573b4` | 656 commits (**+111** vs `54b9cf1`) | **647 files diverged (+114,463 / -19,505 LOC)** vs `genesis-1217`. Holds the only HIVE-SQLite Tkinter Forge desktop (`forge_desk.py`, `poseidon.py`, `meeting_prep.py`), City/Text SQLite views (`grid05a/forge.mjs`), locked Blender/FFmpeg fixtures (`scaffold/creative/`), Fedora Podman+`llama-server` probe, Android relay APK, and synthetic learning/memory fixtures. |

### 2.2 Integration Coverage & Reality-vs-Ceremony Metrics

| Metric | Integrated / Real | Baseline Total | Coverage | Source |
|---|---|---:|---:|---|
| `build/prototype` `src/hive/` modules wired | 14 (`genesis`) / 15 (`pantheon`) | 164 `.py` modules | **~9.1%** | 88.4% (145/164) stranded; `pantheon_runtime.py` hard-blocks `hive.goal`, models, external tools |
| Master Experience `Ranks 1–40` | 0 connected/demonstrated | 40 abilities | **0.0%** | `docs/genesis-1217/stage0/CAPABILITY_LEDGER.md` (`40/40 proposed`) |
| `HIVE_catalog_620_flagged_v2.csv` | ~14–18 spine/fixture rows | 620 rows (48 families) | **~2.3%–2.9%** | `catalog/HIVE_catalog_620_flagged_v2.csv` |
| `docs/ACQUISITIONS.md` domain engines | 0 general (2 locked synthetic) | 14 domain rows | **0.0%** | `pantheon-gates/scaffold/creative/adapters.py` (`9/18` spine rows wired) |
| Pantheon intake (`49`) & `hive-ai` upstream (`9`) | 0 admitted / 0 imported | 58 candidates | **0.0%** | `ops/pantheon_intake/candidates.json`, `integrations/sources.lock.json` |
| Local PC directories (`160` top-level dirs) | 0 third-party OSS wired (2 `coach-app` JS files; 2/8+ LLMs) | 160 directories | **0.0% OSS** | Stage 0 `SEARCH_ROOTS` excluded `D:\External Tools\*`, `D:\Skill Sources\*`, `D:\Plans\HexGenesisOS` |
| Governance / Ceremony share of repository | 376,663 lines (`genesis`) / 371,873 (`pantheon`) | 539,732 / 436,979 lines | **69.8% / 85.1%** | 74.5% of pre-Dec 16 commits (`56%–58%` overall) touched ledgers, receipts, docs, or pinning tools |

**Working Today vs. Fixture-Locked:**
- **Real Working Software (6 assets):** (1) Offline Canvas 2D glyph/orb UI + Stage 1A (`genesis-1217`, 348/348 Chrome tests), (2) uncommitted Stage 1B in-browser photo resize/crop/ZIP (`genesis-1217`), (3) Windows Tkinter Pillow batch resize desktop backed by HIVE SQLite (`pantheon-gates` `Pantheon.cmd`), (4) DBOS 3.7.0 crash-recovery plumbing for receipt effects, (5) headless diagnostic Debian 13 diskless KVM boot (`boot13`), (6) isolated gateway launchers (native LiteLLM `:4000` + `llama-swap` `:8080`, Fedora Podman probe, C# AppContainer worker).
- **Fixture-Locked / Non-General Modules to Replace or Generalize:**
  - `ops/g1_worker_completion.cs` (closed 9-or-27-branch logit-trie classifier — cannot generate free text; **G1 BLOCKED**),
  - `genie_notes.py` & `meeting_prep.py` (`model_calls: 0`, hardcoded to `PAIRS = ("harbor", "orchard", "atlas")`; **G2 BLOCKED**),
  - `pantheon_learning.py` (3.8 ms replay over 2 string functions and 30 synthetic tuples; `promoted=False`),
  - `pantheon_memory.py` (synthetic swatches with `require(claim in FIXTURES.values())`),
  - `PANTHEON_DEERFLOW.md` (static review only, zero execution),
  - `scaffold/creative/adapters.py` (hardcoded to 2 pinned files `deadline.blend` and `notes.mp4`),
  - `forge_desk.py:request_tile()` (2-line regex "Ask Hephaestus"),
  - `scaffold/durable/freefall.py` & `scaffold/android/` (single synthetic receipt / fake `GenieFixture`),
  - `boot13` (no disk installer, GUI, compositor, persistence, or LLM) & Fedora `bootc` (metadata checks only, blocked by disk deficit).

---

## 3. Optimal Unified Target Architecture & Anti-Ceremony Process Reset

### 3.1 The 5-Layer Unified Target Architecture

```
+-----------------------------------------------------------------------------------+
| Layer 5: Delivery Surfaces (Windows Desktop + Standalone Debian 13 Sway/Desktop)  |
|   - One Genesis Glyph/Orb UI + Forge/SQLite Live Views + All 6 Owner Physics      |
|   - Butler / Genie / Pantheon (Extensible 6-Role Launch Roster)                   |
|   - Phone/APK checks held for last (D-PHONE); Web client first (R3)               |
+-----------------------------------------+-----------------------------------------+
                                          | Unix Socket / Authenticated 127.0.0.1
+-----------------------------------------v-----------------------------------------+
| Layer 4: Thin HIVE Coordinator + One Shared Task Record (replaces R5 mock)        |
|   - "Do it" / "Show me" / "Teach me" / "Make this reusable" over canonical Store  |
|   - DBOS Transact durable workflows (recipes-as-data) + Ed25519 witness receipts  |
+-----------------------------------------+-----------------------------------------+
                                          |
+-----------------------------------------v-----------------------------------------+
| Layer 3: HIVE Core (`build/prototype`) + Real Sandbox & Adapter Factory           |
|   - goal_runner (G3 DAG) · capability_registry (C4 Ed25519) · acquire (G2) · c5d  |
|   - Real isolation: ToolHive 0.79.1 + srt 0.0.83 + Cedar + FastMCP + SKILL.md     |
|   - On-Disk Engines: voicebox, anydoc, coach-app, FFmpeg, Blender, Tesseract, etc.|
+-----------------------------------------+-----------------------------------------+
                                          |
+-----------------------------------------v-----------------------------------------+
| Layer 2: Hybrid Zero-Paid-Spend Compute & Routing (`D-THINK-CLI` + `D16`)         |
|   - Local Default: LiteLLM (:4000) + llama-swap (:8080) + Ollama                  |
|     [Goal: Qwen4-35B-A3B (`D-LOCAL-MODEL-QWEN4`, `D:\Models\qwen4`);                |
|      Active: gpt-oss-20b, Nanbeige4.3-3B, Qwen3.8-27B+mmproj, nomic-embed, Edge0]  |
|   - Outsourced Heavy Reasoning ($0 Paid): Class A CLIs + Free-Tier Harnesses     |
|     (Claude / Codex / Antigravity / Grok / Nemotron) via model_choice + UsageLedger|
|   - UI, touch physics, playback & verified replay work with ALL LLMs unloaded     |
+-----------------------------------------+-----------------------------------------+
                                          |
+-----------------------------------------v-----------------------------------------+
| Layer 1: Canonical State & Governed Memory                                        |
|   - HIVE SQLite WAL Store + FTS5 + sqlite-vec (nomic-embed-text-v1.5) + Lineage   |
|   - Scoped permissions before retrieval; zero competing authorities               |
+-----------------------------------------------------------------------------------+
```

### 3.2 Key Architectural Rules Locking Owner Decisions

1. **Debian 13 Single OS Target (`D-OS-BASE`):** All standalone Linux OS engineering targets **Debian 13** (`live-build` + persistent state disk + Sway wlroots compositor + RAUC + GRUB signed A/B rollback). **Fedora `bootc` is explicitly parked** until Debian 13 boots with the live GUI and working HIVE runtime.
2. **Zero-Spend Hybrid Thinking (`D-THINK-CLI` + `D16`):**
   - **Local tier (default, offline):** Deterministic tools & verified HIVE recipes run at 0 model calls; small/medium local inference (`Nanbeige4.3-3B`, `gpt-oss-20b`, `Qwen3.8-27B` + `mmproj` VLM, `nomic-embed-text-v1.5`, Ollama `qwen3:30b-a3b`/`1.7b`, plus MoE SSD offload candidates `Edge0`/`colibri-p02b`/`Strata`) serves private local reasoning and vision via unified LiteLLM + `llama-swap`.
   - **Outsourced heavy reasoning (`$0` Class A CLIs + free-tier harnesses):** When a task exceeds local capability or needs complex multi-file synthesis/planning, HIVE's `model_choice.py` + `DispatchGate` routes an explicitly flagged, user-visible step through a **$0-marginal-spend Class A subscription CLI or authorized free-tier harness adapter** (Claude Code, Codex CLI, Antigravity/Gemini, plus `Grok`/Cursor and `Nemotron`/OpenCode free tier per `D-MULTI-AGENT-SPLIT`, extending `harness_proxy.py`/`run_workorder.py`), preserving credential exclusion for untrusted data and logging elapsed/token telemetry in `UsageLedger`. Zero Class B paid API keys or paid spend.
   - **Model-unloaded guarantee:** Touch physics, orb animation, audio/media playback, and previously verified HIVE recipes operate normally with all LLMs unloaded.
3. **Extensible Pantheon Roster (`D-PANTHEON-ROSTER`):**
   - Launch uses the 6 Forge roles mapped to stable internal `RoleId`s:
     - `craft` → **Hephaestus** (App composition, adapters, packaging, repair)
     - `image` → **Poseidon** (Photo ops, masks, color, restoration, generation, export)
     - `model3d` → **Daedalus** (3D modeling, rigging, simulation, rendering)
     - `plan` → **Athena** (Dependencies, testing, verification, regression checks)
     - `device` → **Hermes** (Cross-device handoff, sync, notifications, display routing)
     - `sound` → **Apollo** (STT, TTS, music loops, mixing, alignment)
   - Implemented via a **declarative `RoleRegistry` schema** (ID, display name, skill tree ID, theme skin, default presenter pose, allowed scopes—zero hardcoded character `if/else` branches) so new Pantheon gods, custom characters, and skill trees can be added cleanly in future releases without breaking existing task records, permissions, or UI layouts.
4. **Anti-Ceremony Engineering Rules (Effective Immediately):**
   - **No more fixture-locked stubs:** Ban any new adapter containing hardcoded dataset allowlists (`require(claim in FIXTURES.values())`), closed logit-trie classifiers (`count == 9 || count == 27`), or hardcoded single-file hashes (`deadline.blend`). Fixtures may be *tests* for a capability, never a *wall* blocking user inputs.
   - **Progress measured by Ledger Promotions:** Every focus must move specific capabilities in `CAPABILITY_LEDGER.md` from `proposed` → `connected` → `demonstrated` → `repeatably verified` on **unseen non-fixture inputs**, plus keep security invariants intact.
   - **Preserve safety without blocking utility:** Replace fragile hand-written fixture guards with real OS/container isolation (`ToolHive` + `srt` + Docker/AppContainer + `Cedar`).
   - **Lean Context Scoping:** Use on-disk `code-review-graph` / `graphify` to assemble minimal relevant diffs for Class A CLIs rather than imposing arbitrary 2,000-token caps that choke legitimate shader/runtime edits.

---

## 4. Authorized Local Software Integration Factory (`D-LOCAL-ROOTS-ALL`)

### 4.1 Expanded Authorized `SEARCH_ROOTS`
Per `D-LOCAL-ROOTS-ALL`, Stage 0's restricted `SEARCH_ROOTS` is permanently expanded to include all local software roots on this machine:
- **Plans & HIVE Core:** `D:\Plans\hexGenieOS`, `D:\Plans\HexGenesisOS`, `D:\hive-work`, `C:\hive-work\cmp`, `D:\Repos\hive-ai`
- **Owner Projects:** `D:\Repos\coach-app`, `D:\Repos\mominc-mbs.github.io`, `D:\MBS Pages`, `D:\Repos\little-boyfriend-live`, `D:\Repos\mom-alarm-2048`, `D:\Repos\ghost-trail`, `C:\AR-Party-Horror`, `C:\Repos\hexgenie-city`, `C:\lbf-work\lb016`, `D:\Bestiary-Studio`, `D:\crt-engine`, `D:\MOM Rig\*`
- **Local Models & Inference Runtimes:** `D:\LMStudio\models`, `D:\Ollama\models`, `D:\models`, `C:\hexGenieOS\models`
- **External Tools, Agent Harnesses & Skills:** `D:\External Tools\*` (45 directories), `D:\Repos\*` (52 directories), `D:\reference-repos\*` (13 directories), `D:\Skill Sources\*` (6 skill packs), `C:\Users\ianmy\Downloads\Studio-Toolbox-2026-11-14`
- **Gated Business Services:** `D:\postiz` (local HTTP API/read integration on `:4007` only behind explicit approval gate — **never** alter, stop, restart, or install inside the `MOM-Postiz` WSL distro), `D:\Repos\bigcapital-local`

### 4.2 Tier 1 Integration Matrix — Already On Disk (Zero Download)

| Priority | On-Disk Software & Exact Path | License & Boundary | Target Slots / Ranks | Integration Method |
|---:|---|---|---|---|
| **1** | **HIVE `build/prototype` Core** (`C:\hive-work\cmp` / `D:\Repos\hive-ai` once fast-forwarded) | Internal (MIT/owner) | Rank 6, G2/G3, C4, c5d | Unify repo to `build/prototype`; import `goal_runner`, `capability_registry`, `acquire`, `supervisor`, `maintenance`, `model_choice` behind thin Coordinator. |
| **2** | **`voicebox`** (`D:\External Tools\voicebox`) + host **`faster-whisper` 1.2.1** | Check repo `LICENSE` before bundling; run via local HTTP/MCP | Rank 2, 33 · Slots M10, M11, M12 | Wire `faster-whisper` (STT) + `voicebox` (TTS/cloning via its built-in `.mcp.json`/server) behind `<150 ms` barge-in controller. |
| **3** | **Local Weights (`D:\LMStudio\models\`, `D:\Ollama\models\`)** | Verify model card terms per weight file | Slots M36, M49 · Ranks 5, 17, 25, 27 | Register **`Qwen3.8-27B-Q4_K_M` + `mmproj-BF16`** (local VLM!) and **`nomic-embed-text-v1.5`** (embeddings) + `qwen3:30b-a3b`/`1.7b` in `llama-swap.yaml` / `pins.yaml`. |
| **4** | **`anydoc`** (`D:\External Tools\anydoc`) | Rust binary; check license file; CLI subprocess | Rank 23 · Slot M47 · 33 `F16` rows | Wrap Rust CLI as typed `doc.to_markdown` HIVE capability (Word/PPT/Excel/ODF/RTF/EPUB/CSV/PDF). |
| **5** | **`coach-app` remaining modules** (`D:\Repos\coach-app` — `w/r118-recovered` / `fix/storage-first-ar-20261205`) | Owner AGPL (`Q-H` bundling approved) | Ranks 3, 11, 12, 14, 15 · Slots M03, M04, M19, M20, M23, M42 | Wire remaining 5 touch-physics boards (`Pond`, `Paper`, `Quilt`, `Wood`, `Ice`) into `genesis/touch-skin.mjs`; wrap `PoseLandmarker`/`HandLandmarker`/`one-euro.mjs` for Stages 3 & 5. |
| **6** | **`code-review-graph`** (`D:\External Tools\code-review-graph`) + **`graphify`** (`D:\External Tools\graphify`) | Check license; Python/CLI tool | Ranks 25, 29, 30 · Slot M44 | Use as context-scoping indexer for HIVE coding work orders & Class A CLI packets. |
| **7** | **`laya`** (`D:\Repos\laya`) + **`OmniRoute`** (`D:\External Tools\OmniRoute`) | Check licenses; adapter-wrapped | Model routing, compression, MCP | Evaluate `OmniRoute` MCP/compression vs LiteLLM; bridge `laya` System-1 calibrated fast router behind `DispatchGate`. |
| **8** | **`Edge0`** (`D:\Repos\Edge0`) / **`colibri-p02b`** (`D:\External Tools\colibri-p02b`) / **`Strata`** (`D:\External Tools\Strata`) | External inference engines | `S10` SSD MoE offload (16 GB 5070 Ti) | Benchmark 35B+ MoE offload (`Qwen4-35B-A3B` / `qwen3:30b-a3b`) as secondary `llama-swap` route. |
| **9** | **`D:\Skill Sources\anthropic`** + **`agent-candidates`** (`D:\External Tools\agent-candidates`, 50 personas) + **`agency-agents`** | Apache-2.0 / Markdown specs | `HIVE-425` `SKILL.md` backbone | Convert concise Anthropic `SKILL.md` packs + `hive.capability.yaml` sidecars into HIVE skill registry (staying within clean envelope limits). |
| **10** | **`deer-flow`** (`D:\Repos\deer-flow`) + **`sovereign-agent-mesh`** (`D:\External Tools\sovereign-agent-mesh`) + **`Mellow`** (`D:\Repos\Mellow`) + **`artifact-server`** (`D:\External Tools\artifact-server`) | `deer-flow` = MIT; `sovereign-agent-mesh` = Apache-2.0; `artifact-server` = MIT OR Apache-2.0; **`Mellow` = AGPL-3.0-only (external-process-only; never embed/bundle or place in OS image)** | Subagents, private mesh (`D10`), optional external companion (`M25/M26`), artifact UI | Reuse `deer-flow` batch/handoff adapter; `sovereign-agent-mesh` for paired PC↔device mesh; `artifact-server` for Forge preview/export; `Mellow` runs strictly as an optional separate external process only (build any native Tauri 2 desktop shell clean-room under permissive licensing, never derived from AGPL `Mellow`). |
| **11** | **`showtime`** (`D:\External Tools\showtime`) + **`OpenMontage`** (`D:\External Tools\OpenMontage`) + **`ComfyUI`** (`D:\External Tools\ComfyUI`) + **`Wan2GP` / `TRELLIS2` / `TripoSR` / `SimFoundry`** | `showtime` = MIT; `ComfyUI` = **GPL-3.0** & `OpenMontage` = **AGPL-3.0** (**external processes only; excluded from OS image**); check remaining repo `LICENSE` files | Ranks 34–37 · Slots M55, M57, M60 · 50+ catalog rows | Wire offline video/motion graphics (`showtime` in-core; `OpenMontage` as external process) and demand-loaded local image/3D service (`ComfyUI` `:8188` on GPU lease). |
| **12** | **Host-Installed Apps & Self-Hosted Business Tools** (`FFmpeg` 9.0, `Blender` 4.5, `Tesseract` 5.4, `pandas` 3.0.5, `opencv`, `librosa`, `rembg`, `Pillow`, `bigcapital-local`, gated `postiz`) | GPL/AGPL tools strictly external CLI/HTTP processes (`D13`) | ~80–100 catalog rows (`F06/F07/F08/F15/F17`, `HIVE-488`) | Generalize `pantheon-gates`'s locked Blender/FFmpeg adapters to accept real user inputs under isolated workdirs; wrap `Tesseract`, `pandas`, `rembg`, `librosa`, `bigcapital-local`, and approval-gated `postiz` HTTP client. |

### 4.3 Tier 2 Integration Matrix — High-Leverage Sourcebook OSS to Pin & Install
*(All installs approved per 17 Dec `OWNER_SETTINGS.md`, provided version + SHA-256 + license file + disk size + removal step are recorded.)*

| Tool / Library | Target Version / Pin | License | Closes What |
|---|---|---|---|
| **ToolHive + Anthropic `srt` + `Cedar`** | `0.79.1` / `0.0.83` (already in `pins.yaml`) + Cedar | Apache-2.0 | Real MCP/CLI tool sandboxing & policy enforcement (`HIVE-541/542`), retiring ad-hoc fixture guards. |
| **`sqlite-vec` + `ripgrep` + `DuckDB` + `qpdf`** | Pin exact releases (`rg 16.0.0`, `DuckDB 2.0.1`, etc.) | MIT / Apache-2.0 | Fast semantic RAG in SQLite Store (`M49`), instant repo/file search (`M46`), local analytics (`M50`), deterministic PDF ops. |
| **`FastMCP` (`mcp` Python SDK)** | Pinned PyPI release | MIT / Apache-2.0 | Standardized typed tool/capability boundary across HIVE, `voicebox`, Forge, and Class A CLIs. |
| **`Optuna` + `pyribs` + `DSPy` (+ `Kiln` / `Soup` on disk)** | Pinned PyPI / local repos | MIT | Real candidate search & prompt/recipe optimization (`HIVE-569`, Rank 6), replacing 2-function synthetic replay. |
| **`build123d` + `manifold3d` + `trimesh`** | Pinned PyPI | Apache-2.0 / MIT | Agent-native headless B-rep/mesh CAD (`W12`, complementary to Blender without GPL-3.0 constraints). |
| **`Google ARTEMIS` / `Maestro` / `scrcpy`** *(held for final batched Android phase)* | Pinned release | Apache-2.0 | Automated Pixel 10 / APK testing (`W22`) during the batched mobile phase at end-of-build. |

### 4.4 Mandatory Adapter Contract (Every New Capability Must Pass)
No software integration counts as `connected` or `demonstrated` unless it implements a thin adapter satisfying all 7 rules:
1. **Pinned Identity & License Record:** Exact commit/version/SHA-256 recorded; GPL/AGPL runs strictly as a separate OS process or localhost port.
2. **Typed Contract (`hive.capability.yaml` + `SKILL.md`):** Explicit inputs, outputs, controls, pause boundary (`between_items` or `pauseAck`), resource profile (`CPU / GPU / Network`), and `Authority` scopes.
3. **Zero Fixture Allowlists:** Reject malformed/unsafe paths via sandbox & schema checks, **not** hardcoded `FIXTURES` allowlists.
4. **Canonical Store & DBOS Tracking:** Every invocation writes a `TaskRecord` + event trace + SHA-256 artifact hashes into HIVE's Store.
5. **Unseen Real-Input Proof:** Demonstrated on at least 2 real non-fixture user inputs (never synthetic-only).
6. **Reversible State & Revocation:** Originals preserved untouched; outputs written to working copy; permission revocation blocks subsequent runs immediately.
7. **Ledger Update:** Update `CAPABILITY_LEDGER.md` evidence level truthfully (`proposed` → `connected` → `demonstrated` → `repeatably verified`).

---

## 5. Ordered Execution Roadmap (Focus 0 → Focus 6)

### Focus 0 — Repo Consolidation, Branch Merge & 500→40 Ledger Completion
- **Goal:** Eliminate the 3-way split-brain and finish Stage 0 inventory accurately under `D-LOCAL-ROOTS-ALL`.
- **Concrete Work:**
  1. Preserve any unique logs from `D:\Repos\hive-ai` (`cc50630`) if needed, then fast-forward/switch `D:\Repos\hive-ai` to **`build/prototype` (`db59862`)** and install it as the single canonical `hive` package (retiring the broken hardcoded `C:\hive-work\cmp` path dependency and prunable `C:\hive-work\*` worktrees).
  2. Have a different-family reviewer audit uncommitted Stage 1B in `D:\hive-work\genesis-1217` (`photo-*.mjs`, `task-*.mjs`), rebuild `HexGenieOS.html` cleanly (fixing checkout-path reproducibility in `build.mjs`), and commit cleanly.
  3. Create unified integration branch **`hx/unified-v3`** merging `hx/genesis-1217` + `hive/pantheon-gates` (keeping `genesis-1217`'s Stage 1A/1B UI + Debian `boot13` + `ops/` alongside `pantheon-gates`'s `forge_desk.py`, `poseidon.py`, `meeting_prep.py`, `grid05a/forge.mjs`, generalized `scaffold/creative/`, and `tools/verify_pantheon.py`), while stripping `D-OBS` obsolete OBS constraints.
  4. Map `D:\Plans\HexGenesisOS\.assembly\recovery-check\S07__HIVE_500_Computer_Capabilities.md` onto the 40 abilities in `CAPABILITY_LEDGER.md`, and run an updated Stage 0 local inventory scan across the newly authorized `D-LOCAL-ROOTS-ALL` directories.
- **Exit Gate:** One canonical `hive-ai` (`build/prototype`) + one unified `hexGenieOS` branch (`hx/unified-v3`), zero dirty Stage 1B drift, `500→40` ledger mapping complete, different-family PASS review.

### Focus 1 — Live HIVE Core + Real Free-Text Local LLM & Class A CLI Outsourced Thinking *(Real G1)*
- **Goal:** Achieve genuine free-text, tool-calling AI inference and live HIVE orchestration (`G1` closed for real).
- **Concrete Work:**
  1. **Unblock HIVE Runtime (`pantheon_runtime.py`):** Lift the `planner_unsupported`, `model_unsupported`, and `tool_unsupported` deadlocks selectively through a reviewed adapter bridging Pantheon work orders to `goal_runner.py`, `capability_registry.py`, and `acquire.py`.
  2. **Unified Gateway + On-Disk Models:** Unify HIVE's `m2_model.py`/`model_choice.py` with `scaffold/gateway` (LiteLLM `:4000` + `llama-swap` `:8080`). Admit on-disk weights with verified licenses/hashes: `gpt-oss-20b`, `Nanbeige4.3-3B`, **`Qwen3.8-27B-Q4_K_M` + `mmproj-BF16` (VLM)**, and **`nomic-embed-text-v1.5`** (plus Ollama `qwen3:30b-a3b`/`1.7b`). Retire the closed 27-branch C# logit-trie (`ops/g1_worker_completion.cs`) from primary inference.
  3. **Class A CLI & Free-Tier Outsourced-Thinking Bridge (`D-THINK-CLI` + `D-MULTI-AGENT-SPLIT`):** Extend `harness_proxy.py` / `run_workorder.py` so HIVE's `model_choice.py` + `DispatchGate` can route heavy reasoning jobs across `claude`, `codex`, Antigravity/Gemini, `Grok`/Cursor, and `Nemotron`/OpenCode free tier with explicit user-visible UI indication, strict secret exclusion (`A6.3`), `$0` Class B paid API spend enforced (`D16`), and full `UsageLedger` accounting.
- **Exit Gate:** Submit an arbitrary, non-fixture user goal to HIVE CLI/API → plan via `goal_runner` → execute free-text + VLM/tool call through local LiteLLM AND execute an outsourced heavy-reasoning step via Class A CLI → verifiable receipt in canonical `Store`, zero paid spend, different-family review PASS.

### Focus 2 — One Shared Task Record + Live Genesis UI ↔ HIVE Coordinator + All 6 Physics Boards *(Stage 1 Unified)*
- **Goal:** Replace the offline browser mock (`R5`) and unify the Genesis glyph orb UI with HIVE's real SQLite `Store`, DBOS, and Forge.
- **Concrete Work:**
  1. **Thin Local HIVE Coordinator:** Serve a single loopback (`127.0.0.1` + per-session token + Origin check, or Unix socket on Linux) FastAPI/aiohttp Coordinator backed directly by HIVE `Store` + DBOS `genie_workflow.py` (`recipes-as-data`). Bridge `scaffold/interface/genesis/` (`genie-core.mjs`, `task-store.mjs`, `work.mjs`) AND `grid05a/forge.mjs` to this single real event/snapshot feed, implementing the four switchable modes (`Do it / Show me / Teach me / Make this reusable`) over one `TaskRecord`.
  2. **Extensible 6-Role Pantheon Registry (`D-PANTHEON-ROSTER`):** Implement declarative `RoleRegistry` backing the 6 launch characters (`Hephaestus, Poseidon, Daedalus, Athena, Hermes, Apollo`) and selectable **Butler / Genie / Pantheon** presenters without affinity-gating. Reconcile the 6-direction radial menu (`Map, Forge, Skills, Resources, Work orders, Controls`) with direct utility views.
  3. **All 6 Owner Touch-Physics Boards (`Q-H` + `R7`):** Wire the remaining 5 owner `coach-app` boards (`Pond=water, Paper=paper, Quilt=cloth, Wood=fire, Ice=crystal`) alongside `Jelly` into `genesis/touch-skin.mjs`, ensuring the entire orb/touch/menu/photo-batch surface passes with **every LLM unloaded**.
  4. **Stage 1B Photo Tool + Forge Composition:** Connect Stage 1B in-browser photo ops AND Poseidon server/desktop batch resize (Pillow + `sharp`/`rembg`) through the same HIVE `TaskRecord`, proving pause/crash/resume with zero duplicate exports and converting a finished photo workflow into a reusable Forge tile.
- **Exit Gate:** Live browser/desktop Genesis UI triggers a real HIVE DBOS job, survives mid-batch kill + resume without duplicates, swaps between `Do it / Show me / Teach me / Make this reusable`, renders all 6 owner materials with LLMs unloaded, and updates `CAPABILITY_LEDGER.md` Ranks `3, 7, 8, 9, 10, 34` to `demonstrated`.

### Focus 3 — Real Personal Memory + Generalized Document/Notes Pipeline *(Real G2)*
- **Goal:** Retire synthetic swatches and Harbor/Orchard locks; deliver real personal memory, search, and document intelligence.
- **Concrete Work:**
  1. **Unified Ed25519 + Semantic Memory Store:** Merge `pantheon_memory.py`'s Ed25519 witness signing onto HIVE `memory_store.py` + `lineage.py` inside canonical SQLite `Store`, adding **SQLite FTS5 + `sqlite-vec` (`nomic-embed-text-v1.5`)** semantic search, project/context scoping, permission pre-filtering, and true forget/tombstone deletion with zero-hit verification. Remove `require(claim in FIXTURES.values())`.
  2. **General Document Ingestion (`anydoc` + `Tesseract` + `pandas` + `DuckDB` + `qpdf`):** Wrap `D:\External Tools\anydoc` (Rust), host `Tesseract 5.4`, `pandas 3.0.5`, `DuckDB`, and `qpdf` as general typed HIVE capabilities.
  3. **Generalized A2 Notes & Workspace Journey:** Strip `PAIRS = ("harbor", "orchard", "atlas")` locks from `genie_notes.py`, `meeting_prep.py`, and `notes-live.mjs`. Run real `compare → user date correction → checklist → 5-slide Marp/HTML deck` over **arbitrary user-provided documents**, including oversized document splitting and provenance-linked citations.
- **Exit Gate:** Real personal documents ingested, remembered across process restarts, forgotten with verified zero-hit removal, and transformed end-to-end into verified cited comparisons, checklists, spreadsheets, and decks (`G2` real pass). Ranks `1, 5, 22, 23, 25, 26, 27, 28` → `demonstrated`.

### Focus 4 — Interruptible Live Voice & Audio *(Stage 2)*
- **Goal:** Turn the orb into an interruptible voice + music + narration workspace using on-disk engines.
- **Concrete Work:**
  1. **STT + TTS + `<150 ms` Barge-In:** Wire host **`faster-whisper` 1.2.1** (plus Silero VAD) for local speech-in and **`D:\External Tools\voicebox`** (local HTTP/MCP service) for local speech-out/cloning, retiring the offline Zira SAPI stub. Implement the M12 barge-in state machine: speaking interrupts/ducks queued audio immediately (`≤150 ms` target measured), driving live orb `listen/think/speak` waveforms and preserving active UI selections across speech↔text switches.
  2. **Generalized Audio & Music Tools:** Wire `librosa 0.11.0`, `FFmpeg 9.0` (external process), Web Audio playback/looping, and monophonic hum-to-note capture with reversible edit lists (and optional `Demucs` on-demand).
- **Exit Gate:** Live voice command starts a background HIVE job (shown as a real progress satellite), user speaks mid-reply to interrupt cleanly, switches to text without losing selection, and executes a multi-track audio trim/mix via reversible edit list. Ranks `2, 31, 32, 33` → `demonstrated`.

### Focus 5 — Real Sandbox + On-Disk Adapter Factory + Real Recursive Learning *(Target: 25%–35%+ Catalog Coverage)*
- **Goal:** Replace fixture defenses with real OS/MCP sandboxing, unlock the high-value local software trove, and turn on HIVE's proven recursive learning loop.
- **Concrete Work:**
  1. **Real Security Boundary:** Install pinned **`ToolHive 0.79.1` + Anthropic `srt 0.0.83` + `Cedar` + `FastMCP`**, replacing ad-hoc fixture guards with enforced filesystem/network/permission confinement.
  2. **On-Disk Adapter Factory:** Build typed HIVE capabilities + `SKILL.md` packs for:
     - **Media / 3D / Design:** Generalized `Blender 4.5` (`bpy` subprocess) + `FFmpeg 9.0` + `showtime` + `OpenMontage` (AGPL-3.0 external process) + `ComfyUI` (GPL-3.0 external service on GPU lease) + `build123d`/`manifold3d`/`trimesh` + `rembg`.
     - **Code Intelligence & Skills:** `code-review-graph` + `graphify` + `ripgrep` + `D:\Skill Sources\anthropic` (`HIVE-425`) + `artifact-server` + hosted T3 Code surface in Lane T (`WORK-02`).
     - **MoE & Routing:** Benchmark `Edge0` / `colibri-p02b` / `Strata` for 35B+ local MoE offload on the 5070 Ti; evaluate `OmniRoute` / `laya` routing integration.
     - **Embodied & Coach Reuse (`Stages 3 & 5` software foundation):** Wire `D:\Repos\coach-app` MediaPipe `PoseLandmarker`/`HandLandmarker`/`one-euro.mjs` + rep counting behind a versioned read-only MyR5 adapter (webcam/browser on PC first, keeping Pixel 10 checks for the batched end phase), plus HAUNT session handoff protocol (`Prepare → Ready → Cross → Commit → Recover`).
     - **Business Ops (Approval-Gated):** Read/draft adapters for `bigcapital-local` (`HIVE-488`) and localhost `postiz` (`:4007`, strict approval before any publish; MOM-Postiz WSL untouched).
  3. **Real Recursive Learning (`c5d` + `Optuna`/`pyribs`/`DSPy`/`Kiln`/`Soup`):** Connect HIVE's proven `supervisor.py`, `maintenance.py`, `acquire.py` (`G2`), `goal_runner.py` (`G3`), and `scripts/hive_admission.py` (`C4`) to `Optuna`/`DSPy` (plus `Kiln`/`Soup` in research lane) so user corrections actually generate, evaluate against sealed unseen holdouts, promote with Ed25519 signature, and roll back on regression.
- **Exit Gate:** At least **150+ of 620 catalog capabilities (~25%+)** backed by live typed adapters, sealed held-out verification passing for one real user-corrected recipe promotion + rollback, and real ToolHive/`srt` egress/path-traversal denial tests passing. Ranks `4, 6, 11, 12, 14, 15, 17, 18, 29, 30, 35, 36, 37` → `demonstrated`.

### Focus 6 — Bootable Debian 13 Desktop OS Milestone (`D-OS` + `D-OS-BASE`)
- **Goal:** Promote Debian 13 from the headless `boot13` diagnostic RAM check into a real, persistent, installable standalone desktop OS running the exact unified software built in Focuses 1–5.
- **Concrete Work:**
  1. Build a persistent Debian 13 (`trixie`) VM disk image with **Sway (`wlroots`) compositor**, compositor-bound hardware Stop shortcut, dedicated unprivileged `sysusers.d` user, Unix-socket-only HIVE Coordinator IPC, AppArmor enforcing, and hardware GPU/audio support.
  2. Package the proven HIVE Core + DBOS + LiteLLM + `llama-swap` + `anydoc` + `voicebox` + `faster-whisper` + `Genesis UI` host shell (Chromium kiosk or clean-room permissive Tauri 2 window — zero AGPL `Mellow` code in OS image) into `/usr/lib/hexgenie/` with writable user state cleanly isolated on the labeled state partition.
  3. Implement **RAUC + GRUB signed A/B updates** (`P4`) with automatic fallback on failed boot healthcheck, plus offline KVM & spare-drive/VM live journey verification (without touching host PC boot drives).
- **Exit Gate:** Clean offline KVM boot into Debian 13 Sway desktop → user opens Genesis orb UI → runs real voice/document/photo/Forge tasks offline → interrupted update automatically rolls back via RAUC+GRUB to healthy A slot with user state intact.

### End-of-Build Batched Phase & Post-Core Horizon (Held Until Focus 6 Gate Passes)
1. **Batched Phone & Android APK Verification (`D-PHONE` / Dec 17 Ruling #2):** Plug in physical **Pixel 10** once Focus 1–6 PC/Linux software gates pass; test `adb reverse` secure context, live gyroscope `deviceorientation` sway, all 6 `coach-app` touch boards on real touch hardware, WebXR/ARCore desk placement + alarm clock visit (Stage 4), `ARTEMIS`/`Maestro` automated Android tests, and paired PC↔Phone handoff (`scaffold/android/` + `sovereign-agent-mesh`/Tailscale).
2. **Stage 6 Multi-Profile Privacy & Declarative Covers:** Separate household identities, guest sandbox, meal/MOM catalog adapter (once catalog attached), and static declarative Community Covers (`M61`).
3. **Post-Core Evaluation (`D04`, `D-OS-BASE`):** Only after Debian 13 is shipping-solid: decide whether Fedora `bootc` is still needed, then open Game Pass Dreaming (`S09`) and Night Mode distributed compute (`S13`).

---

## 6. Joined Web / Capability × Debian 13 OS Image Matrix

| Focus | Windows / Host Deliverables | Debian 13 OS Image Track (`D-OS-BASE`) | Key Capability Ledger Promotions | Concrete Gate Proof |
|---|---|---|---|---|
| **Focus 0** | Unify `hive-ai` (`db59862`) + merge `genesis-1217`/`pantheon-gates` → `hx/unified-v3`; commit Stage 1B; finish `500→40` ledger | Freeze passing `boot13` KVM diagnostic check as OS baseline tag | Complete 500→40 map (`S07`); expanded `LOCAL_INVENTORY.md` | Clean checkout test suite PASS; different-family review PASS |
| **Focus 1** | Unblock `pantheon_runtime.py`; free-text LiteLLM + `llama-swap` (`Qwen3.8-27B+mmproj`, `nomic-embed`); `$0` Class A CLI bridge | Verify updated `hive` payload + `llama-swap` binary & CPU fallback model inside `boot13` KVM guest | Real `G1` runtime readiness (local + Class A CLI routes) | Live non-fixture goal → HIVE plan → local + CLI execution → Store receipt |
| **Focus 2** | Live Genesis UI ↔ Unix/loopback HIVE Coordinator + DBOS; 4 task modes; extensible 6-role Pantheon; all 6 `coach-app` boards | Package Coordinator + Genesis UI bundle + DBOS into `/usr/lib/hexgenie/` payload layer | Ranks `3, 7, 8, 9, 10, 34` (`proposed` → `demonstrated`) | Pause/kill/resume photo batch via UI with 0 duplicate exports; 6 physics boards with LLMs unloaded |
| **Focus 3** | FTS5 + `sqlite-vec` + Ed25519 memory; `anydoc` + `Tesseract` + `pandas` + `DuckDB` + `qpdf`; real-doc A2 journey | Add `anydoc`, `sqlite-vec`, `tesseract-ocr`, `qpdf`, `nomic-embed` to Debian image layers + AppArmor profiles | Ranks `1, 5, 22, 23, 25–28` (`demonstrated`); real `G2` closed | Real multi-doc `compare → edit → checklist → 5-slide deck`; forget-memory zero-hit proof |
| **Focus 4** | `faster-whisper` + `voicebox` + `<150 ms` barge-in; `librosa` + generalized `FFmpeg` audio/loop workspace | Add PipeWire audio + `faster-whisper` + `voicebox` isolated service to Debian image | Ranks `2, 31, 32, 33` (`demonstrated`) | Voice barge-in cancels speech `≤150 ms` without losing task/UI selection |
| **Focus 5** | `ToolHive`+`srt`+`Cedar`+`FastMCP`; generalize Blender/ComfyUI/`showtime`/`code-review-graph`/Coach/MoE; wire `c5d` + `Optuna`/`DSPy` | Add `srt` / bubblewrap / Landlock sandbox + external GPL tool wrappers into Debian payload | Ranks `4, 6, 11–18, 29–30, 35–37`; **25%–35%+ catalog (~150+ rows)** | Sealed promotion + rollback of a real learned improvement; `srt` denies path traversal & egress |
| **Focus 6** | Unified Windows desktop launcher (`Pantheon`/`Genesis` converged) matching OS UX | **Full bootable Debian 13 Sway desktop + persistent state disk + RAUC/GRUB signed A/B rollback** | Cross-OS parity (`demonstrated` → `repeatably verified`) | Offline KVM boot into Sway GUI running live Focus 1–5 journeys + forced A/B rollback PASS |
| **End Batched** | Pixel 10 physical runs, `adb reverse`, APK relay, paired devices, WebXR clock test | Cross-device PC/Debian ↔ Pixel 10 pairing (`Hermes`) | Ranks `13, 19, 20, 38, 39, 40` | Measured phone frame times, WebXR anchor, and failed-handoff recovery PASS |

---

## 7. Explicitly Parked Items & Residual Risk Register

### Parked Until Core (Focus 1–6) Passes
- **Fedora `bootc` image track** (`D-OS-BASE` — parked while Debian 13 leads; revisit only after Focus 6 passes).
- **Physical Pixel 10 & Android APK verification** (Dec 17 ruling #2 — batched at the end).
- **Deskflow multi-PC crossing** (`R6` — 1 workstation).
- **OBS coexistence & OBS-VRAM gates** (`D-OBS` — permanently dropped).
- **Hardware-accessory interactions** (`24, 25, 27, 29, 34, 35, 37–39, 42, 54`: VR headsets, smartwatches, EMG wristbands, LED matrices, projectors).
- **Living Community Game Pass / Dreaming (`S09`) & public Night Mode compute markets (`S13`)** (`D04` — strictly post-core).
- **Class B Paid API keys / commercial billing** (`D16` — permanently `$0` unless Ian personally authorizes spend).

### Open Questions / Residual Items Requiring Attention During Execution
- **Missing External Source Files (`stage0/OPEN_INPUTS.md`):** *HIVE Pantheon Gap Map (16 Dec)*, *MOMs App Suite Implementation Prompt v2*, and the specific *MOM Inc resource catalog* (`E9`) are not in the repo (`S07__HIVE_500_Computer_Capabilities.md` *was* located on `D:\Plans\HexGenesisOS` and unblocks Focus 0). Confirm or keep Rank 20 in offline disconnected status until supplied.
- **Tripo 48-Head Asset License (`Q-F`) & Braille Glyph Coverage (`Q-E`):** Default client uses procedural size ratios and JetBrains Mono (928 glyphs, 0 Braille); confirm Tripo terms before enabling `--private-heads`, and either adopt a second OFL Braille font or scope Braille out of `REN-05`.
- **Canonical `coach-app` Branch (`Q-J`):** Confirm whether `fix/storage-first-ar-20261205` (`a3ec606`, Dec 5) supersedes `w/r118-recovered` (`16618a6`, Nov 24) before Focus 2 wires the remaining 5 physics boards.
- **Legal Sign-off Before Public Distribution (`D13`):** Keep third-party GPL/AGPL tools strictly out-of-process and compile the complete transitive license manifest for counsel before any public release or live site update.
