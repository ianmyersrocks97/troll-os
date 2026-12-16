# HexGenieOS ASCII engine build spec: one interface, three levels

Build handoff • 15 December 2026 • Design only. Nothing was built, run or measured.

Combines three inputs: the engine improvements file, the Pantheon and Forge design, and the level idea (Butler, then Genie, then Pantheon, on one unchanging interface). Work orders in section 6 are sized for small-context agents. Each names the contracts it needs so an agent loads only those.

Status tags: **[read]** = read in your shipped engine bundle. **[proposal]** = my design choice, yours to change. **[memory]** = from my own knowledge, confirm before use.

Companion files, referenced by short name:

- **Improvements** = `HexGenieOS_ASCII_Engine_Improvements_and_Letters_as_Material.md`
- **Audit** = `HexGenieOS_Plan_Audit_and_Open_Source_Additions.md`
- **Forge** = `HexGenieOS_Pantheon_and_Hephaestus_Forge.md`

## 0. Reading I took

1. **Levels.** Butler, Genie and Pantheon are levels of one installation. Layout, controls, the six radial directions, the zoom depths and the pause labels are identical at every level. Only the cast and the verified capabilities change.
2. **Butler** is one personality and a generalist across all six skill trees. **Genie** is the same single personality with more verified capability and the full shape-shifting body. **Pantheon** lets that body divide into named characters, one per tree.
3. **How a level is earned** is your decision. Section 3 has a proposal.
4. **The engine** is your existing renderer plus new layers. It is not a rewrite.

## 1. The engine in one table

| Layer | State | Job |
|---|---|---|
| R0 Scene and id passes | Exists | 3D scene to colour, depth, material id and normal |
| R1 Body pass | New | The Genie's signed-distance body, written into the same buffers as R0 |
| R2 Cell pass | Exists, extend | One colour per cell, plus six brightness values per cell |
| R3 Glyph pass | Exists, extend | Picks the glyph. Gains 16-bit ids, the shape table, word-fill and interface overrides |
| R4 Interface grid | New | A character grid written on the CPU for panels, tiles, links, bars and text. Enters R3 as overrides |
| R5 Glyph particles | New | Letters in flight between text and figures |
| R6 Composite | Exists, extend | Atlas lookup, glow. Gains the distance-field atlas pages |

Above the renderer, in plain TypeScript with no GPU, so it can be tested headless:

| Module | Job |
|---|---|
| S1 Store | Mirror of the HIVE ledger: snapshot plus ordered events. Replays recordings |
| S2 Director | Turns store state, zoom depth, level and device into a scene description |
| S3 Layout | Fixes every control's cell rectangle before anything animates |
| S4 Widgets | Draw into R4: tile, link, bar, ring, list, thread, diff, stream, sheet, map, radial |
| S5 Recipes and statechart | Event to body form, grid effect and particle move. Owns interruption |
| S6 Control mirror | A real focusable control under every drawn one, and the plain-list mode |
| S7 Profiles | Level profile and device profile |

**Five rules for every work order**

1. One renderer. Everything visible goes through R3 and R6.
2. Level never changes layout or controls. Device never changes level. Render quality changes neither.
3. No model call for frames, the minimap, gestures or replay.
4. Every animated element sits on a fixed control that works with effects off.
5. Every view carries one truth label: planned, illustrative, simulated, live or verified.

## 2. Why the interface grid is the missing piece

Your engine draws a 3D film. An OS is mostly panels and text. Today the only text path is signs on 3D planes. R4 gives the Forge, the map, the character sheets, the code view and the output stream a plain character grid, while still passing through the glyph pass so they share the atlas, glow and stability rules. The glyph pass already has a rule that literal text wins over everything else in a cell [read]. R4 feeds that rule from a texture.

## 3. The level model

### 3.1 What changes on screen

| Element | Butler | Genie | Pantheon |
|---|---|---|---|
| Body | One composed figure, small gesture set, never divides | One fluid body, full form library | Fluid body that buds off awake characters |
| Body is made of | Its own name's letters | The words it is saying or working on | Each character from its own name's letters |
| Skills | One sheet, six branches | One sheet, six branches, more verified | One sheet per awake character, plus the Genie's for the rest |
| Map tiles | Role icon | Role icon | Character glyph on awake roles |
| Voice | One | One | One per awake character, if distinct voices exist |
| Handoffs | Not shown | Not shown | Drawn as letters passing between characters |
| Radial menu, zoom depths, Forge areas, pause labels, stations | Same | Same | Same |

### 3.2 Roles and presenters

Six stable role ids from the Forge file: `craft` (Hephaestus), `image` (Poseidon), `model3d` (Daedalus), `plan` (Athena), `device` (Hermes), `sound` (Apollo). Names are skins. Ids never change.

At Butler and Genie level every role is presented by `self`. At Pantheon level a role is presented by its character once awake, otherwise by `self`.

### 3.3 Earning a level [proposal]

- **Butler:** the start. One provider serves every tree.
- **Genie:** three of six trees reach 50% verified skill coverage, and the Forge has reused one assembly inside a second app.
- **Pantheon:** a character awakens when its tree has its own verified provider and reaches affinity 2. The level reads Pantheon once two characters are awake.
- **Shown level:** the owner may show a lower level than earned, for example to keep one personality. Capability does not shrink.
- **Never earned by** time, repetition or tokens. This matches the Forge file's affinity rule.

### 3.4 Engine consequence

Level is one input to the Director. The renderer has no level branches. The test: switching the shown level must not move any control rectangle.

## 4. Contracts

Agents load only the contracts a work order names.

**C1 Events and snapshot**

```ts
type RoleId = 'craft'|'image'|'model3d'|'plan'|'device'|'sound';
type Truth = 'planned'|'illustrative'|'simulated'|'live'|'verified';
type TaskState = 'queued'|'running'|'blocked'|'paused'|'failed'|'done';
type EventKind =
  'order'|'survey'|'assemble'|'trial'|'encounter'|'repair'|'unlock'|   // the six stations
  'wait'|'download'|'load'|'generate'|'render'|'verify'|'retry'|       // load journeys
  'hold'|'pauseAck'|'resume'|'stop'|'speak'|'listen'|'handoff';
interface Progress { done?: number; total?: number; unit?: string }   // no total = unknown: never show a percentage
interface HiveEvent {
  seq: number; ts: number; run: string; task: string; parent?: string; attempt: number;
  role: RoleId; device?: string; kind: EventKind; state?: TaskState; progress?: Progress;
  checks?: { passed: number; total: number; failed?: string };
  blocker?: string; urgency?: 0|1|2; artifact?: string; actions?: string[];
}
interface Snapshot { seq: number; ts: number; tasks: HiveEvent[]; level: LevelState }  // tasks = latest event per task
```

**C2 Scene description**

```ts
interface Rect { x: number; y: number; w: number; h: number }          // cells
interface Cursor { run?: string; task?: string; attempt?: number; artifact?: string; t?: number }
interface BodyDesc { id: 'self'|RoleId; form: string; params: Record<string, number>; text?: string; anchor: Rect }
interface PanelDesc { id: string; widget: string; rect: Rect; data: unknown; focusable: boolean; label: string }
interface SceneDesc {
  depth: 0|1|2|3|4|5|6; cursor: Cursor; truth: Truth;
  bodies: BodyDesc[]; panels: PanelDesc[]; ageMs?: number;             // ageMs shown when the feed is stale
}
```

**C3 Interface grid**

```ts
interface Cell { id: number; fg: number; bg: number; weight: number; flags: number } // id = glyph id (C7); flags: 1 wide, 2 focus, 4 dim
interface CellBuffer {
  cols: number; rows: number;
  put(x: number, y: number, c: Cell): void;
  text(x: number, y: number, s: string, style: Partial<Cell>): number;  // returns cells used
  clear(r: Rect): void; dirty(): Rect[];
}
```

**C4 Recipe**

```ts
interface Recipe {
  id: string; on: EventKind[]; priority: number; maxMs: number;
  cancel: 'snap'|'reverse'|'finish'; fallback: string;                  // fallback = static pose id
  params: string[]; caption: string;                                    // caption = text equivalent
  body?: { form: string; ease: string };
  grid?: { effect: string; rect: 'body'|'panel'|'screen' }[];
  particles?: { from: 'text'|'body'|'tile'; to: 'text'|'body'|'tile' };
}
```

**C5 Level**

```ts
type Level = 'butler'|'genie'|'pantheon';
interface LevelProfile {
  level: Level;
  body: { maxLobes: number; canMorph: boolean; canSplit: boolean; forms: string[] };
  bodyText: 'name'|'live'|'own-name';
  voice: 'one'|'per-character';
}
interface LevelState { earned: Level; shown: Level; awake: RoleId[] }
// presenter(role, state) = state.shown === 'pantheon' && state.awake.includes(role) ? role : 'self'
```

**C6 Device**

```ts
interface DeviceProfile {
  kind: 'watch'|'phone'|'desktop'|'tv';
  defaultDepth: 0|1; maxDepth: 0|1|2|3|4|5|6;
  input: 'touch'|'pointer'|'dpad';
  showsPrivate: boolean;                                                // code, prompts, file names, private images
  hz: number;
}
```

**C7 Glyph id registry** [proposal]

```ts
// id < 1024: meaning ids, resolved to an atlas slot through a lookup texture. Existing ranges do not move.
const LEGACY = { RAMP: [0, 10], EDGE: [11, 14], LITERAL: [15, 109], CONTOUR: [110, 113], MATERIAL: [114, 234] };
// id >= 1024: direct atlas slot = id - 1024. page = slot >> 10. 1,024 slots per page.
const PAGE = { FONT: 0, MOSAIC: 1, CACHE_A: 2, CACHE_B: 3 };            // 4 pages, about 1.5 MiB each
```

**C8 Existing engine surface** [read]

- Module exports: `createAsciiRenderer`, `createSignMaterial({text, cols, rows, color, background})`, `tag(object, material, band)`, `layoutGrid`, `daylightLook`, `sunDir`, `HG_LAYER` (30), `HG_LEGACY_LAYER` (29).
- Object tags read by walking up parents: `userData.hgMaterial`, `hgBand`, `hgLight`, `hgMatte`. New tags this spec adds: `hgText`, `hgRole`.
- Renderer methods: `setMood` `setTime` `setQuality` `setDaylight` `setFocus` `setSize` `setAccessibility` `setCapture` `stats` `layout` `readCells` `readGlyphIds` `readIds` `readBands` `readRefl` `dispose`.

## 5. Design-to-engine map

| Forge design element | Engine piece | Work order |
|---|---|---|
| Blob flattens into a turntable, wireframe, labelled outline first | Body form recipe. Real model through the scene pass with `tag`. Truth label "planned" until the model loads | 12, 13, 14 |
| Six stations | Route widget. Station event kinds map one to one | 15 |
| Finished app folds into one inventory tile | Tile widget plus a particle move | 9, 27 |
| Inventory, Workbench, Recipe book, Inspector, Finished apps | Interface-grid panels | 9, 10, 11 |
| Sockets light up, blocked connection explains itself | Graph widget, five link states, each a glyph pattern and a text label, never colour alone | 10 |
| Operation card | Card widget. Unknown values print "unknown" | 11 |
| Character sheet: coverage, affinity, cycles, capacity, ceiling | Sheet widget with a three-part bar and next-criterion line | 19 |
| Roguelite map as build history | Map widget, stable tile positions, failed routes kept | 16 |
| Boss gate, "2 of 3 checks passed" | Gate widget from `checks`. Victory needs fresh events | 7, 16 |
| Zoom depths 0 to 6 with one cursor | Director depth and `Cursor` | 8, 17, 30 |
| Every load becomes a journey | Six journey recipes with honest-progress rules | 14 |
| Hold the blob for one second | Statechart and ring widget, six or eight fixed directions | 22 |
| Five pause labels | Five separate states. "Paused" only after `pauseAck` | 33 |
| Capacity bars and time series | Three-part bar (used, available, unknown) and a sparkline from block glyphs | 32 |
| Same minimap everywhere | Device profile plus snapshot feed. Glance views omit private fields | 31 |
| Replay with zero writes and zero model calls | `Store.replay` and a pure Director | 4, 8 |

## 6. Work orders

Ordered by return. "After" lists dependencies, so separate agents can work in parallel lanes. Lane tags: **G** GPU and shader, **T** plain TypeScript, **W** widgets, **Q** tests.

### Phase 1. Unblock ids and atlas

**WO-01 [G] Glyph id to 16 bits.** Needs C7, C8. Add a second colour attachment to the glyph pass: id low, id high, weight, flags. Move history reads, the composite pass, `readGlyphIds` and the reference picker to it. Replace the constant lookup array with a lookup texture. Pass: existing captures are unchanged. Detail: Improvements 2.1.

**WO-02 [G] Atlas pages.** After 01. Needs C7. Build distance-field pages of 1,024 slots (32 × 48 px cells). Page 0 keeps today's 110 glyphs first, then fills in this priority until full: box drawing, block elements, arrows, then JetBrains Mono Bold's Latin, Greek and Cyrillic. Page 1 is generated: 64 sextants, 256 octants, 256 braille. Composite thresholds the distance value, shifted by the weight byte. Pass: old look matches at weight zero. 4× glyphs are sharp on a 4K screen.

**WO-03 [Q] Id registry check.** After 01. Needs C7. One file lists every id range. A build step fails on overlap or overflow. Pass: adding a twelfth material passes, a deliberate overlap fails.

### Phase 2. The OS surface

First demonstrable milestone: one real run, readable on the minimap and in the work-order thread, replayable with no model calls.

**WO-04 [T] Store.** Needs C1. Hold the last snapshot and apply events in `seq` order. Drop duplicates. On a gap, request a snapshot. Expose age since the last event. `replay(file)` feeds recorded events on a clock and performs no writes. Include an adapter from the real HIVE ledger format to C1. Pass: a recorded run replays to identical state twice. A dropped event triggers one snapshot request.

**WO-05 [G] Interface grid into the glyph pass.** After 01. Needs C3, C7. Upload `CellBuffer` dirty rectangles to a grid-sized texture. In the glyph pass, a non-empty interface cell overrides the scene cell, using the rule the literal channel already has. Background colour comes from the cell. Pass: a test card of text and boxes renders over a live scene with glow intact.

**WO-06 [T] Layout and control mirror.** Needs C2, C3, C6. Compute every `PanelDesc.rect` from grid size and device profile before any animation. Create one real focusable control per focusable panel, with name, value and state. Add a plain-list mode with the same controls. Pass: every command is reachable by keyboard with effects off. Rectangles do not change while a recipe plays.

**WO-07 [W] Widgets I.** After 05. Needs C1, C3. Panel, label, tile, list, three-part bar, ring for known progress, traveller for unknown duration, gate showing `checks`. Rule: a ring is drawn only when `total` exists. Pass: each widget has a text snapshot at three sizes.

**WO-08 [T] Director v1.** After 04, 06. Needs C1, C2, C5, C6. A pure function from store state, depth, level and device to `SceneDesc`. Depth 0 is the minimap. Depth 3 is the work-order thread. Sets the truth label and keeps one cursor across depths. Pass: same inputs give the same output. A failed check appears at both depths.

### Phase 3. The Forge views

**WO-09 [W] Tiles and inventory.** After 07. Inventory list with state filters (ready here, ready elsewhere, one part missing, needs permission, untested, incompatible). Tile shows provider and state. Pass: filters change the list without moving other panels.

**WO-10 [W] Graph widget.** After 02, 07. Tiles with typed sockets joined by box-drawing links. Five link states, each a distinct glyph pattern plus a label. Collapse a group into one tile and expand it again. Selecting an output walks backward to possible routes. Pass: a blocked link shows the exact mismatch text. Collapse then expand restores the same cells.

**WO-11 [W] Inspector and recipe book.** After 07. Card widget from the operation fields in the Forge file. Unknown measurements print "unknown". Recipe list ranked by the four criteria in the Forge file. Pass: a card renders from the sample YAML.

### Phase 4. The body

Phase 4 can start in parallel with phase 2. WO-12 is a one-day job.

**WO-12 [G] Body prototype.** Needs C8. Add three.js `MarchingCubes` with one large and three small centres, tagged with a `genie` material. Pass: it shades with edges, bands and glow like scene objects.

**WO-13 [G] Signed-distance body pass.** After 12. Replace the prototype with a raymarch limited to the body's bounding rectangle, writing the same outputs as the scene pass. Smooth union for split and merge. Pass: captures match the reference picker. Record the pass's GPU time with `stats()`. Proposed target: under 1 ms at the live grid size. Detail: Audit 1.2 and WO-4.

**WO-14 [T] Recipe runner and journeys.** After 08. Needs C1, C4. Run recipes by priority. Interrupt from the visible state. Enforce `maxMs`. Fall back to the static pose when effects are off. Ship six journey recipes: wait, download, load, generate, render, verify. Pass: replaying a task shows the same captions in the same order. No queue of unskippable animations forms.

**WO-15 [W] Station route.** After 07, 14. Six stations on one route. Selecting a station opens its parts. Zoomed out, the route plays as a short journey. Pass: an `encounter` event stops the route at that station with the reason shown.

### Phase 5. Map and zoom

**WO-16 [W] Map widget.** After 07. Tile positions are derived from region ids, so a familiar tool never moves. Routes follow the dependency graph. A failed attempt keeps its route. Gates show check counts. Pass: two runs of one project draw the same tile positions.

**WO-17 [T] Campaign and scene depths.** After 08, 16. Depth 1 shows sections, milestones, branches and learning-cycle counts. Depth 2 switches between the real object preview and an illustrated template, with the truth label. Pass: leaving and returning to a depth restores the same cursor.

### Phase 6. Levels, cast and the radial menu

**WO-18 [T] Level profile and presenters.** After 08. Needs C5. Three `LevelProfile` values. `presenter(role, state)` as in C5. The Director uses it to choose bodies and sheet owners. Pass: switching the shown level changes no control rectangle.

**WO-19 [W] Character sheet.** After 07, 18. Coverage bar with verified, installed and unavailable parts. Affinity 1 to 5 with the next criterion in words. Cycle counts split into attempted, rejected, retained, rolled back. Capacity and tested ceiling with date and hardware. Pass: the sample "affinity 1, 12 of 24 skills" sheet renders.

**WO-20 [G] Body limits per level.** After 13, 18. Clamp the body's parameters from `LevelProfile.body`. Butler uses a composed form set and never divides. Pass: the Butler body stays one connected shape under every recipe.

**WO-21 [G] Awaken and handoff.** After 20. On Pantheon level, an awake role's body separates by smooth union and settles beside its work. A `handoff` event draws a transfer between two bodies. Pass: with zero awake characters the screen equals Genie level.

**WO-22 [T] Radial menu.** After 06, 14. One-second hold with a filling ring. Six fixed directions clockwise from the top: Map, Forge, Skills, Resources, Work orders, Controls. The eight preset adds Inventory and Replay. Drag highlights, release selects, centre cancels. A drag of the body must not start the hold. Also a menu button, a shortcut and D-pad mode. Pass: 100 hold-and-cancel cycles leave one focused control.

### Phase 7. Letters as material

Detail for each is in Improvements section 2 and its work orders.

**WO-23 [G] Six values and shape table.** After 02. Improvements WO-B and WO-C.

**WO-24 [G] Word-fill and word edges.** After 23. `hgText` tag, string table, `read` orientation mode, edges matched to the word's letters. Level use: Butler body text is its name, Genie is the live sentence, Pantheon characters use their own names.

**WO-25 [T] Glyph pool and assignment.** After 05. The particle pool and sort-and-pair matching, as plain TypeScript with tests.

**WO-26 [G] Particle draw.** After 25. Instanced draw at sub-cell positions. Landing writes into the interface grid.

**WO-27 [T] Letter moves in recipes.** After 14, 26. Tile folding into inventory, handoff transfer, sentence to figure and back. Reduced motion cross-fades. Pass: every letter that leaves a sentence returns.

**WO-28 [G] Tweening and ambient text.** After 23. Improvements WO-J and WO-K.

**WO-29 [T] Speech.** After 14. Loudness envelope plus phoneme shapes as a bounded displacement. Spoken words become letters that settle in the transcript. Pass: speech stops within one frame of an interruption.

### Phase 8. Deep zoom, devices, resources, pause

**WO-30 [W] Depths 4 to 6.** After 08. Needs the glyph cache from Improvements WO-F for code. Execution timeline. Code view that separates proposed from written. Output stream that labels tokens as tokens and chunks as chunks. Pass: private details are absent when `showsPrivate` is false.

**WO-31 [T] Device views.** After 08. Needs C6. Watch: icon, active count, blocker count, age. Phone: condensed route and a bottom sheet. TV: large tiles, directional focus. Pass: a stale feed shows its age on every device.

**WO-32 [W] Resource view.** After 07. Three-part capacity bars and block-glyph time series. Selecting a segment shows owner, measured cost and reversible options. Pass: an unknown portion is drawn as unknown, never as free.

**WO-33 [T] Pause states.** After 14. Five states: freeze view, hold new tasks, pause after this step, tactical pause, stop. "Paused" appears only after `pauseAck`. A mixed result lists what continues. Pass: an operation without acknowledgement never shows as paused.

### Phase 9. Proof

**WO-34 [Q] Golden frames and layout snapshots.** Text captures per recipe, per widget and per level. Pass: a one-glyph change fails the run.

**WO-35 [Q] Budget run.** 30 active frames per second, p95 visual CPU under 3 ms, input under 100 ms, added RAM and VRAM each under 32 MiB, measured at the live grid size with inference and OBS running. Note: four atlas pages are about 6 MiB of that VRAM.

**WO-36 [Q] Effects-off pass.** With reduced motion, static mode and the plain list, every command still works. Pass: the Forge product test can be completed without one animation.

## 7. Crosswalk to the Forge file's implementation order

| Forge order | Engine work orders needed |
|---|---|
| 1 Inspect registry, StarNet, ASCII source, ledger | 03, 04 (adapter) |
| 2 Forge with one Poseidon recipe | 01, 02, 05 to 11 |
| 3 One real run across map, adventure, thread, diff, output | 04, 08, 14 to 17, 30 |
| 4 Radial controls and paired snapshots | 22, 31 |
| 5 Character sheets and focused 3D profile | 18, 19, 32 |
| 6 Backend-specific pause and optional scenes | 33, and 17 for scenes |
| Assumed by the Forge file: the Genie surface itself | 12, 13, 20, 21 |

Letters as material (23 to 29) is not on the Forge file's critical path. It is the identity layer. Schedule it beside orders 3 to 5.

## 8. Decisions for you

1. **The level-earning rule** in 3.3.
2. **The Butler's body:** a contained version of the same blob, or a distinct figure. This spec assumes the same body with limits.
3. **Strict ASCII or mosaics allowed.** Box drawing and block glyphs make links and bars far cleaner. If strict ASCII is required, WO-10 and WO-32 use `+ - |` and `# = .` instead.
4. **Token caps.** The Forge file caps a call at 4,000 input tokens. The glyph pass alone is about 18,500 characters, roughly 5,000 tokens [read]. WO-01, 05, 23 and 24 each need that pass. Allow an override for lane G, or split the pass into files first.
5. **Roles outside the six trees.** Earlier theming named Zeus, Kronos and Hades. They have no tree in the Forge file. Add role ids before WO-18 if they should appear.

## 9. Not verified

- The TypeScript source, the HIVE ledger format, StarNet and the six tactile modules. Contracts C1 to C7 are proposals to adapt.
- Nothing here was run. Sizes are arithmetic. Performance figures are targets.
- three.js multiple render targets on one pass [memory].

## Sources

- Your engine: `MomInc-MBS/mominc-mbs.github.io`, `HexGenieOS/assets` (unchanged since 12 December)
- Forge, Improvements and Audit files named at the top
