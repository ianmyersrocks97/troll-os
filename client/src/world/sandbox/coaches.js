// The coaches of each biome: a herd of four-legged ones in the wilderness, the rest of the family in the city.
// They train where they stand, trot when they feel like it, run from trouble and get up again.
import {BIOME_LIFE, lifeOf} from './biome-life.js'
import {loadBody} from './still-body.js'
import {bindActor} from './actor-rig.js'

const HERD_HOMES = [[44, -34], [66, -20], [92, -30], [22, -52]], CITY_HOMES = [[-33, -17], [-46, -12], [-40, -29], [-57, -22], [-26, -6], [-62, -31]]
const HEIGHT = {stomper: 2.5, timber: 1.7, strider: 2.6, grazer: 2.2, drifter: 2.4, hound: 2, ram: 2.3, crawler: 2.1, dragon: 2.4}
const FLOATS = new Set(['ghost', 'octopus']), HERD = new Set(Object.values(BIOME_LIFE).flatMap(l => l.herds))
export const coachLegs = id => FLOATS.has(id) ? 0 : HERD.has(id) ? 4 : 2

export function createCoaches({THREE, GLTFLoader = null, bytesOf = null, makeMaterial, scene, ground, burst = null, lean = false}) {
  const group = new THREE.Group(); group.name = 'coaches'; scene.add(group)
  const loader = GLTFLoader ? new GLTFLoader() : null, v = new THREE.Vector3(), agents = []
  let owned = [], round = 0
  let onGoreHit = null

  function put(id, home, i, roam) {
    const legs = coachLegs(id), a = i * 2.4, x = home[0] + Math.cos(a) * 3.2 * (i % 3), z = home[1] + Math.sin(a) * 3.2 * (i % 3)
    const it = {id, legs, home, start: [x, z], roam, height: (HEIGHT[id] ?? 1.95) * (.9 + .02 * ((i * 37) % 10)), x, y: ground(x, z), z, vx: 0, vy: 0, vz: 0, yaw: i * 1.3, goal: null, wait: 1 + i % 4, state: 'train', t: 0, flee: 0, hp: 4, stride: i, gait: new THREE.Vector3(0, 0, legs), root: new THREE.Group()}
    it.root.position.set(it.x, it.y, it.z); it.root.scale.setScalar(it.height); group.add(it.root); agents.push(it)
  }
  function clear() { round++; for (const a of agents) { a.body?.skeleton.dispose(); a.root.removeFromParent() } agents.length = 0; for (const o of owned) o.dispose(); owned = [] }

  function setBiome(spec) {
    clear()
    const life = lifeOf(spec.id), mine = round, w = spec.wilderness, c = spec.city, size = lean ? 2 : 4
    HERD_HOMES.slice(0, lean ? 2 : 4).forEach((home, h) => { for (let i = 0; i < (h ? size - 1 : size); i++) put(life.herds[h % life.herds.length], home, i + h, 13) })
    CITY_HOMES.slice(0, lean ? 3 : 6).forEach((home, h) => put(life.coaches[h % life.coaches.length], home, h, 9))
    if (!loader || !bytesOf || typeof document === 'undefined') return
    ;[...life.herds, ...life.coaches].forEach(async (id, k) => {
      const [main, light, dark] = HERD.has(id) ? [w.primary, '#efe6d4', w.secondary] : [[c.accent, c.primary, c.glow][k % 3], '#e6dccb', c.secondary]
      const coat = new THREE.Color(main).lerp(new THREE.Color('#d8c8b0'), HERD.has(id) ? .3 : .25), mat = makeMaterial(THREE, {color: coat, underbelly: light, crest: dark, eye: c.glow, finish: 'satin'}, true, lean)
      const g = await loadBody({THREE, loader, bytesOf, id: 'coach-' + id})
      if (mine !== round) { g.dispose(); mat.dispose(); return }
      owned.push(g, mat)
      for (const a of agents) if (a.id === id) {
        a.body = bindActor(THREE,g,mat,id,a.legs,bytesOf)
        a.body.castShadow = !lean
        a.root.add(a.body)
      }
    })
  }
  /** Everybody up, unhurt and back where they train. */
  function reset() { for (const a of agents) { [a.x, a.z] = a.start; a.y = ground(a.x, a.z); a.vx = a.vy = a.vz = 0; a.hp = 4; a.state = 'train'; a.recoil = a.t = a.flee = 0; a.goal = null; a.wait = 1 } }
  function hurt(a, dx, dz, damage, force) {
    a.recoil = 1
    a.hp -= damage; const l = Math.hypot(dx, dz) || 1; a.vx = dx / l * force; a.vz = dz / l * force; a.vy = Math.max(2, force * .4)
    burst?.(v.set(a.x, a.y + a.height * .6, a.z), '#ffe69a', 18, 3)
    const ko = a.hp <= 0
    a.state = ko ? 'down' : 'flee'; a.t = 0; a.flee = 7
    for (const b of agents) if (b.state === 'train' && Math.hypot(b.x - a.x, b.z - a.z) < 14) { b.state = 'flee'; b.flee = 5 }
    onGoreHit?.(a, ko)
    return ko
  }
  const inFront = (a, origin, forward) => { v.set(a.x - origin.x, a.y + a.height * .5 - origin.y, a.z - origin.z); const d = v.length(); return a.state !== 'down' && d > .01 && d < 4.2 + a.height * .3 && v.divideScalar(d).dot(forward) > .42 ? d : 0 }

  return {
    group, agents, setBiome, reset,
    setGoreHit(handler) { onGoreHit = handler },
    hasTargetNear: (origin, forward) => agents.some(a => inFront(a, origin, forward)),
    punch(origin, forward, {combo = 1} = {}) {
      let best = null, near = 1e9
      for (const a of agents) { const d = inFront(a, origin, forward); if (d && d < near) { near = d; best = a } }
      if (!best) return null
      const ko = hurt(best, best.x - origin.x, best.z - origin.z, combo >= 3 ? 2 : 1, combo >= 3 ? 9 : 5)
      return {hit: true, id: best.id, name: 'Space Troll', ko, hp: Math.max(0, best.hp), at: new THREE.Vector3(best.x, best.y + best.height * .55, best.z), heatDelta: ko ? 8 : 5}
    },
    blast(at, radius = 6, force = 12) {
      let hits = 0
      for (const a of agents) { const dx = a.x - at.x, dz = a.z - at.z; if (a.state !== 'down' && Math.hypot(dx, dz) < radius) { hurt(a, dx || .1, dz || .1, 3, force); hits++ } }
      return {hits, heatDelta: hits * 4}
    },
    update(dt, eye, {frozen = false} = {}) {
      if (frozen) return
      agents.forEach((a, i) => {
        a.t += dt
        let speed = 0, squat = 0
        const floor = ground(a.x, a.z)
        if (a.vx || a.vz || a.vy || a.y > floor + .02) {
          a.x += a.vx * dt; a.z += a.vz * dt; a.vy -= 18 * dt; a.y += a.vy * dt
          const now = ground(a.x, a.z), drag = Math.max(0, 1 - dt * (a.y <= now ? 7 : 1.2)); a.vx *= drag; a.vz *= drag
          if (a.y <= now) { a.y = now; a.vy = 0; if (Math.hypot(a.vx, a.vz) < .1) a.vx = a.vz = 0 }
        } else a.y = floor
        const go = (dx, dz, d, most) => { const k = Math.min(d, speed * dt) / (d || 1); a.x += dx * k; a.z += dz * k; const want = Math.atan2(dx, dz); a.yaw += Math.atan2(Math.sin(want - a.yaw), Math.cos(want - a.yaw)) * Math.min(1, dt * most) }
        if (a.state === 'down') { if (a.t > 7) { a.state = 'train'; a.hp = 4; [a.x, a.z] = a.home; a.goal = null } }
        else if (a.state === 'flee') {
          const dx = a.x - eye.x, dz = a.z - eye.z, d = Math.hypot(dx, dz)
          if ((a.flee -= dt) < 0 || d > 34) { a.state = 'train'; a.goal = null; a.wait = 1 } else { speed = a.legs === 4 ? 6.5 : 4; go(dx, dz, d, 8) }
        } else if (!a.goal) {
          squat = Math.max(0, Math.sin(a.t * 2.6 + i))   // one repetition after another
          if ((a.wait -= dt) < 0) { const q = i * 2.1 + a.t * 1.7, r = a.roam * (.3 + .7 * ((i * 53 + Math.floor(a.t)) % 100) / 100); a.goal = [a.home[0] + Math.cos(q) * r, a.home[1] + Math.sin(q) * r] }
        } else {
          const dx = a.goal[0] - a.x, dz = a.goal[1] - a.z, d = Math.hypot(dx, dz)
          if (d < .5) { a.goal = null; a.wait = 3 + (i * 7) % 5 } else { speed = a.legs === 4 ? 2.6 : 1.7; go(dx, dz, d, 4) }
        }
        a.stride += speed * dt * 4.6 / a.height
        a.gait.x = a.stride; a.gait.y += ((speed ? Math.min(1.5, .6 + speed * .16) : 0) - a.gait.y) * Math.min(1, dt * 8)
        const h = a.height, down = a.state === 'down'
        a.root.position.set(a.x, a.y + (speed ? Math.abs(Math.sin(a.stride)) * .06 : 0) + (a.legs ? 0 : .35 + .15 * Math.sin(a.t * 1.6 + i)) + (down ? .3 * h : 0), a.z)
        a.root.rotation.set(0, a.yaw, down ? Math.min(1.45, a.t * 6) : 0)
        a.recoil = Math.max(0,(a.recoil || 0)-dt*3.5)
        a.body?.poseActor(a.stride+.04*a.t,Math.min(a.gait.y,1),squat,0,down ? 1 : a.recoil,a.state==='flee' ? .8 : 0)
        a.root.scale.setScalar(h)
      })
    },
    dispose() { clear(); group.removeFromParent() },
  }
}
