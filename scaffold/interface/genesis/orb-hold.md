# Stage 1A · The orb you can hold

Type `hold` (or Settings → Appearance → Hold the orb). Everything here runs with every language model unloaded, offline, from the single `HexGenieOS.html`.

| Item | What it does now | Module | Test |
|---|---|---|---|
| 1 Living window (interaction 1) | Tilt (pitch and roll, yaw ignored) or the desktop pointer moves the viewpoint around the fixed orb. Neutral pose at entry; recentres on rotation, on return from background and on **Recentre**. Foremost glyphs shift most, the rim least, the backdrop drifts opposite; a rim catches the virtual light. DOM controls and captions never move. Sensor listeners are removed while hidden. | `living-window.mjs`, `motion-modes.mjs` `shifter` | `orb-hold.test.mjs` (three living-window tests), browser "Living window" |
| 2 Touch with weight (2) | Press, pull, release: the owner's jelly board takes every event in the same call and ripples; the glyph lookup is displaced by its field and lit by its slope. One `navigator.vibrate(10)` when the skin snaps back on release; silent elsewhere. | `touch-skin.mjs` → `vendor/coach-portal/portal-board-jelly.mjs` | "Gate: touch works with every model unloaded" (pure and browser), "One haptic tick…" |
| 3 A trail that becomes a tool (3) | **Trace a crop frame**, then drag through the orb. The board's lit gash shows the path; on release the lit cells under the arc leave the orb, the word engine allots them to the frame edge and they fly there. The frame's real share of the stage is read out as text. Crop frame first. | `trail-tool.mjs` | Snapshot `snapshots/hold-crop-frame.txt`, browser "Trail tool" |
| 4 A connected surface (18) | Pull a card: neighbours yield by 0.35^distance; on release every card springs home from its current velocity. | `card-springs.mjs` | pure "Connected surface", browser "Connected surface" |
| 5 Four motion modes | Full 3D, lean 3D (physics every second column), authored 2.5D (poses baked from the 3D glyph pass at 10 per second, cached by character and action, three layers at display rate), reduced or still. Any mode on any device. The governor steps down under sustained pressure (never below 2.5D) and recovers to the chosen mode. | `motion-modes.mjs` | pure governor/pose/layer tests, browser "every motion mode … keeps the same controls", "art test sequence" in full3d and authored25d |
| 6 Accessible parity (ability 9) | Keys on the focused Genie: arrows press and pull, Shift+arrow flings, Enter releases. Buttons for every gesture (lean, recentre, the art test beats, trace, crop by numbers). Arrow keys pull a focused card; Enter tugs it. Motion mode, reading level (plain or standard copy), target size and contrast are set independently. | `orb-hold.mjs`, `orb-hold.css` | browser "Accessible parity", "Access settings are independent" |

## Gate 3 status (review `stage1a-gate2-antigravity.md`)

The review rated all six items partly met. After the gate 3 fixes each is met **at software level** (software Chrome and Node, no phone):

| Item | Review's reason | Fixed by | Remaining, and why |
|---|---|---|---|
| 1 Living window | listeners live and waking the engine on every page and in reduced/still (PB-B2); a `<select>` wedged the freeze (PB-SF10) | `hold.sync()` from `main.mjs` on every page or motion change: the window is attached only on the Hold page with motion on, detached otherwise with the view at rest. Only a card drag freezes the view; lean buttons ignore the freeze. | Tilt feel, tremor and travel need a phone. |
| 2 Touch with weight | ripples spawned and frozen in still (PB-B2); `vibrate(10)` on Home taps (PB-SF3); `PROVIDERS['constructor']` crash (PB-SF5) | The skin is fed only on the Hold page with motion on; the hold page has one tick (at snap-back), the press tick from `main.mjs` is skipped there; own-property provider lookup. | Haptic feel needs a phone. |
| 3 Trail → tool | tool painted on every page with a stale grid (PB-B1); shade-5 edge lost in the orb (PB-SF1); extended glyphs skipped (PB-SF2) | Painted only on the Hold page; re-planned from its arc on return and on any grid change; `paintTool` refuses a buffer of another size. Edge and landed letters at shade 7 in a cleared one-cell band; letters spread evenly round the edge; any visible glyph flies. | Only the crop frame tool exists; applying it to a photo is step 9. |
| 4 Connected surface | Enter/switch moved no neighbour; blur left cards displaced with an endless loop (PB-B3); springs under reduced motion (PB-B2) | `cards.tug()` displaces the card and its neighbours at once, then they spring home; blur, page change and hiding release and reset; under reduced motion cards snap and no loop runs. | none at software level |
| 5 Four motion modes | still redrew on pointer moves (PB-B2); lean 3D did not freeze the backdrop, pose key incomplete (PB-SF7); two motion controls disagreed (PB-SF4) | Window detached in still/reduced; lean 3D freezes the city backdrop; the pose key includes lobes, fray, portrait, progress, keypad key and speaking rate; one status line says what motion is in force and which control set it. | "Recognisable without a label" needs a person; phone frame times unknown. |
| 6 Accessible parity | switch tug, blur and Space desync (PB-B3); reduced motion not honoured (PB-B2) | As items 4 and 1; Space releases a keyboard pull like Enter; blur on the Genie releases. | Switch hardware not tried; only `click()` with no pointer. |

Motion modes stay app-wide (still mode feeds `state.reduced` everywhere); the living window, the jelly skin, the trail tool and the governor's automatic steps run only on the Hold page (other pages run at the chosen mode).

## Gate 4: one reset path (review `stage1a-gate3-antigravity.md`)

Gate 3 still leaked state when inputs were mixed: a reduced-motion toggle mid-touch froze ripples on Hold and Home (G3-B1); hiding the tab mid card drag left the view frozen (G3-B2); a keyboard pull followed by a pointer drag left `pulling` set and ate the next Enter (G3-B3).

- **One exit path.** `rest(reason)` in `orb-hold.mjs` is the only way out. It cancels the contact a key pull or tap holds, the 230 ms tap timer, the jelly board (`skin.reset()` disposes and re-creates it, empties ripples and trail, with no tick), the view freeze, card holds and springs and their loop, the trace and a pending re-plan. It then wakes the engine. These all call it: page change, motion setting change and motion mode change (`sync()` compares page, calm and chosen mode with the last call); `visibilitychange` to hidden; blur of the Genie or a card; `pointercancel`; a resize that changes the width; and a cancel event in the input stream. `releaseAll` is gone.
- **The draw hooks guard themselves.** `time`, `displace`, `paint` and `frame` check `onHold() && !calm()` (and the governor not still), so stale state cannot draw: off Hold or under reduced motion they write nothing. `genieHold.writes` counts the cells they changed.
- **One owner per input.** Key presses, pulls and the tap carry `keys:true`; any pointer event clears a key pull, so the pointer takes over the Genie (G3-B3). The Genie tap goes through `hold.tap()`, which owns its timer. The Forge tap timer is cleared on any page change (SF-G3-3).
- **Should-fixes.** The crop readout is refreshed whenever the tool is re-planned (SF-G3-1). The governor ignores frame times while calm and only announces on Hold (SF-G3-2).
- **The matrix test.** Browser test "Exit matrix": 9 starts (Genie and card, each by pointer, keys, switch, and keys mixed with pointer; plus a pointer trace) × 7 exits (page, reduced motion, mode change, hidden, blur, pointercancel, resize), where each exit applies, which makes 56 cases. Each case checks all 11 transient fields of `genieHold.transient` at rest after the exit and again after the keys and pointer are let go. It also checks that the hold hooks write no cell on Home, and that Home's cell buffer is identical to a freshly loaded Home under reduced motion. Under a fixed `?clock` the v1 contact solver never decays, so Home can only be compared with motion off.

## Gate 5: one owner, one generation (review `stage1a-gate4-antigravity.md`)

Gate 4's `rest()` reset only what lived in `orb-hold.mjs`. The hold's touch also lives in the engine: the v1 contact (`contact.down`), the event queue drained at the next frame, the glyph hysteresis, and `main.mjs`'s pointer map. So a drag interrupted by a hidden tab or by Escape with no pointerup left the orb bent on Hold and Home and stopped 2.5D poses (G4-B1). Separately, the tap, the keyboard pull and the pointer each kept their own flags, and those flags could disagree (G4-B2).

- **One owner.** `owner` in `orb-hold.mjs` is `idle`, `pointer`, `keys` or `tap`; `pulling`, `tapTimer` and `down` no longer decide anything on their own. On Hold every Genie event goes through `genie(e, from)`: the pointer from `main.mjs` (`hold.pointer`), keys and art-test beats from `press`/`pull`/`release`, and Enter or a switch from `tap()`. A `down` from a new owner first cancels the old gesture: it sends a contact cancel and clears the tap timer and the key pull. Events from anyone but the owner are dropped. `up` or `cancel` returns the owner to `idle`. A pointercancel is an exit, so it calls `rest()`.
- **One generation.** `engine.mjs` stamps every queued event with the generation its gesture began in, and the drain keeps only current ones. `engine.cancel()` bumps the generation, empties the queue, clears the v1 contact and the glyph hysteresis, and wakes the engine. `rest()` calls it unconditionally. A gesture's later events are stale: the pointer's moves and up in `main.mjs` (`gesture`), the tap timer's up, the Forge tap timer's up, and Home's long-press timer. They are dropped, whatever order they arrive in. A stale pointer is not counted as a second finger.
- **Reduced motion draws a still.** Reduced-motion frames now clear the glyph hysteresis as a fixed clock does. Before this, the still frame after switching to reduced kept glyphs chosen in the moving frames: 49 cells differed from a page loaded reduced, with no hold involved.
- **`genieHold.transient` reads the real state**, 17 fields: `owner`, `tapTimer`, `keysPull`, the engine's `contactDown` and `queued`, the skin's `down`, `pending`, `ripples` and `trail`, `jellyLive`, `frozen`, `cardHeld`, `cardGrip`, `cardLoop`, `cardsMoved`, `tracing` and `planPending`.
- **Should-fixes.**
  - SF-G4-1: the governor steps only on Hold with motion on; `.hold-motion-now` follows a step; leaving Hold restores the chosen mode.
  - SF-G4-2: `visibilitychange` and `resize` reset only on Hold.
  - SF-G4-3: a Reading or Target change on Hold calls `rest('settings')` before the cards are rebuilt.
  - SF-G4-4: the vendored board always initialises with motion on. The hold already feeds it nothing when motion is off, and Settings can override the system. `matchMedia` is shadowed only for the synchronous `init()` call.
- **Matrix.** "Exit matrix (held | same frame)", run on a real clock:
  - 13 starts: the 9 from gate 4, plus `tap pending`, `tap then pull`, `pull then switch click` and `tap then pointer`.
  - 7 exits. Blur applies to the 10 focus starts and pointercancel to the 6 pointer starts, so there are 81 cases per timing and 162 in all.
  - Two timings. `held`: the exit comes two frames after the start, with the pointer and keys still down. `same frame`: animation frames are held from just before the start until just after the exit, so the queue never drains in between.
  - Each case checks the 17 fields after the exit and again after letting go. It checks Home before letting go and after: there must be no hold writes over 8 frames, and the buffer must equal a fresh Home. Home is compared under reduced motion, where t is 0 and a contact still held down would still bend the orb.

### State audit (gate 5)

Found by grepping `addEventListener`, `on*=`, `setTimeout`/`setInterval`, `requestAnimationFrame` and every mutable `let` or closure field in `orb-hold`, `touch-skin`, `living-window`, `card-springs`, `trail-tool`, `motion-modes`, and the hold wiring in `main.mjs` and `engine.mjs`. "Exits" means page, motion, mode, hidden, blur, pointercancel, resize and settings.

| State | Where | Cleared by `rest()`? | Reached by every exit? |
|---|---|---|---|
| `owner`, `pos` (key pull) | orb-hold | yes (`idle`, 0) | yes |
| `tapTimer` (setTimeout 230 ms) | orb-hold | cleared; its up is generation-stamped, and owner-checked | yes |
| `jellyLive` | orb-hold | yes; recomputed per frame only on Hold with motion on | yes |
| `tracing`, `planPending`, `arc` points | orb-hold, trail-tool `createArc` | yes | yes |
| `tool`, `toolPoints`, `toolStale`, `toolStart`, `shares` | orb-hold | no: the made tool persists by design; painted only on Hold, re-planned on return or resize | n/a |
| `cards` (`held`, x/y/vx/vy, `hx`/`hy`) | card-springs | yes (`cards.reset()`); `still` set by `sync()` | yes |
| `grips[i]` (`start`, `last`, `key`; was closure state) | orb-hold | yes | yes |
| `cardRaf` (rAF loop), `cardLast` | orb-hold | cancelled, 0 | yes |
| card `style.transform` | DOM | yes | yes, including the settings rebuild (SF-G4-3) |
| card pointer capture | DOM | no: a captured pointer's later events find no grip and do nothing | yes |
| skin `down`, `pending`, `ready`, board `S` (ripples, trail, hold, lastSpawn), uniforms | touch-skin, vendored board | yes (`skin.reset()`: dispose, empty, re-init) | yes |
| skin `generation` | touch-skin | bumped; a late boot is ignored | yes |
| skin `stats` counters, `haptic`, `unitPx` | touch-skin | no: counters and settings, not gestures | n/a |
| `win.frozen` | living-window | yes | yes |
| `win` target/current view, `source`, listeners | living-window | no: live input that follows the current pointer or tilt; detached and zeroed off Hold or when calm, recentred on hidden and rotation | yes |
| governor `active`, ring, `since`, `calmSince`, `steps` | motion-modes | no: adaptive; steps only on Hold; restored to the chosen mode on leaving Hold (SF-G4-1) | n/a |
| pose cache (map, `hits`, `bakes`) | motion-modes | no: a cache keyed by everything that changes the pass; cleared on a mode change | n/a |
| `resets`, `writes`, `wasOn`/`wasCalm`/`wasMode` | orb-hold | no: diagnostics and change detection | n/a |
| `scratch`, `gash` | orb-hold | no: per-call scratch, overwritten each use; `gash` refs nulled after each paint | n/a |
| heart `keydown`, `blur`; doc `pointerdown`/`pointerup`/`pointercancel`/`lostpointercapture` (freeze), `visibilitychange`; view `resize` | orb-hold `bind` | page-lifetime listeners; each one calls `rest()` only on Hold | yes |
| engine `events` queue | engine | emptied (`cancel()`), and stale generations dropped at drain | yes |
| engine `contact` (v1 Contact: `down`, tx/ty, press, pull, age, membrane, flecks) | engine, touch-motion | yes (`contact.clear()`) | yes |
| engine `history` (glyph hysteresis) | engine | yes; also cleared every reduced-motion frame | yes |
| engine `generation` | engine | bumped | yes |
| engine `raf` loop, `needs`, `slow`, `detail` | engine | no: the engine's own scheduler and frame-pressure state, not hold gestures; `detail` is recomputed per frame | n/a |
| `points` Map (pointer ids) | main `interact()` | not emptied, but stale: moves and up carry the old generation and are dropped; pruned at the next pointerdown, so not counted as a second finger | yes |
| `gesture`, `start`, `last`, `velocity`, `moved`, `multi`, `separation` | main `interact()` | not reset, but only read with a current gesture; a stale release does no navigation | yes |
| `lastRelease` (click-echo guard) | main | no: it must survive, to swallow the click that follows a stale pointerup | n/a |
| heart `click` after a pointer gesture (`detail` ≥ 1) | main | n/a: a click that ends an interrupted gesture is dropped like its other events (found by the matrix: after a pointercancel the late mouse click opened the menu on Home); a switch click (`detail` 0) is always current | yes |
| `hold` long-press timer (Home, 560 ms) | main | not cleared; its callback now checks the generation (found by this audit) | yes |
| `forgeTap` timer (Forge) | main | cleared in `panelState()`; its up is generation-stamped | yes |
| `matchMedia` stand-in | touch-skin `boot` | restored synchronously after `init()` | n/a |
| `myr5JellyFF`, `trail3d` globals | vendored board | no: debug hook and the module's own pointer to `S`, replaced on each init | n/a |

The audit and the matrix found four items beyond the review, all fixed:

- the long-press timer could open the menu after a page change made with the pointer still down
- the glyph hysteresis kept bent glyphs after a cancel
- reduced-motion stills carried hysteresis in from moving frames
- the click ending a cancelled pointer gesture reached Home

## Reused, not rewritten

- Engine (`engine.mjs`): one render pass, cell buffer, glyph sheet, contact solver, reduced path. Stage 1A adds hooks only (list below).
- Word engine (`words.mjs` `sentence`, `loadShape`): plans where the pulled letters land on the frame edge.
- Grid and palette (City `grid.ts`, `tokens`), glyph atlas, event bus (`genie-core.mjs` through `signal`), controls (`controls.mjs` `el`, `choice`, `button`, `store`, `restored`).
- v1 glyph materials (`touch.mjs`, `touch-motion.mjs`, `material-fields.mjs`): still the glyph rendering; the jelly board's field is layered on the jelly lookup.
- Owner's code, vendored unchanged (see `vendor/coach-portal/NOTICE.md`): `portal-board-jelly.mjs` (physics: press/drag/release ripples, drag spacing, trail, hold; its GLSL `jellyField` is sampled on the CPU with its constants read from the shader text), `character-phone-sensor.mjs` `createTiltLook` (pitch and roll from gravity, dead zone, recentring).
- No new dependency. No install.

## Edits to files under review

- `engine.mjs`: optional `hold` option; `t` through `hold.time`; `hold.input(inputs)` after the contact step; jelly lookup through `hold.displace`; a baked pose replaces the field pass when `hold.bake` gives a cached key, and a fresh pass is stored; `hold.paint` after the field pass; per-cell `hold.shifter` offsets and rim shade in the draw loop; `detail=2` in lean 3D; `hold.frame(spent, now)` for the governor; the Hold page draws jelly. Gate 3: the bake key gets lobes, fray, portrait, progress, keypad key and speaking rate; lean 3D freezes the city backdrop; menu labels clear bracket room only when focused (PA-SF1); `stats.scene`.
- `main.mjs`: create the hold module, pass its hooks, `still` mode feeds `state.reduced`, `hold` command and page phrase, a tap on the Genie on the Hold page stays on the page, `hold.bind`, `window.genieHold` diagnostics. Gate 3: `hold.sync()` in `refresh()` and `panelState()`; no press tick on the Hold page (two lines); `window.genieHoldText` (the live cell buffer as text, for tests). Gate 4: the Genie tap on Hold calls `hold.tap()` through a module-level alias (`interact()` shadows `hold`); the Forge tap timer is cleared in `panelState()`.
- `touch-skin.mjs` (gate 4): `reset()` disposes and re-creates the board and clears the ripple and trail uniforms; `displace()` returns whether it moved the sample.
- `engine.mjs` (gate 5): queued events carry a generation and stale ones are dropped at drain; `cancel()` (generation++, empty queue, `contact.clear()`, clear glyph hysteresis); `generation` and `touch` getters; reduced-motion frames clear the glyph hysteresis.
- `main.mjs` (gate 5): Genie pointer events carry their gesture's generation and go through `hold.pointer` on Hold; stale pointers are pruned at pointerdown and a stale release does no navigation; the long-press and Forge tap timers check or carry the generation.
- `touch-skin.mjs` (gate 5): the board initialises with motion on (SF-G4-4); `pending` getter.
- `places.mjs`: the Hold page, its link in Settings, the access controls in Settings → Reading.
- `build.mjs`: `orb-hold.css` in the style list.

## Measurements beside the proposed values

All tuning lives in `hold-settings.mjs`, status `proposed`. Measured on this PC in software Chrome (GPU off), Hold page, view sweeping and two jelly presses, 4 s per row (`node orb-hold-measure.mjs` → `orb-hold-frames.json`):

| Viewport | Mode | Frame gap p50 / p95 / p99 ms | Draw p50 / p95 / p99 ms | Draws in 4 s | Grid |
|---|---|---|---|---|---|
| 1180×900 | full 3D | 16.7 / 16.7 / 16.8 | 3.3 / 4.0 / 5.0 | 241 | 80×54 |
| 1180×900 | lean 3D | 16.7 / 16.7 / 16.8 | 3.1 / 3.9 / 4.2 | 241 | 80×54 |
| 1180×900 | authored 2.5D | 16.7 / 16.8 / 16.8 | 2.1 / 3.0 / 3.9 | 241 | 80×54 |
| 1180×900 | still | 16.7 / 16.7 / 16.8 | none drawn | 0 | 80×54 |
| 390×844 | full 3D | 16.7 / 16.8 / 16.8 | 0.8 / 1.1 / 1.4 | 240 | 35×23 |
| 390×844 | lean 3D | 16.7 / 16.8 / 16.8 | 0.7 / 1.0 / 1.2 | 241 | 35×23 |
| 390×844 | authored 2.5D | 16.7 / 16.8 / 16.8 | 0.5 / 0.8 / 1.1 | 240 | 35×23 |
| 390×844 | still | 16.7 / 16.7 / 16.8 | none drawn | 0 | 35×23 |

Re-measured after gate 3. Still mode draws nothing during the pointer sweep (gate 2: 241 draws).
The engine targets 30 fps below 851 px wide; the frame gap is the browser's animation tick. No step-down occurred in any row.

| Setting | Proposed | Measured |
|---|---|---|
| Interaction rate | 60 Hz | 60 Hz tick at 1180 px; the engine draws at 30 Hz below 851 px (software Chrome) |
| Tilt tremor ignored | 0.4° | unknown (no phone) |
| Full travel | 11° (10–12°) | unknown (no phone) |
| Foremost shift | 0.6% of width (0.3 / 0.6 / 1.0 selectable) | 0.6% in the pure test; feel unknown (no phone) |
| Smoothing | 70 ms time constant | 63% at 70 ms in the pure test (by construction) |
| 2.5D layers | +6 / +2 / −2 px on 1080 wide | as set (pure test); feel unknown |
| 2.5D poses | 10 per second, 24-pose cycle, ≤ 96 cached | baked and replayed in the browser test |
| Card tug (switch, Enter, Space) | 36 px, neighbours 0.35^distance | 12.6 px first neighbour (pure test); feel unknown |
| Haptic tick | 10 ms | fires once per release in software Chrome (stub); on a phone: unknown |
| Interrupt (gate 2 N-1) | ≤ 150 ms | 117 ms tap to settled listening frame |

## Stubbed or unfinished

- Tilt has run only against synthetic `deviceorientation` events; Android's game rotation vector is reached only through Chrome's `deviceorientation`, unverified.
- "Recognisable without a label" in the art test needs a person; the test checks state, shape and ink per beat only.
- Only the jelly board is wired. The other five boards (pond, paper, quilt, wood, ice) are not vendored yet; `PROVIDERS` in `touch-skin.mjs` is where they go.
- The trail tool makes only the crop frame; waveform edge and brush are not built. The frame is not yet applied to a photo (step 9).
- The Enter/switch card tug is a short spring (about 0.4 s); the gate 3 screenshot caught it after it had settled, so the yield is shown by the browser test's DOM reads, not by a still image.
- Bundling AGPL files into the page conflicts with `AGENTS.md`'s licence boundary; recorded in the NOTICE as open question Q-H.

Needs a real phone: tilt feel and the three strengths, tremor and travel, the haptic tick, frame times and battery, 2.5D versus 3D legibility, touch targets with a thumb.
