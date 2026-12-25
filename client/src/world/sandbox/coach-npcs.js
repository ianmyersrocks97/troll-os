// Phase 1: Ported 3D MyR5 Coach NPCs (including wildlife quadruped, flyer, monolith, shellcap, pearo, shard, wisp & blob variants).
// Uses offline-embedded MyR5 coach GLB heads when available (fallback to matching procedural silhouettes in Node/tests),
// shaded with the ported MyR5 PBR + palette-finish system and autonomous roaming + player interaction hooks.
import {createMyr5Material, ensureCylindricalUVs, MYR5_SURFACE_STYLES} from './myr5-shading.js'

export const COACH_ROSTER = Object.freeze([
  {
    id: 'pearo-4', name: 'Coach Pearo', role: 'Mobility & Core', archetype: 'biped',
    surfaceId: MYR5_SURFACE_STYLES.ceramic_gold, finish: 'pearl',
    primary: '#7be8c4', secondary: '#244d4a', accent: '#ffe18c',
    zone: 'homestead', home: [26, 42], roamR: 11, speed: 1.55,
    tip: 'Coach Pearo: Keep shoulders stacked — try Tab + 3 for a Hollow Purple stretch!',
  },
  {
    id: 'quad-4', name: 'Wildstalker Coach', role: 'Wildlife Agility', archetype: 'quadruped',
    surfaceId: MYR5_SURFACE_STYLES.bark_root, finish: 'marbled',
    primary: '#c9884c', secondary: '#3e271c', accent: '#7ff29c',
    zone: 'meadow', home: [48, -10], roamR: 16, speed: 2.35,
    tip: 'Wildstalker Coach: Sprint across the meadow hills with Shift + W!',
  },
  {
    id: 'tanka-4', name: 'Monolith Coach', role: 'Strength & Armor', archetype: 'heavy',
    surfaceId: MYR5_SURFACE_STYLES.storm_armor, finish: 'brushed-metal',
    primary: '#6688c9', secondary: '#1c243d', accent: '#7ae8ff',
    zone: 'city', home: [-36, -16], roamR: 14, speed: 1.25,
    tip: 'Monolith Coach: Test your power — blast a skyscraper shaft with Blue or Purple!',
  },
  {
    id: 'flyer-1', name: 'Aero Wing Coach', role: 'Sky Cadence', archetype: 'flyer',
    surfaceId: MYR5_SURFACE_STYLES.abyssal_pearl, finish: 'glaze',
    primary: '#5fd4ff', secondary: '#1a2f52', accent: '#ffd37a',
    zone: 'city', home: [-52, -2], roamR: 18, speed: 2.1,
    tip: 'Aero Wing Coach: Press O anytime to dial spell & hero ASCII clarity!',
  },
  {
    id: 'shellcap-3', name: 'Mycelia Coach', role: 'Wildlife Recovery', archetype: 'biped',
    surfaceId: MYR5_SURFACE_STYLES.mycelium, finish: 'watercolor',
    primary: '#e8789a', secondary: '#451c33', accent: '#ffcf88',
    zone: 'meadow', home: [60, -24], roamR: 15, speed: 1.4,
    tip: 'Mycelia Coach: Press K to shift the entire world into an Alien Biome!',
  },
  {
    id: 'shard-3', name: 'Prism Coach', role: 'Focus & Precision', archetype: 'tall',
    surfaceId: MYR5_SURFACE_STYLES.amethyst_facet, finish: 'glitter',
    primary: '#b97aff', secondary: '#2c174a', accent: '#80f5ff',
    zone: 'city', home: [-28, -28], roamR: 14, speed: 1.65,
    tip: 'Prism Coach: Every alien city skyscraper is crowned with a biome-matched topper!',
  },
  {
    id: 'wisp-1', name: 'Ember Wisp Coach', role: 'Breath & Tempo', archetype: 'hover',
    surfaceId: MYR5_SURFACE_STYLES.basalt_lava, finish: 'pearl',
    primary: '#ff7a45', secondary: '#361519', accent: '#ffe066',
    zone: 'homestead', home: [42, 41], roamR: 12, speed: 1.8,
    tip: 'Ember Wisp Coach: Press Shift+R whenever you want to rebuild blasted towers.',
  },
  {
    id: 'blob-2', name: 'Gelatin Coach', role: 'Wildlife Flow', archetype: 'quadruped',
    surfaceId: MYR5_SURFACE_STYLES.gelatin_coat, finish: 'glaze',
    primary: '#66f2b8', secondary: '#174238', accent: '#c9ff8a',
    zone: 'meadow', home: [36, -32], roamR: 14, speed: 1.6,
    tip: 'Gelatin Coach: You can walk straight from your Voxel Homestead into the City & Wilds!',
  },
])

function buildProceduralHead(THREE, spec, mat) {
  let geo
  if (spec.archetype === 'quadruped') geo = new THREE.BoxGeometry(0.46, 0.34, 0.56)
  else if (spec.archetype === 'heavy') geo = new THREE.OctahedronGeometry(0.32, 0)
  else if (spec.archetype === 'flyer') geo = new THREE.ConeGeometry(0.28, 0.52, 6)
  else geo = new THREE.IcosahedronGeometry(0.28, 1)
  ensureCylindricalUVs(THREE, geo)
  return new THREE.Mesh(geo, mat)
}

function buildCoachBody(THREE, spec, bodyMat, accentMat, clothMat, geos) {
  const track = g => { geos.push(g); return g }
  const root = new THREE.Group()
  const limbs = []

  if (spec.archetype === 'quadruped') {
    // Wildlife quadruped coach silhouette (4 articulated legs + arched back + tail crest)
    const torso = new THREE.Mesh(track(new THREE.BoxGeometry(0.56, 0.44, 0.96)), bodyMat)
    torso.position.set(0, 0.78, 0)
    const crest = new THREE.Mesh(track(new THREE.ConeGeometry(0.18, 0.48, 5)), accentMat)
    crest.position.set(0, 1.06, -0.15); crest.rotation.x = -0.55
    const mantle = new THREE.Mesh(track(new THREE.BoxGeometry(0.62, 0.14, 0.56)), clothMat)
    mantle.position.set(0, 1.02, 0.05)
    root.add(torso, crest, mantle)
    const legGeo = track(new THREE.CylinderGeometry(0.085, 0.065, 0.62, 7))
    for (const [lx, lz] of [[-0.22, 0.34], [0.22, 0.34], [-0.22, -0.34], [0.22, -0.34]]) {
      const leg = new THREE.Mesh(legGeo, bodyMat)
      leg.position.set(lx, 0.32, lz)
      root.add(leg)
      limbs.push({mesh: leg, phase: lz > 0 ? (lx > 0 ? 0 : Math.PI) : (lx > 0 ? Math.PI : 0)})
    }
    const headSocket = new THREE.Group()
    headSocket.position.set(0, 1.04, 0.52)
    root.add(headSocket)
    return {root, headSocket, limbs, hover: false}
  }

  // Biped / Heavy / Flyer / Hover Coach silhouettes with flowing MyR5 shoulder mantle (cloth tagged for 50% clarity)
  const scaleW = spec.archetype === 'heavy' ? 1.32 : spec.archetype === 'tall' ? 0.88 : 1.0
  const scaleH = spec.archetype === 'tall' ? 1.24 : spec.archetype === 'heavy' ? 1.1 : 1.0
  const torso = new THREE.Mesh(track(new THREE.CylinderGeometry(0.24 * scaleW, 0.19 * scaleW, 0.72 * scaleH, 10)), bodyMat)
  torso.position.set(0, 0.92 * scaleH, 0)
  const cape = new THREE.Mesh(track(new THREE.CylinderGeometry(0.26 * scaleW, 0.38 * scaleW, 0.78 * scaleH, 8, 1, true, Math.PI * 0.65, Math.PI * 0.7)), clothMat)
  cape.position.set(0, 0.88 * scaleH, -0.06)
  const collar = new THREE.Mesh(track(new THREE.TorusGeometry(0.24 * scaleW, 0.05, 6, 12)), accentMat)
  collar.position.set(0, 1.26 * scaleH, 0); collar.rotation.x = Math.PI / 2
  root.add(torso, cape, collar)

  if (spec.archetype === 'flyer') {
    const wingGeo = track(new THREE.BoxGeometry(0.75, 0.36, 0.05))
    for (const s of [-1, 1]) {
      const w = new THREE.Mesh(wingGeo, clothMat)
      w.position.set(s * 0.56, 1.18 * scaleH, -0.16)
      w.rotation.y = s * -0.25
      root.add(w)
      limbs.push({mesh: w, wing: s, phase: 0})
    }
  } else {
    const armGeo = track(new THREE.CylinderGeometry(0.075 * scaleW, 0.065 * scaleW, 0.56 * scaleH, 7))
    const legGeo = track(new THREE.CylinderGeometry(0.09 * scaleW, 0.07 * scaleW, 0.58 * scaleH, 7))
    for (const s of [-1, 1]) {
      const arm = new THREE.Mesh(armGeo, bodyMat)
      arm.position.set(s * 0.33 * scaleW, 0.96 * scaleH, 0)
      root.add(arm)
      limbs.push({mesh: arm, phase: s > 0 ? 0 : Math.PI})
      if (spec.archetype !== 'hover') {
        const leg = new THREE.Mesh(legGeo, bodyMat)
        leg.position.set(s * 0.14 * scaleW, 0.30 * scaleH, 0)
        root.add(leg)
        limbs.push({mesh: leg, phase: s > 0 ? Math.PI : 0})
      }
    }
  }

  const headSocket = new THREE.Group()
  headSocket.position.set(0, 1.54 * scaleH, 0)
  root.add(headSocket)
  return {root, headSocket, limbs, hover: spec.archetype === 'hover' || spec.archetype === 'flyer'}
}

export function createCoachNPCs({THREE, GLTFLoader = null, bytesOf = null, scene, ground, lean = false}) {
  const group = new THREE.Group()
  group.name = 'myr5-coach-npcs'
  scene.add(group)
  const ownedGeos = []
  const agents = []
  const loader = GLTFLoader ? new GLTFLoader() : null

  for (let i = 0; i < COACH_ROSTER.length; i++) {
    const spec = COACH_ROSTER[i]
    const bodyMat = createMyr5Material(THREE, {
      surfaceId: spec.surfaceId, finish: spec.finish,
      primary: spec.primary, secondary: spec.secondary, accent: spec.accent,
      clarity: true,
    })
    const accentMat = createMyr5Material(THREE, {
      surfaceId: MYR5_SURFACE_STYLES.ceramic_gold, finish: 'polished-metal',
      primary: spec.accent, secondary: spec.secondary, accent: '#ffffff',
      emissiveIntensity: 0.55, clarity: true,
    })
    const clothMat = createMyr5Material(THREE, {
      surfaceId: MYR5_SURFACE_STYLES.satin_skin, finish: 'watercolor',
      primary: spec.secondary, secondary: '#141122', accent: spec.accent,
      clarity: true, side: THREE.DoubleSide,
    })

    const built = buildCoachBody(THREE, spec, bodyMat, accentMat, clothMat, ownedGeos)
    const fallbackHead = buildProceduralHead(THREE, spec, bodyMat)
    ownedGeos.push(fallbackHead.geometry)
    built.headSocket.add(fallbackHead)

    // Load embedded MyR5 Coach Head GLB if bundled in offline template
    if (loader && bytesOf) {
      const tpl = typeof document !== 'undefined' ? document.getElementById('coach-' + spec.id) : null
      if (tpl) {
        try {
          const buf = bytesOf('coach-' + spec.id)
          loader.parse(buf, '', gltf => {
            const headRoot = gltf.scene
            const box = new THREE.Box3().setFromObject(headRoot)
            const sz = box.getSize(new THREE.Vector3())
            const ctr = box.getCenter(new THREE.Vector3())
            const maxDim = Math.max(0.001, sz.x, sz.y, sz.z)
            const targetSize = spec.archetype === 'heavy' ? 0.62 : 0.50
            const sc = targetSize / maxDim
            headRoot.scale.setScalar(sc)
            headRoot.position.set(-ctr.x * sc, -box.min.y * sc - 0.08, -ctr.z * sc)
            headRoot.traverse(o => {
              if (o.isMesh) {
                ensureCylindricalUVs(THREE, o.geometry)
                o.material = bodyMat
                o.castShadow = !lean
                o.receiveShadow = !lean
                o.userData.coachNpc = spec.id
              }
            })
            built.headSocket.remove(fallbackHead)
            built.headSocket.add(headRoot)
          }, () => { /* keep procedural fallback */ })
        } catch { /* keep procedural fallback */ }
      }
    }

    built.root.traverse(o => {
      if (o.isMesh) { o.castShadow = !lean; o.receiveShadow = !lean; o.userData.coachNpc = spec.id }
    })
    const [hx, hz] = spec.home
    const hy = ground(hx, hz)
    built.root.position.set(hx, hy, hz)
    built.root.userData.coachNpc = spec.id
    group.add(built.root)

    agents.push({
      spec,
      root: built.root,
      headSocket: built.headSocket,
      limbs: built.limbs,
      hover: built.hover,
      x: hx, z: hz, yaw: i * 0.9,
      goalX: hx, goalZ: hz, wait: 0.5 + i * 0.4,
      phase: i * 1.3,
      greetCooldown: 0,
    })
  }

  function pickGoal(a) {
    const ang = Math.random() * Math.PI * 2
    const rad = a.spec.roamR * (0.35 + Math.random() * 0.65)
    a.goalX = a.spec.home[0] + Math.cos(ang) * rad
    a.goalZ = a.spec.home[1] + Math.sin(ang) * rad
  }

  return {
    group,
    agents,
    list: () => agents.map(a => ({id: a.spec.id, name: a.spec.name, role: a.spec.role, x: a.x, z: a.z})),
    interact(id) {
      const a = agents.find(n => n.spec.id === id)
      if (!a) return null
      a.wait = 3.5
      return {id: a.spec.id, name: a.spec.name, role: a.spec.role, message: a.spec.tip, at: a.root.position.clone()}
    },
    nearest(pos, maxDist = 4.5) {
      let best = null, bestD = maxDist
      for (const a of agents) {
        const d = Math.hypot(a.x - pos.x, a.z - pos.z)
        if (d < bestD) { bestD = d; best = a }
      }
      return best ? {id: best.spec.id, name: best.spec.name, role: best.spec.role, dist: bestD} : null
    },
    update(dt, playerPos, frozen = false) {
      if (frozen) return
      for (const a of agents) {
        a.phase += dt * 5.2
        if (a.greetCooldown > 0) a.greetCooldown -= dt
        const distPlayer = playerPos ? Math.hypot(playerPos.x - a.x, playerPos.z - a.z) : 99
        if (distPlayer < 4.0) {
          // Turn gently toward player when nearby
          const wantYaw = Math.atan2(playerPos.x - a.x, playerPos.z - a.z)
          a.yaw += Math.atan2(Math.sin(wantYaw - a.yaw), Math.cos(wantYaw - a.yaw)) * Math.min(1, dt * 6)
        } else if (a.wait > 0) {
          a.wait -= dt
          if (a.wait <= 0) pickGoal(a)
        } else {
          const dx = a.goalX - a.x, dz = a.goalZ - a.z, d = Math.hypot(dx, dz)
          if (d < 0.6) {
            a.wait = 1.6 + Math.random() * 2.4
          } else {
            const step = Math.min(d, a.spec.speed * dt)
            a.x += (dx / d) * step; a.z += (dz / d) * step
            const wantYaw = Math.atan2(dx, dz)
            a.yaw += Math.atan2(Math.sin(wantYaw - a.yaw), Math.cos(wantYaw - a.yaw)) * Math.min(1, dt * 5)
          }
        }
        const gy = ground(a.x, a.z)
        const lift = a.hover ? 0.55 + Math.sin(a.phase * 0.7) * 0.22 : Math.abs(Math.sin(a.phase)) * 0.04
        a.root.position.set(a.x, gy + lift, a.z)
        a.root.rotation.y = a.yaw
        a.headSocket.rotation.y = Math.sin(a.phase * 0.45) * 0.14
        const moving = a.wait <= 0 && distPlayer >= 4.0
        for (const l of a.limbs) {
          if (l.wing) l.mesh.rotation.z = l.wing * (0.25 + Math.sin(a.phase * 1.4) * 0.35)
          else l.mesh.rotation.x = moving ? Math.sin(a.phase + l.phase) * 0.48 : 0
        }
      }
    },
    dispose() {
      group.removeFromParent()
      for (const g of ownedGeos) g.dispose()
    },
  }
}
