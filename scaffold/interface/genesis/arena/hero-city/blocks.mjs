// Four kinds of house as solids in a unit box, and the same houses already broken into 12 to 20 convex pieces. Arithmetic only.
// The whole house and its pieces come from the same faces, so the swap at the moment of the blow cannot be seen.
import {rng} from '../clips.mjs'

// A face point: place, and how a wall is dressed there: [metres along, height, half width, top], all in units of the house. inner: 0 wall, 1 broken inside, 2 trim.
const face = (n, points, inner = 0) => ({n, inner, v: points})
function prism(foot, y0, y1, inner = 0) {        // foot: points round the outline, seen from above
  const out = [], k = foot.length
  foot.forEach(([ax, az], i) => {
    const [bx, bz] = foot[(i + 1) % k], l = Math.hypot(bx - ax, bz - az), n = [(az - bz) / l, 0, (bx - ax) / l], along = Math.abs(n[0]) > .7 ? 1 : 0
    const mid = along ? (az + bz) / 2 : (ax + bx) / 2, half = Math.abs(along ? bz - az : bx - ax) / 2, u = (x, z) => (along ? z : x) - mid
    out.push(face(n, [[ax, y0, az, u(ax, az), y0, half, y1], [bx, y0, bz, u(bx, bz), y0, half, y1], [bx, y1, bz, u(bx, bz), y1, half, y1], [ax, y1, az, u(ax, az), y1, half, y1]], inner))
  })
  out.push(face([0, 1, 0], foot.map(([x, z]) => [x, y1, z, x, z, 0, 0]), inner), face([0, -1, 0], foot.map(([x, z]) => [x, y0, z, x, z, 0, 0]), 1))
  return out
}
const box = (x0, x1, y0, y1, z0, z1, inner) => prism([[x0, z0], [x0, z1], [x1, z1], [x1, z0]], y0, y1, inner)
const eight = (r, c) => [[-r, -r + c], [-r, r - c], [-r + c, r], [r - c, r], [r, r - c], [r, -r + c], [r - c, -r], [-r + c, -r]]
export const HOUSES = Object.freeze([
  {name: 'slab', solids: [box(-.485, .485, 0, .955, -.485, .485), box(-.5, .5, .955, 1, -.5, .5, 2), box(-.3, .05, 1, 1.07, -.25, .2, 2), box(.18, .34, 1, 1.045, .1, .32, 2)]},
  {name: 'steps', solids: [box(-.5, .5, 0, .52, -.5, .5), box(-.39, .39, .52, .8, -.39, .39), box(-.27, .27, .8, 1, -.27, .27), box(-.02, .02, 1, 1.16, -.02, .02, 2)]},
  {name: 'deco', solids: [prism(eight(.5, .13), 0, .84), prism(eight(.42, .12), .84, .93), prism(eight(.3, .09), .93, 1), box(-.05, .05, 1, 1.09, -.05, .05, 2)]},
  {name: 'podium', solids: [box(-.5, .5, 0, .2, -.5, .5), box(-.44, .22, .2, .97, -.42, .42), box(-.46, .24, .97, 1, -.44, .44, 2), box(-.3, .0, 1, 1.05, -.2, .25, 2)]},
])

const middle = solid => { const all = solid.flatMap(f => f.v), c = [0, 1, 2].map(k => all.reduce((s, p) => s + p[k], 0) / all.length); return c }
/** Cut a convex solid in two: [front, back], either may be null. */
export function cut(solid, n, d) {
  const side = p => p[0] * n[0] + p[1] * n[1] + p[2] * n[2] - d, halves = [[], []], rim = []
  for (const f of solid) for (const [h, way] of [[0, 1], [1, -1]]) {
    const v = []
    f.v.forEach((a, i) => {
      const b = f.v[(i + 1) % f.v.length], s = side(a) * way, t = side(b) * way
      if (s >= 0) v.push(a)
      if (s > 0 && t < 0 || s < 0 && t > 0) { const k = s / (s - t), p = a.map((x, j) => x + (b[j] - x) * k); v.push(p); if (!h) rim.push(p) }
      else if (!h && s === 0) rim.push(a)
    })
    if (v.length > 2) halves[h].push(face(f.n, v, f.inner))
  }
  if (rim.length < 3 || !halves[0].length || !halves[1].length) return [halves[0].length ? solid : null, halves[1].length && !halves[0].length ? solid : null]
  // The new face: the cut points once each, in order round their middle.
  const c = [0, 1, 2].map(k => rim.reduce((s, p) => s + p[k], 0) / rim.length), a = Math.abs(n[1]) < .9 ? [n[2], 0, -n[0]] : [1, 0, 0]
  const l = Math.hypot(...a), t = a.map(x => x / l), b = [n[1] * t[2] - n[2] * t[1], n[2] * t[0] - n[0] * t[2], n[0] * t[1] - n[1] * t[0]]
  const angle = p => Math.atan2((p[0] - c[0]) * b[0] + (p[1] - c[1]) * b[1] + (p[2] - c[2]) * b[2], (p[0] - c[0]) * t[0] + (p[1] - c[1]) * t[1] + (p[2] - c[2]) * t[2])
  const round = rim.map(p => [angle(p), p]).sort((p, q) => p[0] - q[0]).filter(([x], i, all) => i === 0 || x - all[i - 1][0] > 1e-5).map(([, p]) => [p[0], p[1], p[2], 0, 0, 0, 0])
  if (round.length > 2) { halves[0].push(face(n.map(x => -x), round, 1)); halves[1].push(face([...n], round, 1)) }
  return halves
}
const LOOK = [16, 30, 16]                       // a usual house in metres, so that pieces come out chunky and not as pancakes
const extent = solid => { const all = solid.flatMap(f => f.v); return [0, 1, 2].map(k => (Math.max(...all.map(p => p[k])) - Math.min(...all.map(p => p[k]))) * LOOK[k]) }
export function fracture(solids, want, seed) {
  const r = rng(seed), out = [...solids]
  for (let tries = 0; out.length < want && tries < 200; tries++) {
    let big = 0, most = 0
    out.forEach((s, i) => { const e = extent(s), v = e[0] * e[1] * e[2]; if (v > most) { most = v; big = i } })
    const e = extent(out[big]), axis = e.indexOf(Math.max(...e)), n = [0, 1, 2].map(k => (k === axis ? 1 : 0) / LOOK[k] + (r() - .5) * .9 / LOOK[k]), l = Math.hypot(...n)
    for (let k = 0; k < 3; k++) n[k] /= l
    const c = middle(out[big]), [a, b] = cut(out[big], n, c[0] * n[0] + c[1] * n[1] + c[2] * n[2])
    if (a && b) out.splice(big, 1, a, b)
  }
  return out
}
/** Solids to plain arrays. With pieces: which piece a corner belongs to, and that piece's middle. */
export function mesh(solids) {
  const position = [], normal = [], wall = [], inner = [], piece = [], mid = [], mids = [], sizes = []
  solids.forEach((solid, k) => {
    const c = middle(solid), all = solid.flatMap(f => f.v)
    mids.push(c); sizes.push([0, 1, 2].map(a => Math.max(...all.map(p => p[a])) - Math.min(...all.map(p => p[a]))))
    for (const f of solid) for (let i = 1; i + 1 < f.v.length; i++) {
      let t = [f.v[0], f.v[i], f.v[i + 1]]
      const [p, q, s] = t, u = [0, 1, 2].map(a => q[a] - p[a]), w = [0, 1, 2].map(a => s[a] - p[a])
      const way = (u[1] * w[2] - u[2] * w[1]) * f.n[0] + (u[2] * w[0] - u[0] * w[2]) * f.n[1] + (u[0] * w[1] - u[1] * w[0]) * f.n[2]
      if (way < 0) t = [p, s, q]
      for (const v of t) { position.push(v[0], v[1], v[2]); normal.push(...f.n); wall.push(v[3], v[4], v[5], v[6]); inner.push(f.inner); piece.push(k); mid.push(...c) }
    }
  })
  return {position, normal, wall, inner, piece, mid, mids, sizes}
}
