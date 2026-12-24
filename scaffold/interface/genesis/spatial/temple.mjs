// Original geometry for the Home Room. Three is supplied by the caller's pinned build.
const TAU = Math.PI * 2

// Each room is static. Preserve the normals and indices of the source shapes while
// combining them into one draw per surface type. There are no textures or loaders.
function makeWorkshop(THREE, root, lean) {
  const surfaces = {
    marble: new THREE.MeshStandardMaterial({vertexColors: true, roughness: 0.85}),
    brass: new THREE.MeshStandardMaterial({vertexColors: true, roughness: 0.42, metalness: 0.23}),
    bark: new THREE.MeshStandardMaterial({vertexColors: true, roughness: 0.92}),
    leaf: new THREE.MeshStandardMaterial({vertexColors: true, roughness: 0.55, side: THREE.DoubleSide}),
    light: new THREE.MeshBasicMaterial({vertexColors: true, toneMapped: false}),
  }
  const bins = new Map()
  const matrix = new THREE.Matrix4()
  const normalMatrix = new THREE.Matrix3()
  const place = new THREE.Vector3()
  const scale = new THREE.Vector3()
  const normal = new THREE.Vector3()
  const point = new THREE.Vector3()
  const rotation = new THREE.Quaternion()
  const up = new THREE.Vector3(0, 1, 0)
  const noRotation = new THREE.Quaternion()
  const color = new THREE.Color()
  const euler = new THREE.Euler()
  const primitives = {
    block: new THREE.BoxGeometry(),
    jewel: new THREE.OctahedronGeometry(1),
    pearl: new THREE.IcosahedronGeometry(1, 0),
    pillar: new THREE.CylinderGeometry(1, 1, 1, lean ? 5 : 8, 1, true),
  }

  function coordinates(values) {
    return new THREE.Vector3(...values)
  }

  function append(surface, tint, geometry, position = [0, 0, 0], dimensions = [1, 1, 1], orientation = noRotation) {
    if (!bins.has(surface)) bins.set(surface, {vertices: [], normals: [], colors: [], indices: []})
    const batch = bins.get(surface)
    const offset = batch.vertices.length / 3
    const {position: positions, normal: normals} = geometry.attributes
    place.set(...position)
    scale.set(...dimensions)
    matrix.compose(place, orientation, scale)
    normalMatrix.getNormalMatrix(matrix)
    color.set(tint)
    for (let i = 0; i < positions.count; i++) {
      point.fromBufferAttribute(positions, i).applyMatrix4(matrix)
      normal.fromBufferAttribute(normals, i).applyNormalMatrix(normalMatrix)
      batch.vertices.push(point.x, point.y, point.z)
      batch.normals.push(normal.x, normal.y, normal.z)
      batch.colors.push(color.r, color.g, color.b)
    }
    if (geometry.index) {
      for (const index of geometry.index.array) batch.indices.push(offset + index)
    } else {
      for (let i = 0; i < positions.count; i++) batch.indices.push(offset + i)
    }
  }

  function ephemeral(surface, tint, geometry, position, dimensions, orientation) {
    append(surface, tint, geometry, position, dimensions, orientation)
    geometry.dispose()
  }

  function angles(rx, ry, rz) {
    return rotation.setFromEuler(euler.set(rx, ry, rz))
  }

  function block(surface, tint, position, dimensions, turn = 0) {
    append(surface, tint, primitives.block, position, dimensions, angles(0, turn, 0))
  }

  function gem(surface, tint, position, dimensions, tilt = 0) {
    append(surface, tint, primitives.jewel, position, dimensions, angles(0, 0.24, tilt))
  }

  function pearl(surface, tint, position, dimensions) {
    append(surface, tint, primitives.pearl, position, dimensions)
  }

  function rod(surface, tint, from, to, width) {
    const start = coordinates(from)
    const delta = coordinates(to).sub(start)
    const length = delta.length()
    if (length < 1e-5) return
    const middle = start.addScaledVector(delta, 0.5).toArray()
    rotation.setFromUnitVectors(up, delta.divideScalar(length))
    append(surface, tint, primitives.pillar, middle, [width, length, width], rotation)
  }

  function column(surface, tint, position, profile, sides = 24, dimensions) {
    const lathe = new THREE.LatheGeometry(profile.map(values => new THREE.Vector2(...values)), sides)
    ephemeral(surface, tint, lathe, position, dimensions)
  }

  function sweep(surface, tint, path, startRadius, endRadius = startRadius, segments = 16, sides = 6) {
    const curve = new THREE.CatmullRomCurve3(path.map(coordinates))
    const frames = curve.computeFrenetFrames(segments, false)
    const vertices = []
    const normals = []
    const indices = []
    for (let i = 0; i <= segments; i++) {
      const t = i / segments
      const p = curve.getPointAt(t)
      const radius = startRadius * (1 - t) + endRadius * t
      for (let j = 0; j < sides; j++) {
        const angle = TAU * j / sides
        normal.copy(frames.normals[i]).multiplyScalar(Math.cos(angle))
          .addScaledVector(frames.binormals[i], Math.sin(angle))
        vertices.push(p.x + radius * normal.x, p.y + radius * normal.y, p.z + radius * normal.z)
        normals.push(normal.x, normal.y, normal.z)
        if (i === 0) continue
        const next = i * sides + (j + 1) % sides
        const current = i * sides + j
        indices.push(current - sides, next - sides, current, next - sides, next, current)
      }
    }
    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3))
    geometry.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3))
    geometry.setIndex(indices)
    ephemeral(surface, tint, geometry)
  }

  function arc(surface, tint, center, radius, width, start = 0, end = TAU, turn = [0, 0, 0]) {
    const detail = Math.min(1, 0.22 + radius * 1.1)
    const segs = Math.max(6, Math.ceil((lean ? 24 : 38) * detail * (end - start) / TAU))
    const geometry = new THREE.TorusGeometry(1, width / radius, lean ? 4 : 6, segs, end - start)
    geometry.rotateZ(start)
    ephemeral(surface, tint, geometry, center, [radius, radius, radius], angles(...turn))
  }

  function panel(surface, tint, vertices, indices) {
    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices.flat(), 3))
    geometry.setIndex(indices)
    geometry.computeVertexNormals()
    ephemeral(surface, tint, geometry)
  }

  function relief(surface, tint, points, depth, position = [0, 0, 0], turn = [0, 0, 0]) {
    const shape = new THREE.Shape(points.map(([x, y]) => new THREE.Vector2(x, y)))
    const geometry = new THREE.ExtrudeGeometry(shape, {depth, bevelEnabled: false})
    ephemeral(surface, tint, geometry, position, [1, 1, 1], angles(...turn))
  }

  function finish() {
    const meshes = []
    for (const [surface, batch] of bins) {
      const geometry = new THREE.BufferGeometry()
      geometry.setAttribute('position', new THREE.Float32BufferAttribute(batch.vertices, 3))
      geometry.setAttribute('normal', new THREE.Float32BufferAttribute(batch.normals, 3))
      geometry.setAttribute('color', new THREE.Float32BufferAttribute(batch.colors, 3))
      geometry.setIndex(batch.indices)
      geometry.computeBoundingSphere()
      const mesh = new THREE.Mesh(geometry, surfaces[surface])
      mesh.name = `Observatory ${surface}`
      root.add(mesh)
      meshes.push(mesh)
    }
    for (const geometry of Object.values(primitives)) geometry.dispose()
    return () => {
      for (const mesh of meshes) {
        root.remove(mesh)
        mesh.geometry.dispose()
      }
      for (const material of Object.values(surfaces)) material.dispose()
    }
  }

  return {block, gem, pearl, rod, column, sweep, arc, panel, relief, finish}
}

function seededRandom() {
  let state = 73
  return () => {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0
    return state / 4294967296
  }
}

function floor(w, lean) {
  const {column, arc, block, rod, gem, panel} = w
  const floorCenter = [0, 0, -1.21]
  const horizontal = [-Math.PI / 2, 0, 0]
  column('marble', 0x211a3e, floorCenter, [
    [0, -0.29], [5.95, -0.29], [6.02, -0.21], [6.02, -0.10],
    [5.86, -0.10], [5.86, 0.012], [0, 0.012],
  ], 64, [1, 1, 0.92])
  column('brass', 0x7f5937, floorCenter, [[6.022, -0.20], [6.022, -0.169]], 64, [1, 1, 0.92])
  column('brass', 0x87614d, floorCenter, [[5.865, -0.063], [5.865, -0.035]], 64, [1, 1, 0.92])
  const tiles = [0x2a2446, 0x211d38, 0x2d2641, 0x231d39, 0x27243e, 0x302747]
  const n = lean ? 28 : 40
  const breaks = [0, 1.21, 2.50, 3.67, 4.80, 5.83]
  const polar = (r, a) => [r * Math.cos(a), 0.018, floorCenter[2] + r * Math.sin(a) * 0.92]
  for (let row = 0; row < breaks.length - 1; row++) {
    for (let i = 0; i < n; i++) {
      const a = TAU * (i + (row % 2) * 0.5) / n
      const b = a + TAU / n
      const r = breaks[row] + 0.009, s = breaks[row + 1] - 0.009
      panel('marble', tiles[(i * 17 + row * 31 + ((i / 4) | 0)) % tiles.length], [
        polar(r, a + 0.002), polar(r, b - 0.002), polar(s, b - 0.002), polar(s, a + 0.002),
      ], [0, 1, 2, 0, 2, 3])
    }
  }

  const inlay = [0.16, 0.042, 0.05]
  arc('brass', 0xac784e, inlay, 3.57, 0.022, 0, TAU, horizontal)
  arc('brass', 0x765655, inlay, 3.69, 0.016, 0, TAU, horizontal)
  for (let i = 0; i < 44; i++) {
    const a = i * TAU / 44
    const x = inlay[0] + 3.62 * Math.cos(a)
    const z = inlay[2] + 3.62 * Math.sin(a)
    block('brass', i % 4 === 0 ? 0xe0a16c : 0x9a694e, [x, 0.029, z], [0.10, 0.012, 0.052], -a)
    if (i % 4 === 0) gem('light', 0xb38156, [x, 0.041, z], [0.034, 0.012, 0.027], a)
  }
  for (const x of [-4.55, 4.55]) {
    const path = [[x, 0.04, 2.6], [x * 0.90, 0.04, 1.4], [x * 0.84, 0.04, 1.4],
      [x * 0.78, 0.04, 0.6], [x * 0.84, 0.04, 0.6], [x * 0.76, 0.04, -0.3]]
    for (let i = 1; i < path.length; i++) rod('brass', 0xb57952, path[i - 1], path[i], 0.018)
    gem('light', 0xb6834a, path.at(-1), [0.06, 0.021, 0.06])
  }
}

function architecture(w, lean) {
  const {column, block, gem, rod, panel, arc, sweep} = w
  const stone = 0x423850
  const edge = 0xae7853
  const upper = [
    [-6.00, -1.55], [-5.18, -3.25], [-3.73, -4.82], [-1.63, -5.54],
    [0.83, -5.60], [3.15, -5.02], [4.89, -3.70], [5.92, -1.76],
  ]
  const shaft = [
    [0.27, 0.68], [0.27, 0.74], [0.22, 0.77], [0.23, 0.87], [0.21, 1.09],
    [0.172, 3.33], [0.19, 3.44], [0.235, 3.48], [0.235, 3.52],
  ]
  for (const [x, z] of upper) {
    block('marble', 0x443355, [x, 0.15, z], [0.72, 0.28, 0.72], 0.12)
    column('marble', 0x59415c, [x, 0, z], [
      [0, 0.28], [0.37, 0.28], [0.37, 0.35], [0.32, 0.37], [0.31, 0.57],
      [0.33, 0.59], [0.33, 0.65], [0.26, 0.68],
    ], 16)
    column('brass', edge, [x, 0, z], [[0.375, 0.315], [0.375, 0.343]], 16)
    column('marble', stone, [x, 0, z], shaft, lean ? 10 : 16)
    column('marble', 0x6b4f68, [x, 0, z], [
      [0.236, 3.49], [0.232, 3.55], [0.27, 3.56], [0.29, 3.72], [0.34, 3.76],
    ], 16)
    block('marble', 0x684e66, [x, 3.83, z], [0.66, 0.15, 0.58])
    block('brass', edge, [x, 3.83, z], [0.691, 0.028, 0.613])
    column('brass', edge, [x, 0, z], [[0.24, 3.503], [0.24, 3.540]], 18)
    for (let i = 0; i < (lean ? 7 : 11); i++) {
      const a = i / (lean ? 7 : 11) * TAU
      const sx = Math.cos(a), sz = Math.sin(a)
      rod('marble', 0x221a34, [x + sx * 0.224, 0.9, z + sz * 0.224],
        [x + sx * 0.178, 3.37, z + sz * 0.178], 0.016)
    }
    for (const side of [-1, 1]) {
      arc('brass', 0x956a50, [x + side * 0.184, 3.72, z + 0.268], 0.09, 0.026)
      gem('brass', 0xba8a61, [x + side * 0.184, 3.72, z + 0.283], [0.046, 0.053, 0.043])
    }
    gem('brass', 0x9a6754, [x, 0.48, z + 0.319], [0.10, 0.085, 0.032])
  }

  for (let bay = 1; bay < upper.length; bay++) {
    const [ax, az] = upper[bay - 1]
    const [bx, bz] = upper[bay]
    const span = Math.hypot(bx - ax, bz - az)
    const ux = (bx - ax) / span, uz = (bz - az) / span
    const cx = (ax + bx) * 0.5, cz = (az + bz) * 0.5
    const spring = 3.88, rise = 0.97
    const archPoint = (a, thick, depth) => [
      cx + ux * Math.cos(a) * (span / 2 + thick) - uz * depth,
      spring + Math.sin(a) * (rise + thick),
      cz + uz * Math.cos(a) * (span / 2 + thick) + ux * depth,
    ]
    const count = lean ? 9 : 13
    for (let i = 0; i < count; i++) {
      const a = i * Math.PI / count + 0.009
      const b = (i + 1) * Math.PI / count - 0.009
      const coords = []
      for (const depth of [0.16, -0.16]) {
        coords.push(archPoint(a, -0.07, depth), archPoint(b, -0.07, depth),
          archPoint(b, 0.16, depth), archPoint(a, 0.16, depth))
      }
      panel('marble', i === (count >> 1) ? 0x805d72 : i % 2 ? 0x59405f : 0x674d68, coords,
        [0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4,
          3, 7, 6, 3, 6, 2, 1, 2, 6, 1, 6, 5, 0, 4, 7, 0, 7, 3])
      for (const outer of [-0.073, 0.11]) {
        rod('brass', outer < 0 ? 0xcd9863 : 0x875d65,
          archPoint(a - 0.011, outer, 0.182), archPoint(b + 0.011, outer, 0.182), 0.023)
      }
    }
    gem('brass', 0xd29a63, archPoint(Math.PI / 2, 0.04, 0.208), [0.096, 0.12, 0.041])
    const turn = -Math.atan2(uz, ux)
    for (const [y, height, depth, tint] of [
      [5.18, 0.27, 0.32, 0x523854],
      [5.04, 0.07, 0.44, 0x6d4d68],
      [5.33, 0.075, 0.47, 0x785368],
    ]) {
      block('marble', tint, [cx, y, cz], [span + 0.04, height, depth], turn)
    }
    rod('brass', edge, [ax, 5.294, az + 0.21], [bx, 5.294, bz + 0.21], 0.021)
    // Brass meander fitted into the lintel. The interiors of the arches stay open.
    const steps = 5
    for (let i = 0; i < steps; i++) {
      const meander = [[0, 0], [0.76, 0], [0.76, 0.135], [0.27, 0.135],
        [0.27, 0.057], [0.54, 0.057]]
      const points = meander.map(([dx, dy]) => {
        const t = (i + dx) / steps
        return [ax + (bx - ax) * t - uz * 0.184, 5.115 + dy, az + (bz - az) * t + ux * 0.184]
      })
      for (let j = 1; j < points.length; j++) rod('brass', edge, points[j - 1], points[j], 0.015)
    }
  }

  // The entrance piers sit near the lens, clear of the actor and of the display.
  for (const side of [-1, 1]) {
    const x = side * 4.57, z = 0.62
    column('marble', 0x3b2b4d, [x, 0, z], [
      [0, 0], [0.37, 0], [0.37, 0.13], [0.29, 0.19], [0.30, 0.67],
      [0.26, 0.76], [0.22, 4.55], [0.28, 4.63], [0.36, 4.66],
    ], 12)
    for (const height of [0.18, 0.72, 2.57, 3.49, 4.63]) {
      column('brass', 0x90624b, [x, height, z], [[0.282, -0.016], [0.282, 0.017]], 14)
    }
    for (let i = -1; i <= 1; i++) {
      rod('brass', 0x715065, [x + i * 0.09, 0.77, z + 0.23],
        [x + i * 0.09, 4.55, z + 0.215], 0.016)
    }
    const lx = x - side * 0.34, lz = z + 0.16
    sweep('brass', 0x97634f, [[x, 3.49, lz], [x - side * 0.21, 3.54, lz],
      [lx, 3.50, lz], [lx, 3.38, lz]], 0.034, 0.022, 12)
    lantern(w, lx, 2.83, lz, 0.83, 3.39)
    const frame = [[x, 4.63, z], [x - side * 0.15, 4.82, z], [x - side * 0.37, 5.02, z - 0.05],
      [x - side * 0.58, 5.19, z - 0.14], [x - side * 0.82, 5.32, z - 0.22],
      [x - side * 1.11, 5.56, z - 0.31], [x - side * 1.62, 5.79, z - 0.43]]
    sweep('marble', 0x443052, frame, 0.16, 0.18, 18, 8)
    sweep('brass', 0xb78158, frame.map(([a, b, c]) => [a - side * 0.06, b - 0.052, c + 0.151]),
      0.019, 0.024, 16)
  }
  lantern(w, -4.45, 2.64, -3.89, 0.96, 4.77)
  lantern(w, 5.06, 2.78, -3.21, 0.96, 4.62)
}

function lantern(w, x, y, z, size, suspendY) {
  const {column, gem, rod, arc} = w
  const center = [x, y, z]
  const scale = [size, size, size]
  const gold = 0xa97147
  column('brass', gold, center, [
    [0, -0.29], [0.13, -0.23], [0.15, -0.12], [0.19, -0.08], [0.17, -0.02],
    [0.154, -0.02], [0.147, -0.07], [0.12, -0.097], [0, -0.102],
  ], 12, scale)
  column('brass', gold, center, [
    [0, 0.25], [0.13, 0.20], [0.17, 0.125], [0.183, 0.085],
    [0.152, 0.085], [0.136, 0.12], [0, 0.13],
  ], 12, scale)
  for (let i = 0; i < 8; i++) {
    const a = i * TAU / 8
    const sx = Math.cos(a), sz = Math.sin(a)
    rod('brass', 0xb58359, [x + sx * 0.162 * size, y - 0.065 * size, z + sz * 0.162 * size],
      [x + sx * 0.158 * size, y + 0.13 * size, z + sz * 0.158 * size], 0.014 * size)
  }
  gem('light', 0xfabe69, [x, y + 0.029 * size, z], [0.116 * size, 0.16 * size, 0.116 * size])
  gem('light', 0xffe7a3, [x, y + 0.037 * size, z + 0.041 * size], [0.071 * size, 0.109 * size, 0.070 * size])
  gem('brass', gold, [x, y + 0.277 * size, z], [0.038 * size, 0.053 * size, 0.036 * size])
  const start = y + size * 0.32
  rod('brass', 0x79596d, [x, start, z], [x, suspendY, z], 0.015)
  const links = Math.ceil((suspendY - start) / 0.105)
  for (let i = 0; i < links; i++) {
    arc('brass', i % 3 === 0 ? 0xc08b5b : 0x946359, [x, start + (suspendY - start) * (i + 0.5) / links, z],
      0.044, 0.011, 0, TAU, [0, i % 2 ? 1.27 : 0.14, 0])
  }
}

function sundial(w, lean) {
  const {arc, rod, gem} = w
  const center = [0.72, 3.21, -0.93]
  arc('brass', 0x925f79, center, 1.49, 0.026)
  arc('brass', 0xab7454, center, 1.56, 0.022)
  arc('brass', 0xa87659, center, 1.64, 0.026, 0.19, 2.60, [0.04, -0.18, 0])
  arc('brass', 0xb37d5c, center, 1.64, 0.027, 3.59, 5.83, [0.04, -0.18, 0])
  arc('brass', 0x9d694f, center, 1.37, 0.019, 3.38, 4.29, [0.13, 0.21, 0.07])
  arc('brass', 0x9d694f, center, 1.37, 0.019, 0.21, 1.00, [0.13, 0.21, 0.07])
  const marks = lean ? 24 : 48
  for (let i = 0; i < marks; i++) {
    const a = i * TAU / marks
    const major = i % (marks / 8) === 0
    const [sx, sy] = [Math.cos(a), Math.sin(a)]
    rod('brass', major ? 0xc28c5e : 0x92605c,
      [center[0] + sx * 1.49, center[1] + sy * 1.49, center[2]],
      [center[0] + sx * 1.55, center[1] + sy * 1.55, center[2]], major ? 0.021 : 0.011)
    if (major) {
      gem('light', 0xdead75, [center[0] + sx * 1.60, center[1] + sy * 1.60, center[2]],
        [0.043, 0.06, 0.027], a)
    }
  }
  gem('brass', 0xa67760, [center[0], 4.93, center[2]], [0.124, 0.15, 0.053])
  gem('light', 0xf6c889, [center[0], 4.93, center[2] + 0.042], [0.056, 0.073, 0.031])

  // Celestial diagrams are inscribed as small suspended beads and brass threads.
  // Keep the open spaces so twilight shows through the instrument.
  const diagrams = [
    [[-1.24, 0.42], [-0.91, 0.50], [-0.73, 0.83], [-0.47, 0.67], [-0.39, 1.07]],
    [[0.54, 0.78], [0.80, 0.92], [1.17, 0.61], [1.08, 0.25], [0.79, 0.05], [0.58, 0.32], [0.80, 0.92]],
    [[-1.23, -0.43], [-1.03, -0.62], [-0.76, -0.62], [-0.54, -0.99], [-0.27, -1.17]],
    [[0.30, -1.12], [0.72, -0.91], [0.91, -0.64], [1.23, -0.53], [1.03, -0.91], [0.72, -0.91]],
  ]
  for (const [i, diagram] of diagrams.entries()) {
    const positions = diagram.map(([x, y]) => [center[0] + x, center[1] + y, center[2] + 0.035 * x])
    for (let j = 1; j < positions.length; j++) rod('brass', 0x8f655d, positions[j - 1], positions[j], 0.012)
    for (const [j, point] of positions.entries()) {
      const r = (i + j) % 3 === 0 ? 0.046 : 0.025
      gem('light', r > 0.03 ? 0xeec790 : 0xb497b2, point, [r, r * 1.23, r * 0.54], j * 0.6)
    }
  }
}

function worktable(w, lean) {
  const {column, rod, arc, gem, block} = w
  const p = [0.68, 0, 0.20]
  const horizontal = [-Math.PI / 2, 0, 0]
  column('marble', 0x342943, p, [
    [0, 0.019], [0.62, 0.019], [0.66, 0.089], [0.66, 0.153], [0.48, 0.191],
    [0.397, 0.25], [0.332, 0.43], [0.311, 0.73], [0.38, 0.89], [0.58, 0.98],
    [1.10, 1.032], [1.25, 1.099], [1.28, 1.151], [1.28, 1.227], [1.24, 1.271], [0, 1.271],
  ], lean ? 32 : 48)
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

function bookToken(w) {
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

function worldTree(w, lean) {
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

function propPedestal(w, x, z) {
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

export const PEDESTAL_TOP = 1.36
const relics = {
  poseidon: 'Trident',
  daedalus: 'Winged calipers',
  hermes: 'Caduceus',
  athena: 'Owl shield',
  hephaestus: 'Hammer and anvil',
  apollo: 'Lyre',
  hera: 'Royal diadem',
  loki: 'Prism shards',
}

function divineRelic(w, god, x, z) {
  const {rod, relief, gem, arc, sweep, block, pearl} = w
  const y = PEDESTAL_TOP
  const p = (dx, dy, dz = 0) => [x + dx, y + dy, z + dz]
  const bronze = 0xad7853, gold = 0xd1a265, lit = 0xf6cd83, dark = 0x5c3a50
  const tubed = (tint, path, width, tip = width) => sweep('brass', tint, path.map(v => p(...v)), width, tip, 16)
  const cast = (tint, points, depth = 0.065, pos = p(0, 0), material = 'brass') => (
    relief(material, tint, points, depth, pos)
  )
  function wing(side, baseY, baseZ, scale = 1) {
    const feather = (points, tint, depth, lift = 0) => cast(tint,
      points.map(([dx, dy]) => [side * scale * dx, scale * dy]), depth, p(0, baseY, baseZ + lift))
    feather([[0.075, -0.02], [0.26, 0.17], [0.59, 0.25], [0.68, 0.35],
      [0.60, 0.13], [0.47, 0.005], [0.20, -0.09]], bronze, 0.044)
    for (let i = 0; i < 6; i++) {
      const a = i / 6
      const tip = 0.70 - 0.22 * a
      const end = 0.37 - 0.51 * a
      feather([[0.16 + 0.10 * a, 0.025 - a * 0.042], [0.34 + 0.09 * a, 0.105 - a * 0.105],
        [tip, end], [tip - 0.076, end - 0.135], [0.38, -0.01 - a * 0.116]],
      i % 2 ? bronze : gold, 0.033, 0.043 + i * 0.002)
    }
  }

  switch (god) {
    case 'poseidon': {
      const sea = 0x87ddc3
      rod('brass', bronze, p(-0.075, 0.035), p(0, 1.77), 0.058)
      rod('brass', gold, p(-0.038, 0.25, 0.025), p(0.004, 1.28, 0.025), 0.037)
      rod('light', sea, p(-0.044, 0.29, 0.06), p(0.003, 1.22, 0.06), 0.022)
      for (const side of [-1, 1]) {
        tubed(gold, [[0, 1.12, 0.006], [side * 0.15, 1.24, 0.01],
          [side * 0.32, 1.34, 0.015], [side * 0.40, 1.48, 0.017], [side * 0.402, 1.73, 0.027]],
        0.051, 0.040)
        tubed(0xa5a669, [[side * 0.087, 1.27, 0.066], [side * 0.25, 1.36, 0.066],
          [side * 0.39, 1.48, 0.065], [side * 0.402, 1.69, 0.061]], 0.024, 0.019)
        cast(gold, [[-0.088, 0], [0.08, 0], [0.048, 0.075], [0, 0.25], [-0.043, 0.085]],
          0.075, p(side * 0.402, 1.674))
        gem('light', sea, p(side * 0.402, 1.785, 0.068), [0.033, 0.087, 0.027])
      }
      cast(gold, [[-0.103, 0], [0.103, 0], [0.056, 0.10], [0, 0.315], [-0.055, 0.1]],
        0.085, p(0, 1.757))
      gem('light', sea, p(0, 1.915, 0.080), [0.034, 0.114, 0.024])
      gem('light', lit, p(0, 1.194, 0.092), [0.077, 0.115, 0.052])
      for (let i = 0; i < 7; i++) {
        const h = 0.065 + i * 0.079
        arc('brass', gold, p(-0.075 + h * 0.04, h), 0.071, 0.011, 0, TAU, [1.49, 0.12, 0])
      }
      return p(0, 1.60, 0.08)
    }
    case 'daedalus': {
      arc('brass', 0x92695c, p(0, 1.06, -0.15), 0.59, 0.033, 0.38, Math.PI * 1.88)
      for (const side of [-1, 1]) {
        tubed(dark, [[side * 0.15, 0.012, -0.09], [side * 0.22, 0.14, -0.09], [side * 0.31, 0.37, -0.015]], 0.036)
        wing(side, 1.38, 0.025, 0.86)
        cast(gold, [[side * 0.045, 1.56], [side * 0.14, 1.61], [side * 0.32, 0.98],
          [side * 0.37, 0.29], [side * 0.22, 0.38], [side * 0.19, 0.94]], 0.1)
        rod('brass', dark, p(side * 0.155, 1.41, 0.122), p(side * 0.275, 0.88, 0.121), 0.023)
        gem('light', lit, p(side * 0.345, 0.37, 0.062), [0.043, 0.09, 0.039])
      }
      rod('brass', bronze, p(-0.34, 0.79), p(0.34, 0.79), 0.036)
      arc('brass', gold, p(0, 1.56, 0.055), 0.156, 0.048, 0, TAU)
      pearl('light', 0xa9d8e2, p(0, 1.55, 0.122), [0.087, 0.088, 0.057])
      gem('brass', gold, p(0, 1.79, 0.078), [0.068, 0.118, 0.047])
      return p(0, 1.31, 0.13)
    }
    case 'hermes': {
      rod('brass', bronze, p(0, 0.035), p(0, 1.84), 0.058)
      rod('light', 0xd39d5e, p(0, 0.26, 0.05), p(0, 1.66, 0.05), 0.024)
      wing(-1, 1.55, 0.025)
      wing(1, 1.55, 0.025)
      for (const side of [-1, 1]) {
        const path = Array.from({length: 21}, (_, i) => {
          const t = i / 20, a = t * TAU * 1.21
          const radius = 0.075 + t * 0.22
          return p(side * Math.sin(a) * radius, 0.33 + t * 1.12,
            side * Math.cos(a) * radius * 0.64 + 0.046)
        })
        sweep('brass', side < 0 ? 0x9c9f9d : gold, path, 0.022, 0.056, 26)
        const [px, py, pz] = path.at(-1)
        pearl('brass', side < 0 ? 0xb4c1b7 : lit, [px, py + 0.056, pz], [0.074, 0.055, 0.044])
        gem('light', lit, [px + side * 0.034, py + 0.067, pz + 0.039], [0.020, 0.015, 0.012])
      }
      gem('brass', gold, p(0, 1.90, 0.009), [0.123, 0.15, 0.103])
      gem('light', 0xf6dca0, p(0, 1.902, 0.106), [0.066, 0.094, 0.040])
      return p(0, 1.59, 0.12)
    }
    case 'athena': {
      const shield = [[-0.58, 1.56], [-0.48, 1.68], [-0.23, 1.74], [0, 1.83], [0.23, 1.74],
        [0.48, 1.68], [0.58, 1.56], [0.51, 0.97], [0.35, 0.68], [0, 0.38], [-0.35, 0.68], [-0.51, 0.97]]
      cast(gold, shield, 0.155)
      cast(0x464875, shield.map(([x, y]) => [x * 0.87, 1.12 + (y - 1.12) * 0.89]), 0.065, p(0, 0, 0.155))
      for (const side of [-1, 1]) {
        tubed(dark, [[side * 0.20, 0.015, -0.05], [side * 0.13, 0.30, -0.09], [side * 0.19, 0.75, -0.01]], 0.057)
        cast(bronze, [[0, 0.67], [side * 0.25, 0.84], [side * 0.35, 1.12], [side * 0.21, 1.08],
          [side * 0.09, 0.98], [side * 0.08, 1.13]], 0.048, p(0, 0, 0.218))
        cast(gold, [[0, 1.26], [side * 0.27, 1.55], [side * 0.39, 1.59],
          [side * 0.34, 1.29], [side * 0.18, 1.12]], 0.065, p(0, 0, 0.229))
        arc('brass', dark, p(side * 0.16, 1.32, 0.301), 0.091, 0.033)
        gem('light', lit, p(side * 0.16, 1.32, 0.312), [0.065, 0.057, 0.030])
      }
      gem('brass', gold, p(0, 1.125, 0.39), [0.067, 0.133, 0.077])
      for (const [dx, dy] of shield) gem('light', 0xb98058, p(dx * 0.935, 1.12 + (dy - 1.12) * 0.946, 0.162),
        [0.027, 0.029, 0.023])
      return p(0, 1.33, 0.31)
    }
    case 'hephaestus': {
      cast(0x795b70, [
        [-0.68, 0.55], [-0.51, 0.61], [0.53, 0.61], [0.53, 0.46],
        [0.25, 0.43], [0.125, 0.34], [0.12, 0.22], [0.30, 0.13],
        [0.30, 0.04], [-0.32, 0.04], [-0.32, 0.13], [-0.13, 0.22], [-0.13, 0.35], [-0.39, 0.42],
      ], 0.28, p(0, 0, -0.17))
      block('brass', bronze, p(0.07, 0.61, -0.03), [0.90, 0.066, 0.33])
      rod('brass', dark, p(-0.21, 0.44, 0.15), p(0.20, 1.72, 0.15), 0.073)
      rod('brass', gold, p(0.046, 1.20, 0.176), p(0.20, 1.69, 0.176), 0.064)
      for (let i = 0; i < 6; i++) {
        const t = i / 6
        arc('brass', bronze, p(-0.18 + t * 0.19, 0.53 + t * 0.57, 0.15), 0.077, 0.017, 0, TAU,
          [1.57, 0, -0.31])
      }
      cast(gold, [[-0.23, 1.59], [-0.17, 1.80], [0.056, 1.85], [0.54, 1.64],
        [0.57, 1.40], [0.48, 1.35], [0.14, 1.47], [0.05, 1.55]], 0.235, p(0, 0, 0.003))
      cast(0x704a62, [[-0.18, 1.61], [-0.14, 1.76], [0.05, 1.805], [0.47, 1.63],
        [0.48, 1.42], [0.15, 1.50], [0.05, 1.57]], 0.032, p(0, 0, 0.24))
      gem('light', 0xf2a077, p(0.204, 1.639, 0.285), [0.083, 0.082, 0.025], 0.39)
      gem('light', 0xf5b178, p(-0.34, 0.82, 0.08), [0.041, 0.058, 0.034])
      gem('light', 0xde8d62, p(-0.055, 0.776, 0.17), [0.030, 0.038, 0.023])
      return p(0.16, 1.52, 0.25)
    }
    case 'apollo': {
      const amber = 0xe8bb73
      block('brass', dark, p(0, 0.076), [0.43, 0.14, 0.21])
      cast(bronze, [[-0.32, 0.25], [-0.22, 0.14], [0, 0.095], [0.22, 0.14], [0.32, 0.25],
        [0.38, 0.46], [0.25, 0.58], [0, 0.51], [-0.25, 0.58], [-0.38, 0.46]], 0.15)
      cast(0x855061, [[-0.30, 0.28], [-0.17, 0.20], [0, 0.16], [0.17, 0.20], [0.30, 0.28],
        [0.33, 0.42], [0.20, 0.51], [0, 0.46], [-0.20, 0.51], [-0.33, 0.42]], 0.04, p(0, 0, 0.15))
      for (const side of [-1, 1]) {
        tubed(gold, [[side * 0.18, 0.24, 0.017], [side * 0.38, 0.51, 0.029],
          [side * 0.49, 0.84, 0.029], [side * 0.47, 1.12, 0.025],
          [side * 0.30, 1.37, 0.02], [side * 0.35, 1.61, 0.026],
          [side * 0.54, 1.74, 0.029]], 0.074, 0.04)
        gem('brass', amber, p(side * 0.55, 1.77, 0.032), [0.10, 0.12, 0.074], side * -0.28)
        gem('light', lit, p(side * 0.55, 1.768, 0.090), [0.039, 0.063, 0.025], side * -0.28)
      }
      rod('brass', gold, p(-0.42, 1.50, 0.095), p(0.42, 1.50, 0.095), 0.047)
      rod('brass', gold, p(-0.245, 0.43, 0.19), p(0.245, 0.43, 0.19), 0.039)
      for (let i = -2; i <= 2; i++) {
        rod('light', i % 2 ? 0xdbab64 : 0xefc986, p(i * 0.086, 0.44, 0.208),
          p(i * 0.111, 1.50, 0.153), 0.012)
      }
      arc('brass', bronze, p(0, 1.80, -0.075), 0.141, 0.024)
      gem('light', lit, p(0, 1.80, -0.079), [0.081, 0.094, 0.034])
      return p(0, 1.36, 0.18)
    }
    case 'hera': {
      const violet = 0x8a5bd0, teal = 0x5cc2ae
      block('brass', 0x4b2c63, p(0, 0.10, 0), [0.92, 0.19, 0.62])
      for (const sx of [-1, 1]) for (const sz of [-1, 1]) gem('brass', gold, p(sx * 0.46, 0.09, sz * 0.31), [0.07, 0.11, 0.07])
      for (const [h, width] of [[0.25, 0.05], [0.44, 0.032]]) arc('brass', gold, p(0, h, 0), 0.40, width, 0, TAU, [Math.PI / 2, 0, 0])
      for (let i = 0; i < 9; i++) {
        const a = Math.PI / 2 + i * TAU / 9, dx = Math.cos(a) * 0.40, dz = Math.sin(a) * 0.40
        const tall = i ? 0.55 - 0.15 * (i % 2) : 0.98        // the front point carries the great stone
        rod('brass', gold, p(dx, 0.25, dz), p(dx * 1.12, 0.40 + tall, dz * 1.12), 0.040)
        gem('light', i % 2 ? teal : violet, p(dx * 1.03, 0.345, dz * 1.03), [0.052, 0.066, 0.052])
        gem('brass', lit, p(dx * 1.12, 0.45 + tall, dz * 1.12), [0.055, 0.085, 0.055])
      }
      gem('light', violet, p(0, 0.86, 0.45), [0.11, 0.18, 0.07])
      // Three peacock feathers fan out behind it.
      for (const side of [-1, 0, 1]) {
        tubed(0x4f8f78, [[side * 0.10, 0.28, -0.24], [side * 0.27, 0.95, -0.27], [side * 0.46, 1.52, -0.25]], 0.028, 0.017)
        gem('brass', 0x3f8a6d, p(side * 0.48, 1.62, -0.25), [0.17, 0.25, 0.04], side * -0.3)
        gem('light', teal, p(side * 0.48, 1.62, -0.205), [0.095, 0.13, 0.03], side * -0.3)
        gem('light', violet, p(side * 0.48, 1.60, -0.175), [0.048, 0.068, 0.02], side * -0.3)
      }
      return p(0, 1.02, 0.2)
    }
    case 'loki': {
      const crystal = 0xa678f5, pale = 0xd9c4ff, silver = 0x9b97b4
      for (const side of [-1, 1]) tubed(silver, [[side * 0.34, 0.02, 0.05], [side * 0.27, 0.20, 0.03], [side * 0.08, 0.32, 0]], 0.045, 0.026)
      arc('brass', silver, p(0, 0.34, 0), 0.12, 0.030, 0, TAU, [Math.PI / 2, 0, 0])
      gem('light', crystal, p(0, 1.08, 0), [0.20, 0.72, 0.15])
      gem('light', pale, p(0, 1.10, 0.10), [0.07, 0.48, 0.06])
      // Shards hang around the great one, none of them touching.
      for (let i = 0; i < 9; i++) {
        const a = i * 2.4, r = 0.40 + 0.05 * (i % 3), size = 0.75 + 0.25 * (i % 4)
        gem('light', i % 2 ? crystal : pale, p(Math.cos(a) * r, 0.42 + i * 0.165, Math.sin(a) * r * 0.62), [0.055 * size, 0.145 * size, 0.045 * size], Math.cos(a) * -0.42)
      }
      return p(0, 1.18, 0.16)
    }
  }
}

function roomLights(THREE, root) {
  const ambient = new THREE.HemisphereLight(0xffddd4, 0x534879, 0.98)
  const key = new THREE.DirectionalLight(0xffd4aa, 2.18)
  key.position.set(3.5, 6.6, 6)
  const fill = new THREE.DirectionalLight(0x9da6ff, 0.90)
  fill.position.set(-4.1, 4.3, 3.8)
  const blueHour = new THREE.DirectionalLight(0xa38fff, 1.49)
  blueHour.position.set(1.1, 5.1, -6.2)
  const candlelight = new THREE.PointLight(0xffb46f, 4.1, 4.2)
  candlelight.position.set(1.56, 2.7, 1.68)
  // Warm footlight and a lilac rim separate the guide's hands and robe
  // from the darker arcade without bleaching the central tree.
  const portrait = new THREE.PointLight(0xffe0b6, 11.2, 4.3)
  portrait.position.set(-2.84, 3.24, 3.02)
  const rim = new THREE.PointLight(0xbfa1ff, 8.6, 3.35)
  rim.position.set(-3.37, 3.23, 0.12)
  root.add(ambient, key, fill, blueHour, candlelight, portrait, rim)
}

/**
 * Build a self-contained local room. The host owns the backdrop, guide and camera.
 * With a 30-degree vertical FOV, place the camera near (0, 3.5, 10.5) and aim
 * it at (0, 2.8, 0). The guide can occupy x=-3.9..-1.1 at z=1.1.
 */
export function createTemple(THREE, {god = 'poseidon', lean = false} = {}) {
  const root = new THREE.Group()
  root.name = 'Twilight rotunda'
  const w = makeWorkshop(THREE, root, lean)
  floor(w, lean)
  architecture(w, lean)
  sundial(w, lean)
  worktable(w, lean)
  bookToken(w)
  worldTree(w, lean)
  const propX = 3.11, propZ = 0.43
  propPedestal(w, propX, propZ)
  // A guide without a sculpted relic gets an empty pedestal: space.mjs stands a copy of his own item on it.
  const carved = Object.hasOwn(relics, god)
  const relicFocus = carved ? divineRelic(w, god, propX, propZ) : [propX, PEDESTAL_TOP + 0.85, propZ + 0.1]
  root.userData.relic = carved ? relics[god] : null
  roomLights(THREE, root)
  const disposeSurfaces = w.finish()
  let disposed = false
  return {
    root,
    pedestal: [propX, PEDESTAL_TOP, propZ],
    anchors: {
      tree: new THREE.Vector3(0.74, 3.12, 0.37),
      book: new THREE.Vector3(0.10, 1.43, 1.10),
      prop: new THREE.Vector3(...relicFocus),
    },
    dispose() {
      if (disposed) return
      disposed = true
      disposeSurfaces()
      root.clear()
      root.removeFromParent()
    },
  }
}
