# HIVE v4 / HexGenieOS — Betelgeuse & OpenUltron Integration Checkpoint (Focus 14)

**Date:** 2026-12-19  
**Branch:** `hx/unified-v3` (workspace `D:\hive-work\unified-v3`)  
**Clean Rollback Git Ref:** `7d61598` (Focus 13 Wave 4: Debian 13.8 KVM 34/34 routes + §3.5 smoke + Capability Ledger `19/13/6/2 = 40`)  
**HIVE Core Repo (`D:\Repos\hive-ai`):** `c199c54` (`build/prototype`, untouched)  
**Audit & Cross-Family Review Chain:**
- **Plan Audit:** Claude Opus 5.5 (`APPROVE_WITH_MAJOR_REVISIONS` — confirmed ~70% of Phases 4–7 already built stronger in `hx/unified-v3`; caught 16 conflicts `C1–C16` and 8 security invariants `S1–S8`).
- **Wave 3 Adversarial Review:** Claude Opus 5.5 across 4 rounds (`r1 FAIL` -> `r2 FAIL` -> `r3 FAIL` -> **`r4 PASS_WITH_CHANGES`: 0 Blocking, 1 Important `I4-1`**, followed by `I4-1` + minor polish applied and re-verified on all 11 pytest suites).
- **Paid Spend (`D16`):** `$0.00` (zero paid API calls, zero cloud keys configured).

---

## 1. `CHANGED_FILES`

**Rollback Ref:** `7d61598` (`git checkout 7d61598 -- <path>` or branch rollback in `D:\hive-work\unified-v3`; **never** touch `D:\` root repo or push existing repos).

### Modified Files
1. `docs/ACQUISITIONS.md` — Recorded `ADOPT:betelgeuse` (`v0.10.0`, MIT, `NOT_PINNED` in `pins.yaml`) and `AUDIT_ONLY` rows for OpenUltron (`ultron-v1.1.0`, Apache-2.0) and OpenJarvis (`desktop-v1.0.5`, Apache-2.0).
2. `scaffold/gateway/qwen4_profile.py` — Added `build_betelgeuse_argv()`, pinned upstream provenance constants (`BETELGEUSE_PROVENANCE`, `QWEN4_DERIVATIVE_PROVENANCE`), hardened `validate_model_storage_path()` against `\\?\C:`, `\\.\C:`, UNC shares, and `Volume{}` GUID paths, pinned `bel-server(.exe)` basename, and restricted `alias` to `^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$`.
3. `scaffold/gateway/model_fit_trial.py` — Split `Betelgeuse-AI/sagittarius-a` drafter identity & upstream Apache-2.0 provenance from seat base license in `MODEL_SEATS["long_context_video"]` while keeping `drafter_license_cleared: False` and `license_gate_status: "blocked_unlicensed_drafter"`.
4. `scaffold/gateway/test_qwen4_gateway.py` — Added positive & negative tests for `build_betelgeuse_argv()` (loopback `${PORT}`, `:8080`/`:4000` refusal, D23 UNC/extended-C refusal, `.py`/`patch_mtp.py` refusal, `2048 MiB` floor, drafter gate, sequential default, non-bitwise batched opt-in, `.bat` exe refusal, leading-dash alias refusal).
5. `scaffold/gateway/test_model_fit_trial.py` — Verified `long_context_video` split drafter metadata and closed licence gate.
6. `scaffold/v4_runtime/device_mesh.py` — Added `DOMAIN_REMOTE_REQUEST`, `consumed_request_nonces` table, `sign_device_request()`, atomic M3 `revoke_all_devices()` ("Unpair all"), and `verify_device_request()` with mandatory body SHA-256 verification (never skipped on `None`), ±60 s window, store-retained nonce replay rejection, case-sensitive `/api/v4/` path allowlist, percent-decoded traversal/matrix-param/proxy refusal, model-port refusal, and explicit non-trust of `Tailscale-*` headers (`hardware_tested: False`).
7. `scaffold/v4_runtime/test_device_mesh_and_winops.py` — Added comprehensive security & revocation test suite for `verify_device_request()` and `revoke_all_devices()`.
8. `scaffold/harmonia/schema.py` — Kept `check_same_thread=True` default; added `init_vault_db_with_key()` and `open_isolated_db_connection(db_path, db_key_hex, busy_timeout_ms=150)` for independent cross-thread WAL connections (plaintext & SQLCipher).
9. `scaffold/harmonia/membrane.py` — Wrapped `_write_control()` in explicit `BEGIN IMMEDIATE` (preventing lost STOP updates & monotonic generation regressions), added `bump_generation=True` in `override("stop")`, and added `latch_stop_isolated()` with post-commit read-back verification.
10. `scaffold/harmonia_channels/__init__.py` — Protected `log_provenance()` with `membrane._conn_lock`.
11. `scaffold/harmonia_channels/approvals_and_uia.py` — Added `PilotTargetDescriptor` (fail-closed `""` integrity defaults), `classify_pilot_target()` (unconditional `high`/`system`/unknown integrity refusal, NFKD + `Cf`/`Mn`/`Me`/`U+034F`/`U+2800` strip, Cyrillic/Greek/Lisu homoglyph fold, mixed-script T3, alnum-compact & leet-compact credential/payment/destructive/multilingual matching), `pilot_window_command()` (T3 refusal on `target=None` or sensitive targets, `RecordingActuator` default), and isolated-thread `PilotAbortWatcher` (double-Esc / mouse-move -> `latch_stop_isolated()` with retries and fast `<1s` `on_stop` fallback).
12. `scaffold/harmonia_channels/test_harmonia_channels.py` — Added adversarial classifier probes, encrypted SQLCipher + plaintext `PilotAbortWatcher` tests, 200-iteration concurrent race test, and locked-DB fast-fail test.
13. `scaffold/v4_runtime/agui_gateway.py` — Added `wake_ack`, `thinking.{easy,normal,hard}`, `thinking:{easy,normal,hard}`, `tool_running`, and `speaking` aliases with explicit `effort`/`hint` metadata while preserving `B14` (`len(ORB_STATES) == 7`) and rejecting emotion names.
14. `scaffold/v4_runtime/test_v4_runtime.py` — Verified Focus 14 AG-UI aliases, `B14` 7-state invariant, and emotion-name rejection.

### Created Files
1. `scaffold/gateway/benchmark_receipt.py` — Matched-model, matched-quantization benchmark receipt schema & comparator (strict prefill/decode separation, fail-closed `NOT_RUN`, `$0` D16 gate, `>=2048 MiB` floor, authoritative `non_bitwise_warning`, nullable `phase_energy_j` rails).
2. `scaffold/gateway/test_benchmark_receipt.py` — Unit & adversarial tests for `benchmark_receipt.py`.
3. `docs/genesis-1217/v2/OPENJARVIS_AUDIT.md` — Read-only architectural audit of OpenJarvis (`4faf0f1f`, Apache-2.0) vs Spec v4 (rejecting PostHog beacon & duplicate orchestrator; adopting only nullable `phase_energy_j` schema fields).
4. `docs/handoffs/betelgeuse_openultron_checkpoint.md` — This checkpoint file.
5. `receipts/FOCUS14-BETELGEUSE-OPENULTRON-AUGMENTATION.yaml` — Focus 14 work-order receipt.

### Confirmed Untouched Invariants
- `os-image/` (0 changes — 18/18 Debian 13.8 KVM proof from Focus 13 `7d61598` stays valid)
- `scaffold/interface/genesis/` & `HexGenieOS.html` (SHA-256 `a30217c9c88851fe7a51c4d6654ef5ec1bbaca0e5f8340245e58629e5460c9fe` unchanged)
- `scaffold/config/llama-swap.yaml` (no un-admitted model entries added)
- `docs/genesis-1217/v2/owner-inputs-v2.sha256` (`5/5 OK`)
- `D:\Repos\hive-ai` (`c199c54`, untouched)
- MOM Inc. (`D:\MOM`, `D:\MOM Rig`, `D:\postiz`, `apps/alarm/`), LM Studio (`127.0.0.1:1234`, `openai/gpt-oss-20b` loaded), and `D:\` root git repo (all untouched).

---

## 2. `PINNED_PROVENANCE`

All upstream metadata verified read-only via GitHub API / `git ls-remote` / Hugging Face Tree API on 2026-12-19 (**zero** unpinned clones, **zero** `install.sh` executions, **zero** weight downloads until owner clearance):

| Component | Repo / Hub URL | Pinned Ref / Tag | Verified License | Key Artifact & SHA-256 | Local Admission Status |
|---|---|---|---|---|---|
| **Betelgeuse** | `https://github.com/Betelgeuse-AI/Betelgeuse` | `v0.10.0` (`14e996ab6dde304e9228ff833fc5872c849b9687`) | `MIT` | `betelgeuse-0.10.0-windows-x86_64-cuda13.zip` (`491,695,067` B): `73e229cd4c0fe68d58cd44fc83b61b4e65a313f99d05c76b06a4b527709db11e`<br>`betelgeuse-0.10.0-windows-x86_64-cuda12.zip` (`517,889,294` B): `670a01559ecb82303341969655f90af24f0b095cbfab3922e205df70b1bdc553`<br>`betelgeuse-0.10.0-linux-x86_64-cuda13.tar.gz` (`603,617,254` B): `43fb8c3eaad492f60a69ec91c6491f93777a046bc87eec9815c39bbd8c31b9a7` | `NOT_PINNED` in `pins.yaml` (software argv adapter ready) |
| **Sagittarius-A (DFlash2)** | `https://huggingface.co/Betelgeuse-AI/sagittarius-a` | `94f939c574afbe8c33aee717997969d8315371c0` | `Apache-2.0` | `Qwen4-35B-A3B-DFlash2-MXFP4.gguf` (`221,253,280` B): `98f618f2a6a0483f091bf52c821af20cecca4f6077b85152c9fc5141f96dff68` | `BLOCKED` (`drafter_license_cleared: False` pending owner sign-off) |
| **Qwen4-35B-A3B (Unsloth UD)** | `https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF` | `3260a77d6f04ad2a5b227b1915b6a1d148140fad` | `Apache-2.0` | `UD-IQ4_XS` shard 1 (`20,516,282,464` B): `9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832`<br>`UD-IQ4_XS` shard 2 (`11,520,258,240` B): `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` | `NOT_DOWNLOADED` (`D:\Models\qwen4` absent) |
| **Qwen4-35B-A3B (ISTA GSQ-RCO)** | `https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF` | `38e9fe264223145a2c0b52e77d569da0a1161e9f` (lastModified `2026-12-16`, post-2026-12-07) | `Apache-2.0` | `IQ3_XXS` shard 1 (`15,537,914,144` B): `6c9edd5ee7913f23bb57160408b0f9c7acf9d92354b84dcaba7bdbc0a0e5b033`<br>`Q3_K` shard 1 (`16,614,736,160` B): `9dfb9b4696d471f16497e8053fd209550858f3dd64ebee7e2572a6e76cfc54f5`<br>`ngram-BF16` (`40,960,917,696` B): `7acac59cc1bc60d702b85cb99bee81f9912a011b91e6051f836af5d45f70ad49`<br>`ngram-Q8_0` (`21,760,487,616` B): `537fac733dd303202d4d13e517fd27eb0726b4e6452a45ae6540fa5db067ba0e` | `NOT_DOWNLOADED` (`patch_mtp.py` permanently refused per `C10`) |
| **OpenUltron** | `https://github.com/codeWithNitish01/OpenUltron` | `ultron-v1.1.0` (`c80aa57818102074798c1379539412c5e11f9794`) | `Apache-2.0` | Pattern audit only (`neuralOrb.ts`, `phone_link.py`) | `AUDIT_ONLY` (not cloned/installed; ~70% already built stronger) |
| **OpenJarvis** | `https://github.com/open-jarvis/OpenJarvis` | `desktop-v1.0.5` (`4faf0f1f140b8188908099da8d7f1072a8cc559e`) | `Apache-2.0` | Pattern audit only (`docs/telemetry.md`, `docs/architecture/skills.md`, `src/openjarvis/telemetry/*`) | `AUDIT_ONLY` (not cloned/installed; PostHog analytics rejected) |

---

## 3. `CAPABILITY_REGISTRY_DIFF`

| Capability / Adapter | Target Module | OS Flag | Disposition | Notes / Restrictions |
|---|---|---|---|---|
| Betelgeuse `bel-server` argv builder (BasinKV + DFlash2 gated) | `scaffold/gateway/qwen4_profile.py` (`build_betelgeuse_argv`) | `cross-platform` (host Windows CUDA 12/13 or Linux CUDA 13; never inside Debian 13 `AF_UNIX` guest) | `ADOPT:betelgeuse` (prep) | Runs strictly behind `llama-swap` (`${PORT}`); refuses `:8080`/`:4000`, `C:`, UNC/`Volume{}`, non-GGUF, `<2048 MiB` VRAM floor, uncleared drafter, and non-bitwise batched unless opted in. |
| Matched-model BasinKV/DFlash2 benchmark receipt schema | `scaffold/gateway/benchmark_receipt.py` | `cross-platform` | `NEW` (schema) | Strict prefill vs decode separation, fail-closed `NOT_RUN`, `$0` cap, `>=2048 MiB` floor, nullable `phase_energy_j` (`cpu/gpu/dram/soc`). |
| Device-mesh "Unpair all" & Ed25519 remote request guard | `scaffold/v4_runtime/device_mesh.py` (`revoke_all_devices`, `sign_device_request`, `verify_device_request`) | `cross-platform` (host pairing; Pixel 10 hardware deferred per `D-PHONE`) | `EXTEND_EXISTING` | Case-sensitive `/api/v4/` allowlist, mandatory body SHA-256, ±60 s window, store-retained nonce replay table, ignores `Tailscale-*` headers, `hardware_tested: False`. |
| Pilot T3 classifier & isolated-thread hardware abort watcher | `scaffold/harmonia_channels/approvals_and_uia.py` (`PilotTargetDescriptor`, `classify_pilot_target`, `pilot_window_command`, `PilotAbortWatcher`) | `windows-only` (UIA metadata; `RecordingActuator` stays cross-platform default) | `EXTEND_EXISTING` | Real OS actuator stays `BLOCKED: needs grant`; double-Esc / mouse-move latches global `Membrane.latch_stop_isolated()` on independent WAL connection. |
| AG-UI 1.0 stream state aliases (`wake_ack`, `thinking.{easy,normal,hard}`, `tool_running`, `speaking`) | `scaffold/v4_runtime/agui_gateway.py` | `cross-platform` | `EXTEND_EXISTING` | Preserves `B14` (`<= 7` Orb states), refuses emotion names (`C7`), zero changes to Canvas 2D renderer or `HexGenieOS.html`. |
| OpenUltron Voice / Wake Word / STT / MediaPipe / History | `scaffold/voice/`, `scaffold/harmonia_channels/gestures_and_audit.py` | `cross-platform` | `ALREADY_BUILT_SKIP` | Already verified stronger in Focus 4–13 (`0.0099 ms` KVM barge-in, 0 CC BY-NC-SA weights, 14/14 H3 offline audit). |
| OpenUltron 10 emotion ASCII morphs | — | `unsupported / rejected` | `REJECT_CONFLICT` | Forbidden by v2 emotion-inference ban (`C7`) and `B14` (`<= 7` Orb states). |
| OpenJarvis PostHog analytics & `SystemBuilder` orchestrator | — | `unsupported / rejected` | `REJECT_CONFLICT` | Violates `R2` offline-first & single HIVE source of truth (`OPENJARVIS_AUDIT.md`). |

---

## 4. `BENCHMARK_RECEIPT`

Observed host hardware (read-only `nvidia-smi`, 2026-12-19): **NVIDIA GeForce RTX 5070 Ti (16,303 MiB VRAM, driver 610.88, SM120)**; incumbent LM Studio (`127.0.0.1:1234`, `openai/gpt-oss-20b@mxfp4`) resident (`12,288 MiB` used / `3,710 MiB` free) and preserved untouched.

| Model | Quantization | Engine / Arm | Context | Prefill t/s | Sustained Decode t/s | TTFT (ms) | Draft Accept % | Peak VRAM / RAM (MiB) | Tokens (P/C/G) | Paid USD | Status & Honesty Note |
|---|---|---|---:|---:|---:|---:|---:|---|---|---:|---|
| `Qwen/Qwen4-35B-A3B` | `UD-IQ4_XS` | `llama.cpp b12977` / `baseline` | 4096 / 16384 / 32768 | `null` | `null` | `null` | `null` | `null` / `null` | `null` | `$0.00` | `NOT_RUN` — weights not downloaded/admitted in `D:\Models\qwen4` |
| `Qwen/Qwen4-35B-A3B` | `UD-IQ4_XS` | `betelgeuse v0.10.0` / `basinkv` | 4096 / 16384 / 65536 | `null` | `null` | `null` | `null` | `null` / `null` | `null` | `$0.00` | `NOT_RUN` — `betelgeuse` not pinned in `pins.yaml`; weights not admitted |
| `Qwen/Qwen4-35B-A3B` | `GSQ-RCO IQ3_XXS` (+ `--ple`) | `betelgeuse v0.10.0` / `basinkv` | 4096 / 16384 / 65536 | `null` | `null` | `null` | `null` | `null` / `null` | `null` | `$0.00` | `NOT_RUN` — derivative quant + n-gram weights not admitted |
| `Qwen/Qwen4-35B-A3B` | `UD-IQ4_XS` / `GSQ-RCO` | `betelgeuse v0.10.0` / `dflash2_sequential` | 4096 / 16384 | `null` | `null` | `null` | `null` | `null` / `null` | `null` | `$0.00` | `NOT_RUN` — `drafter_license_cleared: False` (`Betelgeuse-AI/sagittarius-a`) |

---

## 5. `SMOKE_TEST_AND_FALLBACK_PROOF`

- **Genesis / Stage 1A ("Hold the orb") & Calm Mode Regression:** **385 / 385** Node unit tests passed across all 36 `scaffold/interface/genesis/*.test.mjs` files (`calm-contract.test.mjs`, `orb-hold.test.mjs`, `powervr-agui-adapter.test.mjs`, etc.), `HexGenieOS.html` SHA-256 unchanged (`a30217c9...`).
- **Focus 14 Backend, Gateway, Router, Membrane, Pilot, Device Mesh & Debian 13 Static Suites:** **424 / 424** pytest passed across 11 suites with pinned venv `D:\Plans\hexGenieOS\runtime\python` (0 failed, 0 skipped), including:
  - `DirectRouter` fallback & loopback enforcement (`test_v4_router.py`), `vram_swap` LM Studio restore (`test_vram_swap.py`), `qwen4_profile` & `model_fit_trial` (`test_qwen4_gateway.py`, `test_model_fit_trial.py`), and `benchmark_receipt` (`test_benchmark_receipt.py`).
  - `PilotAbortWatcher` isolated WAL STOP latch (plaintext + encrypted SQLCipher + 200-iteration concurrent race + `<1.0 s` locked-DB fast-fail) & `classify_pilot_target` T3 refusal (`test_harmonia_channels.py`, 14/14 H3 offline audit `network_attempts == 0`).
  - `DeviceMeshStore.verify_device_request` & `revoke_all_devices` unauthenticated/tampered/replayed/revoked/SSRF/Tailscale-header rejection (`test_device_mesh_and_winops.py`).
  - `AgUiGateway` `B14` 7-state invariant & emotion rejection (`test_v4_runtime.py`).
  - Debian 13.8 desktop static invariants (`test_debian13_desktop.py`).
- **Cross-Family Independent Verification:** Claude Opus 5.5 Wave 3 r4 returned **`PASS_WITH_CHANGES` (0 Blocking, 1 Important `I4-1`)**; `I4-1` (`isalnum()` compact separator stripping) + minor fixes were applied and re-verified.

---

## 6. `OPEN_BLOCKERS` (Owner Rulings Needed to Proceed Beyond Software Prep)

1. **Owner Clearance for Qwen4 Derivative Quants + Sagittarius-A Drafter + Betelgeuse Binary Pin (`C4` / `C9`):** Upstream repos are all verified `MIT` / `Apache-2.0` with exact SHA-256 hashes above, but `AGENTS.md` requires explicit S0-02 `pins.yaml` admission and owner clearance before downloading ~20–60 GB of GGUFs to `D:\Models\qwen4` or installing `betelgeuse-0.10.0-windows-x86_64-cuda13.zip` to `D:\Plans\hexGenieOS\runtime\tools\betelgeuse\v0.10.0\`.
2. **Real Windows Pilot OS Input-Injection Grant (`C13`):** `RecordingActuator` remains the default; enabling real Win32/UIA input actuation requires an explicit owner grant (`AGENTS.md` §No unapproved effects).
3. **Tailscale Network-Service Install & Physical Pixel 10 Pairing (`C8` / `D-PHONE`):** Held for end-of-build phone checks per `OWNER_SETTINGS.md`; `device_mesh` software auth/revocation guard is verified (`hardware_tested: False`).
4. **Assistant-State Expressive Shapes Ruling (`C7`):** Emotion inference and emotion-labelled shapes remain forbidden; if Ian wants non-emotion assistant-state glyph shapes, an explicit ruling is required without breaking `B14` (`<= 7` Orb states) or `HV4-09` Calm Mode.
