// Software contact sheet so the shapes can be judged by eye, no GPU:
//   node preview.mjs [draft|fine|museum] [ids,comma] [out.png]
import { writeFileSync, mkdirSync } from 'node:fs'
import { dirname } from 'node:path'
import { deflateSync, crc32 } from 'node:zlib'
import { bake } from './bake.mjs'
import { CATALOG } from './catalog.mjs'

const [detail = 'fine', ids = '', out = 'D:/outputs/arena-1224/forge-sheet.png'] = process.argv.slice(2)
const items = ids ? ids.split(',') : CATALOG.map(c => c.id)
const TILE = 460, SS = 2, COLUMNS = items.length > 2 ? 4 : 2
const rows = Math.ceil(items.length * 2 / COLUMNS)
const width = TILE * COLUMNS, height = TILE * rows
const image = Buffer.alloc(height * (width * 3 + 1), 30)
for (let y = 0; y < height; y++) image[y * (width * 3 + 1)] = 0 // PNG filter byte per row

// Terrain is drawn as the game would: the height patch coloured by height and slope, plus props.
function withGround(r) {
  if (!r.heights) return r
  const { n, heights } = r, base = r.positions.length / 3
  const positions = Array.from(r.positions), normals = Array.from(r.normals), colors = Array.from(r.colors), indices = Array.from(r.indices)
  const step = r.size[0] / (n - 1), at = (i, j) => heights[Math.max(0, Math.min(n - 1, j)) * n + Math.max(0, Math.min(n - 1, i))]
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const y = at(i, j), gx = (at(i + 1, j) - at(i - 1, j)) / (2 * step), gz = (at(i, j + 1) - at(i, j - 1)) / (2 * step), l = Math.hypot(gx, 1, gz)
    positions.push(-r.size[0] / 2 + i * step, y, -r.size[2] / 2 + j * step)
    normals.push(-gx / l, 1 / l, -gz / l)
    colors.push(...(y < -0.15 ? [96, 86, 68] : Math.hypot(gx, gz) > 0.75 ? [134, 112, 92] : [104 + y * 16, 132 + y * 8, 66]), 0)
  }
  for (let j = 0; j < n - 1; j++) for (let i = 0; i < n - 1; i++) {
    const a = base + j * n + i
    indices.push(a, a + n, a + 1, a + 1, a + n, a + n + 1)
  }
  return { ...r, positions, normals, colors, indices }
}

function draw(r, yaw, column, row) {
  const S = TILE * SS, color = new Float32Array(S * S * 3), depth = new Float32Array(S * S).fill(-Infinity)
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) color.set([38 - y / S * 12, 34 - y / S * 10, 50 - y / S * 14], (y * S + x) * 3)
  const pitch = r.heights ? 0.62 : 0.34, cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch)
  const view = (x, y, z) => { const a = x * cy - z * sy, b = x * sy + z * cy; return [a, y * cp - b * sp, y * sp + b * cp] }
  const count = r.positions.length / 3, points = []
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
  for (let v = 0; v < count; v++) {
    const p = view(r.positions[v * 3], r.positions[v * 3 + 1], r.positions[v * 3 + 2])
    points.push(p)
    x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]); y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1])
  }
  const scale = S * 0.92 / Math.max(x1 - x0, y1 - y0)
  const sun = [-0.5, 0.68, 0.54]
  const lit = []
  for (let v = 0; v < count; v++) {
    const n = view(r.normals[v * 3], r.normals[v * 3 + 1], r.normals[v * 3 + 2])
    const diffuse = Math.max(0, n[0] * sun[0] + n[1] * sun[1] + n[2] * sun[2]), sky = 0.5 + 0.5 * r.normals[v * 3 + 1]
    const glow = r.colors[v * 4 + 3] / 255
    lit.push([0, 1, 2].map(c => r.colors[v * 4 + c] * (glow + (1 - glow) * ([0.34, 0.36, 0.46][c] + 0.22 * sky + [0.86, 0.76, 0.6][c] * diffuse))))
  }
  for (let t = 0; t < r.indices.length; t += 3) {
    const ids3 = [r.indices[t], r.indices[t + 1], r.indices[t + 2]]
    const [a, b, c] = ids3.map(v => [(points[v][0] - (x0 + x1) / 2) * scale + S / 2, S / 2 - (points[v][1] - (y0 + y1) / 2) * scale, points[v][2]])
    const area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    if (area >= 0) continue // back face (screen y points down)
    for (let y = Math.max(0, Math.floor(Math.min(a[1], b[1], c[1]))); y <= Math.min(S - 1, Math.max(a[1], b[1], c[1])); y++)
      for (let x = Math.max(0, Math.floor(Math.min(a[0], b[0], c[0]))); x <= Math.min(S - 1, Math.max(a[0], b[0], c[0])); x++) {
        const u = ((b[0] - x) * (c[1] - y) - (b[1] - y) * (c[0] - x)) / area
        const v = ((c[0] - x) * (a[1] - y) - (c[1] - y) * (a[0] - x)) / area
        const w = 1 - u - v
        if (u < 0 || v < 0 || w < 0) continue
        const z = u * a[2] + v * b[2] + w * c[2], p = y * S + x
        if (z <= depth[p]) continue
        depth[p] = z
        for (let k = 0; k < 3; k++) color[p * 3 + k] = u * lit[ids3[0]][k] + v * lit[ids3[1]][k] + w * lit[ids3[2]][k]
      }
  }
  for (let y = 0; y < TILE; y++) for (let x = 0; x < TILE; x++) for (let k = 0; k < 3; k++) {
    let sum = 0
    for (let j = 0; j < SS; j++) for (let i = 0; i < SS; i++) sum += color[((y * SS + j) * S + x * SS + i) * 3 + k]
    image[(row * TILE + y) * (width * 3 + 1) + 1 + (column * TILE + x) * 3 + k] = Math.min(255, sum / (SS * SS))
  }
}

let tile = 0
for (const id of items) {
  const result = await bake({ id, seed: 1, detail })
  console.log(`${id.padEnd(8)} ${detail} tris=${result.tris} samples=${result.samples} ms=${Math.round(result.ms)} size=${result.size.map(v => v.toFixed(2)).join('x')}`)
  const scene = withGround(result)
  for (const yaw of [-0.6, Math.PI - 0.85]) { draw(scene, yaw, tile % COLUMNS, Math.floor(tile / COLUMNS)); tile++ }
}

const chunk = (type, data) => {
  const body = Buffer.concat([Buffer.from(type), data]), head = Buffer.alloc(4), tail = Buffer.alloc(4)
  head.writeUInt32BE(data.length); tail.writeUInt32BE(crc32(body))
  return Buffer.concat([head, body, tail])
}
const header = Buffer.alloc(13)
header.writeUInt32BE(width, 0); header.writeUInt32BE(height, 4); header.set([8, 2, 0, 0, 0], 8)
mkdirSync(dirname(out), { recursive: true })
writeFileSync(out, Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', header), chunk('IDAT', deflateSync(image)), chunk('IEND', Buffer.alloc(0))]))
console.log(out)
