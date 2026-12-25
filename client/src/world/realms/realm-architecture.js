// Level 1 Realm Enclosed Architecture, Instanced Mythological Pillars, Grounded Blueprint Props,
// Cached Procedural PBR Floors, Camera Sightline Occlusion Culling, and Flickering Practical Lights.
// - All 12 pillars render via InstancedMesh (4-5 draw calls total) and hide cleanly when blocking camera sightline.
// - Max 1 shadow-casting practical light per realm keeps frame time smooth on mid-range GPUs.
// - Ground props are validated against all 7 real job-slab bodies + 1.1m front step-stone zones.
import {getRealmConfig} from './realm-config.js'
import {createProceduralFloorPBR, buildProceduralProp} from './procedural-pbr.js'

const TAU = Math.PI * 2
export const COLUMN_COUNT = 12
export const COLUMN_RADIUS = 8.3
export const COLUMN_HEIGHT = 6.4
export const SLAB_COUNT = 7

/** Exact world-space centers of the 7 job slabs and their front step-stone zones (matching realm.js). */
export function getJobSlabFootprints() {
  const spread = i => (i % 2 ? 1 : -1) * (0.42 + Math.floor(i / 2) * 0.36)
  const list = []
  for (let i = 0; i < SLAB_COUNT; i++) {
    const a = Math.PI - spread(i)
    const sx = Math.sin(a) * 5.0
    const sz = Math.cos(a) * 5.0
    // Step stones project ~1.1m in front of the slab toward the origin
    const nx = -Math.sin(a)
    const nz = -Math.cos(a)
    list.push({
      index: i,
      angle: a,
      body: [sx, sz],
      bodyRadius: 1.05,
      steps: [sx + nx * 0.72, sz + nz * 0.72],
      stepsRadius: 0.92,
    })
  }
  return list
}

const SLAB_FOOTPRINTS = getJobSlabFootprints()

export function propHitsAnySlab(x, z, propRadius = 0.58) {
  for (const s of SLAB_FOOTPRINTS) {
    if (Math.hypot(x - s.body[0], z - s.body[1]) < s.bodyRadius + propRadius) return s.index
    if (Math.hypot(x - s.steps[0], z - s.steps[1]) < s.stepsRadius + propRadius) return s.index
  }
  return -1
}

/**
 * Keep Blueprint props clear of ALL 7 job-slab bodies and front step-stone zones (I1),
 * while linking elevated props (e.g. lantern on table) to their support prop cleanly (M6).
 */
export function resolveSafePropPositions(props = []) {
  const resolved = []
  for (let i = 0; i < props.length; i++) {
    const p = props[i]
    let [x, y, z] = p.position
    let dx = 0, dz = 0
    let supportIndex = -1
    const propR = Math.min(0.85, 0.48 * (p.scale ?? 1.0))

    if (y > 0.1) {
      // Find closest preceding ground prop within 0.85m horizontal radius
      let bestDist = 0.85
      for (let j = 0; j < resolved.length; j++) {
        const cand = resolved[j]
        if (cand.position[1] > 0.1) continue
        const d = Math.hypot(x - cand.position[0], z - cand.position[2])
        if (d < bestDist) {
          bestDist = d
          supportIndex = j
        }
      }
      if (supportIndex >= 0) {
        dx = resolved[supportIndex].shift[0]
        dz = resolved[supportIndex].shift[1]
        x += dx
        z += dz
      }
    } else if (propHitsAnySlab(x, z, propR) >= 0) {
      const r = Math.hypot(x, z)
      const dirX = r > 1e-4 ? x / r : 1
      const dirZ = r > 1e-4 ? z / r : 0
      // Try tucking inward first for inner props (e.g. lanterns flanking origin), else push cleanly outside slab ring
      const candidates = r <= 3.9 ? [2.55, 6.55, 6.85] : [6.55, 6.85, 2.55]
      for (const targetR of candidates) {
        const cx = dirX * targetR
        const cz = dirZ * targetR
        if (propHitsAnySlab(cx, cz, propR) < 0) {
          dx = cx - x
          dz = cz - z
          x = cx
          z = cz
          break
        }
      }
    }
    resolved.push({
      ...p,
      propIndex: i,
      supportIndex,
      resolvedPosition: [x, y, z],
      shift: [dx, dz],
    })
  }
  return resolved
}

/**
 * Pure sightline occlusion predicate: returns true if pillar (px, pz) lies close to the
 * horizontal camera-to-target segment and would block the view into the chamber (B2).
 */
export function isPillarOccludingSightline(px, pz, camX, camZ, targetX = 0, targetZ = 0, clearance = 1.45) {
  const camR = Math.hypot(camX - targetX, camZ - targetZ)
  if (camR < 6.4) return false
  // Catch camera sitting right beside/inside a pillar capital box (half-diagonal ~0.98m)
  if (Math.hypot(px - camX, pz - camZ) < 1.55) return true
  const vx = targetX - camX
  const vz = targetZ - camZ
  const lenSq = vx * vx + vz * vz
  if (lenSq < 1e-4) return false
  const t = ((px - camX) * vx + (pz - camZ) * vz) / lenSq
  if (t <= -0.05 || t >= 0.90) return false
  const clampedT = Math.max(0, t)
  const closestX = camX + vx * clampedT
  const closestZ = camZ + vz * clampedT
  return Math.hypot(px - closestX, pz - closestZ) < clearance
}

/**
 * Pure vertical sightline occlusion predicate: returns true when the camera rises high enough
 * that the front-facing ceiling cornice (y >= 6.24) or ribs cross the sightline to the god/slabs (B4).
 */
export function isCeilingOccludingSightline(camPos, targetPos) {
  if (!camPos) return false
  const cy = camPos.y
  if (cy >= 5.95) return true
  const tx = targetPos?.x ?? 0
  const tz = targetPos?.z ?? 0
  const camR = Math.hypot(camPos.x - tx, camPos.z - tz)
  if (camR <= 8.0) return false
  // Check where the sightline from camera to god crown (y = 2.8) crosses the cornice ring (r = 8.3)
  const frac = (camR - 8.3) / camR
  const yAtCornice = cy + (2.8 - cy) * Math.max(0, frac)
  return yAtCornice >= 5.95
}

function buildMythologicalPillars(THREE, pillarStyle, {trackGeo, trackMat, lean, godAccent}) {
  const group = new THREE.Group()
  group.name = `pillars-${pillarStyle}`
  const seg = n => (lean ? Math.max(6, Math.floor(n * 0.6)) : n)
  const mat = opts => trackMat(new THREE.MeshStandardMaterial(opts))

  const stone = mat({color: '#888396', roughness: 0.78, metalness: 0.1})
  const timber = mat({color: '#765239', roughness: 0.82, metalness: 0.08})
  const iron = mat({color: '#525b6e', roughness: 0.44, metalness: 0.72})
  const basalt = mat({color: '#4c3a46', roughness: 0.84, metalness: 0.12})
  const marble = mat({color: '#e2dbd0', roughness: 0.32, metalness: 0.08})
  const darkMarble = mat({color: '#4b4057', roughness: 0.28, metalness: 0.16})
  const gold = mat({color: '#ecc062', roughness: 0.26, metalness: 0.84})
  const accentGlow = mat({
    color: godAccent,
    emissive: godAccent,
    emissiveIntensity: 1.9,
    roughness: 0.22,
  })

  // Part specifications built as InstancedMesh (4-5 draw calls total across all 12 pillars)
  const parts = []
  if (pillarStyle === 'norse_timber_runestone') {
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.36, 0.44, COLUMN_HEIGHT, seg(10))), mat: timber, y: COLUMN_HEIGHT * 0.5, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.12, 0.75, 1.12)), mat: stone, y: 0.32, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.36, 0.44, 1.36)), mat: timber, y: COLUMN_HEIGHT + 0.2, rotX: 0})
    parts.push({geo: trackGeo(new THREE.TorusGeometry(0.42, 0.045, 6, seg(12))), mat: iron, y: 1.8, rotX: Math.PI / 2})
    parts.push({geo: trackGeo(new THREE.TorusGeometry(0.42, 0.045, 6, seg(12))), mat: iron, y: 4.6, rotX: Math.PI / 2})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(0.18, 0.42, 1.16)), mat: accentGlow, y: 0.42, rotX: 0})
  } else if (pillarStyle === 'iron_buttress') {
    parts.push({geo: trackGeo(new THREE.BoxGeometry(0.56, COLUMN_HEIGHT, 0.56)), mat: iron, y: COLUMN_HEIGHT * 0.5, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.08, 0.65, 1.08)), mat: iron, y: 0.32, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.32, 0.48, 1.32)), mat: iron, y: COLUMN_HEIGHT + 0.2, rotX: 0})
    parts.push({geo: trackGeo(new THREE.TorusGeometry(0.46, 0.055, 6, 8)), mat: gold, y: 1.8, rotX: Math.PI / 2})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(0.82, COLUMN_HEIGHT * 0.86, 0.18)), mat: iron, y: COLUMN_HEIGHT * 0.5, rotX: 0})
  } else if (pillarStyle === 'basalt_spire') {
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.34, 0.48, COLUMN_HEIGHT, 6)), mat: basalt, y: COLUMN_HEIGHT * 0.5, rotX: 0})
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.58, 0.68, 0.8, 6)), mat: basalt, y: 0.32, rotX: 0})
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.68, 0.4, 0.55, 6)), mat: basalt, y: COLUMN_HEIGHT + 0.2, rotX: 0})
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.39, 0.44, 0.28, 6)), mat: accentGlow, y: 1.4, rotX: 0})
  } else if (pillarStyle === 'doric_marble') {
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.38, 0.46, COLUMN_HEIGHT, seg(16))), mat: marble, y: COLUMN_HEIGHT * 0.5, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.16, 0.42, 1.16)), mat: marble, y: 0.32, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.38, 0.36, 1.38)), mat: marble, y: COLUMN_HEIGHT + 0.2, rotX: 0})
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.54, 0.4, 0.24, seg(16))), mat: gold, y: COLUMN_HEIGHT - 0.08, rotX: 0})
  } else if (pillarStyle === 'riveted_girder') {
    parts.push({geo: trackGeo(new THREE.BoxGeometry(0.48, COLUMN_HEIGHT, 0.48)), mat: iron, y: COLUMN_HEIGHT * 0.5, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.1, 0.5, 1.1)), mat: iron, y: 0.32, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.36, 0.42, 1.36)), mat: iron, y: COLUMN_HEIGHT + 0.2, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(0.76, 0.2, 0.76)), mat: gold, y: 1.8, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(0.64, 0.12, 0.64)), mat: accentGlow, y: 3.2, rotX: 0})
  } else {
    // fluted_gold_marble
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.36, 0.44, COLUMN_HEIGHT, seg(16))), mat: darkMarble, y: COLUMN_HEIGHT * 0.5, rotX: 0})
    parts.push({geo: trackGeo(new THREE.CylinderGeometry(0.58, 0.64, 0.45, seg(14))), mat: gold, y: 0.32, rotX: 0})
    parts.push({geo: trackGeo(new THREE.BoxGeometry(1.34, 0.38, 1.34)), mat: gold, y: COLUMN_HEIGHT + 0.2, rotX: 0})
    parts.push({geo: trackGeo(new THREE.TorusGeometry(0.42, 0.045, 6, seg(14))), mat: gold, y: 1.8, rotX: Math.PI / 2})
    parts.push({geo: trackGeo(new THREE.TorusGeometry(0.42, 0.045, 6, seg(14))), mat: gold, y: 4.6, rotX: Math.PI / 2})
  }

  const positions = []
  for (let i = 0; i < COLUMN_COUNT; i++) {
    const a = (i / COLUMN_COUNT) * TAU + 0.26
    positions.push({index: i, angle: a, x: Math.sin(a) * COLUMN_RADIUS, z: Math.cos(a) * COLUMN_RADIUS})
  }

  const dummy = new THREE.Object3D()
  const hiddenMat = new THREE.Matrix4().makeScale(0, 0, 0)
  const instancedEntries = parts.map((part, pIdx) => {
    const inst = new THREE.InstancedMesh(part.geo, part.mat, COLUMN_COUNT)
    inst.name = `pillar-inst-${pIdx}`
    inst.castShadow = !lean
    inst.receiveShadow = !lean
    inst.frustumCulled = false
    const baseMatrices = []
    for (let i = 0; i < COLUMN_COUNT; i++) {
      const p = positions[i]
      dummy.position.set(p.x, part.y, p.z)
      dummy.rotation.set(part.rotX, p.angle, 0, 'YXZ')
      dummy.scale.set(1, 1, 1)
      dummy.updateMatrix()
      baseMatrices.push(dummy.matrix.clone())
      inst.setMatrixAt(i, dummy.matrix)
    }
    inst.instanceMatrix.needsUpdate = true
    group.add(inst)
    return {inst, baseMatrices}
  })

  let lastMask = 0
  function applyOcclusion(camPos, targetPos) {
    if (!camPos) return lastMask
    const tx = targetPos?.x ?? 0
    const tz = targetPos?.z ?? 0
    let mask = 0
    for (let i = 0; i < COLUMN_COUNT; i++) {
      const p = positions[i]
      if (isPillarOccludingSightline(p.x, p.z, camPos.x, camPos.z, tx, tz)) {
        mask |= (1 << i)
      }
    }
    if (mask === lastMask) return mask
    lastMask = mask
    for (const {inst, baseMatrices} of instancedEntries) {
      for (let i = 0; i < COLUMN_COUNT; i++) {
        inst.setMatrixAt(i, (mask & (1 << i)) ? hiddenMat : baseMatrices[i])
      }
      inst.instanceMatrix.needsUpdate = true
    }
    return mask
  }

  return {
    group,
    positions,
    instancedMeshes: instancedEntries.map(e => e.inst),
    applyOcclusion,
    getOccludedMask: () => lastMask,
    disposeInstanced() {
      for (const {inst} of instancedEntries) inst.dispose()
    },
  }
}

function buildEnclosedCeiling(THREE, ceilingType, {trackGeo, trackMat, lean, accentColor}) {
  const group = new THREE.Group()
  group.name = `ceiling-${ceilingType}`
  const seg = n => (lean ? Math.max(8, Math.floor(n * 0.6)) : n)
  const mat = opts => trackMat(new THREE.MeshStandardMaterial(opts))

  // BackSide outer shell ensures overview/high-pitch cameras looking down never clip or occlude the chamber.
  const shellMat = (color, roughness = 0.88, metalness = 0.08) =>
    mat({color, roughness, metalness, side: THREE.BackSide})

  const add = (geo, material, pos = [0, 0, 0], rot = [0, 0, 0], scl = [1, 1, 1]) => {
    const m = new THREE.Mesh(trackGeo(geo), material)
    m.position.set(pos[0], pos[1], pos[2])
    m.rotation.set(rot[0], rot[1], rot[2])
    m.scale.set(scl[0], scl[1], scl[2])
    m.receiveShadow = !lean
    group.add(m)
    return m
  }

  const ceilingY = 6.58
  const radius = 9.45

  // Perimeter cornice ring linking all 12 column capitals
  const corniceMat = mat({color: '#5c5868', roughness: 0.72, metalness: 0.28})
  add(new THREE.TorusGeometry(COLUMN_RADIUS, 0.34, 6, seg(28)), corniceMat, [0, ceilingY, 0], [Math.PI / 2, 0, 0])

  if (ceilingType === 'timber_vault') {
    const timber = mat({color: '#6d4c34', roughness: 0.82, metalness: 0.08})
    const iron = mat({color: '#4b5366', roughness: 0.48, metalness: 0.72})
    add(new THREE.SphereGeometry(radius, seg(20), seg(10), 0, TAU, 0, Math.PI * 0.44), shellMat('#2a201b', 0.9), [0, ceilingY - 0.1, 0], [0, 0, 0], [1, 0.46, 1])
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI
      add(new THREE.TorusGeometry(COLUMN_RADIUS, 0.2, 6, seg(18), Math.PI), timber, [0, ceilingY, 0], [0, a, 0], [1, 0.44, 1])
    }
    add(new THREE.TorusGeometry(1.6, 0.15, 6, seg(16)), iron, [0, ceilingY + 3.65, 0], [Math.PI / 2, 0, 0])
  } else if (ceilingType === 'iron_arch') {
    const iron = mat({color: '#464f62', roughness: 0.46, metalness: 0.76})
    const ember = mat({color: accentColor, emissive: accentColor, emissiveIntensity: 1.75, roughness: 0.26})
    add(new THREE.SphereGeometry(radius, seg(18), seg(10), 0, TAU, 0, Math.PI * 0.45), shellMat('#1b1d2a', 0.82, 0.32), [0, ceilingY - 0.1, 0], [0, 0, 0], [1, 0.42, 1])
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI
      add(new THREE.TorusGeometry(COLUMN_RADIUS, 0.24, 6, seg(16), Math.PI), iron, [0, ceilingY, 0], [0, a, 0], [1, 0.40, 1])
    }
    add(new THREE.TorusGeometry(2.4, 0.17, 6, seg(12)), iron, [0, ceilingY + 3.1, 0], [Math.PI / 2, 0, 0])
    add(new THREE.TorusGeometry(2.15, 0.06, 5, seg(12)), ember, [0, ceilingY + 3.05, 0], [Math.PI / 2, 0, 0])
  } else if (ceilingType === 'basalt_cave') {
    const basalt = mat({color: '#46333e', roughness: 0.9, metalness: 0.08})
    const fissure = mat({color: '#ff7b29', emissive: '#ff5a1f', emissiveIntensity: 2.2, roughness: 0.25})
    add(new THREE.SphereGeometry(radius, seg(16), seg(8), 0, TAU, 0, Math.PI * 0.46), shellMat('#24141d', 0.92), [0, ceilingY - 0.1, 0], [0, 0, 0], [1, 0.48, 1])
    for (let i = 0; i < (lean ? 6 : 10); i++) {
      const a = (i / (lean ? 6 : 10)) * TAU + 0.15
      const rr = 5.4 + (i % 3) * 1.15
      add(new THREE.ConeGeometry(0.45, 1.45, 5), basalt, [Math.sin(a) * rr, ceilingY + 1.55, Math.cos(a) * rr], [Math.PI, a, 0])
    }
    add(new THREE.TorusGeometry(1.75, 0.16, 6, 7), fissure, [0, ceilingY + 3.8, -0.8], [Math.PI / 2, 0, 0])
  } else if (ceilingType === 'marble_oculus') {
    const marble = mat({color: '#ddd5c8', roughness: 0.38, metalness: 0.08})
    const gold = mat({color: '#ecc062', roughness: 0.26, metalness: 0.84})
    add(new THREE.SphereGeometry(radius, seg(22), seg(10), 0, TAU, 0.28, Math.PI * 0.36), shellMat('#464037', 0.62), [0, ceilingY - 0.2, 0], [0, 0, 0], [1, 0.48, 1])
    add(new THREE.TorusGeometry(2.55, 0.18, 6, seg(22)), gold, [0, ceilingY + 3.9, 0], [Math.PI / 2, 0, 0])
    add(new THREE.TorusGeometry(5.8, 0.14, 6, seg(22)), marble, [0, ceilingY + 2.3, 0], [Math.PI / 2, 0, 0])
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * TAU
      add(new THREE.BoxGeometry(0.18, 0.18, 5.6), marble, [Math.sin(a) * 5.4, ceilingY + 2.25, Math.cos(a) * 5.4], [0, a, 0])
    }
  } else if (ceilingType === 'celestial_dome') {
    const steel = mat({color: '#3f5375', roughness: 0.38, metalness: 0.76})
    const brass = mat({color: '#e0ad58', roughness: 0.28, metalness: 0.86})
    const glow = mat({color: '#38bdf8', emissive: '#38bdf8', emissiveIntensity: 2.1, roughness: 0.2})
    add(new THREE.SphereGeometry(radius, seg(22), seg(10), 0, TAU, 0, Math.PI * 0.46), shellMat('#131e38', 0.72, 0.4), [0, ceilingY - 0.1, 0], [0, 0, 0], [1, 0.48, 1])
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI
      add(new THREE.TorusGeometry(COLUMN_RADIUS, 0.18, 6, seg(18), Math.PI), steel, [0, ceilingY, 0], [0, a, 0], [1, 0.46, 1])
    }
    add(new THREE.TorusGeometry(4.8, 0.14, 6, seg(24)), brass, [0, ceilingY + 2.8, 0], [Math.PI / 2, 0, 0])
    add(new THREE.TorusGeometry(2.2, 0.1, 6, seg(20)), glow, [0, ceilingY + 3.9, 0], [Math.PI / 2, 0, 0])
  } else {
    // acoustic_shell
    const darkMarble = mat({color: '#463830', roughness: 0.42, metalness: 0.18})
    const gold = mat({color: '#f0c86a', roughness: 0.24, metalness: 0.86})
    add(new THREE.SphereGeometry(radius, seg(22), seg(10), 0, TAU, 0, Math.PI * 0.45), shellMat('#2a2018', 0.68), [0, ceilingY - 0.1, 0], [0, 0, 0], [1, 0.45, 1])
    for (let r = 0; r < 4; r++) {
      const rr = 2.4 + r * 1.65
      const yy = ceilingY + 3.6 - r * 0.82
      add(new THREE.TorusGeometry(rr, 0.12, 6, seg(24)), r % 2 === 0 ? gold : darkMarble, [0, yy, 0], [Math.PI / 2, 0, 0])
    }
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI
      add(new THREE.TorusGeometry(COLUMN_RADIUS, 0.14, 6, seg(16), Math.PI), gold, [0, ceilingY, 0], [0, a, 0], [1, 0.43, 1])
    }
  }

  return group
}

/**
 * Fixed-topology realm light rig (4 non-shadow PointLights + 1 shadow-casting SpotLight) owned once by realm.js.
 * Eliminates Three.js shader program recompilations across all 24 god transitions and cuts shadow passes to 1x 2D map (I5).
 */
export function createRealmLightRig(THREE, {lean = false} = {}) {
  const group = new THREE.Group()
  group.name = 'realm-fixed-light-rig'
  const pointLights = []
  for (let i = 0; i < 3; i++) {
    const p = new THREE.PointLight('#ffffff', 0, 14, 1.18)
    p.name = `realm-point-${i}`
    p.castShadow = false
    group.add(p)
    pointLights.push(p)
  }
  const heroKey = new THREE.PointLight('#e6f4ff', 0, 7.5, 1.15)
  heroKey.name = 'realm-hero-key'
  heroKey.castShadow = false
  group.add(heroKey)

  const spotLight = new THREE.SpotLight('#ffffff', 0, 22, Math.PI * 0.46, 0.68, 1.0)
  spotLight.name = 'realm-shadow-spot'
  spotLight.position.set(0, 7.2, -1.5)
  spotLight.target.position.set(0, 1.0, 0)
  if (!lean) {
    spotLight.castShadow = true
    spotLight.shadow.mapSize.set(512, 512)
    spotLight.shadow.bias = -0.0012
    spotLight.shadow.normalBias = 0.04
    spotLight.shadow.camera.near = 0.4
    spotLight.shadow.camera.far = 22
  }
  group.add(spotLight, spotLight.target)

  let disposed = false
  return {
    group,
    pointLights,
    heroKey,
    spotLight,
    dispose() {
      if (disposed) return
      disposed = true
      spotLight.shadow?.map?.dispose?.()
    },
  }
}

/**
 * Create a complete enclosed architectural + lighting + prop installation for a Level 1 Realm god.
 * When `lightRig` is passed (realm.js production path), binds into the fixed-topology rig for 0 shader recompiles (I5).
 */
export function createRealmArchitecture(THREE, godId, {lean = false, godAccent = '#8cf4ff', floorPBRCache = null, lightRig = null} = {}) {
  const config = getRealmConfig(godId)
  const group = new THREE.Group()
  group.name = `realm-architecture-${config.id}`

  const geos = []
  const mats = []
  const trackGeo = g => { geos.push(g); return g }
  const trackMat = m => { mats.push(m); return m }

  // 1. Cached offline procedural PBR floor maps (diffuse + normal + roughness)
  const floorPBR = createProceduralFloorPBR(THREE, config.floorTexturePolyHavenId, {lean, cache: floorPBRCache})

  // 2. Instanced mythological perimeter pillars at r = 8.3 with sightline occlusion hiding (B2, I5)
  const pillarKit = buildMythologicalPillars(THREE, config.pillarStyle, {
    trackGeo,
    trackMat,
    lean,
    godAccent,
  })
  group.add(pillarKit.group)

  // 3. Enclosed mythological ceiling (y >= 6.58, BackSide canopy; hides cleanly when sightline crosses cornice/ribs — B4)
  const ceiling = buildEnclosedCeiling(THREE, config.ceilingType, {
    trackGeo,
    trackMat,
    lean,
    accentColor: config.practicalLights[0]?.color ?? godAccent,
  })
  group.add(ceiling)

  // 4. Grounded Blueprint 3D props (slab-safe resolved coordinates)
  const propsGroup = new THREE.Group()
  propsGroup.name = `realm-props-${config.id}`
  const safeProps = resolveSafePropPositions(config.props)
  for (const spec of safeProps) {
    const meshGroup = buildProceduralProp(THREE, spec, {trackGeo, trackMat, lean})
    const [rx, ry, rz] = spec.resolvedPosition
    meshGroup.position.set(rx, ry, rz)
    if (Number.isFinite(spec.rotationY)) meshGroup.rotation.y = spec.rotationY
    propsGroup.add(meshGroup)
  }
  group.add(propsGroup)

  // 5. Practical lights bound to fixed-topology rig (zero shader recompiles, 1x 2D spot shadow) or standalone fallback for tests
  const ownsRig = !lightRig
  const rig = lightRig ?? createRealmLightRig(THREE, {lean})
  const lightsGroup = new THREE.Group()
  lightsGroup.name = `realm-lights-${config.id}`
  if (ownsRig) lightsGroup.add(rig.group)

  const practicalLights = []
  const emberGeo = trackGeo(new THREE.SphereGeometry(0.085, 8, 6))

  // Reset all rig slots cleanly before configuring this realm
  for (const p of rig.pointLights) p.intensity = 0
  rig.spotLight.intensity = 0

  let spotUsed = false
  let ptIdx = 0
  // Prefer an explicit Blueprint spot light for the single shadow-casting spot slot, else first castShadow practical
  let spotSourceIdx = config.practicalLights.findIndex(l => l.type === 'spot')
  if (spotSourceIdx < 0) spotSourceIdx = config.practicalLights.findIndex(l => l.castShadow)
  if (spotSourceIdx < 0) spotSourceIdx = 0

  config.practicalLights.forEach((lCfg, idx) => {
    let [lx, ly, lz] = lCfg.position
    let bestDist = 0.85
    let matchedShift = null
    for (const sp of safeProps) {
      const d = Math.hypot(lx - sp.position[0], lz - sp.position[2])
      if (d < bestDist) {
        bestDist = d
        matchedShift = sp.shift
      }
    }
    if (matchedShift) {
      lx += matchedShift[0]
      lz += matchedShift[1]
    }

    let light
    let baseIntensity
    if (idx === spotSourceIdx && !spotUsed) {
      spotUsed = true
      light = rig.spotLight
      baseIntensity = lCfg.intensity * (lCfg.type === 'spot' ? 7.0 : 5.4)
      light.color.set(lCfg.color)
      light.intensity = baseIntensity
      light.distance = Math.max(16, lCfg.distance * 1.8)
      light.decay = lCfg.decay ?? 1.0
      light.position.set(lx, Math.max(ly, 2.4), lz)
      light.target.position.set(0, 1.0, 0)
      light.target.updateMatrixWorld()
    } else if (ptIdx < rig.pointLights.length) {
      light = rig.pointLights[ptIdx++]
      baseIntensity = lCfg.intensity * 4.6
      light.color.set(lCfg.color)
      light.intensity = baseIntensity
      light.distance = lCfg.distance * 1.65
      light.decay = lCfg.decay ?? 1.18
      light.position.set(lx, ly, lz)
    } else {
      return
    }

    let bead = null
    if (lCfg.type === 'point' && ly < 5.5 && Math.hypot(lx, lz) > 0.5) {
      const beadMat = trackMat(new THREE.MeshBasicMaterial({color: lCfg.color, toneMapped: false}))
      bead = new THREE.Mesh(emberGeo, beadMat)
      bead.position.set(lx, ly, lz)
      bead.name = `light-bead-${lCfg.id}`
      lightsGroup.add(bead)
    }

    practicalLights.push({
      id: lCfg.id,
      config: lCfg,
      light,
      bead,
      baseIntensity,
      flickerSpeed: lCfg.flickerSpeed ?? 0,
      flickerAmount: lCfg.flickerAmount ?? 0,
      phase: idx * 1.73,
    })
  })

  // Dedicated high-contrast hero rim/key light so central god pops clearly against floor & dark void (M7)
  const isPaleFloor = config.floorTexturePolyHavenId === 'marble_01'
  rig.heroKey.color.set(isPaleFloor ? '#ffcf70' : '#e6f4ff')
  rig.heroKey.intensity = isPaleFloor ? 16.0 : 18.5
  rig.heroKey.distance = 7.2
  rig.heroKey.position.set(0.85, 2.75, 2.35)

  group.add(lightsGroup)

  let disposed = false
  return {
    id: config.id,
    config,
    group,
    pillars: pillarKit.group,
    pillarPositions: pillarKit.positions,
    pillarInstancedMeshes: pillarKit.instancedMeshes,
    ceiling,
    propsGroup,
    lightsGroup,
    floorPBR,
    practicalLights,
    updateOcclusion(camPos, targetPos) {
      if (disposed) return 0
      ceiling.visible = !isCeilingOccludingSightline(camPos, targetPos)
      return pillarKit.applyOcclusion(camPos, targetPos)
    },
    getOccludedPillarMask() {
      return pillarKit.getOccludedMask()
    },
    update(time, frozen = false) {
      if (disposed || frozen) return
      for (const item of practicalLights) {
        if (item.flickerSpeed > 0 && item.flickerAmount > 0) {
          const wave = Math.sin(time * item.flickerSpeed + item.phase) * 0.78 +
            Math.sin(time * item.flickerSpeed * 2.13 + item.phase * 1.7) * 0.22
          const factor = 1.0 + wave * item.flickerAmount
          item.light.intensity = Math.max(0.1, item.baseIntensity * factor)
          if (item.bead) item.bead.scale.setScalar(0.88 + factor * 0.16)
        }
      }
    },
    dispose() {
      if (disposed) return
      disposed = true
      floorPBR.dispose()
      pillarKit.disposeInstanced()
      if (ownsRig) rig.dispose()
      for (const g of geos) g.dispose()
      for (const m of mats) m.dispose()
    },
  }
}
