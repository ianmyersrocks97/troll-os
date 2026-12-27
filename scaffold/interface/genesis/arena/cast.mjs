// The gods as actors: they walk, turn, take a pose, throw a punch and hold what they own. At most a few are in memory at once.
import * as THREE from 'spatial-three'
import {loadGuidePack} from '../spatial/pack.mjs'
import {createRig, keyLight, tagClarityMaterial, createAdversary, samplePose, mixPose, MOVES} from './brawler.mjs'

// The packs stand about 3.3 tall; here a god is as tall as a tall person, and the giants are giants.
const SIZE = .56, STRIDE = 1.5, turnTo = (a, b, k) => a + Math.atan2(Math.sin(b - a), Math.cos(b - a)) * k
/** Shared by gods and adversary: place, heading and the move being made. */
function body(root, ground) {
  const b = {
    root, pos: new THREE.Vector3(), yaw: 0, goal: null, speed: 0, strides: 0, lift: 0, dash: 0,
    stance: null, move: null, blend: 0, last: null,
    place(x, z, yaw = b.yaw) { b.pos.set(x, ground(x, z), z); b.yaw = yaw; b.goal = null; return b },
    face(p) { b.look = p.clone(); return b },
    go(x, z, speed = 1.7) { b.goal = {x, z, speed}; return new Promise(done => { b.arrived = done }) },
    /** One move, start to end. stance names the pose to come back to. */
    act(name, {rate = 1, travel = true, from = 0} = {}) {
      b.move?.done()
      return new Promise(done => { b.move = {name, k: from, secs: MOVES[name][0] / rate, forward: travel ? MOVES[name][2] ?? 0 : 0, done} })
    },
    step(dt) {
      b.speed = 0
      if (b.goal) {
        const dx = b.goal.x - b.pos.x, dz = b.goal.z - b.pos.z, l = Math.hypot(dx, dz), way = Math.min(l, b.goal.speed * dt)
        if (l < .06) { b.goal = null; b.arrived?.(); b.arrived = null } else { b.pos.x += dx / l * way; b.pos.z += dz / l * way; b.speed = b.goal.speed; b.yaw = turnTo(b.yaw, Math.atan2(dx, dz), 1 - Math.exp(-dt * 8)) }
      } else if (b.look) b.yaw = turnTo(b.yaw, Math.atan2(b.look.x - b.pos.x, b.look.z - b.pos.z), 1 - Math.exp(-dt * 10))
      b.strides += b.speed * dt / STRIDE
      if (b.move) {
        const m = b.move, was = m.k
        m.k = Math.min(1, m.k + dt / m.secs)
        const f = m.forward * (m.k - was)
        b.pos.x += Math.sin(b.yaw) * f; b.pos.z += Math.cos(b.yaw) * f
        if (m.k >= 1) { b.move = null; m.done() }
      }
      const want = b.move ? samplePose(b.move.name, b.move.k) : b.stance ? samplePose(b.stance, performance.now() / 1000 / MOVES[b.stance][0] % 1) : null
      b.blend += ((want ? 1 : 0) - b.blend) * (1 - Math.exp(-dt * 12))
      if (want) b.last = b.last ? mixPose(b.last, want, 1 - Math.exp(-dt * 26)) : want
      else if (b.blend < .02) b.last = null
      b.pos.y += (ground(b.pos.x, b.pos.z) - b.pos.y) * (1 - Math.exp(-dt * 14))
      root.position.copy(b.pos).y += b.lift; root.rotation.y = b.yaw
    },
  }
  return b
}

export function createCast({GLTFLoader, bytesOf, stage}) {
  const actors = new Map(), {scene, world} = stage, most = stage.lean ? 2 : 4
  async function call(id) {                                      // a god steps on; the one unused longest steps off
    const have = actors.get(id)
    if (have) { have.used = performance.now(); return have.ready }
    const slot = {used: performance.now(), actor: null}
    actors.set(id, slot)
    slot.ready = (async () => {
      const pack = await loadGuidePack(THREE, GLTFLoader, bytesOf('god-' + id), {god: id, quality: 'lean'}), items = []
      pack.root.traverse(o => { if (o.isMesh) { o.castShadow = !stage.lean; o.frustumCulled = false; [o.material].flat().forEach(m => { keyLight(m); tagClarityMaterial(m) }) } if (o.userData.item) items.push(o) })
      pack.root.scale.multiplyScalar(SIZE)
      const b = body(pack.root, world.ground), rig = createRig(pack.root)
      const actor = Object.assign(b, {id, pack, rig, emotion: 0, mood: 0, task: null, armed: true, shown: 1,
        head: out => pack.headPosition(out), hand: out => rig.hand('rh', out), hands: out => { const l = new THREE.Vector3(); rig.hand('lh', l); return rig.hand('rh', out).add(l).multiplyScalar(.5) },
        feel(n) { if (n !== actor.emotion) { actor.emotion = n; actor.mood = 0 } },
        update(dt) {
          b.step(dt); actor.mood += dt
          if (actor.task) actor.task.time += dt
          const walking = Math.min(1, b.speed / 1.2)
          actor.walk = (actor.walk ?? 0) + (walking - (actor.walk ?? 0)) * (1 - Math.exp(-dt * 9))
          for (const i of items) i.visible = actor.armed && b.blend < .5
          pack.pose(actor.emotion, actor.mood, {breathing: actor.mood, breathe: 1, strides: b.strides, walk: actor.walk * (1 - b.blend), act: actor.task ? {name: actor.task.name, time: actor.task.time, weight: 1} : undefined})
          if (b.last) rig.apply(b.last, b.blend)
        }})
      slot.actor = actor
      if (!actors.has(id)) { pack.dispose(); throw Error('Left the stage') }
      pack.root.visible = false
      scene.add(pack.root)
      return actor
    })()
    slot.ready.catch(() => actors.delete(id))
    const idle = [...actors].filter(([k, s]) => k !== id && k !== 'genie' && s.actor && !s.actor.busy).sort((a, b) => a[1].used - b[1].used)
    while (actors.size > most && idle.length) dismiss(idle.shift()[0])
    return slot.ready
  }
  function dismiss(id) { const s = actors.get(id); actors.delete(id); s?.actor?.pack.dispose() }
  let foe = null
  return {
    call, dismiss, on: id => actors.get(id)?.actor ?? null,
    all: () => [...actors.values()].map(s => s.actor).filter(Boolean),
    adversary(colour) {
      foe?.dispose()
      const a = createAdversary({colour}), b = body(a.root, world.ground)
      scene.add(a.root)
      foe = Object.assign(b, {id: 'adversary', a, stance: 'guard', blend: 1, hand: out => a.rig.hand('rh', out),
        update(dt) { b.step(dt); a.pose(b.last ?? samplePose('guard', 0)) }, dispose() { a.dispose(); foe = null }})
      return foe
    },
    get foe() { return foe },
    update(dt) { for (const s of actors.values()) if (s.actor?.root.visible) s.actor.update(dt); foe?.update(dt) },
    dispose() { for (const id of [...actors.keys()]) dismiss(id); foe?.dispose() },
  }
}
