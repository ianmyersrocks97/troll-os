# Genie Core events and shape files (S2)

`genie-core.mjs` is pure data logic: no DOM, no network. `main.mjs` wires it to the engine.

## Shape files (BLOB-08, spec §5)

Every shape, built in or loaded, passes `readShapeFile`. Required keys: `id`, `family`, `source`, `ramp`, `motion`. Optional keys: `material` (default `inherit`), `hold` (default `until-next`), `on` (a new trigger word), `head`.

- `source: field` names one of the built-in fields in `fields.mjs` (`FIELDS`).
- `source: points` gives up to 2048 `[x, y]` points in −1…1.
- `source: frames` gives 1–12 frames of up to 48 rows of the characters ` .:-=+*#%@`, plus `fps` (1–12).

A loaded shape cannot reuse a built-in id or trigger, or an event type. In the page, Forge → **Load shape folder** reads every `.json` in a chosen folder. It checks each file, keeps the accepted ones in this browser (`hexgenie.v1.shapes`) and reports what it refused. There is no rebuild. A shape with `on: celebrate` fires on the event `{type: "celebrate"}`.

## Events (spec §5) and states (BLOB-06)

An event is `{type, value, label, position, confidence}`. Other keys are dropped and labels are stripped of control characters. Progress and steps need a real value from 0 to 1. Split needs 2 to 12 active positions. Speaking takes an optional token rate (0–200), which stands in for loudness in text-only mode.

There are two sources: `mock` (recordings) and `device` (typed illustration commands). HIVE is not wired (ruling R5), so the bus refuses any other source. The ten states follow `nextState`:

- A sleeping Genie accepts only waking, error or sleeping.
- Waking is only possible from sleeping.
- Confidence below 0.5 [P] reads as `unsure`, and the engine frays the shape's edges (BLOB-12).

Mock events wait behind a running morph. At most one waits, and the newest replaces it (BLOB-10). Direct input never waits.

Split is allowed only at the Pantheon tier (BLOB-15). At Butler and Genie the bus refuses it with "One body at this tier."

## Recordings (mock coordinator)

`recordings/*.json` must say `"mock": true` and are bundled at build time. Guide → **Mock coordinator** plays one. Every line it produces starts "Mock coordinator ·", and a mock percentage reads "42% · mock" (G-12). Nothing in a recording is a real result.

## Seeded clock (REN-14)

`HexGenieOS.html?clock=<ms>` fixes animation time. With a fixed clock the engine skips physics steps, frame-to-frame hysteresis and the slow-frame stride, so the cell buffer is a function of time and layout. Morphs still settle on real time.

Exception: glyphs from the runtime-measured font page (REN-06) are ordered by ink measured in this browser, and that order varies between loads in software Chrome. The snapshot (`snapshots/watch-breathe-1234.txt`) therefore records which cells hold a measured glyph, not which glyph each one holds.

## Tests

Run `node --test genie-core.test.mjs`, which is pure. After `node build.mjs`, run `node --test genie-core.browser.test.mjs`.

## Gate 2 fixes (review `phase1-gate1-antigravity.md`)

- **The ring (26 Dec).** The menu is now the ring in `genie/`; B-1 below describes the four-label shape, which only a recording still shows.
- **B-1 menu labels.** Each label sits in a cleared band: one empty cell on every side, a clear row above and below, then room for focus. Labels are drawn larger when a cell is under 12 CSS px tall [P] (2× at 1180 and 390 px wide in software Chrome) and tinted at the drawn size. Their colour is not a lobe tone: yellow `#ffff00` in high contrast, otherwise the candidate farthest from the theme's bright tones. Focus and hover are glyph brackets `[ ]` drawn by the blob; `#buds` buttons draw no outline or fill (G-01). `genieStats.labels` gives each label's cell box.
- **SF-1** `nextState` reads own properties only, the engine's shape table has no prototype, and a shape file may not use an `Object.prototype` name such as `constructor` as its trigger.
- **SF-2** typed commands use an own-property lookup, so `constructor` reaches the word engine. `pageTitle` does the same.
- **SF-3** `engine.signal(type, data, {queue, onStart})` runs `onStart` when the shape actually starts. Captions, state and meter change then; a queued event that is replaced never shows its text.
- **SF-4** `bus.reset()` returns to idle. Stopping a recording resets the bus; a typed illustration command wakes a bus left asleep when no recording plays, and a refused command now says why.
- **SF-5** the extended ramp is ordered by each glyph's outline area in the hash-pinned TTF (`font-ink.mjs`, computed in `build.mjs`), not by coverage measured in the browser. The REN-14 snapshot compares the whole buffer, extended glyphs included.
- **SF-6** BLOB-12 is checked by its visible effect: at a fixed clock the low-confidence ring has fewer cells than the high-confidence ring.
- **N-1** [P] the listening morph is 85 ms (was 115 ms), for headroom under the 150 ms interrupt budget. Measured 117 ms tap to settled frame in software Chrome (three runs, 116.7 to 118.1 ms).

### Requirements the review did not confirm

| ID | Status now | Why |
|---|---|---|
| REN-14 | met in software Chrome | Unmasked snapshot `snapshots/watch-breathe-1234.txt`; the same clock gives the same buffer on two loads. Not checked on a phone. |
| BLOB-06 | partly met | SF-1 and SF-4 are fixed, but direct UI actions (home, navigate, tapping the blob) still call the engine without moving `bus.state`; only a stopped recording and typed commands bring it back to idle. |
| BLOB-10 | met | Morphs 85 / 305 / 460 ms; one waiting slot; captions follow the shape that is drawn (SF-3 test). |
| MENU-04 | partly met | Hold, F2 and typed `menu` open the Genie's ring (`genie/`), the same one as in the World Tree and the Arena; it replaced the four labels in the blob. Saying "menu" is not built. |

Not changed: REN-04's `motionPick` still has no browser test that fails if it is reverted (review SF-6, second half).
