// Sculpted Regular City Citizens with normal multi-tone character shading in unified ASCII.
// Reuses the cleanly-proportioned rigged 3D humanoid packs already embedded in WorldTree.local.html:
// - Cleanly removes all god-specific held items (userData.item -> hidden) without distorting/squashing geometry.
// - Preserves each character's original normal multi-tone materials (skin, hair, outfits, trim) with key+rim light.
// - Full GTA street behavior: strolling sidewalks/plazas, panic/flee, tough citizens fighting back,
//   skeletal stagger ('reel') & ragdoll launch ('thrown') when punched or blasted by spells, and smooth respawn.
import {loadGuidePack} from '../../../../scaffold/interface/genesis/spatial/pack.mjs'
import {applyAsciiKeyLight} from './myr5-shading.js'
import {printPack} from './printed-body.js'
import {tagAsciiMaterial} from '../../../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

export const CITY_CITIZEN_SPECS = Object.freeze([
  // Right around City Plaza spawn (-40, -11) so the city feels immediately alive
  {id: 'cit-01', baseGod: 'hermes', name: 'Street Runner', color: '#4fd1c5', finish: 'matte', home: [-36, -15], roamR: 13, speed: 1.85, tough: false},
  {id: 'cit-02', baseGod: 'apollo', name: 'Plaza Walker', color: '#e8b058', finish: 'shiny', home: [-44, -14], roamR: 12, speed: 1.55, tough: false},
  {id: 'cit-03', baseGod: 'athena', name: 'City Commuter', color: '#7ea2e0', finish: 'matte', home: [-38, -21], roamR: 14, speed: 1.60, tough: true},
  {id: 'cit-04', baseGod: 'brigid', name: 'Corner Local', color: '#e07a68', finish: 'matte', home: [-46, -6], roamR: 12, speed: 1.50, tough: false},
  {id: 'cit-05', baseGod: 'iris', name: 'Avenue Messenger', color: '#d670a8', finish: 'shiny', home: [-31, -9], roamR: 14, speed: 1.90, tough: false},
  {id: 'cit-06', baseGod: 'prometheus', name: 'Downtown Tough', color: '#8f9eb8', finish: 'brushed-metal', home: [-42, -26], roamR: 13, speed: 1.65, tough: true},
  {id: 'cit-07', baseGod: 'hephaestus', name: 'Dock Brawler', color: '#c4845a', finish: 'matte', home: [-52, -18], roamR: 15, speed: 1.45, tough: true},
  {id: 'cit-08', baseGod: 'daedalus', name: 'District Tinker', color: '#6fd48c', finish: 'matte', home: [-34, -29], roamR: 13, speed: 1.55, tough: false},
  {id: 'cit-09', baseGod: 'loki', name: 'Alley Loafer', color: '#a884f0', finish: 'shiny', home: [-54, -8], roamR: 14, speed: 1.80, tough: true},
  {id: 'cit-10', baseGod: 'pele', name: 'Plaza Strider', color: '#f26a5b', finish: 'shiny', home: [-28, -19], roamR: 13, speed: 1.70, tough: false},
  {id: 'cit-11', baseGod: 'hera', name: 'Uptown Walker', color: '#d8c8b0', finish: 'matte', home: [-48, -30], roamR: 14, speed: 1.50, tough: false},
  {id: 'cit-12', baseGod: 'gaia', name: 'Park Stroller', color: '#78c972', finish: 'matte', home: [-24, -12], roamR: 13, speed: 1.45, tough: false},
  // Extended City Avenues + Courtyard + Meadow outskirts
  {id: 'cit-13', baseGod: 'poseidon', name: 'Harbor Citizen', color: '#58b4e8', finish: 'shiny', home: [-60, -16], roamR: 15, speed: 1.60, tough: true},
  {id: 'cit-14', baseGod: 'atlas', name: 'Heavy Lifter', color: '#b0b8c8', finish: 'polished-metal', home: [-50, -38], roamR: 14, speed: 1.35, tough: true},
  {id: 'cit-15', baseGod: 'odin', name: 'Watchman', color: '#7a8ea8', finish: 'matte', home: [26, 40], roamR: 10, speed: 1.45, tough: true},
  {id: 'cit-16', baseGod: 'merlin', name: 'Courtyard Scholar', color: '#84a8e8', finish: 'matte', home: [37, 40], roamR: 10, speed: 1.40, tough: false},
  {id: 'cit-17', baseGod: 'hermes', name: 'Meadow Jogger', color: '#64e0c8', finish: 'shiny', home: [46, -16], roamR: 16, speed: 1.95, tough: false},
  {id: 'cit-18', baseGod: 'apollo', name: 'Hillside Walker', color: '#e6c26c', finish: 'matte', home: [54, -8], roamR: 15, speed: 1.50, tough: false},
])

/**
 * Cleanly prepares an embedded character pack as a regular city citizen:
 * hides held weapons/items (userData.item) while preserving each character's original normal multi-tone materials,
 * adding clean key+rim shading and tagging them for the 'character' ASCII symbol alphabet.
 * Never flattens characters to a single block color and never squashes/distorts mesh vertices.
 */
export function prepareCitizenPack(root, lean = false) {
  let itemsHidden = 0
  let meshesStyled = 0
  root.traverse(node => {
    if (node.userData?.item) {
      node.visible = false
      itemsHidden++
      return
    }
    if (node.isMesh) {
      node.castShadow = !lean
      node.receiveShadow = false
      node.frustumCulled = false
      const mats = Array.isArray(node.material) ? node.material : [node.material]
      for (const m of mats) {
        if (!m) continue
        // Embedded glTF character packs default to metalness=1, roughness=1 when metallicRoughnessMap is present,
        // which kills diffuse Sun/Moon/streetlamp lighting and crushes characters into dark silhouettes.
        // Clamp metalness/roughness to natural cloth/skin/armor range so characters shade normally under all city lights!
        if (m.isMeshStandardMaterial) {
          m.metalness = Math.min(m.metalness ?? 0, m.metalnessMap ? 0.32 : 0.14)
          m.roughness = Math.min(m.roughness ?? 0.72, 0.72)
          m.envMapIntensity = Math.max(m.envMapIntensity || 0, 1.0)
        }
        applyAsciiKeyLight(m, 0.68)
        tagAsciiMaterial(m, 'character')
      }
      meshesStyled++
    }
  })
  return {itemsHidden, meshesStyled}
}

export function createCityCitizens({
  THREE,
  GLTFLoader = null,
  bytesOf = null,
  createRig = null,
  samplePose = null,
  scene,
  ground,
  burst = null,
  onCitizenStrikePlayer = null,
  onReady = null,
  lean = false,
}) {
  const group = new THREE.Group()
  group.name = 'city-citizens'
  scene.add(group)

  const specs = lean ? CITY_CITIZEN_SPECS.slice(0, 12) : CITY_CITIZEN_SPECS
  const agents = []
  const disposers = []
  const v = new THREE.Vector3()
  const hitPos = new THREE.Vector3()

  for (let i = 0; i < specs.length; i++) {
    const spec = specs[i]

    const agent = {
      spec,
      root: null,
      pack: null,
      rig: null,
      prepStats: null,
      x: spec.home[0],
      y: ground(spec.home[0], spec.home[1]),
      z: spec.home[1],
      vx: 0, vy: 0, vz: 0,
      yaw: (i * 1.37) % (Math.PI * 2),
      goalX: spec.home[0],
      goalZ: spec.home[1],
      wait: 0.5 + (i % 5) * 0.4,
      strides: 0,
      mood: i * 1.9,
      walkBlend: 0,
      hp: spec.tough ? 4 : 3,
      maxHp: spec.tough ? 4 : 3,
      state: 'stroll', // 'stroll' | 'flee' | 'fight' | 'stagger' | 'ko'
      stateT: 0,
      hitFlash: 0,
      fleeT: 0,
      attackCd: 1.2,
      swingHit: false,
    }
    agents.push(agent)

    if (GLTFLoader && bytesOf) {
      ;(async () => {
        try {
          const pack = await loadGuidePack(THREE, GLTFLoader, bytesOf('god-' + spec.baseGod))
          pack.root.scale.multiplyScalar(0.55)
          const prepStats = prepareCitizenPack(pack.root, lean)
          printPack(THREE, pack.root, {lean})
          const rig = typeof createRig === 'function' ? createRig(pack.root) : null
          pack.root.traverse(o => { if (o.isMesh && o.visible) o.userData.citizenId = spec.id })
          pack.root.position.set(agent.x, agent.y, agent.z)
          pack.root.rotation.y = agent.yaw
          group.add(pack.root)
          agent.root = pack.root
          agent.pack = pack
          agent.rig = rig
          agent.prepStats = prepStats
          disposers.push(() => pack.dispose())
          onReady?.(agent, i)
        } catch { /* absent in pure Node unit tests */ }
      })()
    }
  }

  function alertNearby(atX, atZ, radius = 14) {
    for (const a of agents) {
      if (a.state === 'ko' || a.state === 'stagger') continue
      const d = Math.hypot(a.x - atX, a.z - atZ)
      if (d < radius) {
        if (a.state !== 'fight') {
          a.state = 'flee'
          a.fleeT = 6.5 + Math.random() * 3.5
          a.wait = 0
        }
      }
    }
  }

  function applyHit(a, dirX, dirZ, {damage = 1, force = 7.5, lift = 3.2, isSpell = false} = {}) {
    a.hp = Math.max(0, a.hp - damage)
    a.hitFlash = 1
    const len = Math.hypot(dirX, dirZ) || 1
    const nx = dirX / len, nz = dirZ / len
    a.yaw = Math.atan2(-nx, -nz) // face the attacker as they reel/fly backward
    const ko = a.hp <= 0 || (isSpell && force >= 10)
    if (ko) {
      a.hp = 0
      a.state = 'ko'
      a.stateT = 0
      a.vx = nx * force * 1.25
      a.vy = Math.max(lift, 4.4)
      a.vz = nz * force * 1.25
    } else {
      a.state = 'stagger'
      a.stateT = 0
      a.vx = nx * force * 0.72
      a.vy = Math.max(1.2, lift * 0.45)
      a.vz = nz * force * 0.72
      a.fleeT = 8.0
    }
    hitPos.set(a.x, a.y + 1.15, a.z)
    burst?.(hitPos, ko ? '#ff9c6e' : '#ffe69a', ko ? 28 : 16, ko ? 4.2 : 2.8)
    alertNearby(a.x, a.z, isSpell ? 22 : 13)
    return ko
  }

  function respawn(a, idx) {
    const ang = (idx * 2.1 + a.mood) % (Math.PI * 2)
    const rad = Math.max(6, a.spec.roamR * 0.85)
    a.x = a.spec.home[0] + Math.cos(ang) * rad
    a.z = a.spec.home[1] + Math.sin(ang) * rad
    a.y = ground(a.x, a.z)
    a.vx = a.vy = a.vz = 0
    a.hp = a.maxHp
    a.state = 'stroll'
    a.stateT = 0
    a.fleeT = 0
    a.wait = 0.6
    if (a.root) {
      a.root.visible = true
      a.root.rotation.set(0, a.yaw, 0)
      a.root.position.set(a.x, a.y, a.z)
    }
  }

  return {
    group,
    agents,
    /** Punch cone check from player eye/origin along forward vector. */
    punch(origin, forward, {reach = 4.2, damage = 1, force = 7.5, combo = 1} = {}) {
      let best = null
      for (const a of agents) {
        if (a.state === 'ko') continue
        v.set(a.x - origin.x, (a.y + 1.05) - origin.y, a.z - origin.z)
        const d = v.length()
        if (d > reach || d < 0.01) continue
        const dot = v.divideScalar(d).dot(forward)
        if (dot > 0.42 && (!best || d < best.d)) best = {d, a}
      }
      if (!best) return null
      const a = best.a
      const finForce = combo >= 3 ? force * 1.45 : force
      const finDamage = combo >= 3 ? damage + 1 : damage
      const ko = applyHit(a, a.x - origin.x, a.z - origin.z, {
        damage: finDamage,
        force: finForce,
        lift: combo >= 3 ? 5.2 : 2.4,
        isSpell: false,
      })
      return {
        hit: true,
        id: a.spec.id,
        name: a.spec.name,
        ko,
        hp: a.hp,
        at: new THREE.Vector3(a.x, a.y + 1.1, a.z),
        heatDelta: ko ? 8 : 5,
      }
    },

    /** Spell detonation AoE hit against all citizens in blast radius. */
    blast(at, radius = 6, force = 12) {
      let hits = 0, kos = 0
      const r = Math.max(2.5, radius)
      for (const a of agents) {
        if (a.state === 'ko') continue
        const dx = a.x - at.x, dz = a.z - at.z
        const d = Math.hypot(dx, dz)
        if (d <= r) {
          const falloff = 1 - d / (r + 1)
          const ko = applyHit(a, dx || 0.1, dz || 0.1, {
            damage: 3,
            force: force * (0.7 + falloff * 0.9),
            lift: 5.5 + falloff * 3.5,
            isSpell: true,
          })
          hits++
          if (ko) kos++
        }
      }
      return {hits, kos, heatDelta: hits * 4 + kos * 5}
    },

    /** Returns standing citizens near a point (used to prioritize GTA punch over voxel break). */
    hasTargetNear(origin, forward, reach = 4.2) {
      for (const a of agents) {
        if (a.state === 'ko') continue
        v.set(a.x - origin.x, (a.y + 1.05) - origin.y, a.z - origin.z)
        const d = v.length()
        if (d <= reach && d > 0.01 && v.divideScalar(d).dot(forward) > 0.42) return true
      }
      return false
    },

    reset() {
      for (let i = 0; i < agents.length; i++) respawn(agents[i], i)
    },

    update(dt, playerPos, {frozen = false, guard = null} = {}) {
      if (frozen) return
      for (let i = 0; i < agents.length; i++) {
        const a = agents[i]
        a.mood += dt
        a.hitFlash = Math.max(0, a.hitFlash - dt * 4)
        const gy = ground(a.x, a.z)

        // Physics integration for knockback / ragdoll flight
        if (Math.abs(a.vx) > 0.05 || Math.abs(a.vz) > 0.05 || a.y > gy + 0.02 || a.vy > 0) {
          a.x += a.vx * dt
          a.z += a.vz * dt
          a.vy -= 18 * dt
          a.y += a.vy * dt
          const newGy = ground(a.x, a.z)
          if (a.y <= newGy) {
            a.y = newGy
            if (a.vy < -3.2) { a.vy = -a.vy * 0.28; a.vx *= 0.62; a.vz *= 0.62 }
            else { a.vy = 0; a.vx *= Math.max(0, 1 - dt * 7); a.vz *= Math.max(0, 1 - dt * 7) }
          } else {
            a.vx *= Math.max(0, 1 - dt * 1.4)
            a.vz *= Math.max(0, 1 - dt * 1.4)
          }
        } else {
          a.y = gy
        }

        let speed = 0
        let poseMove = null
        let poseK = 0

        if (a.state === 'ko') {
          a.stateT += dt
          poseMove = 'thrown'
          poseK = Math.min(1, a.stateT / 0.85)
          if (a.stateT > 6.0) {
            respawn(a, i)
            continue
          }
        } else if (a.state === 'stagger') {
          a.stateT += dt
          poseMove = 'reel'
          poseK = Math.min(1, a.stateT / 0.55)
          if (a.stateT > 0.62) {
            // Tough citizens fight back when punched; regular citizens flee!
            a.state = a.spec.tough ? 'fight' : 'flee'
            a.stateT = 0
            a.attackCd = 0.75
            a.swingHit = false
          }
        } else if (a.state === 'fight' && playerPos) {
          const dx = playerPos.x - a.x, dz = playerPos.z - a.z
          const d = Math.hypot(dx, dz)
          if (d > 16) {
            a.state = 'stroll'
          } else {
            const want = Math.atan2(dx, dz)
            a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 8)
            if (d > 2.2) {
              speed = a.spec.speed * 1.45
              const step = Math.min(d - 1.9, speed * dt)
              a.x += (dx / (d || 1)) * step
              a.z += (dz / (d || 1)) * step
              a.strides += step / 1.35
            } else {
              a.attackCd -= dt
              if (a.attackCd <= 0) {
                a.stateT += dt
                poseMove = 'jab'
                poseK = Math.min(1, a.stateT / 0.45)
                if (!a.swingHit && a.stateT > 0.2) {
                  a.swingHit = true
                  if (d < 2.6 && !(typeof guard === 'function' && guard())) {
                    onCitizenStrikePlayer?.(a)
                  }
                }
                if (a.stateT >= 0.48) {
                  a.stateT = 0
                  a.attackCd = 1.35
                  a.swingHit = false
                }
              } else {
                poseMove = 'guard'
                poseK = (a.mood * 0.8) % 1
              }
            }
          }
        } else if (a.state === 'flee' && playerPos) {
          a.fleeT -= dt
          const dx = a.x - playerPos.x, dz = a.z - playerPos.z
          const d = Math.hypot(dx, dz) || 1
          if (a.fleeT <= 0 || d > 28) {
            a.state = 'stroll'
            a.wait = 1.2
          } else {
            speed = a.spec.speed * 2.15
            a.x += (dx / d) * speed * dt
            a.z += (dz / d) * speed * dt
            a.strides += (speed * dt) / 1.2
            const want = Math.atan2(dx, dz)
            a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 8)
          }
        } else {
          // Peaceful stroll around the city streets & plazas
          const nearPlayer = playerPos && Math.hypot(playerPos.x - a.x, playerPos.z - a.z) < 3.4
          if (nearPlayer) {
            const want = Math.atan2(playerPos.x - a.x, playerPos.z - a.z)
            a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 6)
          } else if (a.wait > 0) {
            a.wait -= dt
            if (a.wait <= 0) {
              const ang = (a.mood * 1.4 + i * 0.8) % (Math.PI * 2)
              const rad = a.spec.roamR * (0.35 + ((i * 53) % 100) / 160)
              a.goalX = a.spec.home[0] + Math.cos(ang) * rad
              a.goalZ = a.spec.home[1] + Math.sin(ang) * rad
            }
          } else {
            const dx = a.goalX - a.x, dz = a.goalZ - a.z, d = Math.hypot(dx, dz)
            if (d < 0.6) {
              a.wait = 1.4 + (i % 4) * 0.6
            } else {
              speed = a.spec.speed
              const step = Math.min(d, speed * dt)
              a.x += (dx / d) * step
              a.z += (dz / d) * step
              a.strides += step / 1.4
              const want = Math.atan2(dx, dz)
              a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * 5)
            }
          }
        }

        if (!a.root) continue
        a.walkBlend += ((speed > 0.1 ? 1 : 0) - a.walkBlend) * Math.min(1, dt * 8)
        a.root.position.set(a.x, a.y, a.z)
        a.root.rotation.set(0, a.yaw, 0)
        a.pack.pose(0, a.mood, {breathing: a.mood, breathe: 1, strides: a.strides, walk: poseMove ? 0 : a.walkBlend})
        if (poseMove && a.rig && typeof samplePose === 'function') {
          a.rig.apply(samplePose(poseMove, poseK), 1)
        }
      }
    },

    dispose() {
      group.removeFromParent()
      for (const fn of disposers) fn()
    },
  }
}
