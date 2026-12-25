// Dual-theme configuration presets for the World Tree 3D environment.
// Supports instant O(1) swap between Arcane/Organic (9963.jpg) and Steampunk/Clockwork (9962.jpg).

export const THEME_IDS = Object.freeze(['arcane', 'steampunk'])
export const DEFAULT_THEME = 'arcane'
export const THEME_STORAGE_KEY = 'hexgenie-worldtree-theme'

export const THEMES = Object.freeze({
  arcane: Object.freeze({
    id: 'arcane',
    label: 'Arcane',
    title: 'Arcane / Organic',
    sky: Object.freeze(['#0c1438', '#2f3d7c', '#9d7ba8', '#ffcf96']),
    fogDensity: 0.0046,
    sunColor: '#ffe0ba',
    sunIntensity: 2.75,
    hemiSky: '#a8b7f0',
    hemiGround: '#3d3048',
    hemiIntensity: 1.45,
    bark: '#6a4939',
    barkSap: '#7af5dc',
    barkRoughness: 0.92,
    foliageHueBase: 0.28,
    foliageHueSpan: 0.14,
    foliageGoldHue: 0.12,
    foliageSat: 0.52,
    foliageLight: 0.34,
    accentLights: Object.freeze({
      crown: Object.freeze({color: '#8cecff', intensity: 14, distance: 18}),
      spine: Object.freeze({color: '#ffbe73', intensity: 11, distance: 16}),
      core: Object.freeze({color: '#6ce8ff', intensity: 13, distance: 18}),
    }),
    materials: Object.freeze({
      wood: Object.freeze({color: '#7a5234', roughness: 0.86, metalness: 0.04}),
      stone: Object.freeze({color: '#8a8298', roughness: 0.88, metalness: 0.06}),
      brass: Object.freeze({color: '#c9a35f', roughness: 0.38, metalness: 0.72}),
      iron: Object.freeze({color: '#505768', roughness: 0.62, metalness: 0.55}),
      gold: Object.freeze({color: '#f2c86b', roughness: 0.28, metalness: 0.82}),
      crystal: Object.freeze({color: '#8ee7ff', roughness: 0.18, metalness: 0.15, emissive: '#38b5d8', emissiveIntensity: 0.65}),
      glass: Object.freeze({color: '#b8e8ff', roughness: 0.12, metalness: 0.1, emissive: '#2c6f9c', emissiveIntensity: 0.25}),
      water: Object.freeze({color: '#4fc7d8', roughness: 0.16, metalness: 0.12, emissive: '#1e6e88', emissiveIntensity: 0.42}),
      lava: Object.freeze({color: '#ff7b29', roughness: 0.35, metalness: 0.0, emissive: '#ff4e14', emissiveIntensity: 2.1}),
      parchment: Object.freeze({color: '#e8d4ad', roughness: 0.85, metalness: 0.0}),
      roof: Object.freeze({color: '#e2be68', roughness: 0.42, metalness: 0.45}),
      ice: Object.freeze({color: '#aee9ff', roughness: 0.2, metalness: 0.12, emissive: '#4ba3d9', emissiveIntensity: 0.52}),
      glowCrown: Object.freeze({color: '#9bf5ff', emissive: '#78e8ff', emissiveIntensity: 2.2}),
      glowWarm: Object.freeze({color: '#ffd08a', emissive: '#ffab4c', emissiveIntensity: 1.7}),
      glowCool: Object.freeze({color: '#8fe6ff', emissive: '#4bc6ff', emissiveIntensity: 1.7}),
      glowForge: Object.freeze({color: '#ffaa55', emissive: '#ff5d1a', emissiveIntensity: 2.3}),
      glowNature: Object.freeze({color: '#7ff0d4', emissive: '#4ed9b2', emissiveIntensity: 1.45}),
      glowWard: Object.freeze({color: '#a3c9ff', emissive: '#6aa4ff', emissiveIntensity: 1.5}),
    }),
    conduits: Object.freeze({
      molten: '#ff6420',
      energy: '#66ecff',
      neural: '#ffd878',
      pneumatic: '#e0a960',
      ward: '#84b8ff',
      bridge: '#947352',
    }),
    hud: Object.freeze({
      bgTop: '#0c1438',
      bgBottom: '#2f3d7c',
      ring: 'rgba(140, 236, 255, 0.32)',
      nodeFill: '#150e2b',
    }),
  }),
  steampunk: Object.freeze({
    id: 'steampunk',
    label: 'Steampunk',
    title: 'Steampunk / Clockwork',
    sky: Object.freeze(['#2c2420', '#705845', '#b98f64', '#f4cc8e']),
    fogDensity: 0.0054,
    sunColor: '#ffd99e',
    sunIntensity: 2.95,
    hemiSky: '#d9be98',
    hemiGround: '#3d2c20',
    hemiIntensity: 1.38,
    bark: '#6e4e38',
    barkSap: '#ffb357',
    barkRoughness: 0.62,
    foliageHueBase: 0.09,
    foliageHueSpan: 0.06,
    foliageGoldHue: 0.11,
    foliageSat: 0.54,
    foliageLight: 0.36,
    accentLights: Object.freeze({
      crown: Object.freeze({color: '#ffd480', intensity: 14, distance: 18}),
      spine: Object.freeze({color: '#ffaa55', intensity: 12, distance: 16}),
      core: Object.freeze({color: '#ff8833', intensity: 14, distance: 18}),
    }),
    materials: Object.freeze({
      wood: Object.freeze({color: '#6b472b', roughness: 0.72, metalness: 0.12}),
      stone: Object.freeze({color: '#686460', roughness: 0.82, metalness: 0.18}),
      brass: Object.freeze({color: '#c9964c', roughness: 0.3, metalness: 0.82}),
      iron: Object.freeze({color: '#4d525c', roughness: 0.52, metalness: 0.72}),
      gold: Object.freeze({color: '#e5b254', roughness: 0.26, metalness: 0.86}),
      crystal: Object.freeze({color: '#ffd894', roughness: 0.22, metalness: 0.35, emissive: '#d99136', emissiveIntensity: 0.7}),
      glass: Object.freeze({color: '#d8e0cf', roughness: 0.14, metalness: 0.18, emissive: '#8f7d4c', emissiveIntensity: 0.2}),
      water: Object.freeze({color: '#5b8f94', roughness: 0.22, metalness: 0.2, emissive: '#284d54', emissiveIntensity: 0.28}),
      lava: Object.freeze({color: '#ff8533', roughness: 0.34, metalness: 0.05, emissive: '#ff5d14', emissiveIntensity: 2.2}),
      parchment: Object.freeze({color: '#dcc194', roughness: 0.84, metalness: 0.02}),
      roof: Object.freeze({color: '#9e5c34', roughness: 0.48, metalness: 0.58}),
      ice: Object.freeze({color: '#606a74', roughness: 0.42, metalness: 0.74, emissive: '#283440', emissiveIntensity: 0.24}),
      glowCrown: Object.freeze({color: '#ffe099', emissive: '#ffb84d', emissiveIntensity: 2.15}),
      glowWarm: Object.freeze({color: '#ffc670', emissive: '#ff9033', emissiveIntensity: 1.85}),
      glowCool: Object.freeze({color: '#e6d8be', emissive: '#bfa47a', emissiveIntensity: 1.45}),
      glowForge: Object.freeze({color: '#ffae52', emissive: '#ff6614', emissiveIntensity: 2.4}),
      glowNature: Object.freeze({color: '#e6c073', emissive: '#cc8f3c', emissiveIntensity: 1.4}),
      glowWard: Object.freeze({color: '#a8b8c8', emissive: '#6e8ba6', emissiveIntensity: 1.35}),
    }),
    conduits: Object.freeze({
      molten: '#ff7020',
      energy: '#ffa844',
      neural: '#ffd87a',
      pneumatic: '#c98848',
      ward: '#8ca6bf',
      bridge: '#8a6842',
    }),
    hud: Object.freeze({
      bgTop: '#2c2420',
      bgBottom: '#705845',
      ring: 'rgba(240, 184, 104, 0.34)',
      nodeFill: '#241911',
    }),
  }),
})

export function normalizeTheme(id) {
  return id === 'steampunk' ? 'steampunk' : DEFAULT_THEME
}

export function nextTheme(id) {
  return normalizeTheme(id) === 'arcane' ? 'steampunk' : 'arcane'
}

export function readSavedTheme(storage) {
  try {
    const raw = storage?.getItem?.(THEME_STORAGE_KEY)
    return raw ? normalizeTheme(raw) : DEFAULT_THEME
  } catch {
    return DEFAULT_THEME
  }
}

export function applyPlaceLighting(place, themeId) {
  const cfg = THEMES[normalizeTheme(themeId)]
  if (place?.sun) {
    place.sun.color.set(cfg.sunColor)
    place.sun.intensity = cfg.sunIntensity
  }
  if (place?.fill) {
    place.fill.color.set(cfg.hemiSky)
    place.fill.groundColor.set(cfg.hemiGround)
    place.fill.intensity = cfg.hemiIntensity
  }
  return cfg
}

export function saveTheme(storage, id) {
  const clean = normalizeTheme(id)
  try {
    storage?.setItem?.(THEME_STORAGE_KEY, clean)
    return true
  } catch {
    return false
  }
}
