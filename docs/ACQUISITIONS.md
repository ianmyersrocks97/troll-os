# ACQUISITIONS: adopt-vs-build table (v2, 2026-12-12)

Check here before writing any component. Every row's **pin** is `NOT_PINNED` until S0-02 writes `pins.yaml`; nothing is installed from this table directly. Licences are as published; re-check them at the pinned version (R09). Changes from the Review's §4 are marked **v2**.

## Spine
| Need (IDs) | Adopt | Licence | Pin | First test | v2 notes |
|---|---|---|---|---|---|
| Model gateway, fallback, lane tagging (R02, A05, HIVE-412/513, ALT:HIVE-517/518) | **LiteLLM proxy** | MIT core | digest only | S0-03 health + S0-05 injected fault | **v2:** two malicious releases in 2026 → digest pin, rootless read-only container, no secrets, break-glass path. Budgets need Postgres (D16). |
| Model residency / TTL (O06–O07, HIVE-417/525) | **llama-swap** (alt: llama-server router mode) | MIT | release + SHA-256 | load/unload timings, `ttl`, groups | Windows CUDA build on the host |
| Inference runtimes (HIVE-401–416) | **llama.cpp**; LM Studio = frozen host incumbent; **Magnitude** challenger; **Betelgeuse** optional `llama-swap` challenger (`ADOPT:betelgeuse`, `v0.10.0` @ `14e996ab`); vLLM only for NVFP4/batching tests | MIT / closed / Apache-2.0 / MIT / Apache-2.0 | release + SHA-256 (`betelgeuse`: `NOT_PINNED` in `pins.yaml` until S0-02 pin) | same Inspect suites + matched-quant benchmark receipt per arm | **v2:** LM Studio is closed, so it stays host-only, never in the image. **Focus 14:** Betelgeuse runs strictly behind `llama-swap` (`${PORT}`), never standalone `:8080`, preserving 2048 MiB VRAM floor; Sagittarius-A drafter stays gated until owner clearance. |
| Assistant reference patterns (Focus 14 audit) | **OpenUltron** (`AUDIT_ONLY`, `ultron-v1.1.0` @ `c80aa578`); **OpenJarvis** (`AUDIT_ONLY`, `desktop-v1.0.5` @ `4faf0f1f`) | Apache-2.0 / Apache-2.0 | `NOT_PINNED` (no clone or install) | pattern audit only (`OPENJARVIS_AUDIT.md`) | **Focus 14:** ~70% already built stronger in `hx/unified-v3`; never bundle full apps, OmniRoute, duplicate history DBs, or PostHog telemetry. |
| Verifier spine, holdouts (W03, HIVE-561–566, ALT:HIVE-508/509/575/576) | **Inspect AI** | MIT | version + hashes | `scaffold/evals/hive_sql/test_harness.py` (PASS in sandbox) | **v2:** canary strings in holdouts |
| Local gateway audit + tamper-evident agent harness (Focus 21, `docs/genesis-1217/SOVEREIGN-HARNESS.md`) | **sovereign-llm-harness** (owner's own code, vendored at `scaffold/sovereign_harness`, stdlib only) | **HOLD**: owner's own code, no licence file | `NOT_PINNED` (source repo has no commits); sha256 over file list in `scaffold/sovereign_harness/PROVENANCE.md` | `scaffold/sovereign_harness` pytest suite + `scaffold/v4_runtime/test_harness_adapter.py` | HIVE profile only (`config.hive.json`): listens `127.0.0.1:8787`, falls back to llama-swap `:8080`, remote egress off, no redirects, no proxy env. Its docker/llama launchers stay inert (`:8081` is Strata). |
| Durable jobs (W05, HIVE-510/531/535/536/225) | **DBOS Transact** | MIT | version + hashes | `scaffold/durable/test_crash_resume.sh` (PASS in sandbox) | SQLite now; the shared Postgres later |
| Usage ledger (O15, HIVE-526/527) | **OpenTelemetry Collector** (file exporter) ← LiteLLM `otel` callback + CLIs' OTel export | Apache-2.0 | digest | S0-07 recompute test | **v2:** replaces Langfuse as the Slice 0 ledger; Langfuse optional later on the dev box |
| Traces UI (T80, T87) | **Langfuse** (dev workstation only) | MIT core | digest | ingest the same OTLP | needs Postgres + ClickHouse + Redis + object storage |
| Work-order runner (06 §3) | **`scaffold/runner/run_workorder.py`** (git worktrees + headless CLIs) | ours | – | dry-run PASS; S0-08 real runs | **v2:** Vibe Kanban becomes an optional viewer (its company shut down Apr 2026; now community OSS) |
| Process/resource leases (A06, R10, W06, HIVE-522) | systemd-run scopes, Windows Job Objects, nvidia-ml-py, obs-websocket | OS / BSD-3 / GPL-2.0 | version | grandchild cleanup; OBS frame-drop delta | obs-websocket needs D17(d) |
| Sandboxing tools/MCP (A07–A08, HIVE-541–550, ALT:HIVE-545) | **ToolHive** + Anthropic **`srt`** | Apache-2.0 / Apache-2.0 | digest / version | path-traversal + egress-denial fixtures (W04) | `srt` Windows support is alpha |
| Policy evaluation (W04) | **Cedar** | Apache-2.0 | version | grant allow/deny fixtures | HIVE keeps grant records |
| Supply chain (R09, W10, HIVE-548/549/166) | cosign, Syft, **Grype/OSV-Scanner**, ScanCode/REUSE, uv `--require-hashes --no-build`, HF pinned revisions, OpenSSF model-signing | mostly Apache-2.0/MIT | version + hashes | S0-02 tamper fixtures | **v2:** Trivy only if digest-pinned (its Action was the Mar 2026 entry point); replaces the Audit's BIP340 idea (X29) |
| Model admission (X27) | **`tools/admit_model.py`** (S0-02): GGUF/safetensors only, hash, licence, size | ours | – | S0-02 negatives | **v2:** new; runs before any benchmark |
| Finding better local models (Model Scout, `docs/MODEL_SCOUT.md`) | **`scaffold/scout/`** (`NEW`: `tools/admit_model.py` only checks a file already chosen and `huggingface_hub` picks its own hosts, cache and token, and the scout needs one small auditable door; reuses the signed history, trial comparator, process limits and pinned ONNX Runtime) | ours | – | `scaffold/scout/test_scout.py` | adds no library; downloads only after an exact yes |
| GUI apps / CLI toolchains (D08, E03) | Flatpak + distrobox | LGPL / GPL | commit | `flatpak update --commit=<old>` rollback | |
| OS image, signed updates, rollback (W14, W20, E12) | **ublue image-template (bootc)** on `base-main` + nvidia-open akmods stage; bootc-image-builder | Apache-2.0 (verify) | every `FROM` by digest | S0-09 VM boot + rollback | **v2:** template PR #143 adds NVIDIA to any base, instead of `FROM *-nvidia`; confirm at pin time |
| Paired devices (A10, R08, W19) | Tailscale or Headscale; DBOS queues or Ray; llama.cpp RPC | BSD-3 / BSD-3 / Apache-2.0 / MIT | version | PC-pair test | skip exo for NVIDIA PCs |
| Agent rules | AGENTS.md (+ `CLAUDE.md` → `@AGENTS.md`) | open | – | – | |
| Skills / recipes / packs (T28, E23, HIVE-425/593, ALT:HIVE-528) | **Agent Skills `SKILL.md`** + `hive.capability.yaml` sidecar | Apache-2.0 spec | spec version | validate with skills-ref | **v2:** `metadata` is string→string, so the capability record goes in the sidecar |

## Capability engines (unchanged from Review §4.2 except where marked)
| Need | Adopt | Notes |
|---|---|---|
| Character engine (W13) | Open-LLM-VTuber + sherpa-onnx, faster-whisper, Silero VAD, Kokoro/Piper | avatars per D15 (VRM/Inochi2D default) |
| Voice/persona model | Nemotron 3.5 Bolt E2B/E4B | OpenMDW 1.1 in the licence matrix |
| Docs → Markdown | Docling or MarkItDown; Pandoc; LibreOffice headless; OCRmyPDF | |
| Diagrams (HIVE-626) | Kroki | |
| CAD / geometry (W12) | build123d (+ MCP wrapper), manifold3d, trimesh; Sculta for fast meshes | Sculta is polyhedral, not B-rep; GPL |
| Video / audio | FFmpeg, MLT/melt, OpenTimelineIO, PySceneDetect; Ardour, Demucs, pyloudnorm | |
| Game dev | Godot 4 headless export (Jolt built in ≥4.4), GdUnit4/GUT, Phaser | X18/X19/X22 |
| Android | Gradle CLI, ADB, scrcpy, Maestro | Endless Corgi APK test (W22) |
| Prompt/recipe optimisation | DSPy `GEPA`; Optuna; pyribs | |
| Memory | SQLite FTS5 + sqlite-vec in the canonical Store | Graphiti only if a graph DB is accepted |
| Outbound MCP | FastMCP / MCP Python SDK | |
| Object detection (HIVE-468) | **v2:** YOLOX or RT-DETR from Apache-2.0 upstream via ONNX Runtime | Ultralytics is AGPL → D13 |
| LoRA / steering (W25, ALT:HIVE-558/559) | Unsloth, PEFT/TRL; llama.cpp `--lora` and control vectors | **v2:** locally built vectors only; research lane; promotion receipt before default |
| Desktop/browser automation | Playwright; AT-SPI + ydotool (Linux, needs W04 grant); pywinauto (Windows host) | |

## Operational & Personal-Data App Dispositions (Wave 4 Audit & Wave 5 Owner Decisions, 2026-12-25)

Recorded from [Claude audit: HexGenieOS Master Engine \& Build Plan (2)](t3-thread://v2/50b34497-15f3-472e-bf5c-62b0014ba111/thread:delegated-task:command%3Amcp%3A47756ae2-d788-40bf-ad72-2b9404413a28%3Adelegate-task%3Aclaude-audit-hx-engine-matrix-20261225-r1) and Ian's 2026-12-25 approval (`"Yes to all of recommendations"`, recorded in `docs/genesis-1217/v2/OWNER_SETTINGS.md`; details in `docs/MASTER_ENGINE_PLAN_AUDIT_2026-12-25.md`). Nothing below is pulled, started, or cleared for OS images; root `pins.yaml` stays frozen. Separate external loopback containers are described as "separate process; counsel review pending".

| App (Engine / Role) | Published Licence | Pin | Legal Sign-Off | OS Image (`bootc` / Debian 13) | Non-Colliding Port | Adopt-First Notes vs Existing Catalog |
|---|---|---|---|---|---|---|
| **Actual Budget** (Engine 9, personal finance) | MIT | `PINNED_NOT_PULLED` (`ops/ops_containers/ops-pins.json`, `v26.12.0-alpine`, `sha256:a846c0e2...`) | `HOLD (D13 counsel)` | `HOLD` (pin, notices, dep review) | `127.0.0.1:18610` | Owner-approved first pin (`2026-12-25`), rootless Podman in `D:\WSL\hexgenie`. `v26.12.0` (1 Dec) meets 7-day age. Image SBOM/Grype scan required before pull/start. Start with local `P0` CSV import (`ops_finance.py`); defer `@actual-app/api` until hashed lockfile + `--ignore-scripts`. |
| **Firefly III** (Engine 9/10 candidate) | AGPL-3.0 | `REJECTED_DUPLICATE` | `HOLD (D13 counsel)` | **Forbidden** | `127.0.0.1:18620` (plan `:8080` collides with `llama-swap`) | Rejected by 2026-12-25 owner ruling (kept Bigcapital `HIVE-488`). `v6.7.24` (25 Dec) also failed 7-day age. |
| **Bigcapital** (Engine 10, accounting, local `D:\Repos\bigcapital-local`) | AGPL-3.0 (`app/LICENSE`; no root `LICENSE`) | `KEEP_EXTERNAL` (`HIVE-488`, local `D:\Repos\bigcapital-local`) | `HOLD (D13 counsel)` | **Forbidden** | `127.0.0.1:8085` (existing local setup) | Confirmed kept per 2026-12-25 owner ruling. Live code uses `BigCapitalAdapter` for `HIVE-488` (catalog lists GnuCash/hledger/Beancount). External process only; live reads require owner go. |
| **Dolibarr** (Engine 11, Business/ERP) | GPL-3.0 | `HOLD_UNTIL_NEEDED` | `HOLD (D13 counsel)` | **Not in release images (`OD11`)** | `127.0.0.1:18630` (plan `:8081` collides with Strata) | Held until real need (2026-12-25). `24.0.4` (25 Nov) meets 7-day age. Test shared Postgres backend first; MariaDB deferred unless Postgres fails Dolibarr testing. Compare vs `HIVE-072`, `HIVE-076`, `HIVE-500`. |
| **ERPNext** (Engine 11 upgrade path) | GPL-3.0 | `HOLD_UNTIL_NEEDED` | `HOLD (D13 counsel)` | **Not in release images (`OD11`)** | unassigned | Held until real need (2026-12-25). `v15.129.5` (24 Dec) fails 7-day age; heavy stack. Compare vs `HIVE-500`. |
| **Twenty CRM** (Engine 12, CRM) | Mixed: AGPL-3.0 + commercial Enterprise files + MIT packages | `HOLD_UNTIL_NEEDED` | `HOLD (D13 counsel)` | **Forbidden** | `127.0.0.1:18640` (plan `:3000` collides with active WSL relay) | Held until real need (2026-12-25); CRM data class confirmed `P0`. `v2.75.0` (~23 Dec) fails 7-day age. Requires worker + `ENCRYPTION_KEY`; MCP must use ToolHive/`srt` and register in `scaffold/config/apps.yaml`. Compare vs `HIVE-481` (SQLite CRM / `ops_contacts.py`). |
| **wger** (Engine 13, Health & Fitness) | AGPL-3.0 | `PINNED_NOT_PULLED` (`ops/ops_containers/ops-pins.json`, `2.7.0`, `sha256:1c5789b9...` + Postgres `16.16-alpine` + Valkey `8.1.12-alpine` + Nginx `1.30.9-alpine`) | `HOLD (D13 counsel)` | **Forbidden** | `127.0.0.1:18650` (plan `:8000` used in tests) | Owner-approved second pin (`2026-12-25`), external loopback rootless Podman in `D:\WSL\hexgenie`. `2.7` (3 Sep) meets 7-day age; v2.7 uses `routine`/`workoutsession`/`workoutlog`. OSV `PYSEC-2023-143`/`PYSEC-2023-144` (unbounded PyPA range) + image SBOM/Grype scan required before pull/start. Writes need explicit approval; historical scores protected (`OWNER_SETTINGS.md:154`). |
