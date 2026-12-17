# Stage 0 · Baseline audit of v1 Phase 1

Lane: AUDIT (builder Claude Opus 5.5). It still needs a review from a different model family. Date: 2026-12-17. Worktree `D:/hive-work/genesis-1217`, branch `hx/genesis-1217`, HEAD `36690e737043f35bf1abcd99bc976abe764a0b58`. Nothing was installed, committed or changed. I created only this file and `OPEN_INPUTS.md`.

**Evidence level reached:** code inspection plus repo tests. The tests ran under Node v24.19.0 in headless software Chrome (local Playwright from the City checkout), on both the working tree and a clean `git archive HEAD` copy. No phone, GPU or real device was used. No HIVE event, voice or model was exercised. Software-Chrome results are "demonstrated in software", not device results.

## 0. What was audited, and what is uncommitted

- The Phase 1 code lives in `scaffold/interface/genesis/`. The core files are `engine.mjs`, `words.mjs`, `fields.mjs`, `shapes.json`, `shapes/firebird.json`, `glyphs.mjs`, `terminal.mjs`, `main.mjs`, `places.mjs`, `controls.mjs`, `shell.html`, `surface.css` and `build.mjs`. The built page is `genesis/HexGenieOS.html`.
- The older desk (`scaffold/interface/*.mts`, `HexGenie.html`) and the `D:/hive-work/interface-wo*` and `interface-plan` worktrees are earlier work orders. That earlier work covers a radial menu, poses and replay, not the S1–S3 Word Engine. I ran its documented runner once (see §3). I did not audit those worktrees line by line.
- `D:/hive-work/genesis-checks-1217/HexGenieOS-desktop.html` exists: 791,527 bytes, dated 2026-12-16 23:18. It is the `--desktop` build variant. I did not run or audit it separately.
- **Uncommitted, per `git status`:**
  - 16 modified files. The Phase 1 one is `genesis/engine.mjs`. Its diff only adds the `lastDrawShape` and `lastDrawPhase` diagnostics (lines 90, 183, 308, 336).
  - `pack-track.{css,md,mjs,test.mjs}` are modified (S10).
  - `portable-forge.*` is untracked (S9).
  - The `ops/`, `os-image/` and `tools/g1_interface_matrix.py` changes are not interface work.
  - **No Phase 1 requirement below depends on uncommitted code.** The one exception is the stats getter, which the tests do not need.
- **Finding:** the committed `HexGenieOS.html` does not match the working-tree source. `node build.mjs --check` fails with `Rebuild HexGenieOS.html`, and the first difference is in the uncommitted `pack-track.css`. The browser tests load the committed HTML, so in the working tree they test the HEAD bundle, not the uncommitted pack-track or portable-forge source.
- **Concurrent edit:** at 2026-12-17 00:25:45 -0800, after my test runs had finished, another process modified `genesis/browser.test.mjs`. It added two `click(p,'Yes, remove item')` lines in the Packs test. This audit did not make that change. The working-tree results in §2 come from before it.
- **Finding:** `build.mjs --check` also fails from a clean copy at a different path. The only difference there is a source-path comment that Vite embeds (byte 418253: `// C:/Repos/hexgenie-city/src/tokens/index.ts` versus a relative path). The check depends on where the checkout sits, so a clean checkout elsewhere can never pass it as written.

## 1. Requirements by ID

Status words: **met**, **partly**, **not met**, and **not assessed** (needs owner judgement or belongs to a later phase). Paths are relative to `scaffold/interface/genesis/`.

### S1 Word Engine

| ID | Status | Evidence |
|---|---|---|
| REN-01 [D] | met | Letter ramp `engine.mjs:24`, `:242`. Word glyphs reused in the blob `:246`. `HEXiGENieOS` fill `:250`. |
| REN-02 [D] | partly | `words.mjs:238` `sentence`, `:266` `formation`, `:280` `flight`. Only text submitted to the command box can break apart (`main.mjs:153`, and `words.md` says so). "Any text on screen" does not. |
| REN-03 [D] | met | Every cell is resampled each frame (`engine.mjs:201-254`). Flight offset per cell `:289-290`. |
| REN-04 [E] | partly | Stability `engine.mjs:238` (`stableGlyph`), dither `:111`, edges `:248`, moods `:25-33`. **Glyph motion modes are not wired:** `shapes.json` gives each shape `motion:"pulse"` and similar, but neither `engine.mjs` nor `fields.mjs` reads `motion`. |
| REN-05 [P] | partly | `glyphs.mjs` stages 928 of 2,847 wanted codepoints (`glyphs.md` "Evidence"). **Braille is 0 of 256:** the pinned font lacks it. |
| REN-06 [P] | met | cmap plus advance filter at build (`glyphs.mjs:39`, `:118`) and a browser width check. Covered by `glyphs.test.mjs` (10/10). |
| REN-07 [P] | met | Three ramps (letters, symbols, mixed) at `engine.mjs:242-252`. Selectable in Forge (`places.mjs:71`). |
| REN-08 [P] | partly | Word marks carry `{glyph,fg,bg,layer,owner,sourceWord,velocity}` (`words.mjs:50-51`). The engine's cell buffer is a `Uint16Array` of glyph and shade only (`engine.mjs:108`, `:253`): it has no per-cell owner, layer or sourceWord. |
| REN-09 [P] | met | Runs are reserved for whole words (`words.mjs:173-203`). Test "At the midpoint Firebird has … whole words" passes. |
| REN-10 [P] | partly | Word-driven and field-driven inputs share `cells` (`engine.mjs:194`, `:235`). The scene input is the ASCII `scenery.mjs` backdrop, not the three.js 3D→glyph path (`engine.mjs:175`). |
| REN-11 [P] | partly | The background has its own rate (`engine.mjs:172-178`, 3 Hz in the City mood). The blob and the word overlay are drawn in the same pass. Panels are DOM. There is no four-layer model with a separate rate per layer. |
| REN-12 [P] | met | `words.mjs:8` `cellsWide`. Two-cell ownership in the text export `engine.mjs:346`. Tests "Owners preserve exact graphemes … display widths" and the terminal clipping test pass. |
| REN-13 [P] | met | `terminal.mjs` (ANSI and plain modes, size clamp `:78`). `terminal.test.mjs` passes 12/12. |
| REN-14 [P] | partly | Seeds for words (`words.mjs:241`) and the terminal (`--seed`, `--phase`). The browser engine animates on `performance.now()` (`engine.mjs:168`) and cannot be seeded. There are no snapshot tests on the browser cell buffer, only on the text export (browser test at line 298). |
| REN-15 [E→P] | partly | Budget throw at `engine.mjs:43`. 60/30 fps `:102`, 15 fps idle after 30 s `:314`. `performance.md` reports: baseline desktop **49.42 draws/s**, phone and watch 30.00, idle 15. After the bounded-cache candidate (which is in the source at `engine.mjs:264-280`): desktop 60.00. All in software Chrome only. No device measurement. |

### S2 Genie Core

| ID | Status | Evidence |
|---|---|---|
| BLOB-01 [D] | met | Central field blob (`fields.mjs:110-122`). It changes shape on speak (`laugh-ripple`, `shapes.json`). Caveat: `speak` fires only on navigating to `messages` or `packs` with a constant `rate: 14` (`main.mjs:101,106,111`), not from live speech (see BLOB-07). |
| BLOB-02 [D] | partly | 22 shapes in `shapes.json`. "Super intelligence feel" is an owner judgement. |
| BLOB-03 [D] | partly | 22 shapes keyed by trigger `on` (`engine.mjs:21`). Triggers are UI actions and typed keywords (`main.mjs:99-111`, `:148`), not automatic events. |
| BLOB-04 [D] | partly | All six families have shapes, but they are typed as commands. Preview shapes are labelled "Glyph illustration" (`main.mjs:148`). |
| BLOB-05 [D] | not met | No personality model, and no cross-session or cross-device evidence. Look and settings persist (`main.mjs:13-18`); `message`, `step`, `name` and `tier` also persist (`places.mjs:33-35`, `tiers.mjs:46`). |
| BLOB-06 [P] | partly | All ten states exist as shapes and labels: rest, listen, think, speak, acting, show, unknown, failure, sleep, wake (`main.mjs:21-22`). There is no state machine with transition rules. Any `signal` jumps straight to a shape (`engine.mjs:122-147`). |
| BLOB-07 [P] | partly | Token-rate stand-in `speaking=rate/22` (`engine.mjs:129`) drives the wave (`fields.mjs:108`). The rate is a constant 14 from navigation (`main.mjs:111`). There is no audio loudness input. |
| BLOB-08 [P] | partly | Point shapes are data (`words.mjs:18` `loadShape`, `shapes/firebird.json`). The 22 `shapes.json` entries name built-in code fields (`field:"graph"`) and lack the §5 contract keys (`family`, `source`, `ramp`, `hold`). |
| BLOB-09 [P] | partly | The default build uses only head **size ratios** as a seed (`engine.mjs:11`, `:191`). Head silhouettes come only in the `--private-heads` build (`build.mjs:32`), which is held under the Tripo licensing hold (`heads.md`). |
| BLOB-10 [P] | partly | Blend phase lasts 460 ms (305 ms for the menu, 115 ms for listen) (`engine.mjs:184`), under 600 ms. There is **no queue:** a new signal replaces the transition at once (`:140-143`). The "at most one queued" rule is not implemented. |
| BLOB-11 [P] | met | `progress()` validates a real value (`words.mjs:299`, `engine.mjs:125-127`). The meter shows that value (`main.mjs:65-66`). Steps come from the real setup step (`main.mjs:63`). |
| BLOB-12 [P] | partly | Frayed `shrug` field (`fields.mjs:101-105`). It fires on `unknown` input, not on a confidence value. No code reads `confidence`. |
| BLOB-13 [P] | partly | Tapping during a flight signals `listen` (`main.mjs:200`), with a 115 ms transition (`engine.mjs:184`). The browser test checks the shape change (`browser.test.mjs:242-274`). The **≤ 150 ms latency is not measured**, and there is no voice interrupt. |
| BLOB-14 [P] | met | Breathing and drift on `t` (`fields.mjs:110-115`). In reduced motion it holds still, which is allowed. |
| BLOB-15 [P] | not met | Not in the engine. `tiers.mjs:111` only draws a five-lobe diagram. This belongs to Phase 3 (parked). |

**First 12 shapes:** all 12 named shapes are in `shapes.json`: breathe, perk, shrug, laugh-ripple, node-graph, split-compare, timeline, ring, path, compass, mini-window and mini-playfield. Browser tests drive each one (`browser.test.mjs:276-296`, `:398`), but by command, not by event.

### S3 Launch Menus

| ID | Status | Evidence |
|---|---|---|
| MENU-01 [D] | met | Buds grow from the blob field (`fields.mjs:10`, `engine.mjs:212`). |
| MENU-02 [D] | met | Settings, Messages, Phone and Clock (`fields.mjs:8`). |
| MENU-03 [D] | partly | The world map exists: `world.mjs:7` lists the places (`settings`, `messages`, `phone`, `clock`, `forge`) with characteristics at `:26-32`, and `pantheon.mjs:13,20-47` maps the launch menus to `ENTER`, layout and tiles. Verdict stays `partly`: `pantheon.mjs` opens with an S7 replacement note, and this audit did not confirm that the launch-menu lobes show the themed place names. |
| MENU-04 [P] | partly | Hold for 560 ms (`main.mjs:179`) or type "menu" (`:138`). Lobe labels are DOM buttons (`main.mjs:244-246`), not built from blob characters. |
| MENU-05 [P] | partly | The panel opens and the blob moves to the side column (`surface.css:55-58`), with a glyph transit (`main.mjs:113`). The lobe does not itself expand into the panel. |
| MENU-06 [P] | met | Reverse transit from the panel to the heart (`main.mjs:85-91`). |
| MENU-07 [P] | not met | There is no logic for seven per ring or a second ring. Only four items exist. |
| MENU-08 [P] | met | Letters fly to the matching lobe (`main.mjs:229-236`). Field filter `fields.mjs:10`. |
| MENU-09 [P] | met | Motion, contrast and size are the first three settings (`places.mjs:48-50`). |
| MENU-10 [P] | met | Clock numerals in the field (`engine.mjs:187-189`, `:222-225`). Keypad `:226-233`. |
| MENU-11 [P] | met | "Local drafts only. Nothing is sent." (`places.mjs:115`). "Offline dial pad. Calls are unavailable." (`:120`). |
| MENU-12 [P] | met (software) | `performance.md`: every route reached a usable panel within 400 ms (141–166 ms desktop baseline). Keyboard reach is tested (`browser.test.mjs:140`). On the watch, the first Phone key sits below the fold. |

### Global rules that Phase 1 depends on

| ID | Status | Evidence |
|---|---|---|
| G-01 [D] | partly | The blob, buds and transitions are glyphs. Panels use DOM form controls, and `surface.css` has 24 border or background rules. R1 now covers the user's own media only, not these controls. |
| G-02 [D] | partly | Desktop, phone and watch viewports use one look (browser tests at 390×844, 320×568 and 240×240). Tiers change presentation only (`tiers.md`). |
| G-03 [D] | met | No `fetch`, URL or socket in the genesis runtime sources. The font and atlas are inlined at build (atlas read `build.mjs:23`, font `:24`, `__ATLAS__` defined `:39`, `FONT_DATA` inlined `:49`). Tests fail on network or WebSocket use (`touch.browser.test.mjs:28`). |
| G-04 [D] | met | Settings, Messages, Phone and Forge edit in place (`places.mjs:44-122`). |
| G-05 [D] | partly | Themes are data (`world.mjs`, `pantheon.md`). The Pantheon design itself is missing. |
| G-06, G-07, G-08 [D] | not assessed | These need owner judgement. |
| G-09 [D] | not assessed | Hosting is S4 (Phase 2). |
| G-10 [E] | partly | Accessibility flags `main.mjs:52-54`. City `palette` imported at `engine.mjs:2`. The blob tone ramps (`engine.mjs:25-33`) are new hex values, not the nine §2 tokens. |
| G-11 [P] | met | Glyph transit between layouts (`main.mjs:24-50`). |
| G-12 [P] | met | The progress value is real (above). Illustrations are labelled (`main.mjs:148`). Rest shows "No verified overnight results" (`browser.test.mjs:290`). |
| G-13 [P] | met | Canvas is `aria-hidden` (`shell.html:17`). Text is DOM. Text view export (`places.mjs:125-128`). |

**Counts (55 items):** met **23**, partly **25**, not met **3** (BLOB-05, BLOB-15, MENU-07), not assessed **4**.

## 2. Acceptance checks 1, 2, 3, 11 and 12

### Commands run

The runs used Node v24.19.0, from `scaffold/interface/genesis/`, one file at a time: `node --test <file>.test.mjs`. Every `*.test.mjs` file ran except `heads.test.mjs`. I skipped that one because its lock test edits `heads-lock.json` in place, and Stage 0 may change no existing file. It is **NOT_RUN**.

| Tree | Files | Tests | Pass | Fail | Skipped |
|---|---:|---:|---:|---:|---:|
| Working tree, uncommitted included | 21 | 254 | 254 | 0 | 0 |
| Clean `git archive HEAD` (36690e7) in the scratchpad | 20 (no portable-forge) | 207 | 207 | 0 | 0 |

Per file, working tree and then clean copy:

| File | Working tree | Clean |
|---|---:|---:|
| `browser.test.mjs` | 18 | 18 |
| `forge-studio.test.mjs` | 9 | 9 |
| `glyphs.test.mjs` | 10 | 10 |
| `material-fields.test.mjs` | 6 | 6 |
| `notes-live.test.mjs` | 16 | 16 |
| `pack-track.test.mjs` | 29 (uncommitted) | 20 |
| `pantheon.test.mjs` | 19 | 19 |
| `portable-forge.test.mjs` | 17 (untracked) | absent |
| `rest.browser.test.mjs` | 5 | 5 |
| `rest.test.mjs` | 9 | 9 |
| `scenery.test.mjs` | 7 | 7 |
| `terminal.test.mjs` | 12 | 12 |
| `tiers.test.mjs` | 8 | 8 |
| `touch.browser.test.mjs` | 6 | 6 |
| `touch.test.mjs` | 10 | 10 |
| `words.test.mjs` | 9 | 9 |
| `work-compare.test.mjs` | 7 | 7 |
| `work-trials.test.mjs` | 2 | 2 |
| `work.browser.test.mjs` | 14 | 14 |
| `work.test.mjs` | 7 | 7 |
| `world.test.mjs` | 13 | 13 |

Every file reported all of its tests passing in both trees.

Other runs:

- `node build.mjs --check` failed in both trees. The reasons are in §0.
- From `scaffold/interface/`, `node verify-all.mts --headless-only` exited 0 with "25 offline checks passed. Browser skipped." That covers the older desk only.
- Raw logs went to the session scratchpad (`…/scratchpad/wt/*.log` and `…/scratchpad/cl/*.log`), which may be cleared. Counts are copied above.

### Results

| Check | Result | Basis |
|---|---|---|
| 1. Sentence → shape → same sentence | **PASS** (software) | `words.test.mjs` passes 9/9, including "Seeded mixed-script layouts round trip in 128 reproducible grid sizes" and "The whole round trip stays in bounds on tiny, narrow and 36,000-cell grids". In the browser, "Pointer drag, hold, interrupt … Unicode reassembly" checks that `#response` equals `José é 👩🏾‍🚀 研究 · 星` after the flight (`browser.test.mjs:242-274`). The terminal round trip also passes. |
| 2. Twelve shapes fire from real events, and a dropped-in shape file loads | **NOT_RUN**: no test for this criterion exists. **Code inspection: not met.** | All 12 shapes render, but from typed commands and navigation (`main.mjs:99-111`, `:148`). There is no event bus, no event contract (`type/value/label/position/confidence`), no mock event source and no recorded event script anywhere in `genesis/`. The `shapes/` folder is read at **build** time (`build.mjs:47`), so a dropped-in file needs a rebuild. Forge "Load shape" is a manual upload (`places.mjs:74-77`), not folder loading. |
| 3. Four menus open and close from the blob, with no launcher | **PASS** (software) | "Keyboard menu, focus, filtering and all four places" and "Touch menu and layout" at 390×844, 320×568 and 240×240 pass. `shell.html` has no dock or launcher element (`:17-19`). |
| 11. `motion=reduce` and `contrast=high` on every screen | **PARTIAL.** The tests that exist pass. "Every screen" is NOT_RUN. | "Reduced motion stands still …" checks eight illustration shapes plus Rest. "Reading settings … persist through reload" sets High contrast (`browser.test.mjs:320-355`). There is a terminal `motion off` test. No test walks all 14 panels (`places.mjs:14`) in both modes. |
| 12. ≤ 36,000 cells on every device class | **PASS** (software) | The engine throws above the budget (`engine.mjs:43`). Every `shape()` assertion checks `cols ≤ 360` and `cols×rows ≤ 36000` (`browser.test.mjs:74`). The terminal clamp is tested. The largest grid measured was 14,400 cells (`performance.md`). "Device class" here means a Chrome viewport, not hardware. |

## 3. Gaps before Phase 1 can be called complete (input to the reviewer)

1. Add an event bus that implements the §5 event contract, with a mock source and a recorded script (BLOB-03, 04, 11, 12, check 2).
2. Load shapes from the folder at runtime. Add the contract fields to the shape files (BLOB-08, check 2).
3. Wire the glyph motion modes (REN-04).
4. Add a one-shape queue (BLOB-10). Measure interrupt latency (BLOB-13).
5. Give the browser engine a seedable clock and cell-buffer snapshot tests (REN-14).
6. Run the check 11 sweep over every panel.
7. Make `build.mjs --check` independent of checkout location. Rebuild or commit the HTML so the browser tests cover the current source.
