// The endless town: a seeded square maze of streets on a ring that closes on itself in both directions. Arithmetic only, tested in Node.
// A braided maze has no dead ends, so a car never has to stop. Every cell is one of four road tiles: straight, corner, T, crossing.
import {rng} from '../clips.mjs'

export const N = 10, CELL = 60, WORLD = N * CELL
export const ROAD = 8, WALK = 4.5, EDGE = ROAD + WALK, LANE = 3.4, KERB = .16     // half road, pavement, building line, lane centre
export const DIRS = Object.freeze([[0, -1], [1, 0], [0, 1], [-1, 0]])             // north, east, south, west in x, z
export const mod = (a, n) => (a % n + n) % n
/** The short way round: any difference of two places, between minus half a world and half a world. */
export const wrapDelta = d => d - WORLD * Math.round(d / WORLD)
export const cellAt = v => Math.round(v / CELL)

export function createMaze(seed) {
  const r = rng(seed), open = new Uint8Array(N * N), at = (i, j) => mod(j, N) * N + mod(i, N)
  const join = (i, j, d) => { open[at(i, j)] |= 1 << d; open[at(i + DIRS[d][0], j + DIRS[d][1])] |= 1 << (d + 2) % 4 }
  const has = (i, j, d) => (open[at(i, j)] >> d & 1) === 1
  const degree = (i, j) => [0, 1, 2, 3].filter(d => has(i, j, d)).length
  const shuffled = list => { for (let a = list.length - 1; a > 0; a--) { const b = Math.floor(r() * (a + 1)); [list[a], list[b]] = [list[b], list[a]] } return list }
  // A walk that visits every crossing once, so all streets hang together.
  const seen = new Set([0]), stack = [[0, 0]]
  while (stack.length) {
    const [i, j] = stack.at(-1), d = shuffled([0, 1, 2, 3]).find(d => !seen.has(at(i + DIRS[d][0], j + DIRS[d][1])))
    if (d === undefined) { stack.pop(); continue }
    join(i, j, d)
    seen.add(at(i + DIRS[d][0], j + DIRS[d][1])); stack.push([mod(i + DIRS[d][0], N), mod(j + DIRS[d][1], N)])
  }
  // Braiding: every dead end breaks through, if it can into another dead end.
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
    if (degree(i, j) > 1) continue
    const shut = shuffled([0, 1, 2, 3].filter(d => !has(i, j, d)))
    join(i, j, shut.find(d => degree(i + DIRS[d][0], j + DIRS[d][1]) === 1) ?? shut[0])
  }
  for (let n = 0; n < N * N * .1; n++) join(Math.floor(r() * N), Math.floor(r() * N), Math.floor(r() * 4))
  return {
    seed, open, has, degree, exits: (i, j) => [0, 1, 2, 3].filter(d => has(i, j, d)),
    /** Is this spot asphalt? Anywhere in the endless plane. */
    road(x, z) {
      const i = cellAt(x), j = cellAt(z), u = x - i * CELL, v = z - j * CELL, a = Math.abs(u), b = Math.abs(v)
      if (a <= ROAD && b <= ROAD) return true
      if (a <= ROAD) return has(i, j, v < 0 ? 0 : 2)
      if (b <= ROAD) return has(i, j, u > 0 ? 1 : 3)
      return false
    },
  }
}
const right = ([x, z]) => [-z, x]
/** The lane through one crossing: comes in heading `from`, leaves heading `to`. World points about two metres apart, right-hand traffic. */
export function lane(i, j, from, to) {
  const d = DIRS[from], e = DIRS[to], r = right(d), s = right(e), half = CELL / 2, cx = i * CELL, cz = j * CELL, pts = []
  const line = (a, b) => { const n = Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / 2)); for (let k = 0; k < n; k++) pts.push([cx + a[0] + (b[0] - a[0]) * k / n, cz + a[1] + (b[1] - a[1]) * k / n]) }
  const enter = [-d[0] * half + r[0] * LANE, -d[1] * half + r[1] * LANE], leave = [e[0] * half + s[0] * LANE, e[1] * half + s[1] * LANE]
  if (from === to) { line(enter, leave); return pts }
  const c = [(r[0] + s[0]) * LANE, (r[1] + s[1]) * LANE], bend = (to - from + 4) % 4 === 1 ? 6 : 9
  const a = [c[0] - d[0] * bend, c[1] - d[1] * bend], b = [c[0] + e[0] * bend, c[1] + e[1] * bend], n = bend > 6 ? 8 : 5
  line(enter, a)
  for (let k = 0; k < n; k++) { const t = k / n, u = 1 - t; pts.push([cx + u * u * a[0] + 2 * u * t * c[0] + t * t * b[0], cz + u * u * a[1] + 2 * u * t * c[1] + t * t * b[1]]) }
  line(b, leave)
  return pts
}
/** Where the next trouble is: one or two blocks on along real streets, the way somebody is heading. */
export function crimeSpot(maze, x, z, yaw, blocks, random) {
  let i = cellAt(x), j = cellAt(z)
  const fx = -Math.sin(yaw), fz = -Math.cos(yaw), ahead = d => DIRS[d][0] * fx + DIRS[d][1] * fz + random() * .2
  let d = maze.exits(i, j).reduce((a, b) => ahead(b) > ahead(a) ? b : a)
  for (let n = 0; n < blocks; n++) {
    i += DIRS[d][0]; j += DIRS[d][1]
    if (n + 1 < blocks) { const from = (d + 2) % 4, ways = maze.exits(i, j).filter(w => w !== from); d = ways[Math.floor(random() * ways.length)] }
  }
  const [dx, dz] = DIRS[d]                        // on the right-hand side of the street, short of the crossing, so a car can pass
  return {x: i * CELL - dx * 17 - dz * 6.6, z: j * CELL - dz * 17 + dx * 6.6, yaw: Math.atan2(-dx, -dz)}
}
