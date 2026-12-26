// Phase 3: Unified Biome Specification Schema — preserves existing Cityscape + Townie Meadow ('classic') intact,
// and duplicates the exact schema pattern to scale into 4 Alien Wilderness + Paired Topped City biomes.
import {MYR5_SURFACE_STYLES} from './myr5-shading.js'

export const TOPPER_STYLES = Object.freeze([
  'glassDome', 'cyberpunk', 'pagoda',
  'treehouse', 'castle', 'island',
  'lighthouse', 'modern', 'mansion',
  'jukebox', 'containers', 'cabin',
])

export const BIOME_ORDER = Object.freeze([
  'classic',
  'xenon_crystal',
  'crimson_mycelia',
  'aether_reef',
  'obsidian_volt',
  'ember_forge',
  'red_desert',
])

export const BIOME_SPECS = Object.freeze({
  // Classic HexGenieOS Cityscape + Wilderness baseline (clean bright sky so physical city neon & lamps pop!)
  classic: Object.freeze({
    id: 'classic',
    name: 'HexGenie Classic',
    kind: 'classic',
    sky: {
      zenith: '#0e1530', high: '#1d2852', low: '#384574', glow: '#ffd898',
      fog: '#1c264c', fogDensity: 0.0036, sun: '#fff0d6', ambient: '#b8dcff', soil: '#463854',
    },
    ascii: {shadowTint: '#060814', blackThreshold: 0.018, contrast: 1.22, colorQuantize: 18.0},
    terrain: {grass: '#3d995a', tip: '#8ee682', soil: '#6e5244', heat: '#ff7842'},
    wilderness: {
      propKind: 'none',
      primary: '#5fa873', secondary: '#3a2c48', accent: '#ffd98a',
      surfaceId: MYR5_SURFACE_STYLES.bark_root, finish: 'matte',
      propCount: 0,
    },
    city: {
      shaftStyle: 'classic',
      primary: '#8a7ba0', secondary: '#2c2540', accent: '#ffcf8a', glow: '#6ff0da',
      surfaceId: MYR5_SURFACE_STYLES.mineral_slab, finish: 'matte',
      topperStyles: [], // classic stays purely intact without alien toppers
    },
  }),

  // Alien Biome 1: Xenon Crystal Wilds & Spire City
  xenon_crystal: Object.freeze({
    id: 'xenon_crystal',
    name: 'Xenon Crystal',
    kind: 'alien_wilderness',
    sky: {
      zenith: '#061a38', high: '#12396e', low: '#26659e', glow: '#5bf5ff',
      fog: '#143866', fogDensity: 0.0042, sun: '#b8fbff', ambient: '#7ce0ff', soil: '#1e355c',
    },
    ascii: {shadowTint: '#040b1a', blackThreshold: 0.018, contrast: 1.24, colorQuantize: 18.0},
    terrain: {grass: '#1e6b78', tip: '#6ff0da', soil: '#1c2a48', heat: '#54e8ff'},
    wilderness: {
      propKind: 'crystal_spire',
      primary: '#4fe8ff', secondary: '#1c184d', accent: '#c97dff',
      surfaceId: MYR5_SURFACE_STYLES.amethyst_facet, finish: 'glitter',
      propCount: 22,
    },
    city: {
      shaftStyle: 'hex',
      primary: '#3f6fa6', secondary: '#111b36', accent: '#6ff0da', glow: '#b87aff',
      surfaceId: MYR5_SURFACE_STYLES.frost_ice, finish: 'glaze',
      topperStyles: ['glassDome', 'cyberpunk', 'pagoda'],
    },
  }),

  // Alien Biome 2: Crimson Mycelial Wilds & Canopy Megapolis
  crimson_mycelia: Object.freeze({
    id: 'crimson_mycelia',
    name: 'Crimson Mycelia',
    kind: 'alien_wilderness',
    sky: {
      zenith: '#24081a', high: '#52163b', low: '#8c2856', glow: '#ff66cc',
      fog: '#481432', fogDensity: 0.0044, sun: '#ffc89e', ambient: '#ff8cc8', soil: '#522038',
    },
    ascii: {shadowTint: '#12040e', blackThreshold: 0.018, contrast: 1.24, colorQuantize: 18.0},
    terrain: {grass: '#7a2b46', tip: '#ff9c6e', soil: '#3d1924', heat: '#ff5d7c'},
    wilderness: {
      propKind: 'mycelium_cap',
      primary: '#e05378', secondary: '#361224', accent: '#ffd166',
      surfaceId: MYR5_SURFACE_STYLES.mycelium, finish: 'watercolor',
      propCount: 24,
    },
    city: {
      shaftStyle: 'stepped',
      primary: '#9e3e58', secondary: '#29101c', accent: '#ffc27a', glow: '#ff6b8b',
      surfaceId: MYR5_SURFACE_STYLES.ember_char, finish: 'marbled',
      topperStyles: ['treehouse', 'castle', 'island'],
    },
  }),

  // Alien Biome 3: Aether Coral Abyss & Pearl Citadel
  aether_reef: Object.freeze({
    id: 'aether_reef',
    name: 'Aether Reef',
    kind: 'alien_wilderness',
    sky: {
      zenith: '#08242c', high: '#144c54', low: '#26807c', glow: '#8cffcb',
      fog: '#13464d', fogDensity: 0.0040, sun: '#d4ffe8', ambient: '#84f5df', soil: '#1b474a',
    },
    ascii: {shadowTint: '#041216', blackThreshold: 0.018, contrast: 1.22, colorQuantize: 18.0},
    terrain: {grass: '#26786a', tip: '#9effc8', soil: '#1a383a', heat: '#6ff0da'},
    wilderness: {
      propKind: 'coral_arch',
      primary: '#4be0b8', secondary: '#13363b', accent: '#ffe082',
      surfaceId: MYR5_SURFACE_STYLES.abyssal_pearl, finish: 'pearl',
      propCount: 20,
    },
    city: {
      shaftStyle: 'hex',
      primary: '#3f8a82', secondary: '#10292e', accent: '#ffe18c', glow: '#78ffe0',
      surfaceId: MYR5_SURFACE_STYLES.ceramic_gold, finish: 'pearl',
      topperStyles: ['lighthouse', 'modern', 'mansion'],
    },
  }),

  // Alien Biome 4: Obsidian Volt Wastes & Neon Ziggurat
  obsidian_volt: Object.freeze({
    id: 'obsidian_volt',
    name: 'Obsidian Volt',
    kind: 'alien_wilderness',
    sky: {
      zenith: '#14082e', high: '#321466', low: '#6624a3', glow: '#ff4df0',
      fog: '#2c1259', fogDensity: 0.0042, sun: '#ecc8ff', ambient: '#b894ff', soil: '#361b5c',
    },
    ascii: {shadowTint: '#090418', blackThreshold: 0.018, contrast: 1.25, colorQuantize: 18.0},
    terrain: {grass: '#3b2663', tip: '#b388ff', soil: '#1d1230', heat: '#ff4df0'},
    wilderness: {
      propKind: 'volt_monolith',
      primary: '#7b4dff', secondary: '#140b24', accent: '#ff52d9',
      surfaceId: MYR5_SURFACE_STYLES.obsidian_violet, finish: 'brushed-metal',
      propCount: 22,
    },
    city: {
      shaftStyle: 'deco',
      primary: '#4f3b80', secondary: '#120a22', accent: '#5df2ff', glow: '#ff52d9',
      surfaceId: MYR5_SURFACE_STYLES.machined_circuit, finish: 'polished-metal',
      topperStyles: ['jukebox', 'containers', 'cabin'],
    },
  }),

  // Biome 6: Ember Forge, home of the chest coaches: slag chimneys, iron and embers
  ember_forge: Object.freeze({
    id: 'ember_forge',
    name: 'Ember Forge',
    kind: 'alien_wilderness',
    sky: {
      zenith: '#140a0c', high: '#38161a', low: '#7a3018', glow: '#ff9a3c',
      fog: '#3a1a14', fogDensity: 0.0046, sun: '#ffc48a', ambient: '#e8a684', soil: '#4a2a20',
    },
    ascii: {shadowTint: '#0e0606', blackThreshold: 0.018, contrast: 1.24, colorQuantize: 18.0},
    terrain: {grass: '#5a4038', tip: '#e08a4a', soil: '#2c1c18', heat: '#ff6a20'},
    mist: {colour: '#6a3a2a', lit: '#ffb070'},
    wilderness: {
      propKind: 'slag_chimney',
      primary: '#a65a34', secondary: '#241614', accent: '#ffb04a',
      surfaceId: MYR5_SURFACE_STYLES.basalt_lava, finish: 'matte',
      propCount: 22,
    },
    city: {
      shaftStyle: 'stepped',
      primary: '#8a5a48', secondary: '#1e1414', accent: '#d8a05a', glow: '#ff7a2a',
      surfaceId: MYR5_SURFACE_STYLES.brass_gear, finish: 'brushed-metal',
      topperStyles: ['containers', 'castle', 'cyberpunk'],
    },
  }),

  // Biome 7: Red Desert, home of the martial-arts coaches: obelisks, sandstone and lapis
  red_desert: Object.freeze({
    id: 'red_desert',
    name: 'Red Desert',
    kind: 'alien_wilderness',
    sky: {
      zenith: '#101a3c', high: '#2c3a6a', low: '#b06a4a', glow: '#ffcf7a',
      fog: '#5a3c38', fogDensity: 0.0038, sun: '#ffe2ae', ambient: '#e0c2a8', soil: '#6a4632',
    },
    ascii: {shadowTint: '#0c0a14', blackThreshold: 0.018, contrast: 1.22, colorQuantize: 18.0},
    terrain: {grass: '#b8804a', tip: '#f0c884', soil: '#7a4c30', heat: '#ffb84a'},
    mist: {colour: '#b07a52', lit: '#ffdca0'},
    wilderness: {
      propKind: 'obelisk',
      primary: '#c88a52', secondary: '#4a2c22', accent: '#3fb8c8',
      surfaceId: MYR5_SURFACE_STYLES.ivory_bone, finish: 'matte',
      propCount: 20,
    },
    city: {
      shaftStyle: 'deco',
      primary: '#c49a68', secondary: '#3a2620', accent: '#e8c878', glow: '#46d0d8',
      surfaceId: MYR5_SURFACE_STYLES.reef_stone, finish: 'matte',
      topperStyles: ['pagoda', 'mansion', 'glassDome'],
    },
  }),
})

export function getBiomeSpec(id) {
  return BIOME_SPECS[id] ?? BIOME_SPECS.classic
}

export function validateBiomeSpec(spec) {
  const errors = []
  if (!spec || typeof spec !== 'object') return {ok: false, errors: ['spec missing']}
  if (!spec.id || !spec.name) errors.push('missing id/name')
  for (const k of ['zenith', 'high', 'low', 'glow', 'fog', 'sun', 'ambient', 'soil']) {
    if (!spec.sky?.[k]) errors.push(`missing sky.${k}`)
  }
  for (const k of ['grass', 'tip', 'soil', 'heat']) {
    if (!spec.terrain?.[k]) errors.push(`missing terrain.${k}`)
  }
  if (!spec.wilderness || typeof spec.wilderness.propCount !== 'number') errors.push('missing wilderness spec')
  if (!spec.city || !Array.isArray(spec.city.topperStyles)) errors.push('missing city spec')
  for (const t of spec.city?.topperStyles ?? []) {
    if (!TOPPER_STYLES.includes(t)) errors.push(`unknown topperStyle ${t}`)
  }
  return {ok: errors.length === 0, errors}
}
