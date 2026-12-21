// A perspective chart of the supplied navigation nodes. The host supplies the
// labels, camera, tree backdrop and hit targets.
const TAU = Math.PI * 2
const DISTANCE = 10.5
const CHART_ASPECT = 1.70
const HALF_FOV_TANGENT = Math.tan(Math.PI / 12)
// Half-extents of the unit chart square at the canonical camera, in world units.
export const CHART_HALF = Object.freeze({x: DISTANCE * HALF_FOV_TANGENT * CHART_ASPECT, y: DISTANCE * HALF_FOV_TANGENT})
const PALETTE = [0x66e7da, 0xf19493, 0xa99cf9, 0xf4be70, 0x90c4fa, 0xeab5f2]
const BRASS = 0xd0965a
const GOLD = 0xffce86
const CREAM = 0xffdfad
const VIOLET = 0xb695dc

function phases(id) {
  let value = 0
  for (const char of id) value = (Math.imul(value, 33) + char.charCodeAt(0)) >>> 0
  return value
}

export function createOrrery(THREE, nodes) {
  const root = new THREE.Group()
  root.name = 'World Tree orrery'
  const anchors = Object.create(null)
  const positions = [], colors = [], indices = [], jewels = []
  const steelKey = new THREE.Vector3(0.27, 0.72, 0.61).normalize()
  const color = new THREE.Color()

  // Tube surfaces are shaded in the batch so the chart can sit above any
  // backdrop with no scene light or bloom. Their depth still projects normally.
  function pipe(curve, width, tint, segments = 20, sides = 6) {
    const tube = new THREE.TubeGeometry(curve, segments, width, sides)
    const offset = positions.length / 3
    const {position, normal} = tube.attributes
    color.set(tint)
    for (let i = 0; i < position.count; i++) {
      positions.push(position.getX(i), position.getY(i), position.getZ(i))
      const light = normal.getX(i) * steelKey.x + normal.getY(i) * steelKey.y + normal.getZ(i) * steelKey.z
      const facet = 0.26 + 0.73 * Math.max(0, light)
      colors.push(color.r * facet, color.g * facet, color.b * facet)
    }
    for (const index of tube.index.array) indices.push(offset + index)
    tube.dispose()
  }

  function ornament(at, size, tint, tilt = 0, stretch = 1) {
    jewels.push({at, size, tint, tilt, stretch})
  }

  function orbital(center, radius, rotation, tint, width, start = 0, end = TAU) {
    const points = Array.from({length: 19}, (_, i) => {
      const a = start + (end - start) * i / 18
      return new THREE.Vector3(Math.cos(a) * radius, Math.sin(a) * radius, 0)
        .applyEuler(rotation).add(center)
    })
    pipe(new THREE.CatmullRomCurve3(points), width, tint, 34)
  }

  const hub = new THREE.Vector3(0, 0, 0.18)
  orbital(hub, 0.47, new THREE.Euler(0.13, 0.33, 0.12), GOLD, 0.023)
  orbital(hub, 0.53, new THREE.Euler(0.62, -0.37, -0.38), BRASS, 0.020)
  orbital(hub, 0.60, new THREE.Euler(1.02, 0.52, -0.43), GOLD, 0.016, 0.4, 5.85)
  ornament(hub, 0.224, 0xffc975, 0.1, 1.24)
  ornament(new THREE.Vector3(0.022, 0.088, 0.337), 0.073, 0xffedc4, 0.1, 0.93)
  for (let i = 0; i < 10; i++) {
    const angle = i * TAU / 10
    const point = new THREE.Vector3(Math.cos(angle) * 0.62, Math.sin(angle) * 0.62, -0.15 + (i % 3) * 0.16)
    ornament(point, i % 3 === 0 ? 0.051 : 0.027, i % 3 === 0 ? CREAM : 0xc39882, angle, 1.18)
  }

  const vertexRange = [], jewelRange = []   // per node, for prune/grow
  for (const {id, point: [x, y], slots, fan = 1} of nodes) {
    const v0 = positions.length / 3, j0 = jewels.length
    const seed = phases(id)
    const tint = PALETTE[seed % PALETTE.length]
    // Compensate for each gem's depth so the canonical camera recovers the
    // supplied (x,y) point. Camera orbit then exposes the real parallax.
    const z = ((seed % 9) - 4) * 0.115
    const halfHeight = (DISTANCE - z) * HALF_FOV_TANGENT
    const at = new THREE.Vector3((2 * x - 1) * halfHeight * CHART_ASPECT, (1 - 2 * y) * halfHeight, z)
    anchors[id] = at
    const outward = new THREE.Vector3(at.x, at.y, 0).normalize()
    const tangent = new THREE.Vector3(-outward.y, outward.x, 0)
    const distance = Math.hypot(at.x, at.y)
    const primary = !id.startsWith('slot:')
    const bend = (seed % 2 ? 1 : -1) * (primary ? 0.42 + distance * 0.26 : 0.25 + distance * 0.12)
    const stem = new THREE.CubicBezierCurve3(
      hub.clone().addScaledVector(outward, 0.34),
      outward.clone().multiplyScalar(distance * 0.38).addScaledVector(tangent, bend).setZ(0.89 + z * 0.32),
      outward.clone().multiplyScalar(distance * 0.64).addScaledVector(tangent, bend * (primary ? 0.26 : -0.75))
        .setZ(-0.46 + z),
      at,
    )
    pipe(stem, 0.029, GOLD, 32)
    // A hand-wound pair of copper and lavender threads wraps the brass route.
    for (const thread of [-1, 1]) {
      const wire = stem.getPoints(25).map((p, i) => {
        const t = i / 25
        const a = (t * 1.36 + 0.25) * TAU * thread + seed % 6
        const envelope = Math.sin(Math.PI * t) * (0.046 + t * 0.14)
        return p.addScaledVector(tangent, Math.cos(a) * envelope).setZ(p.z + Math.sin(a) * envelope)
      })
      pipe(new THREE.CatmullRomCurve3(wire), thread > 0 ? 0.016 : 0.012, thread > 0 ? BRASS : VIOLET, 38, 5)
    }
    for (const t of [0.28, 0.53, 0.75]) {
      ornament(stem.getPoint(t).addScaledVector(tangent, 0.075).add(new THREE.Vector3(0, 0, 0.04)),
        0.043 + t * 0.013, t > 0.7 ? tint : CREAM, bend, 1.36)
    }

    const azimuth = Math.atan2(outward.y, outward.x)
    orbital(at, 0.34, new THREE.Euler(0.31, -0.40, azimuth), GOLD, 0.019)
    orbital(at, 0.415, new THREE.Euler(-0.31, 0.45, azimuth), BRASS, 0.016, 0.25, 4.8)
    orbital(at, 0.287, new THREE.Euler(0.57, -0.19, azimuth), tint, 0.017, 0.16, 3.44)
    ornament(at, 0.172, tint, azimuth * 0.19, 1.26)
    ornament(at.clone().add(new THREE.Vector3(0.035, 0.06, 0.13)), 0.045, CREAM, azimuth, 0.91)
    for (const side of [-1, 1]) {
      const pin = at.clone().addScaledVector(tangent, 0.34 * side)
      ornament(pin, 0.063, side > 0 ? tint : GOLD, azimuth, 1.31)
    }

    // A visible satellite for each subdestination. The curved fan opens toward
    // the outside where it has clear space away from the central routes.
    for (let i = 0; i < slots.length; i++) {
      // The layout's overflow rule: children past the ring cap form a second,
      // outer ring. Without ring fields every slot is one fan, as before.
      const ring = slots[i].ring ?? 0, size = slots[i].ringSize ?? slots.length, k = slots[i].ringIndex ?? i
      const offset = k - (size - 1) / 2
      // `fan` (<1 in a crowded region view) pulls the fan in toward its node (lift only).
      const spread = size === 1 ? 0 : offset * Math.min(0.28, 0.95 / (size - 1))
      const lift = 0.3 + (0.22 + 0.18 * Math.cos(offset * 0.74) + ring * 0.34) * fan
      const tip = at.clone().addScaledVector(outward, lift).addScaledVector(tangent, spread)
      tip.z += (i % 2 ? 0.20 : -0.11) + offset * 0.095
      const contact = at.clone().addScaledVector(outward, 0.17).addScaledVector(tangent, spread * 0.30)
      const curl = tip.clone().lerp(contact, 0.45).addScaledVector(tangent, spread * 0.44)
      curl.z += 0.18
      pipe(new THREE.QuadraticBezierCurve3(contact, curl, tip), 0.013, i % 2 ? VIOLET : BRASS, 12, 5)
      ornament(tip, 0.055 + (i % 3) * 0.007, i % 2 ? tint : CREAM, azimuth + offset * 0.17, 1.30)
    }
    vertexRange.push([v0, positions.length / 3]); jewelRange.push([j0, jewels.length])
  }

  const metalGeometry = new THREE.BufferGeometry()
  const positionAttr = new THREE.Float32BufferAttribute(positions, 3)
  positionAttr.setUsage(THREE.DynamicDrawUsage)
  const basePositions = Float32Array.from(positions)
  metalGeometry.setAttribute('position', positionAttr)
  metalGeometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3))
  metalGeometry.setIndex(indices)
  const metal = new THREE.Mesh(metalGeometry, new THREE.MeshBasicMaterial({vertexColors: true, toneMapped: false}))
  metal.name = 'Filigree paths'
  root.add(metal)

  const gems = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 0),
    new THREE.MeshBasicMaterial({toneMapped: false}), jewels.length)
  gems.name = 'Cut stars'
  const geom = gems.geometry
  // Facet tint multiplies the per-instance pigment. A set of dark and lit faces
  // gives each icosahedron a crisp cut-gem silhouette, even in coarse glyphs.
  const facets = []
  for (let i = 0; i < geom.attributes.normal.count; i += 3) {
    const n = new THREE.Vector3().fromBufferAttribute(geom.attributes.normal, i)
    const level = 0.20 + 0.80 * Math.max(0, n.dot(steelKey))
    for (let j = 0; j < 3; j++) facets.push(level, level, level)
  }
  geom.setAttribute('color', new THREE.Float32BufferAttribute(facets, 3))
  gems.material.vertexColors = true
  const stamp = new THREE.Object3D()
  // Jewel i at factor f: its position and size shrink toward the hub.
  function stampJewel(i, f) {
    const {at, size, tilt, stretch} = jewels[i]
    stamp.position.copy(at).sub(hub).multiplyScalar(f).add(hub)
    stamp.rotation.set(0.31, 0.41, tilt)
    stamp.scale.set(size * f, size * stretch * f, size * f)
    stamp.updateMatrix()
    gems.setMatrixAt(i, stamp.matrix)
  }
  gems.instanceMatrix.setUsage(THREE.DynamicDrawUsage)
  for (const [i, {tint}] of jewels.entries()) {
    stampJewel(i, 1)
    gems.setColorAt(i, color.set(tint))
  }
  gems.computeBoundingSphere()
  root.add(gems)

  // Prune/grow: factors[id] in [0,1] pulls that node's whole branch (route,
  // threads, orbitals, satellites, gems) toward the hub; 1 or no map is rest.
  // Only a node whose factor changed is rewritten. Returns the largest factor
  // (0 means the chart is empty and the caller may skip drawing it).
  const level = nodes.map(() => 1)
  function setFactors(factors) {
    const pos = positionAttr.array
    let metalDirty = false, gemDirty = false, top = 0
    for (const [n, {id}] of nodes.entries()) {
      const f = factors ? (factors[id] ?? 1) : 1
      top = Math.max(top, f)
      if (f === level[n]) continue
      level[n] = f
      const [a, b] = vertexRange[n]
      for (let v = a * 3, end = b * 3; v < end; v += 3) {
        pos[v] = hub.x + (basePositions[v] - hub.x) * f
        pos[v + 1] = hub.y + (basePositions[v + 1] - hub.y) * f
        pos[v + 2] = hub.z + (basePositions[v + 2] - hub.z) * f
      }
      metalDirty = true
      const [c, d] = jewelRange[n]
      for (let j = c; j < d; j++) stampJewel(j, f)
      if (d > c) gemDirty = true
    }
    if (metalDirty) positionAttr.needsUpdate = true
    if (gemDirty) gems.instanceMatrix.needsUpdate = true
    return nodes.length ? top : 1
  }

  let disposed = false
  return {
    root, anchors, setFactors, ids: nodes.map(n => n.id),
    levels: () => Object.fromEntries(nodes.map(({id}, n) => [id, level[n]])),   // what setFactors last applied
    dispose() {
      if (disposed) return
      disposed = true
      gems.dispose()
      for (const mesh of [metal, gems]) {
        mesh.geometry.dispose()
        mesh.material.dispose()
      }
      root.clear()
      root.removeFromParent()
    },
  }
}
