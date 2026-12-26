# Home Room

Open `Pantheon.local.html` in a desktop browser from the Genesis directory. The room is an optional single-file build. The normal desk, desktop Notes build and website do not receive the boards or 3D packs. The Debian kiosk is the one exception (owner decision 22 Dec): the OS image ships this exact build, with its placeholder art (the 24 guide packs), as `HomeRoom.html`, the page the kiosk loads. `node build.mjs --spatial` also writes `spatial/kiosk-room.pin.json`; the image packager refuses a `Pantheon.local.html` that differs from the pin, or a source file that differs from the hash the pin records for it, and `--spatial --check` verifies both. Otherwise keep the room and its embedded art local.

## Using the room

- Drag the 3D or 2.5D stage, or focus the canvas and use the arrow keys. Home recenters it. Select a marker to visit the World tree or Notes, look at the relic, or move in on the guide. Full room pulls back.
- All places lists 14 places and 9 child domains when the complete catalog is available. The first click opens the list and the second selects a destination. Follow the explicitly labelled tool link to enter the existing desk panel.
- The guide's name opens the 24-person roster. The scene strip opens that guide's ten scenes and objects. Change the expression, or choose Play poses to see one sequence and return to the selected pose. Calm and reduced motion expose Next pose.
- In 3D, Show task lets the guide do his work twice while his item throws its light. Hand over asks who receives, then the two meet, a parcel of light passes between their hands, and the receiver becomes the selected guide. Both are demonstrations: a line on the stage says that no job is running, nothing is started or moved, and End demo, Stop, a dialog, the World tree, another style or leaving ends them at once. With calm or reduced motion, Show task is unavailable and Hand over simply switches the guide. The other styles hide both.
- View scene opens the selected panorama on a rotating 3D drum, on separate 2.5D plates, or as a still page. Choose a neighboring strip, or use the previous and next scene buttons. Switch view styles without losing the frame. Full room returns to the hub.
- Extreme ASCII offers Engraved, ASCII, Braille and Mosaic. Tap a cell to read its actual code point and grid position. Use arrows to step through cells. Escape closes the lens first. Save .txt exports the same view as printable ASCII with line breaks. The mixed Unicode display stays in the app.
- With the stage focused, `-` zooms out toward the World tree and `+` (or `=`) zooms back in. The mouse wheel does the same, one level at a time, only while the stage has focus. The Pause, BrowserStop and MediaStop keys press Stop. These keys go through the `spatial/input.mjs` stream, which can only move the view; anything with an effect becomes a counted Proposal and is sent nowhere. Camera sensors (`spatial/input-camera.mjs`) are not connected to the room.
- Stop interrupts motion and the original Genesis Stop path. Resume view releases the local display latch. It cannot restart a job. The latch survives panel re-entry and a same-tab reload where session storage is available.
- F2, or a tap on the floating Genie, opens his ring over whatever is on: this screen, every page, the other screens, Stop. Escape closes it. Escape returns to the desk (on the OS kiosk, where the adapter marks the document, Escape, F2 from the menu, the Home key and `home` return to the Home Room instead). The Home Room button and `room`, `pantheon`, `world tree` or `ascii` commands enter the room. Inside it, use `places`, `notes`, `room home`, `P04` or `D05`. Open `Pantheon.local.html#desk` to start at the desk.
- The offline view keeps guide, pose, scene, label and display choices in tab session storage when available. A reload restores them at Home. Fresh independent tabs start with Poseidon. The connected room never reads or writes those choices to browser storage. Stop has a separate tab latch.

## The hub (H1c)

`hub.mjs` is the room's hub as data: the plain "All places" list (`plainList`, which the list dialog draws), the per-panel truth words, the hub geometry with its safe reading area, and the table of equivalent ways to reach each view command. Every panel is labelled `Live`, `Fixture` or `Unavailable`: the map status, stage, guide, scene strip, workspace panel and god-slice label each carry `data-panel` and `data-panel-truth`. Offline, nothing is live. The god slice, stage and drawings are local fixtures even when the map is connected. The reading band is the top 16% of the stage (at least 72 px): the god slice and the markers stay below it. `actor-clock.mjs` steps only the animated guide; an actor frame does not redo the marker pass, and after the pose window nothing is scheduled.

`hub.browser.test.mjs` reaches every plain-list command and every typed command with the keyboard alone, with effects off and no 3D. Its opt-in measurements run with `HG_MEASURE=1 node --test --test-concurrency=1 spatial/hub.browser.test.mjs`. They print the idle CPU over 60 s and the key-to-frame time in headless software Chrome. Those numbers are not the desktop or kiosk gates.

## The workspace (H3)

`workspace.mjs` holds the wait states of the Z3 view as data. The room OBSERVES observations of the types `utterance_end`, `launch`, `surface`, `surface_failed`, `stop_watching`. The product page has NO entry point for them: `createHomeRoom` takes an `observeSink` option that only its caller can pass (the product entry passes none; `workspace.browser.test.mjs` loads a test copy of the built page whose one `createHomeRoom` call passes a sink), so no page script or page global can switch an observe entry on, and whatever arrives through it is unverified. No authenticated source exists yet (the H1a kiosk bridge is not wired to this); the one place it will supply verified observations is `observeVerified` in `room.mjs`, and nothing calls it. The room only observes. It never launches, places a window or sends a request, and the only things the observation changes are a note under the stage and its label. Two triggers, from S:88/338/339: an utterance ending shows feedback at once and lasts until the surface arrives (S gives it no timeout); a cold launch shows nothing for the first 800 ms, a corridor note after that, a "stop watching" chip at 4 s and an abort at 10 s (a surface later than that is recorded as late and never shown as ready). The note is shown in the Z3 view only. Its label is `Fixture` for every observation that did not arrive through the verified channel (a `source: 'harness'` field, or any other field in the event, proves nothing), and `Live` only for a verified observation, while connected, after the surface was actually seen. Today nothing is verified, so nothing is Live. The "Back to <place>" button is hidden when no place is remembered, when the remembered place left the world and while the room is stopped; it is listed in `tree-layout.mjs` `HISTORY_COMMANDS`, outside the reachability bound (its target is the user's own cursor, which the reducer state does not carry). One timer is set for the next threshold, never a frame loop; it stops when the wait ends, when the room closes and while the tab is hidden. Z3 keeps its cursor: after Z3 -> Z2 the Home Room offers a "Back to <place>" button that returns to the same place or domain (`+` from the Home Room still stays there).

`roleIdentity` is a display identity for a role. The interface `RoleId` stays the closed six-literal union (`scene.mjs` still rejects any other role); a role that is not one of the six renders as "Unknown role" and the raw value is never echoed.

## Guides on the stage

`staging.mjs` says who stands where at each moment: the change of guide (about 4 s), the task (two loops) and the hand over (about 12 s, depending on the two tasks). It is arithmetic over elapsed time with no timers and no Three.js, so `staging.test.mjs` can check that nobody walks through the furniture or each other. `space.mjs` poses the cast from it and `stage.mjs` remains the only scheduler. `prop-fx.mjs` draws the light of the items, the parcel and the motes over the pedestal from one pooled geometry. At most two 3D packs are held: a new choice drops the one leaving before the next is opened, and quick clicking opens only the first and the last. The room stays about the old guide until the new one has his pedestal, then name, portrait, scene, markers and `data-guide` change in one step; meanwhile `data-coming` and the guide counter name the one who is coming, and any other command settles the choice at once. The verified god slice opens its own copy of the pack only when nobody is walking. The work clips, hit times and hand positions come from the packs through `pack.mjs`.

When the packs change, run `node spatial/bake-pack-art.mjs` before the build. The build asks for it if the baked pictures are out of date. `performance.browser.test.mjs` plays all of this in the built page.

## What is connected

The offline map is an export of the same Stage 6 slot catalog. Local map is a snapshot. A connected instance obtains the authorized projection through the existing Genesis coordinator client. For testing, the coordinator test below runs the real server on a temporary loopback port with synthetic labels and an isolated task store. Never hand a token to the view. Map failure removes the authorized list, leaving Home, Stop and an explicit retry. No network access is needed for the file.

The renderer retains one slot while the style changes. The 3D temple has a perspective camera, depth-tested geometry, ray picking, a book, eight carved relics (the other guides show their own 3D item on the pedestal) and a projected branch diagram. Each guide uses a hash-pinned, self-contained, textured GLB in two resolutions, with one item, eleven gestures of their own, each with its own moving face, breathing with a blink, and a walk (`pipelines/pantheon_3d/pack_home.py`). Without a usable GLB, Poseidon falls back to his local sculpture and the others to their board drawing. Hera and Loki are guides without a launch role: they hold no scopes, are absent from RoleRegistry, and their button only opens an existing panel (Controls, Video studio). Loss of WebGL keeps the selection in 2.5D. Restoring the context reuses the same camera.

The 2.5D carrier places poses baked from the six carved rigs, and from the 3D packs of the other 18 guides (`bake-pack-art.mjs`), on separate moving planes. The 2D and dense symbol views use measured panels from the supplied artwork. There are ten drawings per character. The Neutral index has its own rig and baked pose. Flat illustrations reuse the board's Calm drawing and label it accordingly. Scenes are painted backgrounds and object studies. They do not each contain an independent 3D world. The reference-only and held boards in `boards/inventory.json` are excluded from the page. Loki's two original boards are still held for redesign: his expression sheet is photographed from his own 3D design, and his scene sheet reuses panels 2 to 10 with the horned helmet of panel 1 replaced.

The demo in Notes uses a synthetic Orchard Delivery invoice from the existing OCR fixture. Choosing it reads the embedded scan. Opening a panel does not authorize an effect. The scene does not infer emotions, send commands from artwork, activate sensors, run a model, or certify a native kiosk, watch or XR session.

## Rebuild and check

Use the existing pinned City tree with Three.js 0.187.0 and the project Python environment. No dependency installation is part of the build. From `scaffold/interface/genesis` on this workstation use the following commands.

```powershell
$env:CITY_ROOT = 'D:/hive-work/city-pin-b42edd3'
$python = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
node build.mjs --spatial
node build.mjs --spatial --check
node build.mjs --check
python -B spatial/catalog-export.py --check
node spatial/emit-schema.mjs --check
& $python -B spatial/check-contract.py
python ../../../pipelines/pantheon_3d/pack_home.py --check
node spatial/bake-relief.mjs --check
$tests = Get-ChildItem -LiteralPath spatial -File -Filter '*.test.mjs' | ForEach-Object { $_.FullName }
node --test --test-concurrency=1 $tests
```

`HG_ATLAS_HTML` selects a frozen copy for the browser tests. Set `HG_SPATIAL_TEST_DIR` to keep isolated coordinator evidence outside the checkout. The coordinator fixtures disable DBOS and hardware activity. On a busy host `HG_TEST_SERVER_STARTUP_MS` can extend the test server's cold startup allowance from 150000 to at most 600000 ms. This does not change any browser deadlines. The browser tests use Chrome, including a software WebGL path. Hardware timings require separate measurements.

From the repository root, run the deterministic Inspect suite with the same Python interpreter and City pin.

```powershell
& $python -B -m inspect_ai eval evals/spatial_room/task.py --model mockllm/model -T solver=honest --display none --log-format json --log-dir "$env:TEMP/spatial-inspect"
```

The Inspect task calls production JavaScript offline. It tests pack admission through a loader probe. Browser tests cover real decoding, loss and restoration. The scorer binds both generated HTML files, repeats the JavaScript observations and checks value types. Repeat with `-T solver=dummy` and `-T solver=lying` in separate log directories. Both controls must fail every sample. Read the scores and recorded verdict before treating the run as evidence.
