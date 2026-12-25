// Ported MyR5 AR Coach shading & palette-finish system (from D:/Repos/coach-app/creature/source/creator/material-language.ts & palette-finishes.ts).
// Pure WebGL2 / Three.js r187 procedural DataTexture PBR + finish system, 100% offline, deterministic cache & clean dispose.
import {tagClarityMaterial} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const MYR5_SHADING_REVISION = 'myr5-material-language-r187-port-v1'

export const MYR5_FINISHES = Object.freeze([
  'matte', 'brushed-metal', 'polished-metal', 'glitter',
  'pearl', 'watercolor', 'marbled', 'glaze',
])

export const MYR5_SURFACE_STYLES = Object.freeze({
  satin_skin: 0,
  bark_root: 1,
  mycelium: 2,
  carapace: 3,
  scales: 4,
  abyssal_pearl: 5,
  reef_stone: 6,
  ivory_bone: 7,
  mist_glass: 8,
  ember_char: 9,
  ceramic_gold: 10,
  obsidian_violet: 11,
  tendril_biolum: 12,
  mineral_slab: 13,
  amethyst_facet: 14,
  basalt_lava: 15,
  frost_ice: 16,
  storm_armor: 17,
  brass_gear: 18,
  machined_circuit: 19,
  dense_fur: 20,
  gelatin_coat: 21,
  soft_blush: 22,
  flat_matte: 30,
  clay_soft: 31,
})

const TAU = Math.PI * 2
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
const fract = x => x - Math.floor(x)
const smoothstep = (e0, e1, x) => { const t = clamp((x - e0) / (e1 - e0 || 1), 0, 1); return t * t * (3 - 2 * t) }
const hash = (x, y) => fract(Math.sin(x * 127.1 + y * 311.7) * 43758.5453)

function cells(x, y) {
  const ix = Math.floor(x), iy = Math.floor(y)
  let a = 10, b = 10
  for (let j = -1; j <= 1; j++) for (let i = -1; i <= 1; i++) {
    const px = ix + i + 0.2 + 0.6 * hash(ix + i, iy + j)
    const py = iy + j + 0.2 + 0.6 * hash(iy + j, ix + i + 19)
    const d = Math.hypot(x - px, y - py)
    if (d < a) { b = a; a = d } else if (d < b) b = d
  }
  return {pit: a, seam: b - a}
}

/** Ported verbatim from MyR5 palette-finishes.ts: samplePaletteTint() */
export function sampleMyr5PaletteTint(finish, tint, u, v, flat = false) {
  if (!finish || finish === 'matte') return clamp(tint, 0, 1)
  const t = clamp(tint, 0, 1)
  u = fract(u); v = fract(v)
  if (flat && finish !== 'watercolor' && finish !== 'marbled') {
    const s = 0.5 + 0.5 * Math.sin(TAU * u + 0.9 * Math.sin(TAU * v)) * Math.cos(TAU * v - 0.7 * Math.sin(TAU * u))
    return clamp(0.72 * fract(s + 0.22 * Math.sin(TAU * (u - v))) + 0.28 * t, 0, 1)
  }
  if (finish === 'watercolor') {
    const bloom = 0.5 + 0.32 * Math.sin(TAU * u + 1.7 * Math.sin(TAU * v)) + 0.18 * Math.sin(TAU * (2 * u + v) + 0.6)
    const grain = 0.03 * Math.sin(TAU * (9 * u + 5 * v))
    return clamp(0.84 * bloom + 0.16 * t + grain, 0, 1)
  }
  if (finish === 'marbled') {
    const swirl = 0.5 + 0.48 * Math.sin(TAU * (u + 0.35 * Math.sin(TAU * (v + 0.5 * u))) + TAU * v)
    return clamp(0.86 * swirl + 0.14 * t, 0, 1)
  }
  return t
}

/** Ported from MyR5 material-language.ts: surfaceSample(id, x, y) */
export function sampleMyr5Surface(id, x, y) {
  const c = cells(x * 5, y * 5)
  const grain = hash(Math.floor(x * 160), Math.floor(y * 160))
  const wave = Math.sin(x * 18 + Math.sin(y * 9) * 2)
  const vein = Math.pow(1 - Math.abs(Math.sin(x * 12 + Math.sin(y * 7) * 2)), 9)
  const seam = 1 - smoothstep(0.025, 0.12, c.seam)
  const spot = 1 - smoothstep(0.06, 0.19, c.pit)
  const sx = fract(x * 10 + (Math.floor(y * 12) % 2) * 0.5) - 0.5
  const sy = fract(y * 12) - 0.5
  const scale = clamp(1 - Math.pow(Math.abs(sx) * 1.9, 3) - Math.pow(Math.abs(sy) * 1.9, 4), 0, 1)
  let h = 0.5, t = 0.5, glow = 0, rough = 0.7
  switch (id) {
    case 0: h = 0.42 + grain * 0.12 + wave * 0.015; t = 0.54 + grain * 0.07; rough = 0.61 + grain * 0.2; break
    case 1: h = 0.4 + wave * 0.19 + vein * 0.25; t = 0.28 + vein * 0.42 + grain * 0.13; rough = 0.91; break
    case 2: h = 0.6 - spot * 0.3 + Math.sin(Math.atan2(sy, sx) * 24) * 0.04; t = 0.7 - spot * 0.4; glow = spot * 0.22; rough = 0.85; break
    case 3: h = scale * 0.75; t = 0.22 + scale * 0.65; rough = 0.18 + (0.9 - scale) * 0.4; break
    case 4: h = scale * 0.6 + grain * 0.12; t = 0.22 + scale * 0.52 + wave * 0.08; rough = 0.56 + grain * 0.2; break
    case 5: h = 0.55 + wave * 0.12 - spot * 0.23; t = 0.15 + spot * 0.8; glow = spot; rough = 0.32; break
    case 6: h = 0.75 - spot * 0.65 - grain * 0.12; t = 0.44 + spot * 0.4 + grain * 0.1; rough = 0.93; break
    case 7: h = 0.55 + Math.sin(y * 35) * 0.09 - grain * 0.12 - seam * 0.06; t = 0.75 - grain * 0.2 - seam * 0.35; rough = 0.83; break
    case 8: h = 0.5 + wave * 0.035; t = 0.7 + wave * 0.12; glow = vein * 0.45; rough = 0.14; break
    case 9: h = 0.48 + wave * 0.14 + grain * 0.12; t = 0.15 + grain * 0.13 + vein * 0.3; glow = vein * 0.45; rough = 0.83; break
    case 10: h = 0.55 + vein * 0.08; t = 0.74 + vein * 0.23; glow = vein * 0.28; rough = 0.18 + grain * 0.07; break
    case 11: h = 0.55 - seam * 0.3; t = 0.03 + seam * 0.48; glow = seam * 0.85; rough = 0.14; break
    case 12: h = 0.5 + wave * 0.19 + spot * 0.18; t = 0.25 + spot * 0.65; glow = spot * 0.45; rough = 0.39; break
    case 13: h = 0.62 - seam * 0.52 + Math.floor(grain * 4) * 0.035; t = 0.32 + grain * 0.2 - seam * 0.26; rough = 0.96; break
    case 14: h = 0.45 + Math.floor(c.pit * 8) * 0.05; t = 0.32 + c.pit * 0.45; glow = (1 - c.pit) * 0.35; rough = 0.12; break
    case 15: {
      const lava = cells(x * 2 + Math.sin(y * 5) * 0.3, y * 2 + Math.sin(x * 4) * 0.3)
      const crack = 1 - smoothstep(0.015, 0.065, lava.seam)
      h = 0.72 - crack * 0.65 + grain * 0.1; t = 0.015 + crack * 0.88; glow = crack; rough = 0.95 - crack * 0.7
      break
    }
    case 16: h = 0.5 + seam * 0.14; t = 0.72 + seam * 0.22; glow = seam * 0.3; rough = 0.16 + seam * 0.45; break
    case 17: {
      const bolt = Math.pow(1 - Math.abs(Math.sin(x * 7 + Math.sin(y * 22) * 0.25 + Math.sin(y * 9))), 24)
      h = 0.54 - bolt * 0.2; t = 0.13 + bolt * 0.82; glow = bolt; rough = 0.38
      break
    }
    case 18: {
      const cut = Math.min(fract(x * 5), fract(y * 5))
      h = cut < 0.06 ? 0.12 : 0.68 + grain * 0.03; t = cut < 0.06 ? 0.05 : 0.43 + grain * 0.16; rough = 0.24 + grain * 0.25
      break
    }
    case 19: {
      const a = fract(x * 6), b = fract(y * 6), sw = hash(Math.floor(x * 6), Math.floor(y * 6))
      const rail = (Math.abs(a - 0.5) < 0.025 && b > 0.2 && sw > 0.35) || (Math.abs(b - 0.5) < 0.025 && a < 0.6 && sw < 0.65) ? 1 : 0
      h = 0.5 - rail * 0.2; t = 0.08 + rail * 0.9; glow = rail; rough = 0.25
      break
    }
    case 20: h = 0.5 + Math.sin(x * 160 + Math.sin(y * 25)) * 0.2; t = 0.58 + grain * 0.2; rough = 0.96; break
    case 21: h = 0.5 + wave * 0.018; t = 0.7 + wave * 0.07; rough = 0.09; break
    case 22: h = 0.5 + grain * 0.035 + wave * 0.01; t = 0.67 + wave * 0.02; rough = 0.51; break
    case 30: h = 0.5; t = 0.5; rough = 0.55; break
    case 31: default: h = 0.5 + grain * 0.05 + wave * 0.008; t = 0.5 + grain * 0.03; rough = 0.88; break
  }
  return {height: clamp(h, 0, 1), tint: clamp(t, 0, 1), glow: clamp(glow, 0, 1), rough: clamp(rough, 0, 1)}
}

const mapCache = new Map()
const matCache = new Map()

function buildMyr5Maps(THREE, {surfaceId = 31, primary = '#6ff0da', secondary = '#283254', accent = '#ffc27a', finish = 'matte', size = 96}) {
  const key = [surfaceId, primary, secondary, accent, finish, size].join('|')
  if (mapCache.has(key)) return mapCache.get(key)
  const albedo = new Uint8Array(size * size * 4)
  const bump = new Uint8Array(size * size * 4)
  const rough = new Uint8Array(size * size * 4)
  const glow = new Uint8Array(size * size * 4)
  const dark = new THREE.Color(secondary), base = new THREE.Color(primary), light = new THREE.Color(accent), col = new THREE.Color()
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const s = sampleMyr5Surface(surfaceId, x / size, y / size)
    const t = sampleMyr5PaletteTint(finish, s.tint, x / size, y / size, surfaceId === 30)
    col.copy(t < 0.5 ? dark : base).lerp(t < 0.5 ? base : light, t < 0.5 ? t * 2 : (t - 0.5) * 2)
    const i = (y * size + x) * 4
    albedo[i] = Math.round(col.r * 255); albedo[i + 1] = Math.round(col.g * 255); albedo[i + 2] = Math.round(col.b * 255); albedo[i + 3] = 255
    const bv = Math.round(s.height * 255); bump[i] = bump[i + 1] = bump[i + 2] = bv; bump[i + 3] = 255
    const rv = Math.round(s.rough * 255); rough[i] = rough[i + 1] = rough[i + 2] = rv; rough[i + 3] = 255
    const gv = Math.round(s.glow * 255); glow[i] = glow[i + 1] = glow[i + 2] = gv; glow[i + 3] = 255
  }
  const makeTex = (bytes, isSrgb) => {
    const tex = new THREE.DataTexture(bytes, size, size, THREE.RGBAFormat)
    tex.colorSpace = isSrgb ? THREE.SRGBColorSpace : THREE.NoColorSpace
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping
    tex.magFilter = THREE.LinearFilter
    tex.minFilter = THREE.LinearMipmapLinearFilter
    tex.generateMipmaps = true
    tex.needsUpdate = true
    return tex
  }
  const entry = {map: makeTex(albedo, true), bump: makeTex(bump, false), rough: makeTex(rough, false), glow: makeTex(glow, false)}
  mapCache.set(key, entry)
  return entry
}

/** Ensures cylindrical UVs exist on texture-less MyR5 GLB meshes (mirrors skin-materials.ts). */
export function ensureCylindricalUVs(THREE, geometry) {
  if (!geometry || geometry.getAttribute('uv')) return geometry
  const pos = geometry.getAttribute('position')
  if (!pos) return geometry
  geometry.computeBoundingBox()
  const box = geometry.boundingBox
  const center = box.getCenter(new THREE.Vector3())
  const height = Math.max(1e-5, box.max.y - box.min.y)
  const uv = new Float32Array(pos.count * 2)
  for (let i = 0; i < pos.count; i++) {
    uv[i * 2] = 0.5 + Math.atan2(pos.getZ(i) - center.z, pos.getX(i) - center.x) / TAU
    uv[i * 2 + 1] = (pos.getY(i) - box.min.y) / height
  }
  geometry.setAttribute('uv', new THREE.BufferAttribute(uv, 2))
  return geometry
}

/** Creates a cached MyR5-shaded MeshPhysicalMaterial with optional 50% cloth/hero ASCII clarity tagging. */
export function createMyr5Material(THREE, {
  surfaceId = 31,
  primary = '#6ff0da',
  secondary = '#283254',
  accent = '#ffc27a',
  finish = 'matte',
  metalness = 0.15,
  emissiveIntensity = null,
  clarity = true,
  side = THREE.FrontSide,
} = {}) {
  const key = [surfaceId, primary, secondary, accent, finish, metalness, emissiveIntensity ?? 'auto', clarity ? 1 : 0, side].join('|')
  if (matCache.has(key)) return matCache.get(key)
  const maps = buildMyr5Maps(THREE, {surfaceId, primary, secondary, accent, finish})
  const isMetalFinish = finish === 'brushed-metal' || finish === 'polished-metal'
  const isGlazeFinish = finish === 'glaze' || finish === 'pearl' || finish === 'glitter'
  const mat = new THREE.MeshPhysicalMaterial({
    color: '#ffffff',
    map: maps.map,
    bumpMap: maps.bump,
    bumpScale: 0.015,
    roughnessMap: maps.rough,
    roughness: finish === 'polished-metal' ? 0.22 : finish === 'glaze' ? 0.26 : 0.85,
    metalness: isMetalFinish ? 0.82 : metalness,
    side,
    envMapIntensity: isMetalFinish ? 1.25 : 0.85,
  })
  if (isGlazeFinish || [3, 4, 10, 11, 14, 18, 19, 21].includes(surfaceId)) {
    mat.clearcoat = finish === 'glaze' ? 0.95 : 0.65
    mat.clearcoatRoughness = finish === 'glaze' ? 0.08 : 0.2
  }
  if (finish === 'pearl' || surfaceId === 20 || surfaceId === 0 || surfaceId === 22) {
    mat.sheen = finish === 'pearl' ? 0.85 : 0.35
    mat.sheenRoughness = 0.65
    mat.sheenColor = new THREE.Color(accent)
  }
  const hasGlow = [2, 5, 8, 9, 10, 11, 12, 14, 15, 16, 17, 19].includes(surfaceId)
  if (hasGlow || (emissiveIntensity !== null && emissiveIntensity > 0)) {
    mat.emissive = new THREE.Color(accent)
    mat.emissiveMap = maps.glow
    mat.emissiveIntensity = emissiveIntensity ?? (surfaceId === 15 ? 1.85 : surfaceId === 17 ? 1.35 : 0.72)
  }
  if (clarity) tagClarityMaterial(mat, 0.40)
  matCache.set(key, mat)
  return mat
}

export function disposeMyr5ShadingCache() {
  for (const m of matCache.values()) m.dispose()
  matCache.clear()
  for (const e of mapCache.values()) {
    e.map.dispose(); e.bump.dispose(); e.rough.dispose(); e.glow.dispose()
  }
  mapCache.clear()
}
