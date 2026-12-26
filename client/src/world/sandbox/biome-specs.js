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
])

export const BIOME_SPECS = Object.freeze({
  // Existing intact Cityscape + Wilderness baseline (never altered)
  classic: Object.freeze({
    id: 'classic',
    name: 'Earth Classic',
    kind: 'classic',
    sky: {
      zenith: '#040714', high: '#101433', low: '#2d234a', glow: '#9c6c78',
      fog: '#101433', fogDensity: 0.0055, sun: '#ffdcb4', ambient: '#b3a4e8', soil: '#3a2c48',
    },
    ascii: {shadowTint: '#060710', blackThreshold: 0.030, contrast: 1.32, colorQuantize: 14.0},
    terrain: {grass: '#3f7055', tip: '#9fd08a', soil: '#4a3a4c', heat: '#ff7a2c'},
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
      zenith: '#020917', high: '#0a1f3d', low: '#1b3d63', glow: '#5bf5ff',
      fog: '#091b33', fogDensity: 0.0052, sun: '#9ef5ff', ambient: '#62b6ff', soil: '#14233b',
    },
    ascii: {shadowTint: '#030812', blackThreshold: 0.030, contrast: 1.35, colorQuantize: 14.0},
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
      zenith: '#14030b', high: '#300c1e', low: '#5e1d30', glow: '#ff9654',
      fog: '#290a18', fogDensity: 0.0056, sun: '#ffb482', ambient: '#d46c8e', soil: '#3b1521',
    },
    ascii: {shadowTint: '#0d0308', blackThreshold: 0.032, contrast: 1.35, colorQuantize: 14.0},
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
      zenith: '#031214', high: '#0b2d30', low: '#1b5450', glow: '#8cffcb',
      fog: '#0a2629', fogDensity: 0.0050, sun: '#c7ffe0', ambient: '#6fd9c4', soil: '#122e30',
    },
    ascii: {shadowTint: '#030c0d', blackThreshold: 0.046, contrast: 1.32, colorQuantize: 14.0},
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
      zenith: '#080314', high: '#190b33', low: '#36165c', glow: '#d966ff',
      fog: '#140929', fogDensity: 0.0054, sun: '#e0b3ff', ambient: '#9670ff', soil: '#201136',
    },
    ascii: {shadowTint: '#06030d', blackThreshold: 0.048, contrast: 1.36, colorQuantize: 14.0},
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
