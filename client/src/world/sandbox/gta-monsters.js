// GTA-Style Escalating Wanted Heat & 3D Monster Incursion System (100% untextured shiny vs matte, unified 6x9 ASCII).
// Starts peaceful (0★) so you can GTA around & beat up regular citizens; punching citizens & especially unleashing
// more and more abilities rapidly climbs Wanted Stars (1★..5★) and brings waves of increasingly huge sculpted 3D monsters
// into the city (all 12 SHA-256 verified monster GLBs from scaffold/interface/genesis/arena/monsters/).
import {createMyr5Material} from './myr5-shading.js'

export const WANTED_TIERS = Object.freeze([
  {stars: 0, minHeat: 0, maxActive: 0, spawnInterval: 99, label: 'Calm City', pool: []},
  {stars: 1, minHeat: 12, maxActive: 2, spawnInterval: 4.5, label: 'Street Stalkers', pool: ['werewolf', 'demon']},
  {stars: 2, minHeat: 30, maxActive: 4, spawnInterval: 3.6, label: 'Monster Pack', pool: ['werewolf', 'demon', 'camazotz', 'cerberus']},
  {stars: 3, minHeat: 50, maxActive: 6, spawnInterval: 3.0, label: 'Heavy Breakers', pool: ['demon', 'camazotz', 'cerberus', 'brute', 'minotaur', 'troll']},
  {stars: 4, minHeat: 72, maxActive: 8, spawnInterval: 2.5, label: 'City Siege', pool: ['brute', 'minotaur', 'troll', 'mech', 'queen', 'shoggoth']},
  {stars: 5, minHeat: 90, maxActive: 10, spawnInterval: 2.2, label: 'Kaiju Apocalypse', pool: ['minotaur', 'mech', 'queen', 'shoggoth', 'leviathan', 'kraken']},
])

export const MONSTER_ARCHETYPES = Object.freeze({
  werewolf:  {name: 'Crash Stalker',  height: 2.7, hp: 4,  speed: 5.4, reach: 2.6, damage: 1, color: '#6b7588', finish: 'matte',          hover: 0},
  demon:     {name: 'Ember Fiend',    height: 2.9, hp: 5,  speed: 4.9, reach: 2.8, damage: 1, color: '#e84855', finish: 'shiny',          hover: 0},
  camazotz:  {name: 'Night Wing',     height: 3.0, hp: 4,  speed: 5.8, reach: 3.0, damage: 1, color: '#a26bff', finish: 'shiny',          hover: 1.3},
  cerberus:  {name: 'Dread Hound',    height: 2.5, hp: 6,  speed: 5.6, reach: 2.8, damage: 1, color: '#c95d3e', finish: 'matte',          hover: 0},
  brute:     {name: 'Street Crusher', height: 4.2, hp: 9,  speed: 3.8, reach: 3.8, damage: 1, color: '#c99052', finish: 'brushed-metal',  hover: 0},
  minotaur:  {name: 'Iron Horn',      height: 4.4, hp: 10, speed: 4.3, reach: 3.8, damage: 1, color: '#9c3648', finish: 'matte',          hover: 0},
  troll:     {name: 'Slab Troll',     height: 4.7, hp: 11, speed: 3.5, reach: 4.1, damage: 1, color: '#588a6e', finish: 'matte',          hover: 0},
  mech:      {name: 'Siege Mech',     height: 5.8, hp: 14, speed: 3.7, reach: 4.6, damage: 1, color: '#a8c2d8', finish: 'polished-metal', hover: 0},
  queen:     {name: 'Hive Queen',     height: 5.4, hp: 13, speed: 4.2, reach: 4.4, damage: 1, color: '#e058a8', finish: 'shiny',          hover: 0.4},
  shoggoth:  {name: 'Void Mass',      height: 5.2, hp: 14, speed: 3.6, reach: 4.5, damage: 1, color: '#42c9b8', finish: 'shiny',          hover: 0},
  leviathan: {name: 'Sky Leviathan',  height: 9.8, hp: 22, speed: 3.4, reach: 6.8, damage: 2, color: '#58d4ff', finish: 'polished-metal', hover: 0.8},
  kraken:    {name: 'Abyss Kraken',   height: 10.6, hp: 26, speed: 3.2, reach: 7.2, damage: 2, color: '#ff4864', finish: 'polished-metal', hover: 0},
})

export const SPELL_HEAT_COST = Object.freeze({
  'genie.cleave': 14,
  'genie.blue': 15,
  'genie.purple': 22,
  'genie.domain': 24,
  'zeus.keraunos_chain': 19,
  'pele.caldera_forge': 18,
  'poseidon.tidal_surge': 16,
  'ganesh.obstacle_breaker': 17,
})

export function wantedTierForHeat(heat) {
  const h = Math.max(0, Math.min(100, Number(heat) || 0))
  let tier = WANTED_TIERS[0]
  for (const t of WANTED_TIERS) if (h >= t.minHeat) tier = t
  return tier
}

export function heatForSpell(spellId) {
  return SPELL_HEAT_COST[spellId] ?? 15
}

export function formatWantedStars(stars) {
  const s = Math.max(0, Math.min(5, Math.round(stars)))
  return '★'.repeat(s) + '☆'.repeat(5 - s)
}

export function createGtaMonsters({
  THREE,
  GLTFLoader = null,
  bytesOf = null,
  scene,
  ground,
  burst = null,
  onWantedChange = null,
  onMonsterStrikePlayer = null,
  onMonsterDefeated = null,
  lean = false,
}) {
  const group = new THREE.Group()
  group.name = 'gta-escalating-monsters'
  scene.add(group)

  const loader = GLTFLoader ? new GLTFLoader() : null
  const geoCache = new Map()
  const fallbackGeos = []
  const active = []
  let heat = 0
  let stars = 0
  let quietTimer = 0
  let spawnTimer = 1.2
  let seq = 0
  const v = new THREE.Vector3()
  const hitPos = new THREE.Vector3()

  function loadMonsterGeo(id) {
    if (geoCache.has(id)) return geoCache.get(id)
    const p = (async () => {
      if (loader && bytesOf && typeof document !== 'undefined' && document.getElementById('titan-' + id)) {
        try {
          const gltf = await loader.parseAsync(bytesOf('titan-' + id), '')
          let mesh = null
          gltf.scene.updateMatrixWorld(true)
          gltf.scene.traverse(o => { if (o.isMesh && !mesh) mesh = o })
          if (mesh?.geometry) {
            const g = mesh.geometry.clone().applyMatrix4(mesh.matrixWorld)
            g.computeBoundingBox()
            const {min, max} = g.boundingBox
            const tall = Math.max(0.01, max.y - min.y)
            g.translate(-(min.x + max.x) / 2, -min.y, -(min.z + max.z) / 2)
            g.scale(1 / tall, 1 / tall, 1 / tall)
            g.computeVertexNormals()
            mesh.material?.dispose?.()
            return g
          }
        } catch { /* fallback below */ }
      }
      // Pure Node / headless fallback sculpted silhouette (never used when GLB template is present)
      const g = new THREE.IcosahedronGeometry(0.42, 1)
      g.scale(0.85, 1.18, 0.85)
      g.translate(0, 0.5, 0)
      fallbackGeos.push(g)
      return g
    })()
    geoCache.set(id, p)
    return p
  }

  function spawnOne(kindId, aroundPos) {
    const arch = MONSTER_ARCHETYPES[kindId] ?? MONSTER_ARCHETYPES.werewolf
    const angle = Math.random() * Math.PI * 2
    const dist = 17 + Math.random() * 14
    const basePos = aroundPos ?? {x: -40, z: -11}
    const x = Math.max(-82, Math.min(115, basePos.x + Math.cos(angle) * dist))
    const z = Math.max(-115, Math.min(78, basePos.z + Math.sin(angle) * dist))
    const y = ground(x, z)

    const mat = createMyr5Material(THREE, {
      primary: arch.color,
      finish: arch.finish,
      keyStrength: 0.68,
      clarity: false,
    })

    const root = new THREE.Group()
    root.position.set(x, y, z)
    root.scale.setScalar(0.05)
    group.add(root)

    const m = {
      uid: `mob-${++seq}`,
      kind: kindId,
      arch,
      root,
      mesh: null,
      x, y, z,
      vx: 0, vy: 0, vz: 0,
      yaw: Math.atan2(basePos.x - x, basePos.z - z),
      hp: arch.hp,
      maxHp: arch.hp,
      grow: 0.05,
      hurt: 0,
      phase: Math.random() * Math.PI * 2,
      attackT: 0,
      attackCd: 1.4 + Math.random() * 1.2,
      struck: false,
      dying: false,
      dieT: 0,
    }
    active.push(m)

    burst?.(new THREE.Vector3(x, y + 1.5, z), arch.color, 26, 4.5)

    loadMonsterGeo(kindId).then(geo => {
      if (m.removed) return
      const mesh = new THREE.Mesh(geo, mat)
      mesh.castShadow = !lean
      mesh.receiveShadow = false
      mesh.frustumCulled = false
      mesh.userData.monsterId = m.uid
      root.add(mesh)
      m.mesh = mesh
    })

    return m
  }

  function removeMonster(m) {
    m.removed = true
    m.root.removeFromParent()
    const idx = active.indexOf(m)
    if (idx >= 0) active.splice(idx, 1)
  }

  function syncStars(reason = '') {
    const tier = wantedTierForHeat(heat)
    if (tier.stars !== stars) {
      const prev = stars
      stars = tier.stars
      onWantedChange?.({stars, prev, heat, tier, activeCount: active.length, reason})
    }
    return tier
  }

  function damageMonster(m, damage, dirX, dirZ, force = 9, lift = 2.2) {
    if (m.dying) return false
    m.hp = Math.max(0, m.hp - damage)
    m.hurt = 1.0
    const len = Math.hypot(dirX, dirZ) || 1
    const massFactor = Math.max(0.22, 3.0 / m.arch.height)
    m.vx += (dirX / len) * force * massFactor
    m.vz += (dirZ / len) * force * massFactor
    m.vy = Math.max(m.vy, lift * massFactor)
    hitPos.set(m.x, m.y + m.arch.height * 0.55, m.z)
    burst?.(hitPos, m.hp <= 0 ? '#ffd08a' : m.arch.color, m.hp <= 0 ? 44 : 22, m.hp <= 0 ? 5.5 : 3.4)
    if (m.hp <= 0) {
      m.dying = true
      m.dieT = 0
      onMonsterDefeated?.(m)
      return true
    }
    return false
  }

  return {
    group,
    active,
    get heat() { return heat },
    get stars() { return stars },
    get tier() { return wantedTierForHeat(heat) },
    get count() { return active.filter(m => !m.dying).length },

    /** Escalate Wanted Heat (e.g. punching citizens or casting abilities). */
    addHeat(amount, reason = 'mayhem', playerPos = null) {
      if (!Number.isFinite(amount) || amount <= 0) return wantedTierForHeat(heat)
      const prevStars = stars
      heat = Math.min(100, heat + amount)
      quietTimer = 0
      const tier = syncStars(reason)
      // On jumping to a new star tier, spawn a monster right away so escalation feels immediate!
      if (tier.stars > prevStars && tier.pool.length) {
        const cap = lean ? Math.max(1, Math.ceil(tier.maxActive * 0.7)) : tier.maxActive
        if (active.filter(m => !m.dying).length < cap) {
          // Prefer the biggest newly unlocked archetype on tier-up!
          const pickId = tier.pool[tier.pool.length - 1]
          spawnOne(pickId, playerPos)
          spawnTimer = Math.min(spawnTimer, 1.8)
        }
      }
      return tier
    },

    /** Force-spawn a specific monster kind (useful for testing & boss surges). */
    spawn(kindId, aroundPos = null) {
      return spawnOne(kindId, aroundPos)
    },

    /** Player melee punch check against monsters. */
    punch(origin, forward, {reach = 4.8, damage = 1, force = 8.5, combo = 1} = {}) {
      let best = null
      for (const m of active) {
        if (m.dying) continue
        const targetY = m.y + Math.min(2.2, m.arch.height * 0.45)
        v.set(m.x - origin.x, targetY - origin.y, m.z - origin.z)
        const d = v.length()
        const effReach = reach + m.arch.height * 0.25
        if (d > effReach || d < 0.01) continue
        const dot = v.divideScalar(d).dot(forward)
        if (dot > 0.40 && (!best || d < best.d)) best = {d, m}
      }
      if (!best) return null
      const m = best.m
      const finDamage = combo >= 3 ? damage + 1 : damage
      const killed = damageMonster(m, finDamage, m.x - origin.x, m.z - origin.z, combo >= 3 ? force * 1.4 : force, combo >= 3 ? 3.5 : 1.8)
      quietTimer = 0
      return {hit: true, uid: m.uid, kind: m.kind, name: m.arch.name, killed, hp: m.hp, at: new THREE.Vector3(m.x, m.y + Math.min(2.0, m.arch.height * 0.5), m.z)}
    },

    /** Spell detonation AoE damage against monsters. */
    blast(at, radius = 7, force = 14, damage = 4) {
      let hits = 0, kills = 0
      for (const m of active) {
        if (m.dying) continue
        const dx = m.x - at.x, dz = m.z - at.z
        const d = Math.hypot(dx, dz)
        const effR = radius + m.arch.height * 0.35
        if (d <= effR) {
          const falloff = 1 - d / (effR + 1)
          const dmg = Math.max(2, Math.round(damage * (0.65 + falloff * 0.6)))
          const killed = damageMonster(m, dmg, dx || 0.1, dz || 0.1, force * (0.6 + falloff * 0.8), 3.6)
          hits++
          if (killed) kills++
        }
      }
      return {hits, kills}
    },

    hasTargetNear(origin, forward, reach = 4.8) {
      for (const m of active) {
        if (m.dying) continue
        v.set(m.x - origin.x, (m.y + Math.min(2.2, m.arch.height * 0.45)) - origin.y, m.z - origin.z)
        const d = v.length()
        if (d <= reach + m.arch.height * 0.25 && d > 0.01 && v.divideScalar(d).dot(forward) > 0.40) return true
      }
      return false
    },

    listTargets() {
      return active.filter(m => !m.dying).map(m => ({x: m.x, y: m.y + Math.min(2.4, m.arch.height * 0.5), z: m.z}))
    },

    reset() {
      for (const m of [...active]) removeMonster(m)
      heat = 0
      quietTimer = 0
      spawnTimer = 1.2
      syncStars('reset')
    },

    update(dt, playerPos, {frozen = false, guard = null} = {}) {
      if (frozen) return
      const tier = wantedTierForHeat(heat)
      const cap = lean ? Math.max(0, Math.ceil(tier.maxActive * 0.7)) : tier.maxActive

      // Cool down heat slowly after 15s of peace
      if (heat > 0) {
        quietTimer += dt
        if (quietTimer > 15) {
          heat = Math.max(0, heat - dt * 3.5)
          syncStars('cooldown')
        }
      }

      // Continuous escalating spawns up to active tier cap
      if (tier.stars > 0 && tier.pool.length && active.filter(m => !m.dying).length < cap) {
        spawnTimer -= dt
        if (spawnTimer <= 0) {
          spawnTimer = tier.spawnInterval
          // At 5 stars, ensure at least one colossal Kaiju (leviathan/kraken) is prowling!
          const hasBoss = active.some(m => !m.dying && (m.kind === 'leviathan' || m.kind === 'kraken'))
          const pickId = (tier.stars >= 5 && !hasBoss)
            ? (Math.random() < 0.5 ? 'kraken' : 'leviathan')
            : tier.pool[Math.floor(Math.random() * tier.pool.length)]
          spawnOne(pickId, playerPos)
        }
      }

      // If heat cooled back to 0★, dismiss remaining monsters gracefully
      if (tier.stars === 0) {
        for (const m of active) if (!m.dying) { m.dying = true; m.dieT = 0 }
      }

      for (const m of [...active]) {
        m.phase += dt * (2.6 + m.arch.speed * 0.55)
        m.hurt = Math.max(0, m.hurt - dt * 3.2)

        if (m.dying) {
          m.dieT += dt
          const k = Math.max(0, 1 - m.dieT * 1.4)
          m.root.scale.setScalar(m.arch.height * k)
          m.root.rotation.y += dt * 4.5
          m.root.position.y = m.y + m.dieT * 0.6
          if (m.dieT >= 0.72) removeMonster(m)
          continue
        }

        m.grow = Math.min(1, m.grow + dt * 1.8)
        const gy = ground(m.x, m.z)

        // Knockback & gravity
        if (Math.abs(m.vx) > 0.04 || Math.abs(m.vz) > 0.04 || m.y > gy + 0.02 || m.vy > 0) {
          m.x += m.vx * dt
          m.z += m.vz * dt
          m.vy -= 18 * dt
          m.y += m.vy * dt
          const newGy = ground(m.x, m.z)
          if (m.y <= newGy) {
            m.y = newGy
            m.vy = 0
            m.vx *= Math.max(0, 1 - dt * 7)
            m.vz *= Math.max(0, 1 - dt * 7)
          }
        } else {
          m.y = gy
        }

        // Soft separation from other active monsters so packs surround cleanly
        for (const other of active) {
          if (other === m || other.dying) continue
          const sx = m.x - other.x, sz = m.z - other.z
          const sd = Math.hypot(sx, sz)
          const minSep = (m.arch.height + other.arch.height) * 0.34
          if (sd > 0.01 && sd < minSep) {
            const push = ((minSep - sd) / minSep) * dt * 4.5
            m.x += (sx / sd) * push
            m.z += (sz / sd) * push
          }
        }

        // Chase & attack AI
        let leanPitch = 0
        let swayRoll = 0
        let bob = 0
        if (playerPos) {
          const dx = playerPos.x - m.x, dz = playerPos.z - m.z
          const d = Math.hypot(dx, dz) || 0.01
          const wantYaw = Math.atan2(dx, dz)
          m.yaw += Math.atan2(Math.sin(wantYaw - m.yaw), Math.cos(wantYaw - m.yaw)) * Math.min(1, dt * 4.8)

          if (m.attackT > 0) {
            m.attackT += dt
            if (m.attackT < 0.48) {
              // Wind-up telegraph lean back
              leanPitch = -0.28 * (m.attackT / 0.48)
            } else if (m.attackT < 0.78) {
              // Lunge slam forward
              leanPitch = 0.42
              if (!m.struck) {
                m.struck = true
                burst?.(new THREE.Vector3(m.x + (dx / d) * (m.arch.reach * 0.6), m.y + 0.6, m.z + (dz / d) * (m.arch.reach * 0.6)), m.arch.color, 20, 3.6)
                if (d < m.arch.reach + 1.1 && !(typeof guard === 'function' && guard())) {
                  onMonsterStrikePlayer?.(m)
                }
              }
            } else {
              m.attackT = 0
              m.struck = false
              m.attackCd = 1.35 + Math.random() * 1.1
            }
          } else {
            m.attackCd = Math.max(0, m.attackCd - dt)
            if (d > m.arch.reach * 0.85) {
              const step = m.arch.speed * dt * (m.hurt > 0.2 ? 0.35 : 1)
              m.x += (dx / d) * step
              m.z += (dz / d) * step
              swayRoll = Math.sin(m.phase) * 0.08
              bob = Math.abs(Math.sin(m.phase)) * Math.min(0.28, m.arch.height * 0.05)
              leanPitch = 0.08
            } else if (m.attackCd <= 0) {
              m.attackT = 0.01
              m.struck = false
            }
          }
        }

        const hoverLift = m.arch.hover > 0 ? m.arch.hover + Math.sin(m.phase * 0.7) * 0.35 : 0
        const hurtShake = m.hurt > 0 ? Math.sin(m.phase * 9) * 0.16 * m.hurt : 0
        const sc = m.arch.height * m.grow
        m.root.scale.set(sc * (1 + m.hurt * 0.08), sc * (1 - m.hurt * 0.06), sc * (1 + m.hurt * 0.08))
        m.root.position.set(m.x, m.y + hoverLift + bob, m.z)
        m.root.rotation.set(leanPitch - m.hurt * 0.25, m.yaw, swayRoll + hurtShake)
      }
    },

    dispose() {
      for (const m of [...active]) removeMonster(m)
      group.removeFromParent()
      for (const g of fallbackGeos) g.dispose()
      for (const p of geoCache.values()) p.then(g => g.dispose?.(), () => {})
      geoCache.clear()
    },
  }
}
