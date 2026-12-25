// Data-driven Realm Configuration Manifest for all 24 Pantheon deities.
// Featured Blueprint realms (Odin, Cerberus, Pele, Athena, Atlas, Apollo) carry exact Blueprint §5 specs;
// all 18 remaining Pantheon gods receive mythologically tailored ceilings, pillars, PBR floors, dark falloff,
// practical lights, props, and ASCII shadow tints so every Level 1 Realm is enclosed and atmospheric.
// Zero network fetches — polyHavenId values resolve via offline procedural-pbr.js synthesis.

export const CEILING_TYPES = Object.freeze([
  'timber_vault',
  'iron_arch',
  'basalt_cave',
  'marble_oculus',
  'celestial_dome',
  'acoustic_shell',
])

export const PILLAR_STYLES = Object.freeze([
  'norse_timber_runestone',
  'iron_buttress',
  'basalt_spire',
  'doric_marble',
  'riveted_girder',
  'fluted_gold_marble',
])

export const FLOOR_TEXTURE_IDS = Object.freeze([
  'stone_floor_02',
  'cobblestone_floor_01',
  'volcanic_rock_01',
  'marble_01',
  'metal_plate',
  'dark_marble_01',
])

export const FEATURED_REALM_IDS = Object.freeze([
  'odin',
  'cerberus',
  'pele',
  'athena',
  'atlas',
  'apollo',
])

function freezeConfig(cfg) {
  return Object.freeze({
    ...cfg,
    ambientLight: Object.freeze({...cfg.ambientLight}),
    fog: Object.freeze({...cfg.fog}),
    props: Object.freeze((cfg.props ?? []).map(p => Object.freeze({...p, position: Object.freeze([...p.position])}))),
    practicalLights: Object.freeze((cfg.practicalLights ?? []).map(l => Object.freeze({...l, position: Object.freeze([...l.position])}))),
  })
}

export const REALM_CONFIGS = Object.freeze({
  // ── 6 Featured Blueprint Realms (exact §5 manifest) ──────────────────────────
  odin: freezeConfig({
    id: 'odin',
    deity: 'Odin',
    title: 'Runestone Archive Vault',
    mythology: 'Norse / Asgardian',
    backdropImage: 'realm_r3_odin.png',
    ceilingType: 'timber_vault',
    pillarStyle: 'norse_timber_runestone',
    floorTexturePolyHavenId: 'stone_floor_02',
    ambientLight: {color: '#1b2038', intensity: 0.08},
    fog: {color: '#090b14', density: 0.032},
    asciiShadowTint: '#06070f',
    props: [
      {polyHavenId: 'wooden_crate_01', position: [-4.2, 0, -3.5], rotationY: 0.4, scale: 1.1, castsShadow: true},
      {polyHavenId: 'wooden_barrel_01', position: [4.5, 0, -3.2], rotationY: -0.3, scale: 1.0, castsShadow: true},
      {polyHavenId: 'wooden_table_02', position: [-3.4, 0, 1.2], rotationY: 0.6, scale: 1.0, castsShadow: true},
      {polyHavenId: 'lantern_01', position: [-3.2, 0.85, 1.1], scale: 1.2, castsShadow: false},
      {polyHavenId: 'brass_candleholders', position: [3.1, 0, 1.4], scale: 1.3, castsShadow: true},
    ],
    practicalLights: [
      {
        id: 'odin_rune_slab',
        type: 'point',
        position: [0, 0.4, 0],
        color: '#7dd3fc',
        intensity: 4.5,
        distance: 9,
        castShadow: false,
      },
      {
        id: 'odin_table_lantern',
        type: 'point',
        position: [-3.2, 1.3, 1.1],
        color: '#ffb454',
        intensity: 6.0,
        distance: 11,
        flickerSpeed: 4.2,
        flickerAmount: 0.14,
        castShadow: true,
      },
      {
        id: 'odin_hanging_chandelier',
        type: 'point',
        position: [0, 6.2, -1.5],
        color: '#ff9e42',
        intensity: 5.2,
        distance: 14,
        flickerSpeed: 2.5,
        flickerAmount: 0.08,
        castShadow: true,
      },
    ],
  }),

  cerberus: freezeConfig({
    id: 'cerberus',
    deity: 'Cerberus',
    title: 'Iron Ward Gatehouse',
    mythology: 'Greek Underworld / Tartarus',
    backdropImage: 'realm_r3_cerberus.png',
    ceilingType: 'iron_arch',
    pillarStyle: 'iron_buttress',
    floorTexturePolyHavenId: 'cobblestone_floor_01',
    ambientLight: {color: '#14121d', intensity: 0.06},
    fog: {color: '#07060a', density: 0.038},
    asciiShadowTint: '#050508',
    props: [
      {polyHavenId: 'lantern_01', position: [-2.8, 0, -2.5], scale: 1.4, castsShadow: true},
      {polyHavenId: 'lantern_01', position: [2.8, 0, -2.5], scale: 1.4, castsShadow: true},
      {polyHavenId: 'rock_boulder_dry_01', position: [-4.8, 0, 0.8], rotationY: 1.2, scale: 0.9, castsShadow: true},
      {polyHavenId: 'wooden_crate_02', position: [4.6, 0, 0.5], rotationY: -0.5, scale: 1.0, castsShadow: true},
    ],
    practicalLights: [
      {
        id: 'cerberus_left_brazier',
        type: 'point',
        position: [-2.8, 1.6, -2.5],
        color: '#ff5a1f',
        intensity: 7.5,
        distance: 11,
        flickerSpeed: 6.5,
        flickerAmount: 0.22,
        castShadow: true,
      },
      {
        id: 'cerberus_right_brazier',
        type: 'point',
        position: [2.8, 1.6, -2.5],
        color: '#ff5a1f',
        intensity: 7.5,
        distance: 11,
        flickerSpeed: 5.8,
        flickerAmount: 0.2,
        castShadow: true,
      },
      {
        id: 'cerberus_gate_backlight',
        type: 'spot',
        position: [0, 4.5, -6.5],
        color: '#67e8f9',
        intensity: 6.0,
        distance: 14,
        castShadow: true,
      },
    ],
  }),

  pele: freezeConfig({
    id: 'pele',
    deity: 'Pele',
    title: 'Caldera Arena Plaza',
    mythology: 'Hawaiian Volcanic',
    backdropImage: 'realm_r3_pele.png',
    ceilingType: 'basalt_cave',
    pillarStyle: 'basalt_spire',
    floorTexturePolyHavenId: 'volcanic_rock_01',
    ambientLight: {color: '#24121e', intensity: 0.07},
    fog: {color: '#11070d', density: 0.035},
    asciiShadowTint: '#0b0408',
    props: [
      {polyHavenId: 'rock_boulder_dry_01', position: [-4.2, 0, -2.8], rotationY: 0.8, scale: 1.6, castsShadow: true},
      {polyHavenId: 'rock_boulder_dry_01', position: [4.4, 0, -2.2], rotationY: 2.1, scale: 1.4, castsShadow: true},
      {polyHavenId: 'namaqualand_boulder_02', position: [-3.8, 0, 2.0], rotationY: -0.4, scale: 1.1, castsShadow: true},
      {polyHavenId: 'namaqualand_boulder_02', position: [3.9, 0, 1.8], rotationY: 1.5, scale: 1.2, castsShadow: true},
    ],
    practicalLights: [
      {
        id: 'pele_magma_left',
        type: 'point',
        position: [-1.8, 0.35, 0.3],
        color: '#ff6b1a',
        intensity: 8.5,
        distance: 10,
        flickerSpeed: 5.0,
        flickerAmount: 0.18,
        castShadow: true,
      },
      {
        id: 'pele_magma_right',
        type: 'point',
        position: [1.8, 0.35, 0.3],
        color: '#ff4500',
        intensity: 8.5,
        distance: 10,
        flickerSpeed: 4.4,
        flickerAmount: 0.16,
        castShadow: true,
      },
      {
        id: 'pele_caldera_fissure',
        type: 'point',
        position: [0, 6.8, -1.0],
        color: '#a855f7',
        intensity: 3.0,
        distance: 14,
        castShadow: false,
      },
    ],
  }),

  athena: freezeConfig({
    id: 'athena',
    deity: 'Athena',
    title: 'Athenian Strategy Colosseum',
    mythology: 'Classical Greek',
    backdropImage: 'realm_r3_athena.png',
    ceilingType: 'marble_oculus',
    pillarStyle: 'doric_marble',
    floorTexturePolyHavenId: 'marble_01',
    ambientLight: {color: '#26231c', intensity: 0.09},
    fog: {color: '#0d0c0a', density: 0.028},
    asciiShadowTint: '#080706',
    props: [
      {polyHavenId: 'marble_bust_01', position: [-3.6, 0, -2.4], rotationY: 0.5, scale: 1.5, castsShadow: true},
      {polyHavenId: 'antique_ceramic_vase_01', position: [3.8, 0, -2.2], scale: 1.6, castsShadow: true},
      {polyHavenId: 'wooden_table_02', position: [-2.4, 0, 1.5], rotationY: 0.3, scale: 1.0, castsShadow: true},
      {polyHavenId: 'vintage_oil_lamp', position: [-2.2, 0.85, 1.4], scale: 1.3, castsShadow: false},
    ],
    practicalLights: [
      {
        id: 'athena_oculus_beam',
        type: 'spot',
        position: [0, 8.0, 0.5],
        color: '#dbeafe',
        intensity: 9.0,
        distance: 16,
        castShadow: true,
      },
      {
        id: 'athena_war_table_lamp',
        type: 'point',
        position: [-2.2, 1.25, 1.4],
        color: '#fbbf24',
        intensity: 5.5,
        distance: 9,
        flickerSpeed: 3.1,
        flickerAmount: 0.1,
        castShadow: true,
      },
    ],
  }),

  atlas: freezeConfig({
    id: 'atlas',
    deity: 'Atlas',
    title: 'Titan Load Deck',
    mythology: 'Greek Titan / Celestial Engine',
    backdropImage: 'realm_v2_atlas.png',
    ceilingType: 'celestial_dome',
    pillarStyle: 'riveted_girder',
    floorTexturePolyHavenId: 'metal_plate',
    ambientLight: {color: '#111b2e', intensity: 0.07},
    fog: {color: '#060a14', density: 0.032},
    asciiShadowTint: '#04070e',
    props: [
      {polyHavenId: 'metal_barrel_01', position: [-4.2, 0, -2.6], rotationY: 0.2, scale: 1.1, castsShadow: true},
      {polyHavenId: 'industrial_wooden_crate', position: [4.1, 0, -2.4], rotationY: -0.6, scale: 1.0, castsShadow: true},
      {polyHavenId: 'vintage_oil_lamp', position: [3.4, 0, 1.5], scale: 1.4, castsShadow: true},
    ],
    practicalLights: [
      {
        id: 'atlas_load_ring',
        type: 'point',
        position: [0, 0.45, 0],
        color: '#38bdf8',
        intensity: 5.5,
        distance: 10,
        castShadow: false,
      },
      {
        id: 'atlas_dome_amber',
        type: 'point',
        position: [0, 6.4, -1.5],
        color: '#f59e0b',
        intensity: 6.0,
        distance: 14,
        castShadow: true,
      },
    ],
  }),

  apollo: freezeConfig({
    id: 'apollo',
    deity: 'Apollo',
    title: 'Acoustic Amphitheater',
    mythology: 'Classical Greek / Solar',
    backdropImage: 'realm_v2_apollo_steam.png',
    ceilingType: 'acoustic_shell',
    pillarStyle: 'fluted_gold_marble',
    floorTexturePolyHavenId: 'dark_marble_01',
    ambientLight: {color: '#291f14', intensity: 0.08},
    fog: {color: '#0f0b07', density: 0.028},
    asciiShadowTint: '#090604',
    props: [
      {polyHavenId: 'brass_candleholders', position: [-2.9, 0, -1.8], scale: 1.5, castsShadow: true},
      {polyHavenId: 'brass_candleholders', position: [2.9, 0, -1.8], scale: 1.5, castsShadow: true},
      {polyHavenId: 'antique_ceramic_vase_01', position: [-4.4, 0, 1.2], scale: 1.5, castsShadow: true},
      {polyHavenId: 'antique_ceramic_vase_01', position: [4.4, 0, 1.2], scale: 1.5, castsShadow: true},
    ],
    practicalLights: [
      {
        id: 'apollo_organ_key',
        type: 'spot',
        position: [0, 5.5, -4.5],
        color: '#fcd34d',
        intensity: 10.0,
        distance: 16,
        castShadow: true,
      },
      {
        id: 'apollo_left_candelabra',
        type: 'point',
        position: [-2.9, 1.4, -1.8],
        color: '#fb923c',
        intensity: 5.0,
        distance: 9,
        flickerSpeed: 3.6,
        flickerAmount: 0.09,
        castShadow: true,
      },
      {
        id: 'apollo_right_candelabra',
        type: 'point',
        position: [2.9, 1.4, -1.8],
        color: '#fb923c',
        intensity: 5.0,
        distance: 9,
        flickerSpeed: 3.9,
        flickerAmount: 0.09,
        castShadow: true,
      },
    ],
  }),

  // ── Remaining 18 Pantheon Realms (complete 24-god coverage) ──────────────────
  genie: freezeConfig({
    id: 'genie', deity: 'Genie', title: 'Crown Sanctum', mythology: 'Arabian Celestial',
    backdropImage: 'genie_scenes.jpg', ceilingType: 'celestial_dome', pillarStyle: 'fluted_gold_marble',
    floorTexturePolyHavenId: 'dark_marble_01', ambientLight: {color: '#142038', intensity: 0.09},
    fog: {color: '#070a18', density: 0.028}, asciiShadowTint: '#050712',
    props: [
      {polyHavenId: 'brass_candleholders', position: [-3.1, 0, 1.2], scale: 1.3, castsShadow: true},
      {polyHavenId: 'antique_ceramic_vase_01', position: [3.2, 0, 1.2], scale: 1.4, castsShadow: true},
    ],
    practicalLights: [
      {id: 'genie_crown_core', type: 'point', position: [0, 1.4, 0], color: '#7ceeff', intensity: 6.5, distance: 12, flickerSpeed: 2.2, flickerAmount: 0.08, castShadow: false},
      {id: 'genie_dome_key', type: 'spot', position: [0, 7.6, -1.0], color: '#ffd080', intensity: 8.0, distance: 16, castShadow: true},
    ],
  }),
  zeus: freezeConfig({
    id: 'zeus', deity: 'Zeus', title: 'Olympian Storm Dais', mythology: 'Classical Greek',
    backdropImage: 'zeus_scenes.jpg', ceilingType: 'marble_oculus', pillarStyle: 'doric_marble',
    floorTexturePolyHavenId: 'marble_01', ambientLight: {color: '#161e36', intensity: 0.08},
    fog: {color: '#070a14', density: 0.03}, asciiShadowTint: '#050710',
    props: [
      {polyHavenId: 'marble_bust_01', position: [-3.5, 0, 1.3], rotationY: 0.4, scale: 1.4, castsShadow: true},
      {polyHavenId: 'brass_candleholders', position: [3.4, 0, 1.3], scale: 1.4, castsShadow: true},
    ],
    practicalLights: [
      {id: 'zeus_oculus_arc', type: 'spot', position: [0, 8.2, 0.4], color: '#93c5fd', intensity: 9.5, distance: 16, flickerSpeed: 5.5, flickerAmount: 0.12, castShadow: true},
      {id: 'zeus_brazier', type: 'point', position: [3.4, 1.4, 1.3], color: '#fbbf24', intensity: 5.5, distance: 10, flickerSpeed: 3.8, flickerAmount: 0.11, castShadow: true},
    ],
  }),
  prometheus: freezeConfig({
    id: 'prometheus', deity: 'Prometheus', title: 'Hearth of First Fire', mythology: 'Greek Titan',
    backdropImage: 'prometheus_scenes.jpg', ceilingType: 'basalt_cave', pillarStyle: 'basalt_spire',
    floorTexturePolyHavenId: 'volcanic_rock_01', ambientLight: {color: '#241410', intensity: 0.07},
    fog: {color: '#100806', density: 0.034}, asciiShadowTint: '#0a0504',
    props: [
      {polyHavenId: 'rock_boulder_dry_01', position: [-3.8, 0, 1.5], scale: 1.1, castsShadow: true},
      {polyHavenId: 'lantern_01', position: [3.1, 0, 1.3], scale: 1.3, castsShadow: true},
    ],
    practicalLights: [
      {id: 'prom_flame', type: 'point', position: [0, 1.2, -1.6], color: '#ff7b29', intensity: 8.2, distance: 12, flickerSpeed: 5.8, flickerAmount: 0.18, castShadow: true},
      {id: 'prom_torch', type: 'point', position: [3.1, 1.3, 1.3], color: '#ffb454', intensity: 5.5, distance: 10, flickerSpeed: 4.1, flickerAmount: 0.14, castShadow: true},
    ],
  }),
  poseidon: freezeConfig({
    id: 'poseidon', deity: 'Poseidon', title: 'Abyssal Tide-Lock Vault', mythology: 'Aegean Maritime',
    backdropImage: 'poseidon_scenes.jpg', ceilingType: 'iron_arch', pillarStyle: 'doric_marble',
    floorTexturePolyHavenId: 'stone_floor_02', ambientLight: {color: '#0e222c', intensity: 0.08},
    fog: {color: '#050e14', density: 0.034}, asciiShadowTint: '#04090e',
    props: [
      {polyHavenId: 'wooden_barrel_01', position: [-3.6, 0, 1.4], scale: 1.1, castsShadow: true},
      {polyHavenId: 'lantern_01', position: [3.2, 0, 1.4], scale: 1.3, castsShadow: true},
    ],
    practicalLights: [
      {id: 'poseidon_tide_glow', type: 'point', position: [0, 0.6, 0], color: '#38bdf8', intensity: 6.2, distance: 11, flickerSpeed: 1.9, flickerAmount: 0.1, castShadow: false},
      {id: 'poseidon_deck_lamp', type: 'point', position: [3.2, 1.35, 1.4], color: '#fcd34d', intensity: 6.0, distance: 11, flickerSpeed: 3.2, flickerAmount: 0.11, castShadow: true},
    ],
  }),
  hephaestus: freezeConfig({
    id: 'hephaestus', deity: 'Hephaestus', title: 'Volcanic Code Forge', mythology: 'Greek Olympian Forge',
    backdropImage: 'hephaestus_scenes.jpg', ceilingType: 'iron_arch', pillarStyle: 'riveted_girder',
    floorTexturePolyHavenId: 'volcanic_rock_01', ambientLight: {color: '#22100a', intensity: 0.06},
    fog: {color: '#100705', density: 0.036}, asciiShadowTint: '#0a0403',
    props: [
      {polyHavenId: 'metal_barrel_01', position: [-3.7, 0, 1.3], scale: 1.1, castsShadow: true},
      {polyHavenId: 'industrial_wooden_crate', position: [3.6, 0, 1.4], scale: 1.0, castsShadow: true},
    ],
    practicalLights: [
      {id: 'heph_hearth', type: 'point', position: [0, 1.1, -1.7], color: '#ff5d1a', intensity: 9.0, distance: 12, flickerSpeed: 6.2, flickerAmount: 0.2, castShadow: true},
      {id: 'heph_overhead', type: 'spot', position: [0, 6.6, 0.8], color: '#ffb357', intensity: 6.5, distance: 15, castShadow: true},
    ],
  }),
  sun_wukong: freezeConfig({
    id: 'sun_wukong', deity: 'Sun Wukong', title: 'Mountain Cloud Pavilion', mythology: 'Chinese Mythic',
    backdropImage: 'sun_wukong_scenes.jpg', ceilingType: 'timber_vault', pillarStyle: 'fluted_gold_marble',
    floorTexturePolyHavenId: 'stone_floor_02', ambientLight: {color: '#241a10', intensity: 0.08},
    fog: {color: '#0e0a06', density: 0.03}, asciiShadowTint: '#090604',
    props: [
      {polyHavenId: 'antique_ceramic_vase_01', position: [-3.4, 0, 1.3], scale: 1.4, castsShadow: true},
      {polyHavenId: 'lantern_01', position: [3.3, 0, 1.3], scale: 1.3, castsShadow: true},
    ],
    practicalLights: [
      {id: 'wukong_lantern', type: 'point', position: [3.3, 1.4, 1.3], color: '#ff9e42', intensity: 6.5, distance: 11, flickerSpeed: 4.0, flickerAmount: 0.14, castShadow: true},
      {id: 'wukong_sky_key', type: 'spot', position: [0, 7.2, -1.0], color: '#fde68a', intensity: 7.5, distance: 15, castShadow: true},
    ],
  }),
  golem: freezeConfig({
    id: 'golem', deity: 'Golem', title: 'Prague Clay Atelier', mythology: 'Prague / Alchemical',
    backdropImage: 'golem_scenes.jpg', ceilingType: 'timber_vault', pillarStyle: 'norse_timber_runestone',
    floorTexturePolyHavenId: 'cobblestone_floor_01', ambientLight: {color: '#201a14', intensity: 0.08},
    fog: {color: '#0c0907', density: 0.031}, asciiShadowTint: '#070605',
    props: [
      {polyHavenId: 'wooden_table_02', position: [-3.3, 0, 1.2], rotationY: 0.4, scale: 1.0, castsShadow: true},
      {polyHavenId: 'vintage_oil_lamp', position: [-3.1, 0.85, 1.1], scale: 1.3, castsShadow: false},
      {polyHavenId: 'wooden_crate_01', position: [3.5, 0, 1.3], scale: 1.0, castsShadow: true},
    ],
    practicalLights: [
      {id: 'golem_bench_lamp', type: 'point', position: [-3.1, 1.25, 1.1], color: '#ffb454', intensity: 6.5, distance: 11, flickerSpeed: 3.4, flickerAmount: 0.12, castShadow: true},
      {id: 'golem_sigil', type: 'point', position: [0, 0.5, 0], color: '#f59e0b', intensity: 4.8, distance: 9, castShadow: false},
    ],
  }),
  daedalus: freezeConfig({
    id: 'daedalus', deity: 'Daedalus', title: 'Labyrinth Drafting Hall', mythology: 'Minoan / Classical',
    backdropImage: 'daedalus_scenes.jpg', ceilingType: 'marble_oculus', pillarStyle: 'doric_marble',
    floorTexturePolyHavenId: 'marble_01', ambientLight: {color: '#221d15', intensity: 0.09},
    fog: {color: '#0d0b08', density: 0.029}, asciiShadowTint: '#080705',
    props: [
      {polyHavenId: 'wooden_table_02', position: [3.2, 0, 1.2], rotationY: -0.4, scale: 1.0, castsShadow: true},
      {polyHavenId: 'vintage_oil_lamp', position: [3.0, 0.85, 1.1], scale: 1.25, castsShadow: false},
    ],
    practicalLights: [
      {id: 'daedalus_oculus', type: 'spot', position: [0, 7.8, 0.4], color: '#fef3c7', intensity: 8.5, distance: 16, castShadow: true},
      {id: 'daedalus_lamp', type: 'point', position: [3.0, 1.25, 1.1], color: '#fbbf24', intensity: 5.8, distance: 10, flickerSpeed: 3.0, flickerAmount: 0.09, castShadow: true},
    ],
  }),
  loki: freezeConfig({
    id: 'loki', deity: 'Loki', title: 'Trickster Hearth Hall', mythology: 'Norse',
    backdropImage: 'loki_scenes.jpg', ceilingType: 'timber_vault', pillarStyle: 'norse_timber_runestone',
    floorTexturePolyHavenId: 'stone_floor_02', ambientLight: {color: '#18241c', intensity: 0.08},
    fog: {color: '#070d0a', density: 0.032}, asciiShadowTint: '#050907',
    props: [
      {polyHavenId: 'wooden_barrel_01', position: [-3.5, 0, 1.3], scale: 1.0, castsShadow: true},
      {polyHavenId: 'brass_candleholders', position: [3.2, 0, 1.3], scale: 1.35, castsShadow: true},
    ],
    practicalLights: [
      {id: 'loki_emerald_spark', type: 'point', position: [0, 0.8, 0], color: '#34d399', intensity: 5.5, distance: 10, flickerSpeed: 4.8, flickerAmount: 0.16, castShadow: false},
      {id: 'loki_candle', type: 'point', position: [3.2, 1.35, 1.3], color: '#fb923c', intensity: 6.2, distance: 11, flickerSpeed: 4.2, flickerAmount: 0.14, castShadow: true},
    ],
  }),
  merlin: freezeConfig({
    id: 'merlin', deity: 'Merlin', title: 'Starlight Armillary Tower', mythology: 'Arthurian Arcane',
    backdropImage: 'merlin_scenes.jpg', ceilingType: 'celestial_dome', pillarStyle: 'norse_timber_runestone',
    floorTexturePolyHavenId: 'dark_marble_01', ambientLight: {color: '#141730', intensity: 0.08},
    fog: {color: '#060714', density: 0.03}, asciiShadowTint: '#04050e',
    props: [
      {polyHavenId: 'wooden_table_02', position: [-3.3, 0, 1.3], rotationY: 0.5, scale: 1.0, castsShadow: true},
      {polyHavenId: 'brass_candleholders', position: [-3.1, 0.85, 1.2], scale: 1.15, castsShadow: false},
    ],
    practicalLights: [
      {id: 'merlin_orrery', type: 'point', position: [0, 2.2, -1.6], color: '#a5b4fc', intensity: 6.8, distance: 12, flickerSpeed: 2.0, flickerAmount: 0.08, castShadow: true},
      {id: 'merlin_desk_candle', type: 'point', position: [-3.1, 1.45, 1.2], color: '#fbbf24', intensity: 5.5, distance: 10, flickerSpeed: 3.7, flickerAmount: 0.12, castShadow: true},
    ],
  }),
  thoth: freezeConfig({
    id: 'thoth', deity: 'Thoth', title: 'Lunar Scribe Observatory', mythology: 'Ancient Egyptian',
    backdropImage: 'thoth_scenes.jpg', ceilingType: 'celestial_dome', pillarStyle: 'fluted_gold_marble',
    floorTexturePolyHavenId: 'dark_marble_01', ambientLight: {color: '#161b2c', intensity: 0.08},
    fog: {color: '#070912', density: 0.03}, asciiShadowTint: '#05060d',
    props: [
      {polyHavenId: 'antique_ceramic_vase_01', position: [-3.5, 0, 1.3], scale: 1.4, castsShadow: true},
      {polyHavenId: 'vintage_oil_lamp', position: [3.2, 0, 1.4], scale: 1.35, castsShadow: true},
    ],
    practicalLights: [
      {id: 'thoth_moonbeam', type: 'spot', position: [0, 7.5, -1.2], color: '#bae6fd', intensity: 8.5, distance: 16, castShadow: true},
      {id: 'thoth_oil_lamp', type: 'point', position: [3.2, 1.1, 1.4], color: '#fbbf24', intensity: 5.6, distance: 10, flickerSpeed: 3.3, flickerAmount: 0.1, castShadow: true},
    ],
  }),
  brigid: freezeConfig({
    id: 'brigid', deity: 'Brigid', title: 'Hearthfire Scriptorium', mythology: 'Celtic',
    backdropImage: 'brigid_scenes.jpg', ceilingType: 'timber_vault', pillarStyle: 'norse_timber_runestone',
    floorTexturePolyHavenId: 'stone_floor_02', ambientLight: {color: '#241812', intensity: 0.08},
    fog: {color: '#0e0906', density: 0.031}, asciiShadowTint: '#090604',
    props: [
      {polyHavenId: 'wooden_table_02', position: [-3.3, 0, 1.3], rotationY: 0.45, scale: 1.0, castsShadow: true},
      {polyHavenId: 'lantern_01', position: [-3.1, 0.85, 1.2], scale: 1.2, castsShadow: false},
    ],
    practicalLights: [
      {id: 'brigid_hearth', type: 'point', position: [0, 0.9, -1.5], color: '#ff8a3d', intensity: 7.2, distance: 12, flickerSpeed: 4.5, flickerAmount: 0.15, castShadow: true},
      {id: 'brigid_lantern', type: 'point', position: [-3.1, 1.3, 1.2], color: '#ffd08a', intensity: 5.5, distance: 10, flickerSpeed: 3.4, flickerAmount: 0.11, castShadow: true},
    ],
  }),
  ganesh: freezeConfig({
    id: 'ganesh', deity: 'Ganesh', title: 'Ledger & Abacus Hall', mythology: 'Hindu',
    backdropImage: 'ganesh_scenes.jpg', ceilingType: 'acoustic_shell', pillarStyle: 'fluted_gold_marble',
    floorTexturePolyHavenId: 'marble_01', ambientLight: {color: '#261b12', intensity: 0.09},
    fog: {color: '#0f0a06', density: 0.029}, asciiShadowTint: '#090604',
    props: [
      {polyHavenId: 'brass_candleholders', position: [-3.1, 0, 1.3], scale: 1.4, castsShadow: true},
      {polyHavenId: 'antique_ceramic_vase_01', position: [3.4, 0, 1.3], scale: 1.45, castsShadow: true},
    ],
    practicalLights: [
      {id: 'ganesh_sanctum_key', type: 'spot', position: [0, 7.2, -1.2], color: '#fde68a', intensity: 8.5, distance: 15, castShadow: true},
      {id: 'ganesh_diya', type: 'point', position: [-3.1, 1.35, 1.3], color: '#fb923c', intensity: 5.8, distance: 10, flickerSpeed: 3.8, flickerAmount: 0.12, castShadow: true},
    ],
  }),
  hera: freezeConfig({
    id: 'hera', deity: 'Hera', title: 'Sovereign Vigil Gallery', mythology: 'Classical Greek',
    backdropImage: 'hera_scenes.jpg', ceilingType: 'marble_oculus', pillarStyle: 'fluted_gold_marble',
    floorTexturePolyHavenId: 'dark_marble_01', ambientLight: {color: '#1b1a2e', intensity: 0.08},
    fog: {color: '#090912', density: 0.029}, asciiShadowTint: '#06060c',
    props: [
      {polyHavenId: 'marble_bust_01', position: [3.4, 0, 1.3], rotationY: -0.5, scale: 1.45, castsShadow: true},
      {polyHavenId: 'brass_candleholders', position: [-3.2, 0, 1.3], scale: 1.4, castsShadow: true},
    ],
    practicalLights: [
      {id: 'hera_oculus', type: 'spot', position: [0, 7.8, 0.3], color: '#c7d2fe', intensity: 8.5, distance: 16, castShadow: true},
      {id: 'hera_candelabra', type: 'point', position: [-3.2, 1.4, 1.3], color: '#fcd34d', intensity: 5.5, distance: 10, flickerSpeed: 3.1, flickerAmount: 0.09, castShadow: true},
    ],
  }),
  anubis: freezeConfig({
    id: 'anubis', deity: 'Anubis', title: 'Scales of the Sealed Vault', mythology: 'Ancient Egyptian Underworld',
    backdropImage: 'anubis_scenes.jpg', ceilingType: 'iron_arch', pillarStyle: 'iron_buttress',
    floorTexturePolyHavenId: 'dark_marble_01', ambientLight: {color: '#121520', intensity: 0.06},
    fog: {color: '#06070c', density: 0.037}, asciiShadowTint: '#040509',
    props: [
      {polyHavenId: 'antique_ceramic_vase_01', position: [-3.4, 0, 1.3], scale: 1.45, castsShadow: true},
      {polyHavenId: 'brass_candleholders', position: [3.2, 0, 1.3], scale: 1.45, castsShadow: true},
    ],
    practicalLights: [
      {id: 'anubis_scales_glow', type: 'point', position: [0, 1.0, -1.3], color: '#38bdf8', intensity: 6.2, distance: 11, flickerSpeed: 2.4, flickerAmount: 0.1, castShadow: false},
      {id: 'anubis_brazier', type: 'point', position: [3.2, 1.4, 1.3], color: '#f59e0b', intensity: 6.5, distance: 11, flickerSpeed: 4.6, flickerAmount: 0.16, castShadow: true},
    ],
  }),
  hermes: freezeConfig({
    id: 'hermes', deity: 'Hermes', title: 'Beacon Pier & Telegraph', mythology: 'Mediterranean Maritime',
    backdropImage: 'hermes_scenes.jpg', ceilingType: 'timber_vault', pillarStyle: 'doric_marble',
    floorTexturePolyHavenId: 'cobblestone_floor_01', ambientLight: {color: '#181e2c', intensity: 0.08},
    fog: {color: '#080b12', density: 0.03}, asciiShadowTint: '#05070d',
    props: [
      {polyHavenId: 'wooden_crate_02', position: [-3.5, 0, 1.3], rotationY: 0.35, scale: 1.0, castsShadow: true},
      {polyHavenId: 'lantern_01', position: [3.2, 0, 1.3], scale: 1.35, castsShadow: true},
    ],
    practicalLights: [
      {id: 'hermes_beacon', type: 'spot', position: [1.1, 4.6, -2.0], color: '#fde68a', intensity: 8.8, distance: 15, castShadow: true},
      {id: 'hermes_pier_lantern', type: 'point', position: [3.2, 1.35, 1.3], color: '#ffb454', intensity: 6.0, distance: 10, flickerSpeed: 3.9, flickerAmount: 0.13, castShadow: true},
    ],
  }),
  iris: freezeConfig({
    id: 'iris', deity: 'Iris', title: 'Prism Signal Quay', mythology: 'Classical Greek',
    backdropImage: 'iris_scenes.jpg', ceilingType: 'acoustic_shell', pillarStyle: 'fluted_gold_marble',
    floorTexturePolyHavenId: 'marble_01', ambientLight: {color: '#1c182c', intensity: 0.09},
    fog: {color: '#090712', density: 0.029}, asciiShadowTint: '#06050d',
    props: [
      {polyHavenId: 'lantern_01', position: [-3.2, 0, 1.3], scale: 1.3, castsShadow: true},
      {polyHavenId: 'antique_ceramic_vase_01', position: [3.4, 0, 1.3], scale: 1.4, castsShadow: true},
    ],
    practicalLights: [
      {id: 'iris_prism_key', type: 'spot', position: [0, 6.8, -1.4], color: '#f0abfc', intensity: 7.8, distance: 15, castShadow: true},
      {id: 'iris_signal_lamp', type: 'point', position: [-3.2, 1.35, 1.3], color: '#67e8f9', intensity: 6.0, distance: 11, flickerSpeed: 3.3, flickerAmount: 0.11, castShadow: true},
    ],
  }),
  gaia: freezeConfig({
    id: 'gaia', deity: 'Gaia', title: 'Primordial Root Core', mythology: 'Primordial Earth',
    backdropImage: 'gaia_scenes.jpg', ceilingType: 'basalt_cave', pillarStyle: 'basalt_spire',
    floorTexturePolyHavenId: 'stone_floor_02', ambientLight: {color: '#10221c', intensity: 0.08},
    fog: {color: '#060e0b', density: 0.033}, asciiShadowTint: '#040907',
    props: [
      {polyHavenId: 'namaqualand_boulder_02', position: [-3.6, 0, 1.4], scale: 1.15, castsShadow: true},
      {polyHavenId: 'rock_boulder_dry_01', position: [3.6, 0, 1.4], scale: 1.05, castsShadow: true},
    ],
    practicalLights: [
      {id: 'gaia_heart_core', type: 'point', position: [0, 1.1, -1.3], color: '#34d399', intensity: 7.5, distance: 12, flickerSpeed: 1.8, flickerAmount: 0.1, castShadow: true},
      {id: 'gaia_root_crown', type: 'point', position: [0, 6.6, 0.2], color: '#67e8f9', intensity: 4.5, distance: 14, castShadow: false},
    ],
  }),
})

export function getRealmConfig(godId) {
  return REALM_CONFIGS[godId] ?? REALM_CONFIGS.odin
}
