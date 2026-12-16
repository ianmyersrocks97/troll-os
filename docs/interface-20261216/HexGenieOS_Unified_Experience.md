# HexGenieOS • One orb, many forms

Unified experience specification, vision audit and acquisition priorities • 16 December 2026

**The orb is the character, the launcher and the transition between tools.** Press it and it responds locally, even with every language model unloaded. Ask Poseidon to edit a photograph and the orb becomes Poseidon. His silhouette opens into the image frame. The first useful controls arrive as soon as they work. The transformation lasts only as long as it helps.

This document supersedes conflicting interface decisions in the five inputs listed at the end. It is a design and engineering handoff. No software was installed, no prototype was built and no performance result is claimed.

## 1. Audit against the original vision

| Original intent | Finding in the December 15 engine spec | Unified decision |
|---|---|---|
| A living, tactile home presence | §3 gives Butler small gestures but reserves full transformation for Genie. WO-20 stresses containment | Butler can press, stretch, speak and become a destination as one connected shape. Still poses are a fallback or preference |
| One identity through the Pantheon | WO-21 separates characters beside the central figure | The central orb itself becomes each selected character. Additional figures are optional indicators of actual concurrent work |
| A useful level-one Poseidon | §3.3 would require affinity 2 and a separate provider to awaken him | Remove that requirement. A shared provider can serve multiple characters. Expose every character for preview and label what is ready |
| The illusion of instant response | WO-14 limits animation duration but has no resource readiness protocol | Start authorized work and local motion together. Separate readiness for controls, data, provider and verified result |
| Simple controls with extensive visual freedom | Fixed layout and recipe runner are strong. Theme packaging and replacement are missing | One stable command model, declarative appearance packs, local previews and one-step restore |
| Build apps from reusable parts | WO-09–11 render an inventory and graph. Rendering alone cannot produce a second app | Add a working registry, recipe validation, execution, verification and reuse test before claiming the Forge works |
| See what the machine is doing | One scene-wide truth label can misrepresent illustrated art next to live telemetry. Handoffs disappear below Pantheon | Label each panel separately. Expose the same handoff as text, a route or a character exchange |
| Letters as material without sacrificing legibility | Literal overrides are sound. Live words can leak private text and particle flight can disrupt reading | Only animate display copies of approved words. Keep the original transcript, selection, focus and accessibility text stable |
| Real tactical pause | WO-33 asks for acknowledgment | Also require a proven resume path and explicit scope. Freezing the view never suspends work |
| Low cost at home | Atlas expansion leads the build before the experience is proved | Prove immediate feedback and a working app with existing glyphs first. Upgrade the atlas on measured need |

**Keep from the original visual direction.** Preserve the supplied audit’s City of Invisible Walls depth, directional edges, stable glyph selection, material shading, light and fog. Keep its dark violet, ivory, cyan and gold look as the default pack. Render shell-owned surfaces through the ASCII pipeline. External windows remain legible in their native format unless a supported optional effect is enabled. No continuous desktop capture is needed for the core.

## 2. The smallest useful interface

At rest show the orb, one short status line and a small minimap when work exists. Keep Home and Settings reachable by fixed controls or shortcuts. Tap to open the current task or prompt. Hold for one second to open the wheel. Drag before the hold completes to move the orb. Release in the middle to cancel. Make the hold duration adjustable and provide a direct menu button, keyboard and directional input.

The six clockwise directions are **Map, Forge, Skills, Resources, Work orders, Controls**. The optional eight-way layout adds Inventory and Replay. Once selected, positions stay stable across characters, themes and presentation levels. Keep pause inside Controls. Never make the user catch a moving glyph.

| Presentation | What the user sees | What stays available |
|---|---|---|
| Butler | One connected orb. Immediate touch dent, gaze toward focus, short settle, optional speech ripple and compact tool silhouettes. It may rest completely still between events | All authorized work and visible handoff history. No local model needed for reactions |
| Genie | One expressive identity. The orb can fold, separate into controls, explain with shapes, become a tool and return | Same layout, cursor and command IDs |
| Pantheon | The same orb becomes the selected specialist. Change roles directly from the current pose. Additional workers can appear on the map | Same permissions and tools. The chosen character does not imply a model is loaded |

Treat these as selectable presentation profiles. Offer milestones as optional recommendations, never gates. Separate presentation, actual capability, personal affinity and rendering budget. Keep the same role selected when switching devices or reducing effects. A lightweight watch can show Pantheon through a still Poseidon glyph. A powerful desktop can use an expressive Butler.

### Visual response by device condition

| Condition | Render path | Behavior |
|---|---|---|
| Headroom available | Bounded 3D distance field or authored morph | Detailed character, name glyphs, responsive material and optional accent |
| Heavy inference, OBS or mobile power saving | Local 2D field or a few cached silhouette poses | Retain compression, focus response and the selected role. Drop particles and reflections first |
| Very limited foreground client | Precomputed idle, pressed, listening, busy and error poses | Change pose on real events. No continuous render loop |
| Passive widget, restricted OS surface, thermal limit or requested still mode | Static current-role emblem, state label and update age | Refresh when permitted. Open the interactive client where available |

Choose by measured capability and explicit user preference. Do not classify all iPhones as static. Apple exposes a cadence through [SwiftUI TimelineView](https://developer.apple.com/documentation/SwiftUI/TimelineView), while [WidgetKit schedules updates](https://developer.apple.com/documentation/widgetkit/keeping-a-widget-up-to-date/). A foreground app and a passive widget have different budgets. Reduced motion replaces movement with immediate state changes. Offline clients still acknowledge touch and identify disconnected services.

## 3. How the orb becomes the Pantheon

Anchor every transformation to the same contour, recognizable core light and contact point. Move existing glyphs into the new silhouette before adding detail. Preserve a readable character name in every theme. These are proposed original forms. Hephaestus and Poseidon retain the roles requested by the owner. Other names and visual motifs are configurable.

| Role and tree | Orb → character → working surface | Cheap silhouette |
|---|---|---|
| Hephaestus · craft | The lower half squares into an anvil. Shoulders and an apron rise out of the upper arc. The anvil stretches into the workbench and its edges become sockets | Broad apron and anvil |
| Poseidon · image | Ripples climb the rim into a wave crown and flowing beard. The water parts to reveal the photograph. A wave becomes the before/after divider | Three wave crests |
| Daedalus · 3D | A wireframe grows along the orb. Folded drafting wings open around the face and flatten into the axes of a turntable | Faceted head and two folded planes |
| Athena · planning | Two arcs form an owl-like visor. The feathers separate into ordered routes and settle on a dependency map | Paired eye arcs |
| Hermes · devices | The rim lifts into winged ear pieces. Two strands extend toward paired devices and become the handoff path | Winged circular outline |
| Apollo · sound | The orb draws itself into a profile framed by a lyre. Its strings become waveform tracks and timing markers | Curved frame with three strings |

**Direct change.** Poseidon’s wave crest can flatten into Hephaestus’s apron while the same image remains selected. Use a shared intermediate contour for unrelated shapes. Avoid an obligatory return to Home. On Back, fold the workspace into the last selected character. On Home, restore the orb. For simultaneous jobs, keep one primary body and use compact role markers unless the user expands the crew.

**Six tactile responses.** Jelly compresses on contact. Water ripples while listening. Paper creases into a document. Cloth pulls open a drawer. Fire rises briefly during forging. Crystal settles on a verified checkpoint. Inventory the existing tactile modules before replacing them. Prefer their displacement curves. Keep haptics independent, optional and limited to meaningful contact. For speech, use real playback timing, cached phonemes if available, then amplitude. Silence stops the response. Idle motion never claims a worker is active.

## 4. Make waiting feel shorter without adding waiting

The transition and the task have different clocks. Start the real operation on commitment, subject to existing authorization. Let the shell respond on the very next available frame. Never defer the work until a video, animation or model finishes.

| Moment | What appears | What runs concurrently |
|---|---|---|
| Press or focus | Local indentation or focus accent | Resolve cached destination metadata. No model start, network fetch or permission change on hover |
| Confirm | The existing contour starts becoming the selected role | Allocate a view revision. Start necessary local UI, asset and provider requests independently |
| First usable surface | Actual working controls settle into their final fixed positions | Enable each action when its own requirements pass. Keep Back and status available from the start |
| Warm result | Finish or shorten the transition immediately | Display the real artifact. Do not hold it behind a minimum animation duration |
| Cold load | The transformed character opens a workshop with available actions, a stage caption and elapsed time | Decode the preview first. Load only required assets and model. Display progress only from valid units |
| Slow, blocked or failed | Explain the actual blocker and offer retry, a compatible fallback or return | Stop decorative loops on failure. Preserve the draft and prior working result |

**Initial tuning targets, not guarantees.** Aim for first response under 100 ms. Start with 180–280 ms for a normal launch and shorten repeated visits. If work outlasts the morph, settle into a useful surface. After roughly one second make the current stage explicit. Show known failures immediately. A 250 ms morph can cover a quarter second of initialization. It cannot make a ten-second model load disappear.

**Example.** Request a background cutout. Poseidon forms from the orb as the thumbnail decodes. Crop, rotate and the manual mask brush work as soon as the image is ready. The automatic selection button reads “Loading segmentation model” until inference is available. If the model cannot fit, the manual tools and image remain usable. The result appears only when produced. This is the most important experience to validate.

### Control the races

- Track view revision separately from run, task, attempt, artifact revision and active device. A late completion can update its own task but cannot replace a newer screen.
- Retarget from the visible pose, even halfway through a change. Coalesce repeated selections. Cancel superseded preview requests and release unused buffers. Leaving a view never silently cancels a submitted job.
- Record controls ready, data ready, provider ready, first useful interaction and verified result separately. Animation completion never means task completion. A skipped animation and an uninterrupted animation must produce identical application state.
- Prewarm a small shared shader set during measured idle headroom. Cache the base orb and small role masks locally. Avoid speculative model loads. Bound the cache, evict optional detail first and reserve capacity for active work.
- Compare cold and warm runs with motion enabled and disabled on the same machine. Report time to first feedback, first usable action and actual completion separately. Reject deliberate delays and any repeatable slowdown outside baseline variation. Track p50 and p95, slow frames, cache misses, RAM and VRAM peaks.

## 5. Acquire the smallest useful stack

These are upstream acquisition targets, not confirmed local installations. Inspect package locks, installed versions, supported APIs and existing equivalents first. Pin code and record license, dependencies, asset rights, measured footprint and rollback before adopting. Keep authoring tools off the resident shell.

| Priority | Technology and source | Concrete use and acceptance condition |
|---|---|---|
| Reuse first | [Three.js WebGLRenderer](https://threejs.org/docs/pages/WebGLRenderer.html) and [RenderTarget](https://threejs.org/docs/pages/RenderTarget.html) | Use the existing scene and glyph pipeline. Try compileAsync with parallel shader compilation where supported. Test multiple attachments and framebuffer completeness on the installed version. Keep a single-target fallback |
| Reuse first | [Three.js mesh morph targets](https://threejs.org/docs/pages/Mesh.html) and [Blender shape keys](https://docs.blender.org/manual/en/latest/animation/shape_keys/introduction.html) | Author a shared-topology orb and six expressive target poses. Use a bounded distance field or masks for splits and topology changes. Test every pair of roles and interruption midway |
| Reuse first | [Web Workers and transferable buffers](https://developer.mozilla.org/en-US/docs/Web/API/Worker/postMessage) | Move heavy layout preparation and mask processing off the UI thread where profiling warrants it. Reject stale results before upload |
| Evaluate next | [maath](https://github.com/pmndrs/maath) | Damped motion that can retarget mid-flight. Keep existing springs if they pass the same tests |
| Evaluate next | [XState](https://github.com/statelyai/xstate) | Coordinate interaction, loading and interruption if the existing state machine is inadequate. Keep long-lived HIVE runs outside disposable view actors |
| Build-time | [glTF Transform CLI](https://github.com/donmccurdy/glTF-Transform/tree/main/packages/cli) and [Three.js KTX2Loader](https://threejs.org/docs/pages/KTX2Loader.html) | Optimize authored packs offline. Compare transfer, decode, GPU footprint and silhouette quality. Use compressed textures only when measured savings exceed decoder cost |
| Build-time | [msdf-atlas-gen](https://github.com/Chlumsky/msdf-atlas-gen) | Generate crisp scalable glyphs. Compare one-channel SDF and multichannel atlas quality and memory before choosing. Retain the original bitmap fallback |
| Optional | [View Transition skipTransition](https://developer.mozilla.org/en-US/docs/Web/API/ViewTransition/skipTransition) | For supported DOM panels only. Avoid full-window snapshots over the active WebGL scene. Skip on interruption or reduced motion |
| Optional | [Rive state machines](https://rive.app/docs/runtimes/state-machines) | Evaluate for designer-authored 2D character packs only if simpler masks fail. Check editor and runtime terms independently. Avoid adding a second always-on renderer |

**What HIVE must own.** The event-to-form mapping, stable command layout, role-to-tool transformation, readiness rules, privacy filtering and reusable part inventory are the distinctive work. Borrow the drawing, compression, motion and authoring tools. Keep StarNet as a source of real activity, Kando as a menu reference, Node-RED and Blender as composition references, and PipeWire as a Linux media provider. No second scheduler or game engine is needed for the first release.

## 6. Make appearance replaceable

The base shell needs one command registry, one event store, one layout, one transition controller and one renderer with a plain accessible fallback. A visual pack supplies data and assets. It cannot alter permissions, execute arbitrary scripts, redefine verification, hide errors or relocate controls.

| Pack layer | User choices |
|---|---|
| Identity | Names, language, signatures, voice references, silhouette and shared core mark |
| Surface | Strict ASCII, extended glyphs, palette, font, edge treatment, density, contrast and material |
| Motion | Spring response, morph curves, gestures, role poses, sound and haptic accents |
| World | Forge scenery, route tiles, encounter illustrations, minimap symbols and load journeys |
| Accessibility | User settings for motion, flashing, contrast, text scale and mute always take precedence |

A user can change only Poseidon’s motion, put another creator’s glyph palette over the same character, or replace the full mythology. Keep the stable role ID and task history. Offer preview against a recorded run, per-layer inheritance, duplicate-and-edit, export, rollback and restore defaults. Let Hephaestus turn a successful combination into a reusable appearance recipe.

Example declarative pack fragment for a proposed schema.

```yaml
schema: 1
id: tidal-ink
inherits: core
role: image
displayName: Poseidon
poses:
  still: wave-mark
  compact: wave-mask
  full: wave-crown
motion:
  enter: rise-and-part
  destination: image-frame
  maxMs: 240
  interrupt: retarget
  reduced: instant
glyphs: approved-name
fallback: core.image
```

Resolve bounded inheritance with cycle detection. Validate identifiers, resource limits, checksums, supported formats and fallback coverage before activation. Reject external asset paths, executable content and unrestricted shaders in appearance packs. Use built-in effect identifiers. A missing pack must never prevent startup. Preview offline using the same successful, failed, interrupted and stale recordings. Save aesthetic preferences per user and resolve device-specific limits locally.

## 7. The working system behind the magic

### Hephaestus and the Forge

One work order produces a usable app, an editable recipe, test evidence and a reusable inventory tile. Inventory answers what is installed, which capabilities work here or elsewhere, what is missing and what one addition unlocks. Search forward from an ingredient or backward from a desired output.

- Register provider → typed operation → adapter → assembly → app → workspace. Each operation declares version, input and output types, controls, effects, permissions, cost measurements, safe pause boundary and verification. A sealed third-party app stays a sealed tile unless a supported integration exists.
- Offer Inventory, Workbench, Recipe book, Inspector and Finished apps. Show compatible, convertible, missing, unauthorized and incompatible links with text as well as glyphs. Surface conversion cost. Allow collapse, expansion, duplication, substitution, comparison and rollback.
- Route every order through survey, assemble, trial, encounter if needed, repair if needed and unlock after verification. Skip irrelevant stations. Use shapes as soon as the order is defined, real previews when available and optional cached original illustrations only with spare resources.
- First proof: Poseidon resizes and exports an image. Hephaestus reuses the tile inside a batch app. Replace one part in the copy and reopen the unchanged first app. Second proof: a 3D turntable becomes a product catalog workflow. Verify framing, alpha and exports by reopening outputs.

### The campaign, minimap and learning

Use a stable tile map for real dependencies. Preserve failed branches and verified results across attempts. A boss represents a concrete gate, with actual checks and actions. Give the same selected task seven zoom depths. Keep the timeline cursor when changing role, device or depth.

| Depth | Surface |
|---|---|
| 0 | Minimap with worker, location, blocker, urgency and freshness |
| 1 | Campaign with stable regions, milestones, dependencies and learning cycles |
| 2 | Switch between a labeled adventure scene and a real object or result preview |
| 3 | T3-style work order with current action, tool, artifact and checks |
| 4 | Redacted execution timeline, tool results and resource use |
| 5 | Proposed edit, applied diff, file revision and test outcome |
| 6 | Visible output tokens when emitted as tokens, chunks when received as chunks, counts otherwise |

Support pinning, selection groups, return-to-location, draft branches and replay comparison. Keep real progress separate from an illustrative journey. Show valid totals or a stage and elapsed time. Never visualize private reasoning as observed activity. Recorded replay issues no writes or inference calls.

Every skill tree has one character owner even under Butler. Keep **affinity** separate from verified coverage, readiness, cycle history and tested hardware ceiling. Show a level-one Poseidon with 12 of 24 skills verified. Proposed affinity steps are defaults, one confirmed preference reused, retention across three projects, correct separation of two contexts and retention after an update. Count attempted, rejected, retained and rolled-back changes by branch. Show next criteria and allow reset.

For focused 3D work, preserve active recordings, unsaved work and MOM Inc dependencies. Preview reversible changes, unload eligible idle models, defer optional jobs and restore the workspace afterward. Do not delete applications. Measure RAM and VRAM capacity separately from CPU and GPU utilization, storage and temperature. Compare the same scene under normal and focused profiles. Label unknown usage honestly.

### Devices and action safety

Send paired devices an authenticated, redacted snapshot plus ordered changes. Watch shows a role icon, active and blocked counts and age. Phone adds a route and detail sheet. Laptop supports full zoom. TV uses large, share-safe controls. Preserve one run and one result across disconnect and rejoin. Omit private data before transmission. Replay and passive devices default to read-only.

The five actions are **Freeze view**, **Hold new tasks**, **Pause after this step**, **Tactical Pause** and **Stop**. Only the fourth promises suspension of in-flight work. Verify same-request continuation, no lost or duplicated output, no duplicate side effects and correct behavior across timeouts before enabling it. Acknowledgment must cover all affected workers. List what continues in a mixed result. Exiting a transition, freezing a display and stopping generation are distinct events.

## 8. Implementation sequence

The numbered engine orders below retain their original identifiers for existing queues. Execute in dependency order within these milestones. The new U orders close gaps in the original specification.

| Milestone | Scope | Evidence to advance |
|---|---|---|
| U0 • Inventory | Locate editable TypeScript, renderer lockfile, HIVE ledger, StarNet adapter, hardware profile, six tactile modules and existing dependencies. Baseline the current shell | Report actual paths, missing sources and fallback choices. Avoid patching built bundles |
| U1 • Responsive core | WO-04, 06, 08, 14, 18, 22. Use existing glyphs and compact poses. Implement readiness events and revision checks | With the model server off, Butler reacts, opens the menu and reports offline status. Rapidly selecting three roles leaves the last one active |
| U2 • First real vertical slice | WO-01–03, 05, 07, 09–11, 15–17 as needed. Add registry, typed execution, isolation, verification and rollback | Two working apps share one assembly. A real failure is visible on map and thread. Replay reproduces it with zero side effects |
| U3 • Character identity | WO-12–13, 19–21, 23–29. Add pack validation and all six compact and full silhouettes | Orb becomes each role. Test 30 directed role-to-role pairs, six entries and six returns, including interruption. No changed command rectangles |
| U4 • Companion and trust | WO-30–33. Pair a device, test safe pause, focused profile and restoration | Stale displays identify age, no private feed leaks, pause resumes intact or remains unavailable |
| U5 • Release evidence | WO-34–36 throughout. Compare both candidate Linux images in isolated trials and keep the previous session recoverable | Record performance, accessibility, missing integrations and rollback. A broken theme or renderer still permits recovery |

**Cost controls for future coding agents.** One role, one order, relevant contract excerpts, a focused diff and a test per packet. Hard cap 4,000 input and 800 generated tokens per call, or less if required by the model. Reserve 250 generated tokens for changed paths, evidence, blocker and next action. For an oversized shader, use symbol-specific slices and a generated interface summary. Never silently raise the limit. Carry a rolling checkpoint between fresh contexts. Count uncached input, cache reads and output separately. Report unknowns, tokens per verified order and reuse rate. Continue independent local work through non-blocking checkpoints. No model calls for frames, gesture handling, minimap updates, pack previews or replay.

## 9. Engine reference and revised backlog

The following contracts and work orders are adapted from the supplied engine spec. They describe proposed interfaces rather than claims about installed code. Match them to actual source during U0.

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
| S7 Profiles | Presentation, capability, appearance pack and device profiles |

**Five rules for every work order**

1. One renderer. Everything visible goes through R3 and R6.
2. Level never changes layout or controls. Device never changes level. Render quality changes neither.
3. No model call for frames, the minimap, gestures or replay.
4. Every animated element sits on a fixed control that works with effects off.
5. Each panel or independently sourced element carries a truth label: planned, illustrative, simulated, live or verified.

**C1 Events and snapshot**

```ts
type RoleId = 'craft'|'image'|'model3d'|'plan'|'device'|'sound';
type Truth = 'planned'|'illustrative'|'simulated'|'live'|'verified';
type TaskState = 'queued'|'running'|'blocked'|'paused'|'failed'|'done'|'cancelled';
type EventKind =
  'order'|'survey'|'assemble'|'trial'|'encounter'|'repair'|'unlock'|   // the six stations
  'wait'|'download'|'load'|'generate'|'render'|'verify'|'retry'|       // load journeys
  'hold'|'pauseAck'|'resume'|'stop'|'speak'|'listen'|'handoff';
interface Progress { done?: number; total?: number; unit?: string }   // no total = unknown: never show a percentage
interface HiveEvent {
  source: string; eventId: string; revision?: string; evidence?: string;
  seq: number; ts: number; run: string; task: string; parent?: string; attempt: number;
  role: RoleId; device?: string; kind: EventKind; state?: TaskState; progress?: Progress;
  checks?: { passed: number; total: number; failed?: string };
  blocker?: string; urgency?: 0|1|2; artifact?: string; actions?: string[];
}
interface Snapshot { seq: number; ts: number; tasks: TaskSnapshot[]; level: LevelState }  
interface TaskSnapshot extends HiveEvent { state: TaskState } // merged state per source/run/task/attempt, not just last delta
```

Use one ordered stream per source or an explicit merged sequence. Deduplicate by source and event ID. Reconcile gaps from a fresh snapshot. A partial speech or progress event cannot erase a blocker. Keep verification tied to the exact artifact revision.

**C2 Scene description**

```ts
interface Rect { x: number; y: number; w: number; h: number }          // cells
interface Cursor { run?: string; task?: string; attempt?: number; artifact?: string; t?: number }
interface BodyDesc { truth: Truth; id: 'self'|RoleId; form: string; params: Record<string, number>; text?: string; anchor: Rect }
interface PanelDesc { truth: Truth; id: string; widget: string; rect: Rect; data: unknown; focusable: boolean; label: string }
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

**C4b View readiness** • Separate view lifecycle from work-order events.

```ts
type ReadyState = 'pending'|'ready'|'failed'|'unavailable';
interface Readiness {
  viewRevision: number; cursor: Cursor;
  controls: ReadyState; data: ReadyState; provider: ReadyState;
  result: ReadyState; verified: boolean; blocker?: string;
}
```

Each control declares the subset it needs. The shell owns visibility and focus. Only the backend can confirm execution or verification.

**C5 Presentation**

```ts
type Level = 'butler'|'genie'|'pantheon';
interface LevelProfile {
  level: Level;
  body: { maxLobes: number; canMorph: boolean; canSplit: boolean; forms: string[] };
  bodyText: 'name'|'live'|'own-name';
  voice: 'one'|'per-character';
}
interface LevelState { shown: Level; selected?: RoleId; active: RoleId[]; expandedCrew: boolean }
// presenter(role, state) = state.shown === 'pantheon' ? role : 'self'
```

**C6 Device**

```ts
interface DeviceProfile {
  motion: 'full'|'compact'|'poses'|'still';
  kind: 'watch'|'phone'|'desktop'|'tv';
  defaultDepth: 0|1; maxDepth: 0|1|2|3|4|5|6;
  input: ('touch'|'pointer'|'dpad'|'keyboard'|'voice')[];
  showsPrivate: boolean;                                                // code, prompts, file names, private images
  hz: number;
}
```

**C7 Glyph id registry** [proposal]

```ts
// id < 1024: meaning ids, resolved to an atlas slot through a lookup texture. Existing ranges do not move.
const LEGACY = { RAMP: [0, 10], EDGE: [11, 14], LITERAL: [15, 109], CONTOUR: [110, 113], MATERIAL: [114, 234] };
// id >= 1024: direct atlas slot = id - 1024. page = slot >> 10. 1,024 slots per page.
const PAGE = { FONT: 0, MOSAIC: 1, CACHE_A: 2, CACHE_B: 3 };            // 4 pages, 1.5 MiB each only for R8 without padding or mipmaps
```

**C8 Engine surface reported in the supplied audit and spec**

- Module exports: `createAsciiRenderer`, `createSignMaterial({text, cols, rows, color, background})`, `tag(object, material, band)`, `layoutGrid`, `daylightLook`, `sunDir`, `HG_LAYER` (30), `HG_LEGACY_LAYER` (29).
- Object tags read by walking up parents: `userData.hgMaterial`, `hgBand`, `hgLight`, `hgMatte`. New tags this spec adds: `hgText`, `hgRole`.
- Renderer methods: `setMood` `setTime` `setQuality` `setDaylight` `setFocus` `setSize` `setAccessibility` `setCapture` `stats` `layout` `readCells` `readGlyphIds` `readIds` `readBands` `readRefl` `dispose`.

### Phase 1. Unblock ids and atlas

**WO-01 [G] Glyph id to 16 bits.** Needs C7, C8. Add a second colour attachment to the glyph pass: id low, id high, weight, flags. Move history reads, the composite pass, `readGlyphIds` and the reference picker to it. Replace the constant lookup array with a lookup texture. Pass: existing captures are unchanged. Use byte-exact nearest sampling without color conversion. Test IDs 0, 255, 256, 1024 and 65535. Clamp direct slots to allocated pages and use a missing-glyph fallback.

**WO-02 [G] Atlas pages.** After 01. Needs C7. Build distance-field pages of 1,024 slots (32 × 48 px cells). Page 0 keeps today's 110 glyphs first, then fills in this priority until full: box drawing, block elements, arrows, then JetBrains Mono Bold's Latin, Greek and Cyrillic. Page 1 is generated: 64 sextants, 256 octants, 256 braille. Composite thresholds the distance value, shifted by the weight byte. Pass: old look matches at weight zero. 4× glyphs are sharp on a 4K screen.

Allocate cache pages on demand. Pin visible glyphs and evict only unreferenced slots. Invalidate affected cells on slot reuse. Shape text by grapheme cluster and preserve bidirectional order in the accessible text layer. Use a readable native fallback when glyph coverage fails. Reserve additional material IDs after 234 and before 1024. Provide strict ASCII equivalents for extended symbols.

**WO-03 [Q] Id registry check.** After 01. Needs C7. One file lists every id range. A build step fails on overlap or overflow. Pass: adding a twelfth material passes, a deliberate overlap fails.

### Phase 2. The OS surface

First demonstrable milestone: one real run, readable on the minimap and in the work-order thread, replayable with no model calls.

**WO-04 [T] Store.** Needs C1. Hold the last snapshot and apply events in `seq` order. Drop duplicates. On a gap, request a snapshot. Expose age since the last event. `replay(file)` feeds recorded events on a clock and performs no writes. Include an adapter from the real HIVE ledger format to C1. Pass: a recorded run replays to identical state twice. A dropped event triggers one snapshot request.

**WO-05 [G] Interface grid into the glyph pass.** After 01. Needs C3, C7. Upload `CellBuffer` dirty rectangles to a grid-sized texture. In the glyph pass, a non-empty interface cell overrides the scene cell, using the rule the literal channel already has. Background colour comes from the cell. Pass: a test card of text and boxes renders over a live scene with glow intact.

**WO-06 [T] Layout and control mirror.** Needs C2, C3, C6. Compute every `PanelDesc.rect` from grid size and device profile before any animation. Create one real focusable control per focusable panel, with name, value and state. Add a plain-list mode with the same controls. Pass: every command is reachable by keyboard with effects off. Rectangles do not change while a recipe plays.

**WO-07 [W] Widgets I.** After 05. Needs C1, C3. Panel, label, tile, list, three-part bar, ring for known progress, traveller for unknown duration, gate showing `checks`. Rule: a progress ring requires finite values with total > 0 and 0 ≤ done ≤ total. Pass: each widget has a text snapshot at three sizes.

**WO-08 [T] Director v1.** After 04, 06. Needs C1, C2, C5, C6. A pure function from store state, depth, level and device to `SceneDesc`. Depth 0 is the minimap. Depth 3 is the work-order thread. Sets the truth label and keeps one cursor across depths. Pass: same inputs give the same output. A failed check appears at both depths.

### Phase 3. The Forge views

**WO-09 [W] Tiles and inventory.** After 07. Inventory list with state filters (ready here, ready elsewhere, one part missing, needs permission, untested, incompatible). Tile shows provider and state. Pass: filters change the list without moving other panels.

**WO-10 [W] Graph widget.** After 02, 07. Tiles with typed sockets joined by box-drawing links. Five link states, each a distinct glyph pattern plus a label. Collapse a group into one tile and expand it again. Selecting an output walks backward to possible routes. Pass: a blocked link shows the exact mismatch text. Collapse then expand restores the same cells.

**WO-11 [W] Inspector and recipe book.** After 07. Card widget from the operation fields in section 7. Unknown measurements print "unknown". Recipe list ranked by outcome fit, verified compatibility, local readiness and measured cost. Pass: a real operation card renders from the registry.

### Phase 4. The body

Phase 4 can start in parallel with phase 2. WO-12 is optional when the bounded body already works.

**WO-12 [G] Body prototype.** Needs C8. Add three.js `MarchingCubes` with one large and three small centres, tagged with a `genie` material. Pass: it shades with edges, bands and glow like scene objects.

**WO-13 [G] Signed-distance body pass.** After 12 or an equivalent existing body baseline. Replace the prototype with a raymarch limited to the body's bounding rectangle, writing the same outputs as the scene pass. Smooth union for split and merge. Pass: captures match the reference picker. Record the pass's GPU time with `stats()`. Proposed target: under 1 ms at the live grid size. Use a GPU timer where supported. Renderer counters alone cannot prove GPU duration.

**WO-14 [T] Recipe runner and journeys.** After 08. Apply C4b and section 4. A motion deadline ends only the effect. Needs C1, C4. Run recipes by priority. Interrupt from the visible state. Enforce `maxMs`. Fall back to the static pose when effects are off. Ship six journey recipes: wait, download, load, generate, render, verify. Pass: replaying a task shows the same captions in the same order. No queue of unskippable animations forms.

**WO-15 [W] Station route.** After 07, 14. Six stations on one route. Selecting a station opens its parts. Zoomed out, the route plays as a short journey. Pass: an `encounter` event stops the route at that station with the reason shown.

### Phase 5. Map and zoom

**WO-16 [W] Map widget.** After 07. Tile positions are derived from region ids, so a familiar tool never moves. Routes follow the dependency graph. A failed attempt keeps its route. Gates show check counts. Pass: two runs of one project draw the same tile positions.

**WO-17 [T] Campaign and scene depths.** After 08, 16. Depth 1 shows sections, milestones, branches and learning-cycle counts. Depth 2 switches between the real object preview and an illustrated template, with the truth label. Pass: leaving and returning to a depth restores the same cursor.

### Phase 6. Levels, cast and the radial menu

**WO-18 [T] Level profile and presenters.** After 08. Needs C5. Three `LevelProfile` values. Use self at Home and the selected presenter for each destination. `presenter(role, state)` as in C5. The Director uses it to choose bodies and sheet owners. Pass: switching the shown level changes no control rectangle.

**WO-19 [W] Character sheet.** After 07, 18. Coverage bar with verified, installed and unavailable parts. Affinity 1 to 5 with the next criterion in words. Cycle counts split into attempted, rejected, retained, rolled back. Capacity and tested ceiling with date and hardware. Pass: the sample "affinity 1, 12 of 24 skills" sheet renders.

**WO-20 [G] Body limits per level.** After 13, 18. Clamp the body's parameters from `LevelProfile.body`. Butler responds immediately, deforms and becomes destinations while retaining one connected silhouette. All levels support morphing on capable devices. Pass: the Butler body stays one connected shape under every recipe.

**WO-21 [G] Awaken and handoff.** After 20. The primary orb becomes the chosen role even at affinity 1. Show optional secondary markers only for actual active roles. Render handoffs as text at every level and optionally as traveling glyphs. Pass: no orphan orb, duplicate job or lost focus after rapid changes.

**WO-22 [T] Radial menu.** After 06, 14. One-second hold with a filling ring. Six fixed directions clockwise from the top: Map, Forge, Skills, Resources, Work orders, Controls. The eight preset adds Inventory and Replay. Drag highlights, release selects, centre cancels. A drag of the body must not start the hold. Also a menu button, a shortcut and D-pad mode. Pass: 100 hold-and-cancel cycles leave one focused control.

### Phase 7. Letters as material

Use these self-contained requirements. Keep the reference glyph picker aligned with every shader change.

**WO-23 [G] Six values and shape table.** After 02. Sample a 2 × 3 grid of luminance regions per cell. Precompute six coverage values per glyph. Compare a bounded candidate set against the reference picker. Keep the existing edge and ramp path for low power.

**WO-24 [G] Word-fill and word edges.** After 23. `hgText` tag, string table, `read` orientation mode, edges matched to the word's letters. Level use: Butler body text is its name, Genie uses approved public display words, Pantheon characters use their own names.

**WO-25 [T] Glyph pool and assignment.** After 05. Pool a bounded number of decorative glyph copies. Sort source and target positions along the same spatial ordering and pair deterministically. Fade unmatched copies. Test cancellation and repeated text.

**WO-26 [G] Particle draw.** After 25. Instanced draw at sub-cell positions. Landing clears decorative copies without mutating semantic text.

**WO-27 [T] Letter moves in recipes.** After 14, 26. Tile folding into inventory, handoff transfer, sentence to figure and back. Reduced motion uses an immediate state change. Pass: every copy resolves or is released on cancellation.

**WO-28 [G] Tweening and ambient text.** After 23. Interpolate coverage and weight with hysteresis. Seed ambient motion for replay. Suppress ambient text behind controls, while reading and under load.

**WO-29 [T] Speech.** After 14. Loudness envelope plus phoneme shapes as a bounded displacement. Spoken words become letters that settle in the transcript. Pass: speech stops within one frame of an interruption.

### Phase 8. Deep zoom, devices, resources, pause

**WO-30 [W] Depths 4 to 6.** After 08. Use WO-02 cache or native readable fallback for code. Execution timeline. Code view that separates proposed from written. Output stream that labels tokens as tokens and chunks as chunks. Pass: private details are absent when `showsPrivate` is false.

**WO-31 [T] Device views.** After 08. Needs C6. Watch: icon, active count, blocker count, age. Phone: condensed route and a bottom sheet. TV: large tiles, directional focus. Pass: a stale feed shows its age on every device.

**WO-32 [W] Resource view.** After 07. Three-part capacity bars and block-glyph time series. Selecting a segment shows owner, measured cost and reversible options. Pass: an unknown portion is drawn as unknown, never as free.

**WO-33 [T] Pause states.** After 14. Five states: freeze view, hold new tasks, pause after this step, tactical pause, stop. "Paused" appears only after `pauseAck`. A mixed result lists what continues. Pass: an operation without acknowledgement never shows as paused.

### Phase 9. Proof

**WO-34 [Q] Golden frames and layout snapshots.** Text captures per recipe, per widget and per level. Pass: a one-glyph change fails the run.

**WO-35 [Q] Budget run.** 30 active frames per second, p95 visual CPU under 3 ms, input under 100 ms, added RAM and VRAM each under 32 MiB, measured at the live grid size with inference and OBS running. Note: four 1,024-slot pages at 32 × 48 occupy 6 MiB R8, 18 MiB RGB8 or 24 MiB RGBA8 before padding, mipmaps and driver overhead. Include live render targets. Test the audit estimates of 384 × 135 at 1080p and 384 × 144 at scaled 4K, then record actual stats. Reject budget overruns or fall back to smaller pages.

**WO-36 [Q] Effects-off pass.** With reduced motion, static mode and the plain list, every command still works. Pass: the Forge product test can be completed without one animation.


## 10. Source and verification boundary

Combined the supplied ASCII Research and Build Plan, Plan Audit and Open Source Additions, Interaction and StarNet, Pantheon and Hephaestus Forge, and ASCII Engine Build Spec. The separately referenced Improvements and Letters as Material document was not found. The six-sample matching, cache, assignment and tween details here are proposed replacements for missing cross-references. The earlier audit’s bundle observations have not been independently verified against editable source. Acquisition links above are upstream references. Local versions, available integrations, device performance and commercial asset rights remain to be checked during implementation.
