# HexGenieOS • The Pantheon and the Forge

Linux interface research and proposed HIVE design • 15 December 2026

**The app you just made becomes an ingredient for the next app.** Give Hephaestus a work order in ordinary language. As soon as the order is defined, Genie draws a small map of the work ahead. When it finishes, you own the result, its editable recipe and every reusable part the system can actually expose.

This extends the living ASCII desktop, renderer audit and StarNet interaction plan. It supersedes the earlier use of “tactical pause” for a frozen display. It is a design handoff. No local software inventory, installation, benchmark or prototype was performed.

## 1 • What an ordinary session feels like

> Hephaestus, make me an app that turns my 3D designs into rotating product previews with a transparent background and a web-ready still.

The blob flattens into a turntable. A wireframe appears as soon as the model is readable. Before that, a simple labeled outline shows the intended output. Six stations lead from the source file to the finished app. Select any station to see its parts. Stay zoomed out and the whole process plays as a short journey.

| Station | What you see | What actually happened |
|---|---|---|
| Survey | A crate opens into available tools | Hephaestus checks the selected format, adapters, versions, permissions and hardware |
| Assemble | Parts snap into an editable chain | The recipe connects model import, framing, orbit, rendering and two export branches |
| Trial | A rough turntable and checkerboard appear | A small test render establishes orientation, framing and alpha support |
| Encounter | A dark edge blocks the transparent export route | The decoded output failed the transparency check. The still can continue independently |
| Repair | Select another exporter or inspect the failing step | A replacement must preserve alpha across the whole path. Retry only affected outputs |
| Unlock | The finished app folds into one inventory tile | Reopen both outputs, verify them, save the tested recipe and expose its controls |

Now say **“Use the same turntable for a catalog of 100 products.”** Hephaestus adds a folder source, iteration, naming and a failure report around the existing turntable tile. Expand the tile to change lighting for one product. The original app stays pinned to its working version. This second order is the test of whether crafting really works.

## 2 • Linux research and what to borrow

These are precedents and candidate integrations. No single project reviewed demonstrated the complete combination. Study the interface before taking a dependency. Check the pinned version, license and asset terms before shipping code or art.

| Project and upstream source | What it demonstrates | Decision for HexGenieOS |
|---|---|---|
| [Questline CLI](https://github.com/gibranlp/Questline-cli) | Linux terminal productivity RPG with a character and world tied to real tasks | Study first for journeys and progression. Replace task-count leveling with evidence of personalization |
| [Fly-Pie](https://github.com/Schneegans/Fly-Pie) and [achievement history](https://github.com/Schneegans/Fly-Pie/blob/main/docs/changelog.md) | GNOME marking menus with achievements | Teach gestures by doing useful work. Let users skip lessons |
| [Kando](https://kando.menu/installation-on-linux/) | Radial menus across differing Linux desktop integrations | Draw the wheel inside Genie first. Validate global shortcuts separately per desktop |
| [Bazzite](https://bazzite.app/) and [Gamescope](https://github.com/ValveSoftware/gamescope) | Controller-first game sessions alongside desktop workflows on supported systems | Borrow the performance drawer and controller navigation. Keep the normal desktop reachable |
| [Quickshell](https://quickshell.org/about/) and [Caelestia](https://github.com/caelestia-dots/shell) | Qt Quick shell components and a morphing Linux interface | Evaluate for a native minimap panel if the current host cannot provide it. Keep one ASCII renderer |
| [MangoHud](https://github.com/flightlessmango/MangoHud) | Live performance overlays for Vulkan and OpenGL | Study readable compact metrics and use for compatible graphics tests. Collect whole-machine data separately |
| [StarNet](https://github.com/androoAGI/starnet) | Agents, rooms and handoffs representing runtime activity | Adapt the existing VANTA installation through recorded events. Check the local version. Moving a portrait must never silently grant access |
| [T3 Code](https://github.com/pingdotgg/t3code) | Shared work threads across desktop, web and phone | Carry the exact task, attempt and selected artifact across devices |
| [AppStream](https://distributions.freedesktop.org/software/appstream/docs/chap-Metadata.html) | Discoverable metadata for software components | Seed the inventory. An installed package still needs a working adapter and test |
| [PipeWire](https://docs.pipewire.org/devel/page_overview.html) and [qpwgraph](https://github.com/rncbc/qpwgraph) | Real multimedia nodes, ports and links with a visual patchbay | Use for Linux media routing. Show users compatible sockets, broken links and presets |
| [Node-RED subflows](https://nodered.org/docs/user-guide/editor/workspace/subflows) | A group of steps becomes one reusable node | Closest general model for nested app crafting. Implement this behavior in the existing HIVE recipe format |
| [Blender node groups](https://docs.blender.org/manual/en/latest/interface/controls/nodes/groups.html) and [Asset Browser](https://docs.blender.org/manual/en/latest/editors/asset_browser.html) | Parameterized groups with selected controls and browsable assets | Expose a few useful controls on the front of each part. Allow advanced users inside |
| [GEGL](https://www.gegl.org/operation-api.html) and [ComfyUI subgraphs](https://docs.comfy.org/zh/interface/features/subgraph) | Image operations and reusable groups of model-driven operations | Start Poseidon with conventional operations. Load model workflows when the recipe requires them |
| [Nix shell environments](https://nix.dev/tutorials/first-steps/declarative-shell) | Reproducible tool environments | Optional provider for difficult dependency combinations. Preserve existing working tools |
| [Flatpak portals](https://docs.flatpak.org/en/latest/sandbox-permissions.html) | User-mediated access to files and other resources | Prefer scoped access when a packaged app needs one input or destination |

**First technical choice.** Keep the existing Linux desktop and HIVE runner. Build the Forge and map inside the existing Genie surface. Add a thin desktop panel only if needed. A new compositor, a second workflow scheduler and a full game engine would each add work before proving that a single app can be built, taken apart and reused.

## 3 • The Forge crafting menu

The default view answers three questions. What do I own? What can I make right now? What one additional part would unlock the most useful recipes?

| Area | Interaction |
|---|---|
| Inventory | Search by outcome like “remove background.” Toggle Ready here, Ready on another device, One part missing, Needs permission, Untested or Incompatible. Show which installed program provides each operation |
| Workbench | Drop a part or describe an outcome. Compatible sockets light up. Hover a blocked connection for the exact mismatch. Offer a converter with its cost and potential quality loss |
| Recipe book | Rank by requested outcome, verified compatibility, local availability and measured cost. Preview the result, prerequisites and alternate providers |
| Inspector | Show source program, version, example input and output, dependencies, resource measurements, license, permissions, tests and every recipe using this part |
| Finished apps | Launch, open inside, duplicate, replace one part, compare versions, restore or promote a group into the inventory |

**Flip the search direction.** Selecting a transparent image should show what can consume it. Selecting a desired output should work backward to show possible routes. Selecting one installed tool should reveal every verified operation it exposes. A beginner can stay in recipe view. Experts can wire individual ports.

### What counts as a piece

| Layer | Example | Rule |
|---|---|---|
| Provider | Blender, GEGL, a local model server | Record once. One installation can supply many operations |
| Base operation | Decode an image, frame a mesh, rotate a camera, resize a frame | Smallest useful operation with a supported interface and a test |
| Adapter | Convert pixel format or bridge a CLI to a typed input | Expose hidden conversions and temporary storage costs |
| Reusable assembly | Transparent turntable, thumbnail maker | Collapse a tested graph. Declare public inputs, outputs and adjustable controls |
| App | Product preview studio | Combine assemblies with layout, saved settings, permissions and launch behavior |
| Workspace | 3D studio profile | Choose active apps, hardware priorities and layout without changing recipes |

Treat input controls, previews, validators, progress displays and exporters as reusable parts too. A slider can control camera speed or image contrast through different bindings. A miniature journey can display a render queue or a code build.

**Disassembly has limits.** Expand authored recipes losslessly. For other software, inspect supported libraries, plugins, commands, APIs and file formats. If a tool exposes only a whole application, show it as a sealed tile with its actual inputs and outputs. Keep it usable. Do not promise access to proprietary internals or split every private function into its own service.

### Proposed card for one operation

```yaml
id: image.resize
version: 1
owner_role: image
provider: gegl-adapter
input: {image: rgba_pixels}
output: {image: rgba_pixels}
controls: [width, height, filter]
requires: [read_selected_input]
effects: []
pause: between_items
verification: [dimensions_match, alpha_preserved]
measurements: null
```

Illustrative contract only. Store exact provider version, executable or package identity, units, formats, hardware, test receipt and provenance in the registry. Keep unavailable costs unknown. An app stores pinned references and overrides. Shared parts stay shared. Editing offers **change this copy** or **publish a new version** with a list of affected recipes. A recipe never inherits a new permission silently.

### Hephaestus receives the work order

1. Capture desired result, inputs, destination, acceptance checks and constraints. Immediately create a cheap visual plan from those fields.
2. Query the local registry. Validate candidate providers with harmless fixtures. Identify ready paths and missing sockets.
3. Prefer a working recipe, then a small substitution, then an existing adapter, then a new reusable operation. Compare like-for-like output quality and resource demand.
4. Present the shortest verified route and one meaningful alternative. Explain the difference in the user’s terms. Keep cloud use and downloads visible.
5. Run in an isolated work area. Save artifacts by revision. Validate each boundary and the finished result. Preserve the previous working app.
6. Publish the recipe locally, with controls, tests, provenance, rollback and a display template. Index newly proven parts for the next work order.

## 4 • One character per skill tree

Hephaestus owns app construction and work orders. Poseidon owns images. The remaining names are provisional. Give every tree one visible owner and keep stable internal role IDs so a rename changes neither history nor permissions. Characters can share underlying tools and models.

| Character | Tree | Example branches |
|---|---|---|
| Hephaestus | Crafting and integration | Adapters, app composition, packaging, repair |
| Poseidon | Images | Color, masks, restoration, generation, export |
| Daedalus | 3D design | Modeling, materials, rigging, simulation, rendering |
| Athena | Planning and verification | Dependencies, tests, comparison, regression checks |
| Hermes | Device coordination | Handoff, synchronization, notifications, remote display |
| Apollo | Sound and speech | Transcription, voice, mixing, alignment |

### Poseidon can be level 1 and 50% complete

A sample character sheet could read **Poseidon • Affinity 1 • 12 of 24 skills verified • 7 learning cycles • 2 retained improvements**. These are illustrative values. A highly capable installation can still know very little about its owner.

| Measure | What changes it |
|---|---|
| Skill coverage | Distinct verified skills divided by the versioned tree total. Alternate providers do not inflate the count. Mark unavailable, installed, verified and currently ready separately |
| Affinity level | Evidence that the character learned preferences and retained them on fresh work. Show examples, allow corrections and let the owner reset personalization |
| Learning cycles | Count completed evaluations per branch. Show attempted, rejected, retained and rolled-back changes separately. Identify whether the change was a preference, recipe, router or model update |
| Current capacity | What can run now under measured load, with a date and hardware profile |
| Tested ceiling | Best result demonstrated for that workload in the focused profile. Show untested possibilities separately |

Proposed affinity ladder for user testing. **1** defaults. **2** one confirmed preference reused successfully. **3** reliable reuse across three distinct projects. **4** separate preferences retained for two contexts without mixing them. **5** passes a later retention check after an update. Show the next criterion. Repeating one task, waiting longer or burning tokens earns nothing. A changed preference supersedes the old one.

## 5 • The roguelite map is the build history

Use stable tiles for project regions. Each run is a route across the dependency graph. Branches represent genuine alternatives or parallel work. Cleared tiles retain tested recipes and evidence. A failed attempt leaves its route available for inspection. A new attempt inherits compatible verified work. Never randomize the location of a familiar tool or discard real user work for gameplay.

**Boss encounters** are meaningful unresolved gates. A transparent render that loses alpha has three visible checks — renderer, encoder and reopened file. Show “2 of 3 checks passed” and identify which failed. A repair can invalidate an earlier check. Victory requires fresh evidence. Optional action art can show Hephaestus repairing a shattered lens while Poseidon restores the background. The caption states the real operation.

### Zoom from adventure to execution

| Depth | What the user sees |
|---|---|
| 0 • Minimap | Active characters, project regions, blocked routes, urgent decisions and last update |
| 1 • Campaign | HIVE sections, development milestones, stages, parallel branches, progress bars and learning-cycle counts |
| 2 • Scene | Switch between the physical object or output preview and an original illustrated adventure depicting the work |
| 3 • Work order | T3-style task thread, current action, responsible model or tool, elapsed time, acceptance checks and artifacts |
| 4 • Execution | Tool calls, redacted arguments, results, tests and resource usage aligned on one timeline |
| 5 • Code | File, live patch when emitted, applied diff, revision and test result. Distinguish proposed code from written code |
| 6 • Output stream | Visible generated output with actual token IDs and timestamps when supplied. Label text chunks as chunks. Show aggregate counts when that is all the provider exposes |

Keep run, task, attempt, selected artifact and time cursor across every zoom. Return to the same location after inspecting code. No invented token timings or claims to show private model reasoning. Local-only developer details stay off shared displays by default.

### Every load becomes a journey

| Actual event | Visual treatment | Honest progress |
|---|---|---|
| Waiting for a worker | Character waits at a gate with the reason visible | Queue position only when known |
| Downloading a model | Ferry carries segments across water | Verified or received bytes against known total, then a separate integrity check |
| Loading weights | Workshop lights turn on as stages report ready | Use reported stages. Unknown duration gets an animated wait and elapsed time |
| Generating text | A path extends as visible output arrives | Tokens emitted or chunks received. A maximum token limit is not a completion estimate |
| Rendering | The object assembles from real frames or tiles | Completed units over actual total, followed by encoding and reopening |
| Verifying or retrying | A checkpoint, then a fork on failure | Passed checks, failed check, attempt number and remaining known work |

Start with prebuilt ASCII shapes and event-driven poses. Once the work order exists, select a setting, character, tool and obstacle from reusable templates. Prefer actual thumbnails or model previews. Optional generated key art runs only with spare capacity, uses sanitized descriptions and is cached by scene. Never keep the user waiting for art. Label planned, illustrative, simulated, live and verified views. Skip the scene for instant work. Provide reduced motion and a plain list with identical controls.

## 6 • The same minimap everywhere

Publish a compact snapshot and ordered changes from the existing HIVE ledger. Include project, task, parent, attempt, character, device alias, state, blocker, urgency, progress units, event sequence and timestamp. Omit code, prompts, filenames and private images from glance views. Reconcile gaps with a new snapshot. Show last-known state and its age when disconnected.

| Device | Default view | First interaction |
|---|---|---|
| Watch | Character icon, active count, blocker count and age | Open the most important issue or hand it to the phone |
| Phone | Condensed route with a bottom sheet for the selected tile | Inspect the blocker, compare options or continue on desktop |
| Laptop or desktop | Persistent corner map, full campaign and deep zoom | Pin workers, inspect code, change a draft or open the Forge |
| TV or secondary display | Large status tiles and share-safe scenes | Navigate with directional focus. Pair a phone for private details |

Use a paired, authenticated read-only feed first. Separate any later control permissions. Never stream a desktop video just to display counts. [Wear OS tiles](https://developer.android.com/training/wearables/tiles/update) and [Apple widgets](https://developer.apple.com/documentation/widgetkit/keeping-a-widget-up-to-date/) have platform-managed refresh behavior. Use timestamped snapshots on passive surfaces and faster updates in a foreground client where supported.

### Hold the blob for one second

Default to six stable directions, clockwise from the top. **Map, Forge, Skills, Resources, Work orders, Controls.** The eight-direction preset adds **Inventory** and **Replay**. Choose a layout explicitly and keep its directions stable. A light ring fills during the hold. Drag to highlight, release to select, return to center to cancel. Provide a visible menu button, keyboard shortcut and D-pad mode. Avoid triggering the hold when dragging the blob. The Controls wedge opens available actions and explains unavailable ones.

## 7 • Tactical Pause must preserve the work

| Label | Required behavior |
|---|---|
| Freeze view | Stops display updates only. A visible counter says work continues |
| Hold new tasks | Prevents dispatch. Current work continues to completion |
| Pause after this step | Finish the active atomic operation, commit a checkpoint and wait before the next step |
| Tactical Pause | The backend acknowledges suspension of the selected operation with resumable state intact. Show scope and any resources it still holds |
| Stop | Interrupts work. Explain whether the user can restart from a previous checkpoint |

[LM Studio documents cancellation](https://lmstudio.ai/docs/typescript/llm-prediction/cancelling-predictions) as ending generation. Do not map that operation to pause. [vLLM’s engine protocol](https://docs.vllm.ai/en/stable/api/vllm/engine/protocol/) distinguishes abort, wait and keep. The default is abort. A backend supporting keep is a test candidate. Check whether it affects the whole engine and other users. No runtime switch is required for this design.

**Proof before enabling.** Test a deterministic generation against an uninterrupted control, suspend halfway, confirm no output advances after acknowledgment, resume the same request and compare the full visible sequence. Exercise tool calls, timeouts and reconnects. Verify no duplicate writes or dropped output. For a multi-worker run, every involved operation must acknowledge safe suspension before the whole run can say paused. A mixed result lists exactly what continues. Never imply that a process freeze protects an external transaction or that a paused model releases VRAM.

## 8 • Specialize the machine for one tree

Select Daedalus and open **What can this PC do if I give 3D work priority?** Compare ordinary desktop, focused 3D and highest tested 3D profiles on the same scene. On the stated RTX 5070 Ti with 16 GiB VRAM and 64 GiB RAM, measure available headroom first. Never advertise all installed VRAM as available.

1. Save workspace state. Identify unsaved work, active recordings, live calls, system services and MOM Inc dependencies. Preserve them. List competing processes with measured costs.
2. Preview changes. Hide unrelated launchers, defer optional jobs, unload eligible idle models and close only opted-in, restorable apps. Preserve installed software. Removing dormant packages mainly recovers disk space.
3. Use [systemd resource controls](https://www.freedesktop.org/software/systemd/man/latest/systemd.resource-control.html) for appropriate CPU, memory and I/O priorities. Use [NVIDIA telemetry](https://docs.nvidia.com/deploy/nvidia-smi/index.html) and application controls for GPU use. CPU weighting cannot reserve VRAM.
4. Measure viewport frame time, render time, peak VRAM, RAM pressure, disk activity and output quality. Repeat a fixed scene at increasing complexity. Show the largest tested success, first failure and settings. A single maximum percentage would obscure the tradeoffs.
5. Restore the prior workspace and priorities on exit or recover from a saved change journal after failure. A separately built minimal 3D boot profile is an optional later product for users who want unrelated software absent.

Draw memory as capacity bars with used, available and unknown portions. Draw compute utilization and thermal trends as time series. Tap a segment to reveal its owner, measured cost and reversible options. Show before and after measurements alongside estimates. Disable decorative image generation during peak 3D work.

## 9 • Implementation order for a future build

| Order | Deliverable | Pass condition |
|---|---|---|
| 1 | Inspect existing HIVE registry, StarNet version, ASCII source, event ledger and installed providers | Every inventory claim links to discovery and a test or is marked unverified |
| 2 | Hephaestus Forge with one Poseidon image recipe | Build a resize-and-export app, turn it into a reusable tile, create a batch app, replace one operation and restore the first version |
| 3 | One real run across map, adventure, thread, diff and output | A failed check appears at every relevant zoom level. Replay performs zero writes and makes zero model calls |
| 4 | Radial controls and paired phone or watch snapshots | One-second hold works, center cancels, stale devices show age and private data stays local |
| 5 | Character sheets and focused 3D profile | Demonstrate level 1 with 50% coverage. Show measured resource changes and successful restoration |
| 6 | Backend-specific pause and optional scenes | Unsupported operations never claim pause. Visually rich mode can be disabled without losing any command |

Keep the earlier proposed desktop targets of 30 active fps, p95 visual CPU under 3 ms, input response under 100 ms and incremental base-shell RAM and VRAM each under 32 MiB. Measure optional panels and image generation separately under OBS and inference. These targets remain unverified.

**Context and cost controls.** Give each build worker one role, work order, selected registry entries, relevant diff, acceptance test and output path. Cap each call at 4,000 input and 800 output tokens or the smaller runtime limit. Reserve 250 output tokens for the rolling handoff covering changes, evidence, blocker and next action. Retrieve only the affected branch on continuation. Track fresh, cached and generated tokens separately, plus tokens per verified reusable operation and the fraction of subsequent work orders solved by reuse. Mark missing counts unknown. No model calls for animation frames, minimap updates, gesture handling or replay.

**Product test.** Give someone an app they have never seen. Can they discover what it is made of, change one part, make a second useful app and explain what HIVE is doing while it works? That is the first milestone worth demonstrating.
