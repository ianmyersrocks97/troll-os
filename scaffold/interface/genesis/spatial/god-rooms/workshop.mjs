// The mason's kit of the god rooms and of the World Tree's realms. Everything is made here from numbers: no pictures,
// no loaders. All parts of one surface go into one mesh, coloured by vertex. Three is supplied by the caller.
const TAU = Math.PI * 2
export const SURFACES = ['marble', 'brass', 'bark', 'leaf', 'light']

/** A repeatable stream of numbers in 0..1. */
export function dice(state = 73) {
  return () => (state = (Math.imul(1664525, state) + 1013904223) >>> 0) / 4294967296
}

export function makeWorkshop(THREE, {lean = false, palette, name = 'God room'}) {
  const bins = new Map(), color = new THREE.Color(), low = new THREE.Color(), high = new THREE.Color()
  const matrix = new THREE.Matrix4(), normalMatrix = new THREE.Matrix3(), point = new THREE.Vector3(), normal = new THREE.Vector3()
  const place = new THREE.Vector3(), scale = new THREE.Vector3(), rotation = new THREE.Quaternion(), euler = new THREE.Euler()
  const up = new THREE.Vector3(0, 1, 0), still = new THREE.Quaternion(), hsl = {}
  const primitives = {
    block: new THREE.BoxGeometry(), jewel: new THREE.OctahedronGeometry(1), pearl: new THREE.IcosahedronGeometry(1, 0),
    pillar: new THREE.CylinderGeometry(1, 1, 1, lean ? 5 : 8, 1, true),
  }
  const full = (n, few = Math.max(3, Math.round(n * .6))) => lean ? few : n
  let stage = new THREE.Matrix4(), dye = null

  function append(surface, tint, geometry, position = [0, 0, 0], dimensions = [1, 1, 1], orientation = still) {
    if (!bins.has(surface)) bins.set(surface, {vertices: [], normals: [], colors: [], indices: []})
    const batch = bins.get(surface), offset = batch.vertices.length / 3, {position: positions, normal: normals} = geometry.attributes
    matrix.compose(place.set(...position), orientation, scale.set(...dimensions)).premultiply(stage)
    normalMatrix.getNormalMatrix(matrix)
    color.set(tint)
    if (dye?.[surface]) {
      const {l} = color.getHSL(hsl, THREE.SRGBColorSpace)
      color.lerpColors(low.set(dye[surface][0]), high.set(dye[surface][1]), Math.min(1, Math.max(0, (l - .13) / .5)))
    }
    for (let i = 0; i < positions.count; i++) {
      point.fromBufferAttribute(positions, i).applyMatrix4(matrix)
      normal.fromBufferAttribute(normals, i).applyNormalMatrix(normalMatrix)
      batch.vertices.push(point.x, point.y, point.z); batch.normals.push(normal.x, normal.y, normal.z); batch.colors.push(color.r, color.g, color.b)
    }
    const n = geometry.index?.count ?? positions.count
    for (let i = 0; i < n; i++) batch.indices.push(offset + (geometry.index ? geometry.index.array[i] : i))
  }
  function once(surface, tint, geometry, ...rest) { append(surface, tint, geometry, ...rest); geometry.dispose() }
  /** The same, with an edge at every face. */
  function cut(surface, tint, geometry, ...rest) {
    const flat = geometry.index ? geometry.toNonIndexed() : geometry
    if (flat !== geometry) geometry.dispose()
    flat.computeVertexNormals(); once(surface, tint, flat, ...rest)
  }
  const angles = (rx, ry, rz) => rotation.setFromEuler(euler.set(rx, ry, rz))
  const vectors = path => path.map(p => new THREE.Vector3(...p))

  const w = {
    lean, full, p: palette,
    /** Builds inside a place of its own: moved, turned about y, leaned, scaled. */
    at({x = 0, y = 0, z = 0, turn = 0, lean: over = 0, roll = 0, s = 1}, build) {
      const was = stage
      stage = was.clone().multiply(new THREE.Matrix4().compose(new THREE.Vector3(x, y, z),
        new THREE.Quaternion().setFromEuler(new THREE.Euler(over, turn, roll, 'YXZ')), typeof s === 'number' ? new THREE.Vector3(s, s, s) : new THREE.Vector3(...s)))
      try { build(w) } finally { stage = was }
    },
    /** Until undone, dark tints of a surface become the first colour given for it and light ones the second. */
    dyed(colours, build) { dye = colours; try { build() } finally { dye = null } },
    block(surface, tint, position, dimensions, turn = 0) { append(surface, tint, primitives.block, position, dimensions, Array.isArray(turn) ? angles(...turn) : angles(0, turn, 0)) },
    gem(surface, tint, position, dimensions, tilt = 0) { append(surface, tint, primitives.jewel, position, dimensions, angles(0, .24, tilt)) },
    pearl(surface, tint, position, dimensions) { append(surface, tint, primitives.pearl, position, dimensions) },
    ball(surface, tint, position, r, detail = 1) { once(surface, tint, new THREE.SphereGeometry(1, full(14 * detail, 8), full(9 * detail, 6)), position, Array.isArray(r) ? r : [r, r, r]) },
    rod(surface, tint, from, to, width) {
      const start = new THREE.Vector3(...from), delta = new THREE.Vector3(...to).sub(start), length = delta.length()
      if (length < 1e-5) return
      const middle = start.addScaledVector(delta, .5).toArray()
      append(surface, tint, primitives.pillar, middle, [width, length, width], rotation.setFromUnitVectors(up, delta.divideScalar(length)))
    },
    /** A turned shape: [radius, height] from the bottom up. */
    column(surface, tint, position, profile, sides = 24, dimensions) {
      once(surface, tint, new THREE.LatheGeometry(profile.map(v => new THREE.Vector2(...v)), sides), position, dimensions)
    },
    /** A straight or tapering shaft with few, sharp sides, closed at the top. */
    prism(surface, tint, [x, y, z], r0, r1, height, sides = 6, turn = 0) {
      const g = new THREE.CylinderGeometry(r1, r0, height, sides, 1); g.rotateY(turn + Math.PI / sides)
      cut(surface, tint, g, [x, y + height / 2, z])
    },
    /** A six-sided crystal growing from a foot along a direction. */
    crystal(surface, tint, foot, [dx, dy, dz], r) {
      const length = Math.hypot(dx, dy, dz), g = new THREE.LatheGeometry([[0, 0], [r * .8, 0], [r, .55 * length], [r * .82, .72 * length], [0, length]].map(v => new THREE.Vector2(...v)), 6)
      cut(surface, tint, g, foot, [1, 1, 1], rotation.setFromUnitVectors(up, place.set(dx / length, dy / length, dz / length)))
    },
    /** A broken stone. */
    rock(surface, tint, position, dimensions, seed = 1) {
      const g = new THREE.IcosahedronGeometry(1, lean ? 0 : 1), a = g.attributes.position
      for (let i = 0; i < a.count; i++) {
        const [x, y, z] = [a.getX(i), a.getY(i), a.getZ(i)], n = Math.sin(x * 12.9 + y * 37.7 + z * 7.1 + seed * 5.3) * .17 + .95
        a.setXYZ(i, x * n, y * n, z * n)
      }
      cut(surface, tint, g, position, dimensions, angles(0, seed * 1.7, 0))
    },
    sweep(surface, tint, path, r0, r1 = r0, segments = 16, sides = 6) {
      segments = full(segments); sides = full(sides, Math.max(4, sides - 2))
      const g = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(vectors(path)), segments, 1, sides), a = g.attributes.position, b = g.attributes.normal
      for (let i = 0; i < a.count; i++) {      // the tube is one unit thick: draw it in to the radius wanted there
        const r = r0 + (r1 - r0) * Math.floor(i / (sides + 1)) / segments
        a.setXYZ(i, a.getX(i) + b.getX(i) * (r - 1), a.getY(i) + b.getY(i) * (r - 1), a.getZ(i) + b.getZ(i) * (r - 1))
      }
      once(surface, tint, g)
    },
    arc(surface, tint, center, radius, width, start = 0, end = TAU, turn = [0, 0, 0]) {
      const segments = Math.max(6, Math.ceil(full(38, 24) * Math.min(1, .22 + radius * 1.1) * (end - start) / TAU))
      const g = new THREE.TorusGeometry(1, width / radius, full(6, 4), segments, end - start); g.rotateZ(start)
      once(surface, tint, g, center, [radius, radius, radius], angles(...turn))
    },
    panel(surface, tint, vertices, indices) {
      const g = new THREE.BufferGeometry()
      g.setAttribute('position', new THREE.Float32BufferAttribute(vertices.flat(), 3)); g.setIndex(indices); g.computeVertexNormals()
      once(surface, tint, g)
    },
    relief(surface, tint, points, depth, position = [0, 0, 0], turn = [0, 0, 0]) {
      once(surface, tint, new THREE.ExtrudeGeometry(new THREE.Shape(points.map(p => new THREE.Vector2(...p))), {depth, bevelEnabled: false}), position, [1, 1, 1], angles(...turn))
    },
    /** A band of stones along a line in the x-y plane, drawn left to right; its thickness grows to the outside. */
    ribbon(surface, tints, points, thick, depth, z = 0) {
      const side = points.map((_, i) => {
        const a = points[Math.max(0, i - 1)], b = points[Math.min(points.length - 1, i + 1)], l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1
        return [points[i][0] - (b[1] - a[1]) / l * thick, points[i][1] + (b[0] - a[0]) / l * thick]
      })
      tints = [tints].flat()
      for (let i = 1; i < points.length; i++) {
        const c = [points[i - 1], points[i], side[i], side[i - 1]], v = [...c.map(p => [...p, z + depth / 2]), ...c.map(p => [...p, z - depth / 2])]
        const g = new THREE.BufferGeometry()
        g.setAttribute('position', new THREE.Float32BufferAttribute(v.flat(), 3))
        g.setIndex([0, 1, 2, 0, 2, 3, 5, 4, 7, 5, 7, 6, 4, 5, 1, 4, 1, 0, 3, 2, 6, 3, 6, 7, 4, 0, 3, 4, 3, 7, 1, 5, 6, 1, 6, 2])
        cut(surface, tints[(i - 1) % tints.length], g)
      }
    },
    /** Courses of blocks between two heights; with a batter the wall leans back as it rises. */
    masonry(tints, [x0, x1], [y0, y1], z, depth, course = .42, length = .8, batter = 0) {
      const rows = Math.max(1, Math.round((y1 - y0) / course)), h = (y1 - y0) / rows
      for (let r = 0; r < rows; r++) {
        const inset = batter * r * h, a = x0 + inset, b = x1 - inset, n = Math.max(1, Math.round((b - a) / length)) + r % 2, step = (b - a) / (n - r % 2)
        for (let i = 0; i < n; i++) {
          const s = Math.max(a, a + (i - (r % 2) / 2) * step), e = Math.min(b, a + (i + 1 - (r % 2) / 2) * step)
          w.block('marble', tints[(i * 7 + r * 5) % tints.length], [(s + e) / 2, y0 + (r + .5) * h, z - inset], [e - s - .025, h - .025, depth + (i + r) % 3 * .03])
        }
      }
    },
    /** A toothed wheel facing +z. */
    gear(surface, tint, [x, y, z], r, teeth, depth = .12, spokes = 5) {
      const n = teeth * 4, points = Array.from({length: n}, (_, i) => { const a = i / n * TAU, q = i % 4 < 2 ? r : r * .86; return [Math.cos(a) * q, Math.sin(a) * q] })
      const shape = new THREE.Shape(points.map(p => new THREE.Vector2(...p))), hole = new THREE.Path(); hole.absarc(0, 0, r * .66, 0, TAU, true); shape.holes.push(hole)
      once(surface, tint, new THREE.ExtrudeGeometry(shape, {depth, bevelEnabled: false, curveSegments: full(20, 12)}), [x, y, z - depth / 2])
      for (let i = 0; i < spokes; i++) { const a = i / spokes * TAU; w.rod(surface, tint, [x, y, z], [x + Math.cos(a) * r * .7, y + Math.sin(a) * r * .7, z], r * .055) }
      w.arc(surface, tint, [x, y, z], r * .17, r * .07)
    },
    /** One wing in the x-y plane, opening to +x; side -1 opens it to -x. */
    wing(surface, tints, [x, y, z], side, size, feathers = 7) {
      feathers = full(feathers, feathers - 2)
      for (let i = 0; i < feathers; i++) {
        const t = i / (feathers - 1), a = 1.05 - t * 1.5, l = size * (1 - .5 * t), sx = .12 * size * (1 - t), c = Math.cos(a), s = Math.sin(a), b = size * .085
        const f = [[sx, -t * size * .2], [sx + c * l * .55 - s * b, s * l * .55 + c * b - t * size * .2], [sx + c * l, s * l - t * size * .2], [sx + c * l * .6 + s * b, s * l * .6 - c * b - t * size * .2]]
        w.relief(surface, tints[i % tints.length], f.map(([u, v]) => [u * side, v]), size * .05, [x, y, z + i * size * .012])
      }
    },
    /** A flame, or anything that burns: tongues of light over a point. */
    flame([x, y, z], size, tints = [palette.glow, palette.spark]) {
      for (let i = 0; i < 5; i++) {
        const a = i * 2.4, r = i ? size * .26 : 0, h = size * (i ? .55 + .12 * (i % 3) : 1.05)
        w.gem('light', tints[i % tints.length], [x + Math.cos(a) * r, y + h * .5, z + Math.sin(a) * r], [size * .17, h * .6, size * .17], Math.cos(a) * -.25)
      }
    },
    /** Chain links from one point to another, sagging. */
    chain(tint, from, to, sag = .3, link = .1) {
      const n = Math.max(3, Math.round(Math.hypot(to[0] - from[0], to[1] - from[1], to[2] - from[2]) * 1.15 / (link * (lean ? 2.1 : 1.6))))
      const on = t => [0, 1, 2].map(k => from[k] + (to[k] - from[k]) * t - (k === 1 ? Math.sin(t * Math.PI) * sag : 0))
      for (let i = 0; i < n; i++) {
        const c = on((i + .5) / n), a = on(i / n), b = on((i + 1) / n), g = new THREE.TorusGeometry(link, link * .27, 4, full(8, 6)); g.scale(1.25, .8, 1)
        once('brass', tint, g, c, [1, 1, 1], angles(i % 2 ? Math.PI / 2 : 0, 0, Math.atan2(b[1] - a[1], Math.hypot(b[0] - a[0], b[2] - a[2]) * Math.sign(b[0] - a[0] || 1))))
      }
    },
    /** Puffs of cloud, or of leaves, in a heap about a point. */
    puffs(surface, tints, [x, y, z], [sx, sy, sz], count = 9, seed = 3) {
      const roll = dice(seed)
      for (let i = 0; i < full(count, Math.ceil(count * .7)); i++) {
        const a = roll() * TAU, r = Math.sqrt(roll()), q = .28 + roll() * .3
        w.ball(surface, tints[i % tints.length], [x + Math.cos(a) * r * sx, y + (roll() - .4) * sy, z + Math.sin(a) * r * sz], [q * sx, q * Math.min(sx, sy * 1.3), q * Math.min(sx, sz * 1.6)], .8)
      }
    },
    /** All parts, one mesh a surface, added to root. Returns what throws them away again. */
    finish(root) {
      const materials = {
        marble: {roughness: .85}, brass: {roughness: .42, metalness: .23}, bark: {roughness: .92}, leaf: {roughness: .55, side: THREE.DoubleSide},
      }
      const meshes = []
      for (const [surface, batch] of bins) {
        const g = new THREE.BufferGeometry()
        for (const [key, from] of [['position', 'vertices'], ['normal', 'normals'], ['color', 'colors']]) g.setAttribute(key, new THREE.Float32BufferAttribute(batch[from], 3))
        g.setIndex(batch.indices); g.computeBoundingSphere()
        const mesh = new THREE.Mesh(g, surface === 'light' ? new THREE.MeshBasicMaterial({vertexColors: true, toneMapped: false}) : new THREE.MeshStandardMaterial({vertexColors: true, ...materials[surface]}))
        mesh.name = `${name} ${surface}`; root.add(mesh); meshes.push(mesh)
      }
      bins.clear()
      for (const g of Object.values(primitives)) g.dispose()
      return () => { for (const mesh of meshes.splice(0)) { root.remove(mesh); mesh.geometry.dispose(); mesh.material.dispose() } }
    },
  }
  return w
}

/** The line under an arch, left to right, over an opening of half width h: spring is where it leaves the piers. */
export function arch(kind, h, spring, rise, n = 12) {
  const line = f => Array.from({length: n + 1}, (_, i) => { const [x, y] = f(i / n); return [x * h, spring + y * rise] })
  const mirror = f => line(t => { const s = t < .5 ? t * 2 : 2 - t * 2, [x, y] = f(s); return [t < .5 ? x : -x, y] })
  switch (kind) {
    case 'pointed': { const c = .7, top = Math.sqrt((1 + c) ** 2 - c * c), end = Math.acos(c / (1 + c)); return mirror(s => [c - (1 + c) * Math.cos(end * s), (1 + c) * Math.sin(end * s) / top]) }
    case 'ogee': return mirror(s => { const q = 1 - s; return [-(q ** 3 + 3 * q * q * s * 1.02 + 3 * q * s * s * .16), 3 * q * q * s * .62 + 3 * q * s * s * .6 + s ** 3] })
    case 'horseshoe': return line(t => { const a = Math.PI + .55 - t * (Math.PI + 1.1); return [Math.cos(a), Math.sin(a)] })
    case 'foils': return line(t => { const a = Math.PI * (1 - t), q = 1 - .13 * (1 - Math.abs(Math.sin(a * 5))); return [Math.cos(a) * q, Math.sin(a) * q] })
    case 'corbel': return mirror(s => [-(1 - Math.floor(s * 4) / 4.6), Math.ceil(s * 4 - .001) / 4])
    default: return line(t => [-Math.cos(Math.PI * t), Math.sin(Math.PI * t)])
  }
}

// Small words the styles are written in.
export const ring = (n, build) => { for (let i = 0; i < n; i++) build(i / n * TAU, i) }
export const line = (w, surface, tint, points, width) => { for (let i = 1; i < points.length; i++) w.rod(surface, tint, points[i - 1], points[i], width) }
export const boxes = (w, surface, tint, list) => { for (const [position, dimensions, turn] of list) w.block(surface, tint, position, dimensions, turn) }
export const disc = (w, tint, position, r, sides = 28) => {
  const n = w.full(sides, 14)
  w.relief('light', tint, Array.from({length: n}, (_, i) => [Math.cos(i / n * TAU) * r, Math.sin(i / n * TAU) * r]), .02, position)
}
