# World Tree 3D Environment — Architecture & Multi-Agent Boundary

Work order: `HX-WORLDTREE-ENV-20261225` (branch `hx/worldtree-env-1225`, branched from `hx/f21-w1-1220` at `67b0c68`).

This document delivers the architectural layout, Three.js scene graph, 13-zone ↔ 24-god mapping, dual-theme swapping strategy (**Arcane / Organic** vs **Steampunk / Clockwork**), `CharacterDiorama` 2.5D/3D pipeline, and collision-free integration boundaries across active HexGenieOS branches.

## 1. File Ownership & Folder Structure

```text
client/
  build.mjs                  # Embeds SHA-256-verified *_scenes.jpg boards (local launch)
  shell.html                 # Top bar buttons: Theme toggle (V), Zones inspector (G)
  world.css                  # Dual-theme tokens (body[data-theme="steampunk"]) + zone UI
  src/world/
    zones.js                 # Pure config: 5 strata + spine, 13 zones, 15 connectors, 24-god seats
    themes.js                # Pure config: Arcane & Steampunk palettes, lighting, sky/fog, storage
    diorama.js               # Reusable CharacterDiorama (curved 2.5D backplate + foreground socket)
    landmarks.js             # Shared theme materials + 13 stylized dual-theme zone platforms
    connectors.js            # Spiral staircase, branch walkways, pulsing conduits, pooled orbs
    realms/
      index.js               # Level 1 Realm backdrop decorators (strictly r >= 9.05)
    stage.js                 # Adds in-place setPlaceSky() (no shader/context recreation)
    tree.js                  # Level 0 World Tree skeleton, 13 zones, 24 gods, spline camera, pick/hover
    realm.js                 # Level 1 god realm + panoramic CharacterDiorama wall outside r = 9.05
    stage2d.js               # WebGL2 fallback respecting theme palette & 24-god hitbox contract
    panels.js                # Zones inspector + Realm Character Backdrop switcher + Menu theme toggle
    main.js                  # Wiring: theme persistence, zone focus/actions, hover cursor, view cmds
  test/
    world.test.js            # Existing 19 unit tests (unchanged contract)
    worldtree-env.test.js    # Zone/theme/diorama/landmark/connector/realm clearance tests
docs/
  WORLD_TREE_3D_ENVIRONMENT.md
```

### Sibling Worktree Boundaries (Zero Merge Conflicts)
- **`hx/genie-flow-1225`**: owns `scaffold/interface/genesis/` (ASCII Genie, FX choreography, `spatial/room-contract.mjs`, seeded `spatial/god-rooms/index.mjs`). Does not touch `client/`.
- **`hx/competitive-1225`**: owns `scaffold/v4_*`, `scaffold/coordinator/`, `scaffold/interface/genesis/{main,places,coordinator-client}.mjs`, additive `arena/build-arena.mjs`. Does not touch `client/`.
- **`hx/mesh-v4-wave3-1225`**: owns `os-image/`, `scaffold/coordinator/server.py`, `scaffold/interface/genesis/focus11-panels.mjs`, `scaffold/v4_runtime/`. Does not touch `client/`.
- **This lane (`hx/worldtree-env-1225`)**: owns `client/**` and `docs/WORLD_TREE_3D_ENVIRONMENT.md` only. Reads `scaffold/interface/genesis/spatial/boards/*.jpg`, `boards/inventory.json`, and `boards.mjs` read-only. Future Home Room integration will plug into `spatial/god-rooms/` once `room-contract.mjs` lands on trunk.

## 2. Three.js Scene Graph Hierarchy

### Level 0 (`tree.js` — World Tree Overview)
```text
Scene ("tree")
├── sky (ShaderMaterial dome; updated in-place via setPlaceSky)
├── sun (DirectionalLight, shadow caster when !lean) + sun.target
├── fill (HemisphereLight)
├── accentLights (EXACTLY 3 fixed PointLights — constant light count across themes)
│   ├── crownLight (Y = 23.0)
│   ├── spineLight (Y = 10.2, Z = 4.2)
│   └── coreLight  (Y = -2.2, Z = 3.5)
├── skeletonGroup
│   ├── centralTrunk & flaredRootArches & canopyBranches
│   ├── earthCutaway & coastalWaterBasin (Y = 0)
│   ├── leaves (InstancedMesh foliage, re-tinted per theme)
│   ├── arcaneOnlyGroup (celestial stars & drifting wisps)
│   └── steampunkOnlyGroup (floating airships & sky exhaust plumes)
├── connectorsGroup (connectors.js)
│   ├── spiralStaircase (Y = 0.2..18.5 around trunk spine)
│   ├── branchWalkways (spine ↔ zone deck structural bridges)
│   ├── conduits (15 TubeGeometry splines color-coded by flow kind)
│   └── conduitOrbs (InstancedMesh pool <= 96 travelling pulses)
├── zonesGroup (landmarks.js — 13 zone platforms)
│   └── zone_<id> (Group)
│       ├── deck (arcaneOnly island crust + steampunkOnly brass/iron gallery)
│       ├── selectionRings (hoverRing, activeRing)
│       ├── hitMesh (invisible raycast volume, userData.zone = id)
│       ├── diorama_<primaryGod> (CharacterDiorama curved backplate + frame + foreground socket)
│       └── heroLandmarks (shared + arcaneOnly + steampunkOnly animated props)
├── godsGroup (24 Pantheon GLB avatars placed at SEATS[god] from zones.js)
├── halos & godHits (userData.god = id)
└── parcelFx (active handoff boxes + sparks pool)
```

### Level 1 (`realm.js` — God Realm)
God stands at `(0, 0, 0)`, job slabs sit at radius `5.0`, columns at radius `8.3` (cap corners to `8.8`), camera orbits at `9.5..17`. All new `CharacterDiorama` backdrop and peripheral zone accents added by `realms/index.js` live strictly at **`r >= 9.05`** behind the god (`-Z`) with `THREE.BackSide` culling so slab picking, camera orbiting behind the god, and existing methods (`list`, `pick`, `tags`, `dive`, `back`, `update`) remain untouched.

## 3. 13-Zone ↔ 24-God Mapping Across 5 Strata + Central Spine

| Stratum | Elevation | Zone ID | Zone Title | Mapped Gods | Default Scene | Primary Hook |
| :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| Canopy (Crown) | `Y = +4` | `hive_ai` | Hive AI | `genie`, `zeus`, `prometheus` | 4 | `pulse_crown` |
| Central Spine | `Y = -1..+4` | `file_system` | File System | `poseidon` | 4 | `cycle_lift` |
| Upper Left | `Y = +3` | `creative` | Creative | `golem`, `daedalus`, `loki` | 9 | `cycle_canvas` |
| Upper Right | `Y = +3` | `browser` | Browser | `merlin`, `thoth` | 7 | `spin_armillary` |
| Mid-Upper Left | `Y = +2` | `notes` | Notes & Documents | `brigid`, `ganesh` | 4 | `pulse_archive` |
| Mid-Upper Right | `Y = +2` | `telemetry` | System Telemetry | `atlas`, `hera` | 4 | `surge_telemetry` |
| Mid-Lower Left | `Y = +1` | `security` | Security | `cerberus`, `anubis` | 5 | `toggle_vault` |
| Mid-Lower Right | `Y = +1` | `arcade` | Arcade | `pele`, `athena` | 4 | `spin_arcade` |
| Ground Left | `Y = 0` | `sound` | Sound & Audio | `apollo` | 4 | `chime_sound` |
| Ground Right | `Y = 0` | `comms` | Communications | `hermes`, `iris` | 10 | `flash_lighthouse` |
| Roots Left | `Y = -1` | `backup` | Backup | `odin` | 6 | `pulse_backup` |
| Roots Center | `Y = -1` | `kernel` | Kernel | `gaia` | 5 | `pulse_kernel` |
| Roots Right | `Y = -1` | `terminal` | Terminal | `hephaestus`, `sun_wukong` | 3 | `strike_forge` |

All 24 gods from `scaffold/interface/genesis/arena/roster.mjs` appear exactly once (`validateWorldTreeConfig(GODS)`).

## 4. Dual-Theme Swap & Performance Strategy
- **Zero shader recompilation on theme swap:** `createThemeMaterials()` allocates one shared palette of PBR/emissive materials. Switching between `arcane` and `steampunk` mutates material properties, sky/fog/sun/hemisphere lighting (`setPlaceSky`, `applyPlaceLighting`), foliage tint, and `visible` flags on `arcaneOnly` / `steampunkOnly` sub-groups in O(1), and re-bakes environment reflections.
- **Constant light count in Level 0:** Fixed at 1 `HemisphereLight`, 1 `DirectionalLight`, and 3 accent `PointLight`s. Individual zone accents glow via emissive surfaces feeding `post.mjs` bloom.
- **Verified offline art:** `client/build.mjs` embeds all 24 `*_scenes.jpg` boards matching `usage === 'local launch'` in `boards/inventory.json` (SHA-256 + byte-length + JPEG SOI check), preserving Loki's redesign hold.
- **Honest telemetry & traffic:** Missing telemetry hides/parks gauge needles at 0% instead of fabricating readings; conduit orbs animate only for active jobs, live telemetry (`telemetryLive`), or explicit `pulse()` events (handoffs / visual previews).
- **Calm / memory-pressure compatibility:** When `frozen === true` (`CRITICAL` VRAM governor), zone animations, conduit orbs, waterwheel/gear rotation, and steam puffs halt immediately.
- **2D fallback parity:** `stage2d.js` reads `snap.theme` while preserving its exact 24-god zero-overlap hitbox geometry.

## 5. CharacterDiorama Pipeline
`createCharacterDiorama(THREE, options)` mounts a god's cropped `*_scenes.jpg` panel (excluding the printed caption band via `boards.mjs` `uv` rectangles, centre-cropped via `computeAspectCrop()` to match the curved wall's aspect ratio with zero distortion) onto a curved cylindrical arc (`u` flipped left-to-right when viewed from `+Z`, `THREE.BackSide` culled from behind) with matching emissive glow, a sculpted frame arch, a `foreground` `THREE.Group` socket for 3–5 hero 3D props, and an optional localized `PointLight` (enabled in Level 1 Realms, disabled in Level 0 overview). Before image decode completes—or when a template is absent in headless unit tests—it paints a stylized procedural placeholder so framing stays legible.
