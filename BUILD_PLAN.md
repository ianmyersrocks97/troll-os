# hexGenieOS / HIVE build plan

Use the [reconciled master plan](MASTER_BUILD_PLAN.md) for P0–P8 and the [interface sequence](MASTER_BUILD_PLAN.md#interface-track) for WO-01–36. The December 12 v2 plan below retains the original work breakdown. Its phase numbers are historical.

## Effective owner decisions (2026-12-12)

Read `decisions/OWNER_2026-12-12.md` before executing this plan. It is the active authority and overrides conflicting historical proposals below. D12–D23 are decided. D19 archives b2/b3/b4 in place as stalled; T4 remains protected. D21 permits only backed-up snapshot commits on eligible existing branches; all later agent work uses separate worktrees from the new HEADs. Never push existing repos or merge code changes. The only external publishing grant is a new private OS-image repo and its private dev package.

D22 uses `D:/WSL/hexgenie`; never use or modify MOM-Postiz, `.wslconfig`, global WSL shutdown/update, drivers or host boot/disks. D23 places only new small models on C: (20 GB total cap, 50 GB free floor), leaving incumbent weights and LM Studio settings unchanged. Native hash-pinned Windows LiteLLM on 127.0.0.1 is the owner-approved networking fallback. D16 forbids every API-key model provider until Ian adds its key; Class A uses authorized subscriptions. Nightly work is 23:00–07:00 local, worktrees only, no merge/push.

Agents may transcribe the explicitly granted decisions and merge local plan/doc/scaffold changes only after a different-family PASS review. The separately referenced `S0-01_review_and_plan_delta.md` was not found; its unspecified section 5 edits remain BLOCKED rather than inferred. See `evidence/owner-2026-12-12/missing-review-delta.json`.


**Date:** 2026-12-12 · **Supersedes as the working plan:** the ordering in `06_Build.md` §5–6, the Audit's §8 steps, and the Review's §5 Slice 0. Those files stay in `pack/` and `docs/inputs/` as provenance.
**Inputs reconciled:** `Hex_Genesis_OS_Progressive_Agent_Pack.zip` (01–06 + manifest), `HIVE_Technology_Integration_Audit_2026-12-12.md`, `HIVE_Agent_Pack_Review_and_Acquisitions.md`, `AGENTS.md` (v1), `HIVE_catalog_620_flagged.csv`.
**Status:** plan + tested starter code. No HIVE repo, workstation, model or service was touched. Everything below is NOT_RUN on the target machine until a receipt says otherwise.

How to use: give coding agents `AGENTS.md` (v2) plus one file from `workorders/`. This file is for the coordinator and the owner. Section 1 is the ranked change list. Section 3 is the order of work.

---

## 0. What I checked

- **Pack integrity:** all six manifest SHA-256 hashes match. Catalog: 620 unique IDs, levels L1 86 / L2 103 / L3 248 / L4 28 / L5 90 / L6 65, flags 35 proprietary / 21 Windows-only / 1 route update. The Review's counts are correct.
- **Starter code, tested in a sandbox with no GPU and no network:**
  - `hive_sql` Inspect suite: the oracle scores 100%. Write attacks, prose answers, wrong SELECTs, runaway recursive queries and `ATTACH` all score 0%. The fixture DB hash is unchanged afterwards.
  - DBOS pipeline: `kill -9` during `execute` → resume finishes at `execute`. `intake` and `route` don't re-run, and exactly one receipt is written.
  - The baseline script left the scanned repos and frozen dirs byte-identical.
  - The runner refuses a same-family builder and verifier.
- **Facts re-verified today:** these change the plan; see 1.1–1.4 and Sources.

---

## 1. Ranked refinements (best return first)

| # | Refinement | Fixes | Effort | Lands in |
|---|---|---|---|---|
| 1 | **Harden the gateway before trusting it.** LiteLLM shipped malware in two 2026 releases (Mar 24: 1.82.7/1.82.8; Oct 21: 1.107.0, which also hit the `latest`, `main-latest` and `main-stable` Docker tags). Pin the image by digest, never a tag. Run it rootless with no home mount, an egress allowlist and no secrets beyond its own. Keep a documented break-glass path that calls llama-swap directly. | Review #1 treats LiteLLM as safe to drop in | 2 h | S0-02, S0-03, AGENTS.md "Pins" |
| 2 | **"$0 paid" is structural in Slice 0, not a key budget.** LiteLLM's virtual keys and budgets need Postgres. Without a DB, `max_budget` does not fire. So Slice 0 configures no paid credentials at all. Paid lanes come only with D16, plus Postgres and a budget-exceeded test that must refuse a request. | Review #1 / AGENTS v1 "default cloud keys to $0 budget" | 0 (removes work) | `scaffold/config/litellm.config.yaml`, D16 |
| 3 | **Two executor classes.** Class A is the subscription coding CLIs (Claude Code, Codex, Grok), which use their own auth and can't route through a $0 LiteLLM key. Class B is HIVE runtime model calls, which always go through LiteLLM. A is governed by wall clock, attempts and OTel usage export; B by the gateway. | AGENTS v1 says "never call a provider directly" *and* "BUILD = Claude Code" | 30 min | AGENTS.md v2 |
| 4 | **Runner = a plain script, not Vibe Kanban.** Bloop, the company behind Vibe Kanban, shut down on Apr 10 2026; the repo continues as community OSS. `scaffold/runner/run_workorder.py` does worktree → builder → different-family verifier → receipt. Vibe Kanban stays as an optional viewer. | Review #7 dependency risk | done (tested dry-run) | S0-08 |
| 5 | **Security admission moves ahead of model benchmarks.** The Audit's X27 (poisoning) is P0, but its steps benchmark models first. New order: pins + hashes + GGUF-only first. Anything needing `trust_remote_code` or custom code (VLX-Decide, VLX-Seek) is HOLD until reviewed in a sandbox. | Audit §8 steps 02 vs 05 | 0 (reorder) | S0-02, §4 model order |
| 6 | **Token policy: one rule.** AGENTS.md wins: tokens are logged, not capped. The single exception is schema-bounded calls (router/classifier/extractor), where `max_tokens` is part of the output contract. The Audit's §6 caps (1,500/300 etc.) become packet-size targets, not limits. Catalog HIVE-526 is reworded to match. | Audit §6 vs Review E2 vs 06 §4 | 15 min | AGENTS.md v2, catalog v2 |
| 7 | **Fix ID collisions.** The Audit's T01–T33 collide with the pack's research tracks T13–T89, so they are renamed **X01–X33** (table in §5). The Audit's "Step 01–12" and the Review's "Slice 0 days" fold into one sequence: **S0-01…S0-09 → W00–W27**. | Three numbering schemes for one plan | done | §3, §5 |
| 8 | **Skill format detail.** In Agent Skills, `metadata` is a string→string map, so a nested HIVE capability record won't validate. Put it in a sidecar `hive.capability.yaml` inside the skill folder and point to it from `metadata: {hive-capability: hive.capability.yaml, hive-id: …, hive-version: …}`. | Review #9 + Audit §4.1 don't fit together | 15 min | AGENTS.md v2, W11 |
| 9 | **OS base correction.** Universal Blue's image-template PR #143 documents adding NVIDIA to *any* base via an akmods stage, aimed at users "previously relying on" the `*-nvidia` base images. S0-09 confirms the current state at pin time. The plan becomes: `base-main` (or a desktop flavor that publishes `-nvidia-open`) **plus** the nvidia-open akmods stage. Pin exact tags in S0-09. The Blackwell requirement for open kernel modules stands. | Review #4 "FROM a Universal Blue nvidia-open base" | 0 | S0-09 |
| 10 | **Infra databases are allowed; HIVE truth stays single.** Adopted tools bring their own state: DBOS (SQLite→Postgres), Langfuse (Postgres + ClickHouse + Redis + S3), LiteLLM (Postgres for keys), Vibe Kanban (SQLite). Rule: these are tool-private infra, never queried as HIVE's source of truth, and one shared Postgres serves all of them when needed. | "No second database" vs Review's adopt list | 0 | AGENTS.md v2 |
| 11 | **The host is Windows.** The historical path `C:/hive-work/cmp`, LM Studio, OBS and AutoHotkey all point to it. Slice 0 runs LM Studio + llama-swap natively on Windows, with LiteLLM, Inspect, DBOS and the image build in WSL2/Podman or a Linux VM. S0-01 records which. LM Studio must listen beyond 127.0.0.1, or WSL needs mirrored networking. | Review Slice 0 assumes Linux | 0 | S0-01, S0-03 |
| 12 | **Incumbent stays LM Studio, untouched.** LiteLLM fronts it as `incumbent`; llama-swap adds `local-second`. VRAM rule: no assumed co-residency on 16 GiB. If the incumbent is a ~12 GiB class model, the reroute target is the small Nanbeige route, measured with OBS running. | Audit "preserve LM Studio" vs Review "llama.cpp incumbent" | 0 | S0-03, S0-05 |
| 13 | **Catalog v2 adds 14 rows the Review missed:** Everything (Windows-only); Obsidian, GeoGebra, VS Code, LTspice and LM Studio-as-image-default (closed); Ultralytics YOLO (AGPL release hazard); 3 reorders; 1 policy conflict. It also tags 11 spine rows with the adopted tool and adds a **provisional** C/H/G/N/D/X legend inferred from tag usage. Finally, the Review cites "HIVE-517/518" for the gateway, but those are form entries and Jellyfin. It meant **ALT:HIVE-517/518**, so always write the `ALT:` prefix. | E3/E4/E6 gaps | done | `catalog/` |
| 14 | **Storage caps scale to measured free space.** The Review's caps assume an empty 1.5 TB. S0-01 measures free space and the caps become shares of it. The merged model list (§4) is ≈80 GiB of GGUF (≈120 GiB with Edge0-145B), so the 350 GB cap holds with room; the Magnitude arm's model is sized when it's picked. | Review G4 | 15 min | §4, S0-01 |
| 15 | **Abliteration/steering gets a lane, not a ban.** It runs in the research lane (W25) as locally built control vectors/LoRAs from your own contrastive prompts, scored by the same Inspect suites. No third-party vectors, since poisoning risk is the Audit's X27. Nothing activates by default without a promotion receipt. | Audit X28 HOLD vs owner direction | 0 | W25 |
| 16 | **Overnight "dreaming" = the runner on a timer.** A systemd user timer (or DBOS scheduled workflow) runs queued work orders in worktrees. It keeps the Audit's §4.4 stop rules (quota, repeated failure, cost cap, user activity). Unattended use of subscription CLIs needs D18. | Audit X03 port + Review #8 | ½ day | S0-08 + D18 |

### 1.1 Not changed (checked and kept)
LiteLLM as gateway (hardened), llama-swap, Inspect AI as verifier spine, DBOS for durable steps, ToolHive/`srt` for sandboxing, cosign + OpenSSF model-signing (replacing the Audit's BIP340/secp256k1 idea; no crypto design), bootc for the OS chain, Agent Skills format, build123d as primary CAD, Open-LLM-VTuber for the character engine, Kroki, DSPy GEPA / Optuna / pyribs, Tailscale/Headscale for pairing.

---

## 2. Conflict register (every contradiction between the inputs, resolved)

| ID | Conflict | Sources | Resolution | Implemented in |
|---|---|---|---|---|
| K1 | Token caps vs "log, don't cap" | 06 §4, 05 §4, Audit §6, Review E2 | Log; cap only schema-bounded calls | AGENTS.md v2 §Budgets |
| K2 | "All calls via LiteLLM" vs Claude Code/Codex as builders | AGENTS v1 | Executor classes A/B | AGENTS.md v2 §Executors |
| K3 | "$0 key budget" vs LiteLLM budgets needing Postgres | Review #1, LiteLLM docs | Structural $0 in Slice 0; D16 for paid | litellm.config.yaml, D16 |
| K4 | ID collision T01–T33 vs T13–T89 | Audit vs pack | Audit IDs → X01–X33 | §5 |
| K5 | Three work sequences | 06 W00–W27, Audit 01–12, Review days 1–7 | S0-01…S0-09 → W00–W27 | §3 |
| K6 | Incumbent runtime | Audit (LM Studio), Review (llama.cpp) | LM Studio frozen; llama-swap second | S0-03 |
| K7 | Capability record vs SKILL.md | Audit §4.1, Review #9 | Sidecar file + string metadata | AGENTS.md v2 §Skills |
| K8 | Signing scheme | Audit X29 (BIP340), Review (cosign) | cosign + OpenSSF model-signing | docs/ACQUISITIONS.md |
| K9 | Security after benchmarks | Audit steps 02/05 | Admission first | S0-02 |
| K10 | "No second DB" vs adopted tools' DBs | 05 §2, Review §4 | Tool-private infra rule | AGENTS.md v2 |
| K11 | Runner | 06 §3 (custom queue), Review (Vibe Kanban) | Plain script; VK optional | S0-08 |
| K12 | Android first vs Android later | Owner note Dec 7, D10/W19 | Owner decision | D14 |
| K13 | "500-tool map" | Audit §4.1 | It's 620 (+7 conditional) | catalog v2 |
| K14 | Linux host assumed | Review Slice 0 | Windows host + WSL2/VM | S0-01, S0-03 |
| K15 | Nemotron Bolt 74B and Edge0 both "large offload" | Review §4.3, Audit X10 | One large arm first, chosen by licence + runtime fit | §4 |
| K16 | `HIVE-5xx` vs `ALT:HIVE-5xx` mixed in citations | Review §1 row 1 | Always write the `ALT:` prefix | catalog/CHANGES.md |

---

## 3. One sequence

```
S0-01 baseline ─┬─ S0-02 pins/admission ─┬─ S0-03 gateway ──┬─ S0-05 second route + fault receipt
                │                        │                  ├─ S0-07 usage ledger
                │                        └─ S0-08 runner    │
                ├─ S0-04 Inspect suites (starts on stub, no gateway needed) ─┴─ S0-06 durable pipeline
                └─ S0-09 OS image spike (VM only)
```

**Slice 0 exit (≈7–10 working days):** 3 suites × 2 routes with receipts, one recovered injected failure, one resumed crash, one booted signed VM image with a rollback receipt, and every spine tool pinned.

| Slice-0 order | Pre-proves | Depends | Parallel with |
|---|---|---|---|
| S0-01 Baseline (read-only) | W00 | – | – |
| S0-02 Pins + artifact admission | W04/W10 slice, X27 | S0-01 | S0-04, S0-09 |
| S0-03 Gateway (LiteLLM + llama-swap + LM Studio) | W07 plumbing, R02 | S0-02 | S0-04 |
| S0-04 Inspect suites `hive_sql` / `hive_repair` / `hive_extract` | W03, W09, X01 | S0-01 | S0-02/03 |
| S0-05 Second route + injected fault | W07, A05, L12 | S0-03, S0-04 | S0-06 |
| S0-06 Durable pipeline (DBOS) | W05 | S0-04 (S0-03 for real runs) | S0-05 |
| S0-07 Usage ledger | O15, 03 §3 ledger | S0-03 | S0-06 |
| S0-08 Runner (worktrees, builder≠verifier, nightly mode) | 06 §3, X03 | S0-02 | all |
| S0-09 OS image spike | W14 (bootc arm), E1 | S0-01 | all |

**Then the pack's W-orders, with adopted tools named** (disposition recorded by W01):

| Phase | Work orders | Adopt (default) | Gate |
|---|---|---|---|
| P1 Spine | W01 ownership map → W02 catalog migration → W03 verifier (Inspect) → W04 authority (Cedar + ToolHive/`srt`) → W05 durable (DBOS) → W06 governor (systemd scopes / Job Objects + NVML + obs-websocket) | REUSE live HIVE owners first, else ADOPT | L12, L14, restart/cancel/deny receipts |
| P2 Useful core | W07 model profiles (+X09/X10/X11 arms) → W08 primitives (20–30) → W09 three checked families → W10 provisioner (Flatpak/distrobox/uv, cosign) → W11 recipes (SKILL.md + sidecar; X02 promotion gate) | as §4.1 of Review | L06–L11 |
| P3 Parallel streams | W12 engines (build123d, X17) · W13 character (Open-LLM-VTuber, Bolt E2B) · W14→W20 OS (bootc) · W15 workspace + Pantheon (Tauri/Textual; X25) · W16/W17 previews · W18 cloud (D16) · W19 paired devices (Tailscale; X16 after D14) · W21 website (X30) | | L01–L05, L13, L15–L19 |
| P4 Release | W22 real campaigns (Endless Corgi APK as the one longer project) → W23 RC (L01–L20) → W24 launch (owner authority) | | L20 |
| P5 After core | W25 learning + dreaming + steering lane (X15 policy) · W26 community packs (X31) · W27 wider compute | | own gates |

**Rule carried from 06:** a blocked branch parks itself (`BLOCKED: needs <grant>`); everything else continues.

---

## 4. Model test order (merged Audit §5 + Review §4.3)

Every arm runs the same three Inspect suites through LiteLLM, with thinking level pinned and OBS running in a fixed test scene. A candidate replaces nothing unless it meets the incumbent's quality floor *and* improves a declared resource or reliability metric. Ties keep the incumbent.

| # | Candidate | Format / size | Role | Gate before testing |
|---|---|---|---|---|
| 0 | Incumbent as found (LM Studio) | as installed | frozen baseline | measure only |
| 1 | Nanbeige4.3-3B | official GGUF Q4_K_M ≈2.6 GiB | second route, intake, bulk | S0-02 hash pin |
| 2 | Nemotron 3.5 Bolt E2B (or E4B) | GGUF Q4_K_M | persona/voice (W13) | OpenMDW 1.1 noted in licence matrix |
| 3 | MiniCPM5-15B-A2.5B | official GGUF (~8–9 GiB at 4-bit) | reasoning / tool worker | hash pin |
| 4 | Qwen4-35B-A3B | ggml-org GGUF + MoE CPU offload (~21 GiB Q4) | offloaded coordinator, thinking low/off | RAM headroom from S0-01 |
| 5 | Magnitude engine arm | one supported model, same suite | runtime challenger | don't run its install script; build from pinned source |
| 6 | ONE large offload arm: Edge0-120B Q3_K (27.98 GiB) **or** Bolt 74B-A9B 24GB | GGUF | on-demand escalation | licence + SSD-wear ceiling; 145B only after 120B passes |
| HOLD | VLX-Decide 2B, VLX-Seek, VLX-Flow | custom code / API | router, grounding, streams | sandboxed code review (VLX-Decide/Seek); local weights confirmed (Flow) |
| Mobile lane | TensorFold iPhone | 43.7 GiB on device | phone worker | after D14 |

**Storage (estimates until S0-02 pins exact files):** rows 0–4 + row 6 (120B) ≈ 80 GiB of GGUF, assuming a ~12 GiB incumbent. The 145B adds ≈41 GiB. The Magnitude arm's model is sized when it's chosen and must fit the remaining cap of 350 GB. No BF16 checkpoints on the workstation. The one exception is weights that exist only as safetensors, which need a recorded reason and their own size line.

---

## 5. Audit technology intake (T01–T33 renamed X01–X33)

| X | Item | Disposition | Slot |
|---|---|---|---|
| X01 | pstack verification | ADOPT pattern: feature map = Inspect dataset + harness per project | S0-04 / W03 |
| X02 | Skill Backbone | ADOPT pattern: 2 sightings = candidate, 5 passes + holdout + different-family verifier = promote | W11 |
| X03 | SleepyToken | ADOPT pattern (no code import): nightly runner + stop rules | S0-08 / W25, D18 |
| X04 | CoCo | RESEARCH: small advisory panels only; MIT core vs proprietary split | W13/W15 |
| X05 | Orca | RESEARCH vs runner; no second control plane | W01 |
| X06 | Threebot | RESEARCH: secret broker + PWA ideas | W15/W17 |
| X07 | Arke | Windows host mode only (AGPL); Linux route = plocate/fd | W08, catalog HIVE-022 |
| X08 | DAISY | HOLD for the Linux OS (macOS target); compare Wine/Proton/Box64 later | parked |
| X09 | Magnitude | challenger arm | §4 row 5 |
| X10 | Edge0 | large offload arm | §4 row 6 |
| X11 | MiniCPM5 | worker arm | §4 row 3 |
| X12 | Nanbeige | second route | S0-03 |
| X13 | VLX-Decide | HOLD → router test vs deterministic routing after code review | W07 |
| X14 | VLX-Seek | HOLD (detector not released) | W09+ |
| X15 | VLX-Flow | HOLD deployment (API only; no private streams leave the machine) | parked |
| X16 | TensorFold iPhone | mobile lane | W19 after D14 |
| X17 | Palette Grid | Blender adapter candidate; add-on terms | W12 |
| X18 | Godot | already Godot-first in catalog | W22 |
| X19 | Jolt | built into Godot ≥4.4; no separate install | – |
| X20/X21/X23 | Terrain3D / Voxel Tools / Effekseer | P2, only on project need | parked |
| X22 | Recast | use Godot NavigationServer first | W22 |
| X24/X26 | Gesture ASCII eye / point-cloud view | P2 themes; views must show real telemetry | W15 |
| X25 | ASCII armor | Pantheon cosmetic recipe | W15 |
| X27 | Local AI poisoning | P0 → admission | S0-02 |
| X28 | Activation steering | research lane, local vectors only | W25 |
| X29 | ECC signing | replaced by cosign/model-signing | S0-02 / W10 |
| X30 | Agent shopping / B2A | machine-readable capability manifests on site | W21 |
| X31 | Creator economy | recipes as shareable packs; no revenue claims | W26 |
| X32/X33 | Identity metaphor / Smolmaxxing | no work item | – |

---

## 6. Owner decisions (agents keep working while these are open)

| ID | Question | Recommended default | Blocks only |
|---|---|---|---|
| D12 | Adopt-first substitutions (Review §4) as default dispositions? | Yes | nothing (W01 can still keep a working live owner) |
| D13 | GPL/AGPL components in the shipped image | Ship as separate programs with source offer; counsel signs off before W20 | W20 |
| D14 | Android first (Dec 7 note) vs Android later (D10) | First release: Android as paired *client/controller* of the workstation; on-device inference later | W19 scope |
| D15 | Live2D vs VRM/Inochi2D | VRM + Inochi2D default; Live2D only if SDK licence accepted | W13 avatars |
| D16 | Paid spend for cloud/API lanes | $0 until a cap per lane is written; NVIDIA API free tier allowed for RESEARCH via LiteLLM once Postgres budgets pass a test | W18, paid lanes |
| D17 | Host/infra grants: (a) WSL mirrored networking, or LM Studio bound to the WSL interface; (b) push the dev image to a private registry; (c) boot the image on a spare drive; (d) obs-websocket read-only stats; (e) a scheduled task/timer for nightly runs | Approve (a), (b), (d) and (e) now; approve (c) after the VM receipt | S0-03 networking, S0-09 build/physical, S0-05 OBS numbers, S0-08 schedule |
| D18 | Unattended (overnight) use of subscription CLIs | Allowed inside provider terms, worktrees only, quota-stop rules, no merges | S0-08 nightly mode |

Files: `decisions/D12.md … D18.md`. Agents never edit them.

---

## 7. Do not build (adopt or skip)

Gateway, fallback router, spend ledger, verifier service, durable job engine, worktree runner service, sandbox, skill format, OS image/update/rollback chain, diagram renderer, prompt optimizer, pairing transport. Each has an adopted tool in `docs/ACQUISITIONS.md`. A `NEW` disposition needs one line explaining why none fits.

---

## Sources (checked 2026-12-12)

- LiteLLM Oct 21 2026 incident (1.107.0, Docker tags): https://docs.litellm.ai/blog/security-incident-oct-21-2026 · https://www.chainguard.dev/unchained/litellm-attacked-again-malicious-1-107-0-wheels-on-pypi-and-docker-hub-october-2026
- LiteLLM Mar 24 2026 incident (1.82.7/1.82.8): https://snyk.io/articles/poisoned-security-scanner-backdooring-litellm · https://www.netspi.com/blog/executive-blog/ai-ml-pentesting/litellm-supply-chain-compromise/
- LiteLLM virtual keys need Postgres; budgets don't fire without a DB: https://docs.litellm.ai/docs/proxy/virtual_keys · https://docs.litellm.ai/docs/proxy/docker_quick_start.md
- Vibe Kanban after Bloop's shutdown: https://nimbalyst.com/blog/vibe-kanban-after-bloop-whats-next/
- Agent Skills `metadata` is string→string: https://agentskills.io/specification
- Universal Blue image-template NVIDIA-on-any-base change: https://github-users.yhajoa.workers.dev/ublue-os/image-template/pull/143 (mirror of ublue-os/image-template PR #143) · https://github.com/ublue-os/akmods/
- Everything else: the Review's §7 source list (unchanged).
