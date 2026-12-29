import registry from './semantic-catalog.json' with {type: 'json'}

export const materials = registry.materials
export const rowForBlock = Object.freeze([-1, 61, 59, 8, 12, 11, 5, 10, 48, 128, 16, 48])
// Matches the eight shared arena instance kinds in layout.mjs.
export const rowForArena = Object.freeze([5,16,124,9,11,108,62,1])
const clean = label => String(label || '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().replace(/[^a-z]+/g, ' ').trim()
const names = new Map()
materials.forEach(({aliases}, i) => aliases.forEach(alias => names.set(clean(alias), i)))
materials.forEach(({name}, i) => names.set(clean(name), i))
const maxWords = Math.max(...Array.from(names.keys(), label => label.split(' ').length))
// Large scenes repeat labels on thousands of instances. Cache pure string results
// only, so live texture assignments, new names and per-object overrides still win.
const matchCache = new Map()
export function matchMaterial(label) {
  if (!label || typeof label !== 'string') return -1
  if (matchCache.has(label)) return matchCache.get(label)
  const row = lookup(label)
  if (matchCache.size >= 4096) matchCache.clear()
  matchCache.set(label,row)
  return row
}
function lookup(label) {
  const key = clean(label)
  if (names.has(key)) return names.get(key)
  const words = key.split(' ')
  for (let n = Math.min(words.length - 1, maxWords); n > 0; n--)
    for (let start = 0; start + n <= words.length; start++) {
      const row = names.get(words.slice(start, start + n).join(' '))
      if (row !== undefined) return row
    }
  return -1
}

// Public semanticId uses the document's 1..300 numbering. material_id is zero-based within a bank.
// A unique texture, an explicit exclusion or an existing clarity mark always wins.
function hasShaderTexture(uniforms) {
  if (!uniforms) return false
  for (const key in uniforms) {
    const value = uniforms[key]?.value
    if (value?.isTexture || Array.isArray(value) && value.some(t=>t?.isTexture)) return true
  }
  return false
}
export function protectedSurface(mesh,material) {
  const a = mesh.userData || {}, b = material?.userData || {}
  return !material || !!(material.transparent || material.map || material.normalMap || material.emissiveMap ||
    material.bumpMap || material.alphaMap || material.displacementMap || material.roughnessMap ||
    material.metalnessMap || material.specularMap || material.clearcoatMap || material.sheenColorMap ||
    material.aoMap || material.anisotropyMap || material.clearcoatNormalMap || material.clearcoatRoughnessMap ||
    material.iridescenceMap || material.iridescenceThicknessMap || material.specularColorMap ||
    material.specularIntensityMap || material.sheenRoughnessMap || material.transmissionMap ||
    material.thicknessMap || material.matcap || hasShaderTexture(material.uniforms) ||
    a.preserveTexture || b.preserveTexture || a.asciiClarityMarked || b.asciiClarityMarked)
}
export function resolveMaterial(mesh, material = mesh.material, keep = protectedSurface(mesh,material)) {
  if (keep) return -1
  const a = mesh.userData || {}, b = material.userData || {}
  const id = a.semanticId ?? b.semanticId
  if (id != null) return Number.isInteger(id) && id >= 1 && id <= materials.length ? id - 1 : -1
  const localId = a.material_id ?? b.material_id, bank = a.materialBank ?? b.materialBank ?? 0
  if (localId != null) {
    if (!Number.isInteger(localId) || localId < 0 || localId > 199 || (bank !== 0 && bank !== 1)) return -1
    const row = bank * 200 + localId
    return row < materials.length ? row : -1
  }
  for (const name of [material.name, mesh.name, a.surface, b.surface, mesh.parent?.name, b.asciiMaterialKind]) {
    const row = matchMaterial(name)
    if (row >= 0) return row
  }
  return -1
}

export function encodeCatalog() {
  const patterns = new Uint8Array(materials.length * 32 * 4)
  materials.forEach(({pattern, glyphs, family, x, y}, row) => {
    const base = row * 32 * 4
    patterns.set([glyphs.length, pattern, x, y], base)
    // Same layout as Haunt. The original press uses its high resolution
    // alphabet sheet. Bitmap clients can read that alphabet from blue.
    const {ramp, edges} = registry.families[family]
    const symbols = ramp + edges
    for (let i = 0; i < Math.max(glyphs.length, symbols.length); i++) {
      const offset = base + (i + 1) * 4
      patterns[offset] = glyphs.charCodeAt(i) || 0
      patterns[offset + 1] = family
      patterns[offset + 2] = symbols.charCodeAt(i) || 0
      patterns[offset + 3] = 255
    }
  })
  const bits = atob(registry.atlas), atlas = new Uint8Array(bits.length * 8)
  for (let i = 0; i < bits.length; i++)
    for (let b = 0; b < 8; b++) atlas[i * 8 + b] = ((bits.charCodeAt(i) >> b) & 1) * 255
  return {patterns, atlas}
}
export function catalogTextures(T) {
  const {patterns, atlas} = encodeCatalog()
  const make = (data, w, h, format) => {
    const t = new T.DataTexture(data, w, h, format)
    t.minFilter = t.magFilter = T.NearestFilter
    t.needsUpdate = true
    return t
  }
  const types = make(patterns, 32, materials.length, T.RGBAFormat)
  const font = make(atlas, 128, 192, T.RedFormat)
  return {types, font, dispose() { types.dispose(); font.dispose() }}
}
