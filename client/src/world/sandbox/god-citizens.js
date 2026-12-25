// Phase 2B: Recolored & Trimmed God-Base Citizen NPCs.
// Reuses the existing embedded 3D god packs (zero extra bundle weight):
// 1. Strips all god-specific held items (userData.item -> hidden).
// 2. Cuts down / shrinks unique hats, crowns, horns, wings & extensive 3D body shapes so they read as grounded everyday citizens.
// 3. Recolors them cleanly with ported MyR5 surface finishes + 50% cloth/hero ASCII clarity pull-out.
import {loadGuidePack} from '../../../../scaffold/interface/genesis/spatial/pack.mjs'
import {createMyr5Material, MYR5_SURFACE_STYLES} from './myr5-shading.js'

export const GOD_CITIZEN_SPECS = Object.freeze([
  {
    id: 'cit-hermes', baseGod: 'hermes', name: 'Courier Citizen',
    surfaceId: MYR5_SURFACE_STYLES.clay_soft, finish: 'watercolor',
    primary: '#4ecdc4', secondary: '#1c3b47', accent: '#ffe66d',
    home: [-44, -18], roamR: 15, speed: 1.85,
  },
  {
    id: 'cit-athena', baseGod: 'athena', name: 'Architect Citizen',
    surfaceId: MYR5_SURFACE_STYLES.ceramic_gold, finish: 'pearl',
    primary: '#c97b63', secondary: '#36212c', accent: '#80ed99',
    home: [-32, -8], roamR: 13, speed: 1.45,
  },
  {
    id: 'cit-apollo', baseGod: 'apollo', name: 'Artisan Citizen',
    surfaceId: MYR5_SURFACE_STYLES.satin_skin, finish: 'marbled',
    primary: '#7289da', secondary: '#202642', accent: '#ff9ebb',
    home: [24, 46], roamR: 11, speed: 1.5,
  },
  {
    id: 'cit-brigid', baseGod: 'brigid', name: 'Meadow Weaver',
    surfaceId: MYR5_SURFACE_STYLES.mycelium, finish: 'watercolor',
    primary: '#8ac926', secondary: '#243b1e', accent: '#ffca3a',
    home: [46, -18], roamR: 16, speed: 1.55,
  },
  {
    id: 'cit-thoth', baseGod: 'thoth', name: 'Archivist Citizen',
    surfaceId: MYR5_SURFACE_STYLES.abyssal_pearl, finish: 'glaze',
    primary: '#ff6b6b', secondary: '#3b1c2e', accent: '#4ecdc4',
    home: [-56, -24], roamR: 15, speed: 1.4,
  },
  {
    id: 'cit-iris', baseGod: 'iris', name: 'Scout Citizen',
    surfaceId: MYR5_SURFACE_STYLES.amethyst_facet, finish: 'pearl',
    primary: '#f4a261', secondary: '#2a223d', accent: '#2ec4b6',
    home: [56, -6], roamR: 16, speed: 1.75,
  },
])

const PROTRUSION_NAME_RE = /hat|helm|crown|crest|horn|wing|halo|plume|feather|cape|tail|aura|orb|staff|spear|sword|trident|hammer|shield|bow|lyre|scroll|book|lantern|torch|item|weapon|prop/i

/**
 * Strips god-specific items and cuts down unique hats & 3D extensive body protrusions
 * (both by node name AND by vertex-envelope clamping above head crown / outside torso width).
 * Returns telemetry metrics for verification tests.
 */
export function stripAndTrimGodToCitizen(THREE, root) {
  let itemsRemoved = 0
  let nodesTrimmed = 0
  let verticesClamped = 0

  root.updateMatrixWorld(true)
  const fullBox = new THREE.Box3().setFromObject(root)
  const fullSize = fullBox.getSize(new THREE.Vector3())
  const fullCenter = fullBox.getCenter(new THREE.Vector3())
  const height = Math.max(0.5, fullSize.y)
  // Core everyday citizen silhouette bounds: trims tall hats/crowns above 84% height & wide wings/shoulder shapes
  const crownCutY = fullBox.min.y + height * 0.84
  const maxHalfXZ = Math.max(0.32, height * 0.19)

  root.traverse(node => {
    if (node.userData?.item) {
      node.visible = false
      itemsRemoved++
      return
    }
    if (node !== root && PROTRUSION_NAME_RE.test(node.name || '')) {
      if (/item|staff|spear|sword|trident|hammer|shield|bow|lyre|scroll|weapon|prop/i.test(node.name || '')) {
        node.visible = false
        itemsRemoved++
      } else {
        node.scale.multiplyScalar(0.45)
        nodesTrimmed++
      }
      return
    }
    if (node.isMesh && node.geometry?.attributes?.position) {
      // Clone geometry before mutating vertices so shared buffers are never corrupted
      const geo = node.geometry.clone()
      const pos = geo.attributes.position
      const v = new THREE.Vector3()
      const invWorld = new THREE.Matrix4().copy(node.matrixWorld).invert()
      let touched = false
      for (let i = 0; i < pos.count; i++) {
        v.fromBufferAttribute(pos, i).applyMatrix4(node.matrixWorld)
        let changed = false
        // Cut down tall hats / crowns / crests above crownCutY (compress to 35% of excess)
        if (v.y > crownCutY) {
          v.y = crownCutY + (v.y - crownCutY) * 0.35
          changed = true
        }
        // Cut down wide wings / extensive 3D shoulder / back protrusions beyond citizen torso envelope
        const dx = v.x - fullCenter.x
        const dz = v.z - fullCenter.z
        const r = Math.hypot(dx, dz)
        const waistBias = v.y > fullBox.min.y + height * 0.42 ? maxHalfXZ : maxHalfXZ * 1.15
        if (r > waistBias) {
          const targetR = waistBias + (r - waistBias) * 0.42
          const k = targetR / r
          v.x = fullCenter.x + dx * k
          v.z = fullCenter.z + dz * k
          changed = true
        }
        if (changed) {
          v.applyMatrix4(invWorld)
          pos.setXYZ(i, v.x, v.y, v.z)
          verticesClamped++
          touched = true
        }
      }
      if (touched) {
        pos.needsUpdate = true
        geo.computeBoundingBox()
        geo.computeBoundingSphere()
        node.geometry = geo
      }
    }
  })

  return {itemsRemoved, nodesTrimmed, verticesClamped}
}

export function createGodCitizenNPCs({THREE, GLTFLoader, bytesOf, scene, ground, lean = false}) {
  const group = new THREE.Group()
  group.name = 'recolored-god-citizens'
  scene.add(group)
  const agents = []
  const specs = lean ? GOD_CITIZEN_SPECS.slice(0, 3) : GOD_CITIZEN_SPECS
  const disposers = []

  for (let i = 0; i < specs.length; i++) {
    const spec = specs[i]
    const citizenMat = createMyr5Material(THREE, {
      surfaceId: spec.surfaceId,
      finish: spec.finish,
      primary: spec.primary,
      secondary: spec.secondary,
      accent: spec.accent,
      clarity: true,
    })

    const agent = {
      spec,
      root: null,
      pack: null,
      rig: null,
      trimStats: null,
      x: spec.home[0],
      z: spec.home[1],
      yaw: i * 1.1,
      goalX: spec.home[0],
      goalZ: spec.home[1],
      wait: 0.8 + i * 0.5,
      strides: 0,
      mood: i * 1.7,
      walkBlend: 0,
    }
    agents.push(agent)

    if (GLTFLoader && bytesOf) {
      ;(async () => {
        try {
          const pack = await loadGuidePack(THREE, GLTFLoader, bytesOf('god-' + spec.baseGod))
          pack.root.scale.multiplyScalar(0.50) // grounded everyday citizen height
          const trimStats = stripAndTrimGodToCitizen(THREE, pack.root)
          pack.root.traverse(o => {
            if (o.isMesh && o.visible) {
              o.castShadow = !lean
              o.receiveShadow = false
              o.frustumCulled = false
              o.material = citizenMat
              o.userData.godCitizen = spec.id
            }
          })
          pack.root.position.set(agent.x, ground(agent.x, agent.z), agent.z)
          pack.root.rotation.y = agent.yaw
          group.add(pack.root)
          agent.root = pack.root
          agent.pack = pack
          agent.trimStats = trimStats
          disposers.push(() => pack.dispose())
        } catch { /* offline template absent in minimal unit tests */ }
      })()
    }
  }

  return {
    group,
    agents,
    update(dt, playerPos, frozen = false) {
      if (frozen) return
      for (let i = 0; i < agents.length; i++) {
        const a = agents[i]
        if (!a.root) continue
        a.mood += dt
        const nearPlayer = playerPos && Math.hypot(playerPos.x - a.x, playerPos.z - a.z) < 3.6
        let speed = 0
        if (nearPlayer) {
          const want = Math.atan2(playerPos.x - a.x, playerPos.z - a.z)
          a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 6)
        } else if (a.wait > 0) {
          a.wait -= dt
          if (a.wait <= 0) {
            const ang = (a.mood * 1.3 + i) % (Math.PI * 2)
            const rad = a.spec.roamR * (0.35 + ((i * 53) % 100) / 160)
            a.goalX = a.spec.home[0] + Math.cos(ang) * rad
            a.goalZ = a.spec.home[1] + Math.sin(ang) * rad
          }
        } else {
          const dx = a.goalX - a.x, dz = a.goalZ - a.z, d = Math.hypot(dx, dz)
          if (d < 0.6) a.wait = 1.8 + (i % 4) * 0.6
          else {
            speed = a.spec.speed
            const step = Math.min(d, speed * dt)
            a.x += (dx / d) * step; a.z += (dz / d) * step
            a.strides += step / 1.4
            const want = Math.atan2(dx, dz)
            a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 5)
          }
        }
        a.walkBlend += ((speed > 0.1 ? 1 : 0) - a.walkBlend) * Math.min(1, dt * 7)
        a.root.position.set(a.x, ground(a.x, a.z), a.z)
        a.root.rotation.y = a.yaw
        a.pack.pose(0, a.mood, {breathing: a.mood, breathe: 1, strides: a.strides, walk: a.walkBlend})
      }
    },
    dispose() {
      group.removeFromParent()
      for (const fn of disposers) fn()
    },
  }
}
