// Phase 2: 64-Bit Retro Procedural NPC Generator (adapted from city-pin-b42edd3/src/characters/ garments, catalog & palettes).
// Uses InstancedMesh pooling + ported MyR5 shading (50% cloth/hero clarity pull-out) so 32+ diverse retro NPCs draw in ~6 calls.
import {createMyr5Material, MYR5_SURFACE_STYLES} from './myr5-shading.js'

export const RETRO_STYLES = Object.freeze([
  {id: 'norse_cloak', family: 'human', label: 'Norse Tunic & Cloak', cloth: '#395a88', trim: '#e0a93f', skin: '#d8a884', hair: '#2c1e16', finish: 'watercolor', hat: 'none', cloak: true},
  {id: 'shinto_kariginu', family: 'human', label: 'Shinto Kariginu', cloth: '#b83c52', trim: '#f2e6d0', skin: '#e0b896', hair: '#18141c', finish: 'pearl', hat: 'cap', cloak: true},
  {id: 'cyber_bomber', family: 'human', label: 'Cyber Bomber', cloth: '#2a3358', trim: '#5df2ff', skin: '#a87052', hair: '#ff4f9a', finish: 'glaze', hat: 'visor', cloak: false},
  {id: 'greek_chiton', family: 'human', label: 'Chiton & Himation', cloth: '#e0d6c2', trim: '#d6a43e', skin: '#c98a66', hair: '#3b2416', finish: 'matte', hat: 'band', cloak: true},
  {id: 'astrologer_robe', family: 'alien', label: 'Astrologer Cloak', cloth: '#4a2678', trim: '#ffc27a', skin: '#74d6a0', hair: '#b8ff70', finish: 'marbled', hat: 'antennae', cloak: true},
  {id: 'egyptian_collar', family: 'human', label: 'Kalasiris & Collar', cloth: '#256c78', trim: '#f5c249', skin: '#9a6445', hair: '#161218', finish: 'glitter', hat: 'band', cloak: false},
  {id: 'street_hoodie', family: 'alien', label: 'Retro Street Hoodie', cloth: '#683068', trim: '#ff7a45', skin: '#9f8ae8', hair: '#6ff0da', finish: 'watercolor', hat: 'antennae', cloak: false},
  {id: 'explorer_gear', family: 'robot', label: 'Circuit Explorer', cloth: '#3b4a5e', trim: '#70f0d8', skin: '#7c8ca6', hair: '#ffcf5a', finish: 'brushed-metal', hat: 'visor', cloak: true},
])

function seededRng(seed) {
  let s = (seed >>> 0) || 1
  return () => {
    s = (s + 0x6d2b79f5) | 0
    let t = Math.imul(s ^ (s >>> 15), 1 | s)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

export function generateRetroNpcDefinitions(count = 32, seed = 2026) {
  const rand = seededRng(seed)
  const zones = [
    {zone: 'city', cx: -48, cz: -14, r: 28},
    {zone: 'city', cx: -32, cz: -28, r: 22},
    {zone: 'homestead', cx: 32, cz: 46, r: 16},
    {zone: 'meadow', cx: 48, cz: -12, r: 26},
  ]
  const defs = []
  for (let i = 0; i < count; i++) {
    const style = RETRO_STYLES[i % RETRO_STYLES.length]
    const z = zones[i % zones.length]
    const a = rand() * Math.PI * 2
    const rad = z.r * (0.2 + rand() * 0.8)
    defs.push({
      id: `retro-${i}`,
      styleId: style.id,
      family: style.family,
      label: style.label,
      style,
      zone: z.zone,
      homeX: z.cx + Math.cos(a) * rad,
      homeZ: z.cz + Math.sin(a) * rad,
      roamR: 9 + rand() * 11,
      speed: 1.2 + rand() * 1.1,
      scale: 0.90 + rand() * 0.22,
      phase: rand() * Math.PI * 2,
    })
  }
  return defs
}

export function createRetroNPCCrowd({THREE, scene, ground, count = 32, seed = 2026, lean = false}) {
  const effectiveCount = lean ? Math.min(18, count) : count
  const defs = generateRetroNpcDefinitions(effectiveCount, seed)
  const group = new THREE.Group()
  group.name = 'retro-64bit-npcs'
  scene.add(group)

  // Shared 64-bit low-poly retro geometries (InstancedMesh pooled -> 6 draw calls for the entire crowd!)
  const geos = {
    torso: new THREE.CylinderGeometry(0.20, 0.27, 0.68, 6), // 64-bit retro garment loft silhouette
    head: new THREE.BoxGeometry(0.30, 0.32, 0.30),
    limb: new THREE.BoxGeometry(0.11, 0.50, 0.11),
    cloak: new THREE.BoxGeometry(0.46, 0.66, 0.06),
    trim: new THREE.BoxGeometry(0.34, 0.09, 0.34), // visor / hat / headband / collar
    eye: new THREE.BoxGeometry(0.22, 0.06, 0.04),
  }

  // Ported MyR5 materials with 50% cloth & hero clarity pull-out
  const mats = {
    cloth: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.clay_soft, finish: 'watercolor', primary: '#ffffff', secondary: '#8a869a', accent: '#ffffff', clarity: true}),
    skin: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.satin_skin, finish: 'matte', primary: '#ffffff', secondary: '#9a94a0', accent: '#ffffff', clarity: true}),
    trim: createMyr5Material(THREE, {surfaceId: MYR5_SURFACE_STYLES.ceramic_gold, finish: 'polished-metal', primary: '#ffffff', secondary: '#7a7588', accent: '#ffffff', clarity: true}),
    eye: new THREE.MeshBasicMaterial({color: '#ffffff'}),
  }

  const makePool = (geo, mat, cap) => {
    const m = new THREE.InstancedMesh(geo, mat, cap)
    m.castShadow = !lean
    m.receiveShadow = !lean
    m.frustumCulled = false
    group.add(m)
    return m
  }

  const pools = {
    torso: makePool(geos.torso, mats.cloth, effectiveCount),
    head: makePool(geos.head, mats.skin, effectiveCount),
    cloak: makePool(geos.cloak, mats.cloth, effectiveCount),
    trim: makePool(geos.trim, mats.trim, effectiveCount),
    eye: makePool(geos.eye, mats.eye, effectiveCount),
    limbs: makePool(geos.limb, mats.cloth, effectiveCount * 4),
  }

  const col = new THREE.Color()
  const agents = defs.map((d, i) => {
    pools.torso.setColorAt(i, col.set(d.style.cloth))
    pools.head.setColorAt(i, col.set(d.style.skin))
    pools.cloak.setColorAt(i, col.set(d.style.cloth).lerp(new THREE.Color(d.style.trim), 0.25))
    pools.trim.setColorAt(i, col.set(d.style.trim))
    pools.eye.setColorAt(i, col.set(d.style.family === 'human' ? '#fff4d6' : d.style.trim))
    for (let k = 0; k < 4; k++) {
      pools.limbs.setColorAt(i * 4 + k, col.set(k < 2 ? d.style.cloth : d.style.trim).multiplyScalar(k < 2 ? 0.92 : 0.72))
    }
    return {
      ...d,
      x: d.homeX,
      z: d.homeZ,
      yaw: d.phase,
      goalX: d.homeX,
      goalZ: d.homeZ,
      wait: 0.4 + (i % 5) * 0.5,
    }
  })

  for (const p of Object.values(pools)) {
    if (p.instanceColor) p.instanceColor.needsUpdate = true
  }

  const dummy = new THREE.Object3D()
  const zero = new THREE.Matrix4().makeScale(0, 0, 0)

  function update(dt, playerPos, frozen = false) {
    for (let i = 0; i < agents.length; i++) {
      const a = agents[i]
      if (!frozen) {
        a.phase += dt * 5.8
        const nearP = playerPos ? Math.hypot(playerPos.x - a.x, playerPos.z - a.z) < 3.2 : false
        if (nearP) {
          const want = Math.atan2(playerPos.x - a.x, playerPos.z - a.z)
          a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 6)
        } else if (a.wait > 0) {
          a.wait -= dt
          if (a.wait <= 0) {
            const ang = (a.phase * 1.7 + i) % (Math.PI * 2)
            const rad = a.roamR * (0.35 + ((i * 37) % 100) / 150)
            a.goalX = a.homeX + Math.cos(ang) * rad
            a.goalZ = a.homeZ + Math.sin(ang) * rad
          }
        } else {
          const dx = a.goalX - a.x, dz = a.goalZ - a.z, d = Math.hypot(dx, dz)
          if (d < 0.5) a.wait = 1.2 + (i % 4) * 0.7
          else {
            const step = Math.min(d, a.speed * dt)
            a.x += (dx / d) * step; a.z += (dz / d) * step
            const want = Math.atan2(dx, dz)
            a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 5)
          }
        }
      }

      const gy = ground(a.x, a.z)
      const s = a.scale
      const walkSwing = a.wait <= 0 ? Math.sin(a.phase) * 0.55 : 0
      const bob = a.wait <= 0 ? Math.abs(Math.sin(a.phase)) * 0.05 : 0
      const cy = Math.cos(a.yaw), sy = Math.sin(a.yaw)

      // Torso (64-bit retro garment loft)
      dummy.position.set(a.x, gy + 0.88 * s + bob, a.z)
      dummy.rotation.set(0, a.yaw, 0)
      dummy.scale.set(s, s, s)
      dummy.updateMatrix()
      pools.torso.setMatrixAt(i, dummy.matrix)

      // Head
      dummy.position.set(a.x, gy + 1.42 * s + bob, a.z)
      dummy.rotation.set(0, a.yaw + Math.sin(a.phase * 0.35) * 0.12, 0)
      dummy.scale.set(s, s, s)
      dummy.updateMatrix()
      pools.head.setMatrixAt(i, dummy.matrix)

      // Glowing retro eye/visor strip on front (+z in local space)
      dummy.position.set(a.x + sy * 0.16 * s, gy + 1.44 * s + bob, a.z + cy * 0.16 * s)
      dummy.rotation.set(0, a.yaw, 0)
      dummy.scale.set(s, s, s)
      dummy.updateMatrix()
      pools.eye.setMatrixAt(i, dummy.matrix)

      // Hat / Visor / Headband / Antennae trim
      if (a.style.hat !== 'none') {
        const ty = a.style.hat === 'antennae' ? 1.66 : a.style.hat === 'cap' ? 1.60 : 1.50
        dummy.position.set(a.x, gy + ty * s + bob, a.z)
        dummy.rotation.set(0, a.yaw, 0)
        dummy.scale.set(s * (a.style.hat === 'antennae' ? 0.5 : 1.05), s * (a.style.hat === 'antennae' ? 2.0 : 1.0), s * 1.05)
        dummy.updateMatrix()
        pools.trim.setMatrixAt(i, dummy.matrix)
      } else {
        pools.trim.setMatrixAt(i, zero)
      }

      // Flowing cloth cape/cloak behind torso
      if (a.style.cloak) {
        dummy.position.set(a.x - sy * 0.24 * s, gy + 0.86 * s + bob, a.z - cy * 0.24 * s)
        dummy.rotation.set(0.18 + Math.abs(walkSwing) * 0.28, a.yaw, 0)
        dummy.scale.set(s, s, s)
        dummy.updateMatrix()
        pools.cloak.setMatrixAt(i, dummy.matrix)
      } else {
        pools.cloak.setMatrixAt(i, zero)
      }

      // 4 limbs (2 arms + 2 legs)
      const offsets = [
        {rx: -0.28, y: 0.92, sw: walkSwing},
        {rx: 0.28, y: 0.92, sw: -walkSwing},
        {rx: -0.12, y: 0.30, sw: -walkSwing},
        {rx: 0.12, y: 0.30, sw: walkSwing},
      ]
      for (let k = 0; k < 4; k++) {
        const o = offsets[k]
        const lx = a.x + cy * o.rx * s
        const lz = a.z - sy * o.rx * s
        dummy.position.set(lx, gy + o.y * s + bob, lz)
        dummy.rotation.set(o.sw, a.yaw, 0)
        dummy.scale.set(s, s, s)
        dummy.updateMatrix()
        pools.limbs.setMatrixAt(i * 4 + k, dummy.matrix)
      }
    }
    for (const p of Object.values(pools)) p.instanceMatrix.needsUpdate = true
  }

  update(0, null, true)

  return {
    group,
    agents,
    distinctStyleCount: new Set(agents.map(a => a.styleId)).size,
    update,
    dispose() {
      group.removeFromParent()
      for (const p of Object.values(pools)) p.dispose()
      for (const g of Object.values(geos)) g.dispose()
      mats.eye.dispose()
    },
  }
}
