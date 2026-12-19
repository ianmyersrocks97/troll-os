# Level-A Packaging Checklist, §4.1 Post-Mortem, and GCPU Source Audit

**Date:** 2026-12-18  
**Branch / Base HEAD:** `hx/unified-v3` @ `b3de720dfb280a9bcd1e8c8e0c39170c00a52f48` (Focus 11 Waves 1–3 `b3de720`; Focus 10 `5f3d74e` / `e4e8935` / `6a5b756`; Focus 9 `a26e34f` / `b2c7a7a`; Focus 8 `3cff45e` / `cf44e69`)  
**Spec Authority:** `docs/genesis-1217/v2/HIVE_GenieOS_Consolidated_Spec_v4.md` (§3.5, §4.1, §2.4) & `docs/genesis-1217/v2/OWNER_SETTINGS.md` (`D1`, `D10`, `D13`, `X51`, `3.1`)  
**Companion Matrix:** `docs/genesis-1217/v2/level_a_u_matrix.md`

---

## 1. Spec v4 §4.1 Prerequisite: Quarantined Router & Fixture-Locked Stubs Post-Mortem + First Non-Weight Promotion

Spec v4 §4.1 requires two committed prerequisites before Phase 4 learned-router training (`4.2–4.4`): (a) a written, evidence-cited post-mortem of the historical quarantined router and fixture-locked stubs, and (b) one verified non-weight promotion through the sealed gate.

### 1.1 Historical Quarantined Router Post-Mortem (`Candidate P2`, `v0.1`–`v0.4.0.dev1`)

Primary evidence resides in `D:\Repos\hive-ai\docs\`:
- `CURRENT_STATE.md`
- `ADAPTIVE_V02.md`
- `V03_FOUNDATION.md`
- `P2_EXACT_TOOL.md`
- `MASTER_SEQUENCING_PATCH_20261123.md`
- `adr-hive-unified-integration.md`
- `D:\Repos\hive-ai\build\unified-v4-20261208\FINAL_RUNTIME_HANDOFF.md` & `final-runtime-handoff.json`

#### Chronological Failure & Quarantine Record

1. **v0.1 Synthetic Campaign & First Quarantine Recommendation (2026-11-20, `CURRENT_STATE.md:345–364`):**
   - Executed 108 local Ollama (`myr5-hold-local:latest`, Qwen 9B Q4_K_M, digest `a4564677…50c`) calls across 18 dev / 12 validation / 24 held-out tasks (162 observations).
   - Held-out replay scores: fixed direct `12/24`, random `16/24`, greedy/UCB `23/24`, deterministic tool and fixed team `24/24`.
   - Independent Grok experiment review recommended **QUARANTINE**: the six synthetic families were correlated, the deterministic tool baseline already saturated at `24/24`, and UCB's exploration bonus was not separated from greedy selection. No champion was installed.
2. **v0.2 & v0.3 E0 Adaptive Runs (2026-11-21, `ADAPTIVE_V02.md:11–65`, `V03_FOUNDATION.md:64–108`):**
   - 30 real local calls (`d8a941b2f587` and E0): direct `3/6`, learned greedy router `5/6`, fixed model-plus-tool `4/6` (rejected for a critical regression), deterministic tools `6/6`.
   - E0 exposed two integrity/observability defects: (i) stale top-level `status.stop_reason=kill switch` after completion (`COMPLETED_WITH_STATUS_OBSERVABILITY_DEFECT`), and (ii) historical code-repair tasks exposed `fixture_outputs` in requests (`V03_FOUNDATION.md:102–104`), invalidating evaluator isolation for those tasks.
3. **v0.3.0.dev3 Regression on Live Feedback (2026-11-21, `CURRENT_STATE.md:213–236`):**
   - Under frozen commit `28239aba…4308`, verified feedback switched an experimental candidate from the deterministic tool to an untried local model route on a separate file-size inventory task.
   - The candidate returned `42,073` bytes against the exact total of `41,907` bytes while all three fixed controls selected the deterministic tool and passed. The candidate was **REJECTED** for a critical inventory regression and governing policy `P0` remained untouched.
4. **Candidate P2 Quarantine Lock-In (`0.3.0.dev5` / `0.3.0.dev6` / `0.4.0.dev1`, `P2_EXACT_TOOL.md:1–116`, `CURRENT_STATE.md:3–105`, `MASTER_SEQUENCING_PATCH_20261123.md:46,112`, `adr-hive-unified-integration.md:93`):**
   - `P2` (`Policy(version=3)` in `0.3.0.dev5` `5719c4ac…`, `Policy(version=4)` in `0.3.0.dev6` `f3d7e556…`) enforced deterministic-tool-only eligibility for exact categories (abstaining rather than falling back to a model) and partitioned verified feedback.
   - In matched 6-task comparisons across three arms (strongest deterministic tool, learning-disabled controller, `P2` v4), all 18 runs passed with **quality delta zero** (`CURRENT_STATE.md:59–62`); candidate gain was rejected.
   - `P2` stayed permanently opt-in and quarantined (`P2_SAFETY_VERIFIED_QUARANTINED`), with `P0` governing and `Checkpoints.promote` intentionally having no production caller in `src/` (`adr-hive-unified-integration.md:93`).
   - A later Dec 8 independent review (`D:\Repos\hive-ai\build\unified-v4-20261208\FINAL_RUNTIME_HANDOFF.md:40,44`) additionally uncovered P1/P2 retained-report authentication & cumulative-effort gaps in `selection_pipeline.py` / `pantheon_selection_bridge.py` (`3 pass / 7 fail` initially), which were repaired and accepted (`21/21` in `SELECTION_REPAIR_RECHECK.md`) while retaining three P3 concurrency/trust notes.

#### Root Causes & Design Fixes Carried Into Level-A / Phase 4

| Root Cause Observed in Receipts | Remediation Enforced in Current Stack |
|---|---|
| Correlated synthetic benchmarks where deterministic tools already hit `24/24` / `6/6`, leaving zero headroom to prove routing gain | Spec v4 §3.4 / §4.2 requires unseen, independently authored task suites (`evals/level_a_manifest.json`) and `>=100` real user B1 episodes across 5 distinct source groups including `>=30` decline cases before Phase 4 router training. |
| Exploratory feedback routed an exact-computation task away from a deterministic tool onto an untried model (`42,073` vs `41,907`) | Deterministic tools and admitted zero-model skills execute strictly first (Tier 0 in `scaffold/v4_runtime/router.py`, Focus 8 Lane 1); exact categories never fall back to an unverified model (`P2` lesson preserved). |
| Evaluator leakage (`fixture_outputs` in E0) and unauthenticated retained reports (Dec 8 P1/P2) | Strict SHA-256 `SealedHoldout` isolation with no case accessor (`scaffold/learning/recursive_loop.py`), external holdout root outside the repo (`D:\hive-holdout\level-a-v1\`), and Ed25519 signing on promotions and speculative scratch admissions (`ExecutionEngine.admit`). |
| Missing user-grant boundary for promotion (`D10` / `X05`) | Coordinator never auto-promotes acting capabilities; promotions require explicit Ed25519 user-signed grant envelopes (`OWNER_SETTINGS.md:114`), while demotion stays automatic (`TrustRegistry`). |

---

### 1.2 Audit of Historical Fixture-Locked Stubs & Narrow Scopes

Verified directly from source files in `D:\hive-work\unified-v3` and `D:\Repos\hive-ai`:

| Artifact | Verified Scope / Limitation (Cited) | Current Disposition |
|---|---|---|
| `ops/g1_worker_completion.cs` (lines `1–3`, `232–277`) | C# P/Invoke wrapper pinned to `ggml-org/llama.cpp b12977` (`1579b025…`). Explicitly declares *"Closed JSON choice decoder for the reviewed Notes fixtures only"*: hardcoded to `route == 1 \|\| route == 2`, exact vocabularies (`166144` / `201088`), `count == 9 \|\| count == 27` fixed prefix-trie branches, CPU-only (`llama_supports_gpu_offload() == 0`). Cannot generate open-ended free text (`docs/genesis-1217/v2/HexGenieOS-Unified-Build-Plan-v3.md:91`). | Preserved untouched under `ops/` as historical G1 evidence; superseded for general inference by direct loopback serving (`llama-swap :8080`, `Strata :8081`, `LM Studio :1234`, `Ollama :11434`) via `scaffold/v4_runtime/router.py` (Focus 8 Lane 1). |
| `D:\Repos\hive-ai\src\hive\pantheon_runtime.py` (lines `14–20`, `45–47`, `70–87`, `145–161`) | Bounded deterministic bridge strictly limited to `RCP01`/`RCP02`, topology `RULES`, `0` models, risk `R1`, modes `duty`/`practice`, and `site.audit`/`site.preview` plus 6 deterministic operators (`arith`, `pyast`, `lexrank`, `fields`, `contradict`, `docparse`). Explicitly refuses `hive.goal` (`planner_unsupported`), `speech.transcribe` (`sense_unsupported`), `RCP03..RCP10`, `dream`/`experiment`/`stress`/`training`, and `R2`/`R3`; capability qualification remains `UNKNOWN`. | Retained clean in `D:\Repos\hive-ai` (`c199c54`); extended at the HexGenieOS layer by Focus 2–7 Coordinator, `scaffold/v4_*`, `scaffold/stage6/`, `scaffold/voice/`, `scaffold/docs_pipeline/`, `scaffold/audio_pipeline/`, `scaffold/adapters_factory/`, and `scaffold/learning/`. |
| `scaffold/runner/pantheon_learning.py` & `docs/PANTHEON_LEARNING.md` | Disposable W28 CPU replay (`w28-replay-v1`, 30 retained + 1 hardcoded discovery `FAILURE` + 2 `PROBES` = 33 line-pair tuples, `3.8048 ms` total) exploring only two closed settings `("index", "iso-or-slash")`, zero model calls, `promoted=False`, `independent_verdict=None`. | Historical synthetic replay retained; superseded for Rank 6 recursive learning by `scaffold/learning/recursive_loop.py` (Focus 5). |
| `scaffold/runner/pantheon_memory.py` (lines `1–42`) | *"HI-03 synthetic swatches only"*; fixture-locked (`require(key in FIXTURES and claim == FIXTURES[key])`), no personal corpus or general write API. | Superseded in Focus 3 by encrypted SQLCipher + AES-GCM `MemoryStore` (`D:\Repos\hive-ai\src\hive\{encrypted_sqlite,storage,memory_store}.py`, FTS5 + `sqlite-vec`, Rank 5 `repeatably verified`). |
| `reports/W26_QUARANTINE.md` (`scaffold/runner/skill_quarantine.py`) | Offline W11 synthetic skill-preview withdrawal trial (`48` ops max, `586`-byte inventory, local ephemeral Ed25519 key); skill installation, publication, promotion, live accounting, real pack signing, and cosign verification are explicitly `NOT_RUN`. | Historical evidence retained; Focus 5 added real read-only 19-pack `SKILL.md` loader + `TransactionalPatchEngine` (`scaffold/adapters_factory/code_and_skills.py`) and Focus 7 added `scaffold/v4_runtime/patch_gate.py`. |
| `scaffold/runner/genie_notes.py`, `scaffold/creative/adapters.py`, `docs/PANTHEON_DEERFLOW.md` | Documented in `HexGenieOS-Unified-Build-Plan-v3.md:92–96` as hardcoded/static fixtures (`PAIRS = ("harbor", "orchard", "atlas")`, `deadline.blend`, `notes.mp4`, static review only). | Superseded in Focus 3–5 by fixture-free `scaffold/docs_pipeline/`, `scaffold/audio_pipeline/`, and `scaffold/adapters_factory/`. |

---

### 1.3 First Non-Weight Promotion Summary (`scaffold/learning/recursive_loop.py`)

Verified in Focus 5 (`receipts/FOCUS5-SANDBOX-FACTORY-LEARNING.yaml`, `CAPABILITY_LEDGER.md` Rank 6 `demonstrated`, `scaffold/learning/test_learning_and_tutor.py` `45/45` passing, plus `/api/learning/{optimize,rollback}` and live Chrome `focus5.browser.test.mjs`):

- **Non-Weight Search Space (`recursive_loop.py:136–200`):** Immutable JSON-serializable `Recipe` combining deterministic text primitives (`nfkc`, `strip`, `collapse_ws`, `strip_punct`, `thousands`, `digits_only`, `underscore`, `date`, `case`, `lookup_support`) plus a mined token `lookup` map. Zero model weight edits, zero LLM/cloud imports (`test_charter_annotations_and_no_model_or_cloud_imports`), `DATA_CLASS_MAX = "P0"`, `HANDSFREE_LEVEL = "H3"`, local-only `check_egress(..., is_local=True)` asserted at construction.
- **Dev-Only Optimization & Tamper-Evident `SealedHoldout` (`recursive_loop.py:210–307`):**
  - `split_corrections()` splits each domain deterministically by `SHA-256(domain + "\0" + input)` (`holdout_fraction=0.34`, `min_holdout=3`, `min_dev=3`).
  - `SealedHoldout` seals sorted `(input, expected)` pairs with SHA-256 (`self.seal`), exposes **no** case accessor, re-verifies `self._digest() == self.seal` on every `.score()` call (raising `PermissionError` on tampering), and is **never passed** to `optimize_recipe()`.
  - `optimize_recipe()` runs `optuna==5.1.0` `TPESampler` strictly on `dev` with complexity (`-0.002 * r.complexity()`) and lookup-memorization (`-0.25 * len(r.lookup) / len(pairs)`) penalties.
- **Ed25519 Signing, Canonical HIVE Lineage, and Automatic Rollback (`recursive_loop.py:314–491`):**
  - `RecursiveLearner` pins one Ed25519 public key per domain inside canonical `hive.storage.Store` and registers every baseline and candidate in `hive.lineage` with its `recipe_sha256`, `parent`, `holdout_seal`, scores, and Ed25519 signature.
  - `consider()` evaluates both the verified incumbent and the candidate on the **same** `SealedHoldout`. Provisional activation proceeds to `ACCEPTED` (`promoted`) only when `cand_score > inc_score` and `cand_score >= pass_threshold` (`0.8`); any regression (`cand_score + tolerance < inc_score`) or sub-threshold score pops the candidate automatically (`REJECTED`, `rolled_back`) and restores the prior signed incumbent. `recipe()` also auto-rolls back any tampered incumbent whose signature or hash fails verification, and `recheck()` rolls back an active incumbent that regresses on a newer sealed holdout.
- **Honest Scope Boundary:** Verified across four seeded unseen-generator domains (`dates`, `names`, `amounts`, `streets`) with `0` model calls and `0` network access (`FOCUS5-SANDBOX-FACTORY-LEARNING.yaml`). This fulfills the §4.1 prerequisite for a gated non-weight promotion & rollback path; Phase 4 (`4.2–4.4`) learned-router training over `>=100` real user B1 episodes across 5 source groups remains gated for Phase 4.

---

## 2. Spec v4 §3.5 Packaging & Supply-Chain Checklist

| Requirement (Spec v4 §3.5 / Owner Rulings) | Status | Verified Artifacts, Digests & Gaps |
|---|---|---|
| **Zero LiteLLM (`Owner Ruling 3.1`)** | **Verified (Focus 8 Wave 3 — `3cff45e`)** | `OWNER_SETTINGS.md:117` formally retires host LiteLLM (`:4000`). Zero `scaffold/v4_*`, `scaffold/stage6/`, active `scaffold/`, or Debian 13 `vendor-wheels.lock.json` (`17` wheels) import `litellm`. Focus 8 Lane 1 introduced direct `httpx` + `tenacity` loopback routing (`scaffold/v4_runtime/router.py` -> `:8080`, `:8081`, `:1234`, `:11434`), retired `launch_gateway.py` `:4000`, and updated `g1_live_llm.py` & `hardware_profile.json` (`litellm: null, litellm_retired_3_1: true`). Historical `ops/` S0-02/S0-05 evidence and `pins.yaml` stay untouched. |
| **Zero Secrets & Zero Databases in Release Archives** | **Verified (Focus 11 Wave 4A — `b3de720`)** | Focus 11 Wave 4A `focus6-image-audit.json` (SHA-256 `5d7adea7…ca53`): `pass: true`, `copyright_scanned: true`, `secret_hits: []`, `agpl_hits: []`, `mellow_hits: 0`, `hg_coordinator_meta_in_html: 0`, `large_files_scanned: 3`, `payload_files: 1072`. `focus6-build-result.json` (`b4d7ac2a…292b`): `dpkg_ii: 625`, `private_key_hits: 0`. `focus6-sbom.json` (`d3157933…f44a`): `514` lock `.deb`s (`432/514` with parsed `License:` lines), `17` wheels, `1,072` product files; product-mode `payload_packager` dry-check verified `0` `focus6_proof`/`focus6_journeys`/non-vendor `test_` entries and `7/7` Focus 11 modules + `pantheon_slots.yaml`). All runtime keys (`<state_root>/v4_keys/*.key`) and SQLite DBs (`v4_*.sqlite`, `stage6_*/`) are created lazily outside source/archive trees. |
| **AG-UI 1.0 Pin & `STATE_SNAPSHOT` Resync** | **Verified (Focus 8–11 Wave 4A)** | `scaffold/v4_runtime/agui_gateway.py:21` pins `AGUI_PROTOCOL = "ag-ui/1.0"`, enforces `<=7` `ORB_STATES` (`B14`), monotonic `seq`, bounded `256`-event ring buffer, and `STATE_SNAPSHOT` resync (`resync(last_seen_seq)`), wired to `/api/agui/snapshot` and `/api/agui/events`. Live Chrome E2E (`stage6.browser.test.mjs`) and Focus 11 Wave 4A Debian 13.8 KVM Boot 1 UDS (`92bda80c…de1b`) verified `GET /api/agui/snapshot` HTTP `200` alongside `9/9` `f78_routes`, `9/9` `f9_f10_routes`, and `7/7` `f11_routes`. |
| **Debian 13 Lock & SBOM References** | **Verified for `b3de720` (Focus 11 Wave 4A)** | - `os-image/debian13_desktop/trixie-desktop.lock.json`: `514` GPG+SHA-256 verified Debian 13 `trixie` `.deb`s; file SHA-256 `ccd33db1e00905e3918dc298f5cd7b759950c72741f7fbb2b4d151cd5089222a`; internal `lock_sha256` `c26dc612f870f45473bb4d26a622627684a598a0a023ad99cc95714608f6cc9d`.<br>- `os-image/debian13_desktop/vendor-wheels.lock.json`: `17` hash-pinned Python 3.13 Linux wheels (`35,336,326` bytes, zero `litellm`, zero cloud SDKs); file SHA-256 `26e6467dc2163dded3fc775622755ef62e442028f5128c1ee6153291d8902e83`; internal `lock_sha256` `64ebbeb7ae4028f2468870ba9cb9cd00e8a56142518c72f3142ff6d76e3c6b84`.<br>- `D:\Plans\hexGenieOS\runtime\debian13-focus6\focus6-sbom.json` (`schema: hexgenie.focus6.sbom.v1`): `146,415` bytes, file SHA-256 `d31579336abb44defc07dd23719c4a843ba446ad0188d84740e036216e08f44a`; internal `sbom_sha256` `45348252fb519517b516dc5b7f929bfc5c94fa8a8327c847468a3cf64d9ffc0b` (`514` `.deb`s, `432/514` with parsed `License:` lines, `17` wheels, `1,072` product files).<br>- `D:\Plans\hexGenieOS\runtime\debian13-focus6\focus6-image-audit.json`: `3,457` bytes, file SHA-256 `5d7adea781479a3ca88eed0b50734f0b240afb229c0ea8935465b46259e2ca53` (`pass: true`, `copyright_scanned: true`, `agpl_hits: []`, `secret_hits: []`, `mellow_hits: 0`, `hg_coordinator_meta_in_html: 0`, `large_files_scanned: 3`, `payload_files: 1072`, `html_sha256: af4eac416f03ec87c4b42ea401678dff4bea9e2679402260fe1f7c11e9599c6b`).<br>- `D:\Plans\hexGenieOS\runtime\debian13-focus6\focus6-kvm-evidence.json`: `25,751` bytes, file SHA-256 `92bda80c27598d18d69702646f9f53a9ff27193642a3533e34a9e4931910de1b`; `evidence_body_sha256` `c8b182399b4fcd95ab253962793c49fcc2524b00962f09b1d4e314c1fbf253e2` (`18/18` booleans `true`, `9/9` `f78_routes`, `9/9` `f9_f10_routes`, `7/7` `f11_routes` HTTP `200`, WebKit2GTK `2.52.6` kiosk rendering `1,552,832`-byte `HexGenieOS.html`, RAUC D-Bus `mark_good_via: "dbus"`, `0` real `ORDER` warnings on Boots 1 & 3, canary `733de35dc08f79cc9271ab261a5d2ad60fd9bfb28eb0a668399ef85e417910be` intact Boot 1 -> Boot 3 with `verified_sig: true`).<br>- Prior Focus 10 (`e4e8935`), Focus 8 (`3cff45e`), and Focus 6 (`6e57f1a`) evidence are archived in `archive-focus10-e4e8935/`, `archive-focus8-3cff45e/`, and `archive-focus6-6e57f1a/`.<br>- Windows locks (`requirements.lock`, `requirements-focus{3,4,5}.lock`) retained per `V4_RECONCILIATION_DELTA.md` `P.3`. |
| **`graceful_exit_export --all` Round-Trip (`B17` / `3.5`)** | **Verified (Focus 8 Wave 3 — `3cff45e`)** | Extended `scaffold/harmonia/export.py:graceful_exit_export` (`hexgenie.export.all.v2`: T2 `confirm_t2` + read-back phrase; stock `harmonia_export.sqlite`, `notes/*.md`, `hive_memory_export.sqlite`, v4 episodes/trust/ledger SQLite, Stage 6 profiles/covers/planning, `config/*.yaml` excluding `litellm.config.yaml`/`.env`, `skills/*`, strictly refusing `*.key`/`*.pem`/`v4_keys/`, plus `verify_export_roundtrip()`, `TaskStore` fallback for `hive.sqlite3` + `--recovery-code-env`, and CLI `python -m scaffold.harmonia.export --all --verify`). Verified by `test_export_all.py` and Claude Opus 5.5 Rev 1 r2. |
| **Clean-Folder Archive Smoke Install (`Spec v4 §3.5`)** | **Verified (Focus 11 — `b3de720`)** | Built and smoke-tested from committed `HEAD` `b3de720dfb280a9bcd1e8c8e0c39170c00a52f48` (`hive-ai` `c199c54cbf773f4c07580193ad5ac1f369e2f5f2`) via `python -m scaffold.v4_governance.release_archive all` into `D:\hive-work\focus11-briefs\release-smoke` (`SOURCE_DATE_EPOCH=1797292800`, `wall_s: 14.047`):<br>- `hexgenie-release.tar.gz`: `4,657,213` bytes, `644` files, SHA-256 `3b2ae0a76a340f7de7a191885b8c67dc8d27e9f801ee65d61dc330a6db7754ff` (`dropped_paths: ["scaffold/config/litellm.config.yaml"]`).<br>- `hexgenie-release.tar.gz.manifest.json` (`hexgenie.release.archive.v1`): `79,760` bytes, SHA-256 `56d181572f1807cc62839573e600f0f0895161aa157e4d6f4d695a5eb4d16f88` (`license_audit`: `pass: true`, `forbidden_hits: 0`, `zero_dbs: true`, `zero_litellm: true`, `zero_secrets: true`, `40` policy mentions: `21 audit_mention`, `10 pinned_policy`, `6 owner_module_notice_pinned`, `3 owner_notice`; `os_evidence_digests` 3/3 matching Focus 11 OS artifacts).<br>- `focus9-release-smoke.json`: `2,384` bytes, SHA-256 `bd9f62afa468254703b31a779a6c2f98488cee3888b95a57266e82182fa28d17` (`pass: true`; all 6 checks `ok: true`). |
| **Binding Owner Rulings (`OWNER_SETTINGS.md`)** | **Recorded & Active** | - **`D1` (`OWNER_SETTINGS.md:113`):** Consolidated Spec v4 signed off as active build & hardening order, subject to `D-OBS`, `D-OS-BASE` (Debian 13 first; Fedora `bootc` parked), `D-THINK-CLI` (`$0` paid spend / `D16`), `D-LOCAL-MODEL-QWEN4`, `D-PANTHEON-ROSTER`, `D-CHARTER`, `Q-H`, `R1–R7`; unblocks wiring `sqlite_ledger.py` & `TrustRegistry` revocations/tombstones in Wave 2.<br>- **`D10` (`OWNER_SETTINGS.md:114`):** Acting-level promotion requires an explicit Ed25519 user-signed grant envelope verified against `user_verifier` (optional external `HIVE_USER_GRANT_PUBKEY_PATH`); Coordinator never auto-signs promotions; demotion stays automatic (`B5`/`B19`).<br>- **`D13` (`OWNER_SETTINGS.md:115`):** Public branding/rebranding paused until after development; code identifiers (`hive`, `hexgenie`, `HexGenieOS`, `Genie`, `Genesis`) frozen.<br>- **`X51` (`OWNER_SETTINGS.md:116`):** Community Covers only, zero unlocks, zero FOMO, zero streaks, zero numeric badges, zero push triggers (`a2ui_covers.scan` + `stage6/covers.py`).<br>- **Still Not Lifted (`OWNER_SETTINGS.md:121`):** paid spend (`D16`), pushing existing repos, live `mominc.online/HexGenieOS/` deployment, release signing, agent legal sign-off, and protected asset boundaries (`MOM Inc.`, `MOM-Postiz` WSL, `apps/alarm/`, `D:\` root repo, `b2/b3/b4`, historical workout scores). |

---

## 3. Read-Only GCPU Source Discovery Audit

### 3.1 Audited Search Scope

Read-only searches for `gcpu`, `nvptx`, `sm_120`, repository URLs, commit SHAs, and local checkouts were executed across all required trees:

1. **`D:\Plans\hexGenieOS`** (`docs/`, root files, `decisions/`, `proposals/`, `workorders/`, `catalog/`, `os-image/`, `evals/`, `ops/`, `receipts/`, `scaffold/`, `tools/`, `baselines/`): **0 matches** for `gcpu`, `nvptx`, or `sm_120`.
2. **`D:\Repos\hive-ai\docs`**: **0 matches** for `gcpu`, `nvptx`, or `sm_120`.
3. **`D:\hive-work\unified-v3\docs`** (plus `pins.yaml`, `scaffold/config/{tools,apps}.yaml`, and `scaffold/v4_forge/execution_engine.py`):
   - **Six documentation files** reference GCPU conceptually (`HIVE_GenieOS_Consolidated_Spec_v4.md` §§2.4, 5.1, 5.3, 6.2, 7, 9, 10; `V4_RECONCILIATION_DELTA.md:50`; `CAPABILITY_LEDGER.md:62`; `CAPABILITY_500_TO_40_MAP.md:9`; `HexGenieOS_Interface_Charter.md:62`; `HIVE_Integration_Build_Order.md:8`), describing CUDA 12.8 `sm_120` compilation in WSL2 ext4, `patches/gcpu-sm120.patch`, speculative scratch isolation, and a `<2.0 s` TDR timeout ceiling. **None of these files record an upstream repository URL, commit SHA, or SPDX license.**
   - `pins.yaml`: **0 matches** for `gcpu`, `nvptx`, or `sm_120`.
   - `scaffold/config/tools.yaml` (`gcpu_embed`, `gcpu_image_upscale`) & `scaffold/v4_forge/execution_engine.py`: declare speculative `gcpu` runner plumbing (`gcpu_timeout_s < 2.0`, `min_free_vram_mib >= 2048`, `ScratchAdmission` + Ed25519 `admit()`), but the default argv commands point strictly to local CPU reference helpers (`python -m scaffold.v4_forge.execution_engine embed|upscale`), and the live `gcpu` backend is explicitly disabled in `scaffold/coordinator/server.py` (`BackendUnavailable`, `V4_RECONCILIATION_DELTA.md:50`).
4. **Local checkout root scan (read-only):** Checked directory names across `D:\External Tools`, `D:\Repos`, `D:\Plans`, `D:\hive-work`, `D:\reference-repos`, `D:\Tools`, plus a word-boundary scan of `D:\Plans\HexGenesisOS`: **0 local GCPU checkouts and 0 word-boundary GCPU URL/SHA records found** (earlier raw substring hits in `Hex_Genesis_OS_Unified_Vision_and_Sourcebook.md` were verified as base64 image payloads).

### 3.2 Truthful Discovery Verdict

| Field | Audit Result |
|---|---|
| **Canonical Upstream Repo URL** | `unknown` (`NOT_SUPPLIED` — no URL recorded in `D:\Plans\hexGenieOS`, `D:\hive-work\unified-v3\docs`, `D:\Repos\hive-ai\docs`, or `pins.yaml`) |
| **Pinned Upstream Commit SHA** | `unknown` (`NOT_SUPPLIED`) |
| **Upstream SPDX License** | `unknown` (`UNREVIEWED` — cannot be audited without canonical source) |
| **Local Checkout Path** | `none` (not present in any inspected local root; WSL2 `D:\WSL\hexgenie` bring-up deferred) |
| **Phase 2.4 / `D17`/`D22` Readiness** | **BLOCKED on owner upstream URL + commit pin.** Do not invent or guess a repository URL. Until the owner supplies and pins the canonical upstream GCPU repo URL and commit SHA (and license review clears), `ExecutionEngine` keeps `gcpu` disabled (`BackendUnavailable`) and falls back to `host` (or future `docker`) runners. |
