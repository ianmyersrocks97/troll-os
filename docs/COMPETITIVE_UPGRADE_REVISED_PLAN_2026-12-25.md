# HexGenieOS Competitive Upgrade — Revised Plan (Post-Claude Audit)

**Date:** 2026-12-25
**Work Order:** `HX-COMPETITIVE-20261225`
**Branch / Worktree:** `hx/competitive-1225` (`D:\hive-work\hx-competitive-1225`)
**Base Commit:** `fe1c779` (`hx/f21-w1-1220`)
**Parallel Live Worktrees (Untouched):** `D:\hive-work\hx-mesh-v4-wave2-1225`, `D:\hive-work\hx-god-walks-1224`
**Audit Source:** Claude Opus 5.6 (`claudeAgent` / `claude-opus-5-6`, effort `high`), strictly read-only

---
# Competitive Genie OS Upgrade Plan: read-only audit

**Base:** trunk `D:\hive-work\hx-f21-w1`, branch `hx/f21-w1-1220` @ `fe1c779`, clean before and after.
**Method:** file reads, greps and read-only git only. I ran no tests, builds or model calls, and changed nothing. "Exists" below means I read the code, not that I ran it.

## 1. Executive verdict

**Do not execute the plan as written.** About two thirds is buildable now in an isolated worktree. The rest needs changes or Ian's word.

| Verdict | Points |
|---|---|
| **Buildable now**, on `hx/competitive-1225` off `fe1c779` | 2a, 2b, 3a (policy only), 3b (already-installed tools), 4a, 4b, 4c (manifests only), 7a, 7b, 7c |
| **Buildable after modification** | 1a (new virtual images only), 1c (shell bar only), 2c (`/arena` first), 4d (dry preview), 4e (honest statuses), 5a (after wave2), 5b (report only), 6a (unsigned portable) |
| **PARKED or BLOCKED** | 1b, 1c browser and X11, 1d, 4d live keys, 6a signing/winget, 6b, 6c |

**Five premises in the plan are wrong:**

1. **State is not an encrypted partition.** It is plain ext4 mounted `nodev,nosuid,noexec` (`rootfs_overlay/etc/fstab`). Encryption is per store, in SQLCipher.
2. **State cannot simply grow.** `guest/builder.sh` places the ESP (p6) directly after STATE (p5).
3. **NVIDIA packages alone would not accelerate the desktop.** `hexgenie-sway.service` sets `WLR_RENDERER=pixman` for every boot, and `sway-launch.sh` never clears it.
4. **The image's Coordinator cannot reach a local model over TCP.** Its unit allows only `AF_UNIX`, AppArmor denies inet, and `PrivateDevices=true` hides the GPU. CUDA would not give it local AI without a separate model service on a Unix socket.
5. **`HexGenieOS.html` is 1.98 MB, not 70+ MB.** The large files are `WorldTree.local.html` (77.4 MB), `Arena.local.html` (77.1 MB) and `Pantheon.local.html` (164.6 MB).

## 2. Blockers

| # | Hits | Rule and file | Required change |
|---|---|---|---|
| **A1** | 4d | `decisions/D16.md`: no paid or API-key provider until Ian adds a key himself | Dry preview only: no key field, no transport |
| **A2** | 1d, 6b | `D17` (c); `OWNER_2026-12-12.md` hard limits; `MASTER_BUILD_PLAN.md` A5: no physical drive writes | Virtual disks only |
| **A3** | 1b, 6a | Owner-only signing (`GPU-AND-SECURE-BOOT.md`, `OWNER_2026-12-12.md`) | Agents never create, hold or enrol the MOK or release key |
| **A4** | 1b, 1c, 3b | A6.5: 7-day age gate and hash locks; `trixie-desktop.lock.json` (652 packages) | GSP firmware, NVIDIA userspace, Firefox/LibreWolf and `xwayland-satellite` are not in the lock. `flatpak` and `xwayland` already are |
| **A5** | 1c, 3b | `D13` allows GPL as separate executables; A5 and OD11 keep GPL out of release images | D13 is the owner decision and ranks higher. Record the conflict; counsel decides before release. AGPL never |
| **A6** | 1c, 3b | `sway/config`: `xwayland disable`. `host-launch.py`: `--unshare=network`, `--nosocket=wayland`. `hexgenie-hosted@.service`: `PrivateNetwork=true` | Today's Flatpak host can show no window and use no network. A browser needs a new, reviewed isolation class |
| **A7** | 1a, 1c, 3b | State is `noexec` | Apps cannot run from state. Use a read-only slot or a separate apps volume; never remove `noexec` |
| **A8** | 6c | A6.2 and OD14: no LAN. `D-PHONE`: phone last. `D14`: phone is controller only | Parked. Wave2 owns the LAN gate |
| **A9** | 2a | A6.8: voice alone never grants a permission | **Existing conflict:** `ApprovalManager.respond()` accepts a spoken T2 read-back. New T2 cards must require keyboard or pointer |
| **A10** | 3b | OD2: Windows desktop automation BLOCKED. OD8: synthetic input off. A6.9 | Use CLI, MCP and file handoff. No UIA or AT-SPI2 driving of real apps |
| **A11** | 6a | A6.3: no access to browser profiles or credential stores | Import only files the user exported and picked |
| **A12** | 4b, 7a | Charter M1–M3; §5.1 untagged = P0; A6.1 | Plans go through Proposals. Indexed text is data, never instruction |
| **A13** | 4a, 4b | A7: input ≤2,048 tokens, output ≤768 | `router.py::_local_chat` enforces neither; add both |
| **A14** | 7c | A7 "never evict an active LM Studio session" vs `D-GPU-FREE` (may evict, must restore) | The owner ruling wins. Evict only through the existing swap owner, with exact restore |
| **A15** | 4c | OD9: Apache-2.0/MIT only; `pins.yaml` admission | No downloads. `hardware_profile.json` marks Ornith and Antidoom `admitted: false`, while `model_fit_trial.py` lists Ornith as cleared. Reconcile before either goes in a pack |
| **A16** | 2c | Kiosk loads one pinned URI; CSP `default-src 'none'`; `spatial/kiosk-room.pin.json` | Do not un-inline kiosk pages. No unauthenticated asset route |
| **A17** | 4e | `level_a_u_matrix.md`: U01–U27 all `partial` | Agents attach evidence; they do not promote rows |
| **A18** | 5a, 7c, 6c | Wave2 holds uncommitted edits | See §4 |
| **A19** | 2b, 4d | "D02/L19" and "D06" citations | **Not verifiable:** `pack/` is absent from trunk and from `D:\Plans\hexGenieOS`. In trunk, D02 is Writing, D06 is Numbers, and L19 is the "Ordinary user" gate (`NOT_RUN`). Do not cite them as authority |
| **A20** | All | Trunk `AGENTS.md` still says LiteLLM/bootc | The corrected text and Ian's 25 Dec ruling exist only in wave2's uncommitted files. Cite them after wave2 merges |

## 3. Already built vs genuine gaps

| Point | Disposition | Exists | Real gap |
|---|---|---|---|
| **1a** state growth | EXTEND | `disk_builder.py`, `builder.sh`, `sgdisk`, `resize2fs` | Configurable size, STATE physically last, grow step proven in a VM |
| **1b** NVIDIA tier | PARKED | Unsigned 620.70.10-1 module build, `gpu-builder.lock.json` | GSP, userspace, signing, renderer switch, model service |
| **1c** shell bar and quick settings | EXTEND | Sway, foot, NetworkManager, bluez, Offline Switch | Bar and settings panel. NetworkManager and bluetooth are disabled at build |
| **1c** browser, X11 | PARKED | Flatpak and bwrap proofs | A4, A6, A7 |
| **1d** bare metal | PARKED (BLOCKED) | UEFI/BIOS virtual proof path | Spare drive and owner |
| **2a** Intent Bar | EXTEND | `#prompt/#command` bar, voice panel, closed grammar | Unmatched text is only drawn as words (`main.mjs`, end of `run()`); it never reaches a planner |
| **2b** Developer Mode | EXTEND | ~45 places in `places.mjs`, all listed flat | One persisted flag, default off |
| **2c** hashed assets | EXTEND | `_serve_page`, `/arena`, `/world` | Authenticated content-addressed route |
| **3a** keep micro-tools, stop clones | REUSE_EXACT | `D12` adopt-first | None; policy only |
| **3b** Capability Bridge | EXTEND | `apps_forge.py`, `tools_registry.py`, Blender driver, FFmpeg, Godot export | App registry and "Open in" handoff |
| **3b** new Flatpak/Distrobox apps | PARKED | — | A4–A7 |
| **4a** schema output | EXTEND | `g1_live_llm.py`, hive-ai `m2_model.py` strict `json_schema` | `DirectRouter` boundary only |
| **4b** two-stage intent | EXTEND | `exec_graph` validate/run/receipt, `Skills.match`, `job_of`, `prompt_ir`, `hive_op` | Planner that emits a validated graph. `exec_graph` is not wired into the Coordinator |
| **4c** Model Packs | NEW (thin) | `model_fit_trial.py`, hardware profile, admission tools | Manifests and a selector |
| **4c** downloads | PARKED | `fetch_pinned_model.py` | Owner grant per model |
| **4d** BYOK preview | EXTEND | `workspace/provider_settings.py` is already a no-transport cloud review | Payload, redaction and cost preview |
| **4d** live BYOK | PARKED (BLOCKED) | — | D16 |
| **4e** five journeys | EXTEND | Focus and browser test harnesses | One runner with honest `NOT_RUN` |
| **5a** split `server.py` | EXTEND | 16 `routes_*.py` with `build_router(ctx)` | ~170 routes still in one 6,679-line file |
| **5b** hygiene | EXTEND | 100 registered worktrees | Read-only report, no deletion |
| **6a** Windows Companion | EXTEND | `PortableInstallManager` (install, verify, repair, uninstall), `desktop_launcher.py` | Portable bundle, import from exported files, timed run |
| **6a** MSIX, winget, signing | PARKED (BLOCKED) | — | A3 and no publishing |
| **6b** live USB | PARKED | Virtual image build | Removable-media write, persistence |
| **6c** Pixel and VPN mesh | PARKED | `device_mesh.py`; wave2 gate | A8 |
| **7a** semantic indexer | EXTEND | SQLCipher, FTS5, `sqlite-vec`, zero-hit `forget()`, `ingest.py`, `MaintenanceScheduler` | Folder consent, per-folder pause/forget, idle job |
| **7b** AI undo | EXTEND | `TransactionalPatchEngine` (one file), memory rollback, RAUC A/B | Multi-file journal per task. No Btrfs |
| **7c** Work/Create/Play | NEW (thin) | `gateway/vram_swap.py`, `v4_governance/vram_broker.py`, hive-ai `gpu_swap.py` | A profile that calls them, not a new evictor |

## 4. Live worktree conflict map

**`hx-mesh-v4-wave2-1225`**: HEAD `fe1c779`; 12 modified files and 6 untracked files, all uncommitted.

| File | Collides with | Rule |
|---|---|---|
| `scaffold/coordinator/server.py` | 5a, 2c, any mount | Wave2 edits `/world` (~622–645) and mesh (~5726+). The mount tail (6507–6582) is untouched. Add one mount there only |
| `services/telemetry_daemon.py` + test | 7c | Do not edit; consume its output |
| `v4_runtime/device_mesh.py`, `mesh_lan_gate.py` + tests | 4c, 6c | Do not edit. Reuse `collect_local_host_report()` once merged |
| `test_device_mesh_and_winops.py` | 6a | Put new Windows tests in a new file |
| `test_focus11_coordinator.py` | 5a | Do not edit |
| `client/src/world/{link,main,stage,stage2d}.js`, `client/test/world.test.js` | 2c | WorldTree half waits for the merge |
| `AGENTS.md`, `OWNER_SETTINGS.md` | Any doc edit | Do not edit |
| `os-image/fedora_bootc/`, `docs/KIMODO_…` | None | Leave alone |

**`hx-god-walks-1224`**: HEAD `a2077ea`, behind trunk. It has no tracked edits, only untracked `assets/pantheon_refs/` and `output/`.

- **Direct overlap:** none, if this lane avoids `pipelines/pantheon_3d/` and `assets/`.
- **Indirect overlap:** god changes alter `Pantheon.local.html`, so they also change `kiosk-room.pin.json`.
- **Private art:** stage by exact path. Never `git add -A`.

**Merge-clean strategy**

1. Create the worktree from `fe1c779`. Wave 1 uses new files plus files neither lane holds.
2. Let wave2 commit, pass review and merge first. Then merge trunk into this lane before any Wave 3 work.
3. Give generated files (`HexGenieOS.html`, `kiosk-room.pin.json`) to one lane. On conflict, rebuild them; never hand-merge.
4. Each merge needs an independent PASS from a different model family.

## 5. Implementation spec

**Commands.** Run from the new worktree. `PY=D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe`. Files marked *new* do not exist yet.

### Wave 1: parallel, no shared files

**COMP-01 · Schema output · EXTEND**
- **Paths:** `scaffold/v4_runtime/router.py`, `test_v4_router.py`
- **Contract:** optional `response_schema`; send strict `json_schema`; validate locally; one repair, then decline. Enforce 2,048/768 tokens. No schema leaves the request body unchanged, apart from the new limits. A caller's schema beats `request_extra`.
- **Verify:** `$PY -m pytest scaffold/v4_runtime/test_v4_router.py scaffold/v4_runtime/test_v4_hive_picks.py`
- **Pitfall:** the repair call must not stack with the existing transport retry, and must count in `model_calls`.

**COMP-02 · Intent planner · NEW**
- **Paths:** `scaffold/v4_runtime/intent_planner.py`, `test_intent_planner.py` *(new)*
- **Contract:** `Skills.match` first, then a schema-bound model call. Output is a graph passing `exec_graph.validate`, or a decline. It never calls `run()`.
- **Invariants:** unknown actions are refused. Text is P0 unless tagged. `exec_graph` declares `DATA_CLASS_MAX="P1"`, so do not store raw P0 text in a graph.
- **Verify:** `$PY -m pytest scaffold/v4_runtime/test_intent_planner.py scaffold/exec_graph`
- **Pitfall:** build against COMP-01's signature with a fake transport.

**COMP-03 · Work/Create/Play · NEW (thin)**
- **Paths:** `scaffold/v4_governance/resource_profiles.py`, `test_resource_profiles.py` *(new)*
- **Contract:** a profile is a request to the existing swap owner. It refuses while voice is active or a lane is held, and restores the exact incumbent on exit or failure.
- **Verify:** `$PY -m pytest scaffold/v4_governance/test_resource_profiles.py scaffold/gateway/test_vram_swap.py`
- **Pitfall:** swaps refuse when fullscreen is true or unknown. Apply Play before the game opens. On Debian, detection returns unknown, so swaps always refuse there.

**COMP-04 · Folder indexer · EXTEND**
- **Paths:** `scaffold/docs_pipeline/folder_index.py`, `test_folder_index.py` *(new)*
- **Contract:** no default folders; explicit consent per folder; pause; forget proves 0 hits. Runs only through `MaintenanceScheduler`. Rejects links and paths outside the folder.
- **Verify:** `$PY -m pytest scaffold/docs_pipeline/test_folder_index.py scaffold/harmonia/test_harmonia_spine.py`
- **Pitfall:** exclude credentials, `.env` files and browser profiles before reading. Poll by modified time and hash; no new watcher package.

**COMP-05 · Task undo journal · EXTEND**
- **Paths:** `scaffold/durable/task_undo.py`, `test_task_undo.py` *(new)*
- **Contract:** hash and copy declared files before a T2+ task. Undo restores bytes, removes files the task created, and verifies hashes. If the user edited a file since, refuse and show the conflict.
- **Verify:** `$PY -m pytest scaffold/durable/test_task_undo.py`
- **Pitfall:** say plainly that sent messages and other external effects cannot be undone. Set a size cap; state is 2 GiB.

**COMP-06 · App bridge · EXTEND**
- **Paths:** `scaffold/v4_forge/app_bridge.py`, `scaffold/config/app_bridge.yaml`, `test_app_bridge.py` *(new)*
- **Contract:** fixed argument lists, no shell. Detect installed apps only; missing means "not installed". "Open in" is a visible user action on a confined file.
- **Verify:** `$PY -m pytest scaffold/v4_forge`
- **Pitfall:** opening `.blend` or project files can run embedded scripts. Pass the app's disable-scripts option, or refuse.

**COMP-07 · Model Packs · NEW (manifests)**
- **Paths:** `scaffold/config/model_packs.json`, `scaffold/gateway/model_packs.py`, `test_model_packs.py` *(new)*
- **Contract:** packs reference `MODEL_SEATS` and `pins.yaml`. An entry without licence, hash and admission shows unavailable. No fetch code.
- **Verify:** `$PY -m pytest scaffold/gateway/test_model_packs.py scaffold/gateway/test_model_fit_trial.py`
- **Pitfall:** resolve A15 first. The disk figures in `hardware_profile.json` date from 17 Dec.

**COMP-08 · Larger state on new images · EXTEND**
- **Paths:** `os-image/debian13_desktop/{disk_builder.py,guest/builder.sh,kvm_runner.py,test_focus19_desktop.py}`
- **Contract:** keep partition numbers and labels, but place the ESP physically before STATE. Size is a build option, default 2,048 MiB. Any grow step runs only on a virtual disk with an exact label match.
- **Verify:** `$PY -m pytest os-image/debian13_desktop`. Then in WSL: `python3 -B trixie_pins.py verify`, `python3 disk_builder.py build`, `python3 kvm_runner.py`, `python3 kvm_runner.py --uefi`
- **Pitfall:** the payload ships committed HEAD files only. The build needs ≥15 GB free on C:. Existing disks need a rebuild, not a grow.

### Wave 2: one integration owner

**COMP-09 · Routes · NEW + mount**
- **Paths:** `scaffold/coordinator/routes_comp.py`, `test_routes_comp.py` *(new)*; one mount after the `routes_play` mount in `server.py`
- **Contract:** user actor, origin, token, guest and Stop checks on every write. T2 goes through `submit_t2_proposal` and `verify_confirmed_t2_proposal`, and approval comes from keyboard or pointer.
- **Verify:** `$PY -m pytest scaffold/coordinator`

**COMP-10 · Intent Bar, Developer Mode, profile switch · EXTEND**
- **Paths:** `scaffold/interface/genesis/{main,places,coordinator-client}.mjs`, a new `comp-ui.test.mjs`, generated HTML and pin
- **Contract:** closed commands and Stop run first, with no model. Sensors, needs-you, Stop, Offline Switch, approvals and controls stay visible when Developer Mode is off. No badges, streaks or countdowns.
- **Verify:** in `scaffold/interface/genesis`: `node --test`, `node build.mjs --check`, `CITY_ROOT=D:/hive-work/city-pin-b42edd3 node build.mjs --spatial --check`. From the root: `$PY -m scaffold.v4_runtime.offline_integrity_gate scaffold/interface/genesis`
- **Pitfall:** run both `--check` commands before editing. The spatial build uses git-ignored inputs a fresh worktree may lack.

**COMP-11 · Shell bar and `$mod+space` · EXTEND**
- **Paths:** `rootfs_overlay/etc/hexgenie/sway/config`, a new helper beside `kiosk-reload.sh`, kiosk tests
- **Contract:** the key focuses the Intent Bar. `$mod+Escape` and `XF86Stop` stay unchanged. Quick settings call the Coordinator, never `nft` or NetworkManager directly.
- **Verify:** `$PY -m pytest os-image/debian13_desktop`, then the KVM proof
- **Pitfall:** the headless VM cannot deliver real key presses. Record that as `NOT_RUN`.

**COMP-12 · BYOK dry preview · EXTEND**
- **Paths:** `scaffold/v4_governance/byok_preview.py`, `test_byok_preview.py` *(new)*
- **Contract:** shows the exact redacted payload, scope and price source. P0 blocks the preview from ever becoming sendable. Unknown price says "unknown". No socket, no key field.
- **Verify:** `$PY -m pytest scaffold/v4_governance/test_byok_preview.py scaffold/workspace/test_provider_settings.py`
- **Pitfall:** `provider_settings.py` pins the hashes of D16, the owner record and the LiteLLM config. Editing any of them breaks it.

### Wave 3: only after wave2 merges

**COMP-13 · Hashed assets · EXTEND**
- **Paths:** `client/build-arena.mjs`, then the world build; `routes_arena.py`; the `/world` handler
- **Contract:** `/assets/<sha256>` serves only hashes in a build manifest, with auth and immutable cache. The single-file build stays as fallback. Kiosk pages are unchanged.
- **Verify:** `cd client; node --test test/*.test.js`; `$PY -m pytest scaffold/coordinator`

**COMP-14 · Split `server.py` · EXTEND**
- **Contract:** one slice per commit, starting with `/api/docs/*`. A new test asserts the set of method, path and handler name is identical before and after.
- **Verify:** `$PY -m pytest scaffold/coordinator`
- **Pitfall:** handlers share closures, locks and lazy state. Pass them through `ctx`; never create a second copy.

**COMP-15 · Five journeys · EXTEND**
- **Paths:** `evals/flagship_journeys/` *(new)*
- **Contract:** each journey reports `PASS`, `FAIL` or `NOT_RUN` with an evidence path. A mocked model is labelled mocked. U rows are not edited.
- **Verify:** `$PY -m pytest evals/flagship_journeys`
- **Pitfall:** real-model runs need the GPU free and the incumbent restored.

**COMP-16 · Portable Companion and hygiene report · EXTEND**
- **Paths:** `scaffold/launcher/portable_companion.py`, `test_portable_companion.py` *(new)*
- **Contract:** wraps `PortableInstallManager`. No admin, registry or auto-start. Import takes user-picked exports only. The hygiene report lists size, HEAD, merged and dirty state for each worktree, and deletes nothing.
- **Verify:** `$PY -m pytest scaffold/launcher scaffold/v4_runtime/test_device_mesh_and_winops.py`
- **Pitfall:** "60 seconds" is unproven until timed on a clean Windows account.

### Commit rule for every item

`git var GIT_COMMITTER_IDENT` fails here: identity is unset. Do not run `git config`. Set `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`, `GIT_COMMITTER_NAME` and `GIT_COMMITTER_EMAIL` per command, matching the existing history (`Claude <claude@hive-ai.local>`). Do not use bare `git stash`; the stash is shared across all 100 worktrees. No push.

## 6. Parked: needs Ian's grant

| Item | What unlocks it |
|---|---|
| Boot on real hardware (1d) | Spare drive, a backup, and an explicit OK to write to it |
| NVIDIA tier (1b) | OK to add non-free firmware and userspace; Ian creates and enrols the MOK key at the keyboard |
| Real browser, Flatpak apps, X11 (1c, 3b) | OK for the new packages, a network-enabled app class, and the GPL position |
| Live cloud keys (4d) | Ian adds the key himself and sets a spend cap |
| Model downloads (4c) | Per-model OK after licence and hash checks |
| Signed MSIX, winget, public release (6a) | Signing key, legal sign-off, and a publish OK |
| Live USB/SSD (6b) | OK to write to one named device |
| Pixel 10 and VPN mesh (6c) | Wave2's gate merged, phone checks reopened, and LAN/VPN approved |
| Spoken T2 approval (A9) | One ruling: does a spoken read-back count, or keyboard/pointer only? Until then, use the stricter rule |
| Deleting old worktrees (5b) | Ian picks from the report |

**Recommended start:** COMP-01, 02, 05 and 07, then 09 and 10. That turns the existing text bar into a working, undoable Intent Bar without touching a file either live lane holds, except the one `server.py` mount.

## Review Fix Note — OptInFolderIndex & Saved Plan Encryption (B6/N2, 2026-12-25)

`scaffold/docs_pipeline/folder_index.py` reuses `scaffold/harmonia/schema.py` (`unlock_vault` / `derive_vault_keys` / `.vault.json`, supporting both `passphrase` and `recovery_code` slots and refusing to encrypt over an existing plaintext SQLite DB without leaving a sidecar). When run without a vault passphrase (matching `harmonia.sqlite`'s default stock-sqlite3 mode), it opens plain SQLite with `PRAGMA secure_delete = ON`, FTS5 `secure-delete = 1`, `VACUUM`, and a verified `PRAGMA wal_checkpoint(TRUNCATE)` (`busy == 0`) on `forget_folder()`, deleting and counting rows by subtree path and recording `forgotten_subtrees` so parent scans stay excluded. Saved intent plans in `scaffold/coordinator/routes_comp.py` are AES-256-GCM encrypted with the Harmonia vault notes key whenever a vault is configured, expire after 3600s, and are deleted immediately on consume.
