# HIVE + GenieOS: Consolidated Build Spec and Inconsistency Register (v4)

**Status:** draft for owner sign-off · **Date:** 2026-12-18
**For:** coding agents. This file supersedes `v3` and the five legacy documents listed below. Do not execute from older files.

**Supersedes**

| Short name | File |
|---|---|
| v3 | `HIVE_GenieOS_Consolidated_Spec_v3.md` |
| BO | `HIVE — In-Depth Build Order & System Search Instructions` |
| v1 | `HIVE Build Order: Audit and Patch List` |
| v2 | `HIVE Build Order: Audit and Patch List (v2)` |
| UX | `HexGenieOS (GenieOS) & HIVE: UX and Interaction Build Spec` |
| AVSR | `GenieOS Technical Pipeline: Front-Facing Camera Whisper Mode & Mouth Tracking (Linux)` |

**Contents:** 1 Inconsistency register · 2 Owner decisions · 3 Rules · 4 Build order · 5 Human-facing track · 6 AVSR & Pixel 10 companion · 7 Third-party stack · 8 Phase 0 script · 9 What is verified · 10 Coverage map

**ID namespace (fixes X38).** `A1–A28`, `B1–B23`, `D1–D13`, `X01–X51` belong to this file. Task IDs from the Dec 17 documents are written `T-A01`, `T-A11`, `T-B09`. BO's "B7 Specialist" is called "the Phase 4 specialist".

**Glossary (fixes X39–X42).**
- **Staging** = the isolated area where effects wait and can be undone. Never bypassable.
- **Progressive disclosure** = UX's "staged complexity". Bypassable by the user.
- **Scaffold / Substitute** = UX §2 only: the agent assists (scaffold) or does the whole task on explicit delegation (substitute).
- **Soft-speech mode / silent mode** = AVSR Modes A and B. **Whisper** means only the ASR model family.
- **HexGenieOS (GenieOS)** = the interface (internal code identifier; public brand name pending D13). **HIVE** = the runtime. **Phase** = this build order. **Stage 1A** = the shell milestone. **Level A** = the Phase 3 acceptance.
- **Face Landmarker** = the MediaPipe task in use (UX says "Face Mesh").
- **Zero-Model Crystallization** = the flywheel: *Think Hosted → Dream Local-Parallel (GCPU) → Replay Zero-Model (admitted skill/tool)*.

---

## 1. Inconsistency register

Ranked by impact. Each entry: **Between** (which files), **Conflict**, **Default here** (what this file does until told otherwise). `OWNER` marks entries only you can settle.

### Tier 1: blocks execution or needs your ruling

**X01 · Windows build order vs Linux-only AVSR & `computer-use-linux`** `OWNER → D8`
- Between: BO, v1, v2 (PowerShell, Windows paths, WSL2 default) vs AVSR, UX §3, and *Performance Metrics* (V4L2, PipeWire, `/run/user` sockets, Fedora `bootc`, Wayland/AT-SPI).
- Conflict: the stock WSL2 kernel has no V4L2 or UVC drivers; `computer-use-linux` is unvalidated on physical Windows 11. *Performance Metrics* cuts over to native Linux after Phase 2 parity (`T-B09`); `v3` waits until after Phase 3 (Phase 5.3).
- Default here: AVSR and `computer-use-linux` start only on native Linux (Phase 5.3/5.4). The baseline voice stack (§7) runs on Windows from Phase 3.

**X02 · v2 records two rulings the Dec 17 doc lists as open** `OWNER → D7, D9`
- Between: v2 A1, A16, A18, B7 (and Dec 17 chat rulings) vs v1, *Performance Metrics*, and *Deep Audit*.
- Conflict: (a) Dec 17 chat dropped OBS, while *Performance Metrics* recommends keeping OBS at ~1.0 GiB clean-scene budget; (b) Dec 17 chat keeps the glyph-only Orb frozen, while *Deep Audit* proves a 36k-cell uniform buffer shrinks to 9.3 CSS px (1080p) and 4.0 CSS px (Pixel 10), recommending a Hybrid Dual-Surface (WebGL2 Glyph Canvas + A2UI 1.0 DOM).
- Default here: generic GPU-consumer detection (covers OBS either way); glyph-only stays frozen with additive changes allowed until D9 is signed off.

**X03 · "Frozen Stage 1A" vs changes the same files require**
- Between: v2 A1 vs v2 B14, AVSR §7, A28.
- Conflict: the Orb is read-only, yet B14 (state vocabulary, stop rendering when hidden), AVSR lock feedback, `webglcontextrestored` recovery, and AG-UI resync all change it. The source figure is "348/348 tests passing under software rendering"; v2 dropped the qualifier.
- Default here: frozen means existing tests and behaviours may not regress. New behaviour is additive, behind an event adapter. Re-run the 348 on the real GPU.

**X04 · "Execute immediately" vs scaffold, staging and the trust ladder**
- Between: AVSR §7 vs UX §2, Rule #3, B5.
- Conflict: AVSR executes when `lock_confidence > 0.85`. That number says who is speaking, not what was said. The payload has no recognition-confidence field, though AVSR §7 refers to one. UX §2 requires a preview and keeps execution with the user.
- Default here: input confidence never sets the execution level; the trust ladder does. Add `asr_confidence`. Silent-mode commands always stage first.

**X05 · Automatic promotion vs explicit delegation** `OWNER → D10`
- Between: B5 (promotion after N accepted runs) vs UX §2 (automation is "a conscious choice, not a default habit").
- Default here: the ladder proposes a promotion; the user grants it (B19). Demotion stays automatic. A B4 default answer that fires on expiry must be a non-acting one.

**X06 · "100% local" vs rescoring and hosted fallback**
- Between: AVSR §8, UX §4 vs AVSR §5 (N-best plus workspace context sent to HIVE), BO 3.1 (hosted fallback), Jev (hosted). v2 B15 dropped v1's "never included in hosted calls".
- Conflict: transcripts, candidates and workspace context can reach a hosted model.
- Default here: payload classes `speech` and `sensor-derived` are local-only. v1's clause is restored in B15.

**X07 · Local WebSocket vs network isolation**
- Between: AVSR §7 (`ws://127.0.0.1:8765`) vs v2 B15 (`--network none` or a firewall rule).
- Conflict: an isolated daemon cannot serve a TCP socket to the shell. An open localhost WebSocket is readable by any local process, and by any web page unless the server checks `Origin`.
- Default here: the daemon exposes a Unix socket only; HIVE's AG-UI gateway relays to the shell.

**X08 · Which machine is AVSR for?** `OWNER → D11`
- Between: AVSR §6 (laptops, mini-PCs, battery guardrail, Intel/AMD/ARM providers) and UX §4 ("device's front-facing camera") vs BO, v1, v2 (one desktop, one NVIDIA card) and Pixel 10 companion architecture.
- Conflict: battery logic and four execution providers for a desktop workstation; a desktop needs an external webcam; A16's budget has no line for this pipeline.
- Default here: target is the desktop workstation plus USB webcam (with Pixel 10 as a thin companion over Streamable HTTP/AG-UI); one GPU provider plus CPU fallback; AVSR's GPU share is a broker lease.

**X09 · AVSR priority: core input or optional experiment?** `OWNER → D11`
- Between: UX §4 and §6 (core modality) vs BO 5.3 (sensors are optional research). AVSR has no phase anywhere.
- Default here: baseline voice is core and lands in Phase 3. AVSR is an opt-in Phase 5 enhancement until its gates pass.

**X10 · Harmonia has no source text in the set** `OWNER: supply it`
- Between: v1 Part B (says the text was unavailable) vs v2 Part B ("reconciled with your five Harmonia principles").
- Conflict: the five names appear only in v2. UX uses other terms (Scaffold vs Substitute, Media Carrier, PSTU). v2 labels pacing "Waldorf Scaffolding", but UX defines scaffolding as agent-versus-user agency.
- Default here: the five names are tags in §5, mapped to UX sections. Add the canonical Harmonia text to the repo.

**X11 · Serving stack: Ollama or llama.cpp + llama-swap** `OWNER → D12`
- Between: BO, the Phase 0 probes and v2's exit gate (Ollama required) vs v2 A16, A17, Part E (llama-swap and llama-bench; Ollama optional).
- Default here: Ollama through Phase 3; llama-swap evaluated in the Phase 5 fit trial. The gate asks for one working serving stack.

### Tier 2: contradictions with a default applied in this file

**X12 · Part B ranking lost.** v2 keeps "highest return first" in its header but regroups Part B by principle. Default: rank restored; principle is a tag.

**X13 · Part E "Closes audit item" overclaims.** A library supports an item; the item closes by its Done-when. Default: column renamed "Supports".

**X14 · The named GPU telemetry cannot see what it must.** v2 A16, A18, B7 and Part C use `nvidia-smi --query-compute-apps` and NVML per-process readings. Under Windows (WDDM) per-process GPU memory is not reported. Default: device-wide used and free from NVML, plus Windows "GPU Process Memory" counters or DXGI, plus fullscreen-foreground detection.

**X15 · v2 Part C `wsl --list --verbose`** returns UTF-16. Default: set `WSL_UTF8=1` first.

**X16 · v2 A18 lists an ext4 free-space check as missing**; v2's own script does not add one. Default: added in §8.

**X17 · v2 A18 lists a stale `obs64` check as a defect of BO's script.** Default: removed from the defect list.

**X18 · Python 3.12 treated as settled while D6 is open.** `imagededup` metadata says `>=3.9` with no hard upper cap, but its classifiers stop at 3.12 and its Cython extension (`brute_force_cython_ext`) has documented Windows build failures on newer Python versions. Default: 3.12 pinned for Phases 0–3; gate runs `uv python find 3.12`; confirm with a dry-run resolve.

**X19 · Two speech stacks.** Part E (wake word, VAD, `faster-whisper`, `kokoro`) vs AVSR. Default: Part E is the baseline and is AVSR's fallback.

**X20 · Audio idle in Dormant vs always-available voice and STOP.** Default: wake word and STOP are always on and never depend on camera state.

**X21 · Gating rule vs fallback rule.** Default: without a visual lock, accept the wake word, STOP and propose-level commands only.

**X22 · Latency table vs its own mechanisms.** Default: relabelled "compute per frame"; two measured end-to-end targets added in §6.

**X23 · "Overwritten every few hundred milliseconds"** vs multi-second context and 3 s hangover. Default: state the real retention (seconds, RAM only).

**X24 · Mode router threshold.** Default: route on SNR after enhancement, plus lock state.

**X25 · Active state exits "after 3 seconds of silence"**, undefined in silent mode. Default: 3 s with neither lip motion nor speech.

**X26 · Dormant is "face presence only"** yet can wake on a hand-raise. Default: hand-raise wake only when the hand tracker already holds a lease.

**X27 · "Zero text clutter" vs legibility.** Default: transcript visibility is a user setting, on by default in silent mode; gaze trigger removed.

**X28 · A sixth bespoke protocol.** Default: daemon → HIVE over the Unix socket; HIVE → shell over AG-UI; lock maps to `listening`.

**X29 · Sensor contract misses the camera; AVSR has no opt-in.** Default: B15 covers face and mouth tracking; opt-in includes Dormant; nothing from a non-locked speaker is transcribed or stored.

**X30 · Transcript persistence.** Default: a transcript is stored only inside an accepted task episode, under B15's retention window.

**X31 · User hot-edits vs gates.** Default: the edit applies at once, is signed as user-origin and reversible; the regression suite runs after and warns, never blocks.

**X32 · "Zero lingering background services"** vs always-on daemons. Default: all are children of one HIVE service; stopping HIVE stops all.

**X33 · Provenance stripped in v2.** Default: restored and updated in §9.

**X34 · LiteLLM.** Default: drop.

**X35 · Video.** Default: build from FFmpeg, PySceneDetect, PyAV (or admit existing pipeline found in Phase 0), and require admission (A2).

**X36 · v2 A22 names coding tools** where the rule concerns model families. Default: the trailer records the model family.

**X37 · "No artificial friction" vs previews, staging and grants.** Default: a grant is one action and stands until revoked; act-level capabilities use undo instead of a confirm prompt.

### Tier 3: slips, terms and numbers

**X38–X49** Resolved as in `v3` (ID namespace, glossary terms, Done-when completeness, monotonic timestamp sample, VRAM arithmetic, targets vs measured results, licence flags, LSL time-sync).

**X50 · Dec 17 directive integration.** GCPU, App Forge (`apps.yaml`), MCP 2026-07-28, A2UI 1.0, Fedora `bootc`, and Pixel 10 guards are now integrated into §4, §6, and §7. Final plan precedence remains under D1.

**X51 · Engagement loops vs Community Packs / Game Pass.** `OWNER: sign off on Rule 2 Exemption`
- Conflict: UX §5 bans "artificial engagement loops", while community packs and unlocks are planned as a core feature.
- Default here: allowed under the **Rule 2 Exemption Clause** (user-initiated mastery/capability bundles only; zero time-limited FOMO windows, zero streak counters, zero numeric badges, zero unprompted push notifications).

---

## 2. Owner decisions (Sign-Off Table)

> **Action required before locking `v4`:** Fill in the **Owner Ruling** column for the `PENDING` rows (especially **D1, D7, D8, D9, D13, X51**).

| # | Decision | Default until you rule | Status / Owner Ruling |
|---|---|---|---|
| **D1** | Authoritative plan: this file, the Dec 17 directive (GCPU, tool consolidation, App Forge), or the Deep Audit's 90-day plan? | Dec 17 directive leads; this file is its unified build and hardening order | `PENDING SIGN-OFF` |
| D2 | Repos on Windows paths or WSL2 ext4? | WSL2 ext4 working copies; Windows originals untouched | Default active |
| D3 | Named models or roles filled by fit trial? | Roles plus trials (§4 Step 5.1 roster) | Default active |
| D4 | Does a video capability already exist? | Assume no; build from FFmpeg, PySceneDetect, PyAV and admit it | Default active (verify Phase 0) |
| D5 | May Jev sit in the gating path? | No; advisory only | Default active |
| D6 | Python 3.12 for Phases 0 to 3? | Yes | Default active |
| **D7** | Is OBS coexistence dropped (Dec 17 chat) or kept at ~1.0 GiB clean-scene budget (*Performance Metrics*)? (X02) | Generic GPU-consumer detection (covers both; VRAM gate math shifts by ~1.0 GiB) | `PENDING SIGN-OFF` |
| **D8** | When does the machine move to native Linux (Fedora `bootc`): after Phase 2 parity (`T-B09`) or after Phase 3 (Phase 5.3)? (X01) | After Phase 3; AVSR and `computer-use-linux` wait for it | `PENDING SIGN-OFF` |
| **D9** | Glyph-only Orb frozen (Dec 17 chat), or Hybrid Dual-Surface (WebGL2 Glyph Canvas + A2UI 1.0 DOM, *Deep Audit*)? (X02, X03) | Glyph-only frozen, additive changes allowed | `PENDING SIGN-OFF` |
| D10 | Promotion to "act": user grant, or automatic? (X05) | User grant | Default active |
| D11 | AVSR: which device, and core or optional? (X08, X09) | Desktop plus webcam; optional until gates pass | Default active |
| D12 | Ollama or llama.cpp + llama-swap? (X11) | Ollama through Phase 3; `llama-swap` in Phase 5 fit trial | Default active |
| **D13** | Public brand / display name: keep `HexGenieOS` or pivot (e.g., `Kosm` / `Cosm`) while keeping code identifiers (`hive`, `hexgenie`) frozen? | Freeze code identifiers; brand name TBD | `PENDING SIGN-OFF` |
| **X51** | Community packs / unlocks exemption under Rule 2? | Exempt strictly as mastery/capability bundles (no FOMO, streaks, badges, or push) | `PENDING SIGN-OFF` |

---

## 3. Rules

1. **Preservation.** Never delete, move, rename or overwrite existing files, dirty worktrees, databases or model caches. Discovery is read-only. New work happens in staging.
2. **Attention.** Never block silently. Never interrupt for something that can wait. No badges, feeds or engagement loops (UX §5). *Exemption (X51, pending sign-off):* Community packs and unlocks are permitted strictly as user-initiated mastery/capability bundles with zero time-limited FOMO windows, zero streak counters, zero numeric badges, and zero unprompted push notifications.
3. **Reversibility.** Every host-side effect is staged and can be undone in one step.
4. **Consent.** No money spent and no data sent off the machine without a standing rule the user set.
5. **Agency.** Scaffold by default; the agent does a whole task only on explicit delegation (UX §2). Hands-free describes input, not supervision.
6. **Access.** High-contrast scaling, full voice I/O, text-to-speech and speech-to-text work from first boot and depend on no camera and no progression tier (UX §6).

---

## 4. Consolidated build order

Every step ends with its check. Sources in brackets. Every phase header includes its P.5 timebox and fallback deliverable.

### Pre-flight *(Timebox: 2 days · Fallback if missed: freeze current defaults in §2 and block Phase 1 writes until P.3 baseline is committed)*

- **P.1 Header and supersession.** Add status, date, the D1–D13 rulings and a "Frozen baselines" list as defined in X03. *Done when:* every D row has a ruling and no other active file contradicts it. [A1]
- **P.2 Reconciliation table.** Capability or operator, repo, commit, wheel hash, test status, admitted. Links BO's five capabilities to the six operators in the Dec 8 status. *Done when:* committed, and Phase 2's count cites its rows. [A3]
- **P.3 Baseline and gates.** Record the full test result before any change. Pin Python 3.12 with `uv.lock`. Each gate is a command that exits 0 plus an artifact path, and includes the no-regression rule. *Done when:* `uv sync --locked` passes on a clean checkout and the baseline file is committed. [A21, D6]
- **P.4 Builder and reviewer.** Each step names both, from different model families, verifier isolated. *Done when:* the gate rejects a commit lacking `Built-By:` and `Reviewed-By:` trailers. [A22]
- **P.5 Timeboxes.** Maximum days per phase and what ships if the gate is missed. *Done when:* written into each phase header (completed in `v4`). [A23]

### Phase 0: inventory and backup *(Timebox: 2 days · Fallback if missed: halt; no Phase 1 code may run without verified `restic` backup and `git.csv`)*

- **0.1 Inventory.** Run §8, or `hive doctor --inventory` once it exists. *Done when:* the report folder holds `paths.csv`, `git.csv`, `docs-and-patches.csv`, `runtime.json`. [A18, B3]
- **0.2 Preserve.** `GIT_OPTIONAL_LOCKS=0`; no linked worktrees in source repos (use a clone or bundle restore in staging); inspect database copies only; point Ruflo at a staging copy of `.swarm/memory.db`. *Done when:* hashes of every preserved path match before and after Phases 0 and 1. [A6]
- **0.3 Back up.** Per repo: `git bundle` of all refs, dirty and untracked files, SHA-256 manifest. Per SQLite store: stop writers, copy `.db`, `-wal`, `-shm` together. Snapshot with `restic` to another physical drive. *Done when:* one repo and one database restore into scratch and diff clean. [A5]
- **Exit gate:** `git.csv` names one newest repo; anchors `4f28035` and `a44fd84` are present and contained in HEAD, or P.2 explains the gap; `runtime.json` shows git, uv, Python 3.12, Docker and one serving stack; 0.3 passed.

### Phase 1: stabilise the core *(Timebox: 5 days · Fallback if missed: ship signed Store + ledger + revocations; defer 1.5 VRAM broker to Phase 2 with static 2.0 GiB free-VRAM watermark)*

- **1.0 Sign Store writes.** Ed25519, key on the host outside workers and containers. *Done when:* an unsigned or wrongly signed write is rejected and a worker cannot read the key. [A4]
- **1.1 Git-path patch.** Apply the 18/18 patch. *Done when:* the result is recorded from the Windows test lane, with `core.autocrlf=false` and `.gitattributes` in the snapshot. [BO 1.1, A10]
- **1.2 Usage ledger.** Reproduce `test_concurrent_processes_chain` first. Then `BEGIN IMMEDIATE` before reading the tip, `busy_timeout`, `prev_hash TEXT NOT NULL UNIQUE`, an idempotency key per reservation. No external file lock. Never open the database through a container mount. *Done when:* 50 consecutive `spawn` runs show zero forks, an intact chain and every write committed. [BO 1.2, A8, A9]
- **1.3 Revocations.** Match by `artifact_digest` alone, then capability, then admission; `*` sentinel instead of NULL; checked at execution time; signed tombstones. The same records carry trust-ladder level per capability per store. *Done when:* A only, B only, global, re-admit after revoke and un-revoke all pass. [BO 1.3, A19, B5]
- **1.4 Spend and leases.** Name the provider usage source of truth; reserve maximum cost before each hosted call; fail closed if the ledger is unreadable; every reservation ends `settled`, `released` or `expired`; leases use UTC plus heartbeat. *Done when:* a hosted call with the ledger locked is refused, and a lease survives sleep and resume. [BO 1.4, A20]
- **1.5 VRAM lease broker.** Device-wide free memory from NVML; per-process figures from Windows GPU counters or DXGI (X14); fullscreen-foreground and input-idle detection. Record an empirical 6-row `nvidia-smi` baseline (idle, shell, shell + GCPU, each with/without OBS) and enforce a hard **2.0 GiB minimum free-VRAM watermark** before launching heavy GPU leases. *Done when:* launching a configured GPU consumer evicts or shrinks the hot model within a measured time, with no spill and unchanged foreground frame pacing. [A16, B7]
- **Exit gate:** baseline plus new tests pass with no regressions; 1.0–1.5 checks pass.

### Phase 2: capabilities & protocol layer *(Timebox: 7 days · Fallback if missed: ship Docker sandbox + image/video capabilities + `tools.yaml`; fall back to Docker-only if GCPU `sm_120` bring-up slips)*

- **2.0 Front door (`tools.yaml`).** `tools.yaml`, `hive run <id>`, one `ExecutionEngine` over `docker`, `host`, and speculative `gcpu` (with automatic `gcpu → docker` fallback). *Done when:* every later step runs through `hive run`. [D1, T-A01–T-A03]
- **2.0b Protocol & App Forge contract (`apps.yaml`).**
  - **MCP 2026-07-28 Transport Split:** `stdio` for single-client local tools (GCPU, Git, filesystem); **Streamable HTTP** for shared local services and Pixel 10 companion access.
  - **Context-Bloat Defense:** Scope MCP `tools/list` dynamically to the 5–15 tools declared in the active orb app's `apps.yaml` slice (avoiding up to 72% context loss from uncurated tool schemas), and use code-execution-over-MCP for multi-step chains.
  - **Generative UI & Community Covers:** Adopt **A2UI 1.0** (with Express/Macros for compact local-model output) as the catalog-validated, non-executable format for "show me" controls and Community Covers; adopt **MCP Apps (`io.modelcontextprotocol/ui`)** for sandboxed dense panes (e.g., T3 Code) if D9 selects the Hybrid Dual-Surface.
  - *Done when:* an `apps.yaml` slice restricts `tools/list` to its declared subset, and a sample A2UI 1.0 payload validates against the catalog schema. [D1, D9, Deep Audit]
- **2.1 Code and test sandbox.** Disposable container; snapshot copied in, not bind-mounted from Windows; `--network none`; image pinned by digest or read-only wheelhouse built with `uv`; non-root, `--cap-drop ALL`, `no-new-privileges`, `--pids-limit`, read-only root with tmpfs, no `docker.sock`, memory/swap/output caps, host-side timeout, labelled containers and startup reaper. Patch gate rejects edits to tests and CI config, symlinks, traversal, binary patches, mode changes. Returns `patch.diff` and schema-validated `verdict.json`. Tests tagged `windows` run in the Windows lane. *Done when:* a clean machine reproduces a verdict from the recorded digest, and a patch that edits a test to pass is refused. [BO 2.1, A9–A12]
- **2.2 Image matcher.** Record the failing adapter's real upstream URL and commit (no public `ericbn/imha` exists). Tiers: byte-identical, pixel-identical, near-duplicate (perceptual hash), similar (embedding), no match or abstain. Embedding model runs only on hash candidates. Handle EXIF rotation, alpha, animation. *Done when:* precision and recall are reported on 100 positive and 100 hard-negative labelled pairs, thresholds set on a dev split. [BO 2.2, A24]
- **2.3 Video capability.** Shot-boundary split, clip, frame extraction from FFmpeg, PySceneDetect, PyAV, or admit an existing pipeline found in Phase 0. *Done when:* it has its own contract, fixtures, held-out test and admission record. [A2, D4]
- **2.4 GCPU speculative execution engine (Blackwell `sm_120`).**
  - **Bring-Up:** Clone GCPU inside WSL2 ext4 (never `/mnt/c`), compile with CUDA 12.8 for `sm_120`, preserve all source edits as `patches/gcpu-sm120.patch`, and enforce automatic `gcpu → docker` fallback.
  - **Speculative-Only Boundary:** GCPU outputs **never** enter the Store directly (NVPTX CPython diverges on 4/74 benchmark repos; 14/100 candidates pass visible tests while failing hidden tests). Winning diffs are copied out of scratch VRAM and re-verified on host/Docker against sealed held-out verifiers before Ed25519 admission.
  - **Single-GPU Fault-Cascade Guard:** Enforce per-turn kernel timeouts well below 2 seconds (preventing Windows WDDM TDR resets and mitigating Linux Xid 31 MMU faults), run GCPU inside a supervised restartable daemon, and wire `webglcontextrestored` recovery in the shell.
  - **VRAM Guard:** Decline GCPU launches when free VRAM drops below 2.0 GiB.
  - *Done when:* GCPU compiles cleanly for `sm_120`, a speculative candidate is re-verified in Docker before Store admission, and a forced timeout triggers automatic fallback without crashing the shell. [D1, Performance Metrics]
- **Exit gate:** every counted capability has its own contract, fixtures, held-out test and admission record, re-admitted from scratch in a clean store; the code-repair mission works end to end. [A25]

### Phase 3: Level A acceptance *(Timebox: 7 days · Fallback if missed: ship Level A CLI/voice core with 10/12 smoke gate; defer non-blocking B-track polish to Phase 4)*

- **3.1 Routing.** Retained skills and deterministic tools first (zero model calls); then local model; then one hosted fallback with one retry via `httpx` + `tenacity`. No LiteLLM. Each action logs one line: skill/tool, zero-model or model, cost, confidence. Below confidence bar: say so and offer *think hosted, teach me, skip*. Before any hosted call: destination, payload class, estimated cost, against standing rules. *Done when:* LiteLLM is absent from the dependency graph; a `speech` payload is refused egress; the "why" line answers by voice. [BO 3.1, A15, B8, B9, B12]
- **3.2 Baseline voice (CPU-pinned).** Wake word and STOP always on; VAD; ASR; TTS; all on CPU where possible.
  - **Mandatory Pins:** Pin `faster-whisper==1.2.1` with `av<19` (prevents PyAV 19 `metadata_errors` TypeError), cap `cpu_threads` at or below physical cores (prevents container RAM-to-OOM leak), default to `base.en int8`, and implement **caller-side sentence splitting** on 4-thread `sherpa-onnx` Kokoro-82M so first audio lands in ~250 ms rather than blocking on full-paragraph synthesis.
  - *Done when:* STOP by voice and hotkey halts all leases within a measured time, with the camera unplugged, and sentence-split TTS streams without OOM. [B6, B13, B20, B23, X20]
- **3.3 Human-facing layer & Skill Interop.** Build B1, B4, B10, B11, B19, B21, B22 (§5). Standardize promoted skills (B2) and third-party imports on `agentskills.io` `SKILL.md` YAML frontmatter, enforcing isolated per-harness `$ECC_AGENT_DATA_HOME` directories and `ecc-agentshield` pre-import scans. *Done when:* each item's own check passes and one promoted skill validates as `SKILL.md`.
- **3.4 Twelve frozen tasks.** Six video, six isolated code and test, unseen by the agents. Acceptance criteria and hashed manifest committed before the run. Acceptor from a different model family than producer. Each task passes the four verbs (B2). Forced faults: STOP and resume, worker kill, corrupt artifact, bad-candidate rollback, sleep/hibernate mid-lease, Windows Update reboot, Defender quarantine, paths >260 chars, GPU driver reset, model-server crash, Docker not running, disk full, random-moment user STOP. *Done when:* ≥10/12 accepted (≥4/6 per domain); zero hard fails; manifest commit predates first run. [BO 3.2, A13, A26, B2, B6]
- **3.5 Package & U01–U27 Level A Scope.** Archive from tested commit with SHA-256; `uv.lock`; model digests; image digest; no databases or secrets; licence check for every model and dependency; AG-UI 1.0 version pinned with `STATE_SNAPSHOT` resync. Attach a `level_a_u_matrix.md` explicitly mapping which of **U01–U27** (Dec 8 baseline: 0 complete, 23 partial, 2 planned, 2 unknown) are closed by Level A vs deferred to Phase 4–5. *Done when:* installing from the archive into an empty folder runs `doctor` plus one task, `hive export --all` round-trips, and `level_a_u_matrix.md` is committed. [BO 3.3, A28, B17]
- **Exit gate:** 3.1–3.5 pass and the B16 measures are reported.

### Phase 4: learning & crystallization *(Timebox: 7 days · Fallback if missed: stay on deterministic router + B1 episode collection until 100 labelled episodes are reached)*

- **4.1 Prerequisites.** One non-weight promotion through the gate; a written post-mortem of the quarantined router. *Done when:* both are committed. [A7]
- **4.2 Data.** Episodes come from B1. Proposed minimum: 100 labelled routing decisions including 30 "decline" cases, from 5 source groups. *Done when:* the dataset file and its group labels are committed. [BO 4.1, A7]
- **4.3 Train and shadow.** Logistic regression or nearest-centroid on CPU embeddings first; LightGBM later. Versioned weights, reloaded in a fresh process, shadowing the deterministic router. *Done when:* leave-one-group-out results are reproducible from a committed file. [BO 4.2, A7]
- **4.4 Promote.** Only with zero regressions on the frozen set and a wrong-apply rate no worse than the deterministic baseline. A user edit (B11) always overrides. *Done when:* the decision replays from the evaluation file. [BO 4.3, A7]
- **4.5 Weekly capability report.** *Done when:* B18's check passes. [B18]

### Phase 5: models, adapters, native Linux & GenieOS *(Timebox: 14 days · Fallback if missed: keep Ollama + Windows host; ship adapters and `bootc` image as opt-in preview)*

- **5.1 Model seats (16 GB VRAM Roster).** Roles filled by fit trial (`llama.cpp` + `llama-swap` evaluated against Ollama). Measure tokens/sec at 32k, 128k, and 512k context with thinking low/off; cap reasoning tokens; long passes only in idle or night windows.
  - **Evict:** `gpt-oss-20b` (14.9 GiB at 8K breaches the ~14.7 GiB safe ceiling) → on-demand only.
  - **Overnight Dreaming (GCPU agent):** `Qwen3.5-4B Q4_K_M` (3.5 GiB at 8K / 4.3 GiB at 32K; sole tested local GCPU agent fitting 16 GB).
  - **Daily Coexistence Candidate:** `Nanbeige4.2-3B` (looped transformer; self-reported evals—must pass local HIVE Trial) and `ornith-1.5:9b`.
  - **Heavy / 1M-Context / Video (OBS-off only):** `Qwen3.8-27B` for heavy reasoning; `Qwen4-35B-A3B` strictly for 1M-context/video with OBS off (resolve its unlicensed bundled drafter before admission).
  - **Local Memory:** `EmbeddingGemma 2` + `turbovec` for O(1) forgettable deletes.
  - *Done when:* a measured throughput and VRAM table is committed and the scheduler reads it. [BO 5.1, A16, A17, D3]
- **5.2 Adapters.** Ruflo behind HIVE's contracts with a per-app tool allowlist, sandboxed, on a staging memory store. Jev advisory only, behind a timeout, failing closed. AG-UI 1.0 gateway to the shell. Orb state vocabulary (B14). *Done when:* HIVE passes its gate tests with the network unplugged, and no Ruflo tool outside the allowlist is callable. [BO 5.2, A14, A27]
- **5.3 Cutover readiness & Dual-Image Linux OS Pipeline.**
  - **Escape Hatch:** Plain desktop reachable and `hive export --all` proven before any OS move (B17).
  - **Production Image (Fedora `bootc`):** Multi-stage Containerfile—compile GCPU in a CUDA 12.8 `devel` stage (~3.5–4.5 GB) and copy only compiled binaries plus lean CUDA `runtime` (~500 MB) into the final atomic `bootc` image.
  - **Offline Verification Rule:** Enforce `sigstoreSigned` with `exactRepository` in `containers-policy.json` (required for `dir:`/`oci:` offline mirrors).
  - **Stateless CI / Verifier Base (Debian `live-build`):** Retain SquashFS + `toram` + `dm-verity` diskless KVM images strictly for sealed-verifier CI runs and destructive testing.
  - **Desktop Automation:** Activate `computer-use-linux` (Wayland/PipeWire + AT-SPI with input lease) only after bare-metal Linux cutover.
  - *Done when:* the `bootc` image boots cleanly, offline cosign verification passes, plain desktop is reachable, and HIVE stops cleanly with no child service left. [D8, B17]
- **5.4 AVSR and sensors.** §6, after native Linux. Room-sensor pipeline (`LSL`, `MCAP`, `SHT45`, `MOT0100`) and HEXE rover telemetry stay isolated and opt-in. All under B15. *Done when:* §6's gates pass. [BO 5.3, AVSR]

---

## 5. Human-facing track

Ranked by return. **Tag** gives v2's principle label and the UX section. Labels: CT Capability Transfer · RL Radical Legibility and Override · BP Biological Pacing · LS Local-First Sovereignty · GE Graceful Exit.

| # | Item | Tag | Done when |
|---|---|---|---|
| B1 | Every accept, reject, edit and undo is logged as a signed, user-origin episode with task, capability and edit diff | CT | 20 consecutive tasks yield 20 episodes with no extra user action |
| B2 | Acceptance needs four verbs: do it, show me, teach me, make reusable (skill draft as `SKILL.md` plus plain-English `how_it_works.md`) | CT · UX §2 | Verdict has four booleans per task; each promoted skill ships both files |
| B19 | Scaffold by default. The ladder proposes promotion to an acting level; the user grants it | RL · UX §2 | No capability reaches "act" without a recorded user grant |
| B3 | `hive doctor --inventory` replaces manual Phase 0 and updates `CURRENT_STATE.md` | RL | Phase 0 needs no terminal |
| B4 | Needs-you queue with non-acting default and expiry; quiet hours; one digest on return with at most three decisions | BP · UX §5 | A mission with an unanswered question finishes its other steps without interrupting focus |
| B5 | Trust ladder per capability per store: observe, propose, act with undo, act; automatic demotion on one bad outcome | RL | A rejected output demotes its capability with no user action |
| B6 | Universal STOP (wake word and hotkey) and one-step undo | RL | Random-moment STOP in the fault suite leaves zero partial writes |
| B23 | Any input can issue any command, STOP included: voice, soft speech, gesture, touch, keyboard. No mode lock | RL · UX §6 | Each acceptance command is issued once per available modality |
| B7 | Broker yields to the user's foreground GPU work; heavy runs only in idle or night windows | BP | Foreground frame pacing unchanged with HIVE running |
| B8 | One-line "why" on every action | RL · UX §3 | Asked by voice, the last action's why is spoken |
| B9 | Egress and spend consent; readable log of everything that left the machine | LS | The log is empty after a session with hosted calls disabled |
| B20 | Assistive overrides from first boot: high-contrast scaling, full voice I/O, TTS and STT, with no camera needed | RL · UX §6 | A fresh install completes one task by voice alone and one at high contrast |
| B10 | Plain-file preference store read by routing and formatting | CT | Two acceptance tasks reflect a stored preference |
| B11 | Skills, `tools.yaml`, `apps.yaml` and preferences are hand-editable, validated and hot-reloaded; edits are signed, reversible, and override learned weights | RL · UX §3 | An invalid edit yields a plain-language error and no state change |
| B12 | Graceful decline with three options | CT | A below-bar request produces the offer, not an attempt |
| B13 | Every confirmation is answerable by voice or one gesture | RL | Level A completes with zero terminal steps |
| B21 | Calm surface: needs-you is a state, not a badge; no counters, feeds or streak mechanics | BP · UX §5 | UI review finds no numeric badge and no unprompted non-urgent interruption |
| B22 | Inspect layer: one gesture from any action to its routing, pipeline and settings. Progressive disclosure is bypassable | RL · UX §3 | From three sample actions, routing is reachable in one step |
| B14 | Orb maps events to at most seven states: idle, listening, thinking, working, needs-you, blocked, done or error. Reduced motion honoured. No rendering when hidden | BP | Hidden shell uses no measurable GPU; reduced-motion mode shows each state without animation |
| B15 | Sensor contract for face and mouth camera, microphone, hand and pose, room sensors: opt-in each, visible indicator, RAM only, retention window, one kill switch, never in hosted calls, nothing kept from non-locked speakers | LS · UX §4 | With the switch off no sensor process runs; a file-write and socket audit of the sensor daemon is clean |
| B16 | Measures: interventions per mission, time to first useful output, acceptance rate, undo rate, interruptions per day, zero-model replay share | RL | All six appear in the Phase 3 gate report |
| B17 | Escape hatch: plain desktop always reachable; `hive export --all` to open formats; no service outlives HIVE | GE | Export round-trips; after stop, no HIVE child process remains |
| B18 | Weekly report: learned, now zero-model, retired | CT | Fits in under a minute of speech |

---

## 6. AVSR component & Pixel 10 companion

### 6.1 AVSR component (Phase 5.4, opt-in)

**Needs first:** native Linux (D8), VRAM broker (1.5), AG-UI gateway (5.2), baseline voice (3.2), sensor contract (B15).

**Kept from the AVSR file**
- Daemon `genie-avsr-d`, C++ or Rust, ONNX Runtime.
- Capture: camera at 640×480 or 1280×720, 30 to 60 FPS; microphone at 16 kHz mono 16-bit, 20 ms windows, 10 ms hop. Both stamped with `CLOCK_MONOTONIC`; alignment within 20 ms; per-device offset.
- Vision: Face Landmarker (478 landmarks, 52 blendshapes, head pose); similarity-aligned 96×96 mouth crop; kinematic vector (aperture from landmarks 13 and 14, width from 61 and 291, velocity, acceleration).
- Speaker lock: light active-speaker model on a 0.5 s window; lock when probability exceeds 0.75 and yaw is within ±35°.
- Enhancement: visual-conditioned mask on the noisy spectrogram.
- Mode A, soft speech (`soft_speech_avsr`): fused audio-visual decoder, partial results every 100 to 200 ms.
- Mode B, silent: closed-vocabulary command classifier on blendshapes plus kinematics (`hive`, `open`, `cancel`, `send`, `focus`, `back`); open-vocabulary lip reading returns an N-best list for HIVE to rescore locally.
- Power states: Dormant 5 FPS, Attentive 30, Active 60.
- Fallbacks: landmark confidence under 0.5 or an occluded mouth → audio-only (§7 baseline stack).

**Required changes (1–17):** Identical to `v3` (add `asr_confidence`; local-only rescoring; Unix socket → HIVE → AG-UI; single GPU provider + broker lease; always-on wake word/STOP; post-enhancement SNR routing; 3 s lip/speech exit; hand-raise lease guard; transcript visibility setting; opt-in Dormant + bystander rule; licence check before download; reduced-motion lock feedback).

**Gates (all numbers are proposed targets, to be measured on your own recordings)**
- Silent commands: ≥95% correct over 6 commands × 50 repetitions; zero false triggers in 30 minutes of talking, eating and yawning.
- Speaker lock: zero locks onto a second person in 20 two-speaker trials.
- Isolation: measured dB of suppression with a second talker, reported, not assumed.
- Latency: measured end of word to intent, and start of speech to lock.
- VRAM: pipeline peak recorded and leased; hot model not evicted by Dormant or Attentive.
- Privacy: no file writes and no network sockets from daemon; kill switch stops camera within 1 s; indicator visible in every active state.
- Accessibility: every acceptance command completes with camera off.

### 6.2 Pixel 10 Thin-Companion & Hardware Guardrails

- **Hub-and-Spoke Topology:** The desktop workstation hosts HIVE, GCPU, Docker, and local models. Pixel 10 operates strictly as a thin WebGL2 spatial controller and sensor edge over **MCP Streamable HTTP** and **AG-UI SSE/WebSockets**.
- **PowerVR DXT-48-1536 Protections:** Inspect `unmaskedRenderer` at shell boot. When PowerVR is detected:
  - **Disable WebGL2 shadow maps** (prevents the ~4/5 launch context-loss bug).
  - **Disable `glCopyBufferSubData`**.
  - Keep **WebGPU deferred** (blocklisted on PowerVR).
- **Mobile Vision Throttling:** Throttle MyR5 `PoseLandmarker` to **10 FPS** (3× compute reduction, sufficient for rep tracking) or evaluate MoveNet Lightning for mobile web.
- **Offline Integrity Gate:** CI build gate must grep the shell bundle and confirm **zero runtime fetches** from `storage.googleapis.com`, `cdn.jsdelivr.net`, or `unpkg.com`.

---

## 7. Third-party stack

| Layer | Stack | Supports | Licence & Pin Notes |
|---|---|---|---|
| Packaging | `uv`, `ruff`, `pytest` | A11, A15, A21, A28 | Apache-2.0 / MIT |
| Contracts & Protocols | `Pydantic` v2, `jsonschema`, MCP 2026-07-28, AG-UI 1.0, A2UI 1.0 | A11, A13, A28, B3, B11 | MIT / Apache-2.0 |
| Model serving | Ollama through Phase 3; `llama.cpp` + `llama-swap` in Phase 5 fit trial | A16, A17, D12 | MIT |
| Speculative Execution | GCPU (CUDA 12.8, `sm_120`, WSL2 ext4 / Fedora `bootc`) | D1, Phase 2.4 | Maintain `patches/gcpu-sm120.patch` |
| Telemetry | `nvidia-ml-py` (device-wide), Windows GPU counters or DXGI (per process), `psutil`, `pywin32` | A16, B7 | `pynvml` package is deprecated: confirmed |
| Hosted fallback | `httpx`, `tenacity` | A14, A15, A20, B9 | BSD-3 / Apache-2.0 |
| Crypto, store, backup | `cryptography` or `PyNaCl`, stdlib `sqlite3`, `restic`, `turbovec` | A4, A5, A8, A19 | Apache-2.0 / BSD |
| Sandbox & OS | Docker/Podman (`gVisor`/`bubblewrap`); Fedora `bootc` (prod); Debian `live-build` (CI verifier) | A9–A12, A27, D8 | Apache-2.0 / LGPL / GPL |
| Baseline voice | `openWakeWord`, `silero-vad`, `faster-whisper==1.2.1` (`av<19`), `sherpa-onnx` Kokoro-82M | B6, B13, B20 | **openWakeWord stock models are CC BY-NC-SA 4.0: train your own STOP word.** Piper is GPL-3.0 (keep out or out-of-process) |
| Video | `FFmpeg`, `PySceneDetect`, `PyAV` (`<19` where shared with faster-whisper) | A2 | **FFmpeg is LGPL, or GPL depending on build** |
| Image | `Pillow`, `ImageHash` or `imagededup`, `open-clip-torch` | A24 | Apache-2.0 / BSD / MIT |
| Ranker & Skills | `scikit-learn`, `fastembed`, `agentskills.io` (`SKILL.md`), `ecc-agentshield` | A7, B1, B2, B12 | BSD-3 / Apache-2.0 |
| Logs and reload | `structlog`, `watchfiles`, OpenTelemetry SDK | B8, B11, B16 | MIT / Apache-2.0 |
| AVSR (pending §6 gates) | MediaPipe Face Landmarker, ONNX Runtime, active-speaker, enhancement, AV decoder | §6 | MediaPipe Apache-2.0; ONNX Runtime MIT; **every model unchecked. AV-HuBERT: custom Meta agreement. Auto-AVSR: check LRS2/LRS3 terms** |

---

## 8. Phase 0 script (v3/v4)

**Not run and not parsed.** Have an agent dry-run it in PowerShell 7. Reads existing folders, writes one report folder under the user profile, opens no database.

```powershell
# HIVE Phase 0 inventory (v4). Reads existing folders only; writes one new report folder.
$ErrorActionPreference = 'Continue'
$env:GIT_OPTIONAL_LOCKS = '0'    # stops `git status` from rewriting .git/index
$env:WSL_UTF8 = '1'              # makes wsl.exe emit UTF-8 instead of UTF-16
$out = Join-Path $env:USERPROFILE ("hive-inventory\" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $out -Force | Out-Null

$known = @(
  'C:\hive-work\cmp', 'C:\hive-work\demo\c5d', 'D:\Repos\hive-ai', 'D:\.swarm\memory.db',
  'D:\Repos\laya', 'D:\Repos\starnet-hub', 'D:\Tools\studio-brain', 'D:\MBS Pages',
  'D:\Bestiary-Studio', 'D:\MOM Rig'
)
$anchors = @('4f28035', 'a44fd84')
$roots = @('C:\hive-work', 'D:\Repos', 'D:\Tools', (Join-Path $env:USERPROFILE 'Documents')) |
  Where-Object { Test-Path -LiteralPath $_ }
$skip = '\\(node_modules|\.venv|\.git|site-packages)\\'

function Redact-Secrets([string]$text) {
  if (-not $text) { return $text }
  $text -replace '(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*\S+', '$1=[REDACTED]' `
        -replace 'sk-[A-Za-z0-9_-]{16,}', '[REDACTED_KEY]'
}

# 1. Known paths
$paths = foreach ($p in $known) {
  $i = Get-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue
  [PSCustomObject]@{ Path = $p; Exists = [bool]$i; LastWrite = $i.LastWriteTime }
}
$paths | Export-Csv (Join-Path $out 'paths.csv') -NoTypeInformation
$paths | Format-Table -AutoSize

# 2. Every checkout of the HIVE source tree, including forgotten ones
$srcDirs = foreach ($r in $roots) {
  Get-ChildItem -LiteralPath $r -Directory -Recurse -Filter 'hive' -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -match '\\src\\hive$' -and $_.FullName -notmatch $skip }
}
$found = $srcDirs | ForEach-Object { git -C $_.FullName rev-parse --show-toplevel 2>$null }
$repos = @($known) + @($found) |
  Where-Object { $_ -and (Test-Path -LiteralPath "$_\.git") } |
  ForEach-Object { (Get-Item -LiteralPath $_ -Force).FullName } | Sort-Object -Unique

# 3. Git state per repo, including anchor comparison
$git = foreach ($p in $repos) {
  $anc = foreach ($a in $anchors) {
    git -C $p cat-file -e "$a^{commit}" 2>$null
    $has = ($LASTEXITCODE -eq 0); $inHead = $false
    if ($has) { git -C $p merge-base --is-ancestor $a HEAD 2>$null; $inHead = ($LASTEXITCODE -eq 0) }
    "$a present=$has headContainsIt=$inHead"
  }
  git -C $p status --porcelain 2>$null |
    Set-Content (Join-Path $out ('status-' + ($p -replace '[\\/: ]', '_') + '.txt'))
  [PSCustomObject]@{
    Repo       = $p
    Branch     = (git -C $p branch --show-current 2>$null)
    Head       = (git -C $p log -1 --format='%h %cI %s' 2>$null)
    DirtyFiles = @(git -C $p status --porcelain 2>$null).Count
    Stashes    = @(git -C $p stash list 2>$null).Count
    Unpushed   = @(git -C $p log --branches --not --remotes --oneline 2>$null).Count
    Worktrees  = @(git -C $p worktree list --porcelain 2>$null | Select-String '^worktree ').Count
    Remotes    = (@(git -C $p remote 2>$null) -join ',')
    Anchors    = ($anc -join '; ')
  }
}
$git | Export-Csv (Join-Path $out 'git.csv') -NoTypeInformation
$git | Format-List

# 4. Design docs, status files and stray patches (Phase 1 needs the 18/18 patch)
$patterns = @('*HIVE*.md', 'CURRENT_STATE.md', 'CURRENT_STATUS.json', '*.patch', '*.diff')
$files = foreach ($r in $roots) {
  foreach ($pat in $patterns) {
    Get-ChildItem -LiteralPath $r -File -Recurse -Filter $pat -ErrorAction SilentlyContinue |
      Where-Object { $_.FullName -notmatch $skip }
  }
}
$files | Sort-Object FullName -Unique | Sort-Object LastWriteTime -Descending |
  Select-Object FullName, LastWriteTime, Length |
  Export-Csv (Join-Path $out 'docs-and-patches.csv') -NoTypeInformation

# 5. Runtime: separates "not installed" from "installed but failed"
function Probe([string]$exe, [string[]]$argv) {
  if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return 'NOT INSTALLED' }
  $o = (& $exe @argv 2>&1 | Out-String).Trim()
  $code = $LASTEXITCODE
  $o = Redact-Secrets $o
  if ($code -ne 0) { return "INSTALLED BUT FAILED (exit $code): $o" }
  $o
}

# Per-process GPU memory. nvidia-smi cannot report this under the Windows driver model.
function Get-GpuConsumers {
  $s = (Get-Counter '\GPU Process Memory(*)\Dedicated Usage' -ErrorAction SilentlyContinue).CounterSamples
  if (-not $s) { return 'UNAVAILABLE' }
  ($s | Where-Object { $_.CookedValue -gt 200MB } | Sort-Object CookedValue -Descending |
    Select-Object -First 8 | ForEach-Object {
      $procId = [int](($_.InstanceName -split '_')[1])
      $name = (Get-Process -Id $procId -ErrorAction SilentlyContinue).ProcessName
      "${name}(${procId})=$([math]::Round($_.CookedValue / 1MB))MB"
    }) -join '; '
}

$runtime = [ordered]@{
  git             = Probe 'git' @('--version')
  uv              = Probe 'uv' @('--version')
  python_312      = Probe 'uv' @('python', 'find', '3.12')
  python_launcher = Probe 'py' @('-0p')
  python_on_path  = Probe 'python' @('--version')
  wsl_distros     = Probe 'wsl' @('--list', '--verbose')
  wsl_ext4_free   = Probe 'wsl' @('-e', 'df', '-h', '/')     # starts the default distro if it is stopped
  ollama_models   = Probe 'ollama' @('list')
  ollama_loaded   = Probe 'ollama' @('ps')
  llama_server    = Probe 'llama-server' @('--version')
  docker          = Probe 'docker' @('info', '--format', '{{.ServerVersion}} {{.OSType}}')
  restic          = Probe 'restic' @('version')
  ffmpeg          = ((Probe 'ffmpeg' @('-version')) -split "`n")[0]
  gpu             = Probe 'nvidia-smi' @('--query-gpu=name,memory.total,memory.used,memory.free', '--format=csv,noheader')
  gpu_consumers   = Get-GpuConsumers
  disk_free_gb    = (Get-PSDrive -PSProvider FileSystem |
                      ForEach-Object { "$($_.Name)=$([math]::Round($_.Free / 1GB))" }) -join ' '
}
$runtime | ConvertTo-Json | Set-Content (Join-Path $out 'runtime.json')
$runtime
Write-Host "Report written to $out. Never paste .env files into agent chats."
```

---

## 9. What is verified

**Scratch environment checks (2026-12-18):** Carried forward from `v3` (`GIT_OPTIONAL_LOCKS=0`, `git worktree add`, anchor commands, `*` sentinel vs NULL in SQLite UNIQUE, WAL sidecar files, and `BEGIN IMMEDIATE` + UNIQUE `prev_hash` 200/200 zero-fork ledger test).

**Checked against live sources (updated for `v4`)**

| Claim | Status |
|---|---|
| Stock WSL2 kernel lacks V4L2 and UVC drivers | Confirmed |
| Per-process GPU memory unavailable to nvidia-smi and NVML under WDDM | Confirmed |
| `WSL_UTF8=1` fixes `wsl.exe` output encoding | Confirmed |
| `pynvml` package deprecated in favour of `nvidia-ml-py` | Confirmed |
| `kokoro` PyPI release requires Python <3.13 | Supported by May 2026 packager check; upstream relaxed in source |
| `imagededup` Python 3.12 cap | **Closed in v4:** PyPI metadata says `Requires: Python >=3.9` (no hard upper cap), but classifiers stop at 3.12 and its Cython extension (`brute_force_cython_ext`) has documented Windows build failures on newer Python versions. Pinning 3.12 remains justified. |
| `openWakeWord` stock models & "~2% CPU" claim | **Closed in v4:** Stock weights confirmed `CC-BY-NC-SA 4.0`. No official single-core desktop CPU percentage is published; author cites 15–20 models real-time on one Raspberry Pi 3 core. |
| Public `ericbn/imha` repo | **Closed in v4:** Confirmed nonexistent publicly; extract real upstream URL/commit from local repo in Phase 0. |
| `faster-whisper` + PyAV 19 crash | Confirmed: pin `faster-whisper==1.2.1` and `av<19`. |
| FFmpeg licence | Confirmed: LGPL 2.1+, GPL if GPL parts enabled |
| AV-HuBERT licence | Confirmed: custom Meta agreement (terms not reviewed) |
| "348/348" shell tests | Found in Dec 17 Performance doc, qualified "under software rendering" |
| OBS dropped; glyph-only frozen | Direct conflict between Dec 17 chat rulings and Dec 17 Drive docs (`D7`, `D9` open) |
| Harmonia's five principles | No source text found (`X10` open) |

**Unmeasured / Assumed until Phase 1–2 telemetry:** RTX 5070 Ti GCPU speedups (7.5×–14.9× WSL2; 8.5×–17.8× Linux), GCPU 1.5 GiB sandbox footprint, 12–18 month 71% zero-model crystallization rate, live CPU voice turn-to-audio latency, and the failing 92/93 MyR5 test name.

**Not run:** §8 Phase 0 script. Nothing here touched your machine or repos.

---

## 10. Coverage map

| Source | Now in |
|---|---|
| `v3` §1–§10 (BO, v1, v2, UX, AVSR) | Preserved across §1–§10 |
| *GenieOS Performance Metrics and Strategy* (Dec 17) | §4 (1.5 VRAM baseline, 2.4 GCPU `sm_120`, 5.1 model roster, 5.3 Fedora `bootc` + Debian `live-build`), §2 (D1, D7, D8) |
| *HexGenieOS Deep Audit and Redesign* (Dec 17) | §4 (2.0b App Forge `apps.yaml`, MCP 2026-07-28, A2UI 1.0, MCP Apps; 3.2 CPU voice pins; 3.3 `SKILL.md`), §6.2 (Pixel 10 PowerVR guards), §2 (D9) |
| Dec 18 Branding & Community Packs | §2 (D13, X51), §3 (Rule 2 Exemption Clause) |