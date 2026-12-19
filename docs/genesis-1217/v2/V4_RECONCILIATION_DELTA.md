# HIVE + GenieOS Consolidated Spec v4 — Reconciliation Delta

**Status:** Active signed Spec v4 overlay (`D1` signed off 2026-12-18 in `OWNER_SETTINGS.md`, subject to binding owner amendments `D-OBS`, `D-OS-BASE`, `D-THINK-CLI`, `D-LOCAL-MODEL-QWEN4`, `D-PANTHEON-ROSTER`, `D-CHARTER`, `Q-H`, `R1–R7`)
**Date:** 2026-12-18
**Base Commit:** `hx/unified-v3` @ `796f603a5095d96d2df1cf39b34d2499122de522` (Focus 7 — Stage 6 Wave 1 + Consolidated Spec v4 Integration)
**Focus 8 Wave 3 Commit:** `hx/unified-v3` @ `3cff45e1c73dbfa43722bfb8f2552075c7262771` (Focus 8 Waves 1–3; finalized docs at `cf44e692f8160f1366325d2abaee6bffeddd34ca`)
**Focus 9 Wave 3 Commit:** `hx/unified-v3` @ `a26e34f5e8c6926827f3d4d907d2987a34889737` (Focus 9 Waves 1–3; finalized docs at `b2c7a7ac74919c8e76f69cd7dc9f0477927e114a`)
**Focus 10 Wave 3/OS Commits:** `hx/unified-v3` @ `5f3d74e0dd80668cc6d6f8fd64f084df32e1a3df` (Waves 1–3) + `e4e893573ede23271ff7f3c2c10c1b0a3db4a8a9` (`focus6_proof.py` `max_out=65536`; Debian 13.8 KVM + §3.5 release smoke verified)
**Source Spec:** `docs/genesis-1217/v2/HIVE_GenieOS_Consolidated_Spec_v4.md` (verbatim copy; the 5 files in `owner-inputs-v2.sha256` remain untouched)

> **Sole Orchestration Note (2026-12-18):** Owner transferred sole build orchestration to `HIVE Pantheon Spec v4 Orchestration` (`e48a5ed5-9ebf-4f4f-ae24-ce1064a7a035`) and Focus 8 execution resumed cleanly in `Genie OS Focus 8 Orchestration` (`3e8568c6-f8ee-4cdc-8393-df033a61c6a5`). Cross-family separation is enforced across all Focus 8 waves.

---

## 1. Spec Reconciliation Table (`v4` vs. Binding Rulings & Built State)

| v4 Item | v4 Says | Binding Ruling / Built State | Disposition |
|---|---|---|---|
| `D1` | Authoritative plan pending | Signed off 2026-12-18 in `OWNER_SETTINGS.md` | **RESOLVED (`D1` signed)** — `SqliteUsageLedger` (`$0` cap) and `TrustRegistry` revocations/tombstones wired in `server.py` (Wave 2) |
| `D7` / `X02` | OBS coexistence pending; 6-row baseline | `D-OBS`: OBS permanently dropped | **Resolved by `D-OBS`**: generic GPU-consumer detection active; `obs_on` rows marked `not_applicable_d_obs` in `vram_broker.py` |
| `D8` / `5.3` | Fedora `bootc` prod, Debian CI-only | `D-OS-BASE`: Debian 13 is the product OS (Focus 6 committed `6e57f1a`); Fedora `bootc` parked | **Keep Debian 13**; v4 §5.3 Fedora `bootc` is NOT executed; AVSR & `computer-use-linux` wait for bare-metal Linux cutover |
| `D9` / `X02` | Hybrid WebGL2 + A2UI 1.0 | `R1` Canvas 2D glyphs (`engine.mjs` has no WebGL) | **Keep Canvas 2D frozen/additive**; `powervr-agui-adapter.mjs` exposes AG-UI reducer & live SSE consumer (`C2`) |
| `D10` | User-granted promotion | Signed-off default: explicit Ed25519 user-signed grant (`B19`) | **RESOLVED (Focus 8 Wave 2)** — `POST /api/v4/trust/propose`, `POST /api/v4/trust/grant` (never auto-signs; rejects forged/store-key-signed grants 403), optional external `HIVE_USER_GRANT_PUBKEY_PATH` custody override |
| `D11` | AVSR opt-in on desktop + webcam | `D-PHONE`, Charter §3.6 | **Compatible** (post-Linux cutover) |
| `D12` / `X11` | Ollama through Phase 3 | `llama-swap v282` + `llama.cpp b12977` + `Strata :8081` + LM Studio incumbent | **Keep live serving stack** (direct loopback via `scaffold/v4_runtime/router.py`, no LiteLLM proxy) |
| `D13` | Public brand TBD (`Kosm`/`Cosm`) | Branding paused per 2026-12-18 owner ruling | **PAUSED (`D13`)**: keep code identifiers (`hive`, `hexgenie`, `HexGenieOS`, `Genie`, `Genesis`) frozen until after development |
| `X51` | Community packs Rule 2 exemption | Confirmed 2026-12-18: covers only, zero unlocks | **RESOLVED (`X51`)**: `a2ui_covers.scan` + `covers.py` enforce zero FOMO/streaks/badges/push; `U+034F` and `U+180E` zero-width obfuscation closed (Lane 2) |
| `3.1` | Remove LiteLLM; `httpx` + `tenacity` | Owner ruled 2026-12-18: retire host LiteLLM `:4000` | **RESOLVED (`3.1`)**: `scaffold/v4_runtime/router.py` (`DirectRouter`, zero-model first, `httpx`+`tenacity` 1-retry loopback with stdlib fallback, `$0` Class A CLI gate, speech/sensor-derived/P0 refusal, B12 3-option decline, voice `why`); `g1_live_llm.py` defaults to `:8080` & refuses `:4000`; `launch_gateway.start_gateway()` retired; `hardware_profile.json` sets `litellm: null, litellm_retired_3_1: true`; `0` `litellm` imports in active `scaffold/` |
| `3.2` | `faster-whisper==1.2.1`, `av<19`, thread cap, sentence-split TTS | Live uses `small.en int8`, Voicebox/SAPI5, `faster-whisper==1.2.1`, `av==18.1.1` | **Integrated** via lazy `safe_whisper_config()` thread cap + `av<19` check in `stt.py` and `synthesize_sentences()` in `tts.py` |
| `3.4` | 12 frozen unseen tasks | Independent author `claude-fable-5-2` (Focus 8 Lane 5) | **VERIFIED (Focus 8 Wave 4B)** — `evals/level_a_manifest.json` (`4a098b21…874`, committed in `3cff45e` at `2026-12-18T16:44:16-08:00` strictly prior to run `2026-12-19T00:54:08Z`); `level_a_verdict.json` SHA-256 `df336602…06d3`: **`PASS`** (`12/12` accepted [`6/6` video, `6/6` code], `0` hard fails, `5/5` forced faults, 4 verbs/task; deterministic unattended batch `b16` basis — not field human telemetry) |
| `3.5` Export | `hive export --all` | Extended `scaffold/harmonia/export.py` (`hexgenie.export.all.v2`) | **RESOLVED (Focus 8 Wave 2)** — `graceful_exit_export` + `verify_export_roundtrip` + CLI `--all --verify` wired into `/api/system/graceful-exit` (private keys/`.env`/`litellm.config.yaml` excluded) |
| `3.5` `U01–U27` | `level_a_u_matrix.md` from Dec 8 baseline | `HIVE_Pantheon_Unified_Spec_v4_2026-12-08.md` (SHA-256 `5370f1e2…dcf8`) + `FINAL_RUNTIME_HANDOFF.md` | **RESOLVED (Focus 8 Lane 4)** — `docs/genesis-1217/v2/level_a_u_matrix.md` (`0 implemented_verified, 25 partial, 2 planned, 0 blocked, 0 unknown` in Focus 8; Focus 9 = `0/26/1/0/0`, see §6) |
| `4.1` | Quarantined router post-mortem + first non-weight promotion | `docs/genesis-1217/v2/LEVEL_A_PACKAGE_AND_POSTMORTEM.md` | **RESOLVED (Focus 8 Lane 4)** — 34 source-cited paths verified; GCPU upstream repo URL/commit confirmed `NOT_SUPPLIED` |
| `P.3` | `uv.lock`, Python 3.12 | Repo uses `requirements*.lock` (`--require-hashes`), host runtime 3.11.9, Debian 13 image 3.13 | **Keep existing lock scheme** |
| `P.4` | `Built-By:` / `Reviewed-By:` trailers | Repo uses receipts + trailers | **Apply trailers on Focus 8 local commits** |
| `0.2` / `P.5` | No linked worktrees / calendar timeboxes | `AGENTS.md` uses worktrees; HV4 `C10` forbids calendar blocks | **`AGENTS.md` + `C10` win** |
| `1.2` / `1.3` / `1.4` | SQLite ledger, revocations, spend reserves | `D:\Repos\hive-ai` clean at `c199c54`; `D1` signed off | **RESOLVED (Focus 8 Wave 2)** — `SqliteUsageLedger` (`$0` cap) + `TrustRegistry` execution-time revocations/tombstones wired lazily in `server.py` |

---

## 2. Exact Wiring Disposition (Focus 7 Integration Wave)

### Wired Now (Lazy Imports — `import scaffold.coordinator.server` pulls in zero `v4_*` / `stage6` modules)
- **`scaffold/stage6/` + `scaffold/v4_forge/a2ui_covers.py` (`scan` only):** `/api/profiles/*`, `/api/covers/*` (X51 anti-FOMO/streak/badge validation enforced via `a2ui_covers.scan` across `base_id`, `name`, `author`, `overrides`, plus NFKC + zero-width-stripped cover blocklist checks), `/api/planning/*` (M3 user-actor guards, guest sealing on `meals`, `meals/swap`, and `project`, pantry alias mapping, bounded JSON bodies/lists, `.ics` bare-CR escaping, nested `VALARM` isolation, post-parse 5000-event cap) — matched with `scaffold/interface/genesis/stage6-panels.mjs` (`profiles`, `covers`, `planning` panels, guest UI state & `ruleInput` scrub on enter/exit).
- **`scaffold/v4_forge/` (`tools_registry`, `execution_engine` [`host` backend only], `apps_forge`, `a2ui_covers.scan`):** `/api/apps`, `/api/apps/{app_id}/activate`, `/api/apps/{app_id}/call` — gated through `scaffold/sandbox/cedar_policy.gate_action` + `EffectFirewall` (narrowed to `v4_ws`, plus `v4_scratch` for `scratch.*` only; strict traversal/ADS/drive-relative pass-through) + Membrane provenance + `stop_latched` check, using ContextVar-only actor (`default="hive"`), non-mutating cached `ScopedToolServer` (stale revisions pruned), pinned Ed25519 `public_key` on `ToolRegistry`/`ExecutionEngine`/`AppForge`, writable `state_root / "v4_workspace"`, and `vram_swap.sample_vram_mib`. *(`A2` PARTIAL: hardened argv/env `subprocess.run`, not yet wrapped in `run_sandboxed` Win32 Job Object.)*
- **`scaffold/v4_governance/` (`episodes_and_reports`, `trust_ladder` demotion only):** `/api/v4/episodes/{record,report}` (B16 6 metrics + B18 `<60s` spoken weekly report, plus non-blocking edit logging from `/api/docs/edit`); `/api/v4/trust` & `/api/v4/trust/outcome` (B5 demotion + Harmonia provenance — `D10`/`B3` **PARTIAL**, no grant/promotion route yet). New `state_root` runtime artifacts created lazily: `v4_keys/` (3 distinct unencrypted Ed25519 keys: `store`, `user`, `episode`), `v4_episodes.sqlite`, and `v4_trust.sqlite` (contains empty, unwired `revocations` and `tombstones` tables). *(`B4` PARTIAL: `vram_swap.check_vram_watermark()` helper exists, not yet wired into `exclusive_gpu_session`.)*
- **`scaffold/v4_runtime/` (`agui_gateway`, `patch_gate`, `voice_streaming`, `offline_integrity_gate`) + `powervr-agui-adapter.mjs`:** EventHub AG-UI tee → `/api/agui/snapshot` & `/api/agui/events` (`/api/events` byte-compatible; `C2` **PARTIAL**: `window.genieAgUi` diagnostic hook is exposed, not yet consuming `/api/agui/events` SSE); `TransactionalPatchEngine` pre-write `validate_patch` gate (with full Git C-quoted octal path decoding); `FasterWhisperSTT` fail-closed PyAV `<19` check + lazy thread-cap; `LocalOfflineTTS.synthesize_sentences` wrapper (`C4` **PARTIAL**: full-response synthesis before HTTP return, no mid-stream barge-in via `voice_ctrl.cancel_event`); `powervr-agui-adapter.mjs` additively imported in `main.mjs` (`genie-core.mjs` `STATES` untouched); `HexGenieOS.html` rebuilt (`1,433,750` bytes, SHA-256 `0d79a3071f88d4971ae0d3080845394fe622fb26ef17b7249a44b2c491130ae8`) and verified by `build.mjs --check` + `offline_integrity_gate.py`.

### Intentionally Unwired (Stand-Alone Until Future Ruling / Wave)
- `scaffold/v4_forge/preferences_store.py` (Rank 1 is served by `scaffold/stage6/profiles.py:ProfileManager` to avoid dual preference authority; `PreferencesStore` remains standalone).
- `CoverRegistry` in `scaffold/v4_forge/a2ui_covers.py` (Rank 40 is served by `scaffold/stage6/covers.py:CoverStore` + `a2ui_covers.scan` to avoid dual cover stores).
- `scaffold/v4_governance/sqlite_ledger.py` & `TrustRegistry` revocation/tombstone tables (avoiding duplicate ledger/revocation authority beside `D:\Repos\hive-ai` until owner signs `D1`).
- `scaffold/v4_runtime/image_matcher.py` (standalone module; 0.9677 P / 1.0 R on 120-pair eval).
- `scaffold/v4_forge/execution_engine.py` `docker` and `gcpu` live backends — **explicitly disabled in `server.py`** (raise `BackendUnavailable` in Focus 7; WSL2 `D:\WSL\hexgenie` CUDA 12.8 `sm_120` GCPU bring-up is a dedicated next wave under `D17`/`D22`).
- `scaffold/v4_forge/apps.yaml` `streamable_http` listeners (Windows/loopback descriptors only; no socket bound today; Linux/Debian 13 `AF_UNIX`-only).
- `powervr-agui-adapter.mjs` WebGL shadow-map / `glCopyBufferSubData` flags (dormant; `engine.mjs` is Canvas 2D only).

---

## 3. Debian 13 OS Image & Focus 6 Follow-Up Status
- **Rebuilt & Verified in Focus 8 Wave 4A (`3cff45e`):** Built from committed `HEAD` `3cff45e1c73dbfa43722bfb8f2552075c7262771` (`hive-ai` `c199c54cbf773f4c07580193ad5ac1f369e2f5f2`). Prior Focus 6 (`6e57f1a`) evidence (`ab658928…91b3`, `1dfc1e03…4cb7`) is archived in `D:\Plans\hexGenieOS\runtime\debian13-focus6\archive-focus6-6e57f1a\`.
- **Debian 13 compatibility prepared in Focus 7/8:**
  - `psutil` import made lazy in `scaffold/v4_runtime/voice_streaming.py` with `os.cpu_count()` fallback (missing from `trixie-desktop.lock.json`).
  - `os-image/debian13_desktop/payload_packager.py:94` updated to drop host-only `launcher/` alongside `interface/genesis/` (fixes `test_payload_drops_tests_and_genesis_sources`).
  - `PreferencesStore` (standalone) supports writable `state_dir` so edits stay outside read-only `/usr/lib/hexgenie`.
  - Non-voice modules annotated `HANDSFREE_LEVEL = "H0"` (note: package `__init__.py` of `v4_runtime` retains `H3` because it re-exports `voice_streaming`).
- **Focus 6 follow-ups — ALL 4 CLOSED in Focus 8 Wave 4A:**
  1. **CLOSED:** Rebuilt Debian 13.8 disk (`164.3s`, `625` `dpkg_ii`, `0` private key hits, `source_commits.unified-v3 == 3cff45e1c73dbfa43722bfb8f2552075c7262771`) and passed 3-boot offline KVM proof (`focus6-kvm-evidence.json` SHA-256 `e871a8af…1559`, `evidence_body_sha256: 65ce4199…da6b`, `18/18` flags `true`, `9/9` `f78_routes` HTTP `200`, canary `b1448a2c…6f76` intact across A->B->A; prior Focus 6 `6e57f1a` evidence archived under `archive-focus6-6e57f1a/`).
  2. **CLOSED:** RAUC `ORDER` warning **eliminated live on KVM** — `healthcheck.py` calls RAUC D-Bus `Mark("good", "booted")` via pinned `python3-gi` (`mark_good_via: "dbus"`, `mark_good_rc: 0`) with `0` `Failed to determine primary slot` / `ORDER` warnings in Boot 1 & Boot 3 console logs, while keeping GRUB TRY-before-boot safety intact (Boot 2 faulty Slot B refused cleanly).
  3. **CLOSED:** `image_audit.py` full copyright SBOM scan (no `--no-copyright`) PASSED (`focus6-sbom.json` SHA-256 `2f1b09f6…fb15b`, internal `sbom_sha256: 5e2fff49…c093`, `514` `.deb`s, `17` wheels, `1,048` product payload files; saved audit `focus6-image-audit.json` SHA-256 `67bab07e…1004`: `copyright_scanned: true`, `large_files_scanned: 3`, `0` AGPL/mellow/secret/meta hits).
  4. **CLOSED:** `payload_packager.py` default `test=False` confirmed (`1,048` files, `0` `test-overlay`; proof build explicitly opts in via `disk_builder.py build`, product build via `build --product`).

---

## 4. Focus 8 Wave 1 & 2 Enforcements Closed
- **`A2` (Win32 Job Object Sandbox):** `scaffold/v4_forge/execution_engine.py:_proc` wraps Windows execution in `scaffold.sandbox.runner.run_sandboxed` (`KILL_ON_JOB_CLOSE`, scrubbed env, path/symlink confinement; Linux POSIX path retained).
- **`B4` (VRAM Watermark):** `scaffold/gateway/vram_swap.py:exclusive_gpu_session` runs `check_vram_watermark(..., sample=...)` and fails closed on denial.
- **`C2` (Live AG-UI SSE Consumer):** `powervr-agui-adapter.mjs:connectAgUiStream` + `coordinator-client.mjs:connectAgUiEvents` + `main.mjs` wire live `/api/agui/snapshot` + `/api/agui/events?last_seq=` into `window.genieAgUi` (verified advancing in live Chrome E2E; dormant on `file://`).
- **`C4` (Mid-Stream TTS Barge-In):** `/api/voice/speak` runs `LocalOfflineTTS.synthesize_sentences` via `await asyncio.to_thread(...)` with `voice_ctrl.cancel_event`, omits `audio_b64` whenever cancelled, and is verified by a concurrent ASGI HTTP `POST /api/voice/barge-in` test (`test_v4_stage6_coordinator.py`).
- **Rank 1 / Rank 19 / Rank 21 / Rank 22:** Active profile `boundaries` cap `check_egress` (guest = `P0`, `allow_remote=False`); Meal Planner UI adds household/budget/max-prep/diet controls; Daily Planner UI adds `.ics` import (`POST /api/planning/daily` guest-sealed); Project Management adds full milestone/task/status/zoom API routes + UI controls + guest sealing.
- **Focus 6 Follow-Ups (Closed in Wave 4A from `3cff45e`):** `image_audit.py` chunk-scans `>= 4 MiB` files, forces `pass: false` on `--no-copyright`, and matches `<meta name="hg-coordinator">` case-insensitively (`copyright_scanned: true`, `3` large files scanned); `payload_packager.entries()` defaults to `test=False` (`disk_builder.py build --product`); `healthcheck.py` calls RAUC D-Bus `Mark("good", "booted")` via `python3-gi` (`mark_good_via: "dbus"`, `0` `ORDER` warnings on Boots 1 & 3); `focus6_journeys.py` `f78_routes` passed `9/9` HTTP `200` live on Boot 1 UDS.
- **Genesis Bundle (`HexGenieOS.html`):** Rebuilt at `1,453,230` bytes, SHA-256 `824662c8f5d6b84a92097b14eaf4e342379f60922a4335c42a0ae58553b07afd` (`build.mjs --check` PASS, `offline_integrity_gate.py` `0` violations).
- **Focus 8 Verification Summary:** Wave 2: `834 passed, 1 skipped, 0 failed` (11 pytest suites), `347/347` Genesis JS unit (31 files), `3/3` live Chrome Playwright E2E, `0` `litellm` imports, `0` `mellow` literals, `0` unexpected AGPL hits, `owner-inputs-v2.sha256` `5/5 OK`, `hive-ai` clean tracked at `c199c54`. Wave 3 r2: unanimous 3/3 cross-family PASS (`3cff45e`). Wave 4A: full copyright SBOM (`focus6-sbom.json` `2f1b09f6…fb15b`) + saved audit (`focus6-image-audit.json` `67bab07e…1004`: `copyright_scanned: true`, `large_files_scanned: 3`, `0` AGPL/mellow/secret/meta hits) + 3-boot KVM proof (`e871a8af…1559`, `18/18` PASS, `9/9` `f78_routes`). Wave 4B: Level-A holdout (`df336602…06d3`, `12/12` accepted, `6/6` video, `6/6` code, `0` hard fails, `5/5` faults; deterministic unattended batch `b16` basis — not field human telemetry).

## 5. Build & Review Provenance (Focus 8 Cross-Family Separation)
| Component | Builder | Wave 3 Independent Reviewer |
|---|---|---|
| Lane 1 (`router.py`, `execution_engine.py`, `vram_swap.py`, LiteLLM retirement) | Claude Opus 5.5 | Gemini 4 Neon + Grok 4.7 (static security) |
| Lane 2 (`export.py`, `egress.py`, `covers.py`) | Claude Sonnet 5.5 | Gemini 4 Neon + Grok 4.7 (static security) |
| Lane 3 (`stage6-panels.mjs`, `powervr-agui-adapter.mjs`) | Gemini 4 Neon | Claude Opus 5.5 + Grok 4.7 (static security) |
| Lane 4 (`level_a_u_matrix.md`, `LEVEL_A_PACKAGE_AND_POSTMORTEM.md`) | Gemini 4 Neon | Claude Opus 5.5 |
| Lane 5 (`evals/` + `D:\hive-holdout\level-a-v1\`) | Claude Fable 5.2 | Gemini 4 Neon + Grok 4.7 (static security) |
| Lane 6 (`os-image/debian13_desktop/`) | Claude Sonnet 5.5 | Gemini 4 Neon + Grok 4.7 (static security) |
| Wave 2 integration (`server.py`, `coordinator-client.mjs`, `main.mjs`, `HexGenieOS.html`) | Orchestrator (Gemini Neon) | Claude Opus 5.5 + Grok 4.7 (static security) |
| Wave 4A (Debian 13.8 rebuild, full copyright SBOM, 3-boot KVM proof) | Orchestrator (Gemini Neon) | Claude Opus 5.5 (Rev 5) |
| Wave 4B (Level-A 12-task holdout execution on committed `3cff45e`) | Lane 5 author: Claude Fable 5.2; Run: Orchestrator | Gemini 4 Neon (Rev 4, non-Claude) + Claude Opus 5.5 (Rev 5) |
| Wave 4C (`CAPABILITY_LEDGER`, Delta, Matrix, Post-mortem & Receipt updates) | Orchestrator (Gemini Neon) | Claude Opus 5.5 (Rev 5) |

---

## 6. Focus 9 — Release Archive Closure & Phase 4–5 Foundation (`a26e34f`)

- **Base -> Wave 3 Commit:** `cf44e692f8160f1366325d2abaee6bffeddd34ca` -> `a26e34f5e8c6926827f3d4d907d2987a34889737` (`33` files changed, `+10,364 / -214`; local unpushed). **Debian 13.8 OS image NOT rebuilt in Focus 9** (last rebuilt from `3cff45e` in Focus 8 Wave 4A; `os_evidence_digests` pinned in release manifest).
- **Spec v4 §3.5 Release Archive & Clean-Folder Smoke (LIVE from `a26e34f`):**
  - `scaffold/v4_governance/release_archive.py` + `doctor_inventory.py --release-check` (NTFS junction/reparse skip, `lstat()`, case-insensitive `v4_keys`, `not truncated` gate; `safe_extract` refuses traversal/drive/dot/link members; `static_audit` refuses stripped `AGUI_PROTOCOL`; drops exact `scaffold/config/litellm.config.yaml`).
  - Archive: `D:\hive-work\focus9-briefs\release-smoke\hexgenie-release.tar.gz` (`4,503,767` bytes, `629` manifest-listed files / `630` tar entries incl. `RELEASE_MANIFEST.json`, SHA-256 `988394bef30b66febce3f6df76fb06d219feff69f87be5afeb0297cb3d585624`, `SOURCE_DATE_EPOCH=1797292800`).
  - Manifest: `hexgenie-release.tar.gz.manifest.json` (`77,463` bytes, SHA-256 `d1cc2cba9446f8d8ed23ffa64ecca31f0f78dfab991dd4161a5da650987efde0`, `license_audit.pass: true`, `forbidden_hits: 0`, `zero_dbs: true`, `zero_litellm: true`, `zero_secrets: true`, `36` policy mentions: `17` `.md` `audit_mention`, `10` `pinned_policy`, `6` `owner_module_notice_pinned`, `3` `owner_notice`).
  - Smoke receipt: `focus9-release-smoke.json` (`2,381` bytes, SHA-256 `468eae9a7863fd9e9858ed4516788f1d4d0eec6a451a5e9361d9317463182b22`, `pass: true`, `wall_s: 9.047`, `6/6` checks `ok: true`, `zero_model_task`: `imported_from_install: true`, `model_calls: 0`, `cost_usd: 0.0`, `graceful_exit_export`: `verify.ok: true`, `private_keys_exported: []`).
- **Phase 4.2–4.5 Learned Router & `B11` Overrides (Foundation):**
  - `scaffold/learning/{router_dataset,learned_router}.py` (pure-JSON CPU artifacts, zero `pickle`/`joblib`/`litellm`, LOGO CV, §4.2 floors `100` examples / `30` declines / `5` groups, `P2` exact-category lock, `D10` promotion gate requiring Ed25519 user grant + artifact signature unless `allow_calibration_fixture=True`, degraded pure-Python `nearest_centroid` fallback without `sklearn`/`numpy`).
  - `scaffold/v4_runtime/router.py` (`DirectRouter` passive bounded 500-entry shadow log; `B11`/`M3` user overrides + undo with word-boundary matching; Tier-0 skills run before non-decline overrides; `local-model` override respects confidence bar).
- **Phase 5.1 16 GB VRAM Model Fit-Trial & `B7` Broker:**
  - `scaffold/gateway/model_fit_trial.py`, `scaffold/config/model_fit_table.json` (read-only host discovery; all 6 seats honestly `NOT_RUN`, `Qwen4-35B-A3B` blocked by license gate, LM Studio `:1234` and Ollama `:11434` observed up, llama-swap/Strata down; `obs_on` marked `not_applicable_d_obs`), `scaffold/v4_governance/vram_broker.py` (`load_fit_table`, fail-closed `can_schedule_seat`; `MODEL_SEATS` authoritative for both policy fields and `roles`).
- **Phase 5.2 Adapter Containment & Composition Runner:**
  - `scaffold/v4_forge/skill_interop.py` (`AgentShieldScanner`, `export_promoted_skill`, `import_third_party_skill` with reparse/junction pruning, post-copy TOCTOU re-scan, multiline `subprocess(..., shell=True)` + `code.subprocess_call`, expanded secret/prompt rules), `scaffold/v4_forge/ruflo_adapter.py` (`RufloAdapter` allowlist-first + `staging_dir`/`.swarm` confinement with symlink/reparse `lstat` walk outside `except OSError`; `JevAdvisor` tighten-only), and `scaffold/v4_runtime/composition_runner.py` (depth `<= 2`, `DEC-08` locked positions blocking decoy `spec` and child downgrade, `DEC-17` vote-never-earns-`VER`, `DRM` survival).
- **DEC-28 Retention (`U24`), Safe-Mode Drain (`U09`), Provenance Invalidation (`U19`), Stage 6 `TaskRecord` (`U03`/`U06`):**
  - `scaffold/v4_governance/{retention,safe_mode,provenance_invalidation}.py`, `scaffold/coordinator/task_store.py` (`OPERATION_KINDS`, `record_operation_task` wired on non-guest Stage 6 mutations under `_stage6_lock`; photo/batch/tile methods refuse `OPERATION_KINDS`).
  - `scaffold/coordinator/server.py` (all Focus 9 routes lazily imported; M3 `_require_user_actor` on mutating routes plus `GET /api/v4/{retention,provenance/stale,router/shadow,route/why}`; retention routes ignore caller `now_utc` and require `hold_days >= 30`; `ruflo/check` uses `apps.yaml` allowlist, real server `EffectFirewall` verdict, and `memory_db_path` type check; `clear-stop` maps `StoreWriteRejected -> 403` and non-dict grant `-> 400`; `router/evaluate` holds out last sorted `source_group` and computes real baseline).
- **Genesis UI & Degraded Debian 13 Import Compatibility:**
  - `scaffold/interface/genesis/focus9-panels.mjs` (`inspect`, `holding`, `models` panels), `coordinator-client.mjs`, `places.mjs`, `main.mjs`, rebuilt `HexGenieOS.html` (`1,485,042` bytes, SHA-256 `f0ae01f12e9ea5e0509e86a9a8147cfa3b6ad88b89651dfef9b53d3585edcd21`, `build.mjs --check` PASS, `offline_integrity_gate` `0` violations, `0` `<meta name="hg-coordinator">` tags).
  - PEP 562 lazy `__getattr__` exports in `scaffold/learning/__init__.py` and `scaffold/v4_runtime/__init__.py`.
- **Verification Summary (Post-r4):**
  - 11-suite targeted pytest: **`314 passed, 1 skipped in 189.42s`** (skip: `test_symlinked_file_rejected`, Windows unprivileged).
  - JS/E2E: `focus9-ui.test.mjs` **`9/9` pass**, `focus9.browser.test.mjs` **`1/1` pass (`9.89s`)**, `stage6.browser.test.mjs` + `focus9.browser.test.mjs` **`2/2` pass** pre-r4.
  - Static policy scan (`282` non-test non-vendor files under `scaffold/`): `0` banned imports, `0` secrets, `0` `hg-coordinator` meta tags; `owner-inputs-v2.sha256` `5/5 True`; `D:\Repos\hive-ai` clean tracked at `c199c54`; `C:` free `66.17 GB`.
- **Cross-Family Build & Review Provenance (Focus 9):**

| Component | Builder | Independent Reviewer (Wave 3 Final) |
|---|---|---|
| Lane 1 (`release_archive.py`, `doctor_inventory.py`) | Claude Opus 5.5 | Gemini 4 Neon (Rev 1 r3 PASS) + Grok 4.7 (Rev 3 r4 read-only PASS) |
| Lane 2 (`router_dataset.py`, `learned_router.py`, `router.py`) | Gemini 4 Neon *(replacing quota-exhausted Codex)* | Claude Opus 5.5 (Rev 2 r2 PASS) + Grok 4.7 (Rev 3 r4 read-only PASS) |
| Lane 3 (`model_fit_trial.py`, `model_fit_table.json`, `vram_broker.py`) | Claude Sonnet 5.5 | Gemini 4 Neon (Rev 1 r3 PASS) + Grok 4.7 (Rev 3 r4 read-only PASS) |
| Lane 4 (`skill_interop.py`, `ruflo_adapter.py`, `composition_runner.py`) | Claude Sonnet 5.5 *(replacing hook-blocked Cursor)* | Gemini 4 Neon (Rev 1 r3 PASS) + Grok 4.7 (Rev 3 r4 read-only PASS) |
| Lane 5 (`retention.py`, `safe_mode.py`, `provenance_invalidation.py`, `task_store.py`) | Claude Fable 5.2 | Gemini 4 Neon (Rev 1 r3 PASS) + Grok 4.7 (Rev 3 r4 read-only PASS) |
| Lane 6 (`focus9-panels.mjs`, `focus9-ui.test.mjs`, `focus9.browser.test.mjs`) | Gemini 4 Neon | Claude Opus 5.5 (Rev 2 r2 PASS) + Grok 4.7 (Rev 3 r4 read-only PASS) |
| Wave 2/3 integration (`server.py`, `coordinator-client.mjs`, `places.mjs`, `main.mjs`, `HexGenieOS.html`, PEP 562 `__init__.py`, hardening fixes) | Orchestrator (Gemini Neon) | Claude Opus 5.5 (Rev 2 r2 PASS) + Grok 4.7 (Rev 3 r4 read-only PASS) |
| Wave 4 (Docs, Receipt & §3.5 Smoke Proof) | Orchestrator (Gemini Neon) | Claude Opus 5.5 (Rev 4) |

---

## 6. Focus 10 Deliverables — Pantheon Projection, Calibration, Controls, Onboarding & Live Debian 13.8 KVM (`5f3d74e` + `e4e8935`)

- **Delivered Scope (all 6 Wave 1 file-disjoint lanes + Wave 2 lazy Coordinator & Genesis UI + Wave 3 hardening):**
  - **Lane 1 (`scaffold/config/pantheon_slots.yaml`, `scaffold/v4_governance/pantheon_projection.py`):** 21 positions, 14 places, 9 domains, 26 capabilities, 11 system areas, 10 recipe templates, 3 editions, 7 controls, 10 markers, 11 readiness values, `plain`/`greek`/`starship` theme packs, `lint_pack_strings`, edition-independent `project_edition_contract` (`records_deleted: 0`), `validate_projection` (fail-closed on `inventory_ref != null`, unhashable `evidence[].manifest`, non-dict containers, private paths, and pack leaks in both `registry` and `status`).
  - **Lane 2 (`scaffold/v4_governance/verifier_calibration.py`, `scaffold/learning/trial_comparator.py`):** Exact Clopper-Pearson upper bound (`STAGE_5PCT_FLOOR=59`, `STAGE_1PCT_FLOOR=299`, single read transaction, `independent_family_ok` gating stage flags, `_reject_links`), null-arm comparator (finite `cost_usd`/`latency_s`, regression block), topology comparator (duplicate `case_id` refusal, DRM containment), and `T53` `enforce_mode_activity` (`dream -> duty` & unverified `experiment -> duty` refused, strict `bool`).
  - **Lane 3 (`scaffold/v4_governance/needs_you_and_sensors.py`):** `B4` needs-you queue (`<=3` return digest, non-acting defaults `defer|skip|pause`, finite `expires_in_s`), `DEC-31` quiet/night window (M3), `B15` `SensorContract` (4 sensors default off, RAM-only, strict `_load()` schema validation, dynamic `audit()`, `_reject_links`, atomic `os.replace` `kill_switch` with corrupt-state recovery).
  - **Lane 4 (`scaffold/stage6/onboarding.py`):** Canonical Spec v4 §7.2 12-act onboarding, cosmetic theme packs, `T55` zero-deletion edition switches, WAL assertion, M3 actor gate, and fail-closed Guest Mode refusal.
  - **Lane 5 (`scaffold/interface/genesis/focus10-panels.mjs`, `focus10-ui.test.mjs`, `focus10.browser.test.mjs`):** Pure `./controls.mjs` `textContent`-only `onboarding`, `sensors`, and `projection` panels (`main.mjs` + `places.mjs` + `coordinator-client.mjs` wired; `HexGenieOS.html` `1,517,661` bytes, SHA-256 `cda6f4e4571359d0ff698e5c41f849667ef2e1831b547e6ed26a684ad7ae5574`, `build.mjs --check` PASS, `offline_integrity_gate.py` `0` violations, `0` `<meta name="hg-coordinator">` tags).
  - **Lane 6 (`os-image/debian13_desktop/guest/focus6_journeys.py`, `focus6_proof.py`, `test_debian13_desktop.py`):** Added `F9_F10_ROUTES` (9 GET routes; `F78_ROUTES` untouched) and Commit 1b (`e4e8935`) raised `focus6_proof.py` `journeys()` stdout cap (`max_out=65536`) after the first KVM run passed all routes but truncated stdout at 4000 bytes.
  - **Wave 2/3 Coordinator (`scaffold/coordinator/server.py`, `scaffold/learning/__init__.py`):** Strictly lazy accessors & PEP 562 `trial_comparator` exports, 15 Focus 10 route handlers (M3 gates on sensitive GETs/POSTs, guest zero-write refusal on `/api/v4/onboarding/{complete,pack,edition}` before store open, `503` on corrupt/unreadable sensor state across GET/toggle, `400` on overflow/NaN/non-bool inputs), `_kill_sensors_safe` wired on all 4 stop paths (`/api/stop`, `/api/harmonia/override` `kind=stop`, `/api/voice/command` `command=stop`, `/api/voice/barge-in`), and `B1` auto-episode logging (`edit`/`undo`, JSON `str` `edit_diff`) on `/api/v4/router/override` and `/undo`.
- **Verification Summary:**
  - Wave 2 12-suite pytest: `406 passed, 1 skipped, 0 failed` (`405` + 1 fixed assertion key -> `10/10` `test_focus10_coordinator.py` in `19.78s`); post-r2 7-suite pytest: `217 passed, 0 failed`; post-r3 3-suite pytest: `56 passed in 24.00s` (Opus r3: `56 passed in 39.00s`); Commit 1b `test_debian13_desktop.py`: `57 passed in 5.21s`.
  - Genesis JS: `focus10-ui.test.mjs` `8/8` pass; full 33-file batch `363/364` (`touch-boards.test.mjs:32` parallel-batch flake, `2/2` standalone). Live Chrome Playwright E2E: `3/3` pass (`14.42s`; Focus 10 `1/1` rerun post-r2 in `9.07s`).
  - Wave 4A Debian 13.8 KVM proof (`e4e8935`, `archive-focus8-3cff45e/` preserved): `focus6-sbom.json` `e5eee8ff…ba53` (internal `f0a85321…7027`, `514` `.deb`s, `17` wheels, `1,065` product files, `0` non-vendor `test_`/`focus6_*`), `focus6-image-audit.json` `597f394a…5115` (`pass: true`, `copyright_scanned: true`, `0` AGPL/mellow/secret/meta hits), `focus6-build-result.json` `1788cfd0…0e1f` (`pass: true`, `234.7s`, `dpkg_ii: 625`), `focus6-kvm-evidence.json` `426e7c29…85c4` (**`18/18` verdict booleans `true`**, `f78_routes` `9/9` HTTP `200`, **`f9_f10_routes` `9/9` HTTP `200`** over `AF_UNIX`, WebKit2GTK `2.52.6` kiosk rendering `1,517,661`-byte `HexGenieOS.html`, voice `barge_in_cancel_ms: 0.0172`, `model_calls: 0`, RAUC D-Bus `mark_good_via: "dbus"`, `0` real `ORDER` warnings on Boots 1 & 3, canary `d77cb627…490f` intact Boot 1 -> Boot 3).
  - Wave 4B §3.5 release archive smoke (`e4e8935`, `D:\hive-work\focus10-briefs\release-smoke`): `hexgenie-release.tar.gz` (`4,552,517` bytes, `636` files, SHA-256 `57f40ef8…6005`), manifest `2391b4a3…3e91`, smoke `bd566dfb…3745` (`pass: true`, `6/6` checks `ok: true`, `wall_s: 18.844`).
  - Invariants: `owner-inputs-v2.sha256` `5/5 True`, `D:\Repos\hive-ai` clean tracked at `c199c54cbf773f4c07580193ad5ac1f369e2f5f2`, `C:` free `63.29 GB`.
- **Cross-Family Build & Review Provenance (Focus 10):**

| Component | Builder | Independent Reviewer (Wave 3 Final) |
|---|---|---|
| Lane 1 (`pantheon_slots.yaml`, `pantheon_projection.py`) | Claude Opus 5.5 | Gemini 4 Neon (Rev 1 r2 PASS) + Grok 4.7 (Rev 3 r2 read-only PASS) |
| Lane 2 (`verifier_calibration.py`, `trial_comparator.py`) | Claude Sonnet 5.5 | Gemini 4 Neon (Rev 1 r2 PASS) + Grok 4.7 (Rev 3 r2 read-only PASS) |
| Lane 3 (`needs_you_and_sensors.py`) | Claude Fable 5.2 | Gemini 4 Neon (Rev 1 r2 PASS) + Claude Opus 5.5 (Rev 2 r3 PASS) + Grok 4.7 (Rev 3 r2 read-only PASS) |
| Lane 4 (`onboarding.py`) | Gemini 4 Neon | Claude Opus 5.5 (Rev 2 r2/r3 PASS) + Grok 4.7 (Rev 3 r2 read-only PASS) |
| Lane 5 (`focus10-panels.mjs`, JS/E2E tests) | Gemini 4 Neon | Claude Opus 5.5 (Rev 2 r2 PASS) + Grok 4.7 (Rev 3 r2 read-only PASS) |
| Lane 6 (`focus6_journeys.py` `F9_F10_ROUTES`, `test_debian13_desktop.py`) | Claude Sonnet 5.5 | Gemini 4 Neon (Rev 1 r2 PASS) + Grok 4.7 (Rev 3 r2 read-only PASS) |
| Wave 2/3 integration (`server.py`, `learning/__init__.py`, `coordinator-client.mjs`, `places.mjs`, `main.mjs`, `HexGenieOS.html`, hardening fixes) | Orchestrator (Gemini Neon) | Claude Opus 5.5 (Rev 2 r3 PASS) + Grok 4.7 (Rev 3 r2 read-only PASS) |
| Wave 4 (`focus6_proof.py` `e4e8935`, Debian 13.8 KVM, §3.5 Smoke, Docs & Receipt) | Orchestrator (Gemini Neon) | Claude Opus 5.5 (Rev 4) |
