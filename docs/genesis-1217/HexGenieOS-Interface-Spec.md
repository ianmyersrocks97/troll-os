# HexGenieOS — Interface Spec v0.1

- **Date:** 2026-12-16 · **Status:** draft for sign-off · **Audience:** coding agents
- **Scope:** the on-screen interface only. HIVE runtime work and the website/demo build path stay in their own files; this spec only names the hooks between them.
- **Baseline read from:** `MomInc-MBS/mominc-mbs.github.io` → `HexGenieOS/` (built bundle, commit `62e247b`, 2026-12-12).

## 0. Reading guide

Every requirement carries one tag:

- `[D]` — owner decision (design calls made Dec 7–16). Do not change without sign-off.
- `[E]` — exists today in the live HexGenieOS page bundle. Reuse it.
- `[P]` — proposed here to fill a gap. Change freely.
- `[E→P]` — proposed, built directly on something that exists.

Sections are in build order, greatest return first. Board numbers in §8 match section numbers (S1 → Board 01).

---

## 1. Build order (greatest return first)

| # | Section | Why it returns most | Cost note |
|---|---------|--------------------|-----------|
| S1 | Word Engine (renderer) | Everything else draws through it | Live renderer is a head start |
| S2 | Genie Core (blob) | It is the product's face; demo-able alone | 12 shapes is enough to start |
| S3 | Launch Menus | Turns a demo into an OS | 4 menus only |
| S4 | Work Surface | Makes it usable all day; hosts T3 Code | Mostly layout + app frames |
| S5 | Materials & Touch | Big feel gain | Physics code already written |
| S6 | Tiers | RPG progression | Config only; interface unchanged |
| S7 | Pantheon Map | Themes, places, positions | Data-driven; blocks S8 |
| S8 | First Run, Hibernation, Return | First week for a normal user | Needs S7 |
| S9 | Forge | Deep customisation | Needs S2, S5, S7 |
| S10 | Game Pass | Long-term loop | Needs packs to exist |

**80/20 cut:** S1–S3 with 12 shapes and the four launch menus is the smallest build that proves the OS. Everything after adds depth to something that already works.

---

## 2. Baseline — what the live page already gives you `[E]`

**Palette**

| Token | Hex | Token | Hex |
|-------|-----|-------|-----|
| `--hg-void` | `#090711` | `--hg-teal` | `#245E64` |
| `--hg-aubergine` | `#21142F` | `--hg-cyan` | `#70C9CE` |
| `--hg-imperial` | `#573477` | `--hg-gold` | `#D4AD70` |
| `--hg-violet` | `#A879DC` | `--hg-ivory` | `#DED6C8` |
| `--hg-crimson` | `#B83259` | `--hg-scrim` | void at 92% |

**Renderer facts**

- Font stack `ui-monospace, JetBrains Mono, Cascadia Mono, Consolas, monospace`; glyph atlas from JetBrains Mono Bold v2.304, 24×36 px cells.
- Density ramp `' ' . . : - = + * # % @` in five levels; edge glyphs `- | / \` picked by edge direction.
- Literal glyphs: ASCII 32–126 only, each with measured ink coverage. Text is normalised to ASCII; anything else becomes `?`.
- Grid limits: cell aspect 1.5, max 360 columns, max 36,000 cells, phone layout under 600 px short side, `?density=` 0.5–3 (default 1.9).
- Glyph stability (hysteresis 0.3) plus per-cell dither, so glyphs do not flicker.
- Scene renderer is three.js r187 on WebGL2, with the glyph pass on top.
- Glyph motion modes: `hash, normal, flow, wind, ripple, pulse, glitch`.
- Material table with 11 entries: metal, stone, glass, road, skin, fabric, vegetation, water, energy, corruption, wet. Each entry has its own four glyph levels and one motion mode (water = `-~ ~= == =~#` with ripple; energy = `.' +- *+ @#*` with pulse).
- Moods (blendable colour ramps): `corporateCity` (crimson), `neighborhood` (gold), `space` (cyan). Look cycle: night / dawn / day.
- Ambient layers: code characters `{}()[]<>=+-*/;:$&#01` and a star field.
- Sign text: literal words laid into a cell grid inside the scene.

**Overlay facts**

- Panel kinds: caption, dialogue, label, manifesto, paywall, sign, status, terminal.
- `.hg-term` panels take one accent colour; typed-text effect with cursor and speaker label.
- Accessibility flags: `data-hg-motion=reduce`, `data-hg-contrast=high`, text-size control.
- ID-card character creator with 48 head models (blob, genie, orb, wisp, shard, anvil and others).

**Gaps between baseline and target**

1. The renderer is scene-driven (3D scene → glyphs). The OS also needs word-driven rendering (text → shapes).
2. The glyph set stops at ASCII 126.
3. The repo holds only the built bundle. Agents need the source project.

---

## 3. Global rules

- **G-01 `[D]`** The whole screen is text glyphs. No bitmap UI, icons or vector shapes.
- **G-02 `[D]`** One interface at every tier and on every device. Tier and device change capability and layout, never the look or the personality.
- **G-03 `[D]`** Local-first. The interface runs with no network; personality, memory and learning live on the device.
- **G-04 `[D]`** Anything shown can be edited directly (tap, type, drag). Conversation is never the only way to change something.
- **G-05 `[D]`** Theme-neutral core. Places, positions and labels are defined by characteristics; themes are skins on top.
- **G-06 `[D]`** Written for non-technical users. Plain language in all default copy.
- **G-07 `[D]`** It should feel like a sci-fi machine with a personality, not a chat window.
- **G-08 `[D]`** Visual depth matches the current HexGenieOS page.
- **G-09 `[D]`** Incorporation-first. Existing programs are hosted, not rebuilt.
- **G-10 `[E]`** Keep the palette, font stack, moods and accessibility flags from §2 as the defaults.
- **G-11 `[P]`** Glyph flight is the default transition. No fades or slides between unrelated layouts.
- **G-12 `[P]`** Never fake progress, confidence or learning. Every number on screen comes from a real value.
- **G-13 `[P]`** Content text stays real text: selectable, copyable, readable by a screen reader.

---

## 4. Section specs

### S1 · Word Engine — Board 01

Turns text into the material everything is made of.

- **REN-01 `[D]`** Use as many characters as possible, letters included, not only density symbols.
- **REN-02 `[D]`** Words are material: any text on screen can break into its characters and reassemble into shapes, characters or menus.
- **REN-03 `[D]`** As dynamic as possible: every cell can animate.
- **REN-04 `[E]`** Keep the existing ramp, edge glyphs, stability, dither, motion modes and moods.
- **REN-05 `[P]`** Extend the atlas past ASCII 126: box drawing, block elements, geometric shapes, Braille, arrows, maths operators, Latin extended, Greek, Cyrillic. Measure ink coverage per glyph the same way as today.
- **REN-06 `[P]`** At load, drop any codepoint the shipped font lacks. Measure, do not assume.
- **REN-07 `[P]`** Three ramps selectable per surface: symbols-only, letters-only, mixed.
- **REN-08 `[P]`** Cell record: `{glyph, fg, bg, layer, owner, sourceWord, velocity}`. `sourceWord` lets a cell fly back to the word it came from.
- **REN-09 `[P]`** Word-preserving fill: when a shape is built from a sentence, its words stay readable at rest wherever density allows.
- **REN-10 `[P]`** Two inputs feed one cell buffer: scene-driven (existing 3D → glyph path) and word-driven (text and shape fields → glyph).
- **REN-11 `[P]`** Layers: background field, blob, panels, overlay. Each layer has its own update rate.
- **REN-12 `[P]`** Full-width glyphs (CJK) take two cells and are tracked as one owner.
- **REN-13 `[P]`** Plain-terminal fallback (ANSI, no GPU) for Docker, SSH and low-power devices.
- **REN-14 `[P]`** Seedable animation so the cell buffer can be snapshot-tested.
- **REN-15 `[E→P]`** Budget stays at ≤ 36,000 cells. Target 60 fps desktop, 30 fps phone; idle drops to 15 fps after 30 s untouched.

**Done when:** a typed sentence breaks apart, forms a shape, and returns to the same sentence with every character back in place.

### S2 · Genie Core (the blob) — Board 02

The OS's face. One body, many shapes.

- **BLOB-01 `[D]`** An amorphous blob at screen centre that changes shape as it talks.
- **BLOB-02 `[D]`** More personality, more shapes and a stronger "super intelligence" feel than a voice-assistant orb.
- **BLOB-03 `[D]`** A large library of shapes fired automatically by triggers.
- **BLOB-04 `[D]`** Trigger families at launch: expressing itself, explaining, showing progress and direction, previewing gameplay, previewing what code should do.
- **BLOB-05 `[D]`** Personality is distinct and consistent across sessions and devices.
- **BLOB-06 `[P]`** States: `idle, listening, thinking, speaking, acting, showing, unsure, error, sleeping, waking`.
- **BLOB-07 `[P]`** Speech-reactive: loudness drives surface ripple, pacing drives silhouette. In text-only mode, token rate stands in for loudness.
- **BLOB-08 `[P]`** Shapes are data files (field or point set + ramp + motion mode), so packs can add shapes with no code.
- **BLOB-09 `[P]`** Seed silhouettes from the 48 existing head models rather than drawing from zero.
- **BLOB-10 `[P]`** Any shape morphs to any other by glyph flight in ≤ 600 ms. At most one shape queued.
- **BLOB-11 `[P]`** Progress shapes show a real percentage or step count (G-12).
- **BLOB-12 `[P]`** `unsure` is visible: edges fray when confidence is low.
- **BLOB-13 `[P]`** Interrupt by tap, click or voice; back to `listening` in ≤ 150 ms.
- **BLOB-14 `[P]`** Idle is never static: slow breathing and drift.
- **BLOB-15 `[P]`** At Pantheon tier the blob can split into lobes, one per active position, and merge back. At Butler tier it never splits.

**First 12 shapes `[P]`**

| Family | Fires when | Shapes |
|--------|-----------|--------|
| express | tone of the reply, or idle | breathe, perk, shrug, laugh-ripple |
| explain | reply has steps, a comparison or a sequence | node-graph, split-compare, timeline |
| progress | a task reports percent or step n of m | ring, path |
| direction | there is a next action or a place to go | compass |
| preview.code | code will produce a screen or output | mini-window |
| preview.game | a game is being described or built | mini-playfield |

**Done when:** all 12 shapes fire from real events with no manual call, and a new shape file dropped in a folder appears without a rebuild.

### S3 · Launch Menus — Board 03

No launcher, dock or home grid. Menus grow out of the blob.

- **MENU-01 `[D]`** Launch menus form out of the blob itself.
- **MENU-02 `[D]`** Launch set: Settings, Messaging, Phone (phones), Clock (watches).
- **MENU-03 `[D]`** Each menu is one place in the world map (S7).
- **MENU-04 `[P]`** Summon: hold the blob, or say or type "menu". The blob buds one lobe per item; labels are built from the blob's own characters.
- **MENU-05 `[P]`** Choosing a lobe: it expands into the panel; the rest of the blob shrinks to a corner and stays alive as the way home.
- **MENU-06 `[P]`** Dismiss: the panel is reabsorbed (reverse of MENU-05).
- **MENU-07 `[P]`** Seven lobes maximum per ring; more items go to a second ring.
- **MENU-08 `[P]`** Type-to-filter: typed letters fly into the blob and the matching lobe grows.
- **MENU-09 `[P]`** Settings values are edited in place (G-04). Motion, contrast and text size from §2 are the first three entries.
- **MENU-10 `[P]`** Clock: the blob forms the numerals. Phone: the blob forms the dial pad.
- **MENU-11 `[P]`** Because first scope is one device (ONB-06), Messaging and Phone ship as on-device screens. Cross-device transport comes later.
- **MENU-12 `[P]`** Blob to usable panel in ≤ 400 ms. Every item reachable by keyboard.

**Done when:** all four menus open and close from the blob with no separate launcher on screen.

### S4 · Work Surface — Board 04

Where daily work happens.

- **WORK-01 `[D]`** Direct editing everywhere.
- **WORK-02 `[D]`** Existing programs run inside the OS. T3 Code is the priority hosted app.
- **WORK-03 `[D]`** Splitting a request into the parts each model handles best is one of the most important features.
- **WORK-04 `[P]`** Layout: blob plus up to three panels (conversation, work, preview) with glyph borders.
- **WORK-05 `[P]`** Conversation flows out of the blob into a transcript column. The user's text flies into the blob.
- **WORK-06 `[P]`** Work panel shows the file being worked on, editable in place. Changes made by the Genie flare at character level for two seconds.
- **WORK-07 `[P]`** Preview panel shows code output or a gameplay loop (ties to `preview.*` shapes).
- **WORK-08 `[P]`** Routing strip makes WORK-03 visible: the request shown split into segments, each tagged with the position that took it.
- **WORK-09 `[P]`** Hosted apps sit in a glyph-bordered frame. See §7 item 4 for non-text apps.
- **WORK-10 `[P]`** Every Genie action is logged and undoable.
- **WORK-11 `[P]`** Anything destructive or outward-facing (delete, send, install) asks first, in plain words.

**Done when:** a file is edited by hand and by the Genie in the same panel, both undoable, with T3 Code open beside it.

### S5 · Materials & Touch — Board 05

- **MAT-01 `[D]`** Bring in the existing jelly, water, paper, cloth, fire and crystal touch-physics code.
- **MAT-02 `[P]`** Wrap, do not rewrite. Each material sits behind one adapter: `step(dt, inputs) → displacement + density field`.
- **MAT-03 `[P]`** Material is a property of any surface: blob, lobe, panel, pack.
- **MAT-04 `[E→P]`** Register the six as entries in the existing material table (four glyph levels + one motion mode each). Water is already there. Start cloth from `fabric`, crystal from `glass`, fire from `energy`. Jelly and paper are new entries.
- **MAT-05 `[P]`** Gestures: press, drag, fling, pinch, two-finger tear. Mouse equivalents on desktop; crown or bezel on watch.
- **MAT-06 `[P]`** Optional meaning layer, user-editable: fire = working hard, crystal = finished and saved, water = streaming, paper = documents, cloth = private, jelly = idle.
- **MAT-07 `[P]`** Under load, physics resolution drops before input does.
- **MAT-08 `[P]`** Haptics on phone and watch, one pattern per material.

**Done when:** the blob can be switched through all six materials live and each responds to press, drag and fling.

### S6 · Tiers — Board 06

- **TIER-01 `[D]`** Three levels played as an RPG: Butler → Genie → Pantheon.
- **TIER-02 `[D]`** The interface is the same at every level.
- **TIER-03 `[D]`** Butler: one personality, well-rounded.
- **TIER-04 `[D]`** Genie: more capabilities than Butler.
- **TIER-05 `[D]`** Pantheon: multiple positions, each possibly backed by several small models but shown as one character.
- **TIER-06 `[P]`** New capability arrives as new shapes and lobes, never as new chrome.
- **TIER-07 `[P]`** The interface only reads a `tier` object. Level rules live in HIVE.
- **TIER-08 `[P]`** Level-up moment: ≤ 5 s, skippable, followed by a plain list of what is new.
- **TIER-09 `[P]`** Locked items are visible but dim, each with one line saying what unlocks it.
- **TIER-10 `[P]`** If hardware changes and the tier drops, layout does not break.

**Done when:** switching the `tier` value changes capability with zero layout or style difference.

### S7 · Pantheon Map — Board 07

The menu as a world.

- **PAN-01 `[D]`** Menus are presented as a world. One place per menu, one position per AI role.
- **PAN-02 `[D]`** Places and positions are defined by characteristics so a section can be copied and replaced.
- **PAN-03 `[D]`** Launch themes: Greek, Roman, Egyptian, Chinese, Hindu. Greek is mapped first.
- **PAN-04 `[D]`** First positions: head operator (Zeus), overseer (Kronos), cleanup (Hades), messenger (Hermes), customisation (Hephaestus). Greek locations stand for system parts.
- **PAN-05 `[D]`** No Christian set ships.
- **PAN-06 `[D]`** A user can bring any well-defined book, show or worldview. The system maps it from a description and offers multiple choice per slot.
- **PAN-07 `[D]`** One position may be several small models and still registers as one character.
- **PAN-08 `[D]`** The owner's own Pantheon design sets the layout. **Input needed.**
- **PAN-09 `[D]`** Each section should carry sub-areas such as Research, Practice and Experimentation.
- **PAN-10 `[P]`** Map view: landmarks drawn in glyphs. Entering a landmark opens its menu; the blob travels there.
- **PAN-11 `[P]`** Position card: name, plain-language role, what backs it, what it is doing now. All fields editable.
- **PAN-12 `[P]`** A theme is data only (names, glyph art, mood, voice lines). Swapping themes needs no code.
- **PAN-13 `[P]`** Theme mapper: paste a description → table of slots with multiple-choice picks → preview → apply.

**Done when:** the Greek theme can be swapped for a second theme by changing one data file.

### S8 · First Run, Hibernation, Return — Board 08

- **ONB-01 `[D]`** Onboarding is an RPG-style tutorial in first person, with the menu shown as a world.
- **ONB-02 `[D]`** Characters explain their own roles in plain language.
- **ONB-03 `[D]`** One setup day, then a few days of hibernation for overnight local ingestion.
- **ONB-04 `[D]`** A character-customisation screen whose options map to Hive functions.
- **ONB-05 `[D]`** ASCII is the original art style.
- **ONB-06 `[D]`** Android first for everyday users. First scope is local help on one device.
- **ONB-07 `[D]`** Dreaming: overnight scenario runs, with improved work shown in the morning.
- **ONB-08 `[D]`** After time away, a backlog of decisions, changes and packs is waiting. Cosmetic packs stay unopened until wanted.
- **ONB-09 `[P]`** Setup day in five beats: wake, name and voice, what it may read, pick a theme, first task.
- **ONB-10 `[P]`** Hibernation screen: sleeping blob plus honest progress ("night 2 of 4"). The device stays usable.
- **ONB-11 `[P]`** Morning report in three cards: Learned, Improved, Needs you.
- **ONB-12 `[P]`** Decision queue: card stack with yes / later / no, batch actions, highest impact first.
- **ONB-13 `[E→P]`** Decisions are submitted to HIVE's existing selection pipeline. The interface never promotes anything itself.
- **ONB-14 `[P]`** Skippable and resumable. Every permission is explained by a character and can be revoked in Settings.

**Done when:** a new user reaches a first finished task on day one without reading a manual, and the morning report shows only real overnight results.

### S9 · Forge — Board 09

- **FORGE-01 `[D]`** The Forge is the customisation place; its position is Hephaestus in the Greek set.
- **FORGE-02 `[D]`** The owner's own Forge design sets the layout. **Input needed.**
- **FORGE-03 `[D]`** The interface can be restyled freely.
- **FORGE-04 `[D]`** Customisation options map to Hive functions.
- **FORGE-05 `[P]`** Placeholder layout until FORGE-02 lands: anvil (item being changed), racks (parts), furnace (make new).
- **FORGE-06 `[P]`** Editable parts: shape set, material, glyph ramp, mood, voice, personality dials, place and position names, menu layout.
- **FORGE-07 `[P]`** Every change applies to the real blob at once, with undo and "reset to stock".
- **FORGE-08 `[P]`** Save, export and import a full look as one theme file.
- **FORGE-09 `[P]`** Advanced bench: each position's recipe variables shown as dials. HIVE owns the search; the user can pin a value.

**Done when:** a full restyle is made, exported, reset, and re-imported with an identical result.

### S10 · Game Pass — Board 10

- **PASS-01 `[D]`** A living community game pass is a core part of the interface: packs and unlocks in battle-pass style.
- **PASS-02 `[D]`** Getting community and skill packs is hardware-based and donation-based.
- **PASS-03 `[D]`** Bought or community packs keep everything inside. Locally generated packs keep one or two items.
- **PASS-04 `[D]`** The pass is part of how the system learns and keeps the user in the loop.
- **PASS-05 `[D]`** Packs pile up while the user is away; cosmetic ones wait.
- **PASS-06 `[P]`** Track view: a path of nodes driven by real learning milestones, not by time played.
- **PASS-07 `[P]`** Four pack kinds, each with its own crate art: skill, community, cosmetic, local.
- **PASS-08 `[P]`** Opening: the crate bursts into characters that form the item. Local packs then ask which one or two to keep.
- **PASS-09 `[P]`** Before applying, each pack states what it changes, its size on disk and what hardware it needs. Every pack is removable.
- **PASS-10 `[P]`** No countdown pressure. Nothing expires while the user is away.

**Done when:** a local pack can be opened, one item kept, the rest discarded, and the kept item removed again later.

### Cross-device (applies to S1–S10)

- **DEV-01 `[D]`** One personality, memory and learning across all devices.
- **DEV-02 `[D]`** Desktop direction under consideration: a custom Linux interface, run by Docker or installed directly.
- **DEV-03 `[D]`** Universal device adaptation (Hardware Foundry) comes after this build. Keep layout device-class driven so it can plug in.
- **DEV-04 `[P]`** Three device classes with cell grids: desktop (up to 360 columns), phone (existing sub-600 px layout), watch (round mask, blob fills the screen).
- **DEV-05 `[P]`** Layout is written in cells, never pixels.

---

## 5. Data contracts `[P]`

```yaml
# shape file
id: explain.split-compare
family: explain        # express | explain | progress | direction | preview.code | preview.game | menu | system
source: field          # field | points | frames
ramp: mixed            # symbols | letters | mixed
motion: pulse          # one of the existing motion modes
material: inherit
hold: until-next
```

```json
// event from HIVE to the interface (read-only)
{ "type": "progress", "value": 0.42, "label": "Indexing photos",
  "position": "overseer", "confidence": 0.9 }
```

```yaml
# place, position, theme
place:    { id: place.workshop, traits: [making, heat, tools], menu: forge,
            subareas: [research, practice, experimentation] }
position: { id: position.customisation, traits: [maker, patient, practical],
            backed_by: [model-a, model-b] }
theme:    { id: greek, mood: neighborhood,
            names: { place.workshop: "The Forge", position.customisation: "Hephaestus" } }
```

```yaml
# pack manifest
id: pack.local.2026-12-16-a
kind: local            # skill | community | cosmetic | local
keep_limit: 2          # omit for skill, community, cosmetic
needs: { vram_gb: 8, disk_mb: 300 }
items: [shape.explain.orbit, theme.egyptian.glyphs]
```

**Runtime boundary.** The interface reads HIVE state through the query-only path (`status_from_root` in the Dec 6 Pantheon update, which lists production UI wiring as not yet complete). It writes nothing to learning, selection or checkpoint state.

---

## 6. Acceptance checks

1. Sentence → shape → same sentence, no lost characters (S1).
2. Twelve shapes fire from real events; a dropped-in shape file loads (S2).
3. Four menus open and close from the blob; no launcher exists (S3).
4. Hand edit and Genie edit in one panel, both undoable; T3 Code hosted (S4).
5. Six materials switch live and respond to three gestures (S5).
6. Tier change alters capability only (S6).
7. Theme swap by one data file (S7).
8. Day-one task finished unaided; morning report shows real results only (S8).
9. Restyle → export → reset → import gives an identical look (S9).
10. Local pack: open, keep one, remove later (S10).
11. `motion=reduce` and `contrast=high` work on every screen.
12. ≤ 36,000 cells on every device class.

---

## 7. Inputs still needed

1. **Pantheon and Forge design** — S7 and S9 layouts are placeholders until it is in.
2. **The six physics modules** — language and entry points, so the MAT-02 adapter can be exact.
3. **Source project for the HexGenieOS bundle** — the site repo has built output only.
4. **Hosted non-text apps** — native inside a glyph frame (recommended, usable on day one) or glyph-filtered (purer, harder to read)? This is the one exception to G-01.
5. **Desktop target** — Docker or direct install decides how much REN-13 matters.
6. **Tier rules** — what moves Butler → Genie → Pantheon.
7. **Pack contents** — if any donated or bought pack has random contents, check loot-box rules for your markets before launch. Fixed, listed contents avoid the question.

---

## 8. Image prompts — ten 2×5 presentation boards

**How to use**

- Each prompt is complete. Paste it as is.
- Each board is 2 rows × 5 columns. Top row: five alternative views of the section. Bottom row: one of those views in five styles.
- Style lanes repeat across boards so one style can be compared across all sections. CITY, NEIGHBORHOOD and SPACE are the three moods already in the live page. The fourth lane is a material. The fifth is the Greek theme. Board 05 uses its bottom row for the other five materials; Board 07 uses it for the five launch themes.
- Use the widest landscape ratio your generator offers. 5:2 gives square panels; 16:9 works.
- If ten panels come out muddled, run the first paragraph + TOP ROW as one image and the first paragraph + BOTTOM ROW as a second, asking for "five panels in one row".
- For consistency, generate Board 02 first and feed it as the style reference for the other nine.
- Characters inside panels will not be real text. Captions may need retyping afterwards.

### Board 01 — Word Engine

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 01 WORD ENGINE". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

TOP ROW — five alternative views of text turning into form:
1) "DESKTOP": a wide monitor screen where a paragraph of words is peeling apart letter by letter and streaming toward a swirling shape at the centre.
2) "CELL GRID": extreme close-up of the character grid; a curved edge formed by heavy characters (# % @) thinning to dots (. :), with / | \ - tracing the outline.
3) "REASSEMBLY": a three-step strip — a sentence, the same letters scattered in mid-air, the same letters regrouped as a small bird silhouette.
4) "PHONE": a tall phone screen showing the same letters-to-shape effect.
5) "GLYPH RAMP": a type specimen sheet, rows of characters sorted from lightest to heaviest.

BOTTOM ROW — the DESKTOP view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "PAPER": the letters ride on torn and folded paper strips, dark ink on ivory.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos. Character texture inside panels need not be readable; only the title and captions must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 02 — Genie Core

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 02 GENIE CORE". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is one soft amorphous blob made of densely packed characters, heavy glyphs at its core thinning to dots at its edge, floating at the centre of an otherwise empty screen.

TOP ROW — five alternative views of the same blob:
1) "IDLE": calm, rounded, slightly lopsided, gently glowing.
2) "SPEAKING": its surface thrown into ripples and spikes like a voice waveform wrapped around it, a few words trailing off its edge.
3) "THINKING": drawn tight into a knot with small rings of characters orbiting it.
4) "EXPLAINING": reshaped into a simple diagram — three nodes joined by arrows — still clearly one connected body.
5) "PROGRESS": stretched into a thick ring, three-quarters filled, with a large "72%" made of characters in the middle.

BOTTOM ROW — the IDLE view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "JELLY": the blob bulges and wobbles like set jelly, with small jiggle marks around it.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos, no face on the blob. Character texture inside panels need not be readable; only the title and captions must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 03 — Launch Menus

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 03 LAUNCH MENUS". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is a soft amorphous blob of packed characters whose menus grow out of its own body.

TOP ROW — five alternative views:
1) "BUDDING": the blob beginning to push out four rounded lobes.
2) "MENU OPEN": four fully formed lobes around the central blob, still joined to it by thin necks of characters, labelled SETTINGS, MESSAGES, PHONE and CLOCK in block letters.
3) "OPENING": one lobe expanding into a rectangular settings panel with rows of sliders and toggles drawn in characters, while the rest of the blob shrinks toward a corner.
4) "PHONE": a tall phone screen where the blob has formed a three-by-four dial pad of numerals.
5) "WATCH": a round smartwatch face where the blob forms large clock numerals reading 10:42.

BOTTOM ROW — the MENU OPEN view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "WATER": the lobes are droplets held to the blob by surface tension, with ripple rings spreading outward.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos. Character texture inside panels need not be readable; only the title, captions and the four menu labels must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 04 — Work Surface

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 04 WORK SURFACE". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

TOP ROW — five alternative views of the working screen:
1) "THREE ZONES": a wide desktop with a small character-built blob at the left, a column of conversation text flowing out of it, and a large work panel of code lines inside a box-drawing border.
2) "DIRECT EDIT": close-up of the work panel with a text cursor mid-line and recently changed characters glowing gold.
3) "CODE PREVIEW": the blob flattened into a miniature app-window wireframe, sitting beside the code that produces it, joined by a dotted line of characters.
4) "GAME PREVIEW": the blob has become a tiny side-scrolling platform game scene with a jumping figure, all drawn in characters.
5) "TASK ROUTING": one sentence split into four coloured segments, each joined by a line to a small distinct emblem built from characters.

BOTTOM ROW — the THREE ZONES view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "CRYSTAL": the panels are faceted crystal slabs with sharp angular highlights picked out in cyan and ivory characters.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos. Character texture inside panels need not be readable; only the title and captions must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 05 — Materials & Touch

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 05 MATERIALS". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is one amorphous blob of packed characters being touched by a small hand cursor that is also built from characters.

TOP ROW — the blob as JELLY in five touch moments:
1) "PRESS": a deep dent under the cursor, the sides bulging out.
2) "DRAG": pulled into a long stretched neck.
3) "FLING": thrown sideways, wobbling, with motion trails of dots.
4) "SPLIT": pulled into two blobs joined by one thin strand.
5) "SETTLE": round again, with fading ripple lines.

BOTTOM ROW — the same blob being pressed, in five other materials:
1) "WATER": ripple rings and flying droplets, in cyan.
2) "PAPER": folded and creased with one torn edge, in ivory.
3) "CLOTH": draped and billowing with soft fold lines, in violet.
4) "FIRE": rising, flickering tongues of characters, in crimson and gold.
5) "CRYSTAL": hard and faceted, a few shards breaking away, in cyan and ivory.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos. Each material must read clearly through the behaviour of the characters alone. Character texture inside panels need not be readable; only the title and captions must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 06 — Tiers

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 06 TIERS". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is the same character-built blob at three levels of growth. The screen layout is identical in every panel; only the blob changes.

TOP ROW — five alternative views:
1) "BUTLER": one small, calm, even-textured blob with a single small emblem beneath it.
2) "GENIE": the same blob, larger, with more intricate surface patterns and a few extra small lobes.
3) "PANTHEON": the same blob divided into five distinct lobes, each with a different character texture and its own small emblem, all still joined at the centre.
4) "LEVEL UP": the blob mid-burst, rings of characters radiating outward, with large block letters reading LEVEL UP.
5) "LADDER": a plain three-row list — BUTLER, GENIE, PANTHEON — with unlocked rows bright and locked rows dim.

BOTTOM ROW — the PANTHEON view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "FIRE": each lobe is a separate tongue of flame made of rising characters, in crimson and gold.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos, no faces. Character texture inside panels need not be readable; only the title and captions must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 07 — Pantheon Map

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 07 PANTHEON MAP". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is a system menu presented as a small world to walk through.

TOP ROW — five alternative views:
1) "WORLD MAP": a bird's-eye landscape drawn in characters — a mountain, a coastline, a winding road and five landmark buildings labelled OPERATIONS, OVERSIGHT, CLEANUP, MESSAGES and WORKSHOP.
2) "FIRST PERSON": a ground-level view walking a road toward one large building, with perspective lines made of characters.
3) "POSITION CARD": a panel holding a robed figure drawn in characters, a name line and three short role lines.
4) "THEME MAPPER": a two-column table matching roles on the left to names on the right, with rows of multiple-choice chips.
5) "PHONE": a tall phone screen showing the same world map scrolled vertically.

BOTTOM ROW — the WORLD MAP in five launch themes, using architecture and landscape only:
1) "GREEK": columned temples, olive trees and a mountain peak, in ivory and gold.
2) "ROMAN": arches, an aqueduct and a forum square, in crimson and ivory.
3) "EGYPTIAN": pyramids, obelisks and a river with reeds, in gold and teal.
4) "CHINESE": tiered pagoda roofs, misty peaks and cloud scrolls, in crimson and gold.
5) "HINDU": stepped temple towers, lotus ponds and river steps, in gold and violet.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos. Character texture inside panels need not be readable; only the title, captions and landmark labels must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 08 — First Run, Hibernation, Return

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 08 FIRST RUN". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is a new user's first week with a character-built blob companion.

TOP ROW — five alternative views:
1) "FIRST WAKE": a nearly empty dark screen, a tiny blob just forming from a few characters, and one line reading HELLO.
2) "MEET THE CREW": a simple figure drawn in characters standing in a plain world scene beside a speech panel of short lines.
3) "HIBERNATION": the blob curled up asleep with slow z characters drifting upward and a status line reading NIGHT 2 OF 4.
4) "MORNING REPORT": the blob awake beside three stacked cards labelled LEARNED, IMPROVED and NEEDS YOU.
5) "DECISION QUEUE": a fanned stack of cards above three box-drawn buttons reading YES, LATER and NO.

BOTTOM ROW — the HIBERNATION view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "CLOTH": the blob asleep under a draped blanket of characters with soft fold lines, in violet.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos. Character texture inside panels need not be readable; only the title, captions and the short labels named above must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 09 — Forge

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 09 FORGE". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is a customisation workshop where a character-built blob companion is reshaped.

TOP ROW — five alternative views:
1) "FORGE FLOOR": a workshop interior drawn in characters — an anvil at the centre with the blob resting on it, racks of parts along both walls and a glowing furnace at the back.
2) "SHAPE RACK": a grid of twelve small blob silhouettes, one of them highlighted.
3) "MATERIAL BENCH": six swatch tiles labelled JELLY, WATER, PAPER, CLOTH, FIRE and CRYSTAL above a set of horizontal colour strips.
4) "PERSONALITY DIALS": rows of sliders and round dials made from characters, each with a short label.
5) "BEFORE / AFTER": a split screen with a plain blob on the left and a restyled blob on the right, divided by a vertical line.

BOTTOM ROW — the FORGE FLOOR view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "FIRE": furnace flames spreading through the room as rising characters, with sparks of asterisks, in crimson and gold.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos. Character texture inside panels need not be readable; only the title, captions and the six material labels must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```

### Board 10 — Game Pass

```text
Design presentation board, wide landscape format. Ten equal panels in a strict grid of 2 rows by 5 columns with thin dark gutters, on a near-black violet-tinted background (#090711). Small ivory monospace title in the top-left corner: "HEXGENIEOS · 10 GAME PASS". A short monospace caption under each panel. Every panel is a flat, front-on mockup of a screen whose entire picture is built from monospaced text characters — letters, digits, punctuation, slashes, box-drawing lines and block glyphs in a bold coding font — like a living terminal. Palette: ivory (#DED6C8) characters with violet (#A879DC), gold (#D4AD70), cyan (#70C9CE) and crimson (#B83259) accents over deep aubergine (#21142F).

The subject is a progress track of packs and unlocks belonging to a character-built blob companion.

TOP ROW — five alternative views:
1) "PASS TRACK": a horizontal path across the screen with numbered milestone nodes, small crates above some of them and a marker at the current position.
2) "PACK SHELF": four closed crates on a shelf labelled SKILL, COMMUNITY, COSMETIC and LOCAL, each with a different character texture.
3) "OPENING": a crate bursting open, characters flying out and gathering into a new blob shape.
4) "KEEP TWO": five items in a row, two brightly outlined and three dissolving into loose characters.
5) "WELCOME BACK": a tall stack of waiting crates and cards beside the blob under a headline reading 30 DAYS AWAY.

BOTTOM ROW — the PASS TRACK view in five styles:
1) "CITY": crimson accents, dense code characters raining in the background.
2) "NEIGHBORHOOD": warm gold accents, calm and sparse.
3) "SPACE": cyan accents, a star field of dots and asterisks.
4) "JELLY": the crates are wobbling jelly cubes and the nodes are soft beads.
5) "GREEK": ivory and gold, fluted columns and a laurel border built from characters.

No icons, no photographs, no smooth vector shapes, no 3D-rendered objects, no glossy app chrome, no logos, no currency symbols. Character texture inside panels need not be readable; only the title, captions and the four pack labels must be legible. Crisp, high detail, consistent lighting and scale across all ten panels.
```
