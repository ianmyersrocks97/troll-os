# HexGenieOS Interface — Build Prompt

**How to use:** attach the two files in Sources A, edit the Owner settings block, then paste everything below the line into the coding agent.

---

You are building the HexGenieOS interface: a full-screen operating-system shell drawn entirely in text glyphs, centred on a shape-changing blob. Build it to `HexGenieOS-Interface-Spec.md` (v0.1). The spec is the source of truth. This prompt tells you what to read, what to build first, and how to report.

## Owner settings

```
PHASE:      1          # build only this phase, then stop for review
TARGET:     standalone web app, full-screen, same stack as the live page
WORKSPACE:  <path to the HexGenieOS source project, or "new package hexgenie-os/">
PUBLISH:    no         # commit on a branch; do not push, deploy or publish
LANE:       builder    # builder | reviewer | tester
```

## Sources — read in this order

### A. Attached — read fully before writing code

1. `HexGenieOS-Interface-Spec.md` — 135 requirements with tags, data contracts and acceptance checks.
2. `HexGenieOS-Board-Prompts.md`, plus any boards generated from it — visual direction only. Where a board and the spec disagree, the spec wins.

### B. Live baseline — reuse, do not redesign

- Repo: `https://github.com/MomInc-MBS/mominc-mbs.github.io` at commit `62e247b` (2026-12-12)
- Live page: `https://mominc.online/HexGenieOS/`
- The repo holds the built bundle only. File hashes change on every rebuild, so match files by prefix.

| File under `HexGenieOS/` | Take from it |
|--------------------------|--------------|
| `assets/grid-*.js` | Palette, glyph atlas spec and coverage table, density ramp, edge glyphs, grid layout limits, stability and dither, moods, night/dawn/day look, ambient glyph sets, sign-text layout |
| `assets/renderer-*.js` (large, ~800 KB) | three.js r187 scene renderer, the 11-entry material table, the glyph pass |
| `assets/renderer-*.js` (small, ~12 KB) | Reference scenes: material swatches and a wet street |
| `assets/overlay-*.css`, `assets/overlay-*.js` | Panel system (`.hg-term`, panel kinds, typed text, toolbar); motion, contrast and text-size flags |
| `assets/brand-*.js` | Text-seeded ASCII animation (the wish illustration). Closest existing code to word-driven shapes |
| `assets/idcard-*.js`, `assets/idcard-*.css` | ID-card character creator |
| `assets/characters/manifest.json`, `assets/characters/heads/` | 48 head models to seed blob silhouettes |
| `index.html` | Entry point and base CSS variables |
| `/AGENTS.md` (repo root) | Repo rules for agents. Follow them if you edit this repo |

### C. Runtime boundary (HIVE) — read-only

- `hive/updates/HIVE_Pantheon_Integration_2026-12-06.md` — names `status_from_root` as the query-only entry point, states that production UI wiring is not complete, and keeps the selection pipeline as the sole promotion authority.
- `hive/CURRENT_STATUS.json`, `hive/README.md` — current runtime status.
- Live: `https://mominc.online/hive/` · agent index `https://mominc.online/hive/llms.txt` · coder directions rev 0.4 `https://mominc.online/hive/notes/CODER/`

### D. External

- JetBrains Mono (SIL OFL 1.1) — `https://github.com/JetBrains/JetBrainsMono`. The atlas uses Bold v2.304 today.
- three.js — `https://github.com/mrdoob/three.js`. The live page ships r187.
- T3 Code — `https://github.com/pingdotgg/t3code`. Phase 2 hosted app. It runs as a local server with a web client (`npx t3@latest`), so hosting it means running that server and framing its web UI.
- Unicode code charts for the REN-05 block ranges — `https://www.unicode.org/charts/`

### E. Not supplied yet — ask, do not invent

- HexGenieOS source project (unbundled).
- Owner's Pantheon and Forge design. Blocks S7 and S9.
- Six touch-physics modules: jelly, water, paper, cloth, fire, crystal. Blocks S5.
- Build docs titled "HexGenieOS × H3XC0RTEX".
- Tier rules from HIVE. Blocks S6 logic, not S6 layout.

## Baseline constants

Copied from the bundle at `62e247b`. Verify against source once you have it.

```
PALETTE   void #090711 · aubergine #21142F · imperial #573477 · violet #A879DC
          crimson #B83259 · teal #245E64 · cyan #70C9CE · gold #D4AD70 · ivory #DED6C8
FONT      ui-monospace, JetBrains Mono, Cascadia Mono, Consolas, monospace
ATLAS     JetBrains Mono Bold v2.304 · 240x396 px · cell 24x36 px · 10 columns
          1 px gutter · literal glyphs ASCII 32-126
RAMP      " " "."  |  "." ":"  |  "-" "="  |  "+" "*"  |  "#" "%" "@"      (5 levels, 11 glyphs)
EDGES     -  |  /  \
GRID      cell aspect 1.5 · max 360 columns · max 36,000 cells
          phone layout under 600 px short side
          density 190, boost 1.9 (?density=0.5..3) · stability 0.3 · dither 2
MOTION    hash  normal  flow  wind  ripple  pulse  glitch
MOODS     corporateCity   void > aubergine > imperial > crimson > ivory
          neighborhood    aubergine > imperial > violet > gold > ivory
          space           void > imperial > violet > cyan > ivory
LOOKS     night · dawn · day
AMBIENT   code  {}()[]<>=+-*/;:$&#01      stars  ...:*+
FLAGS     data-hg-motion=reduce · data-hg-contrast=high · text-size control

MATERIALS   level 1   level 2   level 3   level 4   motion
metal       -'        =|        /\        #=|       normal
stone       :'        :;        :%        #%&       hash
glass       '`        "/ "      /|        #/|       normal
road        -_        =-        =~        =#=       flow
skin        .`        :;        ;o        oO0       hash
fabric      .,        +.        x+        X#X       hash
vegetation  ',        ,v        /\        vVY       wind
water       -~        ~=        ==        =~#       ripple
energy      .'        +-        *+        @#*       pulse
corruption  .`        !?        ?%        #%&       glitch
wet         ':        ;!        |l        1I|       hash
```

Each material's full ramp is space, dot, then its four levels joined: 11 glyphs, same length as the base ramp. Glass level 2 is a slash followed by a space.

## Build phases

| Phase | Sections | Gate (acceptance checks in spec §6) | Blocked by |
|-------|----------|-------------------------------------|------------|
| 1 | S1 Word Engine, S2 Genie Core, S3 Launch Menus | 1, 2, 3, 11, 12 | — |
| 2 | S4 Work Surface, S5 Materials | 4, 5 | Physics modules |
| 3 | S6 Tiers, S7 Pantheon Map | 6, 7 | Pantheon design, tier rules |
| 4 | S8 First Run, Hibernation, Return | 8 | — |
| 5 | S9 Forge, S10 Game Pass | 9, 10 | Forge design |

Build only `PHASE`. Stop at its gate.

## Phase 1 tasks — in this order, greatest return first

1. **Port the baseline.** Stand up the workspace. Move palette, atlas spec, ramp, edges, grid limits, moods and the material table into typed constants. Grid size must come from the same rule as today: cell aspect 1.5, at most 360 columns, at most 36,000 cells (REN-04, G-10).
2. **Cell buffer.** One buffer, four layers, the cell record from REN-08, and a seedable clock (REN-11, REN-14).
3. **Word-driven input.** Lay text into cells. Break a sentence into free cells. Reassemble them into a target field. Return every cell to its `sourceWord` slot (REN-02, REN-09, REN-10). This is acceptance check 1.
4. **Blob.** A field-based body drawn with the ramp inside and edge glyphs on the outline, with idle breathing (BLOB-01, BLOB-14).
5. **Shape files and morph.** Loader for the shape contract in spec §5. Glyph-flight morph in ≤ 600 ms with one shape queued. Seed silhouettes from the head models (BLOB-08, BLOB-09, BLOB-10).
6. **Twelve shapes.** The table in spec S2, each as a data file.
7. **Events.** An event bus using the event contract. Shapes fire from events, never from direct calls. Ship a mock event source and a recorded event script for tests, because HIVE wiring is not ready (BLOB-03, BLOB-04, BLOB-11, BLOB-12).
8. **States and voice.** The state machine, loudness or token-rate reactivity, and interrupt in ≤ 150 ms (BLOB-06, BLOB-07, BLOB-13).
9. **Launch menus.** Budding lobes, labels built from blob glyphs, expand to panel, reabsorb, type-to-filter, full keyboard reach (MENU-01 to MENU-08, MENU-12). Screens: Settings with motion, contrast and text size wired for real; Clock showing real time; Messaging and Phone as on-device screens that say plainly they are not connected yet (MENU-09 to MENU-11).
10. **Wider glyph set.** Extend the atlas past ASCII 126 with measured coverage. Drop glyphs the font lacks. Three ramps. Double-width cells (REN-05, REN-06, REN-07, REN-12).
11. **Fallback and budget.** ANSI terminal fallback, the 36,000-cell cap, frame-rate targets, and reduce-motion and high-contrast on every screen (REN-13, REN-15, checks 11 and 12).

## Rules

- `[D]` items are fixed. `[E]` items are reused. `[P]` items may change, and every change goes in your report with the reason.
- Glyphs only. No bitmap UI, icons, vector shapes or CSS-drawn chrome (G-01).
- No invented numbers on screen. Mock data is labelled as mock and never ships as real (G-12).
- Local-first. No runtime network calls, no CDN fonts or scripts (G-03).
- Content text stays real text: selectable, copyable, readable by a screen reader (G-13).
- Do not hand-edit the minified bundle. Do not change the live page at `HexGenieOS/`. The new interface gets its own entry.
- Do not write to HIVE learning, selection or checkpoint state.
- Do not design the Pantheon or the Forge. Placeholders only, marked as placeholders.
- Tests ship with the code: snapshot tests on the cell buffer, and one test per acceptance check in the gate.

## Lanes

- **builder** — writes the code and tests for the phase.
- **reviewer** — a different model from the builder. Reads the diff against the spec and lists every requirement in the phase as met, partly met or not met, with file and line. Changes no code.
- **tester** — runs the gate's acceptance checks from a clean checkout and records the raw results. Changes no source.

## Report at the end of the phase

1. Requirements done, by ID.
2. Tests run and their real results, failures included.
3. `[P]` items changed, with reasons.
4. Anything stubbed, mocked or left as a placeholder.
5. Open questions and missing inputs.
6. Proposed next step.

## Stop and ask when

- A `[D]` item conflicts with another, or cannot be met.
- You need something from Sources E.
- A change would touch the live page, HIVE state, or anything outside `WORKSPACE`.
- A dependency would add a network call at runtime.
