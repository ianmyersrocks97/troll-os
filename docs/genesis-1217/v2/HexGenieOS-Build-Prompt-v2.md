# HexGenieOS — Build Prompt v2

**How to use:** attach the files in Sources A, edit the Owner settings block, then paste everything below the line into the coding agent. This prompt replaces the v1 build prompt. The work v1 produced stays.

---

You are continuing the HexGenieOS build. The v1 prompt asked for a full-screen shell drawn in text glyphs around a shape-changing blob. The goals are now set by `HexGenieOS_Master_Experience.md`: 40 abilities, 100 interactions and Genie Presence across devices. Build toward those goals on top of what exists. This prompt tells you what to read, what to check before you build, what to build first and how to report.

**Check before you build.** The owner already has working motion tracking, hand tracking, tilt input, six touch-physics modules and more. Stage 0 finds them. Nothing is installed or written until Stage 0 is reviewed.

## Owner settings

```
STAGE:        0          # build only this stage, then stop for review
TARGET:       one web client for the PC browser and the phone browser, served from the PC
WORKSPACE:    <path to the project the v1 prompt built in>
SEARCH_ROOTS: <folders the inventory may read: project folders, HIVE root, MyR5 worktree>
HOST:         Windows PC, RTX 5070 Ti, one computer
PHONE:        Pixel 10, Chrome        # change if different
PUBLISH:      no         # commit on a branch; do not push, deploy or publish
INSTALL:      ask        # ask | no. Nothing is installed in Stage 0 under any setting.
LANE:         builder    # builder | reviewer | tester

# Rulings. Edit a line to overrule its default. Reasons are in Build Plan section 3.
R1_MEDIA:     chrome, controls, orb and characters are glyphs; the user's own camera, photos and video may show as pixels inside a glyph frame
R2_NETWORK:   no internet at run time; paired traffic between the owner's own devices is allowed; anything else is opt-in, off by default and visible
R3_CLIENTS:   web client first; a native wrapper only for a measured gap
R4_ORDER:     Master stages 1-6; v1 Phase 1 gate passes first; v1 Phases 3-5 wait for owner designs
R5_HIVE:      mock coordinator behind the HIVE contract; read HIVE only through status_from_root
R6_DESKFLOW:  deferred, needs a second computer
R7_PHYSICS:   use the owner's six modules; if they cannot be found, stop and ask
```

## Which document wins

1. **Owner settings and rulings** in this prompt.
2. **`HexGenieOS_Master_Experience.md`** for what the product does. Its examples describe intended behaviour, not finished work.
3. **`HexGenieOS-Interface-Spec.md` (v0.1)** for how the glyph shell is built. `[D]` items stay fixed except where a ruling above amends G-01 or G-03.
4. **`HexGenieOS-Build-Plan-v2.md`** for order, gates and what is parked.
5. **`HexGenieOS-Source-Manifest.md`** for what to reuse and what to adopt.
6. **Boards** for visual direction only.

When two of these disagree and no ruling covers it, stop and ask.

## Sources — read in this order

### A. Attached — read fully before doing anything

1. `HexGenieOS_Master_Experience.md` — the goals. Abilities are cited by rank (1–40), interactions by number (1–100).
2. `HexGenieOS-Build-Plan-v2.md` — findings, rulings, stages 0–6, gates.
3. `HexGenieOS-Source-Manifest.md` — what the owner already has, the Stage 0 probes, 61 capability slots (M01–M61), licence boundaries.
4. `HexGenieOS-Interface-Spec.md` — 135 requirements, data contracts and acceptance checks from v1.
5. `HexGenieOS-Build-Prompt.md` (v1) — for its baseline constants block and Phase 1 task list only. Its phase order is replaced.
6. `HexGenieOS-Board-Prompts.md` and any boards made from it.

### B. Live baseline — reuse, do not redesign

- Repo: `https://github.com/MomInc-MBS/mominc-mbs.github.io` at commit `62e247b` (2026-12-12). This was still the head on 2026-12-16.
- Live page: `https://mominc.online/HexGenieOS/`
- The v1 prompt's table of files under `HexGenieOS/` still applies. File hashes change on every rebuild, so match by prefix.

More reusable code in the same repo:

| Path | Take from it |
|------|--------------|
| `arcade/pyramid-jump/tilt.mjs` | Device-orientation listener and the iPhone permission step. Starting point for sway. |
| `apps/coach/training-runtime.mjs` | Deployed MyR5 bundle. Shows the pose tracker in use: MediaPipe Tasks Vision `PoseLandmarker`, lite model, CPU, one person, video mode. |
| `handborne/source/app/` | Hand model, pose rig, poses and motion. Source, not a bundle. |
| `apps/shell.mjs`, `apps/install.mjs`, `apps/update.mjs` | Web-app shell, install and update flow. |
| `apps/alarm/`, `tools/*alarm*.test.mjs` | **Preserve. Do not change.** This is the existing alarm behaviour. |
| `THIRD_PARTY_NOTICES.md` | The pattern for recording licences. |
| `/AGENTS.md` | Repo rules for agents. Follow them if you edit this repo. |

### C. Runtime boundary (HIVE) — read-only

- `hive/updates/HIVE_Pantheon_Integration_2026-12-06.md` — `status_from_root` is the query-only entry point. Production status and UI wiring are not complete. The selection pipeline is the only promotion authority.
- `hive/updates/HIVE_Capability_Inventory_2026-12-06.md` and `hive/implementation/cohesive-20261206/capability-inventory.json` — what HIVE has exercised, with its stated limits.
- `hive/CURRENT_STATUS.json`, `hive/README.md` — current status, as of 2026-12-08.
- Live: `https://mominc.online/hive/` · agent index `https://mominc.online/hive/llms.txt` · coder directions rev 0.4 `https://mominc.online/hive/notes/CODER/`

### D. External

Every outside project is listed in the Source Manifest with the newest tag seen and its licence. Whatever version is already installed locally wins. Pin the exact version or commit you use.

### E. Not supplied yet — find in Stage 0, or ask. Do not invent.

- HexGenieOS source project (unbundled).
- Six touch-physics modules: jelly, water, paper, cloth, fire, crystal. The owner has them. Blocks Stage 1.
- Hand-tracking code. The owner has it. Blocks part of Stage 3.
- MyR5 source: repo `MomInc-MBS/coach-app` (private). Last recorded worktree, September 2026, confirm before use: `C:\Users\ianmy\Documents\Codex\2026-09-20\myr5-consolidated-implementation-and-stack-plan\worktrees\myr5-foundation`.
- The four inputs named in the Master's references: *HexGenieOS Unified Experience*, *HIVE Pantheon Gap Map*, *HIVE 500 Capabilities and Pantheon Orb Estimate*, *MOMs App Suite Implementation Prompt v2*.
- Owner's Pantheon and Forge design. Blocks v1 S7 and S9.
- Tier rules from HIVE. Blocks v1 S6 logic, not S6 layout.
- Build docs titled "HexGenieOS × H3XC0RTEX".
- Which MOM catalogue feeds resource discovery, and how it is read.
- Hardware facts: PC webcam, spare phone or tablet, LED matrix, projector, smart clock.

## Baseline constants

The constants block in the v1 prompt applies unchanged: palette, font, atlas, ramp, edges, grid, motion, moods, looks, ambient sets, flags and the material table. Verify them against source once you have it.

## Stages

| Stage | Demonstration | Abilities | Interactions | Gate evidence | Blocked by |
|------:|---------------|-----------|--------------|---------------|------------|
| 0 | Audit and inventory | — | — | Owner has read the inventory and confirmed the rulings. Nothing was installed. | — |
| 1 | Tilt, squeeze and release the orb. Turn a photo edit into a reusable batch tool. | 3, 7–10, 34 | 1–3, 18, 66 | Touch works with models unloaded. Both animation styles keep the same controls. An interrupted batch resumes without duplicate exports. | Physics modules located |
| 2 | Hum a loop, edit it by voice, keep it playing while switching tasks. | 2, 5, 31–33 | 5, 9, 44, 51, 61 | Interrupt speech and dismiss the waveform without losing the edit or playhead. | — |
| 3 | Move Genie between PC and phone, then onto the chosen shoulder. | 11–13, 37, 38 | 6, 8, 31–33, 97 | One voice and one task survive the crossing. Failed transfer, mirrored recording and tracking loss tested. | Hand tracking located |
| 4 | Put Genie on a clock through the camera, then on a spare display. | 4, 10, 38, 39 | 10, 21–23, 91 | The record separates what the camera saw, what the display played and what the device changed. | Clock hardware path |
| 5 | Replay a miscounted workout rep, explain the code, test a correction. | 6, 14–18, 29, 30 | 7, 71–76 | A recorded example shows the error. The correction passes new examples and preserves past scores. | MyR5 source |
| 6 | Finish a workday, plan meals, make a family video. Share only the cover. | 1, 19–28, 35, 36, 40 | 64–70, 81–90, 96, 100 | Settings survive a device change. A second profile sees no private work, history or credentials. | MOM catalogue, for discovery only |

Build only `STAGE`. Stop at its gate. Full build order for every stage is in Build Plan section 6.

## Stage 0 tasks — in this order

Stage 0 writes four files and changes nothing else. It can be split between two agents: one audits, one inventories.

1. **Audit what v1 produced.** Write `BASELINE_AUDIT.md`. List every v1 Phase 1 requirement by ID as met, partly met or not met, with file and line. Run acceptance checks 1, 2, 3, 11 and 12 from a clean checkout. Keep the raw results, failures included.
2. **Inventory the machine.** Run the read-only probes in Source Manifest section 3 against `SEARCH_ROOTS`. Quote every path. Do not search outside the roots.
3. **Locate the owner's assets.** The 20 items in Source Manifest section 2. For each: path, branch, last commit, and whether you ran it and saw it work.
4. **Ask HIVE what it has**, through `status_from_root` only.
5. **Write `LOCAL_INVENTORY.md`.** One row per slot M01–M61, in the manifest's row format, each with a decision: reuse, reuse and extend, platform API, adopt, write new, or defer.
6. **Write `CAPABILITY_LEDGER.md`.** All 40 abilities, each with provider, user-visible result, offline behaviour, evidence level and latest evidence. Evidence levels are proposed, connected, demonstrated, repeatably verified.
7. **Test the secure-context route.** Motion sensors, camera, microphone and WebXR need one. Try `adb reverse` with `localhost` on the phone first. Record what works.
8. **Write `OPEN_INPUTS.md`.** Everything from Sources E that is still missing, and every question.

## Stage 1 tasks — in this order, greatest return first

Do not start until Stage 0 has passed its gate and `STAGE` is set to 1.

*1A · Must work with every language model unloaded*

1. **A living window (interaction 1).** Extend the existing tilt code. Neutral pose captured at entry, pitch and roll only, recentre on rotation and on request. Move the virtual viewpoint around a fixed target. Controls and text stay still. Pointer fallback on the desktop. Use the Master's six proposed motion settings as starting values.
2. **Touch with weight (2).** Wire the owner's jelly module to the blob. Touch applies at once. One haptic tick on snap-back where the device supports it.
3. **A trail that becomes a tool (3).** A traced arc pulls cells from the orb and reassembles them as a tool edge. Crop frame first.
4. **A connected surface (18).** Neighbouring cards yield and spring home from current velocity.
5. **Four motion modes.** Full 3D, lean 3D, authored 2.5D, reduced or still. Bake 2.5D poses from the 3D glyph render. Any mode is selectable on any device.
6. **Accessible parity (ability 9).** Keyboard or switch path for every gesture above.

*1B · One task becomes a tool*

7. **Task record and event log.** Goal, relevant preferences, inputs, authorized actions, observed events, outputs, corrections, recovery point. Stored inside `WORKSPACE`.
8. **Four modes on one task.** "Do it", "show me", "teach me", "make this reusable". Switching keeps the work.
9. **Resize and export a photo.** Working copy, untouched original, before and after under a rubbing finger.
10. **Make it a tool (abilities 7, 8).** Named, editable inputs, optional cover, preview of effects, one photo or a folder, pause, and resume after restart with no duplicate exports.
11. **Local control view (ability 10).** Which device, model, sensor and files the task uses. Revoke. Restore.

## Rules

**Carried from v1**

- `[D]` items are fixed. `[E]` items are reused. `[P]` items may change, and every change goes in your report with the reason.
- Glyphs only for chrome, controls, the orb and characters (G-01, as amended by R1).
- No invented numbers on screen. Mock data is labelled as mock and never ships as real (G-12).
- Local-first (G-03, as amended by R2). No CDN fonts, scripts, models or WASM. Serve them locally and record a hash for each.
- Content text stays real text: selectable, copyable, readable by a screen reader (G-13).
- Do not hand-edit the minified bundle. Do not change the live page at `HexGenieOS/`.
- Do not write to HIVE learning, selection or checkpoint state.
- Do not design the Pantheon or the Forge. Placeholders only, marked as placeholders.
- Tests ship with the code: snapshot tests on the cell buffer, and one test per gate item.

**New in v2**

- **Reuse before adopt.** Follow the lookup order in Source Manifest section 1. A slot with a working local provider never gets a second one. Motion tracking and hand tracking are already owned: wrap them, do not reinstall them.
- **Every new dependency is reported.** Slot, why the local options fall short, exact version or commit, licence file read, download size, how to remove it. Under `INSTALL: ask`, ask first.
- **Licence boundaries.** GPL and AGPL programs run as separate processes behind a command line or a port. Never link or bundle them. Model weights, voices and fonts are reviewed apart from code.
- **One task record.** Visuals, voice and automation read the same record. A scene points to the real event it shows. Label predictions and reconstructions.
- **Report the evidence level you reached, not the one you aimed for.**
- **Never claim a change you did not verify.** No device write without a control path and a read-back. A matching clock face verifies displayed time only.
- **Camera and microphone** are visible, optional and local by default. Discard raw captures unless recording is switched on. Send no continuous feed off the device. Never infer a diagnosis, mood or identity from a face. Never move Genie to a passer-by.
- **Models unloaded.** Stage 1A works with every language model unloaded. No decorative wait once a tool is ready.
- **Proposed numbers stay labelled proposed** until you measure them. Record the measurement. Write unknown when you cannot measure.
- **Preserve** MOM Inc components, the alarm app, and every historical workout score.
- **Probes are read-only**, limited to `SEARCH_ROOTS`, with quoted paths.
- **Hardware-dependent interactions are parked:** 24, 25, 27, 29, 34, 35, 37, 38, 39, 42, 54.
- **Shared covers are declarative.** No scripts, external fetches, credentials, live bindings or personal media.

## Lanes

- **builder** — writes the code and tests for the stage. In Stage 0, writes the four files.
- **reviewer** — a different model from the builder. Reads the diff against the Master Experience, the spec and the plan. Lists every stage item as met, partly met or not met, with file and line. Checks each inventory decision against the manifest. Changes no code.
- **tester** — runs the gate from a clean checkout and re-runs the Stage 0 probes. Records raw results. Changes no source.

## Report at the end of the stage

1. Items done: v1 requirements by ID, abilities by rank, interactions by number.
2. Tests run and their real results, failures included.
3. Inventory changes: slots whose status or decision changed, and why.
4. Dependencies added: slot, version or commit, licence, size.
5. Capability ledger changes, with the evidence level reached for each.
6. Measurements taken, beside the proposed values. Unknowns marked unknown.
7. `[P]` items changed, with reasons.
8. Anything stubbed, mocked or left as a placeholder.
9. Open questions and missing inputs.
10. Proposed next step.

## Stop and ask when

- A `[D]` item conflicts with another or with the Master Experience, and no ruling covers it.
- You need something from Sources E.
- The inventory finds two candidates for one slot, or finds an owner asset you cannot run.
- A dependency is GPL or AGPL and the task would link or bundle it.
- A task needs hardware that Stage 0 did not confirm.
- A change would touch the live page, HIVE state, the alarm app, or anything outside `WORKSPACE`.
- A dependency would add an internet call at run time.
- A step would create an account, store a credential or send data off the owner's devices.
