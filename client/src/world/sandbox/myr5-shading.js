// Clean Untextured Solid-Color + Shiny vs Matte PBR Shading for unified 6x9 ASCII readability.
// Zero noisy bitmap/procedural surface textures — relies purely on sculpted 3D geometry, crisp color choices,
// shiny vs matte roughness/metalness contrast, and subtle key+rim fill so every character & monster reads sharply in ASCII.
import {tagClarityMaterial, tagAsciiMaterial} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const MYR5_SHADING_REVISION = 'clean-untextured-ascii-pbr-v2'

export const MYR5_FINISHES = Object.freeze([
  'matte', 'satin', 'shiny', 'brushed-metal', 'polished-metal',
  'glitter', 'pearl', 'watercolor', 'marbled', 'glaze',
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
const matCache = new Map()

/** Pure finish parameters: strictly solid color + shiny vs matte (zero surface textures). */
export function resolveFinishParams(finish = 'matte') {
  switch (finish) {
    case 'shiny':
    case 'glaze':
      return {roughness: 0.16, metalness: 0.38, clearcoat: 0.92, clearcoatRoughness: 0.08, envMapIntensity: 1.25}
    case 'polished-metal':
      return {roughness: 0.14, metalness: 0.88, clearcoat: 0.65, clearcoatRoughness: 0.08, envMapIntensity: 1.45}
    case 'brushed-metal':
      return {roughness: 0.30, metalness: 0.78, clearcoat: 0.25, clearcoatRoughness: 0.22, envMapIntensity: 1.25}
    case 'pearl':
    case 'glitter':
      return {roughness: 0.24, metalness: 0.42, clearcoat: 0.75, clearcoatRoughness: 0.12, envMapIntensity: 1.15}
    case 'satin':
    case 'marbled':
      return {roughness: 0.46, metalness: 0.16, clearcoat: 0.18, clearcoatRoughness: 0.28, envMapIntensity: 0.95}
    case 'matte':
    case 'watercolor':
    default:
      return {roughness: 0.86, metalness: 0.04, clearcoat: 0.0, clearcoatRoughness: 0.8, envMapIntensity: 0.72}
  }
}

/** Kept as pure scalar helpers for deterministic biome/palette tooling without generating textures. */
export function sampleMyr5PaletteTint(_finish, tint) {
  return clamp(Number(tint) || 0.5, 0, 1)
}
export function sampleMyr5Surface(id) {
  const shinyIds = new Set([3, 5, 8, 10, 11, 14, 16, 17, 18, 19, 21])
  const rough = shinyIds.has(id) ? 0.20 : 0.84
  return {height: 0.5, tint: 0.5, glow: 0, rough}
}

/** Adds subtle camera-facing key + rim light so sculpted 3D silhouettes stay crisp and readable in 6x9 ASCII. */
export function applyAsciiKeyLight(m, k = 0.55) {
  if (!m || !m.isMeshStandardMaterial || m.userData.asciiKeyed) return m
  const before = m.onBeforeCompile
  const prevKey = typeof m.customProgramCacheKey === 'function' ? m.customProgramCacheKey() : ''
  m.userData.asciiKeyed = true
  m.onBeforeCompile = function (s, r) {
    if (typeof before === 'function') before.call(this, s, r)
    s.fragmentShader = s.fragmentShader.replace(
      '#include <opaque_fragment>',
      `{float n=clamp(dot(normal,normalize(vViewPosition)),0.,1.);outgoingLight+=diffuseColor.rgb*vec3(1.,.96,.94)*${k.toFixed(2)}*(.22+.78*n)+mix(diffuseColor.rgb,vec3(1.,.92,.85),.32)*pow(1.-n,2.8)*.58;}\n#include <opaque_fragment>`
    )
  }
  m.customProgramCacheKey = () => prevKey + '|asciiKey' + k
  return m
}

/** Ensures cylindrical UVs exist when needed by external meshes. */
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

/**
 * Creates a cached, 100% UNTEXTURED solid-color shiny-or-matte MeshPhysicalMaterial.
 * No bitmap maps, no procedural noise textures, and clarity=false by default so everything stays in unified 6x9 ASCII.
 */
export function createMyr5Material(THREE, {
  primary = '#6ff0da',
  accent = null,
  finish = 'matte',
  metalness = null,
  roughness = null,
  emissive = null,
  emissiveIntensity = 0,
  keyStrength = 0.52,
  clarity = false,
  asciiMaterial = null,
  side = THREE.FrontSide,
} = {}) {
  const f = resolveFinishParams(finish)
  const effRough = roughness ?? f.roughness
  const effMetal = metalness ?? f.metalness
  const effEmissive = emissive ?? (emissiveIntensity > 0 ? (accent || primary) : '#000000')
  const effAsciiMat = asciiMaterial ?? (effMetal >= 0.45 || effRough <= 0.25 ? 'metal' : 'character')
  const key = [primary, effEmissive, finish, effRough.toFixed(2), effMetal.toFixed(2), emissiveIntensity.toFixed(2), keyStrength.toFixed(2), clarity ? 1 : 0, effAsciiMat, side].join('|')
  if (matCache.has(key)) return matCache.get(key)

  const mat = new THREE.MeshPhysicalMaterial({
    color: new THREE.Color(primary),
    map: null,
    bumpMap: null,
    normalMap: null,
    roughnessMap: null,
    metalnessMap: null,
    emissiveMap: null,
    roughness: effRough,
    metalness: effMetal,
    clearcoat: f.clearcoat,
    clearcoatRoughness: f.clearcoatRoughness,
    envMapIntensity: f.envMapIntensity,
    emissive: new THREE.Color(effEmissive),
    emissiveIntensity: emissiveIntensity > 0 ? emissiveIntensity : 0,
    side,
  })
  if (keyStrength > 0) applyAsciiKeyLight(mat, keyStrength)
  if (clarity) tagClarityMaterial(mat, 0.40)
  else tagAsciiMaterial(mat, effAsciiMat)
  matCache.set(key, mat)
  return mat
}

export function disposeMyr5ShadingCache() {
  for (const m of matCache.values()) m.dispose()
  matCache.clear()
}
