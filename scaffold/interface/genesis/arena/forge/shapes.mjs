// Signed distance shapes for the forge. A shape is an ordered list of parts, each a small primitive with
// its own material; relief (shingles, stone courses, robe folds) lives inside the primitive so the
// detail is real geometry without hundreds of parts. Front of every object is +z.
const { abs, max, min, sqrt, hypot, floor, sin, cos, atan2, PI } = Math

export function rng(seed) {
  let a = (seed >>> 0) || 1
  return () => {
    a = (a + 0x6D2B79F5) >>> 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const hash = (i, j, k = 0) => {
  let h = Math.imul(i | 0, 374761393) + Math.imul(j | 0, 668265263) + Math.imul(k | 0, 1274126177)
  h = Math.imul(h ^ (h >>> 13), 1103515245)
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296
}
const lerp = (a, b, t) => a + (b - a) * t
const clamp = (v, lo = 0, hi = 1) => v < lo ? lo : v > hi ? hi : v
const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a)); return t * t * (3 - 2 * t) }
export function noise(x, y, z) {
  const i = floor(x), j = floor(y), k = floor(z)
  let u = x - i, v = y - j, w = z - k
  u = u * u * (3 - 2 * u); v = v * v * (3 - 2 * v); w = w * w * (3 - 2 * w)
  const layer = o => lerp(lerp(hash(i, j, k + o), hash(i + 1, j, k + o), u), lerp(hash(i, j + 1, k + o), hash(i + 1, j + 1, k + o), u), v)
  return lerp(layer(0), layer(1), w)
}

// ---- materials: (local x,y,z, world x,y,z) -> [r,g,b,glow] in sRGB bytes ----
const shade = (rgb, k, glow = 0) => [rgb[0] * k, rgb[1] * k, rgb[2] * k, glow]
const mix = (a, b, t, glow = 0) => [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t), glow]
const speckle = (x, y, z) => 0.9 + 0.2 * noise(x * 9, y * 9, z * 9)

// One cell of a running-bond course: distance to the nearest joint, and a stable per-block number.
function bond(u, v, bw, bh) {
  const row = floor(v / bh), shifted = u / bw + (row & 1) * 0.5 + hash(row, 7) * 0.2
  const column = floor(shifted), fu = shifted - column, fv = v / bh - row
  return { edge: min(min(fu, 1 - fu) * bw, min(fv, 1 - fv) * bh), tone: hash(column, row, 3) }
}
const stonePaint = (u, v, x, y, z, bw, bh, base, other) => {
  const { edge, tone } = bond(u, v, bw, bh)
  const stone = mix(base, other, tone)
  return edge < 0.028 ? mix([96, 80, 70], stone, edge / 0.05) : shade(stone, speckle(x, y, z))
}

export const MAT = {
  stone: (l, m, n, x, y, z) => mix([196, 170, 138], [160, 140, 122], noise(x * 2.3, y * 2.3, z * 2.3) * 1.3 - 0.15),
  darkstone: (l, m, n, x, y, z) => shade([128, 112, 104], speckle(x, y, z)),
  walnut: (lx, ly, lz) => {
    // x is along the grain; assemble() turns each timber so its longest side lands there.
    const rings = sin((hypot(ly, lz + lx * 0.05) + noise(lx * 3, ly * 3, lz * 3) * 0.14) * 42)
    return mix([92, 54, 34], [146, 92, 54], clamp(0.5 + rings * 0.42 + noise(lx * 9, ly * 9, lz * 9) * 0.24 - 0.12))
  },
  darkwood: (lx, ly, lz) => shade([74, 46, 34], 0.85 + 0.3 * noise(lx * 4, ly * 18, lz * 18)),
  brass: (l, m, n, x, y, z) => mix([214, 164, 76], [150, 120, 70], smooth(0.45, 0.8, noise(x * 7, y * 7, z * 7)), 12),
  slate: (l, m, n, x, y, z) => shade([112, 92, 146], speckle(x, y, z)),
  violet: (l, m, n, x, y, z) => shade([138, 96, 168], speckle(x, y, z)),
  teal: (l, m, n, x, y, z) => mix([44, 158, 156], [88, 196, 186], noise(x * 5, y * 5, z * 5), 70),
  tealwood: (lx, ly, lz) => shade([52, 122, 122], 0.85 + 0.3 * noise(lx * 20, ly * 3, lz * 20)),
  water: (l, m, n, x, y, z) => mix([30, 108, 124], [72, 164, 168], smooth(0.35, 0.75, noise(x * 1.4, 0, z * 1.4)), 36),
  amber: (l, m, n, x, y, z) => mix([255, 184, 84], [255, 222, 148], noise(x * 6, y * 6, z * 6), 230),
  rune: () => [126, 240, 226, 220],
  plaster: (l, m, n, x, y, z) => shade([226, 204, 168], 0.92 + 0.14 * noise(x * 3.5, y * 3.5, z * 3.5)),
  moss: (l, m, n, x, y, z) => mix([78, 112, 54], [128, 146, 62], noise(x * 8, y * 8, z * 8)),
  leaf: (l, m, n, x, y, z) => mix([54, 108, 62], [112, 156, 70], noise(x * 6, y * 6, z * 6)),
  rose: (l, m, n, x, y, z) => mix([206, 82, 110], [240, 146, 130], noise(x * 11, y * 11, z * 11), 18),
  gold: (l, m, n, x, y, z) => mix([238, 176, 56], [252, 214, 110], noise(x * 11, y * 11, z * 11), 24),
  cream: (l, m, n, x, y, z) => shade([240, 226, 196], speckle(x, y, z)),
  rope: (lx, ly, lz) => shade([172, 140, 90], 0.8 + 0.35 * hash(floor(ly * 30), 1)),
}

// ---- primitives: { h: local half extents, f: (x,y,z) -> distance, mat? } ----
function sdBox(x, y, z, hx, hy, hz, r) {
  const qx = abs(x) - hx + r, qy = abs(y) - hy + r, qz = abs(z) - hz + r
  return hypot(max(qx, 0), max(qy, 0), max(qz, 0)) + min(max(qx, qy, qz), 0) - r
}
const box = (hx, hy, hz, r = 0.02) => ({ h: [hx, hy, hz], f: (x, y, z) => sdBox(x, y, z, hx, hy, hz, r) })
const ball = r => ({ h: [r, r, r], f: (x, y, z) => hypot(x, y, z) - r })
const egg = (rx, ry, rz) => ({
  h: [rx, ry, rz],
  f: (x, y, z) => { const a = hypot(x / rx, y / ry, z / rz), b = hypot(x / (rx * rx), y / (ry * ry), z / (rz * rz)); return b ? a * (a - 1) / b : -min(rx, ry, rz) },
})
// Upright frustum (r1 at the bottom, r2 at the top) with softened rims.
function frustum(r1, r2, hh, soft = 0.02) {
  const slope = (r2 - r1) / (2 * hh), norm = 1 / sqrt(1 + slope * slope)
  return { h: [max(r1, r2), hh, max(r1, r2)], f: (x, y, z) => {
    const side = (hypot(x, z) - (r1 + slope * (y + hh)) + soft) * norm, cap = abs(y) - hh + soft
    return hypot(max(side, 0), max(cap, 0)) + min(max(side, cap), 0) - soft
  } }
}
const cyl = (r, hh, soft) => frustum(r, r, hh, soft)
const ring = (big, small) => ({ h: [big + small, small, big + small], f: (x, y, z) => hypot(hypot(x, z) - big, y) - small })
// Triangular gable: base half width hx, height hy rising from y=-hy/2, thickness hz.
const gable = (hx, hy, hz) => {
  const k = 1 / hypot(hx, hy)
  return { h: [hx, hy / 2, hz], f: (x, y, z) => max(abs(z) - hz, -(y + hy / 2), (abs(x) * hy + (y + hy / 2) * hx - hx * hy) * k) }
}
const masonry = (hx, hy, hz, bw = 0.5, bh = 0.24, amp = 0.045) => ({
  h: [hx + amp, hy + amp, hz + amp],
  f: (x, y, z) => {
    const d = sdBox(x, y, z, hx, hy, hz, 0.03)
    if (d > amp * 3 || d < -amp * 3) return d
    const { edge, tone } = bond(abs(x) - hx > abs(z) - hz ? z : x, y, bw, bh)
    return d - amp * (smooth(0, 0.07, edge) * (0.6 + 0.6 * tone) - 0.35)
  },
  mat: (x, y, z, wx, wy, wz) => stonePaint(abs(x) - hx > abs(z) - hz ? z : x, y, wx, wy, wz, bw, bh, [198, 168, 132], [150, 130, 116]),
})
const roundMasonry = (r1, r2, hh, bw = 0.55, bh = 0.3, amp = 0.05) => {
  const core = frustum(r1, r2, hh, 0.04)
  return {
    h: [core.h[0] + amp, hh + amp, core.h[2] + amp],
    f: (x, y, z) => {
      const d = core.f(x, y, z)
      if (d > amp * 3 || d < -amp * 3) return d
      const { edge, tone } = bond(atan2(z, x) * r1, y, bw, bh)
      return d - amp * (smooth(0, 0.08, edge) * (0.6 + 0.6 * tone) - 0.35)
    },
    mat: (x, y, z, wx, wy, wz) => stonePaint(atan2(z, x) * r1, y, wx, wy, wz, bw, bh, [200, 170, 134], [146, 126, 116]),
  }
}
// Shingle courses on a surface: s grows down the slope, u runs along the eave.
const shingle = (s, u) => {
  const row = floor(s / 0.3), col = floor(u / 0.26 + (row & 1) * 0.5)
  const fs = s / 0.3 - row, fu = u / 0.26 + (row & 1) * 0.5 - col
  const gap = smooth(0, 0.14, min(fu, 1 - fu))
  return { lift: fs * gap, tone: hash(col, row, 11), fs, gap }
}
const slatePaint = ({ tone, fs, gap }, x, y, z) => {
  const base = tone > 0.86 ? [74, 138, 148] : mix([96, 76, 132], [142, 112, 170], tone)
  return shade(base, (0.66 + 0.45 * fs) * (0.75 + 0.25 * gap) * speckle(x, y, z))
}
// A sloped roof slab; side is +1 or -1 so the courses always run toward the eave.
const roof = (hx, hz, side, thick = 0.07, amp = 0.07) => ({
  h: [hx, thick + amp, hz],
  f: (x, y, z) => {
    const d = sdBox(x, y, z, hx, thick, hz, 0.02)
    return y < 0 || d > amp * 2 ? d : d - amp * shingle(side * z + hz, x).lift
  },
  mat: (x, y, z, wx, wy, wz) => y < -thick * 0.5 ? MAT.darkwood(y, x, z) : slatePaint(shingle(side * z + hz, x), wx, wy, wz),
})
const spire = (r, hh, amp = 0.07) => {
  const core = frustum(r, 0.04, hh, 0.02)
  return {
    h: [r + amp, hh + amp, r + amp],
    f: (x, y, z) => {
      const d = core.f(x, y, z)
      return d > amp * 2 || d < -amp * 2 ? d : d - amp * (shingle((hh - y) * 1.15, atan2(z, x) * r * 0.75).lift - 0.3)
    },
    mat: (x, y, z, wx, wy, wz) => slatePaint(shingle((hh - y) * 1.15, atan2(z, x) * r * 0.75), wx, wy, wz),
  }
}
// Cloth: a frustum whose radius ripples around the axis, deeper toward the hem.
const robe = (r1, r2, hh, folds, phase) => {
  const core = frustum(r1, r2, hh, 0.08), amp = r1 * 0.13
  return {
    h: [r1 + amp, hh, r1 + amp],
    f: (x, y, z) => {
      const d = core.f(x, y, z)
      if (d > amp * 2 || d < -amp * 3) return d
      const a = atan2(z, x), hem = clamp(0.75 - y / (2 * hh))
      return d - amp * hem * (sin(a * folds + phase + y * 1.7) * 0.7 + sin(a * (folds * 2 + 1) - y * 3) * 0.3)
    },
  }
}

// ---- assembly ----
function assemble() {
  const parts = []
  function add(prim, at, mat, { k = 0.012, rx = 0, ry = 0, rz = 0, sub = false } = {}) {
    let R = null, [ex, ey, ez] = prim.h
    if (rx || ry || rz) {
      const a = cos(rx), b = sin(rx), c = cos(ry), d = sin(ry), e = cos(rz), f = sin(rz)
      R = [e * c, e * d * b - f * a, e * d * a + f * b, f * c, f * d * b + e * a, f * d * a - e * b, -d, c * b, c * a]
      const [hx, hy, hz] = prim.h
      ex = abs(R[0]) * hx + abs(R[1]) * hy + abs(R[2]) * hz
      ey = abs(R[3]) * hx + abs(R[4]) * hy + abs(R[5]) * hz
      ez = abs(R[6]) * hx + abs(R[7]) * hy + abs(R[8]) * hz
    }
    let paint = prim.mat || MAT[mat]
    if (paint === MAT.walnut) {
      const [hx, hy, hz] = prim.h
      if (hy > hx && hy >= hz) paint = (x, y, z) => MAT.walnut(y, x, z)
      else if (hz > hx && hz > hy) paint = (x, y, z) => MAT.walnut(z, y, x)
    }
    parts.push({ f: prim.f, cx: at[0], cy: at[1], cz: at[2], ex, ey, ez, R, k, sub, mat: paint })
  }
  const cut = (prim, at, mat, options = {}) => add(prim, at, mat, { ...options, sub: true })
  // A tapering limb between two points.
  function rod(a, b, r1, r2, mat, k = 0.012) {
    const vx = b[0] - a[0], vy = b[1] - a[1], vz = b[2] - a[2], len2 = vx * vx + vy * vy + vz * vz || 1e-9
    const c = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2], wide = max(r1, r2)
    add({ h: [abs(vx) / 2 + wide, abs(vy) / 2 + wide, abs(vz) / 2 + wide], f: (x, y, z) => {
      const px = x + vx / 2, py = y + vy / 2, pz = z + vz / 2, t = clamp((px * vx + py * vy + pz * vz) / len2)
      return hypot(px - vx * t, py - vy * t, pz - vz * t) - (r1 + (r2 - r1) * t)
    } }, c, mat, { k })
  }
  const path = (points, r1, r2, mat, k) => {
    for (let i = 1; i < points.length; i++) {
      const at = t => r1 + (r2 - r1) * t / (points.length - 1)
      rod(points[i - 1], points[i], at(i - 1), at(i), mat, k)
    }
  }
  // Turned wood: stations up the axis given as [height, radius].
  const turned = (x, z, stations, mat, k = 0.02) => {
    for (let i = 1; i < stations.length; i++) rod([x, stations[i - 1][0], z], [x, stations[i][0], z], stations[i - 1][1], stations[i][1], mat, k)
  }
  return { parts, add, cut, rod, path, turned }
}

// ---- the things ----
const BUILDERS = {
  chair({ add, cut, rod, path, turned }, r) {
    const tilt = 0.08 + r() * 0.05, seatY = 0.55
    for (const [x, z] of [[-0.29, 0.27], [0.29, 0.27], [-0.27, -0.27], [0.27, -0.27]])
      turned(x, z, [[0.05, 0.04], [0.12, 0.062], [0.17, 0.035], [0.3 + r() * 0.04, 0.06], [0.44, 0.042], [0.54, 0.06]], 'walnut')
    for (const s of [-1, 1]) { rod([s * 0.28, 0.21, -0.27], [s * 0.29, 0.21, 0.27], 0.028, 0.028, 'walnut'); add(ball(0.05), [s * 0.29, 0.05, 0.27], 'brass') }
    rod([-0.28, 0.21, 0], [0.28, 0.21, 0], 0.028, 0.028, 'walnut')
    add(box(0.37, 0.05, 0.35, 0.035), [0, seatY, 0], 'walnut')
    add(egg(0.3, 0.085, 0.28), [0, seatY + 0.05, 0.02], 'teal', { k: 0.02 })
    for (let i = 0; i < 7; i++) add(ball(0.022), [-0.3 + i * 0.1, seatY, 0.35], 'brass')
    for (const s of [-1, 1]) {
      path([[s * 0.3, seatY, -0.29], [s * 0.31, 1.0, -0.33 - tilt], [s * 0.33, 1.38, -0.3 - tilt * 1.7]], 0.055, 0.042, 'walnut')
      add(ball(0.065), [s * 0.33, 1.46, -0.3 - tilt * 1.7], 'brass')
      path([[s * 0.32, 0.86, -0.32 - tilt], [s * 0.4, 0.84, -0.06], [s * 0.39, 0.8, 0.22], [s * 0.33, seatY, 0.27]], 0.042, 0.038, 'walnut')
      add(ball(0.055), [s * 0.39, 0.81, 0.23], 'walnut', { k: 0.03 })
    }
    path([[-0.32, 1.34, -0.3 - tilt * 1.6], [-0.14, 1.45, -0.3 - tilt * 1.7], [0, 1.49, -0.3 - tilt * 1.7], [0.14, 1.45, -0.3 - tilt * 1.7], [0.32, 1.34, -0.3 - tilt * 1.6]], 0.05, 0.05, 'walnut', 0.03)
    add(box(0.15, 0.36, 0.028, 0.02), [0, 0.99, -0.29 - tilt], 'walnut', { rx: -tilt })
    cut(egg(0.07, 0.15, 0.2), [0, 0.88, -0.29 - tilt * 0.9], 'darkwood')
    add(ring(0.085, 0.022), [0, 1.18, -0.27 - tilt * 1.25], 'brass', { rx: PI / 2 - tilt })
    add(ball(0.052), [0, 1.18, -0.28 - tilt * 1.25], 'teal')
  },

  table({ add, cut, rod, path, turned }, r) {
    const y = 0.82
    add({ h: [1, 0.065, 0.58], f: (x, py, z) => {
      const d = sdBox(x, py, z, 1, 0.065, 0.58, 0.04)
      return py > 0 && d > -0.03 ? d + 0.014 * (1 - smooth(0, 0.03, abs(((z + 0.58) / 0.29 % 1 + 1) % 1 - 0.5) * -0.29 + 0.145)) : d
    }, mat: (x, py, z) => { const plank = floor((z + 0.58) / 0.29); return shade(MAT.walnut(x + plank, py, z), 0.85 + 0.3 * hash(plank, 5)) } }, [0, y, 0])
    add(box(0.86, 0.06, 0.46), [0, y - 0.11, 0], 'darkwood')
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
      add(box(0.09, 0.075, 0.09, 0.02), [sx * 0.95, y, sz * 0.53], 'brass')
      turned(sx * 0.82, sz * 0.42, [[0.04, 0.06], [0.1, 0.09], [0.17, 0.045], [0.34, 0.1], [0.5, 0.05], [0.58, 0.075], [0.72, 0.065]], 'walnut')
      add(box(0.085, 0.07, 0.085), [sx * 0.82, 0.69, sz * 0.42], 'walnut')
    }
    for (const s of [-1, 1]) rod([s * 0.82, 0.2, -0.42], [s * 0.82, 0.2, 0.42], 0.04, 0.04, 'walnut')
    rod([-0.82, 0.2, 0], [0.82, 0.2, 0], 0.045, 0.045, 'walnut')
    add(ball(0.09), [0, 0.2, 0], 'brass')
    const top = y + 0.06, ox = 0.45 + r() * 0.15
    add(frustum(0.14, 0.08, 0.04), [ox, top + 0.04, -0.12], 'brass')
    add(ring(0.085, 0.022), [ox, top + 0.09, -0.12], 'brass')
    add(ball(0.14), [ox, top + 0.21, -0.12], 'teal')
    let h = top
    for (const [mat, wide] of [['violet', 0.24], ['tealwood', 0.21], ['rose', 0.18]]) {
      const turn = (r() - 0.5) * 0.7
      add(box(wide, 0.038, wide * 0.72, 0.012), [-0.5, h + 0.038, -0.1], mat, { ry: turn, k: 0.002 })
      add(box(wide - 0.015, 0.022, wide * 0.72 - 0.005, 0.006), [-0.49, h + 0.038, -0.08], 'cream', { ry: turn, k: 0.002 })
      h += 0.078
    }
    add(cyl(0.11, 0.015), [-0.02, top + 0.015, 0.22], 'brass')
    add(cyl(0.045, 0.11), [-0.02, top + 0.13, 0.22], 'cream')
    add(egg(0.036, 0.075, 0.036), [-0.02, top + 0.31, 0.22], 'amber')
    path([[0.05, top + 0.02, 0.2], [0.3, top + 0.02, 0.28], [0.52, top + 0.04, 0.2]], 0.02, 0.008, 'cream')
  },

  lamp({ add, cut, rod, path, turned }, r) {
    add(roundMasonry(0.4, 0.34, 0.14, 0.3, 0.14, 0.025), [0, 0.14, 0], 'stone')
    add(cyl(0.24, 0.07, 0.03), [0, 0.34, 0], 'darkstone')
    turned(0, 0, [[0.4, 0.14], [0.52, 0.07], [1.0, 0.055], [1.55, 0.048], [1.78, 0.09]], 'brass')
    for (const y of [0.52, 1.05, 1.6]) add(ring(0.075, 0.028), [0, y, 0], 'brass')
    const spin = r() * PI
    for (let i = 0; i < 3; i++) {
      const a = spin + i * PI * 2 / 3, at = (radius, y) => [cos(a) * radius, y, sin(a) * radius]
      path([at(0.06, 1.3), at(0.22, 1.42), at(0.29, 1.6), at(0.22, 1.72), at(0.16, 1.66), at(0.19, 1.6)], 0.032, 0.022, 'brass')
    }
    add(frustum(0.14, 0.26, 0.045), [0, 1.85, 0], 'brass')
    add(egg(0.16, 0.24, 0.16), [0, 2.12, 0], 'amber')
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) rod([sx * 0.17, 1.87, sz * 0.17], [sx * 0.23, 2.36, sz * 0.23], 0.028, 0.028, 'brass')
    for (const s of [-1, 1]) {
      rod([-0.23, 2.36, s * 0.23], [0.23, 2.36, s * 0.23], 0.03, 0.03, 'brass'); rod([s * 0.23, 2.36, -0.23], [s * 0.23, 2.36, 0.23], 0.03, 0.03, 'brass')
      add(ball(0.035), [s * 0.205, 2.12, 0], 'teal'); add(ball(0.035), [0, 2.12, s * 0.205], 'teal')
      rod([0, 1.9, s * 0.2], [0, 2.36, s * 0.23], 0.018, 0.018, 'brass'); rod([s * 0.2, 1.9, 0], [s * 0.23, 2.36, 0], 0.018, 0.018, 'brass')
    }
    add(spire(0.42, 0.16, 0.03), [0, 2.53, 0], 'slate')
    add(ball(0.06), [0, 2.72, 0], 'brass')
    add(egg(0.028, 0.08, 0.028), [0, 2.81, 0], 'brass')
  },

  bench({ add, cut, rod, path, turned }, r) {
    for (const s of [-1, 1]) {
      const x = s * 1.02
      add(masonry(0.11, 0.28, 0.36, 0.3, 0.19, 0.025), [x, 0.28, 0], 'stone')
      add(box(0.14, 0.05, 0.4, 0.04), [x, 0.6, 0], 'stone')
      add(masonry(0.09, 0.34, 0.09, 0.24, 0.19, 0.02), [x, 0.95, -0.3], 'stone', { rx: -0.1 })
      add(ball(0.1), [x, 1.34, -0.34], 'brass')
      add(ring(0.1, 0.05), [x, 0.74, 0.28], 'stone', { rz: PI / 2 })
      add(ball(0.055), [x + s * 0.02, 0.74, 0.28], 'teal')
      path([[x, 0.86, -0.3], [x, 0.9, 0], [x, 0.84, 0.28]], 0.055, 0.06, 'walnut', 0.03)
    }
    for (const [z, drop] of [[-0.19, 0], [0.04, 0.004], [0.27, 0]]) add(box(1.08, 0.038, 0.1, 0.028), [0, 0.64 - drop, z], 'walnut', { rz: (r() - 0.5) * 0.006 })
    for (const [y, z] of [[0.86, -0.285], [1.04, -0.31], [1.22, -0.34]]) add(box(1.04, 0.07, 0.032, 0.025), [0, y, z], 'walnut', { rx: -0.12 })
    add(ring(0.14, 0.028), [0, 1.04, -0.27], 'brass', { rx: PI / 2 - 0.12 })
    add(ball(0.08), [0, 1.04, -0.29], 'teal')
    for (let i = -2; i <= 2; i++) if (i) add(ball(0.025), [i * 0.4, 1.22, -0.3], 'brass')
    rod([-1.02, 0.2, -0.1], [1.02, 0.2, -0.1], 0.045, 0.045, 'darkwood')
    add(egg(0.34, 0.09, 0.27), [(r() - 0.5) * 0.5 - 0.4, 0.71, 0.05], 'violet', { k: 0.02 })
  },

  statue({ add, cut, rod, path, turned }, r) {
    const lean = (r() - 0.5) * 0.1, phase = r() * 6
    add(masonry(0.82, 0.15, 0.82, 0.55, 0.3, 0.03), [0, 0.15, 0], 'stone')
    add(masonry(0.64, 0.13, 0.64, 0.5, 0.26, 0.025), [0, 0.43, 0], 'stone')
    add(box(0.5, 0.24, 0.5, 0.05), [0, 0.8, 0], 'stone')
    add(box(0.6, 0.065, 0.6, 0.04), [0, 1.1, 0], 'slate')
    add(box(0.3, 0.13, 0.035, 0.015), [0, 0.8, 0.5], 'brass')
    for (let i = -2; i <= 2; i++) add(box(0.025, 0.05 + 0.02 * hash(i, 3), 0.022, 0.008), [i * 0.1, 0.8, 0.54], 'rune', { k: 0.002 })
    const cloak = robe(0.58, 0.24, 0.74, 7, phase + 2)
    add({ h: cloak.h, f: cloak.f }, [0, 1.88, -0.07], 'violet')
    cut(box(0.8, 0.9, 0.4, 0), [0, 1.88, 0.36], 'violet', { k: 0.05 })
    add(robe(0.5, 0.21, 0.72, 11, phase), [0, 1.86, 0], 'stone')
    add(egg(0.3, 0.34, 0.22), [lean * 0.5, 2.46, 0], 'stone', { k: 0.1 })
    add(ring(0.245, 0.042), [lean * 0.3, 2.3, 0], 'brass')
    rod([lean * 0.3, 2.3, 0.26], [0.09, 1.55, 0.44], 0.035, 0.028, 'brass')
    for (const s of [-1, 1]) add(ball(0.15), [s * 0.27 + lean * 0.6, 2.6, -0.02], 'stone', { k: 0.12 })
    // head, hood and a face in its shadow
    add(egg(0.25, 0.29, 0.25), [lean, 2.98, -0.02], 'violet', { k: 0.07 })
    cut(egg(0.17, 0.21, 0.2), [lean, 2.95, 0.19], 'darkstone', { k: 0.03 })
    add(egg(0.12, 0.16, 0.11), [lean, 2.93, 0.08], 'stone', { k: 0.02 })
    for (const s of [-1, 1]) add(ball(0.024), [lean + s * 0.05, 2.96, 0.18], 'rune', { k: 0.004 })
    path([[lean, 3.14, -0.14], [lean, 2.86, -0.22], [lean * 0.5, 2.5, -0.16]], 0.14, 0.2, 'violet', 0.14)
    // one hand raises a light, the other holds the staff
    path([[-0.3, 2.6, 0], [-0.46, 2.3, 0.18], [-0.2, 2.42, 0.42]], 0.13, 0.085, 'stone', 0.05)
    add(egg(0.09, 0.055, 0.09), [-0.17, 2.45, 0.46], 'stone', { k: 0.03 })
    add(ball(0.13), [-0.17, 2.63, 0.46], 'amber')
    add(ring(0.17, 0.018), [-0.17, 2.63, 0.46], 'brass', { rz: 0.4, rx: 0.3 })
    path([[0.3, 2.6, 0], [0.55, 2.3, 0.08], [0.6, 2.2, 0.28]], 0.13, 0.085, 'stone', 0.05)
    add(ball(0.085), [0.61, 2.2, 0.3], 'stone', { k: 0.04 })
    rod([0.63, 1.18, 0.34], [0.6, 3.28, 0.28], 0.04, 0.034, 'walnut')
    add(ring(0.15, 0.033), [0.6, 3.45, 0.28], 'brass', { rx: PI / 2 })
    add(ball(0.078), [0.6, 3.45, 0.28], 'teal')
    for (const s of [-1, 1]) path([[0.6, 3.26, 0.28], [0.6 + s * 0.17, 3.38, 0.28], [0.6 + s * 0.14, 3.6, 0.28]], 0.03, 0.016, 'brass')
  },

  arch({ add, cut, rod, path, turned }, r) {
    const spring = 2.2, inner = 1.25, outer = 1.78
    for (const s of [-1, 1]) {
      const x = s * 1.51
      add(masonry(0.4, 0.14, 0.45, 0.45, 0.3, 0.035), [x, 0.14, 0], 'stone')
      add(masonry(0.27, 0.98, 0.32, 0.5, 0.33, 0.05), [x, 1.22, 0], 'stone')
      add(box(0.37, 0.08, 0.42, 0.04), [x, spring - 0.02, 0], 'slate')
      add(box(0.32, 0.04, 0.37, 0.02), [x, spring - 0.14, 0], 'brass')
      for (const z of [-0.33, 0.33]) add(box(0.05, 0.5, 0.03), [x, 1.3, z], 'darkstone'), add(ball(0.065), [x, 1.62, z], 'rune'), add(ring(0.11, 0.022), [x, 1.62, z], 'brass', { rx: PI / 2 })
    }
    const stones = 11
    const wedge = (x, y) => (atan2(y, x) / PI) * stones
    add({ h: [outer + 0.05, (outer + 0.05) / 2, 0.36], f: (x, py, z) => {
      const y = py + (outer + 0.05) / 2, radius = hypot(x, y)
      let d = max(radius - outer, inner - radius, abs(z) - 0.32, -y)
      if (d > 0.12 || d < -0.12) return d
      const t = wedge(x, y), joint = min(t - floor(t), 1 - (t - floor(t))) * radius * PI / stones
      return d - 0.04 * (smooth(0, 0.06, joint) * (0.6 + 0.8 * hash(floor(t), 9)) - 0.4)
    }, mat: (x, py, z, wx, wy, wz) => {
      const y = py + (outer + 0.05) / 2, t = wedge(x, y), joint = min(t - floor(t), 1 - (t - floor(t))) * hypot(x, y) * PI / stones
      const stone = mix([204, 172, 134], [148, 128, 118], hash(floor(t), 9))
      return joint < 0.03 ? shade(stone, 0.5) : shade(stone, speckle(wx, wy, wz))
    } }, [0, spring + (outer + 0.05) / 2, 0], 'stone')
    add(box(0.2, 0.36, 0.4, 0.05), [0, spring + 1.55, 0], 'slate')
    for (const z of [-0.42, 0.42]) add(ring(0.13, 0.03), [0, spring + 1.55, z], 'brass', { rx: PI / 2 }), add(ball(0.09), [0, spring + 1.55, z], 'amber')
    add(ball(0.11), [0, spring + 1.99, 0], 'brass')
    // ivy climbing one side
    const side = r() < 0.5 ? -1 : 1, vine = []
    for (let i = 0; i <= 14; i++) {
      const t = i / 14
      vine.push(t < 0.55 ? [side * (1.72 + sin(i * 2.1) * 0.08), t * 4, 0.34 + sin(i * 1.3) * 0.05]
        : [side * cos((t - 0.55) * 2.6) * 1.66, spring + sin((t - 0.55) * 2.6) * 1.66, 0.36])
    }
    path(vine, 0.055, 0.025, 'leaf')
    for (let i = 1; i < vine.length; i++) for (let j = 0; j < 4; j++) {
      const p = vine[i]
      add(egg(0.11, 0.07, 0.06), [p[0] + (r() - 0.5) * 0.3, p[1] + (r() - 0.5) * 0.24, p[2] + r() * 0.05], r() < 0.14 ? 'rose' : r() < 0.5 ? 'moss' : 'leaf', { rz: r() * 3 })
    }
  },

  cottage({ add, cut, rod, path, turned }, r) {
    const W = 2.15, D = 1.65, base = 0.5, eave = 2.6, ridge = 4.35, mirror = r() < 0.5 ? -1 : 1
    add(masonry(W + 0.14, base / 2, D + 0.14, 0.52, 0.25, 0.055), [0, base / 2, 0], 'stone')
    add(box(W, (eave - base) / 2, D, 0.03), [0, (eave + base) / 2, 0], 'plaster')
    for (const s of [-1, 1]) add(gable(D + 0.04, ridge - eave - 0.05, 0.09), [s * (W - 0.07), (eave + ridge - 0.05) / 2, 0], 'plaster', { ry: PI / 2 })
    // timber frame
    const beam = (a, b, width = 0.09) => rod(a, b, width, width, 'darkwood', 0.004)
    for (const x of [-W, W]) for (const z of [-D, D]) beam([x, base, z], [x, eave, z], 0.12)
    for (const y of [base + 0.04, eave - 0.04]) {
      for (const z of [-D, D]) beam([-W, y, z], [W, y, z], 0.1)
      for (const x of [-W, W]) beam([x, y, -D], [x, y, D], 0.1)
    }
    for (const z of [-D, D]) {
      for (const x of [-0.62, 0.62]) beam([x * mirror, base, z], [x * mirror, eave, z])
      beam([-W, base, z], [-1.6, 1.15, z], 0.075); beam([W, base, z], [1.6, 1.15, z], 0.075)
    }
    for (const s of [-1, 1]) {
      const x = s * W
      beam([x, base, -D], [x, eave, -0.55]); beam([x, base, D], [x, eave, 0.55])
      beam([x, eave, 0], [x, ridge - 0.2, 0]); beam([x, eave, -1], [x, ridge - 0.75, 0], 0.07); beam([x, eave, 1], [x, ridge - 0.75, 0], 0.07)
    }
    // roof
    const run = D + 0.5, rise = ridge - (eave - 0.14), slope = atan2(rise, run), half = hypot(run, rise) / 2
    for (const s of [-1, 1]) add(roof(W + 0.38, half, s), [0, (ridge + eave - 0.14) / 2, s * run / 2], 'slate', { rx: s * slope, k: 0.004 })
    rod([-W - 0.42, ridge + 0.05, 0], [W + 0.42, ridge + 0.05, 0], 0.11, 0.11, 'darkwood')
    for (const s of [-1, 1]) {
      add(ball(0.11), [s * (W + 0.45), ridge + 0.06, 0], 'brass')
      for (const z of [-1, 1]) rod([s * (W + 0.36), ridge + 0.02, 0], [s * (W + 0.36), eave - 0.18, z * run], 0.06, 0.06, 'darkwood', 0.004)
    }
    // chimney
    const cx = -mirror * 1.35
    add(masonry(0.3, 1.1, 0.27, 0.34, 0.2, 0.04), [cx, 3.8, -0.75], 'stone')
    add(box(0.38, 0.07, 0.35, 0.03), [cx, 4.93, -0.75], 'slate')
    for (const s of [-1, 1]) add(frustum(0.11, 0.08, 0.12), [cx + s * 0.14, 5.1, -0.75], 'rose')
    // door with an arched head, step, ring and lantern
    cut(box(0.44, 0.76, 0.2, 0.01), [0, base + 0.75, D + 0.02], 'darkwood')
    cut(cyl(0.44, 0.2, 0.01), [0, base + 1.5, D + 0.02], 'darkwood', { rx: PI / 2 })
    const planks = { h: [0.43, 0.75, 0.05], f: (x, y, z) => sdBox(x, y, z, 0.43, 0.75, 0.05, 0.01) + (abs(((x / 0.215) % 1 + 1) % 1 - 0.5) > 0.42 ? 0.018 : 0), mat: (x, y, z) => shade(MAT.walnut(y, x, z), 0.8 + 0.35 * hash(floor(x / 0.215), 2)) }
    add(planks, [0, base + 0.75, D - 0.13], 'walnut', { k: 0.002 })
    add(cyl(0.43, 0.05, 0.01), [0, base + 1.5, D - 0.13], 'walnut', { rx: PI / 2, k: 0.002 })
    add(ring(0.47, 0.065), [0, base + 1.5, D + 0.02], 'stone', { rx: PI / 2 })
    cut(box(0.44, 0.3, 0.2, 0), [0, base + 1.18, D + 0.14], 'walnut')
    for (const s of [-1, 1]) add(box(0.07, 0.74, 0.08), [s * 0.5, base + 0.75, D + 0.02], 'stone')
    for (const y of [0.85, 1.55]) add(box(0.3, 0.03, 0.02, 0.008), [-mirror * 0.1, y, D - 0.07], 'brass')
    add(ring(0.08, 0.022), [mirror * 0.22, 1.25, D - 0.05], 'brass', { rx: PI / 2 })
    add(masonry(0.66, 0.12, 0.28, 0.45, 0.24, 0.025), [0, 0.12, D + 0.4], 'stone')
    add(masonry(0.52, 0.12, 0.18, 0.4, 0.24, 0.025), [0, 0.35, D + 0.26], 'stone')
    rod([mirror * 0.66, 2.02, D], [mirror * 0.66, 2.14, D + 0.26], 0.03, 0.03, 'brass')
    add(egg(0.09, 0.13, 0.09), [mirror * 0.66, 1.94, D + 0.26], 'amber')
    add(frustum(0.15, 0.03, 0.06), [mirror * 0.66, 2.12, D + 0.26], 'brass')
    // windows are true openings onto a lit room
    const windows = [
      [-1.35, 1.55, D, 0, true], [1.35, 1.55, D, 0, true], [-1.25, 1.55, -D, PI, false], [1.25, 1.55, -D, PI, false],
      [W, 1.6, 0, PI / 2, false], [-W, 1.6, 0, -PI / 2, false],
    ]
    for (const [x, y, z, yaw, dressed] of windows) {
      const at = (u, v, out) => [x + u * cos(yaw) + out * sin(yaw), y + v, z - u * sin(yaw) + out * cos(yaw)]
      const o = { ry: yaw, k: 0.003 }
      cut(box(0.36, 0.42, 0.26, 0.01), at(0, 0, 0), 'darkwood', o)
      add(box(0.36, 0.42, 0.025, 0.005), at(0, 0, -0.25), 'amber', o)
      add(box(0.028, 0.44, 0.035, 0.008), at(0, 0, -0.04), 'darkwood', o)
      add(box(0.38, 0.028, 0.035, 0.008), at(0, 0.02, -0.04), 'darkwood', o)
      for (const s of [-1, 1]) add(box(0.05, 0.47, 0.06), at(s * 0.4, 0, 0.03), 'darkwood', o), add(box(0.45, 0.05, 0.06), at(0, s * 0.44, 0.03), 'darkwood', o)
      add(box(0.52, 0.05, 0.12), at(0, -0.49, 0.07), 'walnut', o)
      if (!dressed) continue
      for (const s of [-1, 1]) {
        add(box(0.15, 0.43, 0.03, 0.012), at(s * 0.63, 0, 0.09), 'tealwood', o)
        for (const v of [-0.25, 0.25]) add(box(0.14, 0.035, 0.03), at(s * 0.63, v, 0.11), 'darkwood', o)
      }
      add(box(0.46, 0.09, 0.11), at(0, -0.63, 0.12), 'walnut', o)
      for (let i = 0; i < 8; i++) {
        const u = -0.38 + i * 0.108
        add(ball(0.085), at(u, -0.53, 0.14 + (r() - 0.5) * 0.05), 'leaf')
        add(ball(0.05), at(u + (r() - 0.5) * 0.08, -0.45 + r() * 0.04, 0.17 + (r() - 0.5) * 0.06), ['rose', 'gold', 'violet'][floor(r() * 3)], o)
      }
    }
    for (const s of [-1, 1]) {
      cut(cyl(0.24, 0.16, 0.01), [s * W, 3.25, -0.42 * s], 'darkwood', { rz: PI / 2 })
      add(cyl(0.28, 0.035, 0.005), [s * (W - 0.14), 3.25, -0.42 * s], 'amber', { rz: PI / 2 })
      add(ring(0.27, 0.075), [s * (W + 0.02), 3.25, -0.42 * s], 'walnut', { rz: PI / 2 })
    }
    for (let i = 0; i < 9; i++) {
      const x = (r() - 0.5) * 4.6, side = r() < 0.5 ? -1 : 1
      if (abs(x) > 0.9) add(egg(0.2 + r() * 0.16, 0.13 + r() * 0.14, 0.17), [x, 0.08, side * (D + 0.2)], r() < 0.7 ? 'leaf' : 'moss', { k: 0.08 })
    }
  },

  tower({ add, cut, rod, path, turned }, r) {
    add(roundMasonry(1.42, 1.22, 0.4, 0.62, 0.27, 0.06), [0, 0.4, 0], 'stone')
    add(roundMasonry(1.18, 1.0, 2.1, 0.58, 0.3, 0.055), [0, 2.8, 0], 'stone')
    add(ring(1.14, 0.07), [0, 2.95, 0], 'slate')
    add(frustum(1.0, 1.42, 0.18), [0, 4.98, 0], 'darkstone')
    for (let i = 0; i < 14; i++) { const a = i / 14 * PI * 2; add(box(0.13, 0.2, 0.1), [cos(a) * 1.14, 4.86, sin(a) * 1.14], 'stone', { ry: -a }) }
    add(cyl(1.5, 0.08, 0.03), [0, 5.22, 0], 'slate')
    add(roundMasonry(0.95, 0.93, 0.62, 0.45, 0.24, 0.045), [0, 5.9, 0], 'stone')
    for (let i = 0; i < 16; i++) {
      const a = i / 16 * PI * 2
      rod([cos(a) * 1.4, 5.28, sin(a) * 1.4], [cos(a) * 1.4, 5.68, sin(a) * 1.4], 0.05, 0.04, 'walnut')
      add(ball(0.06), [cos(a) * 1.4, 5.73, sin(a) * 1.4], 'brass')
    }
    add(ring(1.4, 0.05), [0, 5.62, 0], 'walnut')
    add(ring(1.02, 0.08), [0, 6.5, 0], 'walnut')
    add(spire(1.45, 0.62, 0.07), [0, 7.1, 0], 'slate')
    add(ring(0.2, 0.055), [0, 7.66, 0], 'brass')
    rod([0, 7.6, 0], [0, 8.05, 0], 0.07, 0.03, 'brass')
    add(ball(0.15), [0, 8.05, 0], 'teal')
    path([[0, 8.2, 0], [0, 8.45, 0]], 0.028, 0.015, 'brass')
    const window = (a, y, radius, w, h) => {
      const at = (out, v = 0) => [sin(a) * out, y + v, cos(a) * out], o = { ry: a, k: 0.004 }
      add(box(w + 0.09, h + 0.09, 0.09, 0.04), at(radius - 0.02), 'walnut', o)
      add(cyl(w + 0.09, 0.09, 0.02), at(radius - 0.02, h), 'walnut', { ry: a, rx: PI / 2 })
      cut(box(w, h, 0.22, 0.01), at(radius + 0.05), 'darkwood', o)
      cut(cyl(w, 0.22, 0.01), at(radius + 0.05, h), 'darkwood', { ry: a, rx: PI / 2 })
      add(box(w, h + w * 0.8, 0.02, 0.005), at(radius - 0.13, w * 0.3), 'amber', o)
      add(box(0.022, h + w * 0.7, 0.025), at(radius - 0.06, w * 0.35), 'darkwood', o)
      add(box(w + 0.14, 0.05, 0.13), at(radius + 0.04, -h - 0.04), 'slate', o)
    }
    const turn = 0.9 + r() * 0.6
    window(turn, 2.0, 1.17, 0.17, 0.25)
    window(turn * 2.4, 3.55, 1.09, 0.17, 0.25)
    window(turn * 4, 2.5, 1.14, 0.17, 0.25)
    for (let i = 0; i < 4; i++) window(i * PI / 2, 5.88, 0.93, 0.18, 0.2)
    // door
    add(box(0.56, 0.72, 0.16, 0.04), [0, 0.72, 1.3], 'stone')
    add(cyl(0.56, 0.16, 0.04), [0, 1.42, 1.3], 'stone', { rx: PI / 2 })
    cut(box(0.38, 0.66, 0.3, 0.01), [0, 0.68, 1.5], 'darkwood')
    cut(cyl(0.38, 0.3, 0.01), [0, 1.34, 1.5], 'darkwood', { rx: PI / 2 })
    add(box(0.38, 0.66, 0.04), [0, 0.68, 1.24], 'walnut', { k: 0.002 })
    add(cyl(0.38, 0.04, 0.01), [0, 1.34, 1.24], 'walnut', { rx: PI / 2, k: 0.002 })
    for (const y of [0.45, 1.15]) add(box(0.3, 0.035, 0.02, 0.008), [-0.05, y, 1.29], 'brass')
    add(ring(0.07, 0.02), [0.2, 0.85, 1.3], 'brass', { rx: PI / 2 })
    add(masonry(0.6, 0.07, 0.22, 0.4, 0.2, 0.02), [0, 0.07, 1.6], 'stone')
    add(ball(0.11), [0, 2.18, 1.24], 'rune')
    add(ring(0.16, 0.03), [0, 2.18, 1.22], 'brass', { rx: PI / 2 })
    for (let i = 0; i < 26; i++) {
      const t = i / 26, a = -0.8 - t * 2.2 + sin(i) * 0.15, y = 0.3 + t * 3.6 + sin(i * 2.3) * 0.15, radius = 1.27 - smooth(0.2, 1.2, y) * 0.1 - y * 0.035
      add(egg(0.17, 0.1, 0.13), [sin(a) * radius, y, cos(a) * radius], i % 3 ? 'leaf' : 'moss', { ry: a, rz: r(), k: 0.03 })
    }
  },

  well({ add, cut, rod, path, turned }, r) {
    add(roundMasonry(1.08, 0.98, 0.42, 0.45, 0.21, 0.06), [0, 0.42, 0], 'stone')
    cut(cyl(0.72, 0.6, 0.03), [0, 0.95, 0], 'darkstone')
    add(cyl(0.76, 0.05, 0.01), [0, 0.5, 0], 'water')
    add(ring(0.88, 0.1), [0, 0.86, 0], 'slate')
    for (const s of [-1, 1]) {
      add(box(0.1, 0.78, 0.1, 0.035), [s * 0.95, 1.5, 0], 'walnut')
      rod([s * 0.95, 1.75, 0], [s * 0.6, 2.22, 0], 0.05, 0.05, 'darkwood')
      add(box(0.13, 0.05, 0.13), [s * 0.95, 0.9, 0], 'brass')
    }
    rod([-1.05, 2.22, 0], [1.05, 2.22, 0], 0.075, 0.075, 'walnut')
    rod([-1.2, 1.7, 0], [1.05, 1.7, 0], 0.07, 0.07, 'walnut')
    add(cyl(0.12, 0.26, 0.02), [0.1, 1.7, 0], 'rope', { rz: PI / 2 })
    path([[-1.2, 1.7, 0], [-1.24, 1.45, 0], [-1.42, 1.45, 0]], 0.035, 0.035, 'brass')
    const bx = 0.1 + (r() - 0.5) * 0.3
    rod([bx, 1.62, 0.1], [bx, 1.34, 0.1], 0.025, 0.025, 'rope')
    add(frustum(0.14, 0.2, 0.15), [bx, 1.03, 0.1], 'walnut')
    cut(cyl(0.15, 0.1, 0.01), [bx, 1.18, 0.1], 'darkwood')
    add(cyl(0.15, 0.02), [bx, 1.11, 0.1], 'water')
    add(ring(0.185, 0.022), [bx, 1.09, 0.1], 'brass')
    path([[bx - 0.18, 1.17, 0.1], [bx, 1.35, 0.1], [bx + 0.18, 1.17, 0.1]], 0.018, 0.018, 'brass')
    const run = 0.88, rise = 0.62, slope = atan2(rise, run), half = hypot(run, rise) / 2
    for (const s of [-1, 1]) add(roof(1.2, half, s, 0.05, 0.06), [0, 2.3 + rise / 2, s * run / 2], 'slate', { rx: s * slope, k: 0.004 })
    for (const s of [-1, 1]) add(gable(run - 0.12, rise - 0.08, 0.04), [s * 0.95, 2.22 + (rise - 0.08) / 2, 0], 'walnut', { ry: PI / 2 })
    rod([-1.25, 2.96, 0], [1.25, 2.96, 0], 0.075, 0.075, 'darkwood')
    for (const s of [-1, 1]) add(ball(0.08), [s * 1.28, 2.97, 0], 'brass')
    add(ball(0.09), [0.95, 2.45, 0.1], 'teal')
    for (let i = 0; i < 18; i++) {
      const a = r() * PI * 2
      add(egg(0.13, 0.1 + r() * 0.1, 0.13), [cos(a) * 1.13, 0.06, sin(a) * 1.13], r() < 0.6 ? 'moss' : 'leaf', { k: 0.05 })
    }
  },

  bridge({ add, cut, rod, path, turned }, r) {
    const len = 3.1, deck = x => 0.55 + 0.85 * cos(clamp(x / len, -1, 1) * PI / 2) ** 1.4
    const voussoir = (x, y) => atan2(y + 0.55, x) / PI * 17
    add({ h: [len, 0.75, 0.9], f: (x, py, z) => {
      const y = py + 0.75, arch = hypot(x, (y + 0.55) * 1.25) - 1.95
      let d = max(abs(x) - len, abs(z) - 0.82, y - deck(x), -y, -arch)
      if (d > 0.15 || d < -0.15) return d
      if (abs(z) > 0.7) {
        const t = voussoir(x, y)
        const { edge, tone } = arch < 0.32 ? { edge: min(t - floor(t), 1 - (t - floor(t))) * 0.36, tone: hash(floor(t), 4) } : bond(x, y, 0.5, 0.25)
        d -= 0.05 * (smooth(0, 0.07, edge) * (0.6 + 0.6 * tone) - 0.35) + (arch < 0.32 ? 0.03 : 0)
      } else if (y > deck(x) - 0.12) d -= 0.028 * (smooth(0, 0.06, bond(z, x, 0.3, 0.26).edge) - 0.5)
      return d
    }, mat: (x, py, z, wx, wy, wz) => {
      const y = py + 0.75, arch = hypot(x, (y + 0.55) * 1.25) - 1.95
      if (y > deck(x) - 0.1 && abs(z) < 0.74) return stonePaint(z, x, wx, wy, wz, 0.3, 0.26, [176, 152, 130], [128, 112, 112])
      if (arch < 0.32) return shade(mix([214, 182, 140], [168, 140, 124], hash(floor(voussoir(x, y)), 4)), speckle(wx, wy, wz))
      return stonePaint(x, y, wx, wy, wz, 0.5, 0.25, [192, 162, 128], [146, 126, 116])
    } }, [0, 0.75, 0], 'stone')
    for (const s of [-1, 1]) {
      const z = s * 0.82, posts = [-2.95, -2, -1, 0, 1, 2, 2.95]
      for (const x of posts) {
        const y = deck(x), end = abs(x) > 2.5 || x === 0
        add(masonry(0.12, end ? 0.36 : 0.3, 0.13, 0.24, 0.18, 0.02), [x, y + (end ? 0.32 : 0.26), z], 'stone')
        add(box(0.16, 0.045, 0.17, 0.02), [x, y + (end ? 0.71 : 0.59), z], 'slate')
        if (end) add(ball(0.1), [x, y + 0.86, z], 'amber'), add(ring(0.11, 0.02), [x, y + 0.79, z], 'brass'), add(egg(0.035, 0.07, 0.035), [x, y + 0.98, z], 'brass')
        else add(ball(0.075), [x, y + 0.66, z], 'brass')
      }
      for (let i = 1; i < posts.length; i++) for (const [lift, radius, mat] of [[0.47, 0.065, 'walnut'], [0.22, 0.045, 'walnut']]) {
        const a = posts[i - 1], b = posts[i], m = (a + b) / 2
        path([[a, deck(a) + lift, z], [m, deck(m) + lift, z], [b, deck(b) + lift, z]], radius, radius, mat)
      }
      add(ring(0.19, 0.035), [0, 1.05, s * 0.86], 'brass', { rx: PI / 2 })
      add(ball(0.11), [0, 1.05, s * 0.85], 'rune')
      for (const x of [-2.75, 2.75]) for (let i = 0; i < 5; i++)
        add(egg(0.2, 0.14 + r() * 0.12, 0.16), [x + (r() - 0.5) * 0.7, 0.08, s * (0.92 + r() * 0.14)], r() < 0.6 ? 'leaf' : 'moss', { k: 0.05 })
    }
  },
}

// ---- terrain: a height patch plus props standing on it ----
function fbm(x, z, seed) {
  let sum = 0, amp = 0.5
  for (let i = 0; i < 4; i++) { sum += amp * (noise(x, seed % 97 + i * 13, z) - 0.5) * 2; x *= 2.03; z *= 2.03; amp *= 0.5 }
  return sum
}
// 1 in the middle, exactly 0 (and flat) from 0.94 of the half width outward.
const rim = r => 1 - smooth(0.5, 0.94, r)
const HEIGHTS = {
  hill: (x, z, s) => rim(hypot(x, z) / 5) * (2.1 * clamp(1 - (hypot(x, z) / 4.8) ** 2) + 0.7 * fbm(x * 0.55, z * 0.55, s)),
  pond: (x, z, s) => {
    const wobble = hypot(x, z) * (1 + 0.28 * fbm(x * 0.5, z * 0.5, s))
    return rim(hypot(x, z) / 5) * (-0.85 * (1 - smooth(1.3, 3.3, wobble)) + 0.24 * Math.exp(-((wobble - 3.5) ** 2) * 2.5))
  },
  meadow: (x, z, s) => rim(hypot(x, z) / 5) * 0.55 * fbm(x * 0.45, z * 0.45, s),
}
export const TERRAIN_SPAN = 10

const PROPS = {
  hill({ add, rod }, r, ground) {
    const stones = 5 + floor(r() * 3), top = ground(0, 0)
    for (let i = 0; i < stones; i++) {
      const a = i / stones * PI * 2 + r() * 0.3, x = cos(a) * 1.5, z = sin(a) * 1.5, h = 0.42 + r() * 0.2
      add(box(0.19, h, 0.12, 0.09), [x, ground(x, z) + h - 0.1, z], 'darkstone', { ry: -a + PI / 2, rz: (r() - 0.5) * 0.15 })
      add(egg(0.05, 0.12, 0.05), [x - cos(a) * 0.12, ground(x, z) + h, z - sin(a) * 0.12], 'rune')
    }
    add(cyl(0.45, 0.14, 0.06), [0, top + 0.08, 0], 'stone')
    add(egg(0.13, 0.28, 0.13), [0, top + 0.55, 0], 'teal')
    for (let i = 0; i < 9; i++) {
      const a = r() * PI * 2, d = 2.3 + r() * 1.5, x = cos(a) * d, z = sin(a) * d, y = ground(x, z), s = 0.7 + r() * 0.6
      rod([x, y - 0.1, z], [x, y + 0.4 * s, z], 0.09 * s, 0.07 * s, 'darkwood')
      for (let k = 0; k < 3; k++) add(frustum((0.5 - k * 0.11) * s, 0.04, 0.27 * s), [x, y + (0.55 + k * 0.33) * s, z], 'leaf', { k: 0.04 })
    }
    for (let i = 0; i < 12; i++) {
      const a = r() * PI * 2, d = 0.8 + r() * 3.2, x = cos(a) * d, z = sin(a) * d, s = 0.12 + r() * 0.24
      add(egg(s * 1.3, s * 0.8, s), [x, ground(x, z) + s * 0.3, z], r() < 0.3 ? 'moss' : 'stone', { ry: r() * 3 })
    }
  },
  pond({ add, rod, path }, r, ground) {
    const level = -0.2
    add(cyl(4.0, 0.14, 0.02), [0, level - 0.14, 0], 'water') // deeper than a draft cell, or it falls between samples
    // where the water meets the bank in this direction
    const shore = a => { let d = 0.5; while (d < 4 && ground(cos(a) * d, sin(a) * d) < level) d += 0.05; return d }
    for (let i = 0; i < 30; i++) {
      const a = i / 30 * PI * 2 + r() * 0.15, d = shore(a) + r() * 0.2, x = cos(a) * d, z = sin(a) * d, s = 0.13 + r() * 0.2
      add(egg(s * 1.35, s * 0.75, s), [x, ground(x, z) + s * 0.2, z], r() < 0.25 ? 'moss' : 'stone', { ry: -a, k: 0.03 })
    }
    for (let i = 0; i < 9; i++) {
      const a = r() * PI * 2, d = shore(a) * (0.25 + r() * 0.55), x = cos(a) * d, z = sin(a) * d, s = 0.2 + r() * 0.16
      add(cyl(s, 0.07, 0.04), [x, level + 0.01, z], 'moss')
      if (i % 3) continue
      for (let k = 0; k < 7; k++) add(egg(0.14, 0.05, 0.06), [x + cos(k * 0.9) * 0.1, level + 0.11, z - sin(k * 0.9) * 0.1], 'rose', { ry: k * 0.9, rz: 0.55 })
      add(ball(0.065), [x, level + 0.14, z], 'amber')
    }
    for (let i = 0; i < 6; i++) {
      const a = r() * PI * 2, d = shore(a) - 0.15
      for (let k = 0; k < 6; k++) {
        const x = cos(a) * d + (r() - 0.5) * 0.5, z = sin(a) * d + (r() - 0.5) * 0.5, h = 0.45 + r() * 0.6
        rod([x, level - 0.15, z], [x + (r() - 0.5) * 0.2, level + h, z + (r() - 0.5) * 0.2], 0.045, 0.028, 'leaf')
        if (k % 3 === 0) rod([x, level + h - 0.1, z], [x, level + h + 0.12, z], 0.065, 0.065, 'walnut')
      }
    }
  },
  meadow({ add, rod }, r, ground) {
    const spot = max_ => { const a = r() * PI * 2, d = sqrt(r()) * max_; return [cos(a) * d, sin(a) * d] }
    for (let c = 0; c < 13; c++) {
      const [cx, cz] = spot(3.8), mat = ['rose', 'gold', 'violet', 'cream'][floor(r() * 4)]
      for (let i = 0; i < 6; i++) {
        const x = cx + (r() - 0.5) * 1.1, z = cz + (r() - 0.5) * 1.1, y = ground(x, z), h = 0.2 + r() * 0.3
        rod([x, y - 0.05, z], [x, y + h, z], 0.055, 0.045, 'leaf')
        add(egg(0.17, 0.085, 0.17), [x, y + h, z], mat, { rz: (r() - 0.5) * 0.5 })
        add(ball(0.075), [x, y + h + 0.07, z], mat === 'gold' ? 'walnut' : 'gold')
      }
    }
    for (let i = 0; i < 40; i++) {
      const [x, z] = spot(4.4), y = ground(x, z)
      for (let k = 0; k < 4; k++) rod([x, y - 0.05, z], [x + (r() - 0.5) * 0.3, y + 0.16 + r() * 0.2, z + (r() - 0.5) * 0.3], 0.085, 0.045, k % 2 ? 'leaf' : 'moss')
    }
    for (let i = 0; i < 7; i++) {
      const [x, z] = spot(3.5), y = ground(x, z), s = 0.7 + r() * 0.8
      rod([x, y - 0.05, z], [x, y + 0.2 * s, z], 0.06 * s, 0.045 * s, 'cream')
      add(egg(0.17 * s, 0.09 * s, 0.17 * s), [x, y + 0.23 * s, z], i % 2 ? 'rose' : 'teal')
    }
    for (let i = 0; i < 6; i++) { const [x, z] = spot(4), s = 0.16 + r() * 0.3; add(egg(s * 1.3, s * 0.8, s), [x, ground(x, z) + s * 0.25, z], 'stone', { ry: r() * 3 }) }
    for (let i = 0; i < 16; i++) { const [x, z] = spot(4); add(ball(0.04), [x, ground(x, z) + 0.6 + r() * 0.45, z], 'amber') }
  },
}

/**
 * build(id, seed) -> a shape: distance(x,y,z), paint(x,y,z) -> [r,g,b,glow], bounds, evals().
 * Terrain ids also carry `base`, the uneroded height function, and dress(ground) to stand the props.
 */
export function build(id, seed = 1) {
  if (Object.hasOwn(HEIGHTS, id)) {
    const s = (seed >>> 0) || 1
    return { terrain: true, base: (x, z) => HEIGHTS[id](x, z, s), rim, dress(ground) {
      const kit = assemble()
      PROPS[id](kit, rng(s), ground)
      return solid(kit.parts)
    } }
  }
  if (!Object.hasOwn(BUILDERS, id)) throw new Error(`unknown forge item: ${id}`)
  const kit = assemble()
  BUILDERS[id](kit, rng(seed))
  return solid(kit.parts, true)
}

function solid(parts, grounded = false) {
  let evals = 0
  const local = [0, 0, 0]
  function place(p, x, y, z) {
    const dx = x - p.cx, dy = y - p.cy, dz = z - p.cz, R = p.R
    if (!R) { local[0] = dx; local[1] = dy; local[2] = dz } else {
      local[0] = R[0] * dx + R[3] * dy + R[6] * dz
      local[1] = R[1] * dx + R[4] * dy + R[7] * dz
      local[2] = R[2] * dx + R[5] * dy + R[8] * dz
    }
  }
  // Hundreds of loose props: look only at the parts near this column. Anything farther than REACH is
  // reported as REACH, which is still a safe step. Only valid without cuts, hence the check.
  const REACH = 1.2, CELL = 0.5, SIDE = 24, buckets = parts.length > 150 && !parts.some(p => p.sub) ? [] : null
  if (buckets) for (let j = 0; j < SIDE; j++) for (let i = 0; i < SIDE; i++) {
    const x = (i - SIDE / 2 + 0.5) * CELL, z = (j - SIDE / 2 + 0.5) * CELL
    buckets.push(parts.filter(p => abs(x - p.cx) < p.ex + CELL / 2 + REACH && abs(z - p.cz) < p.ez + CELL / 2 + REACH))
  }
  function distance(x, y, z) {
    let d = 1e3, near = parts
    if (buckets) {
      const i = floor(x / CELL) + SIDE / 2, j = floor(z / CELL) + SIDE / 2
      if (i >= 0 && j >= 0 && i < SIDE && j < SIDE) { near = buckets[j * SIDE + i]; d = REACH }
    }
    for (let i = 0; i < near.length; i++) {
      const p = near[i]
      // The part's box is a lower bound on its distance, so far parts cost one comparison.
      let o = abs(x - p.cx) - p.ex
      const oy = abs(y - p.cy) - p.ey, oz = abs(z - p.cz) - p.ez
      if (oy > o) o = oy
      if (oz > o) o = oz
      if (p.sub ? o >= p.k - d : o >= d + p.k) continue
      place(p, x, y, z)
      evals++
      let v = p.f(local[0], local[1], local[2])
      if (p.sub) v = -v
      const h = p.k - abs(d - v)
      const blend = h > 0 ? h * h * 0.25 / p.k : 0
      d = p.sub ? (d > v ? d : v) + blend : (d < v ? d : v) - blend
    }
    return grounded && -y > d ? -y : d
  }
  function paint(x, y, z) {
    let best = null, gap = Infinity
    for (let i = 0; i < parts.length; i++) {
      const p = parts[i]
      let o = abs(x - p.cx) - p.ex
      const oy = abs(y - p.cy) - p.ey, oz = abs(z - p.cz) - p.ez
      if (oy > o) o = oy
      if (oz > o) o = oz
      if (o > gap) continue
      place(p, x, y, z)
      evals++
      const v = abs(p.f(local[0], local[1], local[2]))
      // A cut only colours what it really carved, so it must beat the solid surface clearly.
      if (v <= (p.sub ? gap - 0.008 : gap)) { gap = v; best = p }
    }
    place(best, x, y, z)
    return best.mat(local[0], local[1], local[2], x, y, z)
  }
  const bounds = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity]
  for (const p of parts) if (!p.sub) [p.cx, p.cy, p.cz].forEach((c, i) => {
    const e = [p.ex, p.ey, p.ez][i]
    bounds[i] = min(bounds[i], c - e)
    bounds[i + 3] = max(bounds[i + 3], c + e)
  })
  if (grounded) bounds[1] = 0
  return { distance, paint, bounds, parts: parts.length, evals: () => evals }
}
