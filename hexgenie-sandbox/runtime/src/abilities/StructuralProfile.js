import * as THREE from 'three'

/**
 * Stage 1 — Structural Assembly & Vertex Mask Contract (`aStructMask` vec4)
 *
 * Every mesh emitted by the Abilities Engine packs a 4-channel structural mask:
 *   R = silhouetteLock  (0.0..1.0): 1.0 forbids style shaders from displacing silhouette vertices
 *   G = kineticEnergy   (0.0..1.0): Real-time motion intensity (flicker, recoil, impact shock)
 *   B = seamHardness    (0.0..1.0): Sharp manufactured seams/creases (tightens knit/clay/wire)
 *   A = elementalPhase  (0.0..1.0): Normalized gradient/lifecycle (vHeat for fire, wear for metal)
 */

export const STRUCTURAL_CLASSES = Object.freeze([
  'manufactured_rigid',
  'elemental_fluid',
  'organic_elastic',
  'arcane_construct',
])

export const CORE_VFX_PRIMITIVES = Object.freeze(['sphere', 'bolt', 'beam', 'block', 'impact'])

export const RIG_TEMPLATES = Object.freeze([
  'firearm_rifle_v1',
  'firearm_rotary_v1',
  'firearm_pistol_v1',
  'manufactured_blade_v1',
  'manufactured_shield_v1',
  'procedural_flame_cone',
  'procedural_orb',
  'procedural_bolt',
  'procedural_beam',
  'procedural_block',
  'procedural_impact',
])

export const DEFAULT_STRUCTURAL_PROFILES = Object.freeze({
  manufactured_rigid: Object.freeze({
    rigTemplate: 'firearm_rifle_v1',
    silhouetteLock: 0.92,
    seamHardness: 0.95,
    allowStyleSteppedFPS: false,
  }),
  elemental_fluid: Object.freeze({
    rigTemplate: 'procedural_flame_cone',
    silhouetteLock: 0.15,
    seamHardness: 0.0,
    allowStyleSteppedFPS: true,
  }),
  organic_elastic: Object.freeze({
    rigTemplate: 'procedural_orb',
    silhouetteLock: 0.28,
    seamHardness: 0.12,
    allowStyleSteppedFPS: true,
  }),
  arcane_construct: Object.freeze({
    rigTemplate: 'manufactured_blade_v1',
    silhouetteLock: 0.78,
    seamHardness: 0.8,
    allowStyleSteppedFPS: false,
  }),
})

export const DEFAULT_STYLE_OVERRIDES = Object.freeze({
  manufactured_rigid: Object.freeze({
    stepped_clay: Object.freeze({ maxWobbleDisplacement: 0.002 }),
    clay: Object.freeze({ maxWobbleDisplacement: 0.002 }),
    braided_cord: Object.freeze({ stitchGaugeMultiplier: 2.5 }),
    knit: Object.freeze({ stitchGaugeMultiplier: 2.5 }),
  }),
  elemental_fluid: Object.freeze({}),
  organic_elastic: Object.freeze({}),
  arcane_construct: Object.freeze({
    stepped_clay: Object.freeze({ maxWobbleDisplacement: 0.008 }),
    braided_cord: Object.freeze({ stitchGaugeMultiplier: 1.8 }),
  }),
})

function clamp01(v) {
  return Math.max(0, Math.min(1, Number(v) || 0))
}

/**
 * Stamps a uniform `aStructMask` vec4 attribute onto any Three.js BufferGeometry.
 */
export function packStructMask(
  geometry,
  { silhouetteLock = 0.5, kineticEnergy = 0.25, seamHardness = 0.5, elementalPhase = 0.5 } = {},
) {
  const pos = geometry?.attributes?.position
  if (!pos) return geometry
  const count = pos.count
  const arr = new Float32Array(count * 4)
  const r = clamp01(silhouetteLock)
  const g = clamp01(kineticEnergy)
  const b = clamp01(seamHardness)
  const a = clamp01(elementalPhase)
  for (let i = 0; i < count; i += 1) {
    const o = i * 4
    arr[o] = r
    arr[o + 1] = g
    arr[o + 2] = b
    arr[o + 3] = a
  }
  geometry.setAttribute('aStructMask', new THREE.BufferAttribute(arr, 4))
  return geometry
}

/**
 * Stamps a per-vertex `aStructMask` vec4 attribute onto any BufferGeometry.
 * `vertexFn(i, x, y, z, nx, ny, nz, u, v)` must return `[r, g, b, a]`.
 */
export function packStructMaskPerVertex(geometry, vertexFn) {
  const pos = geometry?.attributes?.position
  if (!pos) return geometry
  const norm = geometry.attributes.normal
  const uv = geometry.attributes.uv
  const count = pos.count
  const arr = new Float32Array(count * 4)
  for (let i = 0; i < count; i += 1) {
    const x = pos.getX(i)
    const y = pos.getY(i)
    const z = pos.getZ(i)
    const nx = norm ? norm.getX(i) : 0
    const ny = norm ? norm.getY(i) : 1
    const nz = norm ? norm.getZ(i) : 0
    const u = uv ? uv.getX(i) : 0
    const v = uv ? uv.getY(i) : 0
    const [r, g, b, a] = vertexFn(i, x, y, z, nx, ny, nz, u, v)
    const o = i * 4
    arr[o] = clamp01(r)
    arr[o + 1] = clamp01(g)
    arr[o + 2] = clamp01(b)
    arr[o + 3] = clamp01(a)
  }
  geometry.setAttribute('aStructMask', new THREE.BufferAttribute(arr, 4))
  return geometry
}

/**
 * Packs manufactured hard-surface masks with automatic edge creaseLock:
 * - Outer bounding edges / rails / corners get high `silhouetteLock` and `seamHardness` (creaseLock = 1.0)
 * - Broad flat side panels get a controlled lower `seamHardness` so Clay can show subtle thumbprints
 *   while silhouette rails, sights, and barrels remain razor-straight.
 */
export function packManufacturedHardSurfaceMask(
  geometry,
  {
    silhouetteLock = 0.94,
    seamHardness = 0.95,
    flatFaceSeamHardness = 0.3,
    kineticEnergy = 0.15,
    elementalPhase = 0.2,
    creaseLockAll = false,
  } = {},
) {
  geometry.computeBoundingBox()
  const bb = geometry.boundingBox
  const sizeX = Math.max(1e-4, (bb.max.x - bb.min.x) * 0.5)
  const sizeY = Math.max(1e-4, (bb.max.y - bb.min.y) * 0.5)
  const sizeZ = Math.max(1e-4, (bb.max.z - bb.min.z) * 0.5)
  const cx = (bb.min.x + bb.max.x) * 0.5
  const cy = (bb.min.y + bb.max.y) * 0.5
  const cz = (bb.min.z + bb.max.z) * 0.5

  return packStructMaskPerVertex(geometry, (_i, x, y, z, nx) => {
    if (creaseLockAll) {
      return [silhouetteLock, kineticEnergy, seamHardness, elementalPhase]
    }
    const dx = Math.abs(x - cx) / sizeX
    const dy = Math.abs(y - cy) / sizeY
    const dz = Math.abs(z - cz) / sizeZ
    const isSidePanel = Math.abs(nx) > 0.75 && dy < 0.72 && dz < 0.78
    const crease = isSidePanel ? flatFaceSeamHardness : seamHardness
    const sil = isSidePanel ? Math.min(silhouetteLock, 0.86) : silhouetteLock
    return [sil, kineticEnergy, crease, elementalPhase]
  })
}

/**
 * Case Study A (Elemental Flicker): Builds a multi-segment tapered flame plume
 * with embedded `aStructMask` where:
 *   - R (`silhouetteLock`): tapers from 0.32 at the emitter base to 0.04 at the tips
 *   - G (`kineticEnergy`): initialized from height, updated live by Stage 2 `stepFlameKinetics`
 *   - B (`seamHardness`): 0.0 (pure elemental fluid)
 *   - A (`elementalPhase` / `vHeat`): 1.0 dense white-hot core base -> 0.0 fading tips
 */
export function buildFlameMesh({
  height = 2.2,
  radius = 0.42,
  radialSegments = 16,
  heightSegments = 14,
  silhouetteLock = 0.15,
  material = null,
} = {}) {
  const geo = new THREE.CylinderGeometry(radius * 0.06, radius, height, radialSegments, heightSegments, true)
  geo.translate(0, height * 0.5, 0)

  const pos = geo.attributes.position
  // Subtle organic bulb swell near base (yNorm ~ 0.18) before tapering cleanly to sharp licking tips
  for (let i = 0; i < pos.count; i += 1) {
    const x = pos.getX(i)
    const y = pos.getY(i)
    const z = pos.getZ(i)
    const yNorm = clamp01(y / Math.max(1e-4, height))
    const bulge = 1.0 + Math.sin(yNorm * Math.PI) * 0.38 * (1.0 - yNorm * 0.65)
    pos.setXYZ(i, x * bulge, y, z * bulge)
  }
  geo.computeVertexNormals()

  // Snapshot rest positions for deterministic drift-free Stage 2 kinetic displacement
  const basePositions = new Float32Array(pos.array.length)
  basePositions.set(pos.array)
  geo.userData.basePositions = basePositions
  geo.userData.flameHeight = height
  geo.userData.flameRadius = radius

  packStructMaskPerVertex(geo, (_i, _x, y) => {
    const yNorm = clamp01(y / Math.max(1e-4, height))
    const vHeat = 1.0 - yNorm
    const silLock = THREE.MathUtils.lerp(Math.min(0.4, silhouetteLock + 0.18), Math.max(0.02, silhouetteLock * 0.3), yNorm)
    const kinetic = 0.35 + yNorm * 0.65
    return [silLock, kinetic, 0.0, vHeat]
  })

  const mat =
    material ||
    new THREE.MeshBasicMaterial({
      color: 0xff5500,
      transparent: true,
      opacity: 0.92,
      side: THREE.DoubleSide,
    })
  const mesh = new THREE.Mesh(geo, mat)
  mesh.name = 'ProceduralFlameCone'
  mesh.userData.structuralClass = 'elemental_fluid'
  mesh.userData.rigTemplate = 'procedural_flame_cone'
  return { mesh, geometry: geo }
}

/**
 * Case Study B (Rugged Manufactured Form): Builds the canonical sub-rigged
 * firearm hierarchy so conjured weapons stay crisp, mechanical, and recognizable
 * even in Clay, Knit, or Wireframe styles.
 *
 * Hierarchy:
 *   root_receiver (rigid body)
 *     ├── bone_slide          (linear blowback along rearward axis)
 *     ├── bone_trigger        (rotational trigger pull)
 *     ├── bone_barrel_cluster (optional rotating 6-barrel cluster for rotary minigun)
 *     ├── bone_barrel_tip     (muzzle flash & secondary emitter attach socket)
 *     └── socket_eject        (shell casing particle emitter)
 */
export function buildFirearmRig({
  variant = 'rifle',
  silhouetteLock = 0.92,
  seamHardness = 0.95,
  materials = {},
} = {}) {
  const isRotary = variant === 'rotary'
  const isPistol = variant === 'pistol'
  const geometries = []
  const meshes = []

  const bodyMat =
    materials.bodyMat ||
    new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.82, roughness: 0.28 })
  const railMat =
    materials.railMat ||
    new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.9, roughness: 0.2 })
  const accentMat =
    materials.accentMat ||
    new THREE.MeshStandardMaterial({ color: 0x38bdf8, emissive: 0x0ea5e9, emissiveIntensity: 0.6, roughness: 0.2 })

  const rootReceiver = new THREE.Group()
  rootReceiver.name = 'root_receiver'
  rootReceiver.userData.structuralClass = 'manufactured_rigid'
  rootReceiver.userData.rigTemplate = isRotary ? 'firearm_rotary_v1' : isPistol ? 'firearm_pistol_v1' : 'firearm_rifle_v1'

  const addPart = (geo, mat, parent, pos, name, { creaseLockAll = true, flatFaceSeam = 0.28 } = {}) => {
    packManufacturedHardSurfaceMask(geo, {
      silhouetteLock,
      seamHardness,
      flatFaceSeamHardness: flatFaceSeam,
      creaseLockAll,
    })
    geometries.push(geo)
    const m = new THREE.Mesh(geo, mat)
    m.name = name
    m.position.set(pos[0], pos[1], pos[2])
    m.castShadow = true
    m.userData.structuralClass = 'manufactured_rigid'
    parent.add(m)
    meshes.push(m)
    return m
  }

  // 1. Main Receiver (flat side panels allow subtle Clay thumbprints while top/bottom rails stay razor-crisp)
  const recW = isRotary ? 0.34 : isPistol ? 0.14 : 0.18
  const recH = isRotary ? 0.34 : isPistol ? 0.16 : 0.22
  const recL = isRotary ? 0.82 : isPistol ? 0.44 : 0.95
  const receiverGeo = new THREE.BoxGeometry(recW, recH, recL, 2, 2, 4)
  addPart(receiverGeo, bodyMat, rootReceiver, [0, 0, 0], 'receiver_body', { creaseLockAll: false, flatFaceSeam: 0.26 })

  // 2. Top Picatinny Rail & Sights (creaseLock = 1.0)
  const railGeo = new THREE.BoxGeometry(recW * 0.55, 0.045, recL * 0.92, 1, 1, 4)
  addPart(railGeo, railMat, rootReceiver, [0, recH * 0.5 + 0.022, -0.02], 'top_rail', { creaseLockAll: true })

  const frontSightGeo = new THREE.BoxGeometry(0.03, 0.08, 0.04)
  addPart(frontSightGeo, accentMat, rootReceiver, [0, recH * 0.5 + 0.06, -recL * 0.42], 'front_sight', { creaseLockAll: true })

  const rearSightGeo = new THREE.BoxGeometry(0.07, 0.06, 0.04)
  addPart(rearSightGeo, railMat, rootReceiver, [0, recH * 0.5 + 0.05, recL * 0.36], 'rear_sight', { creaseLockAll: true })

  // 3. Grip, Magazine / Drum, & Stock
  const gripGeo = new THREE.BoxGeometry(recW * 0.62, 0.28, 0.14)
  gripGeo.rotateX(0.24)
  addPart(gripGeo, railMat, rootReceiver, [0, -recH * 0.5 - 0.12, recL * 0.24], 'pistol_grip', { creaseLockAll: true })

  if (isRotary) {
    // Underslung heavy rotary ammo drum
    const drumGeo = new THREE.CylinderGeometry(0.22, 0.22, 0.34, 16)
    drumGeo.rotateZ(Math.PI * 0.5)
    addPart(drumGeo, railMat, rootReceiver, [0, -recH * 0.5 - 0.18, -0.08], 'ammo_drum', { creaseLockAll: true })
    // Top carry handle
    const handleGeo = new THREE.BoxGeometry(0.06, 0.05, 0.48)
    addPart(handleGeo, railMat, rootReceiver, [0, recH * 0.5 + 0.18, 0.05], 'chainsaw_handle', { creaseLockAll: true })
  } else {
    const magGeo = new THREE.BoxGeometry(recW * 0.52, isPistol ? 0.24 : 0.36, 0.14)
    magGeo.rotateX(-0.14)
    addPart(magGeo, railMat, rootReceiver, [0, -recH * 0.5 - 0.15, -recL * 0.12], 'magazine', { creaseLockAll: true })

    if (!isPistol) {
      const stockGeo = new THREE.BoxGeometry(recW * 0.68, recH * 0.78, 0.42)
      addPart(stockGeo, bodyMat, rootReceiver, [0, -0.02, recL * 0.5 + 0.21], 'buttstock', { creaseLockAll: false })
    }
  }

  // 4. bone_slide / bone_bolt (rigid linear blowback sub-rig)
  const boneSlide = new THREE.Group()
  boneSlide.name = 'bone_slide'
  boneSlide.position.set(0, recH * 0.22, 0.04)
  const slideGeo = new THREE.BoxGeometry(recW * 1.06, recH * 0.44, recL * 0.52, 1, 1, 2)
  addPart(slideGeo, railMat, boneSlide, [0, 0, 0], 'slide_carriage', { creaseLockAll: true })
  rootReceiver.add(boneSlide)

  // 5. bone_trigger (rotational pull)
  const boneTrigger = new THREE.Group()
  boneTrigger.name = 'bone_trigger'
  boneTrigger.position.set(0, -recH * 0.5, recL * 0.12)
  const triggerGeo = new THREE.BoxGeometry(0.026, 0.11, 0.032)
  addPart(triggerGeo, accentMat, boneTrigger, [0, -0.05, 0], 'trigger_blade', { creaseLockAll: true })
  rootReceiver.add(boneTrigger)

  // 6. Barrel / Rotary Barrel Cluster (aiming down local -Z)
  let boneBarrelCluster = null
  const barrelLen = isRotary ? 1.18 : isPistol ? 0.32 : 0.88
  const barrelStartZ = -recL * 0.5

  if (isRotary) {
    boneBarrelCluster = new THREE.Group()
    boneBarrelCluster.name = 'bone_barrel_cluster'
    boneBarrelCluster.position.set(0, 0.01, barrelStartZ)
    const barrelCount = 6
    const ringRadius = 0.11
    for (let i = 0; i < barrelCount; i += 1) {
      const ang = (i / barrelCount) * Math.PI * 2
      const bGeo = new THREE.CylinderGeometry(0.026, 0.026, barrelLen, 10)
      bGeo.rotateX(Math.PI * 0.5)
      addPart(
        bGeo,
        railMat,
        boneBarrelCluster,
        [Math.cos(ang) * ringRadius, Math.sin(ang) * ringRadius, -barrelLen * 0.5],
        `rotary_barrel_${i}`,
        { creaseLockAll: true },
      )
    }
    for (const clampFrac of [0.35, 0.84]) {
      const clampGeo = new THREE.CylinderGeometry(0.155, 0.155, 0.055, 16)
      clampGeo.rotateX(Math.PI * 0.5)
      addPart(clampGeo, bodyMat, boneBarrelCluster, [0, 0, -barrelLen * clampFrac], 'barrel_clamp', { creaseLockAll: true })
    }
    rootReceiver.add(boneBarrelCluster)
  } else {
    const barrelGeo = new THREE.CylinderGeometry(0.038, 0.044, barrelLen, 14)
    barrelGeo.rotateX(Math.PI * 0.5)
    addPart(barrelGeo, railMat, rootReceiver, [0, 0.03, barrelStartZ - barrelLen * 0.5], 'barrel_tube', { creaseLockAll: true })

    const brakeGeo = new THREE.BoxGeometry(0.095, 0.085, 0.14)
    addPart(brakeGeo, accentMat, rootReceiver, [0, 0.03, barrelStartZ - barrelLen - 0.04], 'muzzle_brake', { creaseLockAll: true })
  }

  // 7. bone_barrel_tip (socket for muzzle flash & secondary elemental emitters)
  const boneBarrelTip = new THREE.Object3D()
  boneBarrelTip.name = 'bone_barrel_tip'
  boneBarrelTip.position.set(0, isRotary ? 0.01 : 0.03, barrelStartZ - barrelLen - (isRotary ? 0.04 : 0.12))
  rootReceiver.add(boneBarrelTip)

  // 8. socket_eject (shell casing ejection port on right side of receiver)
  const socketEject = new THREE.Object3D()
  socketEject.name = 'socket_eject'
  socketEject.position.set(recW * 0.55, recH * 0.16, -0.04)
  rootReceiver.add(socketEject)

  return {
    root: rootReceiver,
    variant,
    bones: {
      root_receiver: rootReceiver,
      bone_slide: boneSlide,
      bone_trigger: boneTrigger,
      bone_barrel_tip: boneBarrelTip,
      socket_eject: socketEject,
      bone_barrel_cluster: boneBarrelCluster,
    },
    meshes,
    geometries,
    restSlideZ: boneSlide.position.z,
  }
}

/**
 * Builds procedural Three.js geometry for any of the 5 core Spell IR VFX primitives
 * (`sphere`, `bolt`, `beam`, `block`, `impact`) with `aStructMask` pre-packed.
 */
export function buildSpellPrimitiveGeometry(
  primitiveType,
  { scale = 1.0, structuralProfile = null, length = 14 } = {},
) {
  const kind = String(primitiveType || 'sphere').toLowerCase()
  const sil = structuralProfile?.silhouetteLock ?? (kind === 'block' ? 0.72 : 0.25)
  const seam = structuralProfile?.seamHardness ?? (kind === 'block' ? 0.82 : 0.15)
  let geo

  if (kind === 'bolt') {
    geo = new THREE.ConeGeometry(0.24 * scale, 1.35 * scale, 12, 6)
    geo.rotateX(-Math.PI * 0.5)
    packStructMaskPerVertex(geo, (_i, _x, _y, z) => {
      const tipFactor = clamp01(0.5 - z / Math.max(0.1, 1.35 * scale))
      return [Math.max(sil, tipFactor * 0.65), 0.75, seam, 1.0 - tipFactor]
    })
    return geo
  }

  if (kind === 'beam') {
    const len = Math.max(4, Number(length) || 14)
    geo = new THREE.CylinderGeometry(0.28 * scale, 0.38 * scale, len, 18, 12, true)
    geo.rotateX(Math.PI * 0.5)
    geo.translate(0, 0, -len * 0.5)
    packStructMaskPerVertex(geo, (_i, _x, _y, z) => {
      const along = clamp01(-z / len)
      return [sil, 0.85, seam, 1.0 - along * 0.7]
    })
    return geo
  }

  if (kind === 'block') {
    geo = new THREE.BoxGeometry(1.8 * scale, 1.8 * scale, 0.48 * scale, 6, 6, 2)
    packManufacturedHardSurfaceMask(geo, {
      silhouetteLock: Math.max(0.45, sil),
      seamHardness: Math.max(0.55, seam),
      flatFaceSeamHardness: 0.22,
      kineticEnergy: 0.3,
      elementalPhase: 0.5,
      creaseLockAll: false,
    })
    return geo
  }

  if (kind === 'impact') {
    geo = new THREE.TorusGeometry(0.95 * scale, 0.16 * scale, 14, 36)
    geo.rotateX(Math.PI * 0.5)
    packStructMask(geo, {
      silhouetteLock: Math.min(0.35, sil),
      kineticEnergy: 1.0,
      seamHardness: seam,
      elementalPhase: 0.85,
    })
    return geo
  }

  // Default: 'sphere' (Orb / Fireball)
  geo = new THREE.IcosahedronGeometry(0.52 * scale, 3)
  packStructMaskPerVertex(geo, (_i, _x, y) => {
    const yNorm = clamp01((y / Math.max(0.1, 0.52 * scale) + 1) * 0.5)
    return [sil, 0.65, seam, 1.0 - yNorm * 0.45]
  })
  return geo
}
