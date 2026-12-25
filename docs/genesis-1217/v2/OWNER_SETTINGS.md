# Owner settings in force (recorded by the conductor, verbatim owner words)

17 Dec 2026, Ian, T3 thread "Take Over HexGenieOS Build":

> Install all and I list all limitations, you my unload the gpu as it benefits your work.

Read as (conductor's interpretation; "list" taken as "lift"):

- INSTALL: approved. Each install is still pinned (version + hash), licence read, size and removal recorded.
- Stage gates: do not stop for owner review between stages. Gemini (Antigravity) review still gates every commit.
- R1-R7: stand as written in Build Prompt v2.
- GPU: local models may be unloaded when that helps the work; restore the prior LM Studio state afterwards.
- NOT assumed lifted (needs Ian's explicit word): paid spend, pushing or deploying, changing the live page, release signing.

17 Dec 2026 (later), Ian, T3 thread auditing the Gemini critique report:

> 1. No obs needed that is old. 2. All of the functionalities visually have been tested on phone and thinking can be outsourced. 3 yes it continues we are making genieos full standalone operating system.

Decisions (conductor's reading in brackets):

- D-OBS: OBS coexistence is no longer a requirement. [Drop OBS frame-drop and OBS-aware VRAM gates from the plan; the 13.4/16.3 GB OBS probe of 26 Nov is history, not a constraint.]
- D-PHONE: The visual functionality has been tested on Ian's phone. [Owner phone testing stands as the visual evidence; a missing attached Pixel does not block stages. Measured numbers such as frame times still need a device run when a gate asks for them.]
- D-THINK: Thinking can be outsourced. [Heavy reasoning may run on hosted models, so local VRAM does not have to hold a large model beside the renderer. Paid spend still needs Ian's word per the 17 Dec settings above.]
- D-OS: The Linux image track continues. HexGenieOS is a full standalone operating system, not only a web client. [Fedora bootc and Debian live-build work stays in scope alongside the web stages.]

Audit kept in ../GEMINI-AUDIT-20261217.md. Brief for Gemini in ../GEMINI-STATE-BRIEF-20261217.md.

## Owner rulings, 17 Dec 2026 (second message)

Ian said: "Yes bundle, hold apk checks for last, canceled, confirmed"

In answer to the four open questions put to him, in the order asked:

1. **Licence (Q-H): bundle.** His own two coach-app files (`portal-board-jelly.mjs`, `character-phone-sensor.mjs`, AGPL headers) may be bundled into the client. This covers the owner's own code only; third-party GPL/AGPL programs still run as separate processes and are never bundled.
2. **Phone: hold phone and APK checks for last.** Do not wait on the Pixel 10. Build on software checks, keep every phone-only item marked NOT_RUN, and do all phone and APK checks together at the end.
3. **Old Codex thread: cancelled.** Its 21 Dec auto-resume is off (Ian's statement; not verified by the conductor).
4. **Materials: confirmed.** Wood = "fire", Ice = "crystal" (so the six boards map Jelly, Pond, Paper, Quilt, Wood, Ice to jelly, water, paper, cloth, fire, crystal).

Conductor's reading, not Ian's words: the "(second message)" interpretations above. Still not lifted: paid spend, pushing or deploying, changing the live page, release signing.

## Owner rulings, 17 Dec 2026 (third message — Unified Build Plan v3)

Ian said (answering the four architectural direction questions from the 17 Dec full-system audit):

> 1. Yes 2. B 3. Yes we will be adding more later 4. I authorize any and all. Make this and my decisions a build plan mark down

Decisions recorded from these answers:

- **`D-OS-BASE` (Debian 13 first):** Standardize on **Debian 13** as the standalone Linux OS base. Park **Fedora `bootc`** until Debian 13 boots with the live GUI (Sway wlroots + Genesis UI) and HIVE runtime. (Amends `D-OS` and `MASTER_BUILD_PLAN.md` dual-image priority.)
- **`D-THINK-CLI` ($0 paid spend; Class A subscription CLIs for outsourced thinking):** Option B confirmed. `D16` ($0 paid API spend, zero unapproved paid API keys) remains strictly in force. Outsourced heavy reasoning runs exclusively through the owner's existing **Class A subscription CLIs** (Claude Code, Codex CLI, Antigravity/Gemini) alongside local models; never configure paid API keys or incur paid spend without explicit authorization.
- **`D-PANTHEON-ROSTER` (Extensible 6-role launch roster):** Lock the 6 Forge roles (`craft` = Hephaestus, `image` = Poseidon, `model3d` = Daedalus, `plan` = Athena, `device` = Hermes, `sound` = Apollo) as the canonical launch Pantheon roster, implemented over an extensible declarative `RoleId` registry so additional Pantheon characters and skill trees can be added later without breaking history, permissions, or UI bindings.
- **`D-LOCAL-ROOTS-ALL` (Full local software roots authorized):** Authorize reading, auditing, and wiring adapters across **all** local PC software roots (`D:\External Tools\*`, `D:\Skill Sources\*`, `D:\LMStudio\models`, `D:\Ollama\models`, `D:\Repos\*`, `D:\reference-repos\*`, `D:\MOM Rig\*`, `D:\Bestiary-Studio`, `D:\Plans\HexGenesisOS`, `D:\postiz` [gated HTTP/read only — never stop/modify the MOM-Postiz WSL distro], `C:\hive-work\cmp`, `C:\Repos\hexgenie-city`, `C:\lbf-work\lb016`). License boundaries stand: third-party GPL/AGPL software (ComfyUI, Blender, FFmpeg, Audacity, Pandoc, etc.) runs strictly as separate external processes behind CLI/port boundaries; owner-copyrighted AGPL `coach-app` files remain approved for client bundling per `Q-H`.

Conductor's reading, not Ian's words: the expanded decision summaries above (interpreting answers 1–4 from the 17 Dec audit questions: Debian 13 base, Option B $0 CLIs, extensible 6-role roster, and authorizing all local PC software roots).

Unified build plan written to `HexGenieOS-Unified-Build-Plan-v3.md` in this directory.

Still not lifted (permanent hard limits unless Ian explicitly rules otherwise): paid spend / paid API keys, pushing existing repos, deploying or changing the live `mominc.online/HexGenieOS/` page, release signing, agent legal sign-off, and keeping protected assets untouched (`MOM Inc.`, `MOM-Postiz` WSL, `apps/alarm/`, `D:\` drive-root Git repo, `b2/b3/b4`, historical workout scores).

## Owner rulings, 17 Dec 2026 (fourth message — Multi-agent task splitting & GPU VRAM management)

Ian said:

> Be sure to use my claude, grok, and nemotron where useful for task splitting and any local model can either be used or removed from the GPU for vram head room

Decisions recorded from this message:

- **`D-MULTI-AGENT-SPLIT` (Explicit multi-model task splitting authorized):** Use **Claude**, **Grok** (`cursor/grok-4.7`), and **Nemotron** (`opencode/nemotron-3.5-super-vl-free` / `opencode/nemotron-3.5-lightning-free`) alongside Antigravity/Gemini where useful for parallel task splitting (keeping **Codex** `codex/gpt-6.3-astra` retained only from prior `D-THINK-CLI` Class A CLI coverage, not newly named in Ian's fourth message). Keep `$0` paid spend and maintain the rule that builder and verifier must belong to distinct model families.
- **`D-GPU-FREE` (Flexible local-model GPU/VRAM management):** Any currently loaded local model (such as LM Studio, Ollama, `llama-swap` / `llama-server`) may either be used directly when local inference fits or unloaded/evicted from the GPU whenever VRAM headroom is needed for build workloads, image/3D/audio generation, or tests; record unloaded models and restore the prior LM Studio state after GPU-heavy sessions.

Conductor's reading, not Ian's words: the expanded `D-MULTI-AGENT-SPLIT` and `D-GPU-FREE` operational text above (and retaining Codex CLI from prior `D-THINK-CLI`).

## Owner rulings, 17 Dec 2026 (fifth message — Focus 2 start & Interface Charter)

Ian said:

> Begin focus 2 the correct coach app is r-118

And attached `HexGenieOS_Interface_Charter.md` (saved verbatim to `docs/genesis-1217/v2/HexGenieOS_Interface_Charter.md`).

Decisions recorded from this message:

- **`Q-J` (Canonical `coach-app` branch confirmed):** **`w/r118-recovered`** (`16618a6109a6aefb48bf3fae1441f436c431d279` in `D:\Repos\coach-app`) is the canonical branch for all 6 owner touch-physics boards (`Jelly`, `Pond`, `Paper`, `Quilt`, `Wood`, `Ice`) and phone sensor modules. (`fix/storage-first-ar-20261205` is not used.)
- **`D-CHARTER` (`HexGenieOS_Interface_Charter.md` binding):** `HexGenieOS_Interface_Charter.md` (Harmonia principles `1A–5B`, Membrane rules `M1–M7`, Step H1 Spine, Proposal gate, provenance log, immediate overrides, P0/P1/P2 egress gate, and Section 12 module annotations + `handsfree_level` reporting) is binding on the interface layer and every tool, running alongside `HexGenieOS-Unified-Build-Plan-v3.md`.

## Owner rulings, 17–18 Dec 2026 (sixth message — HIVE v4 Integration Q1–Q7 defaults & `D-LOCAL-MODEL-QWEN4`)

Ian said:

> I think qwen 4 should be our goal local model for now ... beginning as head orchestrator continue with the build integration the new material where appropriate and applicable. Use all available subscriptions to complete maximum simultaneous progress

Decisions recorded from this message and the active `HIVE-v4-Integration.md` defaults:

- **Q1–Q7 Integration Defaults Adopted (`HIVE-v4-Integration.md`):**
  - **Q1 (Naming):** Keep `HexGenieOS` / `Genie` / `Genesis` names (`CORE_OS` not adopted).
  - **Q2 (Guild Pack):** Add the Guild role pack (`guard`/Sentinel, `ledger`/Steward, `quest`/Wayfinder, `mentor`/Guildmaster, `body`/Apothecary, `archive`/Chronicler) as a second declarative pack alongside the 6 Forge gods in `RoleRegistry`; `guard` and `ledger` stay strictly read-only/advisory presenters (or submit Proposals) per Charter `M3`.
  - **Q3 (Key Model):** One passphrase per profile, held by that person, with a printed recovery code at setup; no shared family key.
  - **Q4 (Calm Mode):** Orb and the 6 touch-physics boards stay animated; background/chrome idle animation stops and a **"Calm"** zero-idle-redraw toggle (`HV4-09`) stills everything until an input or Proposal arrives.
  - **Q5 (Revenue/Licence):** Unanswered; blocks nothing in `HV4-01…12`, blocks any commercial/revenue claim.
  - **Q6 (Reserved Seams):** `LedgerSplit` and `RewardPolicy` exist only as empty versioned schema stubs (`reserved: true`), zero money logic or tables.
  - **Q7 (Survivor-Safety / COPPA Claims):** Parked until a written threat model exists (`HV4-01` delivers technical encryption at rest only).
- **`D-LOCAL-MODEL-QWEN4` (Qwen 4 Goal Local Head Model):** `Qwen/Qwen4-35B-A3B` (Apache-2.0, 35B MoE / ~3.8B active + PLE table, native 1M context + vision) is the goal local head model for this RTX 5070 Ti (16 GB VRAM) + 64 GB RAM workstation; weights live strictly on `D:\Models\qwen4` (never `C:`, preserving the `>= 50 GB` free floor in `D23`), served via `llama-swap` / `Strata` behind LiteLLM `:4000` with `vram_swap.py` exclusive GPU lease; existing incumbents (`gpt-oss-20b`, `Nanbeige4.3-3B`, `Qwen3.8-27B-Q4_K_M`, `nomic-embed-text-v1.5`) remain active fallback.

## Owner rulings, 18 Dec 2026 (seventh message — Sole Orchestration, Spec v4 Sign-Off & Focus 8 Rulings)

Ian said:

> Beging as orchestrator and maintain an develop as many aspects simultaneously of the genie os. I sign off on the spec, we are pausing branding until after development. I confirm. Yes remove if unnecessary. [File: HIVE_MOM_INC_Genesis_Benchmark_and_HexGenieOS_Integration_2026-12-08.md] [File: HIVE_Build_Path_Runtime_Ladder_Offload_2026-12-08.md] [File: MOM_Inc_HIVE_Mass_Distribution_Engine_Build_Path_2026-12-08.md] [File: LLM_asm_HIVE_HexGenieOS_Research.md] [File: HIVE_Pantheon_Unified_Spec_v4_2026-12-08.md] [File: HIVE_Pantheon_Unified_Spec_v4_2026-12-08 (1).md] [File: HIVE-Website-Walkthrough-Kickoff.md] one of these is  the missing file I'm pretty sure

Decisions recorded from this message (answering the open rulings from Focus 7 `796f603` / thread `92a04fd5`):

- **Sole Orchestration Takeover & Focus 7/8 Plan Amendment:** Sole build orchestration transferred to T3 thread `e48a5ed5-9ebf-4f4f-ae24-ce1064a7a035` (`HIVE Pantheon Spec v4 Orchestration`). Focus 7 (`796f603`) is accepted and Focus 8 simultaneous multi-aspect development is authorized.
- **`D1` (Consolidated Spec v4 Sign-Off):** `docs/genesis-1217/v2/HIVE_GenieOS_Consolidated_Spec_v4.md` is formally signed off as the active build & hardening order, subject to the binding owner amendments above (`D-OBS`, `D-OS-BASE` Debian 13 first, `D-THINK-CLI` `$0` paid spend, `D-LOCAL-MODEL-QWEN4`, `D-PANTHEON-ROSTER`, `D-CHARTER`, `Q-H`, `R1–R7`). Unblocks wiring `scaffold/v4_governance/sqlite_ledger.py` and `TrustRegistry` revocations/tombstones.
- **`D10` (User Grant Default under Signed Spec v4):** Promotion to acting levels requires an explicit Ed25519 user-signed grant envelope verified against `user_verifier` (optional external `HIVE_USER_GRANT_PUBKEY_PATH` override for user key custody); Coordinator never auto-signs promotions on behalf of HIVE; demotion stays automatic (`B5`/`B19`).
- **`D13` (Branding Paused):** Pause public branding/rebranding until after development. Freeze code identifiers (`hive`, `hexgenie`, `HexGenieOS`, `Genie`, `Genesis`).
- **`X51` (Confirmed):** Covers-only, zero unlocks, zero FOMO/streaks/numeric badges/push triggers.
- **`3.1` (Retire Host LiteLLM `:4000`):** Confirmed unnecessary (port `:4000` inactive, zero `v4_*`/`stage6`/Debian 13 imports). Retire `litellm` from active runtime defaults in `scaffold/gateway/` and route directly via `httpx` + `tenacity` (`scaffold/v4_runtime/router.py`) to loopback `llama-swap :8080` / `Strata :8081` / `LM Studio :1234` / `Ollama :11434` (plus `$0` Class A CLI fallback), leaving historical `ops/` S0-02/S0-05 evidence files and `pins.yaml` untouched. *(Amends `D-LOCAL-MODEL-QWEN4` serving path: no LiteLLM `:4000` proxy in front of `llama-swap`/`Strata`.)*
- **`U01–U27` (Unblocked):** Attached `HIVE_Pantheon_Unified_Spec_v4_2026-12-08.md` (verbatim copy in `docs/genesis-1217/v2/HIVE_Pantheon_Unified_Spec_v4_2026-12-08.md`, SHA-256 `5370f1e2537554f2e5e797ba10c7dfad4523ff92b697dae896ceb5f9f0dfdcf8`; `(1)` copy is byte-identical) supplies the canonical §9 `U01–U27` Gap Crosswalk, paired with `D:\Repos\hive-ai\build\unified-v4-20261208\FINAL_RUNTIME_HANDOFF.md` + `final-scope.json` (Dec 8 baseline: `0 implemented_verified, 23 partial, 2 planned, 0 blocked, 2 unknown`).
- **Focus 8 Continuation:** Focus 8 execution resumed cleanly in T3 thread `3e8568c6-f8ee-4cdc-8393-df033a61c6a5` (`Genie OS Focus 8 Orchestration`) on top of Wave 0 from `e48a5ed5-9ebf-4f4f-ae24-ce1064a7a035` (`OWNER_SETTINGS.md` + `HIVE_Pantheon_Unified_Spec_v4_2026-12-08.md`), with zero partial edits carried over.

Conductor's reading, not Ian's words: the expanded Focus 8 operational text above interpreting "I sign off on the spec, we are pausing branding until after development. I confirm. Yes remove if unnecessary." Still not lifted: paid spend (`D16`), pushing existing repos, deploying or changing the live `mominc.online/HexGenieOS/` page, release signing, agent legal sign-off, and keeping protected assets untouched (`MOM Inc.`, `MOM-Postiz` WSL, `apps/alarm/`, `D:\` drive-root Git repo, `b2/b3/b4`, historical workout scores).


19 Dec 2026 (evening), Ian, T3 thread ce6bd1c1 (after the Gemini orchestrator hit its quota): "Assume control as orchestrator ... the ginie build hit my usage limit with neon need you to take over with chat gpt as the reviewer". Then, on finishing order: "Yes that works and I'll stop it" (Pantheon art starts right after Focus 20; Ian stops the Gemini thread himself).

Conductor's reading, not Ian's words: the commit gate above ("Gemini (Antigravity) review still gates every commit") is replaced while Gemini is unavailable: Claude conducts, Claude Opus/Sonnet build, and ChatGPT (Codex, gpt-6.3-astra) is the independent reviewer that gates every commit. This keeps builder and reviewer in different model families (AGENTS.md BUILD lane: Claude Code or Codex, verifier the other). Still not lifted: paid spend, pushing, deploying or changing the live page, release signing, privileged installs.

## Owner ruling, 24 Dec 2026 (personal progress; replaces X51 "zero unlocks")

Ian said (T3 thread 9d615676):

> Now it's not zero unlocks. It's just not instant gratification. the time it takes is the time it takes and the unlocks come because the progress is made. ... they're going to progress at the pace that they want to progress at ... And they can be like, hey, don't make any games that are hand-eye coordination-based cuz I suck at that. Right? But they can still do most of their work. ... We're going to let the world tree finish, review it, merge it. Yes. We're going to let the XP and the the run times be all personal tracking and we already have lots of games already built. We don't need to make new ones. We just need to make sure that the the engine is there. And yeah, there's not going to be any tokens or anything like that.

Conductor's reading, not Ian's words: `X51` now allows unlocks earned by real progress, and XP and run times shown to the person they belong to. Still out: tokens or any currency, streaks, countdowns, expiry, pressure to come back, and showing one person's progress to another. Built in `scaffold/play/`.

## Owner ruling, 25 Dec 2026 (HIVE v4 mesh merge, Wave 2 gaps, secondary Fedora bootc & Kimodo read-only audit)

Ian said:

> Let's continue on the rest I aprove your suggestions

Conductor's reading, not Ian's words:

- **Merge Wave 1:** Merge the Claude-verified `hx/mesh-v4-1224` (`f4fe328`) branch onto `hx/f21-w1-1220` (completed at `fe1c779`).
- **Wave 2 scope (each item gated by independent different-family PASS review before merging into `hx/f21-w1-1220`):**
  1. Update stale `AGENTS.md` lines (`## Executors`, `## Execution substrate`, `## Host`) to match rulings `3.1` (LiteLLM `:4000` retired) and `D-OS-BASE` (Debian 13 primary, Fedora `bootc` secondary).
  2. Wire real local PC capability reporting (`collect_local_host_report()`), strictly authenticated Ed25519 mesh HTTP routes (`/api/v4/mesh/report`, `/api/v4/mesh/workers/register`, `/api/v4/mesh/jobs/dispatch`, `/api/v4/mesh/jobs/failover`, `/api/v4/mesh/lan-policy`), and an opt-in, disabled-by-default OD14 LAN/mDNS gate (`scaffold/v4_runtime/mesh_lan_gate.py`; loopback default, no unauthenticated `0.0.0.0`, no exposed model ports `8080/8081/1234/11434/4000`).
  3. Add a 2D Canvas fallback to `/world` (`client/src/world/stage2d.js`) when WebGL2 is unavailable.
  4. Add per-session token authentication to `services/telemetry_daemon.py` and `client/src/world/link.js` while keeping strict Host/Origin checks.
  5. Build a hardened, digest-pinned secondary Fedora `bootc` factory (`os-image/fedora_bootc/`) alongside primary Debian 13 (zero floating tags, unprivileged hardened systemd unit, loopback-only Quadlets, `nvidia-open`/CDI notes).
  6. Produce a read-only Kimodo license and custom-code security audit (`docs/KIMODO_LICENSE_AND_CODE_AUDIT_2026-12-25.md`) keeping disposition `HOLD` with zero agent legal sign-off (`D13`).
  7. Keep physical watch/phone/XR verification honestly marked `hardware_tested: false` / `NOT_RUN` until physical hardware is attached.

Still not lifted (permanent hard limits unless Ian explicitly rules otherwise): `$0` paid spend / paid API keys (`D16`), pushing existing repos or publishing, deploying or changing the live `mominc.online/HexGenieOS/` page, release signing, agent legal sign-off (`D13`), and keeping protected assets untouched (`MOM Inc.`, `MOM-Postiz` WSL, `.wslconfig`, `D:\` drive-root Git repo, `b2/b3/b4`, historical workout scores).

## Owner ruling, 25 Dec 2026 (Master Engine Plan — 8 Owner Decisions)

Ian said (answering the 8 open decisions from `docs/MASTER_ENGINE_PLAN_AUDIT_2026-12-25.md`):

> Yes to all of recommendations

Conductor's reading, not Ian's words (recording each recommended disposition from `docs/MASTER_ENGINE_PLAN_AUDIT_2026-12-25.md` §7):

1. **Patience multiplier — DROPPED:** `X51` stands; permanent world pieces come from finished work only (`PlayStore.record_finished_work`); zero multipliers, credits, coins, or interruption penalties.
2. **15 / 45 / 90 minute steps — PLAIN HISTORY ONLY:** Plain dated focus-session elapsed history only (`PlayStore.record_focus_session` / `POST /api/play/focus-session`); zero escalating goals, targets, countdowns, or streaks.
3. **Accounting — KEEP BIGCAPITAL:** Reject Firefly III as duplicate (`REJECTED_DUPLICATE`); keep `BigCapitalAdapter` (`HIVE-488`, external AGPL-3.0 on `127.0.0.1:8085`; live reads require explicit owner go).
4. **Databases — ONE SHARED POSTGRES SERVER, SEPARATE DATABASE AND ROLE PER APP** (`AGENTS.md:29`; internal network only, zero published host ports).
5. **MariaDB for Dolibarr — DEFER:** Decide only if PostgreSQL fails testing if/when Dolibarr is un-held.
6. **Container runtime — ROOTLESS PODMAN IN `D:\WSL\hexgenie`** (`D22`; never Docker Desktop; never touch `MOM-Postiz` or `.wslconfig`).
7. **Pinning order — ACTUAL BUDGET FIRST, THEN WGER; HOLD DOLIBARR AND TWENTY UNTIL NEEDED:** Pinned by immutable OCI digest in `ops/ops_containers/ops-pins.json` (`PINNED_NOT_PULLED`; root `pins.yaml` left frozen for S0-02/A2 hash-lock compatibility).
8. **CRM data class — `P0`:** Strictly local per-profile (`scaffold/adapters_factory/ops_contacts.py`, `scaffold/coordinator/routes_ops.py`).

Still not lifted (permanent hard limits unless Ian explicitly rules otherwise): `$0` paid spend / paid API keys (`D16`), pushing existing repos or publishing, deploying or changing the live `mominc.online/HexGenieOS/` page, release signing, agent legal sign-off (`D13` counsel remains `HOLD`), editing `decisions/` (`AGENTS.md:22`), and keeping protected assets untouched (`MOM Inc.`, `MOM-Postiz` WSL, `.wslconfig`, `D:\` drive-root Git repo, `b2/b3/b4`, historical workout scores).
