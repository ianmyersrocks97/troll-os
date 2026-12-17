// BLOB-09: offline, hash-pinned front-silhouette/depth projection of the 48 City head GLBs.
// Output per head: {index,width,height,rows}; rows = equal-length ASCII, ' ' empty, '1'..'9' density.
// index = position in the City heads.json `heads` array (the same order build.mjs reads); no names ship.
import {createHash} from 'node:crypto'
import {readFileSync, writeFileSync, readdirSync} from 'node:fs'
import {join, resolve} from 'node:path'

const here = import.meta.dirname.replaceAll('\\', '/')
export const COLS = 30, ROWS = 20, SUB_X = 4, SUB_Y = 8   // glyph cell is ~1:2, so 4x8 subsamples are square
const HEADS_JSON = 'src/scenes/characters/heads.json'
const HEADS_DIR = 'public/assets/characters/heads'
const sha = data => createHash('sha256').update(data).digest('hex')
export const headKey = stem => sha('head:' + stem).slice(0, 16)  // anonymous join key for a heads.json file stem
const rowsHash = rows => sha(rows.join('\n'))

export function parseGlb(buf) {
  if (buf.length < 28 || buf.readUInt32LE(0) !== 0x46546c67 || buf.readUInt32LE(4) !== 2) throw Error('Not a GLB 2.0')
  const jsonLen = buf.readUInt32LE(12)
  if (buf.readUInt32LE(16) !== 0x4e4f534a || 20 + jsonLen + 8 > buf.length) throw Error('Bad GLB JSON chunk')
  const gltf = JSON.parse(buf.toString('utf8', 20, 20 + jsonLen))
  const binAt = 20 + jsonLen
  if (buf.readUInt32LE(binAt + 4) !== 0x004e4942) throw Error('Bad GLB BIN chunk')
  const bin = buf.subarray(binAt + 8, binAt + 8 + buf.readUInt32LE(binAt))
  if (gltf.meshes?.length !== 1 || gltf.meshes[0].primitives.length !== 1) throw Error('Expected one mesh primitive')
  for (const n of gltf.nodes) if ((n.mesh !== undefined || n.children) && (n.matrix || n.rotation || n.scale || n.translation)) throw Error('Transformed mesh node')
  const prim = gltf.meshes[0].primitives[0]
  if ((prim.mode ?? 4) !== 4) throw Error('Not triangles')
  const view = id => {
    const a = gltf.accessors[id], v = gltf.bufferViews[a.bufferView], at = (v.byteOffset || 0) + (a.byteOffset || 0)
    return {a, at}
  }
  const p = view(prim.attributes.POSITION), i = view(prim.indices)
  if (p.a.componentType !== 5126 || p.a.type !== 'VEC3' || ![5123, 5125].includes(i.a.componentType) || i.a.count % 3) throw Error('Unsupported accessors')
  const dv = new DataView(bin.buffer, bin.byteOffset, bin.byteLength)
  const pos = new Float64Array(p.a.count * 3), idx = new Uint32Array(i.a.count)
  for (let k = 0; k < pos.length; k++) pos[k] = dv.getFloat32(p.at + 4 * k, true)
  for (let k = 0; k < idx.length; k++) {
    idx[k] = i.a.componentType === 5123 ? dv.getUint16(i.at + 2 * k, true) : dv.getUint32(i.at + 4 * k, true)
    if (idx[k] >= p.a.count) throw Error('Index out of range')
  }
  return {pos, idx}
}

// Look down -Z from +Z (heads face +Z): screen x = world x, screen y = -world y; front-most depth wins.
export function project({pos, idx}) {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity
  for (let k = 0; k < pos.length; k += 3) {
    x0 = Math.min(x0, pos[k]); x1 = Math.max(x1, pos[k]); y0 = Math.min(y0, pos[k + 1]); y1 = Math.max(y1, pos[k + 1])
    z0 = Math.min(z0, pos[k + 2]); z1 = Math.max(z1, pos[k + 2])
  }
  const w = x1 - x0, h = y1 - y0
  if (!(w > 0 && h > 0)) throw Error('Degenerate head')
  const s = Math.min(COLS / w, 2 * ROWS / h)            // glyph units per world unit (cell width = 1, height = 2)
  const width = Math.min(COLS, Math.ceil(w * s - 1e-9)), height = Math.min(ROWS, Math.ceil(h * s / 2 - 1e-9))
  const sw = width * SUB_X, sh = height * SUB_Y
  const sx = (sw - w * s * SUB_X) / 2 + 0, sy = (sh - h * s * SUB_Y / 2) / 2   // centre the fit inside the grid
  const kx = s * SUB_X, ky = s * SUB_Y / 2
  const depth = new Float64Array(sw * sh).fill(-Infinity)
  const zr = z1 - z0 || 1
  const X = k => sx + (pos[k] - x0) * kx, Y = k => sy + (y1 - pos[k + 1]) * ky
  for (let t = 0; t < idx.length; t += 3) {
    const a = idx[t] * 3, b = idx[t + 1] * 3, c = idx[t + 2] * 3
    const ax = X(a), ay = Y(a), bx = X(b), by = Y(b), cx = X(c), cy = Y(c)
    const area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    if (area === 0) continue
    const px0 = Math.max(0, Math.floor(Math.min(ax, bx, cx))), px1 = Math.min(sw - 1, Math.floor(Math.max(ax, bx, cx)))
    const py0 = Math.max(0, Math.floor(Math.min(ay, by, cy))), py1 = Math.min(sh - 1, Math.floor(Math.max(ay, by, cy)))
    for (let py = py0; py <= py1; py++) for (let px = px0; px <= px1; px++) {
      const qx = px + 0.5, qy = py + 0.5
      const l0 = ((bx - qx) * (cy - qy) - (by - qy) * (cx - qx)) / area
      const l1 = ((cx - qx) * (ay - qy) - (cy - qy) * (ax - qx)) / area
      const l2 = 1 - l0 - l1
      if (l0 < 0 || l1 < 0 || l2 < 0) continue
      const z = l0 * pos[a + 2] + l1 * pos[b + 2] + l2 * pos[c + 2]
      if (z > depth[py * sw + px]) depth[py * sw + px] = z
    }
  }
  const rows = []
  for (let r = 0; r < height; r++) {
    let line = ''
    for (let c = 0; c < width; c++) {
      let n = 0, near = 0
      for (let j = 0; j < SUB_Y; j++) for (let i = 0; i < SUB_X; i++) {
        const d = depth[(r * SUB_Y + j) * sw + c * SUB_X + i]
        if (d > -Infinity) { n++; near += (d - z0) / zr }
      }
      line += n ? 1 + Math.min(8, Math.floor((0.5 * n / (SUB_X * SUB_Y) + 0.5 * near / n) * 9)) : ' '
    }
    rows.push(line)
  }
  return {width, height, rows}
}

function inputs(cityRoot) {
  const root = resolve(cityRoot)
  const headsJson = readFileSync(join(root, HEADS_JSON))
  const list = JSON.parse(headsJson).heads
  if (list.length !== 48) throw Error('Character catalog mismatch')
  const stems = list.map(h => h.file.split('/').pop().replace(/\.glb$/, ''))
  const onDisk = readdirSync(join(root, HEADS_DIR)).filter(n => n.endsWith('.glb')).map(n => n.slice(0, -4)).sort()
  if (onDisk.join() !== [...stems].sort().join()) throw Error('Head files differ from catalog')
  return {root, headsSha: sha(headsJson), stems}
}

function project48({root, stems}, lock) {
  const bytes = stems.map((stem, index) => {
    const data = readFileSync(join(root, HEADS_DIR, stem + '.glb'))
    if (lock && (sha(data) !== lock.heads[index].glb || headKey(stem) !== lock.heads[index].key)) throw Error('Input changed: head ' + index)
    return data
  })
  return bytes.map((data, index) => ({index, ...project(parseGlb(data))}))
}

export function readLock() { return JSON.parse(readFileSync(here + '/heads-lock.json', 'utf8')) }

export function buildHeads(cityRoot = process.env.CITY_ROOT || 'C:/Repos/hexgenie-city') {
  return checkProjection(cityRoot,readLock())
}

export function checkProjection(cityRoot,lock) {
  const inp = inputs(cityRoot)
  if (lock.version !== 1 || lock.count !== 48 || lock.heads.length !== 48) throw Error('Bad heads lock')
  if (inp.headsSha !== lock.catalog) throw Error('Input changed: heads.json')
  const out = project48(inp, lock)
  out.forEach((r, i) => { if (rowsHash(r.rows) !== lock.heads[i].rows) throw Error('Projection changed: head ' + i) })
  return out
}

if (process.argv[1] === import.meta.filename) {
  const root = process.argv.find((a, i) => i > 1 && !a.startsWith('--')) || process.env.CITY_ROOT || 'C:/Repos/hexgenie-city'
  if (process.argv.includes('--write-lock')) {
    const inp = inputs(root)
    const lock = {version: 1, count: 48, grid: [COLS, ROWS, SUB_X, SUB_Y], catalog: inp.headsSha, heads: []}
    const out = project48(inp, null)
    inp.stems.forEach((stem, i) => lock.heads.push({index: i, key: headKey(stem), glb: sha(readFileSync(join(inp.root, HEADS_DIR, stem + '.glb'))), rows: rowsHash(out[i].rows)}))
    writeFileSync(here + '/heads-lock.json', JSON.stringify(lock, null, 1) + '\n')
  }
  const heads = buildHeads(root)
  if (process.argv.includes('--show')) for (const h of heads) console.log('#' + h.index, h.width + 'x' + h.height + '\n' + h.rows.join('\n'))
  console.log('heads', heads.length, sha(JSON.stringify(heads)))
}
