// H1b first-asset admission: a structural gate that runs before any bytes reach GLTFLoader.
// Generic on purpose (H5 repeats it per god); pack.mjs still pins the shipped Poseidon hashes.
// admitPack never throws on bad input: it returns {ok:false, reason} so the caller can fall back.
export const ADMIT_POLICY = Object.freeze({
  maxBytes: 4 * 1024 * 1024,
  maxJsonBytes: 1024 * 1024,
  imageMimes: ['image/png', 'image/jpeg'],        // no webp/ktx2/jxl in the kiosk image path
  allowedExtensions: ['KHR_materials_emissive_strength'],
  requiredExtras: ['pantheon_id', 'quality', 'zoom_min', 'zoom_max', 'visemes'],
  faceNode: 'guide-face-uv',
})
const GLB = {magic: 0x46546c67, json: 0x4e4f534a, bin: 0x004e4942}
const SAFE_NAME = /^[\p{L}\p{N} _.·:+()-]{1,96}$/u   // no slash, backslash, control chars, or leading dots
const fail = reason => ({ok: false, reason})
const isObj = v => typeof v === 'object' && v !== null && !Array.isArray(v)
const LISTS = ['nodes', 'scenes', 'meshes', 'materials', 'textures', 'images', 'accessors', 'bufferViews', 'buffers', 'animations']
// Index lookup: only a true integer inside the list yields an entry, so no field is dereferenced blindly.
const at = (list, i) => Number.isInteger(i) && i >= 0 && i < (list?.length ?? 0) ? list[i] : undefined

export function safeName(name) {
  return typeof name === 'string' && SAFE_NAME.test(name) && !name.startsWith('.') && !name.includes('..')
}

// Shape of every glTF field admitPack dereferences: list fields are arrays of plain objects, nodes is required.
function shapeError(spec) {
  if (!isObj(spec)) return 'JSON is not an object'
  if (!Array.isArray(spec.nodes)) return 'nodes missing or not an array'
  for (const key of LISTS) if (spec[key] !== undefined && !(Array.isArray(spec[key]) && spec[key].every(isObj))) return `${key} is not an array of objects`
  for (const key of ['extensionsUsed', 'extensionsRequired']) {
    if (spec[key] !== undefined && !(Array.isArray(spec[key]) && spec[key].every(e => typeof e === 'string'))) return `${key} is not an array of strings`
  }
  return null
}

function parseFraming(bytes, policy) {
  if (!(bytes instanceof ArrayBuffer)) return fail('not an ArrayBuffer')
  if (bytes.byteLength < 32) return fail('too small')
  if (bytes.byteLength > policy.maxBytes) return fail('oversize')
  const v = new DataView(bytes)
  if (v.getUint32(0, true) !== GLB.magic || v.getUint32(4, true) !== 2 || v.getUint32(8, true) !== bytes.byteLength) return fail('bad GLB header')
  const jsonLen = v.getUint32(12, true)
  const binStart = 20 + jsonLen
  if (v.getUint32(16, true) !== GLB.json || jsonLen > policy.maxJsonBytes || binStart % 4 || binStart + 8 > bytes.byteLength) return fail('bad JSON chunk')
  if (v.getUint32(binStart + 4, true) !== GLB.bin || binStart + 8 + v.getUint32(binStart, true) !== bytes.byteLength) return fail('bad BIN chunk')
  let spec
  try { spec = JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(new Uint8Array(bytes, 20, jsonLen))) } catch { return fail('JSON chunk is not valid UTF-8 JSON') }
  return {spec, binLength: v.getUint32(binStart, true), binOffset: binStart + 8, view: v}
}

function imageFormat(view, at, length) {
  if (length >= 24 && view.getUint32(at) === 0x89504e47 && view.getUint32(at + 4) === 0x0d0a1a0a) return 'image/png'
  if (length >= 4 && view.getUint16(at) === 0xffd8) return 'image/jpeg'
  return null
}

export function admitPack(bytes, policy = ADMIT_POLICY) {
  const framed = parseFraming(bytes, policy)
  if (framed.ok === false) return framed
  const {spec, binLength, binOffset, view} = framed
  const shape = shapeError(spec)
  if (shape) return fail(shape)
  if (spec.asset?.version !== '2.0') return fail('not glTF 2.0')
  if (spec.extensionsRequired?.length) return fail('required extensions are not allowed')
  if (spec.extensionsUsed?.some(e => !policy.allowedExtensions.includes(e))) return fail('extension not allowed')
  if (spec.buffers?.length !== 1 || spec.buffers[0].uri !== undefined || spec.buffers[0].byteLength !== binLength) return fail('external or mismatched buffer')
  for (const image of spec.images ?? []) {
    if (image.uri !== undefined) return fail('external image path')
    if (!policy.imageMimes.includes(image.mimeType)) return fail('image format not allowed')
    const bv = at(spec.bufferViews, image.bufferView)
    if (!bv || bv.buffer !== 0 || !Number.isInteger(bv.byteOffset) || bv.byteOffset < 0 || !Number.isInteger(bv.byteLength) || bv.byteLength < 0 ||
      bv.byteOffset + bv.byteLength > binLength) return fail('image view out of range')
    if (imageFormat(view, binOffset + bv.byteOffset, bv.byteLength) !== image.mimeType) return fail('image bytes do not match mimeType')
  }
  const named = [...spec.nodes, ...(spec.meshes ?? []), ...(spec.materials ?? []), ...(spec.images ?? []), ...(spec.animations ?? [])]
  for (const item of named) if (item.name !== undefined && !safeName(item.name)) return fail('unsafe name or path')
  const root = at(spec.nodes, at(at(spec.scenes, spec.scene ?? 0)?.nodes, 0))
  const extras = root?.extras
  if (!isObj(extras) || policy.requiredExtras.some(k => extras[k] === undefined)) return fail('required extras missing')
  const faceIndex = spec.nodes.findIndex(n => n.name === policy.faceNode)
  const face = spec.nodes[faceIndex]
  const frontUV = face?.extras?.frontUV
  if (!Array.isArray(frontUV) || frontUV.length !== 4 || frontUV.some(n => !Number.isFinite(n) || n < 0 || n > 1)) return fail('face UV extras missing')
  const prim = at(at(spec.meshes, face.mesh)?.primitives, 0)
  if (!isObj(prim) || !isObj(prim.attributes) || prim.attributes.TEXCOORD_0 === undefined) return fail('face mesh has no UV set')
  const map = at(spec.materials, prim.material)?.pbrMetallicRoughness?.baseColorTexture
  const image = isObj(map) ? at(spec.images, at(spec.textures, map.index)?.source) : undefined
  if (!image) return fail('required base-colour map missing')
  return {ok: true, info: {extras, frontUV, nodes: spec.nodes.length, images: spec.images.length, animations: spec.animations?.length ?? 0}}
}

// Reject-or-fallback: a pack that fails admission (or later fails to load) yields the fallback, never a half asset.
export async function admitOrFallback(bytesPromise, load, fallback, policy = ADMIT_POLICY) {
  let reason = ''
  try {
    const bytes = await bytesPromise
    const verdict = admitPack(bytes, policy)
    if (verdict.ok) return {source: 'pack', asset: await load(bytes), info: verdict.info}
    reason = verdict.reason
  } catch (error) { reason = String(error?.message ?? error).slice(0, 120) }
  return {source: 'fallback', asset: await fallback(), reason}
}
