# HexGenieOS Master Engine & Build Plan Audit (2026-12-25)

**Audited target:** `HexGenieOS Master Engine & Build Plan (2).md` against `hx/f21-w1-1220` @ `2c14c51` (Wave 4 branch `hx/engine-wave4-1225` starts from `adf4e48`, which includes `2c14c51` + `hx/worldtree-env-1225`).  
**Independent read-only audit:** [Claude audit: HexGenieOS Master Engine \& Build Plan (2)](t3-thread://v2/50b34497-15f3-472e-bf5c-62b0014ba111/thread:delegated-task:command%3Amcp%3A47756ae2-d788-40bf-ad72-2b9404413a28%3Adelegate-task%3Aclaude-audit-hx-engine-matrix-20261225-r1) (Claude Opus 5.6, effort `high`, read-only).  
**Method:** static reading, two in-memory policy probes, a read-only listener check on this PC, and public upstream pages read on 2026-12-25. No containers, installs, or repo test suites were run during the audit.

## Verdict

**Do not build the plan as written.**
- The license isolation idea is sound, and most of Engines 1–8 already exist in the repo.
- §3 (patience rewards) breaks the 2026-12-24 `X51` ruling (`OWNER_SETTINGS.md:134`).
- §4.3 (compose file) breaks the pin, port, database, and sandbox rules.
- §4.1 (`hive-v4/*.ts`) would duplicate the live Python and vanilla ESM code.
- A clean `$0` Wave 4 (`W4-1`–`W4-8`) is unblocked and built natively inside the existing repo layout.

## 0. Findings to Act On First

| # | Severity | Finding | Evidence |
|---|---|---|---|
| **F1** | **High (live bug, not caused by the plan)** | Mesh code reads Charter data classes backwards. In the binding Charter, **P0 is the most private (strictly local) and P2 is public**. `should_offload_task` previously blocked `P2` and allowed `P0` to leave the PC (`P0 → offload True`, `P2 → disallowed`), while `profession_pack.py` tags bookkeeping and health as `P0`. Tests locked the wrong behavior in. | Charter `:269-271`; `node_capability.py:31,643-648`; `test_node_capability.py:290-312`; `profession_pack.py:50,74`; `server.py:6028` |
| **F2** | **High** | `POST /api/v4/mesh/jobs/dispatch` accepted no `data_class`, so dispatch could not refuse private (`P0`/untagged) work. | `server.py:5894` |
| **F3** | **High** | Patience multiplier (`1.0x → 2.5x`) and "Patience credits" conflict with `X51`. The previous `focus11-ui.test.mjs` regex did not catch `"Patience multiplier 2.5x"`, `"Patience credits"`, `"Kiln Timer"`, or `"tokens"`. | `OWNER_SETTINGS.md:134`; `focus11-ui.test.mjs:799` |
| **F4** | **High** | Three of five proposed ports collide: `8080` (`llama-swap`), `8081` (`Strata`), and `3000` (active WSL relay listener on this PC); `8000` is used as a test URL (`test_f13_files.py:798`). | §2 Ports |
| **F5** | **Medium** | Firefly III duplicates an existing accounting route: `BigCapitalAdapter` for `HIVE-488`, with Bigcapital on `:8085`. | `code_and_skills.py:912-962`; `catalog_registry.py:186` |
| **F6** | **Medium** | `_require_t2_approval` trusted any caller-supplied dict with `approved: True` and a non-empty `approval_id` without verifying a stored user-confirmed Proposal. | `code_and_skills.py:850-866` |

**Audit clarifications:**
- Charter `M3` says HIVE cannot edit the membrane (`:96`); STOP is `M4` (`:97`). User-only and guest checks are Coordinator extensions of `M3`.
- STOP returns `409` on `/api/v4/*` (`server.py:5892`), and **`423`** on play and Focus 17 routes (`f17_http.py:186`). New routes follow their route family.
- `B21` is in Consolidated Spec v4 `:300`, not in the Charter.

## 1. License and Isolation (`D13`, `OD11`, `A5`)

All legal sign-off is **HOLD: needs D13 counsel**. Licenses below are as published upstream on 2026-12-25; this is **not** a legal clearance. External loopback containers should be described as **"separate process; counsel review pending"**, never "never taint".

| Component | Published License | User-Started External Loopback Container | Inside Debian 13 / Fedora `bootc` Image |
|---|---|---|---|
| Actual Budget | MIT | Policy-compatible once pinned | HOLD: pin, notices, and dependency review |
| Firefly III | AGPL-3.0 | Policy-compatible once pinned | **Forbidden** |
| Dolibarr | GPL-3.0 | Policy-compatible once pinned | **Not in release images (`OD11`)** |
| ERPNext (upgrade path) | GPL-3.0 | Same as Dolibarr; heavier stack | **Not in release images (`OD11`)** |
| Twenty CRM | **Mixed:** AGPL-3.0, commercial "Enterprise" files, MIT packages | HOLD: "AGPL-3.0" label in plan is incomplete | **Forbidden** |
| wger | AGPL-3.0 | Policy-compatible once pinned | **Forbidden** |
| Bigcapital (already local) | AGPL-3.0 (`app/LICENSE`; no root LICENSE) | Already external (`:8085`) | **Forbidden** |
| MyR5 modules | Owner's code | n/a | `Q-H` covers **two named files only**, not all of MyR5 |

- **Image rule:** `OWNER_2026-12-12.md:13`, `decisions/D13.md`, `MASTER_BUILD_PLAN.md:92`, `OD11` at `:741`.
- **External-process rule:** `Q-H` at `OWNER_SETTINGS.md:34`, `D-LOCAL-ROOTS-ALL` at `:52`.
- **`A5` also bans** new accounts, privileged installs, and live financial activation (`MASTER_BUILD_PLAN.md:88`).
- **Inventory fix:** `docs/genesis-1217/stage0/LOCAL_INVENTORY.md` previously reported no license file for `bigcapital-local`; `app/LICENSE` is `AGPL-3.0`.
- **Related catalog rows (adopt-first comparison required):** `HIVE-072` (Invoices: template + calculation script), `HIVE-076` (Invoice field extraction: small LLM + OCR + parser), `HIVE-481` (Contacts: CRM / SQLite-based CRM), `HIVE-488` (Bookkeeping: GnuCash / hledger / Beancount; live code uses Bigcapital), `HIVE-500` (Integrated CRM, inventory, and accounting via Coordinator + APIs).

## 2. Ports

**Key ports already in use:** `1234` (LM Studio), `11434` (Ollama), `4000` (retired LiteLLM, blocked), `8080` (`llama-swap`), `8081` (Strata), `8765`/`8766` (Coordinator & telemetry), `8787` (sovereign harness), `8791` (Laya), `8796–8799` (App Forge MCP/tests), `4007` (Postiz), `8085` (Bigcapital), `5600` (ActivityWatch), `8123` (Home Assistant), `8188` (ComfyUI), `4318` (OTel), `4456` (OBS), `3773` (T3), `10102` / `10200–10400` / `17493–17494` / `18887` (big-model, Wyoming, media lane, guest probe), `9100`/`9101`/`9123` (test fixtures). Active WSL relays on this PC at audit time: `3000`, `4007`, `5440`, `5678`, `7233`.

`kiosk_contract.py` binds **no TCP port** — it uses a Unix socket and a GET-only allowlist.

| Service | Plan Port | Result | Non-Colliding Replacement (`127.0.0.1` only) |
|---|---|---|---|
| Actual Budget | `5006` | Free, common default | `127.0.0.1:18610` |
| Firefly III (only if chosen over Bigcapital) | `8080` | **Collides: `llama-swap`** | `127.0.0.1:18620` |
| Dolibarr | `8081` | **Collides: `Strata`** | `127.0.0.1:18630` |
| Twenty CRM | `3000` | **Collides on this PC (WSL relay)** | `127.0.0.1:18640` |
| wger (via nginx) | `8000` | Used as test URL (`test_f13_files.py:798`) | `127.0.0.1:18650` |
| Postgres, MariaDB, Redis | unpublished | Good | Never publish; private internal network per app |

Loopback alone is insufficient: `A6.2` also requires a per-session token and `Host`/`Origin` checks (`MASTER_BUILD_PLAN.md:103`). Browser access must go through Coordinator routes. Re-check ports at bind time and fail closed.

## 3. Supply Chain & Compose Findings

- **Banned tags / DB duplication / hardening:**
  - All five app images used `:latest` (banned by `AGENTS.md:35`); `postgres:16-alpine` (×2), `mariadb:11`, `redis:7-alpine` are moving tags — digest pin every image in `pins.yaml`.
  - Duplicate Postgres (`firefly_db` + `twenty_db`) violates single shared Postgres (`AGENTS.md:29`); use one Postgres server with a separate database and role per app. Test Dolibarr against PostgreSQL before considering MariaDB.
  - Replace `ALLOW_REGISTRATION: "True"` with `"False"` after initial user setup, replace `DOLI_ADMIN_LOGIN: admin` with a unique admin name + `_FILE` secrets, replace `restart: unless-stopped` with `restart: "no"`, remove plaintext `.env.ops` from repo/agent view (`MASTER_BUILD_PLAN.md:104`), add memory/CPU/PID limits, `cap_drop: ALL`, `no-new-privileges`, `read_only` + tmpfs where supported, healthchecks + `service_healthy`, and internal-only networking by default.
- **Functional defects in proposed compose:**
  - `openssl rand -hex 32` outputs 64 chars; Firefly III `APP_KEY` requires exactly 32 chars.
  - `DOLI_MODULES` should be `DOLI_ENABLE_MODULES`.
  - Upstream Twenty CRM requires a separate **worker** and `ENCRYPTION_KEY`.
  - Upstream wger requires Postgres, Redis, nginx, Celery, and PowerSync; v2.7 uses `routine`, `workoutsession`, and `workoutlog` rather than `/api/v2/workout/`.
- **7-day release age rule (`MASTER_BUILD_PLAN.md:107`, checked 2026-12-25):**
  - Old enough: Actual `v26.12.0` (1 Dec), Dolibarr `24.0.4` (25 Nov), wger `2.7` (3 Sep).
  - Too new: Firefly `v6.7.24` (25 Dec), Twenty `v2.75.0` (~23 Dec), ERPNext `v15.129.5` (24 Dec).
- **Runtime:** Coordinator intentionally disables Docker backend (`server.py:3601-3613`); do not wrap Docker directly. **Rootless Podman in `D:\WSL\hexgenie` (`D22`)** is recommended over Docker Desktop (never touch `MOM-Postiz` or `.wslconfig`).
- **Twenty MCP:** Must run through ToolHive or `srt` (`AGENTS.md:83`) with a read-only tool allowlist and register in `scaffold/config/apps.yaml` (never create a separate `mcp_registry.json`).
- **Actual SDK (`@actual-app/api`):** MIT, Node 22+, ~31 MB unpacked, npm provenance — defer until lockfile/hash/`--ignore-scripts`/dep review; start with CSV import.

## 4. Compliance Matrix

| Rule | Plan Item | Result | Reason & Fix |
|---|---|---|---|
| **X51** | `1.0x → 2.5x` multiplier | **FAIL** | Returning to 3D forfeits a building bonus ("something taken away" / behavior pressure). |
| **X51** | "Patience credits" | **FAIL** | Accruing/spendable unit functions as currency. |
| **X51** | Kiln Timer | **FAIL as designed** | Plain elapsed time is allowed; cannot drive a reward, count down, or expire. |
| **X51** | `interrupted: boolean` | **FAIL** | Exists only to reduce reward; remove. |
| **X51** | 15 → 45 → 90 min ladder | **Owner decision** | Dated history is allowed; escalating target leans toward a streak. |
| **X51** | World structures from finished work | **PASS** | Real progress unlocks permanently; leaving/returning/cancelling costs nothing. |
| **M7 / B21** | Occupied-wait prompts | **FAIL if pushed** | Show only when user opens them; never turn into a meter. |
| **Q6** | Reward & ledger logic | **FAIL if placed in `RewardPolicy`/`LedgerSplit`** | Keep both empty stubs (`contracts.py:95-109`; `test_hv4_firewall_and_exit.py:315-323`). |
| **P0** | Finance, health, CRM | **Missing** | Tag `P0` and refuse mesh, cloud, and Class A CLIs (`egress.py:94-96` and `router.py:524` already cover cloud/remote routes; `W4-1` fixes the mesh). |
| **M1 / M3** | `ComputeDialManager` auto-starts containers | **FAIL** | User action or confirmed Proposal only; HIVE/guest `403`. |
| **M3** | MyR5 auto-posts to wger | **FAIL** | Each write requires explicit approval. |
| **M4** | Missing STOP handling | **Missing** | STOP blocks starts/writes (`423` on play/ops/F17, `409` on `/api/v4/*`), no auto-resume. |
| **T2 / T3** | Finance writes | **Missing** | Ledger writes ≥ T2; money movement blocked by default (`firewall.py:116-119`). |
| **D13** | "Safe to bridge" / "never taint" | **HOLD** | Counsel only. |
| **D16** | Self-hosted apps | **PASS at $0** | Bank feeds and paid add-ons stay off. |

## 5. Thirteen-Engine Crosswalk

| # | Engine | Existing Repo Pieces | Real Gap | Disposition |
|---|---|---|---|---|
| 1 | Work Game | `scaffold/play/engine.py`, `routes_play.py`, `client/src/world/jobs.js` | Finished work → permanent world piece | EXTEND (`W4-4`) |
| 2 | App & Game Forge | `game_forge/`, `routes_f16_{game,3d}.py`, `f16_3d_pipeline.py`, `blender_driver.py` | Unity export text-only; no Via TOML/OpenVibeModel | REUSE_EXACT |
| 3 | Video & Motion | `f15_video_nle.py`, `routes_f15_video.py`, `media_3d.py` | HIVE-Social, ghost-editor, Cinetic, DaVinci absent | EXTEND |
| 4 | 2D / Shader / VFX | `f15_photo_v2.py`, `f15_mediagen.py`, `arena/{post,spell-fx}.mjs`, `material-fields.mjs` | No VFX Forge / Effekseer | EXTEND later |
| 5 | Teaching | `learning/{teach_studio,tutor_engine}.py`, `routes_f17_teach.py` | Topic decomposer | REUSE_EXACT |
| 6 | Code Forge | `code_and_skills.py`, `v4_runtime/{patch_gate,composition_runner}.py`, `runner/` | Needs one front page | EXTEND |
| 7 | Audio & Music | `audio_pipeline/*`, `/api/audio/*` | MIDI sketchpad / DAW bridge | EXTEND |
| 8 | Writing & Knowledge | `docs_pipeline/`, `routes_f13_office.py`, `/api/docs/*`, `notes-live.mjs` | Obsidian vault export | EXTEND |
| 9 | Personal Finance | Finance coach (education only) | Envelopes, CSV import, reconcile | NEW thin local `P0` (`W4-6`) |
| 10 | Accounting | `BigCapitalAdapter`; bookkeeping studio (exact cents) | Live read, statement import | EXTEND, not Firefly |
| 11 | Business / ERP | Planning DAG, project studio, mail merge | Invoices, inventory | EXTEND; Dolibarr HOLD |
| 12 | CRM | Mail grouping only | Local SQLite contacts & follow-ups | NEW local `P0` (`W4-7`); Twenty HOLD |
| 13 | Health & Fitness | Stateless rep counting (`gestures_and_audit.py`), `routes_f17_motion.py`, `body_signals.py` | Private workout log | EXTEND local `P0` (`W4-7`); wger HOLD |

MyR5 lives in `D:\Repos\coach-app` (`w/r118-recovered`). Historical workout scores are protected (`OWNER_SETTINGS.md:154`; `retention.py:36`).

## 6. Wave 4 Scope & Hold List

### (a) Build Now (`$0`, no downloads, no copyleft code, testable locally)
- **W4-1:** Fix `F1` & `F2` — align mesh offload & dispatch with Charter §5.1 (`P0`/untagged strictly local; `P1` opt-in; `P2` public/offloadable).
- **W4-2:** Harden `F6` — `_require_t2_approval` must verify a stored user-confirmed Proposal with matching action + payload SHA-256 digest (one-shot consume).
- **W4-3:** User-triggered World `yield()` / `resume()` compute dial in `client/src/world/stage.js` (+ 2D stub & Menu controls).
- **W4-4:** `X51`-compliant finished work → permanent world piece in `scaffold/play/engine.py` & `POST /api/play/work-piece` (+ `coordinator.playWorkPiece` client method; API + client contract only, no 3D world-piece renderer in Wave 4).
- **W4-5:** Hardened `X51` / `B21` static policy tests catching multipliers, credits, coins, kiln timer, lost bonus, interruption penalty, and tokens-as-currency while allowing auth/model tokens.
- **W4-6:** Local `P0` finance core (`scaffold/adapters_factory/ops_finance.py`) — CSV import, integer cents, envelopes, reconcile; zero network, zero posting.
- **W4-7:** Local `P0` contacts & private workout log (`scaffold/adapters_factory/ops_contacts.py`) + gated `routes_ops.py` + `ops-panels.mjs`.
- **W4-8:** This audit document, `docs/ACQUISITIONS.md` dispositions, and `LOCAL_INVENTORY.md` Bigcapital AGPL-3.0 correction.

### (b) Blocked / Hold (`NOT_RUN`)
- Pulling/running Actual Budget or wger containers in `D:\WSL\hexgenie` (Wave 5 pins both by immutable OCI digest in `ops/ops_containers/ops-pins.json` with `PINNED_NOT_PULLED`; live pull/bring-up, image SBOM/Grype scans, and wger `PYSEC-2023-143`/`PYSEC-2023-144` review remain `NOT_RUN`).
- Firefly III (`REJECTED_DUPLICATE` per 2026-12-25 owner ruling — keeping Bigcapital `HIVE-488`).
- Dolibarr, ERPNext, and Twenty CRM (`HOLD_UNTIL_NEEDED` per 2026-12-25 owner ruling; MariaDB deferred unless PostgreSQL fails Dolibarr testing).
- Container integration tests (`NOT_RUN`).
- Any copyleft component in an OS image (`D13` counsel & `OD11`).
- Twenty CRM including Enterprise files (`D13` counsel).
- Twenty MCP (ToolHive or `srt` verified, read-only tool allowlist, `apps.yaml` registration).
- `@actual-app/api` (npm lockfile with hashes, `--ignore-scripts`, dependency review).
- Live Bigcapital reads (owner go; credentials out of agent view).
- Real MyR5 data or writes to wger (explicit grant; historical scores untouched).
- Bank feeds, payments, invoice sending (separate T2/T3 decisions).

## 7. Decisions for Ian (8 Owner Decisions — Finalized 2026-12-25)

Ian answered **"Yes to all of recommendations"** on 2026-12-25 (recorded in `docs/genesis-1217/v2/OWNER_SETTINGS.md`; `decisions/` left untouched per `AGENTS.md:22`).

| # | Decision | Finalized Ruling (2026-12-25) | Wave 5 Implementation |
|---|---|---|---|
| 1 | Patience multiplier | **DROP IT** (`X51` stands; permanent world pieces on finished work only) | Confirmed; zero multipliers/credits/interruption penalties |
| 2 | 15 / 45 / 90 minute steps | **PLAIN HISTORY ONLY** (no escalating goals/streaks) | `W5-2`: `PlayStore.record_focus_session` + `POST /api/play/focus-session` |
| 3 | Accounting | **KEEP BIGCAPITAL** (reject Firefly III) | `Firefly III` = `REJECTED_DUPLICATE`; `Bigcapital` = `KEEP_EXTERNAL (HIVE-488)` |
| 4 | Databases | **ONE SHARED POSTGRES SERVER**, separate DB & role per app | `W5-4`: `postgres` `16.16-alpine` internal-only + `01-init-apps.sh` (`wger_app` / `wger_db`) |
| 5 | MariaDB for Dolibarr | **DEFER** (decide only if PostgreSQL fails Dolibarr testing) | `ops-pins.json`: `mariadb` = `DEFERRED_UNLESS_POSTGRES_FAILS_DOLIBARR` |
| 6 | Container runtime | **ROOTLESS PODMAN IN `D:\WSL\hexgenie`** (`D22`) | `W5-4`: `ops/ops_containers/podman_ops_factory.py` (never Docker Desktop; `MOM-Postiz`/`.wslconfig` untouched) |
| 7 | First app to pin | **ACTUAL FIRST, THEN WGER; HOLD DOLIBARR & TWENTY** | `W5-4`: Actual `v26.12.0-alpine` (`127.0.0.1:18610`), wger `2.7.0` + Valkey `8.1.12-alpine` + Nginx `1.30.9-alpine` (`127.0.0.1:18650`), root `pins.yaml` left frozen |
| 8 | CRM data class | **`P0`** (strictly local) | Confirmed in `ops_contacts.py` & `routes_ops.py` |

*Original Wave 4 recommendations retained below for provenance:*
1. **Patience multiplier:** drop it, or override `X51`? *Recommend: drop it.*
2. **15 / 45 / 90 minute steps:** plain history or goals? *Recommend: history only.*
3. **Accounting:** keep Bigcapital or add Firefly III? *Recommend: keep Bigcapital.*
4. **Databases:** one shared Postgres, or an exception for per-app databases? *Recommend: shared server, separate database and role per app.*
5. **MariaDB for Dolibarr:** allow it if PostgreSQL fails testing? *Recommend: decide only if that happens.*
6. **Container runtime:** rootless Podman in `D:\WSL\hexgenie`, or Docker Desktop? *Recommend: Podman.*
7. **First app to pin:** *Recommend Actual, then wger. Hold Dolibarr and Twenty until there is a real need.*
8. **CRM data class:** `P0` or `P1`? *Recommend: `P0`.*

**Wave 5 deliverables (`W5-1`–`W5-4`):** owner decisions recorded (`W5-1`), plain dated focus-session elapsed history (`W5-2`), `R4-m1` stage-lifecycle no-op release fix (`W5-3`), and digest-pinned rootless Podman specs + validator in `ops/ops_containers/` (`W5-4`). Live container pull/start, image SBOM/Grype scans, wger `PYSEC-2023-143`/`PYSEC-2023-144` resolution, and `D13` counsel remain `NOT_RUN` / `HOLD`.
