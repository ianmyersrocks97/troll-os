# HIVE + GenieOS Consolidated Spec v4 — Reconciliation Delta

**Status:** Active signed Spec v4 overlay (`D1` signed off 2026-12-18 in `OWNER_SETTINGS.md`, subject to binding owner amendments `D-OBS`, `D-OS-BASE`, `D-THINK-CLI`, `D-LOCAL-MODEL-QWEN4`, `D-PANTHEON-ROSTER`, `D-CHARTER`, `Q-H`, `R1–R7`)
**Date:** 2026-12-18
**Base Commit:** `hx/unified-v3` @ `796f603a5095d96d2df1cf39b34d2499122de522` (Focus 7 — Stage 6 Wave 1 + Consolidated Spec v4 Integration)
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
| `3.4` | 12 frozen unseen tasks | Independent author `claude-fable-5-2` (Focus 8 Lane 5) | **MANIFEST SEALED (Wave 4B pending)** — 12 tasks + 5 forced faults in `D:\hive-holdout\level-a-v1\` (`78` files, `evals/level_a_manifest.json` SHA-256 `4a098b21…874`); `run_level_a.py` commit gate enforces manifest predates execution (`70/70` harness tests) |
| `3.5` Export | `hive export --all` | Extended `scaffold/harmonia/export.py` (`hexgenie.export.all.v2`) | **RESOLVED (Focus 8 Wave 2)** — `graceful_exit_export` + `verify_export_roundtrip` + CLI `--all --verify` wired into `/api/system/graceful-exit` (private keys/`.env`/`litellm.config.yaml` excluded) |
| `3.5` `U01–U27` | `level_a_u_matrix.md` from Dec 8 baseline | `HIVE_Pantheon_Unified_Spec_v4_2026-12-08.md` (SHA-256 `5370f1e2…dcf8`) + `FINAL_RUNTIME_HANDOFF.md` | **RESOLVED (Focus 8 Lane 4)** — `docs/genesis-1217/v2/level_a_u_matrix.md` (`0 implemented_verified, 25 partial, 2 planned, 0 blocked, 0 unknown`; honest Dec 8 reconciliation from `0/23/2/0/2`) |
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
- **Image NOT rebuilt in this integration wave:** Focus 6's live 3-boot KVM proof (`focus6-kvm-evidence.json`, SHA-256 `ab658928…91b3`, `17/17` flags `true`) attests commit `6e57f1a` (built from `2dfbb22` payload prior to commit metadata).
- **Debian 13 compatibility prepared now:**
  - `psutil` import made lazy in `scaffold/v4_runtime/voice_streaming.py` with `os.cpu_count()` fallback (missing from `trixie-desktop.lock.json`).
  - `os-image/debian13_desktop/payload_packager.py:94` updated to drop host-only `launcher/` alongside `interface/genesis/` (fixes `test_payload_drops_tests_and_genesis_sources`).
  - `PreferencesStore` (standalone) supports writable `state_dir` so edits stay outside read-only `/usr/lib/hexgenie`.
  - Non-voice modules annotated `HANDSFREE_LEVEL = "H0"` (note: package `__init__.py` of `v4_runtime` retains `H3` because it re-exports `voice_streaming`).
- **Logged Focus 6 follow-ups for next Debian 13 image rebuild:**
  1. Rebuild disk + rerun 3-boot KVM proof cleanly from committed HEAD so `source_commits.unified-v3` matches the release commit (re-run `image_audit.py` after committing so `git_tree` includes all Focus 7 modules).
  2. Investigate `rauc-WARNING: Failed getting primary slot: grub backend: No bootable slot found in ORDER` logged after `mark-good` on Boots 1 & 3 (check `grub.cfg` `TRY` semantics vs RAUC grub backend).
  3. Harden `image_audit.py` to scan/account for files `>= 4 MiB`, refuse `pass: true` when `--no-copyright` is passed, and reuse case-insensitive `<meta name="hg-coordinator">` matching.
  4. Change `payload_packager.py` CLI default from `test=True` to explicit opt-in so product builds default to `test=False` (omitting `test_overlay` / `focus6_proof.py`).

---

## 4. Focus 8 Wave 1 & 2 Enforcements Closed
- **`A2` (Win32 Job Object Sandbox):** `scaffold/v4_forge/execution_engine.py:_proc` wraps Windows execution in `scaffold.sandbox.runner.run_sandboxed` (`KILL_ON_JOB_CLOSE`, scrubbed env, path/symlink confinement; Linux POSIX path retained).
- **`B4` (VRAM Watermark):** `scaffold/gateway/vram_swap.py:exclusive_gpu_session` runs `check_vram_watermark(..., sample=...)` and fails closed on denial.
- **`C2` (Live AG-UI SSE Consumer):** `powervr-agui-adapter.mjs:connectAgUiStream` + `coordinator-client.mjs:connectAgUiEvents` + `main.mjs` wire live `/api/agui/snapshot` + `/api/agui/events?last_seq=` into `window.genieAgUi` (verified advancing in live Chrome E2E; dormant on `file://`).
- **`C4` (Mid-Stream TTS Barge-In):** `/api/voice/speak` passes `voice_ctrl.cancel_event` directly into `LocalOfflineTTS.synthesize_sentences` and skips full-synthesis fallback on cancel.
- **Rank 1 / Rank 19 / Rank 21 / Rank 22:** Active profile `boundaries` cap `check_egress` (guest = `P0`, `allow_remote=False`); Meal Planner UI adds household/budget/max-prep/diet controls; Daily Planner UI adds `.ics` import; Project Management adds full milestone/task/status/zoom API routes + UI controls + guest sealing.
- **Focus 6 Follow-Ups (Code Hardened; Rebuild Queued for Wave 4A):** `image_audit.py` chunk-scans `>= 4 MiB` files, forces `pass: false` on `--no-copyright`, and matches `<meta name="hg-coordinator">` case-insensitively; `payload_packager.entries()` defaults to `test=False` (`disk_builder.py build --product`); `healthcheck.py` calls RAUC D-Bus `Mark("good", "booted")` via `python3-gi` first with `rauc status mark-good` fallback (GRUB TRY-before-boot safety preserved); `focus6_journeys.py` adds `f78_routes` covering 9 Focus 7/8 routes.
- **Genesis Bundle (`HexGenieOS.html`):** Rebuilt at `1,453,230` bytes, SHA-256 `824662c8f5d6b84a92097b14eaf4e342379f60922a4335c42a0ae58553b07afd` (`build.mjs --check` PASS, `offline_integrity_gate.py` `0` violations).
- **Focus 8 Wave 2 Verification:** `834 passed, 1 skipped, 0 failed` (11 pytest suites), `347/347` Genesis JS unit (31 files), `3/3` live Chrome Playwright E2E, `78` sealed Level-A files verified (`--verify-manifest-only`), `0` `litellm` imports, `0` `mellow` literals, `0` unexpected AGPL hits, `owner-inputs-v2.sha256` `5/5 OK`, `hive-ai` clean tracked at `c199c54`, `C:` `66.5 GB` free.
- **Debian 13 OS Image Rebuild:** Queued for Wave 4A from Wave-3-committed `HEAD` (Focus 6 evidence `ab658928…91b3` still attests `6e57f1a`).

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
