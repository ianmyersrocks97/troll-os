# HexGenieOS & HIVE v4 Mesh — Revised Plan (Post-Claude Audit)

**Date:** 2026-12-24  
**Work Order:** `HX-MESH-V4-20261224`  
**Branch / Worktree:** `hx/mesh-v4-1224` (`D:\hive-work\hx-mesh-v4-1224`)  
**Base Commit:** `2060bde` (`Merge hx/ruflo-1222: a bounded local Ruflo swarm`, matching `hx/f21-w1-1220` and `hx/play-engine-1224`)  
**Parallel Live Worktree (Untouched):** `D:\hive-work\hx-god-walks-1224` (editing `pipelines/pantheon_3d/`)  
**Audit Source:** Claude Opus 5.6 read-only audit of the four attached v4 blueprint documents (`HexGenieOS & HIVE v4 Master Blueprint and Build Plan (1).md`, `HexGenieOS & HIVE v4 Heterogeneous Mesh Blueprint (1).md`, `Hive Repo Acquisition List (1).md`, `600 Unique and Semi-Unique OS UI Features (1).md`)

---

## 1. Audit Verdict

The raw v4 blueprint **must not be executed as written**. It contains 16 governance, security, and supply-chain blockers (`A1–A16`), duplicates mature subsystems already present in the repository, collides on ports `:8765` and `:8080` and vocabulary (`role`, `tier`), and ships blocking bugs across starter pieces 1–5.

### Summary of Blockers (`A1–A16`)
- **A1 / A3:** Unauthenticated `0.0.0.0:8765` WebSocket listener and plain mDNS hostname/hardware broadcasts violate `MASTER_BUILD_PLAN.md` A5, A6.2, and OD14 (loopback-only).
- **A2:** Peer telemetry accepted without pairing, Ed25519 signature, nonce, expiry, or revocation — bypasses `scaffold/v4_runtime/device_mesh.py`.
- **A4:** Published `11434:11434` with `OLLAMA_HOST=0.0.0.0` violates OD14 and `device_mesh.py`'s model-port block. (Loopback Ollama `:11434` is allowed under `OWNER_SETTINGS` ruling `3.1`.)
- **A5 / A6:** Floating container tags (`:latest`, `fedora-bootc:42`), unpinned `pip3`/`dnf`, and a 15-repo batch clone violate `AGENTS.md` pinning and A6.5.
- **A7:** Fedora `bootc` OS factory contradicts `D-OS-BASE` (Debian 13 first; Fedora parked).
- **A8 / A9:** Root, unhardened systemd agent creating a second runtime and monorepo violates A4 and `AGENTS.md`.
- **A10:** Blueprint labels external repos "Approved" and itself "canonical", contradicting `AGENTS.md` authority order.
- **A11–A13:** `tab2vr` is AGPL-3.0 (D13/A5 excluded); Kimodo has unclear rights and custom model code (`AGENTS.md` HOLD); InfiniteTalk's upstream stack ships pickle files (outside the two exact Kokoro/TripoSR exemptions).
- **A14:** Election allows phones to become `BODY`, violating D14 (Android is client/controller only).
- **A15:** Watch default action `approve/Ship` violates user-only grants and A6.8.
- **A16:** Most listed repos fail the A6.5 7-day supply-chain age gate as of 2026-12-24.

### Corrections to Starter Bugs (`C1–C7`)
- **C1 (`hive_elect.py` & §3 math):** Fixed `(battery_pct or 100)` bug (`0%` treated as `100%`), zero-`FACE` deadlock, PC+watch forcing PC headless, phone eligible as `BODY`, input-order tie-breaking, NaN/Inf/spoofed VRAM, GPU-less 128 GB server beating 8 GB GPU PC, unused `S_i`, missing deadband/dwell hysteresis, mixed bits/bytes/ms units in offload inequality, missing data-class gate, and missing `2.5D` tier.
- **C2–C3 (Pieces 2–4):** Dropped entirely (`hive_os_factory.py` shell injection, role casing bug, root systemd unit, floating Quadlets, `asyncio.get_event_loop()` bug in `__init__`, hardcoded `vram_gb=8.0, has_screen=False`).
- **C4 (Piece 5 watch schema/switcher):** Replaced with strict zero-dep TS validator/builder aligned with `a2ui_covers.py` (refusing `stream_url`, `stream_preview`, `javascript:`, duplicate/unknown keys, `badge`/`timer`/`streak`, `approve`/`rm -rf`, `NaN`, mismatched 30%/35% battery threshold, missing age/stale and `hardware_tested=false`).
- **C5–C7:** Docker bridge mDNS and CPU-only iGPU emulation claims dropped; external repos deferred/excluded per license and age gates; only UI600 items matching existing A2UI/kiosk rules adopted (`#81/#82`, `#416`, `#186` as advisory provenance label, `#393/#101`, `#413/#545`, `#547/#365` in emulated viewport).

### Existing Naming & Port Alignment
- Port `:8765` belongs to `services/telemetry_daemon.py` (fallback `:8766`) and Coordinator default (`scaffold/coordinator/server.py`); port `:8080` belongs to `llama-swap`. Zero new listeners added.
- Terms: **duties** (`BRAIN`/`BODY`/`FACE`) avoid colliding with `VALID_DEVICE_ROLES`; **visual modes** map 1:1 onto C6 `DeviceProfile.motion` (`3d_full -> full`, `2.5D -> compact`, `stop_motion -> poses`, `code_driven_ui/minimal_glyph -> still`).

---

## 2. Dispositions (`AGENTS.md`)

| Action | Path | Reason |
|---|---|---|
| `NEW` | `scaffold/v4_runtime/node_capability.py` (+ `test_node_capability.py`) | No existing module computes split render/compute scores, band+dwell hysteresis visual modes, deterministic Brain/Body/Face duty advice, or unit-safe data-class-gated offload routing. |
| `EXTEND` | `scaffold/v4_runtime/device_mesh.py` (+ `test_device_mesh_and_winops.py`) | Add Ed25519-signed in-process `node_reports` presence table, expiry-based stale-worker exclusion in `_eligible_workers`, revocation cleanup, and advisory `duties` in `status()`. |
| `EXTEND` | `services/telemetry_daemon.py` (+ `test_telemetry_daemon.py`) | Add stateful 75/70% and 85/80% VRAM governor hysteresis keeping `governor()` and `escalation()` consistent without changing message schema or ports. |
| `EXTEND` | `scaffold/interface/layout.mts`, `director.mts` | Backward-compatible compact `watch` layout (`16×10` min) and optional `visualMode: 'poses'` static pose routing. |
| `NEW` | `scaffold/interface/device-views.mts` (+ `test-31.mts`) | WO-31 emulated watch (`minimal_glyph` / `code_driven_ui` with `timeline` and `smart_stack`) and phone views with A2UI-aligned validation, privacy redaction, and `hardware_tested=false`. |
| `EXTEND` | `scaffold/interface/genesis/focus11-panels.mjs` (+ `focus11-ui.test.mjs`) | Display advisory duties, presence freshness/age, and plain-text provenance labels inside `#f11-mesh` (rebuilt into `HexGenieOS.html`, `Pantheon.local.html`, and `kiosk-room.pin.json`). |

---

## 3. Dropped, Deferred & Parked for Owner Decision

### Dropped
- `hive_agent.py` (unauthenticated LAN/mDNS daemon)
- Raw `hive_elect.py`
- Fedora `hive_os_factory.py`, `systemd/hive-agent.service`, `quadlets/ollama-brain.container`, `quadlets/hive-body.container`
- New monorepo layout (`/core`, `/os-factory`, `/face`, `/acquisitions`, `/tests`)
- 15-repo batch clone script
- Watch `stream_preview` / `stream_url` and `approve`/`Ship` action
- "Approved" / "canonical" wording in the attached master prompt

### Deferred
- Desktop tiling paradigms (`#66`, `#71`, `#72`, `#137`, `#326`)
- External repo acquisitions until a concrete work order requires them (after 7-day age & license gates; reuse `D:\External Tools\Wan2GP` rather than cloning `InfiniteTalk` separately; `tab2vr` permanently excluded from images)
- Docker mesh simulation

### Parked for Ian (None Blocks P0–P5)
1. **OD14 LAN device access & mDNS broadcast** (no HTTP presence-ingest route added in this build).
2. **Un-parking Fedora `bootc`** (`D-OS-BASE` keeps Debian 13 first).
3. **Physical smartwatch / XR hardware** (all wearable/phone/second-PC results remain `NOT_RUN`).
4. **Kimodo adapter licence & custom-code review** (`AGENTS.md` HOLD).
5. **Updating stale lines in `AGENTS.md` (`:45–47`, `:85`)** to match `OWNER_SETTINGS.md` rulings `3.1` (LiteLLM retired) and `D-OS-BASE` (Debian 13 first).

---

## 4. Phased Verification Plan (This Branch)

| Phase | Scope | Gate |
|---|---|---|
| **P0** | Isolated worktree `hx/mesh-v4-1224` off `2060bde` + this plan doc | Clean worktree; zero overlap with `pipelines/pantheon_3d/` |
| **P1 (`K1`)** | `node_capability.py` + `test_node_capability.py` | All C1 regressions, permutation invariance, hysteresis, offload units, data-class gating |
| **P2 (`K2`+`K3`)** | `device_mesh.py` `node_reports` + stale exclusion + `status()` duties | Replay/skew/tamper/spoof/revoked refusals, idle-fresh eligibility, stale dispatch+failover exclusion, legacy DB migration, `test_focus11_coordinator.py` |
| **P3 (`K4`)** | `telemetry_daemon.py` governor hysteresis | 75/70% and 85/80% oscillation tests, `governor`/`escalation` parity, socket end-to-end |
| **P4 (`K5`+`K7`)** | `device-views.mts`, `layout.mts`, `director.mts`, `test-31.mts` | All C4 rejections, battery boundary tests, privacy redaction, `poses` mode, `verify-all.mts --headless-only` |
| **P5 (`K6`)** | `focus11-panels.mjs` + `focus11-ui.test.mjs` + Genesis bundles | Fresh/stale/revoked/offline tests, XSS checks, static policy check, `--check` builds |
| **P6** | Codex (`gpt-6.3-astra`) independent review, receipt, commit, Debian payload check | Codex PASS; commit on `hx/mesh-v4-1224` only (no merge/push); `test_debian13_desktop.py -k focus11` PASS |
