# World Tree 3D Environment — Architecture & Multi-Agent Boundary

Work orders:
- `HX-WORLDTREE-ENV-20261225` (committed on `hx/worldtree-env-1225` at `2cabb37`)
- `HX-WORLDTREE-ROOMS-20261225` (branch `hx/worldtree-env-1225`, branched from `hx/f21-w1-1220` at `67b0c68`)

This document describes the architectural layout, Three.js scene graph, 4-layer room synthesis formula, 13-zone ↔ 24-god mapping, 24 custom Level 1 god rooms, 13 cultural entrances, dual-theme swapping strategy (**Arcane / Organic** vs **Steampunk / Clockwork**), `CharacterDiorama` 2.5D/3D pipeline, optional procedural acoustics, and collision-free integration boundaries across active HexGenieOS branches.

## 1. File Ownership & Folder Structure

```text
client/
  build.mjs                  # Embeds SHA-256-verified *_scenes.jpg boards (local launch)
  shell.html                 # Top bar buttons: Theme toggle (V), Zones inspector (G)
  world.css                  # Dual-theme tokens (body[data-theme="steampunk"]) + zone/realm cards
  src/world/
    zones.js                 # Pure config: 5 strata + spine, 13 zones, 15 connectors, 24-god seats, entrances
    themes.js                # Pure config: Arcane & Steampunk palettes, lighting, sky/fog, storage
    god-interaction.js       # Pure 4-state GodInteractionController FSM + 24-god profile catalog
    shells.js                # Shared geometry tracker (BackSide sync), 180° perimeter shells, 13 entrances
    acoustics.js             # Procedural Web Audio room cues (zero external files, follows Sound toggle)
    diorama.js               # Reusable CharacterDiorama (curved 2.5D backplate + foreground socket)
    landmarks.js             # Shared theme materials + 13 stylized dual-theme zone platforms + shells/entrances
    connectors.js            # Spiral staircase, branch walkways, routed Catmull-Rom conduits, collars/veins
    realms/
      formula.js             # 4-layer room builder + validateGodRealmRoom() clearance/tri/light gate
      index.js               # Level 1 Realm backdrop (r >= 8.95) + unified 24-god REALM_ROOMS registry
      packs/
        crown-spine.js       # genie, zeus, prometheus, poseidon, hephaestus, sun_wukong
        creative-browser.js  # golem, daedalus, loki, merlin, thoth, apollo
        archives-telemetry.js# brigid, ganesh, atlas, hera, cerberus, anubis
        arcade-comms-roots.js# pele, athena, hermes, iris, odin, gaia
    stage.js                 # In-place setPlaceSky() + PMREM envTarget tracking & disposal
    tree.js                  # Level 0 World Tree, cutaway trunk bank, root vaults, 13 zones, 24 gods, FSM
    realm.js                 # Level 1 god realm + custom 4-layer room lifecycle + CharacterDiorama wall
    stage2d.js               # WebGL2 fallback respecting theme palette & 24-god hitbox contract
    panels.js                # Zones inspector + Realm room preview/backdrop switcher + Menu theme toggle
    main.js                  # Wiring: theme persistence, zone/realm preview actions, acoustics, view cmds
  test/
    world.test.js            # Existing 19 unit tests (unchanged contract)
    worldtree-env.test.js    # Full Wave 1 + Wave 2 tests (24-god room validation, FSM, B1/B2/B3/N1/I1-I4)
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
│   ├── spineLight (Y = 10.6, Z = 4.8)
│   └── coreLight  (Y = -1.6, Z = 4.0)
├── skeletonGroup
│   ├── centralTrunk & flaredRootArches & canopyBranches
│   ├── earthCutaway & coastalWaterBasin (rear bank z <= -0.25 + flanking pools)
│   ├── rootVaultArches (framing Backup, Kernel, and Terminal caverns)
│   ├── cutawayDrawerBank (front trunk recess leaving Poseidon's y = 8.8..12.4 alcove open)
│   ├── leaves (InstancedMesh foliage, re-tinted per theme)
│   ├── arcaneOnlyGroup (celestial stars & drifting wisps)
│   └── steampunkOnlyGroup (floating airships & sky exhaust plumes)
├── connectorsGroup (connectors.js)
│   ├── spiralStaircase (Y = 0.35..18.95 around trunk spine)
│   ├── branchWalkways (spine ↔ zone deck structural bridges)
│   ├── conduits (15 trunk/branch/root-routed Catmull-Rom TubeGeometry splines)
│   ├── conduit-vein-nodes (arcaneOnly) & conduit-pipe-collars (steampunkOnly)
│   └── conduitOrbs (InstancedMesh pool <= 96 activity-gated travelling pulses)
├── zonesGroup (landmarks.js — 13 zone platforms)
│   └── zone_<id> (Group)
│       ├── deck (arcaneOnly island crust + steampunkOnly brass/iron gallery)
│       ├── shell-<style> (180° perimeter silhouette, BackSide inner arcs)
│       ├── entrance-<entranceId> (animated cultural threshold)
│       ├── selectionRings (hoverRing, activeRing)
│       ├── hitMesh (invisible raycast volume, userData.zone = id)
│       ├── diorama_<primaryGod> (CharacterDiorama curved backplate + frame + foreground socket)
│       └── heroLandmarks (shared + arcaneOnly + steampunkOnly animated props)
├── godsGroup (24 Pantheon GLB avatars + 4-state GodInteractionControllers)
├── halos & godHits (userData.god = id)
└── parcelFx (active handoff boxes + sparks pool)
```

### Level 1 (`realm.js` — God Realm & 24 Custom Rooms)
God stands at `(0, 0, 0)`, job slabs sit at radius `5.0`, columns at radius `8.3` (cap corners to `8.8`), camera orbits at `9.5..17`.
- **Inner sanctuary & flank contract (`realms/formula.js`):**
  - Slab corridor `2.45 < r < 6.25` stays strictly clear above `y = 0.12`.
  - Front camera corridor `z > 2.5` stays strictly clear above `y = 0.12`.
  - Flush cultural floor inlay stays `y <= 0.09`.
  - Primary sanctuary props live in `r in [1.15, 2.30], z <= -0.65`.
  - Secondary flank props live at `r >= 6.45, z <= 0.6`.
  - Custom rooms add **0 lights** and stay strictly under `MAX_TRIANGLES_PER_REALM = 18_000`.
- **Outer rim angular layout (zero overlap, every vertex `r >= 8.95`):**
  - Panoramic `CharacterDiorama` backdrop at `r = 9.05`, arc `0.62 * PI` (`±0.974 rad`, `THREE.BackSide` culled from behind).
  - Cultural Entrance Threshold at `r = 9.15`, angle `±1.16 rad` (`[entranceSide * 8.39, 0, -3.66]`, `rotY = -entranceSide * 1.16`).
  - Flank shell piers (`clearArc: 1.15`) at `r = 9.85`, angle `±1.36 rad` (rear center `±1.15 rad` completely open and piers sit outside the default `far = 9.5` camera orbit).
  - Flank accent pylons at `r = 9.80`, angle `±1.50 rad`.
  - 180° custom perimeter shell at `r = 9.25`, arc `0.88 * PI` (`BackSide` inner walls at staggered radii `radius` / `radius + 0.04` synced on theme swap).

## 3. 4-Layer Room Formula & 4-State God Interaction FSM

Every custom Level 1 room is generated via `createGodRealmRoom(THREE, recipe, {mats, lean, theme})` from 4 unified layers:
1. **OS Function & Telemetry Honesty:** Flush zone floor inlay (`girih`, `waves`, `foundry`, `mosaic`, `compass`, `cartouche`, `lotus`, `circuit`, `ward_hex`, `senet`, `vault_ring`, `mosaic`/`runes`) and strict null-honest telemetry bindings (`atlas` needles park/hide at `rotation.z = 1.9` when `gpu` fields are null; `sun_wukong` *Ruyi Jingu Bang* holds neutral `1.05` when VRAM fields are null/invalid).
2. **180° Perimeter Architectural Shell (`shells.js`):** 13 stylized rear silhouettes (`crown_dais`, `cutaway_shaft`, `studio_terrace`, `observatory_deck`, `curved_library`, `industrial_boiler`, `fortress_bastion`, `colosseum_carnival`, `amphitheater_falls`, `harbor_pier`, `catacomb_vault`, `root_cavern`, `volcanic_foundry`) using `THREE.BackSide` inner walls whose cloned materials stay synchronized on `setTheme()` via `sideClones`.
3. **Cultural Entrance Threshold & Workstation:** All 13 named animated thresholds (`crown_aperture`, `tide_lock_shaft`, `bellows_gate`, `owl_lintel`, `catacomb_seal`, `root_heart_iris`, `bifrost_drawbridge`, `storm_breaker_airlock`, `sunbeam_portico`, `waystone_arch`, `triumphal_marquee`, `acoustic_shell`, `harbor_pier_gate`) plus culturally authentic primary and secondary props.
4. **Dual-Theme Props & 4-State Interaction (`god-interaction.js`):** Strict `arcaneOnly` / `steampunkOnly` subtrees animated by `createGodInteractionController(godId)` with priority `HANDOFF > USER_FOCUS > TELEMETRY_ACTIVE > IDLE` and full freeze under `frozen === true`.

## 4. 13-Zone ↔ 24-God Mapping & Level 1 Room Catalog

| Stratum | Zone ID | Zone Title | Entrance Threshold | God | Custom Level 1 Room | Culture | Pack |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Canopy (`+4`) | `hive_ai` | Hive AI | The Crown Aperture | `genie` | Crown Aperture Sanctum | Arabian / Geometric | `crown-spine.js` |
| Canopy (`+4`) | `hive_ai` | Hive AI | The Crown Aperture | `zeus` | Olympian Command Dais | Ancient Greek | `crown-spine.js` |
| Canopy (`+4`) | `hive_ai` | Hive AI | The Crown Aperture | `prometheus` | Eternal Brazier Terrace | Ancient Greek | `crown-spine.js` |
| Spine (`-1..+4`) | `file_system` | File System | The Tide-Lock Shaft | `poseidon` | Tide-Lock Shaft | Aegean Maritime | `crown-spine.js` |
| Upper (`+3`) | `creative` | Creative | The Sunbeam Portico | `golem` | Sculptor Clay Atelier | Prague Clay Guild | `creative-browser.js` |
| Upper (`+3`) | `creative` | Creative | The Sunbeam Portico | `daedalus` | Labyrinth Drafting Studio | Minoan / Cretan Workshop | `creative-browser.js` |
| Upper (`+3`) | `creative` | Creative | The Sunbeam Portico | `loki` | Prism Splice Stage | Norse Illusion Theater | `creative-browser.js` |
| Upper (`+3`) | `browser` | Browser | The Waystone Arch | `merlin` | Starlight Armillary Observatory | Arthurian Celestial | `creative-browser.js` |
| Upper (`+3`) | `browser` | Browser | The Waystone Arch | `thoth` | Moonlit Cartography Deck | Ancient Egyptian | `creative-browser.js` |
| Mid-Upper (`+2`) | `notes` | Notes & Documents | The Owl-Lintel Threshold | `brigid` | Autumn Scriptorium Gallery | Celtic Scriptorium | `archives-telemetry.js` |
| Mid-Upper (`+2`) | `notes` | Notes & Documents | The Owl-Lintel Threshold | `ganesh` | Ledger & Lotus Archive | Hindu Counting Sanctuary | `archives-telemetry.js` |
| Mid-Upper (`+2`) | `telemetry` | System Telemetry | The Storm-Breaker Airlock | `atlas` | Titan Load Deck | Greek Titan Foundry | `archives-telemetry.js` |
| Mid-Upper (`+2`) | `telemetry` | System Telemetry | The Storm-Breaker Airlock | `hera` | Peacock Vigil Gallery | Ancient Greek Royal | `archives-telemetry.js` |
| Mid-Lower (`+1`) | `security` | Security | The Bifrost Drawbridge | `cerberus` | Iron-Ward Gatehouse | Underworld Bastion | `archives-telemetry.js` |
| Mid-Lower (`+1`) | `security` | Security | The Catacomb Seal | `anubis` | Hall of Measured Proof | Ancient Egyptian | `archives-telemetry.js` |
| Mid-Lower (`+1`) | `arcade` | Arcade | The Triumphal Marquee | `pele` | Caldera Arena Plaza | Polynesian / Volcanic | `arcade-comms-roots.js` |
| Mid-Lower (`+1`) | `arcade` | Arcade | The Triumphal Marquee | `athena` | Athenian Strategy Colosseum | Ancient Greek Strategic | `arcade-comms-roots.js` |
| Ground (`0`) | `sound` | Sound & Audio | The Acoustic Shell | `apollo` | Acoustic Amphitheater | Ancient Greek | `creative-browser.js` |
| Ground (`0`) | `comms` | Communications | The Harbor Pier Gate | `hermes` | Beacon Pier & Telegraph | Mediterranean Maritime | `arcade-comms-roots.js` |
| Ground (`0`) | `comms` | Communications | The Harbor Pier Gate | `iris` | Lantern & Dove Quay | Greek Harbor Sky-Bridge | `arcade-comms-roots.js` |
| Roots (`-1`) | `backup` | Backup | The Catacomb Seal | `odin` | Runestone Archive Vault | Norse Vault Catacomb | `arcade-comms-roots.js` |
| Roots (`-1`) | `kernel` | Kernel | The Root-Heart Iris | `gaia` | Root-Heart Sanctuary | Primordial Earth Shrine | `arcade-comms-roots.js` |
| Roots (`-1`) | `terminal` | Terminal | The Bellows Gate | `hephaestus` | Volcanic Smithy Forge | Ancient Greek Foundry | `crown-spine.js` |
| Roots (`-1`) | `terminal` | Terminal | The Bellows Gate | `sun_wukong` | Alchemy Furnace Chamber | Chinese Taoist Alchemy | `crown-spine.js` |

All 24 gods from `scaffold/interface/genesis/arena/roster.mjs` appear exactly once in both `ZONES` (`validateWorldTreeConfig(GODS)`) and `REALM_ROOMS`.

## 5. Dual-Theme Swap, GPU Hygiene & Preserved Invariants
- **Zero shader recompilation on theme swap:** `createThemeMaterials()` allocates one shared palette of PBR/emissive materials per place (`tree` and `realm`). Switching between `arcane` and `steampunk` mutates material properties, sky/fog/sun/hemisphere lighting (`setPlaceSky`, `applyPlaceLighting`, `applySunTint`), `wallArc` `BackSide` clones (`sideClones`), foliage tint, and `visible` flags on `arcaneOnly` / `steampunkOnly` sub-groups in O(1), and re-bakes environment reflections.
- **B1 — Honest telemetry:** Missing/non-finite GPU fields hide and park Level 0 `gauge-needle-0/1/2` and Level 1 `atlas-needle-0/1/2` at `rotation.z = 1.9` and keep `ruyi-staff` / `ruyi-staff-extensible` at neutral rest height. Visual surge/preview triggers never perturb telemetry needles.
- **B2 — Strict theme parenting:** Theme-exclusive props (`ferris-wheel`, `carousel`, `moored-airship`, `steam-puff-*`, `harp-column`, `apollo-golden-harp`, `apollo-pipe-organ`, etc.) live strictly under `arcane-only` or `steampunk-only`.
- **B3 — Initial & reload lighting parity:** Both `createTree()` and `createRealm()` call `applyPlaceLighting(place, currentTheme)` at construction as well as on theme swap.
- **N1 — PMREM & room GPU disposal:** `stage.light(place)` retains and disposes `place.envTarget` before creating each replacement PMREM target. Switching gods in `realm.enter(id)` synchronously detaches and disposes the prior `activeRoom` before mounting the next room, and `tree.dispose()` / `realm.dispose()` release tracked geometries, materials, textures, and `envTarget`.
- **I1–I4 — Unobstructed rear orbit, aspect-preserved art, honest idle traffic, honest labels:** Curved `CharacterDiorama` walls and `shells.js` `wallArc` backplates use `THREE.BackSide`; wide scene strips are centre-cropped via `computeAspectCrop()`; `connectors.js` renders 0 orbs when idle/disconnected and requires finite telemetry (`telemetryLive`) or active jobs/explicit pulses; interactive zone and realm preview buttons explicitly state `"Visual preview only — OS module not connected here."`.
- **Procedural acoustics (`acoustics.js`):** Zero external files, zero autoplay; follows the Menu Sound toggle (enabled by default) and plays subtle Web Audio cues only on explicit user button clicks.
- **Calm / memory-pressure compatibility:** When `frozen === true` (`CRITICAL` VRAM governor), zone animations, room FSM phase/pulses, entrance triggers, conduit orbs, and steam puffs halt immediately.
- **Verified offline art:** `client/build.mjs` embeds all 24 `*_scenes.jpg` boards matching `usage === 'local launch'` in `boards/inventory.json` (SHA-256 + byte-length + JPEG SOI check), preserving Loki's redesign hold.
- **2D fallback parity:** `stage2d.js` reads `snap.theme` while preserving its exact 24-god zero-overlap hitbox geometry.
