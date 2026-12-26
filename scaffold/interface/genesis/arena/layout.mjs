// Where things stand, from a seed: the ground, the city blocks and the meadow's old stones. Arithmetic only.
import {rng} from './clips.mjs'

export const HALF = 120, CELLS = 240, EDGE = CELLS + 1
export const ZONES = Object.freeze({
  CITY_PLAZA: {name: 'City', at: [-62, 0], look: [-62, 0], yaw: .5},
  TOWNIE_MEADOW: {name: 'Townie Meadow', at: [24, 6], look: [40, -4], yaw: -.5},
})
export const YARD = Object.freeze({x: -13, z: 31})       // the building yard, between the two
export const PLOTS = Object.freeze([[2, 40], [14, 47], [27, 43], [-6, 52], [40, 38], [6, 58], [22, 58], [-20, 44], [36, 54], [-18, 60]])
export const POND = Object.freeze({x: 62, z: 34, r: 13})
// Kinds of block: the shader dresses them.
export const WALL = 0, WINDOW = 1, TRIM = 2, STONE = 3, WOOD = 4, LAMP = 5, LEAF = 6, ROOF = 7

const smooth = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t) }
export function noise2(seed) {
  const h = (x, y) => { let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1274126177) | 0; n = Math.imul(n ^ n >>> 13, 1103515245); return ((n ^ n >>> 16) >>> 0) / 4294967296 }
  return (x, y) => {
    const a = Math.floor(x), b = Math.floor(y), u = x - a, v = y - b, s = u * u * (3 - 2 * u), t = v * v * (3 - 2 * v)
    const top = h(a, b) + (h(a + 1, b) - h(a, b)) * s, low = h(a, b + 1) + (h(a + 1, b + 1) - h(a, b + 1)) * s
    return top + (low - top) * t
  }
}
/** The untouched ground: flat streets, rolling meadow, a bowl of hills around it all. */
export function groundOf(seed) {
  const n = noise2(seed)
  return (x, z) => {
    const meadow = smooth(-27, -12, x), far = Math.max(x < 0 ? -x - 24 : x, Math.abs(z))
    let y = meadow * ((n(x * .035, z * .035) - .45) * 7 + (n(x * .11, z * .11) - .5) * 1.1)
    for (const [cx, cz, r] of [[YARD.x, YARD.z, 13], [40, -4, 16], [24, 6, 9]]) y *= smooth(r * .55, r * 1.6, Math.hypot(x - cx, z - cz)) * .85 + .15
    for (const [cx, cz] of PLOTS) y *= smooth(3, 9, Math.hypot(x - cx, z - cz)) * .7 + .3
    const pond = 1 - smooth(POND.r * .55, POND.r * 1.25, Math.hypot(x - POND.x, z - POND.z))
    y = y * (1 - pond) - 2.6 * pond
    return y + smooth(84, 118, far) * (9 + n(x * .05 + 9, z * .05) * 22)
  }
}

// Rich natural regular architectural building tones (warm sandstone, terracotta brick, ochre, slate blue, sage stone)
const STONES = ['#7c86a8', '#8d82a4', '#6c8a8e', '#9e8878', '#78927c'], WARM = ['#c87c5c', '#ba6856', '#d4a36e', '#c29268']
/** Every block of the city. Buildings are hollow: they come down like buildings, not like bricks in a box. */
export function cityBlocks(seed) {
  const r = rng(seed ^ 0x51), out = [], pick = l => l[Math.floor(r() * l.length)]
  const C = 1.7
  const building = (cx, cz, w, d, floors, face) => {
    const list = [], tone = pick(r() < .3 ? WARM : STONES), step = floors > 7 ? Math.floor(floors * .62) : 99
    const tallest = floors
    for (let f = 0; f < tallest; f++) {
      const inset = f >= step ? 1 : 0, belt = f === 0 || f === step - 1 || f === tallest - 1
      for (let i = inset; i < w - inset; i++) for (let k = inset; k < d - inset; k++) {
        const edge = i === inset || k === inset || i === w - 1 - inset || k === d - 1 - inset
        const lid = f === tallest - 1 || f === step - 1
        if (!edge && !lid) continue
        const corner = (i === inset || i === w - 1 - inset) && (k === inset || k === d - 1 - inset)
        const kind = lid && !edge ? ROOF : corner || belt && f !== 0 ? TRIM : f === 0 ? ((i + k) % 2 ? STONE : WINDOW) : (i + k) % 2 === 0 ? WINDOW : WALL
        list.push({x: cx + (i - (w - 1) / 2) * C, y: f * C + C / 2, z: cz + (k - (d - 1) / 2) * C, w: C, h: C, d: C, base: f === 0, key: [i, f, k], kind,
          tint: kind === TRIM ? '#8a7f86' : kind === STONE ? '#575170' : kind === ROOF ? '#3f3b56' : tone})
      }
    }
    // A tank, a mast or a lit crown up top, so the skyline is not a row of flat lids.
    const top = tallest * C, mid = [Math.floor(w / 2), Math.floor(d / 2)], mx = cx + (mid[0] - (w - 1) / 2) * C, mz = cz + (mid[1] - (d - 1) / 2) * C, crown = r()
    if (crown < .35) for (let i = 0; i < 4; i++) list.push({x: mx, y: top + .6 + i * 1.1, z: mz, w: 1.1 - i * .22, h: 1.1, d: 1.1 - i * .22, key: [mid[0], tallest + i, mid[1]], kind: i === 3 ? LAMP : TRIM, tint: '#c79a55'})
    else if (crown < .7) for (let i = 0; i < 2; i++) list.push({x: mx, y: top + .7 + i * 1.3, z: mz, w: 2.3 - i * .7, h: 1.3, d: 2.3 - i * .7, key: [mid[0], tallest + i, mid[1]], kind: WOOD, tint: '#5d4436'})
    out.push(list)
  }
  // Streets every 21 m; the middle block is the plaza.
  for (const [bx, bz] of [[-94, -46], [-73, -46], [-52, -46], [-31, -46], [-94, -23], [-31, -23], [-94, 23], [-31, 23], [-94, 46], [-73, 46], [-52, 46]]) {
    if (r() < .45) building(bx, bz, 8, 8, 7 + Math.floor(r() * 9))
    else { building(bx - 4, bz, 4, 8, 6 + Math.floor(r() * 6)); building(bx + 4, bz, 4, 7, 7 + Math.floor(r() * 7)) }
  }
  for (const [bx, bz, w, d] of [[-73, -26, 9, 4], [-52, -26, 8, 4], [-73, 26, 9, 4], [-52, 26, 8, 4]]) building(bx, bz, w, d, 3 + Math.floor(r() * 3))
  // Street lamps around the plaza.
  for (let i = 0; i < 12; i++) {
    const a = i / 12 * Math.PI * 2, x = -62 + Math.cos(a) * 17, z = Math.sin(a) * 15
    out.push([0, 1, 2, 3].map(j => ({x, y: j * .95 + .5, z, w: j === 3 ? .62 : .2, h: j === 3 ? .7 : .95, d: j === 3 ? .62 : .2, base: j === 0, key: [0, j, 0], kind: j === 3 ? LAMP : TRIM, tint: j === 3 ? '#ffcf8a' : '#4c4560'})))
  }
  // The plaza's obelisk on its steps.
  const steps = []
  for (let i = 0; i < 3; i++) steps.push({x: -62, y: i * .45 + .225, z: 0, w: 6 - i * 1.5, h: .45, d: 6 - i * 1.5, base: i === 0, key: [0, i, 0], kind: STONE, tint: '#7d7391'})
  for (let i = 0; i < 6; i++) steps.push({x: -62, y: 1.35 + i * 1.25 + .62, z: 0, w: 1.5 - i * .16, h: 1.25, d: 1.5 - i * .16, key: [0, 3 + i, 0], kind: i === 5 ? TRIM : STONE, tint: i === 5 ? '#d8ab5e' : '#8d82a3'})
  out.push(steps)
  return out
}

export function meadowBlocks(seed, ground) {
  const r = rng(seed ^ 0xa3), out = []
  // The watchtower: rings of cut stone, a timber floor and battlements.
  const ring = (cx, cz, rad, n, rows, h, tone, extra) => {
    const y0 = ground(cx, cz) - .3, list = []
    for (let j = 0; j < rows; j++) for (let i = 0; i < n; i++) {
      const last = j === rows - 1
      if (last && extra !== 'mill' && i % 2) continue
      const a = i / n * Math.PI * 2, shrink = extra === 'mill' ? 1 - j / rows * .38 : 1, wide = last && extra !== 'mill' ? 1.12 : 1
      const door = j < 2 && i === 0
      list.push({x: cx + Math.cos(a) * rad * shrink * wide, y: y0 + j * h + h / 2, z: cz + Math.sin(a) * rad * shrink * wide, w: .95, h, d: 2 * Math.PI * rad * shrink / n * 1.04, yaw: -a, base: j === 0, key: [i, j, 0],
        kind: door ? WOOD : j > 2 && (i + j * 3) % 7 === 0 ? WINDOW : STONE, tint: door ? '#6a4630' : tone[(i * 7 + j * 3) % tone.length], ring: n})
    }
    // Close the circle: the last stone holds the first.
    out.push(list)
    return y0 + rows * h
  }
  const tower = ring(66, -26, 3.6, 16, 9, 1.25, ['#aaa0b8', '#9a92ae', '#b8acbc', '#8f88a6'])
  const mill = ring(26, -42, 3.7, 16, 7, 1.35, ['#b6a490', '#a89681', '#c0ae98', '#9d8d7c'], 'mill')
  // Standing stones, each on its own.
  for (let i = 0; i < 9; i++) {
    const a = i / 9 * Math.PI * 2 + .2, x = 40 + Math.cos(a) * 11.5, z = -4 + Math.sin(a) * 11.5, h = 3 + r() * 1.7
    out.push([0, 1].map(j => ({x, y: ground(x, z) - .4 + h * (j * .5 + .25), z, w: 1.5 - j * .25, h: h / 2, d: .85, yaw: -a + (r() - .5) * .3, base: j === 0, key: [0, j, 0], kind: STONE, tint: ['#918ca8', '#9f97b4', '#86819e'][i % 3]})))
  }
  // Trees: a trunk in lengths, and crowns that hang on it.
  for (let i = 0; i < 74; i++) {
    const far = i > 30, x = far ? -10 + r() * 118 : -4 + r() * 88, z = far ? (r() < .5 ? -1 : 1) * (62 + r() * 38) : -60 + r() * 118
    if (Math.hypot(x - 40, z + 4) < 19 || Math.hypot(x - 24, z - 6) < 12 || Math.hypot(x - YARD.x, z - YARD.z) < 15 || PLOTS.some(([a, b]) => Math.hypot(x - a, z - b) < 8) ||
      Math.hypot(x - POND.x, z - POND.z) < POND.r * 1.3 || Math.hypot(x - 66, z + 26) < 8 || Math.hypot(x - 26, z + 42) < 9) continue
    const s = .8 + r() * .75, y0 = ground(x, z) - .25, list = [], tone = r() < .22 ? ['#a4568f', '#8b4a92', '#c26b8d'] : ['#5fa873', '#76bd72', '#4a9070']
    for (let j = 0; j < 3; j++) list.push({x, y: y0 + (j + .5) * 1.15 * s, z, w: (.5 - j * .09) * s, h: 1.2 * s, d: (.5 - j * .09) * s, yaw: r() * 3, base: j === 0, key: [0, j, 0], kind: WOOD, tint: '#7b5c50'})
    ;[[0, 3, 0, 0, 4.4, 0, 2.7], [1, 2, 0, 1.05, 3.4, .35, 2.1], [-1, 2, 0, -.95, 3.6, -.45, 2.2], [0, 2, 1, .2, 3.3, 1.05, 1.9], [0, 2, -1, -.2, 3.5, -1.1, 1.95]].forEach(([a, b, c, dx, dy, dz, d], n) =>
      list.push({x: x + dx * s, y: y0 + dy * s, z: z + dz * s, w: d * s, h: d * s * .82, d: d * s, yaw: r() * 6, key: [a, b, c], kind: LEAF, tint: tone[n % 3]}))
    out.push(list)
  }
  return {blocks: out, tower, mill}
}
