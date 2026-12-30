# World Tree and Box World

One page, three zoom levels over one real queue, and a base of blocks to live in. Runs on this PC only: nothing is fetched, nothing is sent out.

## Sandbox effects

Open [Box World](http://127.0.0.1:8765/?sandbox=1), or press **H** on the World Tree. **F7** opens [Effects](src/world/suite/README.md). Standard, ASCII Multi-Scale, Ripped Paper, 3D Pixel Art and Hybrid Mask all use the same scene. Symbols starts with fine strokes shaped by light, depth and texture. Set **Material pattern mix** to zero and uncheck **Fine symbols** for the classic grid. Raising the mix enables surface patterns. Gameplay switches start off. **Gore physics → Monsters & NPCs** enables local character hits and dismemberment. **Spawn dummy** switches to the practice target and local HIVE relay. **All off** clears it. To try the standalone village, run `node client/tools/build-spellcraft.mjs` and open `client/Spellcraft.local.html`.

### Creature motion and HAUNT

The Sandbox loads the existing 46 enemies and 30 coach and herd bodies. Thirty-six enemies use weight transfers from HAUNT v49, including the Pack Stalker's fitted 52-joint skeleton. The remaining ten use shape-specific rigs. Training, attacks, flight, knockback and guarding follow gameplay time. A fracture takes a snapshot of the current pose. Each actor owns its skeleton even when another actor shares its geometry.

To share dummy impacts with HAUNT on the same computer, start Case File, open F7 → Gore physics → Spawn dummy → Pair with HAUNT and enter the local console code. A live round enables effects. The dummy uses one relay at a time. Clear & stop or Monsters & NPCs disconnects it. The owner OS includes the Android companion for transfer to a phone. Hosting a round requires a separate running Case File host.

The committed weights are enough for offline builds. After changing a source mesh, run `client/tools/fit-actors.py <path-to-Resources/Monsters>` with GameRig's Python environment. Commit the manifest and binary together. The builder verifies both the weights and the source LOD hashes. Use `node --test client/test/actor-rig.test.js` and `node client/test/actor-gore.e2e.mjs` to check the poses and fractures.

## Run it

    # 1. the telemetry service (it also serves the page and keeps the base)
    D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe services/telemetry_daemon.py
    # 2. open http://127.0.0.1:8765/

With HIVE: start the Coordinator as usual and open `/world` there, or Home Room > Places > World Tree. The Coordinator's own port is 8765 too, so the service moves to 8766 when it finds that taken; the page looks there.

Build the page again after a change (writes `client/WorldTree.local.html`, about 132 MB, generated locally):

    CITY_ROOT=D:/hive-work/city-pin-b42edd3 node client/build.mjs        # --check compares

Tests:

    python -m pytest services
    cd client; node --test test/*.test.js

## What is what

| File | What |
|---|---|
| `services/telemetry_daemon.py` | once a second: graphics memory, load, heat, free memory, processor, disk. Governor NORMAL below 75 %, PRESSURE to 85 %, CRITICAL above. Reads and saves `boxworld_state.json` (in `%LOCALAPPDATA%/HexGenieOS`, `--state` for another place) with the version before it beside it |
| `src/input/combatTracker.js` | head lean from the 3D matrix (`YXZ`), 3° dead zone, 15° roll limit, 0.6 s palm, stance gate, 25° lock, orbit past 10°, time scale 0.05 to 1 |
| `src/world/jobs.js` | the one queue: workshop orders (this processor, in a worker) and HIVE tasks. No clock finishes anything |
| `townie.js`, `crew.js` | the six states, and the bodies that walk them |
| `room.js`, `plans.js`, `base.js`, `blocks3d.js` | the base as data and commands with undo; what an order lays; how it is drawn |
| `tree.js`, `realm.js`, `gods.js` | level 0 and level 1 |
| `panels.js` | receipts, workshop, console, level 2 (log, events, tree diff, scene commands) |
| `genie/menus.js` | what the Genie's ring holds here. He himself is the shared `scaffold/interface/genesis/genie/` |
| `stage2d.js` | the whole world in characters, for a browser without 3D |
| `foes.js`, `player.js` | glitch and Kraken; walking, aiming, circling |
| `keeper.js` | saves one at a time, asks when two windows went different ways |
| `link.js`, `stage.js`, `main.js` | the socket, the picture, and the wiring |

## Good to know

- **Head lean** uses `face_landmarker.task` (MediaPipe, Google, Apache-2.0) in `client/models/`, checked against `face-lock.json`. The file is not in git; the address it came from is in the lock. A build without it still has fists, guard and palm, and Z and X lean.
- The camera models run in a worker of their own, on the processor. No picture leaves the page.
- Handoffs are written lines. There are no recorded voices in this build.
- "Tree diff" is the change in the tree of the world. HIVE publishes no code diffs or token streams; the Events tab shows every raw event it does publish.
- PRESSURE stops drawing the movement of distant workers and CRITICAL stops everything but the fight. Their jobs go on. This eases the load; it hands no memory back.
- The room before the last save is `boxworld_state.previous.json`. A damaged file is never written over: it is kept as `boxworld_state.broken-<time>.json`, and the page says so.
- The service counts the driver's own reserve as used, so it reads about 0.3 GB above `nvidia-smi`.
- A finished piece of furniture is kept in the browser. Another browser builds it again from its seed, bit for bit the same.
