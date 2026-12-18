# HIVE + GenieOS Consolidated Spec v4 — Reconciliation Delta

**Status:** Active integration overlay (slots below `OWNER_SETTINGS.md` [1] and `HexGenieOS-Unified-Build-Plan-v3.md` [2] until owner signs `D1`)
**Date:** 2026-12-18
**Base Commit:** `hx/unified-v3` @ `6e57f1a189de30bdc68ab6e6de34d75ed6afb869` (Focus 6 — Debian 13.8 Sway Desktop OS + RAUC/GRUB A/B rollback + cross-OS launcher)
**Source Spec:** `docs/genesis-1217/v2/HIVE_GenieOS_Consolidated_Spec_v4.md` (verbatim copy; the 5 files in `owner-inputs-v2.sha256` remain untouched)

> **Sole Orchestration Note (2026-12-18):** Owner transferred sole build orchestration to thread `HIVE GenieOS Build Orchestration Plan` (`92a04fd5`) after Focus 6 committed cleanly at `6e57f1a`, explicitly requiring **Claude reviews and checkers** across integration and subsequent waves. *(Pending owner confirmation/recording of this takeover and the Focus 7 plan amendment in `OWNER_SETTINGS.md`.)*

---

## 1. Spec Reconciliation Table (`v4` vs. Binding Rulings & Built State)

| v4 Item | v4 Says | Binding Ruling / Built State | Disposition |
|---|---|---|---|
| `D1` | Authoritative plan pending | Plan v3 + `OWNER_SETTINGS.md` lead until Ian signs `D1` | **Pending owner sign-off** (overlay active; does not block Focus 7 integration) |
| `D7` / `X02` | OBS coexistence pending; 6-row baseline | `D-OBS`: OBS permanently dropped | **Resolved by `D-OBS`**: generic GPU-consumer detection active; `obs_on` rows marked `not_applicable_d_obs` in `vram_broker.py` |
| `D8` / `5.3` | Fedora `bootc` prod, Debian CI-only | `D-OS-BASE`: Debian 13 is the product OS (Focus 6 committed `6e57f1a`); Fedora `bootc` parked | **Keep Debian 13**; v4 §5.3 Fedora `bootc` is NOT executed; AVSR & `computer-use-linux` wait for bare-metal Linux cutover |
| `D9` / `X02` | Hybrid WebGL2 + A2UI 1.0 | `R1` Canvas 2D glyphs (`engine.mjs` has no WebGL) | **Keep Canvas 2D frozen/additive**; `powervr-agui-adapter.mjs` exposes AG-UI reducer & dormant PowerVR guardrails |
| `D10` | User-granted promotion | Compatible with Membrane T0–T3 + `scaffolding_level` | **PARTIAL** — demotion (`reject`/`rejected`/`undo`/`undone`) + Harmonia provenance wired via `TrustRegistry` (`/api/v4/trust/outcome`); grant/promotion routes, Membrane T0–T3 mapping, and user-key custody remain **deferred pending owner `D10` ruling** (Coordinator currently generates/holds the Ed25519 user key under `state_root/v4_keys/`) |
| `D11` | AVSR opt-in on desktop + webcam | `D-PHONE`, Charter §3.6 | **Compatible** (post-Linux cutover) |
| `D12` / `X11` | Ollama through Phase 3 | `llama-swap v282` + `llama.cpp b12977` + `Strata :8081` + LM Studio incumbent | **Keep live serving stack** |
| `D13` | Public brand TBD (`Kosm`/`Cosm`) | `Q1` adopted: keep `HexGenieOS` / `Genie` / `Genesis` | **Pending owner re-confirmation** only if Ian wants to reopen `Q1`; code IDs stay frozen |
| `X51` | Community packs Rule 2 exemption | Covers (`M61`) in Stage 6; Game Pass unlocks parked post-core | **Covers only, zero unlocks**: both `v4_forge/a2ui_covers.py` and `stage6/covers.py` enforce zero FOMO, streaks, numeric badges, or push triggers |
| `3.1` | Remove LiteLLM; `httpx` + `tenacity` | Host gateway pins `litellm[proxy]==1.113.3` (`:4000`) & `D-LOCAL-MODEL-QWEN4`; `D16` = `$0` paid spend | **Do NOT remove host LiteLLM without owner ruling.** All new `v4_*` and `stage6` modules import **zero** `litellm` and zero cloud SDKs; Debian vendor wheels contain no `litellm` |
| `3.2` | `faster-whisper==1.2.1`, `av<19`, thread cap, sentence-split TTS | Live uses `small.en int8`, Voicebox/SAPI5, `faster-whisper==1.2.1`, `av==18.1.1` | **Integrated** via lazy `safe_whisper_config()` thread cap + `av<19` check in `stt.py` and `synthesize_sentences()` in `tts.py` |
| `3.4` | 12 frozen unseen tasks | Not yet authored; `hive-ai` has `video_mission.py`/`code_mission.py` | **Next wave** (must be authored outside builder lanes with hashed manifest committed before first run) |
| `3.5` Export | `hive export --all` | `scaffold/harmonia/export.py` (`graceful_exit_export`) exists | **Next wave**: extend `graceful_exit_export`; do not build a second exporter |
| `3.5` `U01–U27` | `level_a_u_matrix.md` from Dec 8 baseline | No Dec 8 `U01–U27` source file exists in `docs/genesis-1217`, `BUILD_PLAN.md`, or `MASTER_BUILD_PLAN.md` | **BLOCKED (source missing)** — do NOT fabricate rows; locate Dec 8 baseline file first |
| `P.3` | `uv.lock`, Python 3.12 | Repo uses `requirements*.lock` (`--require-hashes`), host runtime 3.11.9, Debian 13 image 3.13 | **Keep existing lock scheme** |
| `P.4` | `Built-By:` / `Reviewed-By:` trailers | Repo uses receipts | **Apply trailers starting with this integration commit onward** |
| `0.2` / `P.5` | No linked worktrees / calendar timeboxes | `AGENTS.md` uses worktrees; HV4 `C10` forbids calendar blocks | **`AGENTS.md` + `C10` win** |
| `1.2` / `1.3` / `1.4` | SQLite ledger, revocations, spend reserves | `D:\Repos\hive-ai` already has OpenSSH `capability_registry.py` + JSONL `usage_ledger.py` + `resource_leases.py` | **Keep `hive-ai` clean at `c199c54`.** Lane B's SQLite ledger & duplicate revocations remain **unwired** until Ian rules on `D1` |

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

## 4. Build & Review Provenance (Cross-Family Separation)
| Component | Builder | Hardener / Fixer | Wave 3 Independent Reviewer |
|---|---|---|---|
| `scaffold/v4_forge/` + `scaffold/config/*.yaml` | Claude Opus 5.5 | Gemini 4 Neon | Claude Opus 5.5 / Fable 5.2 + Grok 4.7 |
| `scaffold/v4_governance/` | Claude Sonnet 5.5 | Gemini 4 Neon | Claude Opus 5.5 / Fable 5.2 + Grok 4.7 |
| `scaffold/v4_runtime/` + `powervr-agui-adapter.mjs` | Gemini 4 Neon | Claude Sonnet 5.5 | Grok 4.7 + Claude Opus 5.5 |
| `scaffold/stage6/` | Claude Opus 5.5 | — | Grok 4.7 + Claude Fable 5.2 |
| `scaffold/interface/genesis/stage6-panels.mjs` | Gemini 4 Neon | — | Claude Opus 5.5 / Fable 5.2 |
| Focus 7 integration seams (`server.py`, `places.mjs`, `main.mjs`, `coordinator-client.mjs`, `stt.py`, `tts.py`, `vram_swap.py`, `code_and_skills.py`) | Orchestrator (Gemini Neon) | — | Claude Opus 5.5 + Claude Fable 5.2 + Grok 4.7 |
