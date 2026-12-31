import * as THREE from 'three'
import {
  buildFirearmRig,
  buildFlameMesh,
  packManufacturedHardSurfaceMask,
  packStructMask,
} from './StructuralProfile.js'
import { stepFirearmKinetics, stepFlameKinetics } from './KineticPass.js'

function createParticleGeometry(shapeKind) {
  let geo
  if (shapeKind === 'petal') {
    const shape = new THREE.Shape()
    shape.moveTo(0, -0.15)
    shape.quadraticCurveTo(0.115, -0.02, 0.08, 0.13)
    shape.lineTo(0.015, 0.075)
    shape.lineTo(0, 0.11)
    shape.lineTo(-0.015, 0.075)
    shape.lineTo(-0.08, 0.13)
    shape.quadraticCurveTo(-0.115, -0.02, 0, -0.15)
    geo = new THREE.ShapeGeometry(shape, 4)
  } else if (shapeKind === 'shard') {
    geo = new THREE.OctahedronGeometry(0.12, 0)
  } else {
    geo = new THREE.IcosahedronGeometry(0.09, 0)
  }
  return packStructMask(geo, {
    silhouetteLock: shapeKind === 'shard' ? 0.55 : 0.15,
    kineticEnergy: 0.7,
    seamHardness: shapeKind === 'shard' ? 0.7 : 0.1,
    elementalPhase: 0.65,
  })
}

function createConstructMesh(constructShape, materials) {
  const group = new THREE.Group()
  const geometries = []

  if (constructShape === 'blade') {
    const bladeGeo = new THREE.BoxGeometry(0.18, 2.75, 0.055, 1, 10, 1)
    const pos = bladeGeo.attributes.position
    for (let i = 0; i < pos.count; i += 1) {
      const y = pos.getY(i)
      const t = (y + 1.375) / 2.75
      const curve = t * t * 0.22
      const taperX = 1.0 - Math.max(0, t - 0.68) * 2.95
      pos.setX(i, pos.getX(i) * Math.max(0.05, taperX) + curve)
    }
    bladeGeo.computeVertexNormals()
    packManufacturedHardSurfaceMask(bladeGeo, { silhouetteLock: 0.92, seamHardness: 0.95, creaseLockAll: true })
    const blade = new THREE.Mesh(bladeGeo, materials.metalMat)
    blade.position.y = 2.02
    blade.castShadow = true
    group.add(blade)

    const edgeGeo = new THREE.BoxGeometry(0.04, 2.68, 0.068, 1, 8, 1)
    const ePos = edgeGeo.attributes.position
    for (let i = 0; i < ePos.count; i += 1) {
      const y = ePos.getY(i)
      const t = (y + 1.34) / 2.68
      const curve = t * t * 0.22
      ePos.setX(i, ePos.getX(i) + curve)
    }
    edgeGeo.computeVertexNormals()
    packManufacturedHardSurfaceMask(edgeGeo, { silhouetteLock: 0.96, seamHardness: 0.98, creaseLockAll: true })
    const edge = new THREE.Mesh(edgeGeo, materials.edgeMat)
    edge.position.set(0.08, 2.02, 0)
    group.add(edge)

    const guardGeo = new THREE.CylinderGeometry(0.24, 0.24, 0.06, 16)
    packManufacturedHardSurfaceMask(guardGeo, { silhouetteLock: 0.9, seamHardness: 0.9, creaseLockAll: true })
    const guard = new THREE.Mesh(guardGeo, materials.guardMat)
    guard.position.y = 0.65
    group.add(guard)

    const hiltGeo = new THREE.CylinderGeometry(0.08, 0.09, 0.64, 10)
    packManufacturedHardSurfaceMask(hiltGeo, { silhouetteLock: 0.85, seamHardness: 0.75, creaseLockAll: false })
    const hilt = new THREE.Mesh(hiltGeo, materials.hiltMat)
    hilt.position.y = 0.32
    group.add(hilt)

    geometries.push(bladeGeo, edgeGeo, guardGeo, hiltGeo)
  } else if (constructShape === 'spear') {
    const shaftGeo = new THREE.CylinderGeometry(0.055, 0.065, 2.5, 10)
    packManufacturedHardSurfaceMask(shaftGeo, { silhouetteLock: 0.9, seamHardness: 0.85, creaseLockAll: true })
    const shaft = new THREE.Mesh(shaftGeo, materials.hiltMat)
    shaft.position.y = 1.25
    shaft.castShadow = true
    const tipGeo = new THREE.ConeGeometry(0.2, 1.0, 8)
    packManufacturedHardSurfaceMask(tipGeo, { silhouetteLock: 0.95, seamHardness: 0.95, creaseLockAll: true })
    const tip = new THREE.Mesh(tipGeo, materials.metalMat)
    tip.position.y = 2.95
    group.add(shaft, tip)
    geometries.push(shaftGeo, tipGeo)
  } else {
    const pillarGeo = new THREE.BoxGeometry(0.85, 2.8, 0.85, 3, 4, 3)
    packManufacturedHardSurfaceMask(pillarGeo, { silhouetteLock: 0.86, seamHardness: 0.9, flatFaceSeamHardness: 0.25 })
    const pillar = new THREE.Mesh(pillarGeo, materials.metalMat)
    pillar.position.y = 1.4
    pillar.castShadow = true
    group.add(pillar)
    geometries.push(pillarGeo)
  }

  const runeGeo = new THREE.RingGeometry(0.42, 0.64, 24)
  runeGeo.rotateX(-Math.PI / 2)
  packStructMask(runeGeo, { silhouetteLock: 0.4, kineticEnergy: 0.8, seamHardness: 0.5, elementalPhase: 0.8 })
  const rune = new THREE.Mesh(runeGeo, materials.runeMat)
  rune.position.y = 0.03
  group.add(rune)
  geometries.push(runeGeo)

  return { group, geometries }
}

function stageEnvelope(p, stage) {
  const span = Math.max(0.05, stage.endFrac - stage.startFrac)
  const fade = Math.min(0.08, span * 0.25)
  const rise = THREE.MathUtils.smoothstep(p, stage.startFrac, stage.startFrac + fade)
  const fall = stage.endFrac >= 0.99 ? 1.0 - THREE.MathUtils.smoothstep(p, 0.88, 1.0) : 1.0 - THREE.MathUtils.smoothstep(p, stage.endFrac - fade, stage.endFrac)
  return Math.max(0, Math.min(1, rise * fall))
}

/**
 * Data-driven multi-stage 3D choreography renderer for HexGenieOS.
 * Supports ANY ordering and repetition of stage primitives:
 *   - `AURA_SWIRL`: GPU-instanced orbiting motes/petals/shards around caster
 *   - `CONSTRUCT_ARRAY`: Rising 3D flanking corridors, full 360° rings, or forward walls (blades/spears/pillars)
 *   - `DIRECTIONAL_SWARM`: High-speed forward/omni razor swarm + deterministic slash arcs + target slicing
 *   - `BEAM_CHANNEL`: Translucent additive forward energy beam cylinder + linear particle stream
 *   - `RADIAL_BURST`: Expanding 3D shockwave ring & impact sphere + radial particle detonation
 * Strictly enforces combined <= vramParticleCap (including low caps < 80) and disposes
 * InstancedMesh GPU buffers on completion/eviction/dispose.
 */
export class StageChoreographyRenderer {
  constructor(scene, { maxConcurrent = 2, vramParticleCap = 400, styleAdapter = null } = {}) {
    this.scene = scene
    this.maxConcurrent = Math.max(1, maxConcurrent)
    this.vramParticleCap = Math.max(1, Math.min(400, Number(vramParticleCap) || 400))
    this.styleAdapter = styleAdapter
    this._root = new THREE.Group()
    this._root.name = 'StageChoreographyLayer'
    if (this.scene) this.scene.add(this._root)

    this._active = []
    this._dummy = new THREE.Object3D()
    this._colorTmp = new THREE.Color()
  }

  get activeCount() {
    return this._active.length
  }

  get activeInstanceCount() {
    return this._active.reduce((sum, item) => sum + item.particleCount, 0)
  }

  getStageWeights() {
    if (this._active.length === 0) {
      return { aura: 0, construct: 0, slash: 0, beam: 0, burst: 0 }
    }
    const latest = this._active[this._active.length - 1]
    return { ...latest.weights }
  }

  getActiveStageInfo() {
    if (this._active.length === 0) return null
    const latest = this._active[this._active.length - 1]
    const p = Math.min(1, latest.elapsed / latest.duration)
    const activeStage =
      latest.stages.find(s => p >= s.startFrac && p <= s.endFrac) || latest.stages[latest.stages.length - 1]
    return {
      spellId: latest.spellId,
      displayName: latest.displayName,
      progress: Number(p.toFixed(3)),
      stageIndex: activeStage?.stageIndex ?? 1,
      stageKind: activeStage?.kind ?? 'NONE',
      stageLabel: activeStage?.label ?? '',
      sliceStrength: latest.sliceStrength,
      visibleConstructs: latest.visibleConstructs,
      particleCount: latest.particleCount,
      primaryColor: latest.palette.primary,
      emissiveColor: latest.palette.emissive,
      structuralClass: latest.structuralClass,
      hasConjuredRig: Boolean(latest.conjuredRig),
      hasFlamePlume: Boolean(latest.flamePlume),
      firearmState: latest.firearmState ? { ...latest.firearmState } : null,
      flameState: latest.flameState ? { ...latest.flameState } : null,
      weights: { ...latest.weights },
    }
  }

  spawn(compiledSpell, originPosition, direction = new THREE.Vector3(0, 0, -1), { governor = null } = {}) {
    const choreo = compiledSpell?.choreography
    if (!choreo || !Array.isArray(choreo.stages) || choreo.stages.length === 0) return null

    const cap = governor?.level === 'CRITICAL' ? 1 : this.maxConcurrent
    while (this._active.length >= cap) {
      this._disposeInstance(this._active.shift())
    }

    const govFactor = governor?.level === 'CRITICAL' ? 0.55 : governor?.level === 'THROTTLED' ? 0.75 : 1.0
    const desiredCount = Math.max(
      1,
      Math.min(this.vramParticleCap, Math.round((choreo.instancedParticleBudget || this.vramParticleCap) * govFactor)),
    )

    // Strictly enforce combined VRAM instance cap across ALL active choreographies!
    while (this._active.length > 0 && this.activeInstanceCount + desiredCount > this.vramParticleCap) {
      this._disposeInstance(this._active.shift())
    }
    const particleCount = Math.max(1, Math.min(this.vramParticleCap - this.activeInstanceCount, desiredCount))

    const palette = choreo.palette || {}
    const primaryColor = new THREE.Color(palette.primary || '#38BDF8')
    const secondaryColor = new THREE.Color(palette.secondary || '#E0F2FE')
    const emissiveColor = new THREE.Color(palette.emissive || '#0EA5E9')
    const metalColor = new THREE.Color(palette.metal || '#E2E8F0')
    const edgeColor = new THREE.Color(palette.edge || '#FFFFFF')

    const group = new THREE.Group()
    group.position.set(originPosition.x, 0, originPosition.z)
    const dir = direction.clone()
    dir.y = 0
    if (dir.lengthSq() < 1e-4) dir.set(0, 0, -1)
    dir.normalize()
    group.rotation.y = Math.atan2(-dir.x, -dir.z)

    const ownedGeometries = []
    const ownedMaterials = []
    const trackedStyleMaterials = []

    const structuralProfile = compiledSpell.structuralProfile || choreo.structuralProfile || {}
    const kineticProfile = compiledSpell.kineticProfile || choreo.kineticProfile || {}
    const styleOverrides = compiledSpell.styleOverrides || choreo.styleOverrides || {}
    const structuralClass = compiledSpell.structuralClass || choreo.structuralClass || 'arcane_construct'

    const makeStyleMat = (opts, fallbackMatFn) => {
      if (this.styleAdapter) {
        const m = this.styleAdapter.createMaterial(opts)
        ownedMaterials.push(m)
        trackedStyleMaterials.push(m)
        return m
      }
      const m = fallbackMatFn()
      ownedMaterials.push(m)
      return m
    }

    const particleShape = choreo.stages.find(s => s.particleShape)?.particleShape || 'orb'
    const particleGeo = createParticleGeometry(particleShape)
    const particleMat = makeStyleMat(
      {
        primitiveType: 'sphere',
        structuralProfile,
        kineticProfile,
        styleOverrides,
        primaryColor: palette.primary || '#38BDF8',
        secondaryColor: palette.secondary || '#E0F2FE',
        transparent: true,
        side: THREE.DoubleSide,
        opacity: 0.96,
      },
      () =>
        new THREE.MeshStandardMaterial({
          color: 0xffffff,
          emissive: emissiveColor,
          emissiveIntensity: 0.75,
          roughness: 0.26,
          metalness: 0.18,
          side: THREE.DoubleSide,
          transparent: true,
          opacity: 0.96,
        }),
    )
    ownedGeometries.push(particleGeo)

    const instancedParticles = new THREE.InstancedMesh(particleGeo, particleMat, particleCount)
    instancedParticles.frustumCulled = false
    const seeds = []
    for (let i = 0; i < particleCount; i += 1) {
      const s1 = (Math.sin(i * 12.9898 + 1.23) * 43758.5453) % 1
      const s2 = (Math.sin(i * 78.233 + 4.56) * 43758.5453) % 1
      const s3 = (Math.sin(i * 39.425 + 7.89) * 43758.5453) % 1
      const r1 = s1 - Math.floor(s1)
      const r2 = s2 - Math.floor(s2)
      const r3 = s3 - Math.floor(s3)
      seeds.push({
        angle: r1 * Math.PI * 2,
        radius: 1.15 + r2 * 2.2,
        height: 0.25 + r3 * 3.1,
        speed: 1.8 + r1 * 2.6,
        spin: 3.0 + r2 * 6.0,
        streamLaneX: (r1 - 0.5) * 4.4,
        streamLaneY: 0.55 + r2 * 3.2,
        streamPhase: r3,
        scale: 0.85 + r2 * 1.15,
      })
      this._colorTmp.copy(primaryColor).lerp(secondaryColor, r2 * 0.85)
      instancedParticles.setColorAt(i, this._colorTmp)
    }
    if (instancedParticles.instanceColor) instancedParticles.instanceColor.needsUpdate = true
    group.add(instancedParticles)

    // Shared construct materials (routed through StyleVFXAdapter when active)
    const metalMat = makeStyleMat(
      {
        primitiveType: 'manufactured',
        structuralProfile,
        kineticProfile,
        styleOverrides,
        primaryColor: palette.metal || '#E2E8F0',
        secondaryColor: palette.edge || '#FFFFFF',
        transparent: false,
      },
      () =>
        new THREE.MeshStandardMaterial({
          color: metalColor,
          metalness: 0.88,
          roughness: 0.16,
          emissive: emissiveColor,
          emissiveIntensity: 0.18,
        }),
    )
    const edgeMat = new THREE.MeshBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.92 })
    const guardMat = new THREE.MeshStandardMaterial({
      color: 0xf59e0b,
      metalness: 0.8,
      roughness: 0.25,
      emissive: emissiveColor,
      emissiveIntensity: 0.22,
    })
    const hiltMat = new THREE.MeshStandardMaterial({ color: 0x1e1b2e, roughness: 0.7, metalness: 0.2 })
    const runeMat = new THREE.MeshBasicMaterial({
      color: primaryColor,
      transparent: true,
      opacity: 0.82,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
    })
    ownedMaterials.push(edgeMat, guardMat, hiltMat, runeMat)

    // Build constructs for EVERY CONSTRUCT_ARRAY stage (supports repeated stages & any stage order!)
    const constructGroups = []
    for (const stage of choreo.stages) {
      if (stage.kind !== 'CONSTRUCT_ARRAY') continue
      const nextConstruct = choreo.stages.find(
        later => later.stageIndex > stage.stageIndex && later.kind === 'CONSTRUCT_ARRAY',
      )
      const laterShatterStage = choreo.stages.find(
        later =>
          later.stageIndex > stage.stageIndex &&
          later.shatterPrevious &&
          (!nextConstruct || later.stageIndex < nextConstruct.stageIndex),
      )
      const count = stage.count || 12
      const scale = Math.min(1.25, stage.scale || 1.15)
      const items = []
      for (let i = 0; i < count; i += 1) {
        const built = createConstructMesh(stage.constructShape || 'blade', {
          metalMat,
          edgeMat,
          guardMat,
          hiltMat,
          runeMat,
        })
        ownedGeometries.push(...built.geometries)

        let x = 0
        let z = 0
        let rotY = 0
        let rotZ = 0
        let order = i / Math.max(1, count)

        if (stage.spatial === 'RING_AROUND_CASTER') {
          const ang = (i / count) * Math.PI * 2
          const r = 3.2
          x = Math.cos(ang) * r
          z = Math.sin(ang) * r
          rotY = -ang + Math.PI * 0.5
        } else if (stage.spatial === 'FORWARD_WALL') {
          x = (i - (count - 1) * 0.5) * 1.05
          z = -3.6
          order = Math.abs(i - (count - 1) * 0.5) / Math.max(1, count * 0.5)
        } else {
          // FLANKING_CORRIDOR
          const perSide = Math.ceil(count / 2)
          const side = i < perSide ? 0 : 1
          const idx = i < perSide ? i : i - perSide
          const sign = side === 0 ? -1 : 1
          z = 1.4 - idx * 1.85
          x = sign * (2.25 + idx * 0.32)
          rotY = sign > 0 ? Math.PI : 0
          rotZ = sign * 0.07
          order = idx / Math.max(1, perSide)
        }

        built.group.position.set(x, -4.0, z)
        built.group.scale.setScalar(scale)
        built.group.rotation.y = rotY
        built.group.rotation.z = rotZ
        built.group.visible = false
        group.add(built.group)
        items.push({ mesh: built.group, x, z, baseScale: scale, order })
      }
      constructGroups.push({
        stage,
        shatterAt: laterShatterStage ? Math.max(stage.startFrac + 0.12, laterShatterStage.startFrac - 0.04) : null,
        items,
      })
    }

    // Build real 3D BEAM_CHANNEL geometry centered at y=0, positioned at y=1.5 (zero vertical wobble on pulse)
    let beamRig = null
    if (choreo.stages.some(s => s.kind === 'BEAM_CHANNEL')) {
      const beamLen = 18
      const outerGeo = new THREE.CylinderGeometry(0.42, 0.58, beamLen, 18, 8, true)
      outerGeo.rotateX(Math.PI / 2)
      outerGeo.translate(0, 0, -beamLen * 0.5 - 0.6)
      packStructMask(outerGeo, { silhouetteLock: 0.25, kineticEnergy: 0.9, seamHardness: 0.1, elementalPhase: 0.8 })
      const innerGeo = new THREE.CylinderGeometry(0.16, 0.24, beamLen, 14, 6, true)
      innerGeo.rotateX(Math.PI / 2)
      innerGeo.translate(0, 0, -beamLen * 0.5 - 0.6)
      packStructMask(innerGeo, { silhouetteLock: 0.45, kineticEnergy: 1.0, seamHardness: 0.2, elementalPhase: 1.0 })
      const outerMat = makeStyleMat(
        {
          primitiveType: 'beam',
          structuralProfile,
          kineticProfile,
          styleOverrides,
          primaryColor: palette.primary || '#38BDF8',
          secondaryColor: palette.secondary || '#E0F2FE',
          transparent: true,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
          side: THREE.DoubleSide,
          opacity: 0.0,
        },
        () =>
          new THREE.MeshBasicMaterial({
            color: primaryColor,
            transparent: true,
            opacity: 0,
            blending: THREE.AdditiveBlending,
            depthWrite: false,
            side: THREE.DoubleSide,
          }),
      )
      const innerMat = new THREE.MeshBasicMaterial({
        color: secondaryColor,
        transparent: true,
        opacity: 0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        side: THREE.DoubleSide,
      })
      ownedGeometries.push(outerGeo, innerGeo)
      ownedMaterials.push(innerMat)
      const beamGroup = new THREE.Group()
      beamGroup.position.y = 1.5
      beamGroup.add(new THREE.Mesh(outerGeo, outerMat), new THREE.Mesh(innerGeo, innerMat))
      beamGroup.visible = false
      group.add(beamGroup)
      beamRig = { group: beamGroup, outerMat, innerMat }
    }

    // Build real 3D RADIAL_BURST shockwave ring + expanding sphere if any stage is RADIAL_BURST
    let burstRig = null
    if (choreo.stages.some(s => s.kind === 'RADIAL_BURST')) {
      const ringGeo = new THREE.TorusGeometry(1.0, 0.14, 12, 36)
      ringGeo.rotateX(Math.PI / 2)
      packStructMask(ringGeo, { silhouetteLock: 0.2, kineticEnergy: 1.0, seamHardness: 0.1, elementalPhase: 0.85 })
      const sphereGeo = new THREE.SphereGeometry(0.85, 20, 14)
      packStructMask(sphereGeo, { silhouetteLock: 0.18, kineticEnergy: 0.9, seamHardness: 0.05, elementalPhase: 0.9 })
      const ringMat = makeStyleMat(
        {
          primitiveType: 'impact',
          structuralProfile,
          kineticProfile,
          styleOverrides,
          primaryColor: palette.primary || '#38BDF8',
          secondaryColor: palette.secondary || '#E0F2FE',
          transparent: true,
          blending: THREE.AdditiveBlending,
          depthWrite: false,
          opacity: 0.0,
        },
        () =>
          new THREE.MeshBasicMaterial({
            color: primaryColor,
            transparent: true,
            opacity: 0,
            blending: THREE.AdditiveBlending,
            depthWrite: false,
          }),
      )
      const sphereMat = new THREE.MeshBasicMaterial({
        color: secondaryColor,
        transparent: true,
        opacity: 0,
        blending: THREE.AdditiveBlending,
        depthWrite: false,
        wireframe: true,
      })
      ownedGeometries.push(ringGeo, sphereGeo)
      ownedMaterials.push(sphereMat)
      const ringMesh = new THREE.Mesh(ringGeo, ringMat)
      ringMesh.position.y = 0.22
      const sphereMesh = new THREE.Mesh(sphereGeo, sphereMat)
      sphereMesh.position.y = 1.4
      const burstGroup = new THREE.Group()
      burstGroup.add(ringMesh, sphereMesh)
      burstGroup.visible = false
      group.add(burstGroup)
      burstRig = { group: burstGroup, ringMesh, sphereMesh, ringMat, sphereMat }
    }

    // Case Study B + Composite Section 7: Build sub-rigged manufactured firearm (+ attached elemental flame emitter!)
    let conjuredRig = null
    let flamePlume = null
    const rigStage = choreo.stages.find(s => s.kind === 'CONJURED_RIG')
    if (rigStage) {
      const gunBodyMat = makeStyleMat(
        {
          primitiveType: 'manufactured',
          structuralProfile,
          kineticProfile,
          styleOverrides,
          primaryColor: '#475569',
          secondaryColor: palette.edge || '#E2E8F0',
          transparent: false,
        },
        () => new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.82, roughness: 0.26 }),
      )
      const gunRailMat = makeStyleMat(
        {
          primitiveType: 'manufactured',
          structuralProfile,
          kineticProfile,
          styleOverrides,
          primaryColor: '#1E293B',
          secondaryColor: '#94A3B8',
          transparent: false,
        },
        () => new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.9, roughness: 0.2 }),
      )
      const gunAccentMat = makeStyleMat(
        {
          primitiveType: 'manufactured',
          structuralProfile,
          kineticProfile,
          styleOverrides,
          primaryColor: palette.primary || '#38BDF8',
          secondaryColor: palette.secondary || '#E0F2FE',
          transparent: false,
        },
        () =>
          new THREE.MeshStandardMaterial({
            color: primaryColor,
            emissive: emissiveColor,
            emissiveIntensity: 0.65,
            roughness: 0.2,
          }),
      )

      const builtRig = buildFirearmRig({
        variant: rigStage.weaponVariant || 'rifle',
        silhouetteLock: structuralProfile.silhouetteLock ?? 0.92,
        seamHardness: structuralProfile.seamHardness ?? 0.95,
        materials: { bodyMat: gunBodyMat, railMat: gunRailMat, accentMat: gunAccentMat },
      })
      ownedGeometries.push(...builtRig.geometries)

      // Mount firearm at chest/aim height facing forward (-Z)
      const rigAnchor = new THREE.Group()
      rigAnchor.position.set(0.45, 1.48, -0.75)
      rigAnchor.scale.setScalar(rigStage.scale || 1.0)
      rigAnchor.add(builtRig.root)
      group.add(rigAnchor)

      // Pooled ballistic shell casings ejected from socket_eject (<= 12 tiny brass cylinders)
      const casingGeo = new THREE.CylinderGeometry(0.016, 0.016, 0.055, 6)
      packStructMask(casingGeo, { silhouetteLock: 0.9, kineticEnergy: 0.6, seamHardness: 0.9, elementalPhase: 0.5 })
      const casingMat = new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.85, roughness: 0.25 })
      ownedGeometries.push(casingGeo)
      ownedMaterials.push(casingMat)
      const casings = []
      for (let i = 0; i < 12; i += 1) {
        const cm = new THREE.Mesh(casingGeo, casingMat)
        cm.visible = false
        group.add(cm)
        casings.push({ mesh: cm, active: false, vx: 0, vy: 0, vz: 0, age: 0 })
      }

      // Attach secondary elemental flame emitter directly to bone_barrel_tip (Composite Section 7!)
      const secondarySpec = (compiledSpell.compositeParts || choreo.compositeParts || []).find(
        p => p.role === 'secondary_emitter',
      )
      if (secondarySpec || rigStage.attachedEmitter) {
        const secProfile = secondarySpec?.structuralProfile || {
          rigTemplate: 'procedural_flame_cone',
          silhouetteLock: 0.1,
          seamHardness: 0.0,
          allowStyleSteppedFPS: true,
        }
        const secKinetic = secondarySpec?.kineticProfile || {
          active: { advectionSpeed: 4.2, curlNoiseFrequency: 2.6, flickerFrequencies: [11.0, 17.3], tipPinchOff: true },
        }
        const flameMat = makeStyleMat(
          {
            primitiveType: 'flame',
            structuralProfile: secProfile,
            kineticProfile: secKinetic,
            styleOverrides: {},
            primaryColor: secondarySpec?.primaryColor || palette.primary || '#38BDF8',
            secondaryColor: secondarySpec?.coreColor || palette.secondary || '#E0F2FE',
            transparent: true,
            depthWrite: false,
            side: THREE.DoubleSide,
            opacity: 0.95,
          },
          () =>
            new THREE.MeshBasicMaterial({
              color: new THREE.Color(secondarySpec?.primaryColor || palette.primary || '#38BDF8'),
              transparent: true,
              opacity: 0.92,
              blending: THREE.AdditiveBlending,
              depthWrite: false,
              side: THREE.DoubleSide,
            }),
        )
        const builtFlame = buildFlameMesh({
          height: 3.1,
          radius: 0.34,
          silhouetteLock: secProfile.silhouetteLock ?? 0.1,
          material: flameMat,
        })
        ownedGeometries.push(builtFlame.geometry)
        // Orient flame cone forward along barrel tip (-Z)
        builtFlame.mesh.rotation.x = -Math.PI * 0.5
        builtRig.bones.bone_barrel_tip.add(builtFlame.mesh)
        flamePlume = {
          mesh: builtFlame.mesh,
          material: flameMat,
          kineticProfile: secKinetic,
          attachedToRig: true,
        }
      }

      conjuredRig = {
        stage: rigStage,
        anchor: rigAnchor,
        rig: builtRig,
        kineticProfile,
        kineticState: { lastShotIndex: -1 },
        casings,
        casingCursor: 0,
      }
    }

    // Case Study A: Standalone Elemental Flame Plume (e.g. Knitted Fire / Flickering Flame)
    const flameStage = choreo.stages.find(s => s.kind === 'ELEMENTAL_FLAME')
    if (!flamePlume && flameStage) {
      const flameMat = makeStyleMat(
        {
          primitiveType: 'flame',
          structuralProfile,
          kineticProfile,
          styleOverrides,
          primaryColor: palette.primary || '#FF5500',
          secondaryColor: palette.secondary || '#FFD166',
          transparent: true,
          depthWrite: false,
          side: THREE.DoubleSide,
          opacity: 0.96,
        },
        () =>
          new THREE.MeshBasicMaterial({
            color: primaryColor,
            transparent: true,
            opacity: 0.94,
            blending: THREE.AdditiveBlending,
            depthWrite: false,
            side: THREE.DoubleSide,
          }),
      )
      const builtFlame = buildFlameMesh({
        height: 3.4,
        radius: 0.72,
        silhouetteLock: structuralProfile.silhouetteLock ?? 0.15,
        material: flameMat,
      })
      ownedGeometries.push(builtFlame.geometry)
      if (flameStage.direction === 'forward') {
        builtFlame.mesh.position.set(0, 1.45, -1.0)
        builtFlame.mesh.rotation.x = -Math.PI * 0.5
      } else {
        builtFlame.mesh.position.set(0, 0.15, -2.4)
      }
      group.add(builtFlame.mesh)
      flamePlume = {
        mesh: builtFlame.mesh,
        material: flameMat,
        kineticProfile,
        attachedToRig: false,
      }
    }

    // Build deterministic crescent slash arcs if any stage has slicing: true
    const slashGeo = new THREE.RingGeometry(0.85, 1.35, 24, 1, -Math.PI * 0.35, Math.PI * 0.7)
    const slashMat = new THREE.MeshBasicMaterial({
      color: secondaryColor,
      transparent: true,
      opacity: 0.0,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.DoubleSide,
    })
    ownedGeometries.push(slashGeo)
    ownedMaterials.push(slashMat)

    const slashArcs = []
    if (choreo.stages.some(s => s.slicing)) {
      for (let i = 0; i < 10; i += 1) {
        const m = new THREE.Mesh(slashGeo, slashMat)
        const baseRotZ = (i * 1.1) % Math.PI
        m.position.set(((i % 3) - 1) * 0.85, 1.0 + (i % 4) * 0.65, -4.2 - (i % 5) * 1.15)
        m.rotation.set((i * 0.7) % Math.PI, (i * 0.45) % Math.PI, baseRotZ)
        m.visible = false
        group.add(m)
        slashArcs.push({ mesh: m, phase: i * 0.17, baseRotZ })
      }
    }

    const auraLight = new THREE.PointLight(primaryColor, 5.2, 22)
    auraLight.position.set(0, 2.4, -1.8)
    group.add(auraLight)
    this._root.add(group)

    const instance = {
      spellId: compiledSpell.spell_id,
      displayName: choreo.displayName || compiledSpell.display_name,
      palette: {
        primary: palette.primary || '#38BDF8',
        secondary: palette.secondary || '#E0F2FE',
        emissive: palette.emissive || '#0EA5E9',
      },
      group,
      stages: choreo.stages,
      duration: Math.max(1.5, (choreo.durationMs || 4200) / 1000),
      elapsed: 0,
      instancedParticles,
      seeds,
      particleCount,
      particleMat,
      constructGroups,
      beamRig,
      burstRig,
      conjuredRig,
      flamePlume,
      structuralClass,
      trackedStyleMaterials,
      slashArcs,
      slashMat,
      auraLight,
      ownedGeometries,
      ownedMaterials,
      sliceStrength: 0,
      visibleConstructs: 0,
      firearmState: null,
      flameState: null,
      lastElapsed: 0,
      weights: { aura: 0, construct: 0, slash: 0, beam: 0, burst: 0 },
    }
    this._active.push(instance)
    this._updateInstance(instance)
    return instance
  }

  seekNormalized(progress) {
    const p = Math.max(0, Math.min(0.999, Number(progress) || 0))
    for (const inst of this._active) {
      inst.elapsed = p * inst.duration
      this._updateInstance(inst)
    }
    return this.getActiveStageInfo()
  }

  update(deltaSec, governor = null) {
    const dt = Math.min(0.1, Math.max(0, Number(deltaSec) || 0))
    if (governor?.level === 'CRITICAL') {
      while (this._active.length > 1) {
        this._disposeInstance(this._active.shift())
      }
    }
    for (let i = this._active.length - 1; i >= 0; i -= 1) {
      const inst = this._active[i]
      inst.elapsed += dt
      if (inst.elapsed >= inst.duration) {
        this._disposeInstance(inst)
        this._active.splice(i, 1)
      } else {
        this._updateInstance(inst)
      }
    }
  }

  _updateInstance(inst) {
    const p = Math.min(1, inst.elapsed / inst.duration)
    const t = inst.elapsed
    const dt = Math.max(0.001, Math.min(0.1, t - (inst.lastElapsed ?? 0)))
    inst.lastElapsed = t
    const tailFade = 1.0 - THREE.MathUtils.smoothstep(p, 0.88, 1.0)

    // Update shared lifecycle uniform on all style-bounded materials
    for (const sm of inst.trackedStyleMaterials || []) {
      if (sm.uniforms?.uLifecyclePhase) sm.uniforms.uLifecyclePhase.value = p
    }

    // Stage 2: Conjured firearm sub-rig kinetics (snappy recoil, blowback, rotary spin, casings)
    if (inst.conjuredRig) {
      const cr = inst.conjuredRig
      const fState = stepFirearmKinetics(cr.rig, t, dt, cr.kineticProfile, cr.kineticState)
      inst.firearmState = fState
      cr.anchor.position.y = 1.48 + (cr.rig.root.userData.hoverOffsetY || 0)
      cr.anchor.position.z = -0.75 + (cr.rig.root.userData.recoilKickZ || 0)

      if (fState.ejectShell && cr.casings.length > 0) {
        const slot = cr.casings[cr.casingCursor % cr.casings.length]
        cr.casingCursor += 1
        slot.active = true
        slot.age = 0
        slot.mesh.visible = true
        slot.mesh.position.set(
          cr.anchor.position.x + cr.rig.bones.socket_eject.position.x,
          cr.anchor.position.y + cr.rig.bones.socket_eject.position.y,
          cr.anchor.position.z + cr.rig.bones.socket_eject.position.z,
        )
        slot.vx = 1.6 + (cr.casingCursor % 3) * 0.28
        slot.vy = 1.45 + (cr.casingCursor % 2) * 0.35
        slot.vz = 0.45
      }
      for (const slot of cr.casings) {
        if (!slot.active) continue
        slot.age += dt
        if (slot.age > 0.75) {
          slot.active = false
          slot.mesh.visible = false
        } else {
          slot.vy -= 9.8 * dt
          slot.mesh.position.x += slot.vx * dt
          slot.mesh.position.y = Math.max(0.03, slot.mesh.position.y + slot.vy * dt)
          slot.mesh.position.z += slot.vz * dt
          slot.mesh.rotation.x += dt * 14.0
          slot.mesh.rotation.z += dt * 9.0
        }
      }
    }

    // Stage 2: Elemental flame buoyant advection & incommensurate flicker kinetics
    if (inst.flamePlume) {
      const fl = inst.flamePlume
      const flState = stepFlameKinetics(fl.mesh, t, fl.kineticProfile, 1.0)
      inst.flameState = flState
      if (fl.material?.uniforms?.uFlickerEnergy) {
        fl.material.uniforms.uFlickerEnergy.value = flState.flickerIntensity
      }
      if (fl.material?.uniforms?.uOpacity) {
        fl.material.uniforms.uOpacity.value = Math.max(0, 0.96 * tailFade)
      }
    }

    // Compute live stage-kind weights directly from choreo.stages[]
    let wAura = 0
    let wConstruct = 0
    let wSwarm = 0
    let wSlash = 0
    let wBeam = 0
    let wBurst = 0
    let activeSwarmForward = true
    let burstLocalP = 0

    for (const stage of inst.stages) {
      const w = stageEnvelope(p, stage)
      if (w <= 0) continue
      if (stage.kind === 'AURA_SWIRL') wAura = Math.max(wAura, w)
      if (stage.kind === 'CONSTRUCT_ARRAY') wConstruct = Math.max(wConstruct, w)
      if (stage.kind === 'DIRECTIONAL_SWARM') {
        wSwarm = Math.max(wSwarm, w)
        activeSwarmForward = stage.direction !== 'omni'
      }
      if (stage.slicing) wSlash = Math.max(wSlash, w)
      if (stage.kind === 'BEAM_CHANNEL') wBeam = Math.max(wBeam, w)
      if (stage.kind === 'RADIAL_BURST') {
        wBurst = Math.max(wBurst, w)
        burstLocalP = THREE.MathUtils.clamp((p - stage.startFrac) / Math.max(0.05, stage.endFrac - stage.startFrac), 0, 1)
      }
    }

    inst.weights = {
      aura: Number(wAura.toFixed(3)),
      construct: Number(wConstruct.toFixed(3)),
      slash: Number(wSlash.toFixed(3)),
      beam: Number(wBeam.toFixed(3)),
      burst: Number(wBurst.toFixed(3)),
    }

    // 1. Update EVERY CONSTRUCT_ARRAY group strictly on its own timeline
    let visibleConstructs = 0
    for (const cg of inst.constructGroups) {
      const st = cg.stage
      const span = Math.max(0.1, st.endFrac - st.startFrac)
      for (const c of cg.items) {
        const riseT = THREE.MathUtils.clamp((p - (st.startFrac + c.order * span * 0.3)) / Math.max(0.06, span * 0.42), 0, 1)
        const easeRise = 1 - Math.pow(1 - riseT, 3)

        let vanishT = 0
        if (cg.shatterAt !== null) {
          vanishT = THREE.MathUtils.clamp((p - (cg.shatterAt + c.order * 0.06)) / 0.08, 0, 1)
        } else {
          const retractStart = Math.max(st.startFrac + 0.1, st.endFrac - 0.1)
          vanishT = THREE.MathUtils.clamp((p - retractStart) / Math.max(0.06, st.endFrac - retractStart), 0, 1)
        }

        if (riseT > 0.01 && vanishT < 0.99) {
          c.mesh.visible = true
          visibleConstructs += 1
          const y = THREE.MathUtils.lerp(-4.0, 0.0, easeRise)
          const shrink = c.baseScale * (1 - vanishT * 0.95)
          c.mesh.position.set(c.x, y + vanishT * 0.75, c.z)
          c.mesh.scale.set(shrink, c.baseScale * (1 - vanishT * 0.55), shrink)
        } else {
          c.mesh.visible = false
        }
      }
    }
    inst.visibleConstructs = visibleConstructs

    // 2. Update BEAM_CHANNEL 3D cylinder rig
    if (inst.beamRig) {
      if (wBeam > 0.02) {
        inst.beamRig.group.visible = true
        const pulse = 0.88 + Math.sin(t * 28) * 0.16
        inst.beamRig.group.scale.set(pulse * wBeam, pulse * wBeam, 0.2 + wBeam * 0.8)
        if (inst.beamRig.outerMat.uniforms?.uOpacity) {
          inst.beamRig.outerMat.uniforms.uOpacity.value = 0.78 * wBeam
        } else {
          inst.beamRig.outerMat.opacity = 0.72 * wBeam
        }
        inst.beamRig.innerMat.opacity = 0.92 * wBeam
      } else {
        inst.beamRig.group.visible = false
      }
    }

    // 3. Update RADIAL_BURST 3D shockwave ring (XZ radial expansion) & sphere
    if (inst.burstRig) {
      if (wBurst > 0.02) {
        inst.burstRig.group.visible = true
        const rScale = 0.8 + burstLocalP * 6.5
        inst.burstRig.ringMesh.scale.set(rScale, 1, rScale)
        inst.burstRig.sphereMesh.scale.setScalar(0.6 + burstLocalP * 3.4)
        inst.burstRig.sphereMesh.rotation.y = t * 2.4
        if (inst.burstRig.ringMat.uniforms?.uOpacity) {
          inst.burstRig.ringMat.uniforms.uOpacity.value = 0.88 * wBurst
        } else {
          inst.burstRig.ringMat.opacity = 0.88 * wBurst
        }
        inst.burstRig.sphereMat.opacity = 0.55 * wBurst
      } else {
        inst.burstRig.group.visible = false
      }
    }

    // 4. Update GPU-instanced particles driven by active stage kind (distinct kinematics per mode!)
    const dummy = this._dummy
    for (let i = 0; i < inst.particleCount; i += 1) {
      const seed = inst.seeds[i]
      const orbitAngle = seed.angle + t * seed.speed

      // Base orbit pose (AURA_SWIRL / CONSTRUCT_ARRAY)
      const orbitR = seed.radius * (1.0 + wConstruct * 0.45)
      let x = Math.cos(orbitAngle) * orbitR
      let y = 0.2 + ((seed.height + t * 0.9) % 3.8)
      let z = Math.sin(orbitAngle) * orbitR

      const travel = (seed.streamPhase + t * 1.85) % 1.0
      if (wBeam >= Math.max(wSwarm, wBurst) && wBeam > 0.05) {
        // Linear high-speed beam stream tightly down -Z
        const bx = Math.cos(orbitAngle * 2.0) * 0.45
        const by = 1.5 + Math.sin(orbitAngle * 2.0) * 0.45
        const bz = THREE.MathUtils.lerp(-0.5, -18.0, travel)
        x = THREE.MathUtils.lerp(x, bx, wBeam)
        y = THREE.MathUtils.lerp(y, by, wBeam)
        z = THREE.MathUtils.lerp(z, bz, wBeam)
      } else if (wBurst >= wSwarm && wBurst > 0.05) {
        // Radial explosive shell expanding outward in all directions
        const expR = 0.6 + burstLocalP * 8.5 + seed.streamPhase * 1.4
        const rx = Math.cos(seed.angle) * expR
        const ry = 0.4 + Math.sin(seed.streamPhase * Math.PI) * (1.2 + burstLocalP * 3.8)
        const rz = Math.sin(seed.angle) * expR
        x = THREE.MathUtils.lerp(x, rx, wBurst)
        y = THREE.MathUtils.lerp(y, ry, wBurst)
        z = THREE.MathUtils.lerp(z, rz, wBurst)
      } else if (wSwarm > 0.05) {
        // High-speed directional or omni razor swarm
        let sx
        let sy
        let sz
        if (activeSwarmForward) {
          sz = THREE.MathUtils.lerp(1.4, -11.8, travel)
          const waveX = Math.sin(travel * 10.0 + seed.angle + t * 8.0) * (1.1 + travel * 0.7)
          const waveY = Math.cos(travel * 8.0 + seed.angle - t * 6.5) * 0.65
          sx = seed.streamLaneX * (0.55 + travel * 0.55) + waveX * 0.45
          sy = THREE.MathUtils.clamp(seed.streamLaneY + waveY, 0.25, 4.1)
        } else {
          const expR = 1.5 + travel * 8.5
          sx = Math.cos(orbitAngle * 1.4) * expR
          sy = 0.5 + travel * 3.5
          sz = Math.sin(orbitAngle * 1.4) * expR
        }
        x = THREE.MathUtils.lerp(x, sx, wSwarm)
        y = THREE.MathUtils.lerp(y, sy, wSwarm)
        z = THREE.MathUtils.lerp(z, sz, wSwarm)
      }

      dummy.position.set(x, y, z)
      dummy.rotation.set(
        seed.angle + t * seed.spin,
        orbitAngle + wSwarm * 2.5,
        seed.streamPhase * 6.28 + t * (seed.spin * 0.7),
      )
      const sz = seed.scale * (1.0 + Math.max(wSwarm, wBurst, wBeam) * 0.45) * Math.max(0.05, tailFade)
      dummy.scale.set(sz * (1.0 + wSwarm * 0.4), sz, sz)
      dummy.updateMatrix()
      inst.instancedParticles.setMatrixAt(i, dummy.matrix)
    }
    inst.instancedParticles.instanceMatrix.needsUpdate = true
    if (inst.particleMat.uniforms?.uOpacity) {
      inst.particleMat.uniforms.uOpacity.value = Math.max(0, 0.96 * tailFade)
    } else {
      inst.particleMat.opacity = Math.max(0, 0.96 * tailFade)
    }

    // 5. Deterministic (frame-rate independent!) slicing arcs
    inst.sliceStrength = wSlash * tailFade
    inst.slashMat.opacity = inst.sliceStrength * 0.88
    for (const arc of inst.slashArcs) {
      if (inst.sliceStrength > 0.05) {
        arc.mesh.visible = true
        const cycle = (t * 4.5 + arc.phase) % 1.0
        const s = 0.75 + cycle * 1.9
        arc.mesh.scale.set(s, s, s)
        arc.mesh.rotation.z = arc.baseRotZ + t * 6.0
      } else {
        arc.mesh.visible = false
      }
    }

    const forwardPull = Math.max(wSwarm, wBeam)
    inst.auraLight.intensity = (4.2 + wConstruct * 2.0 + Math.max(wSwarm, wBeam, wBurst) * 3.4) * tailFade
    inst.auraLight.position.set(0, 2.3, THREE.MathUtils.lerp(-0.5, -6.8, forwardPull))
  }

  _disposeInstance(inst) {
    if (!inst) return
    if (inst.group?.parent) inst.group.parent.remove(inst.group)
    // Explicitly dispose InstancedMesh to release WebGL instanceMatrix & instanceColor buffers (r187)
    inst.instancedParticles?.dispose?.()
    for (const g of inst.ownedGeometries || []) g?.dispose?.()
    for (const m of inst.ownedMaterials || []) m?.dispose?.()
  }

  dispose() {
    while (this._active.length > 0) {
      this._disposeInstance(this._active.pop())
    }
    if (this._root.parent) this._root.parent.remove(this._root)
  }
}
