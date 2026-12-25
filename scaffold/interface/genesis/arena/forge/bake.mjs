// Bakes one forge item on this thread: sample the distance field, surface nets, then ambient
// occlusion by marching the same field. The occlusion rays are the real cost, so the timer is this
// PC's measured work and nothing is padded.
import { build, rng, TERRAIN_SPAN } from './shapes.mjs'

export const DETAIL = Object.freeze({
  draft: Object.freeze({ cap: 12000, rays: 12, steps: 14, field: 65, drops: 1 }),
  fine: Object.freeze({ cap: 40000, rays: 128, steps: 24, field: 129, drops: 4 }),
  museum: Object.freeze({ cap: 90000, rays: 320, steps: 32, field: 257, drops: 8 }),
})
const GRID_SHARE = { draft: 0.25, fine: 0.06, museum: 0.015 }
const MAX_POINTS = 6e6

const pause = typeof setImmediate === 'function'
  ? () => new Promise(resolve => setImmediate(resolve))
  : (() => { // setTimeout is clamped to 4 ms in browsers; a channel message is not.
    const channel = new MessageChannel(), waiting = []
    channel.port1.onmessage = () => waiting.shift()()
    return () => new Promise(resolve => { waiting.push(resolve); channel.port2.postMessage(0) })
  })()

export class BakeCancelled extends Error {
  constructor() { super('cancelled'); this.name = 'BakeCancelled' }
}

function crew({ onProgress = () => {}, cancelled = () => false, now = () => performance.now() }) {
  let last = now(), progress = 0, extra = 0, evals = () => 0
  const state = {
    now,
    count: n => { extra += n },
    counting: fn => { evals = fn },
    get samples() { return evals() + extra },
    report(value) { progress = Math.min(1, Math.max(progress, value)) },
    // Call between small units of work; yields every ~25 ms so a cancel message can arrive.
    async breathe() {
      if (cancelled()) throw new BakeCancelled()
      if (now() - last < 25) return
      onProgress(progress, state.samples)
      await pause()
      last = now()
      if (cancelled()) throw new BakeCancelled()
    },
    finish() { progress = 1; onProgress(1, state.samples) },
  }
  return state
}

async function sample(shape, h, grounded, work) {
  const [x0, y0, z0, x1, y1, z1] = shape.bounds
  // y = 0 must fall between two sample layers so the flat underside comes out exactly flat.
  const origin = [x0 - 2.5 * h, grounded ? -1.5 * h : y0 - 2.5 * h, z0 - 2.5 * h]
  const nx = Math.ceil((x1 - origin[0]) / h) + 3, ny = Math.ceil((y1 - origin[1]) / h) + 3, nz = Math.ceil((z1 - origin[2]) / h) + 3
  const values = new Float32Array(nx * ny * nz), B = 6
  const skip = (B - 1) / 2 * Math.sqrt(3) * h * 1.4 + 0.08
  for (let bk = 0; bk < nz; bk += B) for (let bj = 0; bj < ny; bj += B) {
    for (let bi = 0; bi < nx; bi += B) {
      const mid = (B - 1) / 2
      const centre = shape.distance(origin[0] + (bi + mid) * h, origin[1] + (bj + mid) * h, origin[2] + (bk + mid) * h)
      const far = Math.abs(centre) > skip
      for (let k = bk; k < Math.min(nz, bk + B); k++) for (let j = bj; j < Math.min(ny, bj + B); j++) for (let i = bi; i < Math.min(nx, bi + B); i++) {
        values[(k * ny + j) * nx + i] = far ? centre : shape.distance(origin[0] + i * h, origin[1] + j * h, origin[2] + k * h)
      }
      await work.breathe()
    }
  }
  for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++)
    if ((!i || !j || !k || i === nx - 1 || j === ny - 1 || k === nz - 1) && values[(k * ny + j) * nx + i] < 0) values[(k * ny + j) * nx + i] = h
  return { values, nx, ny, nz, h, origin }
}

// Surface nets is only closed where the solid has no edge-only or corner-only contacts. Fill those
// contacts in (inside only ever grows, so this terminates); then every mesh edge has two triangles.
async function repair(grid, work) {
  const { values, nx, ny, nz, h } = grid
  const axis = [1, nx, nx * ny], fill = at => { values[at] = -0.05 * h }
  const corner = [0, 1, nx, nx + 1, nx * ny, nx * ny + 1, nx * ny + nx, nx * ny + nx + 1]
  for (let changed = true; changed;) {
    changed = false
    for (let k = 0; k < nz - 1; k++) {
      for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
        const at = (k * ny + j) * nx + i
        for (let plane = 0; plane < 3; plane++) {
          const u = axis[plane], v = axis[(plane + 1) % 3]
          const a = values[at] < 0, b = values[at + u] < 0, c = values[at + v] < 0, d = values[at + u + v] < 0
          if (a === d && b === c && a !== b) { fill(a ? at + u : at); changed = true }
        }
        let inside = 0, mask = 0
        for (let n = 0; n < 8; n++) if (values[at + corner[n]] < 0) { inside++; mask |= 1 << n }
        if (inside !== 2 && inside !== 6) continue
        const pair = inside === 2 ? mask : 255 ^ mask
        for (let n = 0; n < 4; n++) if (pair === ((1 << n) | (1 << (7 - n)))) { fill(at + corner[inside === 2 ? n ^ 1 : n]); changed = true }
      }
      await work.breathe()
    }
  }
}

// The grid edges that cross the surface; each becomes one quad.
function crossings({ values, nx, ny, nz }, visit) {
  const step = [1, nx, nx * ny]
  for (let k = 0; k < nz - 1; k++) for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    const at = (k * ny + j) * nx + i, inside = values[at] < 0
    if (j && k && inside !== values[at + step[0]] < 0) visit(0, i, j, k, inside)
    if (k && i && inside !== values[at + step[1]] < 0) visit(1, i, j, k, inside)
    if (i && j && inside !== values[at + step[2]] < 0) visit(2, i, j, k, inside)
  }
}

async function mesh(shape, cap, grounded, work) {
  const [x0, y0, z0, x1, y1, z1] = shape.bounds
  const extent = Math.max(x1 - x0, y1 - y0, z1 - z0)
  const floor = Math.cbrt((x1 - x0 + 0.5) * (y1 - y0 + 0.5) * (z1 - z0 + 0.5) / MAX_POINTS)
  const count = grid => { let n = 0; crossings(grid, () => { n += 2 }); return n }
  let grid = await sample(shape, extent / 56, grounded, work)
  await repair(grid, work)
  let tris = count(grid)
  let h = Math.max(floor, grid.h * Math.sqrt(tris / (cap * 0.95)))
  for (;;) {
    grid = await sample(shape, h, grounded, work)
    await repair(grid, work)
    tris = count(grid)
    if (tris <= cap) return { grid, tris }
    h *= Math.sqrt(tris / cap) * 1.01
  }
}

function normalAt(shape, x, y, z, e, out) {
  const a = shape.distance(x + e, y - e, z - e), b = shape.distance(x - e, y - e, z + e)
  const c = shape.distance(x - e, y + e, z - e), d = shape.distance(x + e, y + e, z + e)
  const nx = a - b - c + d, ny = -a - b + c + d, nz = -a + b - c + d, length = Math.hypot(nx, ny, nz)
  out[0] = length ? nx / length : 0
  out[1] = length ? ny / length : 1
  out[2] = length ? nz / length : 0
}

async function extract(shape, grid, tris, work) {
  const { values, nx, ny, nz, h, origin } = grid
  const cell = new Int32Array(values.length).fill(-1), points = []
  const offset = n => [n & 1, (n >> 1) & 1, n >> 2]
  const edges = []
  for (let n = 0; n < 8; n++) for (const bit of [1, 2, 4]) if (!(n & bit)) edges.push([n, n | bit])
  const v = new Float64Array(8)
  for (let k = 0; k < nz - 1; k++) {
    for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      const at = (k * ny + j) * nx + i
      let inside = 0
      for (let n = 0; n < 8; n++) { v[n] = values[at + (n & 1) + ((n >> 1) & 1) * nx + (n >> 2) * nx * ny]; if (v[n] < 0) inside++ }
      if (!inside || inside === 8) continue
      let sx = 0, sy = 0, sz = 0, total = 0
      for (const [a, b] of edges) {
        if (v[a] < 0 === v[b] < 0) continue
        const t = v[a] / (v[a] - v[b]), p = offset(a), q = offset(b)
        sx += p[0] + (q[0] - p[0]) * t; sy += p[1] + (q[1] - p[1]) * t; sz += p[2] + (q[2] - p[2]) * t; total++
      }
      cell[at] = points.length / 3
      points.push(origin[0] + (i + sx / total) * h, origin[1] + (j + sy / total) * h, origin[2] + (k + sz / total) * h)
    }
    await work.breathe()
  }

  const positions = new Float32Array(points), normals = new Float32Array(points.length), n = [0, 0, 0]
  for (let p = 0; p < points.length; p += 3) {
    let [x, y, z] = [points[p], points[p + 1], points[p + 2]]
    // one Newton step pulls the vertex onto the true surface, which keeps timber and stone crisp
    normalAt(shape, x, y, z, h * 0.35, n)
    const d = Math.max(-h * 0.45, Math.min(h * 0.45, shape.distance(x, y, z)))
    x -= n[0] * d; y -= n[1] * d; z -= n[2] * d
    normalAt(shape, x, y, z, h * 0.5, n)
    positions.set([x, y, z], p)
    normals.set(n, p)
    if (p % 600 === 0) await work.breathe()
  }

  const indices = new Uint32Array(tris * 3)
  let next = 0
  const length2 = (a, b) => (positions[a * 3] - positions[b * 3]) ** 2 + (positions[a * 3 + 1] - positions[b * 3 + 1]) ** 2 + (positions[a * 3 + 2] - positions[b * 3 + 2]) ** 2
  const step = [1, nx, nx * ny]
  crossings(grid, (axis, i, j, k, inside) => {
    const at = (k * ny + j) * nx + i, u = step[(axis + 1) % 3], w = step[(axis + 2) % 3]
    const a = cell[at - u - w], b = cell[at - w], c = cell[at], d = cell[at - u]
    const quad = inside ? [a, b, c, d] : [a, d, c, b]
    const s = length2(quad[0], quad[2]) <= length2(quad[1], quad[3]) ? 0 : 1
    indices.set([quad[s], quad[s + 1], quad[s + 2], quad[s], quad[s + 2], quad[(s + 3) % 4]], next)
    next += 6
  })

  // Where a feature is thinner than a cell the field's gradient can point the wrong way for the
  // triangles actually there, which shades as black flecks. Those vertices take the face normal.
  const faces = new Float32Array(positions.length)
  for (let t = 0; t < indices.length; t += 3) {
    const a = indices[t] * 3, b = indices[t + 1] * 3, c = indices[t + 2] * 3
    const ux = positions[b] - positions[a], uy = positions[b + 1] - positions[a + 1], uz = positions[b + 2] - positions[a + 2]
    const vx = positions[c] - positions[a], vy = positions[c + 1] - positions[a + 1], vz = positions[c + 2] - positions[a + 2]
    const fx = uy * vz - uz * vy, fy = uz * vx - ux * vz, fz = ux * vy - uy * vx
    for (const p of [a, b, c]) { faces[p] += fx; faces[p + 1] += fy; faces[p + 2] += fz }
  }
  for (let p = 0; p < positions.length; p += 3) {
    const length = Math.hypot(faces[p], faces[p + 1], faces[p + 2])
    if (!length || (faces[p] * normals[p] + faces[p + 1] * normals[p + 1] + faces[p + 2] * normals[p + 2]) / length >= 0.6) continue
    for (let a = 0; a < 3; a++) normals[p + a] = faces[p + a] / length
  }
  return { positions, normals, indices }
}

async function occlude(shape, { positions, normals }, h, ground, plan, work, from) {
  const [x0, y0, z0, x1, y1, z1] = shape.bounds, extent = Math.max(x1 - x0, y1 - y0, z1 - z0)
  const count = positions.length / 3, colors = new Uint8Array(count * 4), { rays, steps } = plan
  // cosine-weighted hemisphere, spun per vertex so banding turns into fine grain
  const dirs = []
  for (let r = 0; r < rays; r++) {
    const radius = Math.sqrt((r + 0.5) / rays), angle = r * 2.399963229728653
    dirs.push([radius * Math.cos(angle), radius * Math.sin(angle), Math.sqrt(1 - radius * radius)])
  }
  // small furniture only needs nearby occluders; rooms and terrain look further
  const reach = Math.min(0.9, Math.max(0.4, extent * 0.3)), lift = Math.max(0.015, h * 0.6), hit = Math.max(0.006, h * 0.1), pace = Math.max(0.02, h * 0.6)
  for (let v = 0; v < count; v++) {
    const x = positions[v * 3], y = positions[v * 3 + 1], z = positions[v * 3 + 2]
    const nx = normals[v * 3], ny = normals[v * 3 + 1], nz = normals[v * 3 + 2]
    let tx = Math.abs(ny) < 0.9 ? nz : 0, ty = Math.abs(ny) < 0.9 ? 0 : -nz, tz = Math.abs(ny) < 0.9 ? -nx : ny
    const tl = Math.hypot(tx, ty, tz) || 1
    tx /= tl; ty /= tl; tz /= tl
    const bx = ny * tz - nz * ty, by = nz * tx - nx * tz, bz = nx * ty - ny * tx
    const spin = (v * 0.754877666) % 1 * Math.PI * 2, c = Math.cos(spin), s = Math.sin(spin)
    let blocked = 0
    for (let r = 0; r < rays; r++) {
      const [du, dv, dn] = dirs[r], a = du * c - dv * s, b = du * s + dv * c
      const dx = tx * a + bx * b + nx * dn, dy = ty * a + by * b + ny * dn, dz = tz * a + bz * b + nz * dn
      let t = lift
      for (let i = 0; i < steps && t < reach; i++) {
        const qx = x + nx * lift + dx * t, qy = y + ny * lift + dy * t, qz = z + nz * lift + dz * t
        const d = Math.min(shape.distance(qx, qy, qz), qy - ground(qx, qz))
        if (d < hit) { blocked += 1 - t / reach; break }
        t += Math.max(d, pace)
      }
    }
    const [red, green, blue, glow] = shape.paint(x, y, z)
    const open = Math.max(0, 1 - 1.25 * blocked / rays), light = 0.28 + 0.72 * open
    const k = light + (1 - light) * glow / 255
    colors[v * 4] = Math.min(255, red * k)
    colors[v * 4 + 1] = Math.min(255, green * k)
    colors[v * 4 + 2] = Math.min(255, blue * k)
    colors[v * 4 + 3] = glow
    work.report(from + (1 - from) * (v + 1) / count)
    await work.breathe()
  }
  return colors
}

// Droplet erosion over the height patch: each droplet carries soil downhill, cutting gullies.
async function erode(base, n, perCell, seed, work) {
  const field = Float64Array.from(base), random = rng(seed ^ 0x5eed), cellSize = TERRAIN_SPAN / (n - 1)
  const drops = Math.round(n * n * perCell)
  const at = (x, z) => {
    const i = Math.floor(x), j = Math.floor(z), u = x - i, w = z - j, p = j * n + i
    const a = field[p], b = field[p + 1], c = field[p + n], d = field[p + n + 1]
    return { p, u, w, h: (a * (1 - u) + b * u) * (1 - w) + (c * (1 - u) + d * u) * w, gx: (b - a) * (1 - w) + (d - c) * w, gz: (c - a) * (1 - u) + (d - b) * u }
  }
  const spread = ({ p, u, w }, amount) => {
    field[p] += amount * (1 - u) * (1 - w); field[p + 1] += amount * u * (1 - w)
    field[p + n] += amount * (1 - u) * w; field[p + n + 1] += amount * u * w
  }
  for (let drop = 0; drop < drops; drop++) {
    let x = random() * (n - 2), z = random() * (n - 2), dx = 0, dz = 0, speed = 1, water = 1, load = 0, steps = 0
    while (steps++ < 48) {
      const here = at(x, z)
      dx = dx * 0.3 - here.gx * 0.7; dz = dz * 0.3 - here.gz * 0.7
      const length = Math.hypot(dx, dz)
      if (length < 1e-9) break
      x += dx / length; z += dz / length
      if (x < 0 || z < 0 || x >= n - 2 || z >= n - 2) break
      const fall = at(x, z).h - here.h, room = Math.max(-fall, cellSize * 0.01) * speed * water * 2
      const change = fall > 0 || load > room
        ? (fall > 0 ? Math.min(fall, load) : (load - room) * 0.3)
        : -Math.min((room - load) * 0.3 / perCell, -fall)
      spread(here, change)
      load -= change
      speed = Math.sqrt(Math.max(0, speed * speed - fall / cellSize))
      water *= 0.97
    }
    work.count(steps)
    if (drop % 256 === 0) { work.report(0.04 * drop / drops); await work.breathe() }
  }
  return field
}

async function terrain(shape, plan, seed, work) {
  const n = plan.field, heights = new Float32Array(n * n), base = new Float64Array(n * n)
  const coord = i => -TERRAIN_SPAN / 2 + i * TERRAIN_SPAN / (n - 1)
  for (let j = 0; j < n; j++) {
    for (let i = 0; i < n; i++) base[j * n + i] = shape.base(coord(i), coord(j))
    work.count(n)
    await work.breathe()
  }
  const eroded = await erode(base, n, plan.drops, seed >>> 0, work)
  // Droplets cut one-cell slots; widen them in metres (not cells) so every detail shows the same gullies.
  const delta = eroded.map((v, p) => v - base[p]), spare = new Float64Array(n * n)
  for (let pass = Math.round(((n - 1) / 64) ** 2 * 2); pass > 0; pass--) {
    spare.set(delta)
    for (let j = 1; j < n - 1; j++) for (let i = 1; i < n - 1; i++) {
      const p = j * n + i
      delta[p] = (spare[p] * 4 + spare[p - 1] + spare[p + 1] + spare[p - n] + spare[p + n]) / 8
    }
    await work.breathe()
  }
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const p = j * n + i, keep = shape.rim(Math.hypot(coord(i), coord(j)) / (TERRAIN_SPAN / 2))
    heights[p] = base[p] + delta[p] * keep * 0.7 + 0 // + 0 turns -0 into 0
  }
  const ground = (x, z) => {
    const fx = Math.max(0, Math.min(n - 1.001, (x + TERRAIN_SPAN / 2) / TERRAIN_SPAN * (n - 1)))
    const fz = Math.max(0, Math.min(n - 1.001, (z + TERRAIN_SPAN / 2) / TERRAIN_SPAN * (n - 1)))
    const i = Math.floor(fx), j = Math.floor(fz), u = fx - i, w = fz - j, p = j * n + i
    return (heights[p] * (1 - u) + heights[p + 1] * u) * (1 - w) + (heights[p + n] * (1 - u) + heights[p + n + 1] * u) * w
  }
  return { n, heights, ground }
}

/**
 * -> {positions, normals, colors (rgba sRGB, a = glow), indices, heights?, n?, size, tris, samples, ms}.
 * Objects stand on y = 0, centred on x,z. Terrain heights are row-major [z][x] over size[0] x size[2].
 */
export async function bake({ id, seed = 1, detail = 'draft' }, hooks = {}) {
  if (!Object.hasOwn(DETAIL, detail)) throw new Error(`unknown detail: ${detail}`)
  const plan = DETAIL[detail], work = crew(hooks), started = work.now()
  let shape = build(id, seed), land = null
  if (hooks.cancelled?.()) throw new BakeCancelled()
  if (shape.terrain) {
    land = await terrain(shape, plan, seed, work)
    shape = shape.dress(land.ground)
  }
  work.counting(shape.evals)
  const from = GRID_SHARE[detail]
  const { grid, tris } = await mesh(shape, plan.cap, !land, work)
  work.report(from * 0.7)
  const surface = await extract(shape, grid, tris, work)
  work.report(from)
  const colors = await occlude(shape, surface, grid.h, land ? land.ground : () => 0, plan, work, from)

  const { positions } = surface, low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity]
  for (let p = 0; p < positions.length; p++) { const a = p % 3; if (positions[p] < low[a]) low[a] = positions[p]; if (positions[p] > high[a]) high[a] = positions[p] }
  let size
  if (land) {
    let bottom = low[1], top = high[1]
    for (const v of land.heights) { if (v < bottom) bottom = v; if (v > top) top = v }
    size = [TERRAIN_SPAN, top - bottom, TERRAIN_SPAN]
  } else {
    const shift = [(low[0] + high[0]) / 2, low[1], (low[2] + high[2]) / 2]
    for (let p = 0; p < positions.length; p++) positions[p] -= shift[p % 3]
    size = [high[0] - low[0], high[1] - low[1], high[2] - low[2]]
  }
  work.finish()
  return { ...surface, colors, ...(land ? { heights: land.heights, n: land.n } : {}), size, tris, samples: work.samples, ms: work.now() - started }
}

// Primitive evaluations each bake needs: [draft, fine, museum], seed 1. Draft and fine are measured,
// as is the museum cottage; the other museum figures are fine x 6.43, the cottage's ratio.
// Other seeds differ by a few percent and the queue corrects a running job from real progress.
const NEEDED = {
  chair: [9690000, 263620000, 1694080000],
  table: [2720000, 75200000, 483260000],
  lamp: [6420000, 193440000, 1243100000],
  bench: [3780000, 119710000, 769280000],
  statue: [3280000, 104360000, 670610000],
  arch: [3370000, 107970000, 693850000],
  cottage: [2080000, 52170000, 335240000],
  tower: [2100000, 65750000, 422520000],
  well: [2790000, 80070000, 514570000],
  bridge: [1700000, 43370000, 278720000],
  hill: [5220000, 118410000, 760930000],
  pond: [850000, 21870000, 140570000],
  meadow: [7250000, 152490000, 979910000],
}

// A sample of one shape can cost several times a sample of another, so speed and need are both
// counted in cottage samples. Measured per shape (time per evaluation / the cottage's).
export const PACE = Object.freeze({ chair: 0.22, table: 0.37, lamp: 0.24, bench: 0.25, statue: 0.27, arch: 0.37, cottage: 1, tower: 0.79, well: 0.37, bridge: 1.11, hill: 0.33, pond: 1.35, meadow: 0.33 })

export function samplesNeeded({ id, detail = 'draft' }) {
  const known = Object.hasOwn(NEEDED, id) && NEEDED[id][{ draft: 0, fine: 1, museum: 2 }[detail]]
  if (!known) throw new Error(`unknown forge item or detail: ${id} ${detail}`)
  return Math.round(known * PACE[id])
}
export const estimateSec = (spec, samplesPerSec) => samplesPerSec > 0 ? samplesNeeded(spec) / samplesPerSec : null
/** The speed a finished bake showed, in the same unit: feed it back so estimates follow this PC. */
export const speedFrom = ({ id }, { samples, ms }) => samples * PACE[id] / Math.max(1, ms) * 1000

// A real, small bake of the reference shape: the queue plans with what this PC just did.
export async function measureSpeed(hooks) {
  const spec = { id: 'cottage', seed: 1, detail: 'draft' }
  return speedFrom(spec, await bake(spec, hooks))
}
