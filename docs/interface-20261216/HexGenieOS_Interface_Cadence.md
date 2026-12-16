# HexGenieOS • Interface track cadence

ASCII shell and RPG layer: what to build, in what order, relative to the G1 block.
Handoff for coding agents • 16 December 2026 • Companion to *HexGenieOS Unified Experience* (U0–U5, WO-01–36) and the Session 15 handoff.

**Reading taken.** Written from the Session 15 handoff text and the Unified Experience spec only. The repo, ledger and `scope-v3.json` were not inspected. It assumes WO-01–36 are not among the 144 queued orders. Step 0 checks that before anything is queued.

## 1. The answer in one screen

- The 144-order queue is blocked at G1 with no runnable work. The interface is the one large body of work that does not depend on G1: spec rule 3 forbids model calls for frames, gestures, minimap and replay, and modules S1–S7 are headless TypeScript.
- Run it now as a second, fixtures-only track. Do not wait for G1. Do not report it as progress on the 144.
- RPG elements land in three waves, ordered by return:
  1. **Playable ledger.** Replay, minimap, quest log, action wheel, static orb poses. Before G1.
  2. **RPG structure.** World map with boss gates, station route, inventory, crafting graph, recipe book, still Pantheon silhouettes. Before G1, on recorded runs.
  3. **Real data, then spectacle.** Real crafting, character sheets, affinity, tactical pause and live resources after G1. Orb morphs, letter particles and speech last.
- Rule for every RPG element: it is a view over real ledger or registry data. Ship the strict-ASCII, effects-off form first. Decoration is an upgrade, never a prerequisite.

## 2. Step 0, before queuing anything

1. Map WO-01–36 against `scope-v3.json` and the 144. If any already exist, keep the ledger IDs and statuses and report the overlap.
2. Get three owner decisions:
   - Admit the Unified Experience spec to scope as a fixtures-only track.
   - Where the track lives. Recommended: its own branch or worktree, chosen after U0 locates the editable source. Never the Session 15 integration branch or its receipt chain.
   - Whether a read-only replay of the real Session 1–15 ledger counts as a fixture under OD1. Recommended: yes, redacted, zero writes.
3. Run U0: locate editable TypeScript, renderer lockfile, HIVE ledger format, StarNet adapter, hardware profile, the six tactile modules and existing dependencies. If editable renderer source is missing, stop and report. Do not patch built bundles.

## 3. Rules inherited from Session 15, unchanged

- Fixtures and recordings only (OD1). No live desktop effects (OD2, OD18). No provider activation (D16). No model load, no remote fetch, no persistent service.
- Existing serial queue and separate review. One order per packet, one test per packet.
- Owner checkout, branch tips, previous receipts, sealed data, the W34 failure and guest disks stay unchanged.
- Replay reads events. It never executes a command found in a receipt.
- **GPU caution.** Last report showed about 285 MiB of free VRAM. [T] and [W] orders are headless and safe. Every [G] order needs a measured renderer VRAM figure first and must fit beside the occupied servers and OBS, or wait for a freed window.

## 4. Where each RPG element lands

| RPG element | What it really shows | Order | Wave | Before G1 |
|---|---|---|---|---|
| Replay | A recorded run, zero writes | WO-04 | 1 | Yes |
| Minimap | Worker, location, blocker, urgency, freshness | WO-08, list form via WO-07 | 1 | Yes |
| Quest log | Work-order thread: action, tool, artifact, checks | WO-08, WO-07 | 1 | Yes |
| Action wheel | Six fixed commands, same positions always | WO-22 | 1 | Yes |
| Class tiers | Butler, Genie, Pantheon as presentation profiles | WO-18 | 1 | Yes |
| Travel and loading | Six journeys with captions | WO-14 | 1 | Yes |
| Orb reactions | Static poses: idle, pressed, listening, busy, error | WO-14 fallback path | 1 | Yes |
| World map | Dependency routes on stable tiles | WO-16 | 2 | Yes |
| Boss gates | Real checks, pass counts, real actions | WO-16, WO-07 gate | 2 | Yes |
| Dungeon route | Six stations. An encounter stops with its reason | WO-15 | 2 | Yes |
| Campaign | Regions, milestones, branches, learning cycles | WO-17 | 2 | Yes |
| Inventory | Tiles and six readiness states | WO-09 | 2 | View yes, live registry no |
| Crafting bench | Typed sockets, five link states | WO-10 | 2 | View yes, execution no |
| Recipe book | Ranked recipes and operation cards | WO-11 | 2 | View yes |
| Party roster | Six still role silhouettes, switch by pose swap | U3 subset | 2 | Yes |
| Character sheet | Verified coverage, cycle counts, tested ceiling | WO-19 | 3a | Sample only |
| Affinity levels | Preferences retained across projects | WO-19 | 3a | No |
| Resource bars | RAM, VRAM, CPU, storage, unknown drawn as unknown | WO-32 | 3a | No |
| Tactical pause | Five pause states with acknowledgment | WO-33 | 3a | No |
| Deep zoom | Timeline, diffs, token stream | WO-30 | 3a | No |
| Shapeshifting | Orb becomes each role, direct role-to-role | WO-13, 20, 21 | 3b | GPU budget |
| Letters as material | Glyphs fly between text and figures | WO-23–28 | 3b | Source doc missing |
| Voice | Speech ripple, per-character voice | WO-29 | 3b | Needs a speech provider |
| Other devices | Watch, phone, TV views | WO-31 | 3b | Needs pairing |

## 5. Ordered work

### Wave 1. Playable ledger (before G1, almost all headless)

1. **WO-04 Store and ledger adapter.** Everything else is a view over this. Pass: a recorded run replays to identical state twice, a dropped event triggers one snapshot request, the Session 15 ledger loads read-only with zero writes.
2. **WO-06 Layout and control mirror**, including plain-list mode. Pass: every command reachable by keyboard with effects off, no rectangle moves while a recipe plays.
3. **WO-08 Director v1.** Depth 0 and depth 3. Pass: same inputs give the same output, and the G1 block appears at both depths.
4. **WO-07 Widgets I**, strict ASCII, plus a list-form minimap and thread (see fix 4). Pass: text snapshot at three sizes.
5. **WO-14 Recipe runner and C4b readiness.** Static poses first, then the six journeys. Pass: same captions in the same order on replay, no queue of unskippable animations.
6. **WO-18 Level profiles.** Pass: switching level changes no control rectangle.
7. **WO-22 Radial menu.** Pass: 100 hold-and-cancel cycles leave one focused control.
8. **WO-05a Interface grid on existing glyphs** (see fix 1). The only GPU step in this wave. Measure VRAM first.
9. **WO-34 and WO-36** start with the first widget and run on every order after it.

**Wave 1 exit.** The spec's U1 evidence: with the model server off, Butler reacts, opens the menu and reports offline status, and rapidly selecting three roles leaves the last one active. Plus one demo: Session 15 replays and G1 shows as the blocked gate on minimap and thread, with zero writes and zero model calls.

### Wave 2. RPG structure on recorded runs (before G1)

10. **WO-16 Map.** Gates show check counts. Pass: two runs of one project draw the same tile positions.
11. **WO-15 Station route.** Pass: an encounter event stops the route at that station with the reason shown.
12. **WO-17 Campaign and scene depths.** Pass: leaving and returning restores the same cursor.
13. **WO-09 Inventory.** Six state filters. Candidate seed data: `software-v2.csv`, if its fields fit. Verify before use.
14. **WO-11 Inspector and recipe book.** Unknown measurements print "unknown".
15. **WO-10 Graph widget**, strict-ASCII links first (see fix 5).
16. **Six still role silhouettes** from the spec's "cheap silhouette" column, as built-in poses. Role switch is a pose swap through the WO-18 presenter. No morph yet.
17. **WO-01, 03, 02, 05b** only when a Wave 2 widget is measurably blocked by missing glyphs or the 8-bit id limit.

**Wave 2 exit.** The recorded half of U2: a real recorded failure is visible on map and thread, and replay reproduces it with zero side effects. W34 is a candidate if it is in the ledger. Read it, never modify it.

### Wave 3a. Real data (needs G1)

18. Registry, typed operation, adapter, assembly, app. Execution, isolation, verification, rollback. Then the two-app proof: Poseidon resizes and exports an image, Hephaestus reuses the tile in a batch app, one part is replaced in the copy, the first app reopens unchanged.
19. **WO-19 Character sheet** on real verified coverage, then affinity criteria. No affinity logic before real retained-preference history exists.
20. **WO-32 Resource view** on live values. **WO-30 Depths 4–6.**
21. **WO-33 Pause states.** Tactical Pause stays unavailable until the resume path is proven.
22. **WO-35 Budget run** with inference and OBS running.

### Wave 3b. Spectacle (last, each one optional)

23. **WO-13 Body pass** (WO-12 only if no body baseline exists), **WO-20, WO-21.** Then U3's test of 30 directed role-to-role pairs, six entries and six returns.
24. Pack validation and the full silhouettes.
25. **WO-23–28 Letters**, once fix 9 is resolved.
26. **WO-29 Speech.**
27. **WO-31 Device views**, then U4.

## 6. Spec fixes to make before queuing

1. **Split WO-05.** 05a uses the legacy literal ids 15–109 and the existing atlas. 05b moves to 16-bit ids after WO-01. Reason: section 1 of the spec says prove the experience on existing glyphs first, but WO-05 is written as "After 01".
2. **Let WO-07 precede WO-05.** Its pass condition is a text snapshot from the CellBuffer, which needs no GPU upload.
3. **Add WO-07 and WO-05a to U1.** U1 lists WO-04, 06, 08, 14, 18 and 22, but its evidence needs something drawn.
4. **Give the minimap and thread an owner before WO-16.** No widget order draws them until Phase 5. Add list-form versions to WO-07.
5. **Allow strict-ASCII links in WO-10** (`+ - |`) so the graph does not wait on atlas page 0.
6. **Split the U2 evidence.** U2a, recorded: failure visible on map and thread, replay with zero side effects. U2b, after G1: two working apps share one assembly.
7. **Add an interim budget pass.** WO-35 requires inference and OBS, so it cannot run before G1. Run a UI-only pass, label it partial, and record renderer VRAM before any atlas upgrade.
8. **Define the truth label for replay.** Proposed: each event keeps its original label, plus a replay marker and its age. Never "live".
9. **Hold WO-23–28.** The spec says the Letters as Material document was not found and these details are proposed replacements. The owner supplies the document or accepts the proposals.

## 7. RPG elements planned earlier but absent from this spec

| Element | Where it fits | Why there |
|---|---|---|
| RPG tutorial onboarding (first person, menu as a world, characters explain their roles) | After Wave 2 | Build it as a scripted recording through the same Store and Director. It reuses every widget and costs zero model calls |
| Character-customization screen mapped to Hive functions | Wave 3b, with pack validation | It edits the Identity, Surface and Motion pack layers from section 6 of the spec |
| Living community game pass (packs, unlocks, month-away catch-up) | After pack validation and export exist | Packs are its unit. The catch-up view is a replay comparison on the campaign map. It needs its own spec section first. No work order exists |

## 8. Capability Watch tie-ins

Every claim below is the watch report's own and is unverified.

- **llama.cpp b13355.** Candidate for the CPU-only worker (zero offloaded layers) after G1 admission. It does not remove the tokenizer and chat-template blocker. Prerelease, not measured on this hardware, and it needs a fetch the current campaign forbids.
- **Phonon.** A technical fit for WO-29, but the weights are CC BY-NC. Research only. Keep WO-29 provider-agnostic.
- **Diffusers.js.** A possible provider tile behind Poseidon later. The first proof is resize and export, which needs no diffusion. Preview API.
- **Nemotron Decision 8B.** Estimated 9–12 GiB of VRAM against about 285 MiB free on a 16 GB card. Not runnable beside the current load. Park.

## 9. Session cadence

- Open each session with owner-unblock items for the 144, G1 first. Nothing else moves 120/144.
- Then interface orders, serial, headless [T] and [W] before any [G].
- Every interface order closes with a text snapshot, an effects-off check, a caption or text equivalent, and a truth label.
- Three demo checkpoints: Wave 1 exit, Wave 2 exit, the two-app proof after G1.
- Report the two tracks separately. Interface progress is never counted toward the 144.

## 10. Assumptions to verify

- WO-01–36 are not already among the 144 orders.
- Editable renderer source exists. The earlier audit saw bundles only.
- The HIVE ledger format can be adapted to contract C1 without loss.
- Read-only ledger replay is acceptable under OD1.
- The existing renderer already fits in current VRAM headroom.
