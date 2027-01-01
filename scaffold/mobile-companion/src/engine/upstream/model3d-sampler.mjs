// Any 3D model as a crowd of 256 places Trollie can swim to: [x, y, z, nx, ny, nz] each, in one order for every model, and the spot his face goes.
// The baker (bake-repertoire-3d.mjs) and the live page use this same file, so a model picked up at run time gives the entry the baker gives.
// No imports: it runs in the browser and in Node as it is. +Y is up, +Z is where a model looks.
export const POINT_COUNT = 256
/** The crowd is cut into this many layers of equally many points, floor to crown. Point i is layer i / (count / BAND_COUNT), then its turn round the Y axis. */
export const BAND_COUNT = 16
export const LOCOMOTIONS = Object.freeze(['biped', 'quadruped', 'winged', 'serpentine', 'bouncy_prop', 'floating_relic'])
export const CATEGORIES = Object.freeze(['god', 'walker', 'monster', 'coach', 'foe', 'prop', 'item'])

const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), round3 = v => Math.round(v * 1000) / 1000 + 0
const bytesOf = b => b instanceof ArrayBuffer ? new Uint8Array(b) : ArrayBuffer.isView(b) ? new Uint8Array(b.buffer, b.byteOffset, b.byteLength) : null

// ---- the points as text

/** Float [x, y, z, nx, ny, nz, ...] in -1..1 to base64 of one signed byte each. */
export function encodeModelPoints(points) {
  const q = Int8Array.from(points, v => Math.round(clamp(v, -1, 1) * 127)), b = new Uint8Array(q.buffer)
  if (typeof btoa !== 'function') return Buffer.from(b).toString('base64')
  let s = ''; for (let i = 0; i < b.length; i += 4096) s += String.fromCharCode(...b.subarray(i, i + 4096))
  return btoa(s)
}
/** The way back. Normals come out one long again. */
export function decodeModelPoints(base64, count = POINT_COUNT) {
  const b = typeof atob === 'function' ? Uint8Array.from(atob(base64), c => c.charCodeAt(0)) : new Uint8Array(Buffer.from(base64, 'base64'))
  if (b.length !== count * 6) throw Error(`Model points: ${b.length} bytes, expected ${count * 6}`)
  const q = new Int8Array(b.buffer, b.byteOffset, b.length), out = new Float32Array(count * 6)
  for (let i = 0; i < out.length; i += 6) {
    const n = Math.hypot(q[i + 3], q[i + 4], q[i + 5])
    for (let k = 0; k < 3; k++) { out[i + k] = q[i + k] / 127; out[i + 3 + k] = n ? q[i + 3 + k] / n : k === 2 ? 1 : 0 }
  }
  return out
}

// ---- 4x4 matrices, column by column, as glTF and Three.js have them

const ONE = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
function times(a, b) {
  const m = new Array(16)
  for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) m[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3]
  return m
}
function nodeMatrix({matrix, translation: [tx, ty, tz] = [0, 0, 0], rotation: [x, y, z, w] = [0, 0, 0, 1], scale: [a, b, c] = [1, 1, 1]}) {
  if (matrix) return matrix
  return [(1 - 2 * (y * y + z * z)) * a, 2 * (x * y + z * w) * a, 2 * (x * z - y * w) * a, 0, 2 * (x * y - z * w) * b, (1 - 2 * (x * x + z * z)) * b, 2 * (y * z + x * w) * b, 0, 2 * (x * z + y * w) * c, 2 * (y * z - x * w) * c, (1 - 2 * (x * x + y * y)) * c, 0, tx, ty, tz, 1]
}
/** The cofactors of the upper 3x3: the inverse transpose times the determinant. Its sign is put right, its length does not matter for a normal. */
function normalMatrix(m) {
  const [a, b, c, , d, e, f, , g, h, i] = m, n = [e * i - f * h, f * g - d * i, d * h - e * g, c * h - b * i, a * i - c * g, b * g - a * h, b * f - c * e, c * d - a * f, a * e - b * d]
  const det = a * n[0] + b * n[1] + c * n[2]
  return {det, n: det < 0 ? n.map(v => -v) : n}
}
const move = (m, x, y, z) => [m[0] * x + m[4] * y + m[8] * z + m[12], m[1] * x + m[5] * y + m[9] * z + m[13], m[2] * x + m[6] * y + m[10] * z + m[14]]
const turn = (n, x, y, z) => { const a = n[0] * x + n[3] * y + n[6] * z, b = n[1] * x + n[4] * y + n[7] * z, c = n[2] * x + n[5] * y + n[8] * z, l = Math.hypot(a, b, c) || 1; return [a / l, b / l, c / l] }

// ---- many meshes to one heap of triangles

/** Collects parts {count, position(i), normal(i)|null, index|null, flip} into one mesh. */
function heap() {
  const parts = []
  return {
    add(p) { if (p.index.length) parts.push(p) },
    done(meshCount) {
      const verts = parts.reduce((s, p) => s + p.count, 0), positions = new Float32Array(verts * 3), indices = new Uint32Array(parts.reduce((s, p) => s + p.index.length, 0))
      const any = parts.some(p => p.normal), normals = any ? new Float32Array(verts * 3) : null
      let v = 0, t = 0
      for (const p of parts) {
        for (let i = 0; i < p.count; i++) positions.set(p.position(i), (v + i) * 3)
        // A mirrored part is wound the other way round.
        for (let i = 0; i < p.index.length; i += 3) { indices[t + i] = v + p.index[i]; indices[t + i + 1] = v + p.index[i + (p.flip ? 2 : 1)]; indices[t + i + 2] = v + p.index[i + (p.flip ? 1 : 2)] }
        if (p.normal) for (let i = 0; i < p.count; i++) normals.set(p.normal(i), (v + i) * 3)
        else if (any) normals.set(smoothNormals(positions.subarray(v * 3, (v + p.count) * 3), indices.subarray(t, t + p.index.length).map(i => i - v)), v * 3)
        v += p.count; t += p.index.length
      }
      return {positions, normals, indices: parts.length ? indices : null, meshCount, triangleCount: t / 3}
    },
  }
}
/** Vertex normals from the faces, larger faces counting more; vertices that lie in one place share theirs. */
function smoothNormals(positions, indices) {
  const n = positions.length / 3, first = new Uint32Array(n), seen = new Map(), out = new Float32Array(n * 3)
  for (let i = 0; i < n; i++) { const k = `${positions[i * 3]},${positions[i * 3 + 1]},${positions[i * 3 + 2]}`; if (!seen.has(k)) seen.set(k, i); first[i] = seen.get(k) }
  for (let t = 0; t < indices.length; t += 3) { const f = faceOf(positions, indices[t], indices[t + 1], indices[t + 2]); for (let k = 0; k < 3; k++) { const v = first[indices[t + k]] * 3; out[v] += f[0]; out[v + 1] += f[1]; out[v + 2] += f[2] } }
  for (let i = 0; i < n; i++) { const v = first[i] * 3; if (first[i] !== i) { out[i * 3] = out[v]; out[i * 3 + 1] = out[v + 1]; out[i * 3 + 2] = out[v + 2]; continue } const l = Math.hypot(out[v], out[v + 1], out[v + 2]) || 1; out[v] /= l; out[v + 1] /= l; out[v + 2] /= l }
  return out
}
/** The face's normal, twice its area long. */
function faceOf(p, a, b, c) {
  a *= 3; b *= 3; c *= 3
  const ux = p[b] - p[a], uy = p[b + 1] - p[a + 1], uz = p[b + 2] - p[a + 2], vx = p[c] - p[a], vy = p[c + 1] - p[a + 1], vz = p[c + 2] - p[a + 2]
  return [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx]
}
/** Strips and fans as plain triangles. */
function triangles(index, mode) {
  if (mode === 4) return index.length % 3 ? index.slice(0, index.length - index.length % 3) : index
  const out = []
  for (let i = 0; i + 2 < index.length; i++) out.push(...(mode === 6 ? [index[0], index[i + 1], index[i + 2]] : i % 2 ? [index[i + 1], index[i], index[i + 2]] : [index[i], index[i + 1], index[i + 2]]))
  return out
}

// ---- GLB

const READ = {5120: ['getInt8', 1, 127], 5121: ['getUint8', 1, 255], 5122: ['getInt16', 2, 32767], 5123: ['getUint16', 2, 65535], 5125: ['getUint32', 4, 4294967295], 5126: ['getFloat32', 4, 1]}
const WIDTH = {SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16}

/** Every triangle of a .glb where it stands in its scene, skins in their rest pose. Throws, and says why, on what it cannot read. */
export function parseGlbTriangles(arrayBuffer) {
  const b = bytesOf(arrayBuffer); if (!b || b.length < 20) throw Error('Not a GLB: too short')
  const d = new DataView(b.buffer, b.byteOffset, b.byteLength)
  if (d.getUint32(0, true) !== 0x46546c67 || d.getUint32(4, true) !== 2) throw Error('Not a GLB 2.0')
  let gltf = null, bin = 0, binEnd = 0
  for (let at = 12; at + 8 <= b.length;) {
    const len = d.getUint32(at, true), kind = d.getUint32(at + 4, true); if (at + 8 + len > b.length) throw Error('GLB is cut off')
    if (kind === 0x4e4f534a && !gltf) gltf = JSON.parse(new TextDecoder().decode(b.subarray(at + 8, at + 8 + len)))
    if (kind === 0x004e4942 && !bin) { bin = at + 8; binEnd = bin + len }
    at += 8 + len
  }
  if (!gltf) throw Error('GLB has no JSON')
  const nodes = gltf.nodes ?? [], cache = new Map()

  function values(v, byteOffset, type, width, count, normalized) {
    const view = gltf.bufferViews[v], [get, size, top] = READ[type] ?? [], out = new Float64Array(count * width)
    if (!get) throw Error(`Unknown component type ${type}`)
    for (const e of Object.keys(view.extensions ?? {})) if (/compression/.test(e)) throw Error(`Unsupported compression: ${e}`)
    if (gltf.buffers[view.buffer].uri !== undefined || view.buffer !== 0) throw Error('GLB keeps its data in another file')
    const stride = view.byteStride || size * width, from = bin + (view.byteOffset ?? 0) + (byteOffset ?? 0)
    if (!bin || count && from + (count - 1) * stride + size * width > binEnd) throw Error('GLB data runs past its end')
    for (let i = 0; i < count; i++) for (let k = 0; k < width; k++) { const n = d[get](from + i * stride + k * size, true); out[i * width + k] = normalized && type !== 5126 ? Math.max(n / top, -1) : n }
    return out
  }
  function accessor(id) {
    if (cache.has(id)) return cache.get(id)
    const a = gltf.accessors[id], width = WIDTH[a.type], out = a.bufferView === undefined ? new Float64Array(a.count * width) : values(a.bufferView, a.byteOffset, a.componentType, width, a.count, a.normalized)
    if (a.sparse) {
      const s = a.sparse, at = values(s.indices.bufferView, s.indices.byteOffset, s.indices.componentType, 1, s.count), v = values(s.values.bufferView, s.values.byteOffset, a.componentType, width, s.count, a.normalized)
      at.forEach((n, i) => { for (let k = 0; k < width; k++) out[n * width + k] = v[i * width + k] })
    }
    const r = {v: out, count: a.count, width}; cache.set(id, r); return r
  }

  const world = new Array(nodes.length), seen = new Set(), scene = gltf.scenes?.[gltf.scene ?? 0]
  const child = new Set(nodes.flatMap(n => n.children ?? []))
  const walk = (i, up) => { if (seen.has(i) || !nodes[i]) return; seen.add(i); world[i] = times(up, nodeMatrix(nodes[i])); for (const c of nodes[i].children ?? []) walk(c, world[i]) }
  for (const i of scene?.nodes ?? nodes.keys()) if (scene || !child.has(i)) walk(i, ONE)
  const shown = [...seen]
  nodes.forEach((_, i) => { if (!child.has(i)) walk(i, ONE) })   // a skin may hang on bones outside the scene

  const all = heap(); let meshCount = 0
  for (const i of shown) {
    const node = nodes[i], mesh = gltf.meshes?.[node.mesh]; if (!mesh) continue
    meshCount++
    const skin = gltf.skins?.[node.skin], weights = node.weights ?? mesh.weights ?? []
    let bones = null
    if (skin) { const ibm = skin.inverseBindMatrices === undefined ? null : accessor(skin.inverseBindMatrices).v; bones = skin.joints.map((j, k) => ibm ? times(world[j] ?? ONE, ibm.subarray(k * 16, k * 16 + 16)) : world[j] ?? ONE) }
    for (const p of mesh.primitives) {
      const mode = p.mode ?? 4; if (mode < 4) continue
      const packed = Object.keys(p.extensions ?? {}).find(e => /compression/.test(e))
      if (packed && (gltf.extensionsRequired?.includes(packed) || gltf.accessors[p.attributes.POSITION]?.bufferView === undefined)) throw Error(`Unsupported compression: ${packed}`)
      if (p.attributes.POSITION === undefined) continue
      const P = accessor(p.attributes.POSITION), Nr = p.attributes.NORMAL === undefined ? null : accessor(p.attributes.NORMAL)
      const morphs = (p.targets ?? []).map((t, k) => [t, weights[k] ?? 0]).filter(([, w]) => w)
      const read = (base, key) => { if (!morphs.length) return base.v; const v = base.v.slice(); for (const [t, w] of morphs) if (t[key] !== undefined) accessor(t[key]).v.forEach((x, k) => { v[k] += x * w }); return v }
      const pos = read(P, 'POSITION'), nor = Nr && read(Nr, 'NORMAL')
      const J = bones && p.attributes.JOINTS_0 !== undefined ? ['0', '1'].filter(s => p.attributes['JOINTS_' + s] !== undefined).map(s => [accessor(p.attributes['JOINTS_' + s]).v, accessor(p.attributes['WEIGHTS_' + s]).v]) : null
      // At rest most rigs move nothing: then all bones say the same, and one matrix does for the whole skin.
      const one = J && bones.every(q => q.every((e, k) => Math.abs(e - bones[0][k]) < 1e-5)) ? bones[0] : null, base = one ?? world[i], still = normalMatrix(base)
      const at = J && !one ? v => {
        const m = new Array(16).fill(0); let sum = 0
        for (const [j, w] of J) for (let k = 0; k < 4; k++) { const f = w[v * 4 + k], q = bones[j[v * 4 + k]]; if (f && q) { sum += f; for (let e = 0; e < 16; e++) m[e] += q[e] * f } }
        return sum ? m.map(e => e / sum) : world[i]
      } : null
      const index = triangles(p.indices === undefined ? Array.from({length: P.count}, (_, k) => k) : accessor(p.indices).v, mode)
      all.add({
        count: P.count, index, flip: (at ? normalMatrix(at(index[0] ?? 0)) : still).det < 0,
        position: v => move(at ? at(v) : base, pos[v * 3], pos[v * 3 + 1], pos[v * 3 + 2]),
        normal: nor && (v => turn(at ? normalMatrix(at(v)).n : still.n, nor[v * 3], nor[v * 3 + 1], nor[v * 3 + 2])),
      })
    }
  }
  return all.done(meshCount)
}

// ---- how it moves

/** The toys that are somebody. Most stand on two legs; these go on more, or trail a tail. */
const ALIEN = /^toy-(ubo|ili|olo|elo|nelu|mofu|ulu|zubu|ebo|vulu|pufu|tilo|zobo|ziki|kibo|zilo|boku|zaka|tazi|kofu|daka|tibo|buga|zolo|voka|tolo|koba|bolo|poko|zoba|moko|nuba|toba|zaji|kolo|yulu|sila|zori|maji|vizi|nalu|zumi|taku|kazi|piki|taji|raka|ziko|tiko|zaki)$/
const ALIEN_LEGS = /^toy-(ubo|ili|olo|elo|nelu|mofu|ulu|zubu)$/, ALIEN_TAIL = /^toy-(vulu|pufu|yulu|sila|zori|zumi)$/
const WORDS = [
  ['floating_relic', /^(pearl|relic|orb|lume|hoop|ring|crystal|lantern|crown|amethyst|comet|rocket|drone|helicopter|heart|rune)$/],
  ['winged', /^(dragon|bat|fairy|bird|owl|camazotz|wings?|imp|airplane|moth|phoenix)$/],
  ['quadruped', /^(hound|wolf|cerberus|ram|grazer|spider|spiderbot|crawler|stomper|strider|queen|horse|dog|puppy|cat|scarab)$/],
  ['serpentine', /^(snake|serpent|kraken|leviathan|octopus|shoggoth|wraith|ghost|drifter|smoke|lamp|darkness|rope)$/],
  ['bouncy_prop', /^(anvil|chair|table|crate|pyramid|wedge|cone|timber|barrel|prop|blob)$/],
]
/** One of LOCOMOTIONS, from what it is called, what it is, and how it is built. aspect: half its width, height and depth. */
export function classifyLocomotion({id = '', name = '', category = 'prop', aspect = [1, 1, 1]} = {}) {
  if (category === 'item') return 'floating_relic'
  if (ALIEN.test(id)) return ALIEN_LEGS.test(id) ? 'quadruped' : ALIEN_TAIL.test(id) ? 'serpentine' : 'biped'
  if (id === 'genie') return 'serpentine'   // the one god without legs
  const words = `${id} ${name}`.toLowerCase().split(/[^a-z]+/)
  if (category !== 'god' && category !== 'walker') for (const [mode, re] of WORDS) if (words.some(w => re.test(w))) return mode
  if (category === 'prop') return 'bouncy_prop'
  // Nothing in the name: a body much longer than it is tall goes on all fours.
  return aspect[2] > aspect[1] * 1.5 && aspect[2] > aspect[0] ? 'quadruped' : 'biped'
}

// ---- triangles to a crowd

/** mulberry32, started from a name: the same model always gives the same points. */
function dice(text) {
  let a = 2166136261; for (let i = 0; i < text.length; i++) a = Math.imul(a ^ text.charCodeAt(i), 16777619)
  return () => { a = a + 0x6d2b79f5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296 }
}
const CELLS = 64
/** The model seen from the front: for each of CELLS x CELLS squares how far it comes towards you, -Infinity where there is nothing. Row 0 is the top. */
function frontOf(p, index) {
  const z = new Float64Array(CELLS * CELLS).fill(-Infinity), X = v => (p[v * 3] + 1) * CELLS / 2, Y = v => (1 - p[v * 3 + 1]) * CELLS / 2
  const put = (c, r, d) => { const k = clamp(r, 0, CELLS - 1) * CELLS + clamp(c, 0, CELLS - 1); if (d > z[k]) z[k] = d }
  for (let t = 0; t < index.length; t += 3) {
    const [a, b, c] = [index[t], index[t + 1], index[t + 2]], ax = X(a), ay = Y(a), bx = X(b), by = Y(b), cx = X(c), cy = Y(c), area = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
    for (const v of [a, b, c]) put(Math.floor(X(v)), Math.floor(Y(v)), p[v * 3 + 2])
    if (Math.abs(area) < 1e-9) continue
    for (let r = Math.ceil(Math.min(ay, by, cy) - .5); r + .5 <= Math.max(ay, by, cy); r++) for (let q = Math.ceil(Math.min(ax, bx, cx) - .5); q + .5 <= Math.max(ax, bx, cx); q++) {
      const u = ((q + .5 - ax) * (cy - ay) - (cx - ax) * (r + .5 - ay)) / area, v = ((bx - ax) * (r + .5 - ay) - (q + .5 - ax) * (by - ay)) / area
      if (u >= 0 && v >= 0 && u + v <= 1) put(q, r, p[a * 3 + 2] * (1 - u - v) + p[b * 3 + 2] * u + p[c * 3 + 2] * v)
    }
  }
  return z
}
/** The head of something that lives: {y, x, w, h}, or null when an animal shows none. tall: built like a person, a small head over wide shoulders. maybe: that, or a dome. bobble: a part on top with less than this share of him is a curl or a ball, not a head. row(r): the [first, last] filled square at his middle. */
function headOf(row, top, H, area, {tall, maybe, animal, bobble}) {
  const wide = r => { const q = row(r); return q ? q[1] - q[0] + 1 : 0 }, last = Math.min(CELLS - 1, top + Math.round(H * CELLS / 2 * .55))
  let from = top; while (from < last && wide(from) < 5) from++   // a spike, a horn or an antenna is not a head yet
  const start = from
  const box = (a, b) => { let x = 0, w = 0, n = 0; for (let r = a; r <= b; r++) { const q = row(r); if (q) { x += (q[0] + q[1] + 1) / 2; n++; w = Math.max(w, q[1] - q[0] + 1) } } return {y: 1 - (a + b + 1) / CELLS, x: x / Math.max(1, n) / CELLS * 2 - 1, w: w * 2 / CELLS, h: (b - a + 1) * 2 / CELLS} }
  /** The head ends where he gets much wider than he was so far. */
  const shoulders = () => { for (let r = start, sum = 0, n = 0; r <= last; r++) { const w = wide(r); if (r - start >= H * CELLS / 2 * .09 && w > sum / n * 1.4) return {...box(start, r - 1), w: sum / n * 2 / CELLS}; sum += w; n++ } return null }
  const flare = tall && shoulders(); if (flare) return flare
  for (let r = from, peak = 0, low = Infinity, neck = from, size = 0, held = 0; r <= last; r++) {
    const w = wide(r); size += w
    if (w > peak && low === Infinity) peak = w
    if (w <= peak * .78 && w < low) { low = w; neck = r; held = size }
    if (low < Infinity && w >= low * 1.3 + 1) {
      if (held > area * bobble && neck - from > 3) {
        // Twice as wide as what sits on top: that is a chest over a waist, and the head is the part on top.
        const b = box(from, neck - 1), s = maybe && shoulders(); return s && b.w > s.w * 1.85 ? s : b
      }
      from = r; peak = w; low = Infinity; size = w   // too small: a bobble on a stalk, a bun, an ear. The head comes below it
    }
  }
  if (animal) return null
  // No neck at all: as deep as he is wide up there.
  const w = wide(Math.min(last, start + Math.round(H * CELLS / 2 * .1))) * 2 / CELLS, h = clamp(w, H * .18, H * .5)
  return {...box(start, Math.min(last, start + Math.round(h * CELLS / 2))), w}
}
/** Where his face goes: on the head if he has one, else the best filled, foremost spot in the upper middle. */
function faceSpot(p, index, aspect, locomotion, category) {
  const z = frontOf(p, index), xOf = c => (c + .5) / CELLS * 2 - 1, yOf = r => 1 - (r + .5) / CELLS * 2, there = (c, r) => c >= 0 && r >= 0 && c < CELLS && r < CELLS && z[r * CELLS + c] > -Infinity
  const H = aspect[1] * 2, alive = category !== 'prop' && category !== 'item'
  // The middle of the body, and the top of what stands there: a raised staff at his side is not his head.
  let sum = 0, n = 0; for (let r = 0; r < CELLS; r++) for (let c = 0; c < CELLS; c++) if (there(c, r)) { sum += xOf(c); n++ }
  const mid = alive ? clamp(sum / n, -.2, .2) : sum / n
  let top = 0; for (let r = 0; r < CELLS; r++) { let run = 0; for (let c = 0; c < CELLS; c++) if (there(c, r) && Math.abs(xOf(c) - mid) < .16) run++; if (run >= 2) { top = r; break } }
  const row = r => {
    let at = -1; for (let c = 0; c < CELLS; c++) if (there(c, r) && Math.abs(xOf(c) - mid) < .16 && (at < 0 || Math.abs(xOf(c) - mid) < Math.abs(xOf(at) - mid))) at = c
    if (at < 0) return null
    let a = at, b = at; while (there(a - 1, r)) a--; while (there(b + 1, r)) b++; return [a, b]
  }
  const head = alive ? headOf(row, top, H, n, {tall: category === 'god' || category === 'walker', maybe: category === 'foe' || category === 'monster', animal: locomotion === 'quadruped' && aspect[2] > aspect[1] * .6, bobble: {quadruped: .06, serpentine: .077}[locomotion] ?? .03}) : null
  const w0 = head ? clamp(head.w * .9, .34, .6) : clamp(Math.min(aspect[0] * .9, H * .75), .34, .68), h0 = clamp(head ? Math.min(w0 * .6, head.h * .8) : w0 * .6, .2, .4)
  const wish = head ? head.y : yOf(top) - Math.max(H * .3, h0 * .55), to = head ? head.x : mid, reach = head ? Math.max(head.h * .25, 2 / CELLS) : H * .32, front = head ? .1 : alive ? .55 : .3
  const dc = Math.round(w0 * CELLS / 4), dr = Math.round(h0 * CELLS / 4)
  let best = null
  for (let r = 0; r < CELLS; r++) for (let c = 0; c < CELLS; c++) {
    const x = xOf(c), y = yOf(r); if (Math.abs(y - wish) > reach || !there(c, r)) continue
    let full = 0, all = 0, deep = 0
    for (let a = -dr; a <= dr; a++) for (let b = -dc; b <= dc; b++) { all++; if (there(c + b, r + a)) { full++; deep += z[(r + a) * CELLS + c + b] } }
    const score = full / all + front * deep / full - Math.abs(x - to) * 1.2 - Math.abs(y - wish) * (head ? 2.2 : .7)
    if (!best || score > best.score + 1e-9) best = {score, x, y, c, r}
  }
  best ??= {x: to, y: wish, c: Math.floor((to + 1) * CELLS / 2), r: Math.floor((1 - wish) * CELLS / 2)}
  // In front of everything the face covers, so nothing of the model pokes through it.
  let fz = -Infinity; for (let a = -dr; a <= dr; a++) for (let b = -dc; b <= dc; b++) if (there(best.c + b, best.r + a)) fz = Math.max(fz, z[(best.r + a) * CELLS + best.c + b])
  return {x: round3(best.x), y: round3(best.y), z: round3((fz > -Infinity ? fz : aspect[2]) + .08), w: round3(w0), h: round3(h0)}
}

/** Triangles, +Y up and +Z forward, to {id, name, category, source, locomotion, aspect, faceAnchor, pts, points}. */
export function sampleTrianglesToModel3D({id, name, category = 'prop', source = '', positions, normals = null, indices = null, locomotion, pointCount = POINT_COUNT}) {
  if (!id) throw Error('A model needs an id')
  name ??= nameOf(id)
  const index = [], raw = indices ?? Uint32Array.from({length: positions.length / 3}, (_, i) => i)
  // Only what is drawn counts: loose vertices and broken or empty triangles stay out of the box.
  const lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity]
  for (let t = 0; t + 2 < raw.length; t += 3) {
    const f = faceOf(positions, raw[t], raw[t + 1], raw[t + 2]); if (!(Math.hypot(...f) > 0) || !f.every(Number.isFinite)) continue
    for (let k = 0; k < 3; k++) { const v = raw[t + k]; index.push(v); for (let a = 0; a < 3; a++) { const q = positions[v * 3 + a]; if (q < lo[a]) lo[a] = q; if (q > hi[a]) hi[a] = q } }
  }
  if (!index.length) throw Error(`${id}: no triangles`)
  const half = Math.max(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) / 2, mid = lo.map((v, a) => (v + hi[a]) / 2), aspect = lo.map((v, a) => round3((hi[a] - v) / 2 / half))
  const p = new Float64Array(positions.length); for (let i = 0; i < p.length; i++) p[i] = (positions[i] - mid[i % 3]) / half
  const smooth = normals ?? smoothNormals(p, index), sums = new Float64Array(index.length / 3); let area = 0
  for (let t = 0; t < sums.length; t++) sums[t] = area += Math.hypot(...faceOf(p, index[t * 3], index[t * 3 + 1], index[t * 3 + 2]))

  // Big triangles get more points. Of eight throws the one farthest from the rest stays, so the crowd covers him evenly.
  const rng = dice(id), chosen = new Float64Array(pointCount * 3), q = new Array(pointCount), byte = v => Math.round(clamp(v, -1, 1) * 127) + 0
  for (let i = 0; i < pointCount; i++) {
    let far = -1, pick = null
    for (let k = 0; k < 8; k++) {
      const at = rng() * area; let a = 0, b = sums.length - 1; while (a < b) { const m = a + b >> 1; if (sums[m] > at) b = m; else a = m + 1 }
      const s = Math.sqrt(rng()), v = rng(), u = [1 - s, s * (1 - v), s * v], t = a * 3, x = [0, 0, 0]
      for (let c = 0; c < 3; c++) for (let e = 0; e < 3; e++) x[e] += p[index[t + c] * 3 + e] * u[c]
      let near = Infinity; for (let j = 0; j < i * 3; j += 3) { const dx = chosen[j] - x[0], dy = chosen[j + 1] - x[1], dz = chosen[j + 2] - x[2]; near = Math.min(near, dx * dx + dy * dy + dz * dz) }
      if (near > far) { far = near; pick = {t, u, x} }
    }
    chosen.set(pick.x, i * 3)
    const f = faceOf(p, index[pick.t], index[pick.t + 1], index[pick.t + 2]), fl = Math.hypot(...f), n = [0, 0, 0]
    for (let c = 0; c < 3; c++) for (let e = 0; e < 3; e++) n[e] += smooth[index[pick.t + c] * 3 + e] * pick.u[c]
    // Without normals of its own, a hard edge keeps the normal of the face.
    const l = Math.hypot(...n), hard = !(l > 1e-6) || !normals && (n[0] * f[0] + n[1] * f[1] + n[2] * f[2]) / l / fl < .6
    q[i] = [...pick.x, ...(hard ? f.map(e => e / fl) : n.map(e => e / l))].map(byte)
  }
  // The same order for every model. Layers hold equally many points, so point i lies at the same share of the height and the same turn in all of them.
  // Sorted as bytes, so the order still holds when they are read back.
  const angle = a => Math.atan2(a[2], a[0]), rest = (a, b) => { for (let k = 0; k < 6; k++) if (a[k] !== b[k]) return a[k] - b[k]; return 0 }
  q.sort((a, b) => a[1] - b[1] || angle(a) - angle(b) || rest(a, b))
  const crowd = []; for (let b = 0; b < BAND_COUNT; b++) crowd.push(...q.slice(Math.ceil(b * pointCount / BAND_COUNT), Math.ceil((b + 1) * pointCount / BAND_COUNT)).sort((a, c) => angle(a) - angle(c) || a[1] - c[1] || rest(a, c)))

  locomotion ??= classifyLocomotion({id, name, category, aspect})
  const pts = encodeModelPoints(Float64Array.from(crowd.flat(), v => v / 127))
  return {id, name, category, source, locomotion, aspect, faceAnchor: faceSpot(p, index, aspect, locomotion, ALIEN.test(id) ? 'coach' : category), pts, points: decodeModelPoints(pts, pointCount)}
}
/** 'toy-river-stone' to 'River Stone'. */
export const nameOf = id => id.replace(/^(coach|toy|item|foe-m|foe|monster)[-_]/, '').split(/[-_]+/).filter(Boolean).map(w => w[0].toUpperCase() + w.slice(1)).join(' ')

export function sampleGlbToModel3D(arrayBuffer, meta) { return sampleTrianglesToModel3D({...meta, ...parseGlbTriangles(arrayBuffer)}) }

/** A live Three.js Object3D, Mesh or BufferGeometry, as it stands in the world now: turn him to +Z first. Hidden parts are left out. */
export function sampleObject3DToModel3D(object3D, meta = {}) {
  const all = heap(); let meshCount = 0
  const reader = a => { const w = a.itemSize ?? 3; return a.getX ? i => [a.getX(i), a.getY(i), a.getZ(i)] : i => [a.array[i * w], a.array[i * w + 1], a.array[i * w + 2]] }
  function take(geometry, world, mesh) {
    const P = geometry.attributes?.position; if (!P) return
    meshCount++
    const at = reader(P), N = geometry.attributes.normal, no = N && reader(N), count = P.count ?? P.array.length / (P.itemSize ?? 3), {n, det} = normalMatrix(world), I = geometry.index
    const bent = mesh?.isSkinnedMesh && mesh.applyBoneTransform && mesh.position?.clone
    // Three.js bends a point in place; a normal is the way from one bent point to the next.
    const bend = v => bent ? (i => mesh.applyBoneTransform(i, mesh.position.clone().set(...v))) : null
    const place = i => { const v = at(i); if (!bent) return v; const b = bend(v)(i); return [b.x, b.y, b.z] }
    const index = I ? I.getX ? Array.from({length: I.count}, (_, i) => I.getX(i)) : Array.from(I.array ?? I) : Array.from({length: count}, (_, i) => i)
    all.add({
      count, index: triangles(index, 4), flip: det < 0, position: i => move(world, ...place(i)),
      normal: no && (i => { const v = no(i); if (!bent) return turn(n, ...v); const a = at(i), p = bend(a)(i), q = bend(a.map((e, k) => e + v[k]))(i); return turn(n, q.x - p.x, q.y - p.y, q.z - p.z) }),
    })
  }
  if (object3D?.attributes?.position) take(object3D, ONE)
  else {
    if (!object3D) throw Error('No object to sample')
    object3D.updateWorldMatrix ? object3D.updateWorldMatrix(true, true) : object3D.updateMatrixWorld?.(true)
    const visit = o => { if (o !== object3D && o.visible === false) return; if (o.geometry && !o.isLine && !o.isPoints && !o.isSprite) take(o.geometry, o.matrixWorld?.elements ?? ONE, o); for (const c of o.children ?? []) visit(c) }
    visit(object3D)
  }
  return sampleTrianglesToModel3D({id: object3D.name || object3D.uuid, ...meta, ...all.done(meshCount)})
}

// ---- everything he can be

const FIELDS = ['id', 'name', 'category', 'source', 'locomotion', 'aspect', 'faceAnchor', 'pts']
/** An entry as repertoire-3d.json keeps it, without the decoded points. */
export const storedEntry = e => Object.fromEntries(FIELDS.map(k => [k, e[k]]))

/** The models of repertoire-3d.json, and whatever is registered while the page runs. */
export function createRepertoire3D(rawJson) {
  const pointCount = rawJson?.pointCount ?? POINT_COUNT, models = new Map(), decoded = new Map(); let made = 0
  if (rawJson && rawJson.version !== 1) throw Error(`Repertoire version ${rawJson.version} is not known here`)
  for (const m of rawJson?.models ?? []) models.set(m.id, m)
  const list = () => [...models.values()], byCategory = cat => list().filter(m => m.category === cat), pool = cat => cat ? byCategory(cat) : list()
  return {
    get count() { return models.size },
    list, byCategory,
    ids: () => [...models.keys()],
    categories: () => [...new Set(list().map(m => m.category))].sort(),
    get: id => models.get(id) ?? null,
    has: id => models.has(id),
    /** Shared with everyone who asks: read it, do not write in it. */
    points(id) {
      if (!models.has(id)) return null
      if (!decoded.has(id)) decoded.set(id, decodeModelPoints(models.get(id).pts, pointCount))
      return decoded.get(id)
    },
    /** The one after currentId, round and round; the first when currentId is not among them. */
    next(currentId, category) { const p = pool(category); return p[(p.findIndex(m => m.id === currentId) + 1) % p.length] ?? null },
    random(category, rng = Math.random) { const p = pool(category); return p[Math.min(p.length - 1, Math.floor(rng() * p.length))] ?? null },
    /** An entry, the bytes of a .glb, or a Three.js object. The same id again takes the place of the old one. */
    register(input, meta = {}) {
      let e = input
      if (!input?.pts && !input?.points) {
        const m = {...meta, id: meta.id ?? (input?.name || `custom-${++made}`), pointCount}
        e = bytesOf(input) ? sampleGlbToModel3D(input, m) : sampleObject3DToModel3D(input, m)
      } else e = {...input, ...meta}
      e = {...storedEntry(e), name: e.name ?? nameOf(e.id ?? ''), category: e.category ?? 'prop', source: e.source ?? 'live', pts: e.pts ?? encodeModelPoints(e.points)}
      if (!e.id || !e.faceAnchor || !e.aspect) throw Error('A repertoire entry needs id, aspect and faceAnchor')
      e.locomotion ??= classifyLocomotion(e)
      if (!CATEGORIES.includes(e.category) || !LOCOMOTIONS.includes(e.locomotion)) throw Error(`${e.id}: unknown category or locomotion`)
      const points = decodeModelPoints(e.pts, pointCount)   // throws before anything is kept
      models.set(e.id, e); decoded.set(e.id, points)
      return e
    },
  }
}
