// Pure zero-THREE constants and safety-clamping logic for the Horror Haunt Basement.
// Re-exported by haunt-bodycam-pass.js, haunt-monster-material.js, and basement-scene.js
// so both browser WebGL2 modules and plain Node unit tests share one source of truth.

export const BASEMENT_BOUNDS = Object.freeze({
  minX: -7.2,
  maxX: 7.2,
  minZ: -6.2,
  maxZ: 6.2,
  height: 3.4,
  eyeHeight: 1.55,
  exitPos: Object.freeze({x: -6.2, y: 0, z: -5.2}),
  exitRadius: 1.65,
})

// Exact BodycamDarknessSettings.cs defaults
export const BODYCAM_DEFAULTS = Object.freeze({
  bodycamEnabled: true,
  grainAndDistortionEnabled: true,
  darknessStrength: 0.85,
  flashlightIntensity: 1.0,
  flashlightInnerRadius: 0.12,
  flashlightOuterRadius: 0.55,
  flashlightFlicker: 0.06,
  ambientFloor: 0.07,
  kidMode: false,
  kidModeMaxGrainStrength: 0.045,
  grainStrength: 0.036,
  grainSize: 1.6,
  vignetteStrength: 0.55,
  scanlineStrength: 0.0,
  macroblockStrength: 0.0,
  trackingBandStrength: 0.5,
  barrelDistortionStrength: 0.06,
  chromaBleedStrength: 0.035,
  chromaBaseline: 0.3,
  genreTint: [0.85, 1.0, 0.9],
  genreTintStrength: 0.25,
  exposure: 1.15,
  acesMix: 0.65,
  blackLift: 0.035,
  saturation: 0.85,
  depthFogDensity: 0.24,
  flashlightRangeMeters: 4.2,
})

// Exact HauntStyle.cs WorldModes dictionary (modes 0..13)
export const WORLD_MODES = Object.freeze({
  real_room_clean: 0,
  toybox_clean: 0,
  stopmotion_clean: 0,
  bodycam_dark: 1,
  cel_poster: 2,
  cel_toybox: 3,
  crt_phosphor: 4,
  bayer_crt: 5,
  torn_paper: 6,
  ps1_bodycam: 7,
  depth_pixel_world: 8,
  ascii_matrix: 9,
  watercolor_storybook: 10,
  ink_crosshatch: 11,
  gouache_oil: 12,
  knit_tactile: 13,
})

function parseHexColor(hex, fallback) {
  if (typeof hex !== 'string' || !/^#?[0-9a-fA-F]{6}$/.test(hex)) return fallback
  const s = hex.startsWith('#') ? hex.slice(1) : hex
  return [parseInt(s.slice(0, 2), 16) / 255, parseInt(s.slice(2, 4), 16) / 255, parseInt(s.slice(4, 6), 16) / 255]
}

// Compute effective safety-clamped parameters for tests and shader uniforms alike.
export function computeEffectiveBodycamParams(settings, preset = null) {
  const kid = Boolean(settings.kidMode)
  const ws = preset?.worldStyle || null
  const engineName = ws?.engine || 'bodycam_dark'
  const worldMode = WORLD_MODES[engineName] ?? 1
  const rawFloor = Number.isFinite(ws?.walkFloor) ? ws.walkFloor : (kid ? 0.40 : 0.22)
  const walkFloor = Math.max(rawFloor, kid ? 0.40 : 0.22)
  const rawMix = Number.isFinite(ws?.stylizeStrength) ? ws.stylizeStrength : (worldMode >= 2 ? 0.85 : 0.0)
  const worldMix = Math.min(Math.max(0, rawMix), kid ? 0.60 : 1.0)
  const rawGrain = Number.isFinite(ws?.grain) ? ws.grain : settings.grainStrength
  const grain = kid ? Math.min(Math.max(0, rawGrain), settings.kidModeMaxGrainStrength) : Math.max(0, rawGrain)
  const scanline = kid ? 0.0 : (Number.isFinite(ws?.scanlines) ? ws.scanlines : settings.scanlineStrength)
  const trackingBand = kid ? 0.0 : settings.trackingBandStrength
  const rawPixel = Number.isFinite(ws?.pixelSize) ? ws.pixelSize : 1.0
  const pixelSize = Math.min(Math.max(1.0, rawPixel), kid ? 2.0 : 4.0)
  const darkness = ws?.engine === 'real_room_clean' || ws?.engine === 'toybox_clean' || ws?.engine === 'stopmotion_clean'
    ? (kid ? 0.18 : 0.35)
    : (Number.isFinite(ws?.darkness) ? ws.darkness : settings.darknessStrength)
  const tint = ws?.tint ? parseHexColor(ws.tint, settings.genreTint) : settings.genreTint
  const tintStrength = Number.isFinite(ws?.tintStrength) ? ws.tintStrength : settings.genreTintStrength
  const dropout = kid ? 0.0 : (settings.dropout || 0)
  return {
    kidMode: kid,
    worldMode,
    engineName,
    worldMix,
    walkFloor,
    grain,
    scanline,
    trackingBand,
    pixelSize,
    darkness: kid ? Math.min(darkness, 0.55) : darkness,
    tint,
    tintStrength,
    dropout,
    cell: Number.isFinite(ws?.cell) ? ws.cell : 8.0,
    steps: Number.isFinite(ws?.steps) ? ws.steps : 5.0,
    inkOn: Number.isFinite(ws?.ink) ? ws.ink : 0.65,
    tooth: Number.isFinite(ws?.tooth) ? ws.tooth : 0.55,
    dither: Number.isFinite(ws?.dither) ? ws.dither : 0.85,
  }
}

const C = (r, g, b) => [r, g, b]
const Red = C(1, 0.10, 0.03)
const Amber = C(1, 0.50, 0.08)
const Sick = C(0.55, 1, 0.15)
const Cold = C(0.55, 0.85, 1)
const Milk = C(0.95, 0.93, 0.75)
const Violet = C(0.65, 0.25, 1)

// Exact MonsterBody.cs Looks dictionary (all 34 haunts)
export const HAUNT_MONSTER_LOOKS = Object.freeze({
  minotaur: {skin: 'fur', height: 2.3, tint: C(1.3, 1.1, 1), eye: Red, tile: 1.1, wet: 0.45, gore: 0.32, flap: 0, writhe: 0.15},
  cerberus: {skin: 'fur', height: 1.5, tint: C(0.9, 0.75, 0.75), eye: Amber, tile: 1.1, wet: 0.6, gore: 0.32, flap: 0, writhe: 0.15},
  'crimson-jack': {skin: 'cloth', height: 1.95, tint: C(0.75, 0.35, 0.32), eye: Milk, tile: 1.1, wet: 0.45, gore: 0.6, flap: 0, writhe: 0.15},
  clown: {skin: 'dead', height: 1.9, tint: C(1.25, 1.1, 1.1), eye: Milk, tile: 1.1, wet: 0.7, gore: 1.0, flap: 0, writhe: 0.15},
  scarecrow: {skin: 'cloth', height: 1.95, tint: C(1, 0.85, 0.6), eye: Amber, tile: 1.1, wet: 0.1, gore: 0.6, flap: 0, writhe: 0.15},
  darkness: {skin: 'smoke', height: 2.2, tint: C(0.3, 0.28, 0.36), eye: Violet, tile: 1.1, wet: 0.45, gore: 0, flap: 0, writhe: 1.0},
  brute: {skin: 'dead', height: 2.2, tint: C(0.85, 0.8, 0.7), eye: Milk, tile: 1.1, wet: 0.45, gore: 0.8, flap: 0, writhe: 0.15},
  spitter: {skin: 'dead', height: 1.85, tint: C(0.85, 0.85, 0.5), eye: Sick, tile: 1.1, wet: 1.0, gore: 0.4, flap: 0, writhe: 0.15},
  'deep-one': {skin: 'slime', height: 2.1, tint: C(0.7, 1, 0.9), eye: Sick, tile: 1.1, wet: 1.0, gore: 0.3, flap: 0, writhe: 0.15},
  shoggoth: {skin: 'slime', height: 2.2, tint: C(0.9, 0.8, 1), eye: Sick, tile: 1.1, wet: 1.0, gore: 0.4, flap: 0, writhe: 0.8},
  'star-spawn': {skin: 'slime', height: 2.0, tint: C(1.3, 1.2, 0.9), eye: Violet, tile: 1.1, wet: 0.9, gore: 0.5, flap: 0, writhe: 1.0},
  queen: {skin: 'chitin', height: 1.8, tint: C(1.2, 0.8, 0.6), eye: Red, tile: 1.1, wet: 0.9, gore: 0.4, flap: 0, writhe: 0.15},
  hunter: {skin: 'scales', height: 2.1, tint: C(1, 1, 0.8), eye: Amber, tile: 1.1, wet: 0.7, gore: 0.4, flap: 0, writhe: 0.15},
  moult: {skin: 'chitin', height: 2.1, tint: C(0.9, 1.3, 1.5), eye: Red, tile: 1.1, wet: 1.0, gore: 0.5, flap: 0, writhe: 0.15},
  llorona: {skin: 'dead', height: 1.9, tint: C(1.15, 1.2, 1.3), eye: Cold, tile: 1.1, wet: 0.8, gore: 0.25, flap: 0, writhe: 0.8},
  hanged: {skin: 'dead', height: 2.2, tint: C(1, 0.95, 0.85), eye: Milk, tile: 1.1, wet: 0.45, gore: 0.5, flap: 0, writhe: 0.15},
  drowned: {skin: 'dead', height: 1.8, tint: C(0.6, 0.9, 0.9), eye: Milk, tile: 1.1, wet: 1.0, gore: 0.2, flap: 0, writhe: 0.15},
  demon: {skin: 'char', height: 2.3, tint: C(1, 0.75, 0.7), eye: Red, tile: 1.1, wet: 0.45, gore: 0.5, flap: 0, writhe: 0.5},
  lamp: {skin: 'smoke', height: 2.2, tint: C(0.75, 0.75, 0.85), eye: Amber, tile: 1.1, wet: 0.45, gore: 0, flap: 0, writhe: 0.9},
  dracula: {skin: 'dead', height: 2.0, tint: C(0.55, 0.45, 0.5), eye: Red, tile: 1.1, wet: 0.45, gore: 0.7, flap: 0, writhe: 0.15},
  camazotz: {skin: 'flesh', height: 1.8, tint: C(0.55, 0.4, 0.4), eye: Red, tile: 1.1, wet: 0.7, gore: 0.6, flap: 0.45, writhe: 0.15},
  werewolf: {skin: 'fur', height: 2.1, tint: C(1.3, 1.35, 1.45), eye: Amber, tile: 1.1, wet: 0.45, gore: 0.32, flap: 0, writhe: 0.15},
  leviathan: {skin: 'scales', height: 2.2, tint: C(0.6, 0.9, 1), eye: Amber, tile: 1.1, wet: 1.0, gore: 0.3, flap: 0, writhe: 0.15},
  kraken: {skin: 'slime', height: 1.7, tint: C(1.1, 0.7, 0.65), eye: Amber, tile: 1.1, wet: 1.0, gore: 0.4, flap: 0, writhe: 1.0},
  guardian: {skin: 'stone', height: 2.3, tint: C(0.85, 0.95, 0.85), eye: Cold, tile: 1.1, wet: 0.1, gore: 0.2, flap: 0, writhe: 0.15},
  golem: {skin: 'stone', height: 2.2, tint: C(1.2, 0.85, 0.65), eye: Amber, tile: 1.1, wet: 0.3, gore: 0.6, flap: 0, writhe: 0.15},
  pharaoh: {skin: 'bandage', height: 2.0, tint: C(1, 0.9, 0.7), eye: Amber, tile: 1.1, wet: 0.1, gore: 0.5, flap: 0, writhe: 0.15},
  sage: {skin: 'cloth', height: 2.0, tint: C(0.5, 0.5, 0.7), eye: Violet, tile: 1.1, wet: 0.2, gore: 0.3, flap: 0, writhe: 0.15},
  fairy: {skin: 'flesh', height: 1.7, tint: C(1, 0.85, 1), eye: Sick, tile: 1.1, wet: 0.7, gore: 0.5, flap: 0.2, writhe: 0.15},
  troll: {skin: 'dead', height: 2.3, tint: C(0.75, 0.85, 0.6), eye: Amber, tile: 1.1, wet: 0.45, gore: 0.6, flap: 0, writhe: 0.15},
  talos: {skin: 'rust', height: 2.2, tint: C(1.3, 1, 0.6), eye: Amber, tile: 1.1, wet: 0.45, gore: 0.3, flap: 0, writhe: 0.15},
  mimic: {skin: 'rust', height: 1.9, tint: C(1.1, 1.1, 1.1), eye: Red, tile: 1.1, wet: 0.45, gore: 0.8, flap: 0, writhe: 0.15},
  mech: {skin: 'rust', height: 2.4, tint: C(0.9, 0.95, 0.85), eye: Red, tile: 1.1, wet: 0.45, gore: 0.5, flap: 0, writhe: 0.15},
  flood: {skin: 'dead', height: 2.0, tint: C(0.58, 0.86, 0.95), eye: Cold, tile: 1.1, wet: 1.0, gore: 0.15, flap: 0, writhe: 0.5},
})

export const TITAN_IDS = Object.freeze([
  'troll', 'minotaur', 'kraken', 'leviathan', 'queen', 'shoggoth',
  'camazotz', 'werewolf', 'brute', 'cerberus', 'demon', 'mech',
])

const GLB_ALIAS = Object.freeze({
  guardian: 'foe-talos',
  flood: 'foe-drowned',
  hanged: 'foe-m-wraith',
})

export function resolveHauntAssetId(hauntId) {
  if (GLB_ALIAS[hauntId]) return GLB_ALIAS[hauntId]
  if (TITAN_IDS.includes(hauntId)) return `titan-${hauntId}`
  return `foe-${hauntId}`
}

export function getHauntLook(hauntId) {
  return HAUNT_MONSTER_LOOKS[hauntId] || HAUNT_MONSTER_LOOKS.flood
}

export const KID_DYE_MAP = Object.freeze({
  fur: [0.82, 0.74, 0.62],
  cloth: [0.58, 0.68, 0.78],
  dead: [0.76, 0.74, 0.68],
  smoke: [0.46, 0.48, 0.60],
  slime: [0.54, 0.76, 0.72],
  chitin: [0.68, 0.60, 0.72],
  scales: [0.50, 0.72, 0.76],
  char: [0.66, 0.56, 0.52],
  flesh: [0.85, 0.78, 0.68],
  stone: [0.72, 0.74, 0.70],
  bandage: [0.84, 0.80, 0.70],
  rust: [0.76, 0.66, 0.54],
})

// 13 StyleDebris effects from HauntStyle.cs Hits table (kidSafe mirrored 1:1)
export const DEBRIS_STYLES = Object.freeze({
  block_pop: {color: '#e8a23d', kidSafe: true, shape: 'cube', spread: 3.6, gravity: 9.0},
  yarn_puff: {color: '#d98f86', kidSafe: true, shape: 'sphere', spread: 2.2, gravity: 3.2},
  paper_confetti: {color: '#f2ead7', kidSafe: true, shape: 'flat', spread: 2.8, gravity: 1.8},
  sparkle_poof: {color: '#ffe57f', kidSafe: true, shape: 'octa', spread: 3.0, gravity: 1.2},
  watercolor_bloom: {color: '#86afc9', kidSafe: true, shape: 'sphere', spread: 2.5, gravity: 1.0},
  pixel_shatter: {color: '#5df2ff', kidSafe: false, shape: 'cube', spread: 4.5, gravity: 8.0},
  ink_splash: {color: '#1b1d24', kidSafe: false, shape: 'flat', spread: 4.0, gravity: 7.5},
  wire_fray: {color: '#b8c4d4', kidSafe: false, shape: 'flat', spread: 3.8, gravity: 6.5},
  glyph_scatter: {color: '#68ff9e', kidSafe: false, shape: 'flat', spread: 3.4, gravity: 2.2},
  ferro_splat: {color: '#2a2232', kidSafe: false, shape: 'sphere', spread: 3.8, gravity: 10.0},
  mercury_beads: {color: '#c8d6e5', kidSafe: false, shape: 'sphere', spread: 4.2, gravity: 9.5},
  gel_burst: {color: '#69f0ae', kidSafe: false, shape: 'sphere', spread: 3.5, gravity: 7.0},
  paint_dab: {color: '#d4845a', kidSafe: false, shape: 'flat', spread: 2.8, gravity: 4.0},
})

// Ordered 16-step graphical fidelity enhancement registry for the Horror Haunt Basement.
export const VISUAL_FEATURE_IDS = Object.freeze([
  'greebling',
  'displacement',
  'anisotropic',
  'instancedDebris',
  'atmosphericScattering',
  'hdriSkybox',
  'subsurfaceScattering',
  'volumetricShafts',
  'hdrBloom',
  'voronoiFracture',
  'motionBlur',
  'acesToneMapping',
  'planarReflections',
  'volumetricFog',
  'gpuParticles',
  'cinematicCamera',
])

// All 16 graphical fidelity enhancements active by default (individually toggleable in F8 Playtest Lab).
export const VISUAL_FEATURES_DEFAULT = Object.freeze({
  greebling: true,
  displacement: true,
  anisotropic: true,
  instancedDebris: true,
  atmosphericScattering: true,
  hdriSkybox: true,
  subsurfaceScattering: true,
  volumetricShafts: true,
  hdrBloom: true,
  voronoiFracture: true,
  motionBlur: true,
  acesToneMapping: true,
  planarReflections: true,
  volumetricFog: true,
  gpuParticles: true,
  cinematicCamera: true,
})

// Grounded footprints for Step 1 mechanical hardware & structures (clear of BASEMENT_NODES, spawn & 4 cardinal doorways).
export const GREEBLE_ANCHORS = Object.freeze([
  Object.freeze({id: 'workbench-crt', x: 6.2, z: 2.4, w: 2.4, d: 0.9, h: 1.75}),
  Object.freeze({id: 'north-terminal', x: 1.95, z: -6.35, w: 1.5, d: 0.7, h: 1.95}),
  Object.freeze({id: 'furnace', x: 6.4, z: -5.6, w: 1.45, d: 1.45, h: 3.4}),
  Object.freeze({id: 'storage-rack', x: -7.4, z: 2.7, w: 0.65, d: 2.8, h: 2.15}),
  Object.freeze({id: 'south-shelf', x: -2.6, z: 6.5, w: 2.6, d: 0.65, h: 2.15}),
  Object.freeze({id: 'breaker-cabinet', x: -7.82, z: -2.0, w: 0.34, d: 0.86, h: 2.2}),
])

// Pure deterministic 2D Voronoi convex cell generator (shared by basement-debris-fx.js and Node tests).
function vMulberry32(seed) {
  let a = seed >>> 0
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function clipPolygonHalfPlane(poly, midX, midY, nx, ny) {
  const out = []
  const n = poly.length
  if (n === 0) return out
  for (let i = 0; i < n; i++) {
    const a = poly[i], b = poly[(i + 1) % n]
    const da = (a[0] - midX) * nx + (a[1] - midY) * ny
    const db = (b[0] - midX) * nx + (b[1] - midY) * ny
    const aIn = da <= 1e-6, bIn = db <= 1e-6
    if (aIn && bIn) out.push(b)
    else if (aIn && !bIn) {
      const t = da / (da - db)
      out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
    } else if (!aIn && bIn) {
      const t = da / (da - db)
      out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t], b)
    }
  }
  return out
}

export function buildVoronoiCells2D(width, height, siteCount = 12, seed = 42) {
  const rng = vMulberry32(seed)
  const hw = width * 0.5, hh = height * 0.5
  const sites = []
  for (let i = 0; i < siteCount; i++) {
    sites.push([(rng() - 0.5) * width * 0.88, (rng() - 0.5) * height * 0.88])
  }
  const baseRect = [[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]]
  const cells = []
  for (let i = 0; i < sites.length; i++) {
    let poly = baseRect.slice()
    const [sx, sy] = sites[i]
    for (let j = 0; j < sites.length; j++) {
      if (i === j) continue
      const [ox, oy] = sites[j]
      poly = clipPolygonHalfPlane(poly, (sx + ox) * 0.5, (sy + oy) * 0.5, ox - sx, oy - sy)
      if (poly.length < 3) break
    }
    if (poly.length >= 3) {
      let cx = 0, cy = 0
      for (const p of poly) { cx += p[0]; cy += p[1] }
      cx /= poly.length; cy /= poly.length
      cells.push({site: sites[i], centroid: [cx, cy], poly: poly.map(([x, y]) => [x - cx, y - cy])})
    }
  }
  return cells
}
