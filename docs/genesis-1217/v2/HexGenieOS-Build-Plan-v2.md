# HexGenieOS | Build plan v2

**From the glyph shell to the Master Experience · 16 December 2026 · read with the Source Manifest and Build Prompt v2**

The v1 prompt set out the glyph shell: word engine, blob and launch menus. The Master Experience sets the new goals. This plan keeps whatever v1 produced as the foundation and orders the rest so each demonstration reuses the one before it. Greatest return comes first, at every level.

| Jump to | What it covers |
|---|---|
| [1. The five that matter most](#1-the-five-that-matter-most) | Where 80% of the return sits |
| [2. Findings](#2-findings-that-shape-the-plan) | What checking the baseline and the shortlist turned up |
| [3. Rulings](#3-rulings) | Seven places where v1 rules and the new goals disagree, with a default for each |
| [4. How the pieces fit](#4-how-the-pieces-fit) | HIVE, coordinator, clients, slots, one task record |
| [5. v1 mapped to v2](#5-v1-phases-mapped-to-v2-stages) | Where each v1 section lands |
| [6. Stages](#6-stages) | Stage 0 to Stage 6, each with its build order and gate |
| [7. Lane T, parked work, numbers](#7-lane-t--t3-code) | T3 Code, what waits, what to measure |
| [10. Questions for the owner](#10-questions-for-the-owner) | Ten answers that unblock the most work |

**Status.** This is a plan. Nothing in it has been built or measured. Numbers taken from the Master Experience are proposed targets until a stage records a measurement.

## 1. The five that matter most

1. **Stage 0 inventory.** Pose tracking, hand tracking, tilt input, six touch-physics modules, the renderer and a device-session pattern already exist. Finding them costs hours. Rebuilding them costs weeks.
2. **Tilt, squeeze and release with every language model unloaded.** This is the feeling all 40 abilities sit on. It needs no model, no network and no new dependency.
3. **One task record with four modes.** "Do it", "show me", "teach me" and "make this reusable" all read the same record. Every later stage depends on it.
4. **Interruptible voice.** Speak, cut in, carry on by text. It turns the orb from a toy into a way to work.
5. **PC to phone handoff on the trackers already owned.** One voice and one task survive the crossing. Shoulder mode, the clock visit and the pixel face are all variations of this.

## 2. Findings that shape the plan

1. **The live baseline has not moved.** The site repo head is still `62e247b` (12 Dec). The baseline constants in the v1 prompt hold.
2. **Body tracking already ships.** MyR5 runs MediaPipe Tasks Vision `PoseLandmarker` in the browser: lite model, CPU, one person, video mode. Landmarks 11 and 12 are the shoulders, so shoulder mode starts from code that exists. MyR5 fetches the model file from Google's storage at run time. HexGenieOS must carry a local copy.
3. **Hand tracking is local only.** It is not in the public site repo. Stage 0 has to find it. Handborne adds a hand model, a pose rig and poses.
4. **Tilt input exists.** `arcade/pyramid-jump/tilt.mjs` listens to device orientation and handles the iPhone permission step. It reads left/right lean only. Sway needs a neutral pose, pitch and recentring added.
5. **Phone AR needs no native app for the first trial.** Chrome on Android reaches ARCore through WebXR. Hit test, anchors, depth and light estimation have shipped. Plane detection is still a developer trial.
6. **HIVE cannot yet drive a UI.** Its own record (6–8 Dec) shows runtime 0.4.0.dev1 with tasks, checkpoints, stop / restart / resume and read-only replay. `status_from_root` is the query-only entry point. Production status and UI wiring are not complete. There is no qualified live speech route and broad vision is open. So the interface is built against a mock coordinator, and speech and vision are slots to fill.
7. **There is one computer.** Deskflow moves a pointer between computers, so it has nothing to cross to. The phone is the first handoff target.
8. **A device-session pattern already exists.** HAUNT uses WebSocket snapshots and commands, leases with heartbeats, JSON checkpoints and a latching stop. The presence handoff borrows that pattern.
9. **The alarm app is the thing to preserve.** `apps/alarm/` has its own games and test files. The clock experiment never touches it.
10. **Checking the shortlist upstream changed 14 entries.** See Source Manifest section 5.

## 3. Rulings

The v1 prompt says to stop when a fixed rule conflicts with another. These seven conflicts are known now. Each has a default so work can proceed. The owner changes a default by editing the settings block in the build prompt.

| ID | Conflict | Default |
|---|---|---|
| R1 | v1 **G-01** says glyphs only. The Master shows camera previews, photos, video and AR. | Chrome, controls, the orb and every character stay glyph-drawn. The user's own media (camera, photos, video frames, AR passthrough) may show as pixels inside a glyph frame. Waveforms, timelines, crop frames and dials are drawn in glyphs. |
| R2 | v1 **G-03** says no runtime network calls. The Master pairs devices and names MQTT, Home Assistant and a MOM catalogue. | No internet calls at run time. Paired, authenticated traffic between the owner's own devices on the local network is allowed. Every other connection is opt-in, off by default and shown in the details view. All libraries, fonts, models and WASM are served locally. |
| R3 | v1 targets a standalone web app. The Master spans phone, PC, TV and a pixel display. | One web client for the PC browser and the phone browser. A native wrapper only for a measured gap the browser cannot close. |
| R4 | v1 has Phases 1–5. The Master has a six-stage build order. | The Master's order. v1 Phase 1 is the foundation and must pass its gate first. v1 Phases 3–5 wait for the owner's designs. |
| R5 | The Master says to reuse HIVE's registry, ledger and speech route. HIVE's record shows no UI wiring and no speech route. | A mock coordinator behind the HIVE contract, labelled as mock. HIVE is read only through `status_from_root`. Speech and vision are filled from the manifest. |
| R6 | The Master rates Deskflow a direct match. It needs two computers. | Deferred until a second computer exists. |
| R7 | v1 lists the six touch-physics modules as not supplied. The owner has them. | Use the owner's modules. If Stage 0 cannot find them, stop and ask. Do not write replacements. |

## 4. How the pieces fit

- **HIVE, on the PC.** Owns jobs, memory, tools and evidence. The interface reads it through `status_from_root` and writes nothing into learning, selection or checkpoint state. HIVE's selection pipeline stays the only authority that promotes a learned change.
- **Coordinator, on the PC. New and small.** Holds the session, the task records, the event bus and presence state. Speaks the v1 event contract to every client. Runs on a mock event source and recorded scripts until HIVE's UI wiring lands.
- **Clients.** One web client. A companion page for a spare screen. A pixel bridge only if the hardware exists. Each client advertises what it can show, hear, say and control. A device that can only show pixels gets an animation, never conversation history.
- **Slots.** Every outside capability sits behind one slot from the Source Manifest, with one adapter. A slot has one provider at a time.
- **One task record.** Goal, relevant preferences, inputs, authorized actions, observed events, outputs, corrections and recovery point. Visuals, voice and automation all read it. A scene points back to the real event it describes. Predictions and reconstructions are labelled.
- **Evidence levels.** Proposed, connected, demonstrated, repeatably verified. The capability ledger never reports a level above what was shown.
- **Secure context.** A page gets motion sensors, camera, microphone and WebXR only in a secure context. For development, forward a port with `adb reverse` and open `localhost` on the phone. For untethered use, serve with a certificate the phone trusts. Stage 0 records which route works.

## 5. v1 phases mapped to v2 stages

| v1 phase | v1 sections | v1 gate | Where it lands in v2 |
|---:|---|---|---|
| 1 | S1 Word Engine, S2 Genie Core, S3 Launch Menus | Checks 1, 2, 3, 11, 12 | The foundation. Audited in Stage 0. Finished before Stage 1 begins. |
| 2 | S4 Work Surface, S5 Materials | Checks 4, 5 | S5 lands in Stage 1 with the touch-physics modules. S4 lands in Stage 1 (first tool) and Lane T (T3 Code). |
| 3 | S6 Tiers, S7 Pantheon Map | Checks 6, 7 | Parked. Needs the owner's Pantheon design and HIVE's tier rules. S6 layout may proceed. |
| 4 | S8 First Run, Hibernation, Return | Check 8 | Not blocked. Scheduled with Stage 6, where preferences and profiles land. |
| 5 | S9 Forge, S10 Game Pass | Checks 9, 10 | S9 parked until the Forge design arrives. S10 meets community covers in Stage 6. |

Every v1 check that has passed keeps passing. Checks 11 and 12 (fallback, budget, reduced motion, high contrast) run at every stage gate.

## 6. Stages

Ability numbers are ranks from Master Part 1. Interaction numbers are from Master Part 2. Slot numbers (M01–M61) are from the Source Manifest. Each stage stops at its gate for review.

### Stage 0 · Know what exists

**Proves:** what v1 produced, what is on the machine, and what is missing. Nothing is installed.

**Build, in order**

1. `BASELINE_AUDIT.md`. Every v1 Phase 1 requirement by ID as met, partly met or not met, with file and line. Checks 1, 2, 3, 11 and 12 run from a clean checkout, raw results kept.
2. `LOCAL_INVENTORY.md`. One row per manifest slot, using the probes and row format in Source Manifest section 3.
3. `CAPABILITY_LEDGER.md`. The 40 abilities, each with provider, user-visible result, offline behaviour, evidence level and latest evidence. Map the 500 smaller capabilities onto the ranks if that document is supplied.
4. `OPEN_INPUTS.md`. Everything still missing from the prompt's "not supplied" list, and every question raised.
5. Secure-context route for phone and PC, tested on the phone, written into the inventory.

**Gate:** the owner has read the inventory and confirmed or changed R1–R7. A reviewer has checked the audit against the spec. No package, model or program was added.

### Stage 1 · The orb you can hold

**Proves:** Genie feels like one solid object, and one finished task becomes a tool.
**Abilities:** 3, 7, 8, 9, 10, 34. **Interactions:** 1, 2, 3, 18, 66. **Slots:** M01–M09.

**Build, in order**

*1A · Works with every language model unloaded*

1. **A living window (1).** Extend the existing tilt code. Capture a neutral pose at entry. Use pitch and roll, ignore yaw. Recentre on rotation, on return from background and on request. Move the virtual viewpoint around a fixed target. Controls, text and captions stay still. Pointer fallback on the desktop. Pause sensor work when hidden.
2. **Touch with weight (2).** Wire the owner's jelly module to the blob. Touch applies at once and never waits on tilt smoothing. One haptic tick lands when the skin snaps back.
3. **A trail that becomes a tool (3).** A traced arc pulls cells out of the orb with the word engine and reassembles them as a tool edge. Build the crop frame first because step 9 needs it.
4. **A connected surface (18).** Neighbouring cards yield and spring home from their current velocity.
5. **Four motion modes.** Full 3D, lean 3D, authored 2.5D and reduced or still. Bake the 2.5D poses from the 3D glyph render and cache them by character and action. The person can choose any mode on any device. Step down under sustained pressure and recover when stable.
6. **Accessible parity (ability 9).** A keyboard or switch path for every gesture above. Motion, contrast, reading level and target size are set independently.

*1B · One task becomes a tool*

7. **Task record and event log.** The record in section 4, stored locally (M06).
8. **Four modes on one task.** "Do it", "show me", "teach me", "make this reusable". Switching mode halfway keeps the work.
9. **Resize and export a photo.** Working copy, untouched original, before and after under a rubbing finger. This is the touch and typed path of interaction 66. Speech joins in Stage 2. Subject masks join when M22 or M56 lands.
10. **Make it a tool (abilities 7, 8).** A named tool with editable inputs, an optional cover and a preview of effects. Run it on one photo or a folder. Pause it. After a restart it resumes with no duplicate exports.
11. **Local control view (ability 10).** Which device, model, sensor and files the task uses. Revoke access. Restore a version.

**Gate:** touch works with models unloaded. Both animation styles keep the same controls. An interrupted batch resumes without duplicate exports. The art test sequence (press, drag, fling, speaking, listening, correction, return to orb) is recognisable in 3D and in 2.5D without a label. Frame-time percentiles are recorded on the PC and the phone.

**Blocked by:** the location of the touch-physics modules.

**Ride-along after the gate:** 11, 12, 13, 19, 20, 52, 53, 55, 58, 59, 95. These reuse the word engine, materials and haptics. None starts before the gate passes.

### Stage 2 · Voice and music that survive a task switch

**Proves:** a person can talk over Genie, send a job away and keep their place.
**Abilities:** 2, 5, 31, 32, 33. **Interactions:** 5, 9, 44, 51, 61. **Slots:** M10–M18.

**Build, in order**

1. **Interruptible voice (ability 2, interaction 44).** Detect speech, recognise, act, speak. When the person speaks, Genie ducks at once and cancels queued speech. The speaking pose is driven by real playback. Text and captions continue the same selection.
2. **Satellites for real jobs (5).** A background job gets a small satellite showing real progress. Tap it to bring the result back. No job, no satellite.
3. **Lightweight player (ability 31).** Local tracks, queue, playlists, loop a passage, playback speed. Production tools stay unloaded.
4. **Hum into a loop (9, ability 32).** A hum becomes note events, then a loop that keeps playing while it is edited by voice. Edits are a reversible list. A waveform or piano roll appears only on "show me" and can be pinned or dismissed.
5. **Save the riff just played (61).** Keep recent note events during an instrument session. No open microphone.
6. **Feel the bass line (51).** Beat events become scaled taps on a phone that supports them.
7. **Memory and continuity (ability 5).** Reopen a project with its decisions, files and unfinished work. Correct, export or forget one memory.
8. **Voice and audio production (ability 33).** Record narration, adjust levels, reuse the track elsewhere.

**Gate:** interrupt speech and dismiss the waveform without losing the edit or the playhead. The "45-second workout mix" walkthrough from the Master runs end to end. Master acceptance scenario 1 now passes in full, because it needs the voice from this stage. Voice cancellation latency is recorded.

**Ride-along after the gate:** 41, 43, 46, 48, 49, 50, 93, 94.

### Stage 3 · Genie crosses devices and rides a shoulder

**Proves:** one conversation continues while the visible character moves.
**Abilities:** 11, 12, 13, 37, 38. **Interactions:** 6, 8, 31, 32, 33, 97. **Slots:** M19–M31.

**Build, in order**

1. **Presence protocol.** Prepare, ready, cross, commit, recover, as the Master sets out. A unique transfer ID. A session revision that only increases. One audio owner. Duplicates and older revisions are ignored. An expiry applies to the arrival message only, never to the work. Messages carry scene IDs, never prompts, memory or shell input.
2. **PC to phone and back (97).** Start by drag, throw or "come with me". One task, one voice, no repeated action. A failed transfer pulls Genie back to the source.
3. **One tracking contract over the trackers already owned (abilities 11, 12).** Wrap MyR5's pose tracker and the owner's hand tracker. No second tracker is installed.
4. **Shoulder companion.** A Genie Camera view in the browser. Choose the side once and save the anatomical side. Apply mirroring exactly once. Keep the feet attached with an adaptive filter and give the upper body a softer spring. Lock onto the first wearer and never jump to a passer-by. Drop to the latest frame when inference is busy. Stop the camera when the view closes.
5. **Occlusion near the attachment.** Hair, skin and clothing masks, added only if absent locally.
6. **Gesture commands (32, 33).** An open palm fills a ring, then pauses. A fist holds a replay frame. The armed state is visible. Each has a keyboard equivalent.
7. **Grab here, release there (6).** A closed hand over a photo on the PC puts a seed on the phone. An open hand unfolds it. The source keeps its copy until receipt.
8. **Become the character (8, abilities 13, 37).** Brow, mouth and head movement drive the glyph character. Face processing has its own off switch.
9. **Meet the thumb (31).** Offer a left or right reach zone and move the next action only after release.
10. **Commentary rules.** Motion follows continuously. A small detector looks for meaningful change. Only a chosen observation reaches a model. Quiet, Occasional and Conversational settings, plus "just hang out".

**Gate:** one voice and one task survive the crossing. A failed transfer, a mirrored recording and a tracking loss have each been tested. Master companion tests 1 and 2 pass, with the phone handoff standing in for the two-computer crossing.

**Deferred inside this stage:** the Deskflow crossing (M30) and a native lock-screen camera.

**Ride-along after the gate:** 36, 40, 56, 57, 60.

### Stage 4 · Genie visits a clock

**Proves:** Genie can appear on a real object and tell the truth about what it changed.
**Abilities:** 4, 10, 38, 39. **Interactions:** 10, 21, 22, 23, 91. **Slots:** M32–M41.

**Build, in order**

1. **Read, reason, act, verify on a plain clock.** Locate with a removable marker. Correct the perspective. Compare readings across frames. Reject impossible times. One difference is an offset, and drift is claimed only after repeated evidence. Never claim a write without a control path and a read-back.
2. **Companion page on a spare screen.** A black full-screen page with a small ivory glyph creature, docked at the clock. A second person can see it without the camera view. The clock keeps working if the PC disconnects.
3. **Land on my desk (10).** WebXR on the phone with a hit test and an anchor, and a soft contact shadow.
4. **Real objects in front, light from the room, walk around (21, 22, 23).** Each is enabled only when the live session reports the feature. When tracking breaks, offer repositioning.
5. **Visual story of the visit (ability 4).** Scenes separate what the camera saw, what the display played and what the device changed.
6. **Pixel face.** Only if matrix hardware exists. An 8×8 creature on a 32×8 strip, with the six scenes and frame counts from the Master. A tested local fallback restores clock mode.
7. **A working miniature of home (91, ability 39).** Only for devices whose integration exposes the control. Show the device's acknowledgment before the miniature changes.

**Gate:** the record distinguishes what the camera saw, what the display played and what the device actually changed. Master companion tests 3 and 4 pass. Test 5 runs only with a supported device.

**Blocked by:** which clock path the owner has. See question 6 in section 10.

**Ride-along after the gate:** 4, 26, 28, 92.

### Stage 5 · Replay a miscounted rep, explain the code, test a fix

**Proves:** Genie can show why something went wrong, teach it and fix it safely.
**Abilities:** 6, 14, 15, 16, 17, 18, 29, 30. **Interactions:** 7, 71, 72, 73, 74, 75, 76. **Slots:** M42–M46.

**Build, in order**

1. **MyR5 adapter (ability 15).** Versioned and read-only first. Locate the real game rules, movement events and saved progress. Replay a known session and compare scores and history before and after a restart. Manual entry stays.
2. **Recorded pose events and replay.** Timestamped, from a consented session or a synthetic test.
3. **Walk inside a mistake (7, ability 29).** A real trace becomes three scenes. Scrub to the first wrong value and touch it to see the line. A recorded trace and an inferred explanation look different.
4. **Predict before the reveal (75).** The learner places a prediction, then runs one step.
5. **Fix in a working copy (ability 30).** Replay the failing example plus slow, normal and interrupted reps. Show scores side by side. Past scores are preserved. Save the passing replay as a regression test.
6. **Recursive learning (ability 6).** A proposed reusable improvement goes through HIVE's selection pipeline, is tested on old and new examples, and can be rolled back.
7. **Coaching, game action, baseline challenge (71, 72, 73, 74, abilities 14, 16).** Demonstrate, try, one timely cue, compare.
8. **Tutoring and the guide that points (76, abilities 17, 18).**

**Gate:** a recorded example shows the error. The correction passes new examples and preserves past scores. Master acceptance scenario 2 passes, including tracking loss, manual correction and camera-off use.

**Ride-along after the gate:** 77, 78, 79, 80.

### Stage 6 · A whole week, shared safely

**Proves:** the same Genie fits two different people, and sharing never leaks.
**Abilities:** 1, 19–28, 35, 36, 40. **Interactions:** 64, 65, 67–70, 81–90, 96, 100. Interaction 66 returns from Stage 1. **Slots:** M47–M61.

**Build, in order**

1. **Preferences and boundaries (ability 1).** The current instruction wins, then task settings, then personal defaults, then device defaults. "Just this time", "remember here", "remember everywhere", "forget". Separate household identities and a guest session.
2. **One workday (abilities 21–28, interactions 81–90).** Meeting notes become a sourced brief, a spreadsheet, a presentation and a scheduled follow-up draft. Change one fact and the dependent outputs update. Drafts and sent items stay distinct.
3. **Meal planning (ability 19).** Local recipes and manual pantry entry. Ships without the MOM catalogue.
4. **MOM resource discovery (ability 20).** Read-only. Shows a disconnected status when there is no live access. Browsing never discloses a personal profile.
5. **A family video (abilities 35, 36, interactions 64, 65, 67–70).**
6. **Community covers (ability 40, interaction 96).** Static artwork, colour tokens, layout choices and references to built-in motion presets. Previews use sample data. Metadata is stripped. Credit, reporting and one-click restore.
7. **Teach Genie a personal ritual (100).**
8. **First run, hibernation and return (v1 S8).**

**Gate:** personal settings survive a device change. A second profile sees no private work, household history or connected credentials. Master acceptance scenarios 3, 4 and 5 run end to end.

**Blocked by:** which MOM catalogue is meant, for step 4 only.

**Ride-along after the gate:** 14, 15, 16, 17, 30, 45, 47, 62, 63, 98, 99.

## 7. Lane T · T3 Code

Carried from v1 Phase 2 and independent of the stages. It can start once the Stage 1 gate passes.

1. Confirm in Stage 0 that T3 Code is installed, and which build.
2. Run its local server. Frame its web client inside a work surface. The frame is glyph-drawn. The hosted client is content.
3. The hosted app talks to its own model providers. Under R2 that traffic is opt-in and visible.
4. HIVE's record shows T3-owned Codex control exercised. The hosting reads HIVE only through `status_from_root`.

## 8. Parked

| Item | Waits for |
|---|---|
| v1 S6 tier logic, S7 Pantheon Map | The owner's Pantheon design and HIVE's tier rules |
| v1 S9 Forge | The owner's Forge design |
| Selected Pantheon character | The Pantheon design. A marked placeholder from the existing heads stands in. |
| Deskflow crossing | A second computer |
| Native Android wrapper, live wallpaper, lock-screen camera | A measured gap in the browser client |
| Interactions 24, 25, 27, 29, 34, 35, 37, 38, 39, 42, 54 | A headset, a wearable, compatible earbuds or an adaptive-trigger controller |
| Projection onto the clock | A projector |

## 9. Numbers to measure

All are proposed. A stage records the measured value beside each one. An unavailable measurement is written as unknown.

| Area | Proposed starting value | Source |
|---|---|---|
| Interaction rate | 60 Hz where supported | Master Part 1 |
| Grid | At most 360 columns and 36,000 cells | v1 baseline |
| Morph | 600 ms or less | v1 Phase 1 |
| Voice interrupt | 150 ms or less | v1 Phase 1 |
| Tilt tremor ignored | About 0.4° | Master Part 2 |
| Tilt full travel | Near 10–12° | Master Part 2 |
| Foremost glyph shift | 0.6% of screen width. Compare 0.3%, 0.6% and 1.0%. | Master Part 2 |
| Tilt smoothing | About 70 ms time constant | Master Part 2 |
| 2.5D layers at full tilt | +6, +2 and −2 pixels on a 1080-wide canvas | Master Part 2 |
| 2.5D character poses | 8–12 per second, controls at display rate | Master Parts 1 and 2 |
| Tracking updates | 15–24 per second, interpolated | Master Part 3 |
| Shoulder contact point | S − 0.06D × u + 0.05D × n, height near 0.30D | Master Part 3 |
| Crossing time | 250–400 ms, compared with a slower vault | Master Part 3 |

**Record at each gate:** frame-time percentiles, dropped camera frames, voice interruptions, input latency, VRAM, time to first usable control. From Stage 3 add shoulder contact error at p50 and p95 relative to shoulder span, time to reacquire, false side switches, thermal change, transfer gap, duplicate audio duration and failed recoveries. From Stage 4 add clock-reading accuracy.

## 10. Questions for the owner

Ordered by how much work each answer unblocks.

1. Where are the six touch-physics modules? Stage 1 needs jelly.
2. Where is the hand-tracking code, and which library does it use?
3. Where did the v1 prompt build, and how far did Phase 1 get?
4. Can the unbundled HexGenieOS source and the Interface Spec v0.1 be attached?
5. Do R1–R7 stand as written? R1 and R2 change the most code.
6. Is the phone a Pixel 10? Does the PC have a webcam? Is there a spare phone or tablet, an LED matrix, a projector or a smart clock?
7. Which MOM catalogue is meant for resource discovery, and how is it read?
8. When will the Pantheon design, the Forge design and HIVE's tier rules be ready?
9. Can the four earlier documents named in the Master's references be attached? They are the Unified Experience, the Pantheon Gap Map, the 500 Capabilities estimate and the MOMs App Suite prompt v2.
10. Should T3 Code hosting start right after Stage 1, or wait?
