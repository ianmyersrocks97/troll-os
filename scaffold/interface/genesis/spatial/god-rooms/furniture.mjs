// The furniture every Home Room shares: the round table, the open book, the World Tree and the pedestal.
// They stand where Room Contract v1 fixes them, so the shapes are those of ../temple.mjs, which is frozen and keeps
// its parts private. What changes from god to god is the dye (see workshop.mjs), and how many sides the table has.
const TAU = Math.PI * 2

function seededRandom() {
  let state = 73
  return () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0
    return state / 4294967296
  }
}

export function worktable(w, lean, sides = 0) {
  const {column, rod, arc, gem, block} = w
  const p = [0.68, 0, 0.20]
  const horizontal = [-Math.PI / 2, 0, 0]
  column('marble', 0x342943, p, [
    [0, 0.019], [0.62, 0.019], [0.66, 0.089], [0.66, 0.153], [0.48, 0.191],
    [0.397, 0.25], [0.332, 0.43], [0.311, 0.73], [0.38, 0.89], [0.58, 0.98],
    [1.10, 1.032], [1.25, 1.099], [1.28, 1.151], [1.28, 1.227], [1.24, 1.271], [0, 1.271],
  ], sides || (lean ? 32 : 48))
  for (const [radius, height, thickness, tint] of [
    [0.654, 0.13, 0.027, 0x997259],
    [0.419, 0.22, 0.032, 0x8b6150],
    [0.33, 0.47, 0.025, 0x7c5353],
    [0.354, 0.82, 0.049, 0x935f54],
    [1.204, 1.07, 0.017, 0x8c5954],
    [1.287, 1.19, 0.033, 0xc18e5c],
    [1.207, 1.271, 0.014, 0xb9875b],
    [1.136, 1.271, 0.011, 0x795153],
  ]) {
    arc('brass', tint, [p[0], height, p[2]], radius, thickness, 0, TAU, horizontal)
  }
  const decorations = lean ? 24 : 48
  for (let i = 0; i < decorations; i++) {
    const a = i * TAU / decorations
    const sx = Math.cos(a), sz = Math.sin(a)
    block('brass', i % 4 === 0 ? 0xd5a36b : 0x9e6853,
      [p[0] + 1.27 * sx, 1.135, p[2] + 1.27 * sz], [0.034, 0.046, 0.044], -a)
    if (i % 4 === 0) {
      gem('light', 0xc29459, [p[0] + 1.27 * sx, 1.167, p[2] + 1.27 * sz], [0.029, 0.026, 0.029])
      rod('brass', 0x805466, [p[0] + 0.388 * sx, 0.26, p[2] + 0.389 * sz],
        [p[0] + 0.331 * sx, 0.75, p[2] + 0.331 * sz], 0.024)
    }
  }
  column('marble', 0x503852, [0.72, 1.275, 0.05], [
    [0, 0], [0.54, 0], [0.52, 0.08], [0.46, 0.104], [0.38, 0.11], [0, 0.105],
  ], 22)
  arc('brass', 0xcd8d59, [0.72, 1.347, 0.05], 0.499, 0.024, 0, TAU, horizontal)
}

export function bookToken(w) {
  const {panel, rod, gem, block} = w
  const x = 0.10, y = 1.37, z = 1.10
  block('marble', 0x3b2348, [x, 1.303, z], [0.78, 0.065, 0.43], -0.085)
  for (const side of [-1, 1]) {
    const page = (u, v, lift = 0) => [
      x + side * u * 0.36 + v * 0.025,
      y + (0.65 - v) * 0.115 + Math.sin(u * Math.PI) * 0.047 + lift,
      z + (v - 0.5) * (0.40 - u * 0.045) - side * u * 0.020,
    ]
    for (let i = 0; i < 5; i++) {
      const a = i / 5, b = (i + 1) / 5
      const corners = [page(a, 0), page(b, 0), page(b, 1), page(a, 1)]
      panel('marble', side < 0 ? 0xd4a56c : 0xe6bf81, corners,
        side < 0 ? [0, 1, 2, 0, 2, 3] : [0, 2, 1, 0, 3, 2])
      rod('brass', 0xf4c384, page(a, 1, 0.005), page(b, 1, 0.005), 0.010)
    }
    for (const v of [0.23, 0.36, 0.49, 0.62, 0.75]) {
      rod('brass', 0x69414b, page(0.18, v, 0.012), page(0.51, v, 0.012), 0.007)
      rod('brass', 0x69414b, page(0.51, v, 0.012), page(v === 0.75 ? 0.70 : 0.82, v, 0.012), 0.007)
    }
  }
  rod('brass', 0x704457, [x - 0.012, 1.448, z - 0.19], [x + 0.013, 1.346, z + 0.222], 0.017)
  rod('light', 0xd48666, [x + 0.024, 1.352, 1.285], [x + 0.067, 1.269, 1.374], 0.012)
  gem('light', 0xf5c47e, [x + 0.067, 1.269, 1.374], [0.026, 0.046, 0.016], -0.22)
}

export function worldTree(w, lean) {
  const {sweep, gem, pearl, panel} = w
  const random = seededRandom()
  const shift = (x, y, z) => [x + 0.72, y + 1.35, z + 0.055]
  const points = path => path.map(point => shift(...point))
  const trunk = [
    [0.00, 0.00, 0.00], [-0.17, 0.38, 0.04], [-0.13, 0.80, 0.06],
    [0.08, 1.28, 0.02], [0.13, 1.72, 0.02], [0.02, 2.02, -0.018],
    [0.13, 2.30, -0.07], [0.36, 2.63, -0.04], [0.29, 2.92, -0.06],
    [0.48, 3.15, -0.08],
  ]
  sweep('bark', 0x583754, points(trunk), 0.23, 0.015, lean ? 24 : 36, lean ? 7 : 10)
  sweep('bark', 0x88536a, points([[-0.27, 0.02, 0.17], [-0.20, 0.62, 0.21],
    [-0.12, 0.95, 0.19], [0.046, 1.25, 0.17], [0.135, 1.75, 0.122],
    [0.014, 2.04, 0.088], [0.19, 2.37, 0.02], [0.37, 2.69, 0.025]]),
  0.089, 0.009, lean ? 18 : 26)
  for (let i = 0; i < 7; i++) {
    const a = TAU * i / 7
    const [sx, sz] = [Math.cos(a), Math.sin(a)]
    sweep('bark', i % 2 ? 0x785169 : 0x573a5e, points([
      [-0.07, 0.35, 0.045], [sx * 0.13, 0.14, sz * 0.15],
      [sx * 0.25 - 0.04, 0.035, sz * 0.27], [sx * 0.41, 0.012, sz * 0.41],
    ]), 0.09, 0.013, lean ? 7 : 12)
  }

  const limbs = [
    {width: 0.102, path: [[-0.08, 0.98, 0], [-0.40, 1.30, 0.08], [-0.73, 1.57, 0.15],
      [-1.19, 1.66, 0.22], [-1.49, 1.90, 0.22], [-1.60, 2.22, 0.24]]},
    {width: 0.075, path: [[-0.40, 1.30, 0.08], [-0.76, 1.46, -0.10], [-1.15, 1.35, -0.05],
      [-1.40, 1.43, -0.02], [-1.66, 1.54, 0.02]]},
    {width: 0.100, path: [[0.05, 1.27, 0.018], [0.43, 1.49, 0.14], [0.87, 1.55, 0.20],
      [1.23, 1.74, 0.37], [1.39, 2.06, 0.36], [1.51, 2.22, 0.39]]},
    {width: 0.091, path: [[0.12, 1.66, 0.03], [-0.16, 1.95, -0.12], [-0.56, 2.18, -0.20],
      [-0.93, 2.30, -0.22], [-1.21, 2.56, -0.27], [-1.22, 2.76, -0.26]]},
    {width: 0.087, path: [[0.08, 1.89, 0.04], [0.49, 2.08, -0.21], [0.87, 2.08, -0.31],
      [1.20, 2.24, -0.30], [1.48, 2.53, -0.37]]},
    {width: 0.073, path: [[0.04, 2.14, -0.02], [-0.31, 2.43, 0.08], [-0.51, 2.69, 0.13],
      [-0.63, 2.91, 0.17], [-0.87, 2.99, 0.22]]},
    {width: 0.058, path: [[0.19, 2.45, -0.02], [0.56, 2.60, 0.21], [0.83, 2.76, 0.22],
      [1.09, 2.95, 0.18], [1.26, 2.94, 0.19]]},
    {width: 0.063, path: [[0.06, 1.49, 0.11], [0.25, 1.64, 0.37], [0.40, 1.86, 0.66],
      [0.63, 1.90, 0.74], [0.88, 2.05, 0.76]]},
    {width: 0.047, path: [[0.33, 2.66, -0.05], [0.07, 2.88, -0.27], [-0.11, 3.07, -0.31],
      [-0.24, 3.15, -0.29]]},
  ]
  const colors = [0x634382, 0x7646ae, 0xa367c2, 0x6e4b89, 0xcf88c6, 0x584586, 0xd298c1, 0x402557]
  function foliage(tip, size) {
    const count = lean ? 10 : 21
    for (let j = 0; j < count; j++) {
      const angle = random() * TAU
      const r = Math.sqrt(random())
      const dx = Math.cos(angle) * r * size * 1.18
      const dz = Math.sin(angle) * r * size * 0.92
      const dy = (random() - 0.43) * size * 1.18
      const p = shift(tip[0] + dx, tip[1] + dy, tip[2] + dz)
      const leaf = 0.036 + random() * 0.078
      const tilt = (random() - 0.5) * 2.7
      const [sx, sy] = [Math.cos(tilt) * leaf, Math.sin(tilt) * leaf]
      const width = (0.50 + random() * 0.29)
      const q = [
        [p[0] - sx, p[1] - sy, p[2] - leaf * 0.43],
        [p[0] - sy * width, p[1] + sx * width, p[2] - leaf * 0.11],
        [p[0] + sx, p[1] + sy, p[2] + leaf * 0.19],
        [p[0] + sy * width, p[1] - sx * width, p[2] - leaf * 0.13],
        [p[0], p[1], p[2] + leaf * 0.25],
      ]
      panel('leaf', colors[Math.floor(random() * colors.length)], q, [0, 4, 1, 1, 4, 2, 2, 4, 3, 3, 4, 0])
      if (j % 6 === 0) pearl('leaf', colors[j % colors.length], p, [leaf * 0.8, leaf * 0.61, leaf * 0.62])
      if (j % 5 === 0) {
        const glow = [p[0] + 0.039, p[1] + 0.035, p[2] + 0.047]
        gem('light', j % 2 === 0 ? 0xffc886 : 0xdcb1f2, glow, [0.033, 0.036, 0.029], angle)
      }
    }
  }

  for (const [i, {width, path}] of limbs.entries()) {
    sweep('bark', i % 2 ? 0x553653 : 0x74435f, points(path), width, 0.011, lean ? 12 : 20)
    const vein = path.slice(1).map(([x, y, z], k) => [x, y + 0.018, z + width * (0.85 - 0.14 * k)])
    sweep('brass', i % 2 ? 0xb98460 : 0xc6976b, points(vein), 0.039, 0.012, lean ? 11 : 19, 6)
    sweep('light', i % 2 ? 0xd09a7c : 0xe9b570,
      points(vein.slice(0, -1).map(([x, y, z]) => [x, y + 0.012, z + 0.022])),
      i % 2 ? 0.011 : 0.017, 0.007, lean ? 10 : 15, 5)
    const end = path.at(-1)
    const start = path.at(-3)
    for (const side of [-1, 1]) {
      const fork = [
        start,
        [start[0] + (end[0] - start[0]) * 0.37 + side * 0.13, start[1] + 0.23, start[2] - side * 0.11],
        [end[0] + side * 0.21, end[1] - 0.085 + side * 0.115, end[2] + side * 0.16],
      ]
      sweep('bark', side > 0 ? 0x845b7b : 0x614463, points(fork), 0.044, 0.006, 10, 5)
      foliage(fork.at(-1), 0.19 + random() * 0.13)
    }
    foliage(end, 0.34)
  }
  foliage(trunk.at(-1), 0.29)
  const vein = [
    [-0.31, 0.09, 0.30], [-0.19, 0.38, 0.24], [-0.12, 0.72, 0.24],
    [-0.168, 0.91, 0.23], [-0.081, 1.13, 0.20], [0.056, 1.37, 0.16],
    [0.139, 1.73, 0.136], [0.083, 1.95, 0.122], [0.036, 2.11, 0.09], [0.16, 2.32, 0.06],
  ]
  sweep('brass', 0xd0a076, points(vein), 0.046, 0.013, lean ? 20 : 34, 6)
  sweep('light', 0xe8b48c, points(vein.map(([x, y, z]) => [x + 0.012, y, z + 0.025])),
    0.029, 0.010, lean ? 22 : 34, 5)
  for (const [x, y, z] of vein.slice(1, -1)) {
    gem('light', 0xffe0a3, shift(x, y, z + 0.054), [0.037, 0.05, 0.026])
  }
  for (let i = 0; i < (lean ? 28 : 66); i++) {
    const a = random() * TAU
    const radius = 0.51 + random() * 1.03
    const y = 0.63 + random() * 2.63
    const r = 0.013 + random() * 0.027
    const position = shift(Math.cos(a) * radius, y, Math.sin(a) * radius)
    gem('light', i % 3 === 0 ? 0xdab1f6 : 0xefba75, position, [r, r * 1.25, r * 0.8], a)
    if (i % 9 === 0) gem('light', 0xffd590, position, [r * 0.48, r * 1.82, r * 0.72], a + Math.PI / 2)
  }
}

export function propPedestal(w, x, z) {
  const {column, arc, gem, rod} = w
  const horizontal = [-Math.PI / 2, 0, 0]
  column('marble', 0x412c4d, [x, 0, z], [
    [0, 0.02], [0.53, 0.02], [0.54, 0.09], [0.52, 0.17], [0.43, 0.19],
    [0.42, 0.27], [0.34, 0.31], [0.27, 0.45], [0.25, 1.04], [0.31, 1.16],
    [0.44, 1.20], [0.44, 1.32], [0.39, 1.36], [0, 1.36],
  ], 22)
  for (const [r, y, width] of [[0.51, 0.145, 0.021], [0.432, 0.26, 0.02], [0.269, 1.025, 0.018],
    [0.434, 1.266, 0.024], [0.383, 1.36, 0.019]]) {
    arc('brass', 0xa27155, [x, y, z], r, width, 0, TAU, horizontal)
  }
  for (let i = 0; i < 11; i++) {
    const a = i * TAU / 11
    const [sx, sz] = [Math.cos(a), Math.sin(a)]
    rod('brass', 0x90605e, [x + sx * 0.279, 0.46, z + sz * 0.279],
      [x + sx * 0.25, 1.023, z + sz * 0.25], 0.018)
  }
  gem('brass', 0xb57f60, [x, 0.837, z + 0.276], [0.12, 0.17, 0.08])
  gem('light', 0xe2ab67, [x, 0.837, z + 0.340], [0.051, 0.08, 0.036])
}
