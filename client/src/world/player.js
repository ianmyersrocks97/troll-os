// First person: keys and mouse, or two thumbs. Walks among the blocks, looks, leans with the head; in a fight it circles its target.
import {THREE} from './stage.js'
import {walk, look} from './room.js'
import {pickTarget, orbitSpeed, orbit, clamp} from '../input/combatTracker.js'

const EYE = 1.6, RUN = 4.7
export function createPlayer({camera, canvas, room, blocked, worldGround = null, worldBounds = null}) {
  const p = new THREE.Vector3(32, 4, 45), v = new THREE.Vector3(), keys = new Set(), move = {x: 0, z: 0}, forward = new THREE.Vector3(), right = new THREE.Vector3(), eye = new THREE.Vector3(), e = new THREE.Euler(0, 0, 0, 'YXZ')
  let yaw = 0, pitch = -.05, ground = true, on = false, turned = 0, bob = 0, hurt = 0
  const turn = (dx, dy, k = .0022) => { yaw -= dx * k; pitch = clamp(pitch - dy * k, -1.5, 1.5); turned += Math.hypot(dx, dy) * k }
  addEventListener('mousemove', m => { if (on && document.pointerLockElement === canvas) turn(clamp(m.movementX, -200, 200), clamp(m.movementY, -200, 200)) })
  addEventListener('blur', () => keys.clear())
  const api = {
    p, keys, move, forward, eye, target: null, fly: null, turn, get yaw() { return yaw }, set yaw(a) { yaw = a }, get pitch() { return pitch }, set pitch(a) { pitch = a },
    get on() { return on }, set on(x) { on = x; keys.clear(); move.x = move.z = 0; if (!x && document.pointerLockElement === canvas) document.exitPointerLock() },
    state: () => ({x: p.x, y: p.y, z: p.z, yaw}),
    put(s) {
      p.set(s?.x ?? 32, s?.y ?? 4, s?.z ?? 45); yaw = s?.yaw ?? 0; pitch = s?.pitch ?? -.05; v.set(0, 0, 0)
      if (p.x >= 0 && p.x < 64 && p.z >= 0 && p.z < 64) {
        let n = 0
        while (n++ < 20 && (room.solid(Math.floor(p.x), Math.floor(p.y), Math.floor(p.z)) || room.solid(Math.floor(p.x), Math.floor(p.y + 1), Math.floor(p.z)))) p.y = Math.floor(p.y) + 1
      } else if (worldGround) {
        p.y = Math.max(p.y, worldGround(p.x, p.z))
      }
    },
    jump() { if (ground) { v.y = 7.4; ground = false } }, shake() { hurt = 1 }, push(x, z) { walk(room, p, {x, y: 0, z}, 1, {worldGround, worldBounds}) },
    /** What the crosshair is on: a block, and how far. */
    aim(far = 7, overrideYaw = null, overridePitch = null) {
      if (typeof overrideYaw === 'number' && Number.isFinite(overrideYaw)) {
        const usePitch = (typeof overridePitch === 'number' && Number.isFinite(overridePitch)) ? overridePitch : pitch
        aimEye.set(p.x, p.y + EYE, p.z)
        f3.set(0, 0, -1).applyEuler(aimEuler.set(usePitch, overrideYaw, 0))
        return look(room, aimEye, f3, far)
      }
      return look(room, eye, forward, far)
    },
    /** dt is real time: only what is around him slows down. Returns how fast he moves and turns, for the clock. */
    update(dt, {lean, combat, enemies, cameraOn}) {
      const k = n => keys.has(n) ? 1 : 0, strafe = clamp(move.x + k('KeyD') - k('KeyA') + (k('ArrowRight') - k('ArrowLeft')) * 0, -1, 1), ahead = clamp(move.z + k('KeyW') - k('KeyS'), -1, 1)
      if (on) turn((k('ArrowRight') - k('ArrowLeft')) * dt * 700, (k('ArrowDown') - k('ArrowUp')) * dt * 500)
      forward.set(-Math.sin(yaw), 0, -Math.cos(yaw)); right.set(-forward.z, 0, forward.x)
      const n = Math.max(1, Math.hypot(strafe, ahead)), speed = on && !blocked() ? RUN * (k('ShiftLeft') ? 1.9 : 1) : 0
      if (api.fly) return aloft(dt, {strafe, ahead, rise: k('Space') - k('KeyX'), dash: !!k('ShiftLeft'), charge: !!k('KeyE'), shot: !!k('KeyC')}, lean, cameraOn)
      v.x += ((forward.x * ahead + right.x * strafe) / n * speed - v.x) * Math.min(1, dt * 12); v.z += ((forward.z * ahead + right.z * strafe) / n * speed - v.z) * Math.min(1, dt * 12)
      if (on && k('Space')) api.jump()
      v.y = Math.max(-30, v.y - 20 * dt); ground = walk(room, p, v, dt, {worldGround, worldBounds})
      if (p.y < -12) api.put(null)
      // Soft lock: the nearest enemy near the middle of the view draws the eye. The head turned further than 10 degrees walks round it.
      api.target = combat ? pickTarget(eye, forward3(), enemies) ?? (enemies.includes(api.target) ? pickTarget(eye, forward3(), [api.target], {cone: 60}) : null) : null
      if (api.target) {
        const t = api.target, want = Math.atan2(eye.x - t.x, eye.z - t.z), up = Math.atan2(t.y - eye.y, Math.hypot(t.x - eye.x, t.z - eye.z)), s = Math.min(1, dt * (turned > .0005 ? 0 : 1.3))   // on foot only a nudge, and none while he looks round himself: the hard lock is for the air (sky-fight.js)
        yaw += Math.atan2(Math.sin(want - yaw), Math.cos(want - yaw)) * s; pitch += (up - pitch) * s
        const w = cameraOn ? orbitSpeed(lean.yaw) : 0
        if (w && on) { const to = orbit(p, t, w, dt); walk(room, p, {x: (to.x - p.x) / dt, y: 0, z: (to.z - p.z) / dt}, dt) }
      } else if (cameraOn && combat) yaw += lean.yaw * dt * .02
      hurt = Math.max(0, hurt - dt * 2.5); bob += Math.hypot(v.x, v.z) * dt * 1.7
      const rad = Math.PI / 180, still = matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 1
      e.set(pitch + (cameraOn && !api.target ? lean.pitch * rad * .5 : 0), yaw + (cameraOn && !api.target ? lean.yaw * rad * .5 : 0), lean.roll * rad + Math.sin(hurt * 40) * hurt * .05 * still)
      camera.quaternion.setFromEuler(e)
      const side = lean.peek, free = side && look(room, {x: p.x, y: p.y + EYE, z: p.z}, {x: right.x * Math.sign(side), y: 0, z: right.z * Math.sign(side)}, Math.abs(side) + .25)
      const out = free ? Math.sign(side) * Math.max(0, free.t - .25) : side          // not through a wall
      eye.set(p.x + right.x * out, p.y + EYE + (ground ? Math.abs(Math.sin(bob)) * .05 * still : 0), p.z + right.z * out)
      camera.position.copy(eye); forward.set(0, 0, -1).applyQuaternion(camera.quaternion)
      const spin = turned / Math.max(dt, .001); turned = 0
      return {walk: Math.hypot(v.x, v.z), spin, side: (v.x * right.x + v.z * right.z) / RUN}
    },
  }
  /** In the air (sky-fight.js decides): six directions, and the eye stays on whom he fights. */
  function aloft(dt, hand, lean, cameraOn) {
    const f = forward3(), flat = Math.hypot(f.x, f.z) || 1, look = {x: f.x, y: f.y, z: f.z}
    right.set(-f.z / flat, 0, f.x / flat)
    if (cameraOn && !hand.strafe) hand.strafe = clamp(-orbitSpeed(lean.yaw) / 1.6, -1, 1)
    const s = api.fly(dt, {...hand, ...(on ? {} : {strafe: 0, ahead: 0, rise: 0}), look, right: {x: right.x, y: 0, z: right.z}})
    v.set(s.v.x, s.v.y, s.v.z); walk(room, p, v, dt, {worldGround, worldBounds}); ground = false
    eye.set(p.x, p.y + EYE, p.z)
    if (s.look) {
      const x = s.look.x - eye.x, y = s.look.y - eye.y, z = s.look.z - eye.z, k = s.fast ? 1 : 1 - Math.exp(-dt * 11), want = Math.atan2(-x, -z)
      yaw += Math.atan2(Math.sin(want - yaw), Math.cos(want - yaw)) * k; pitch += (clamp(Math.atan2(y, Math.hypot(x, z)), -1.45, 1.45) - pitch) * k
    }
    const rad = Math.PI / 180, calm = matchMedia('(prefers-reduced-motion: reduce)').matches
    hurt = Math.max(0, hurt - dt * 2.5); bank += ((calm ? 0 : s.bank) - bank) * Math.min(1, dt * 9)
    camera.quaternion.setFromEuler(e.set(pitch, yaw, (lean.roll + bank) * rad + (calm ? 0 : Math.sin(hurt * 40) * hurt * .05)))
    camera.position.copy(eye); forward.set(0, 0, -1).applyQuaternion(camera.quaternion)
    if (!calm) { const fov = camera.fov + (s.fov - camera.fov) * Math.min(1, dt * 7); if (Math.abs(fov - camera.fov) > .02) { camera.fov = fov; camera.updateProjectionMatrix() } }
    turned = 0
    return {walk: 0, spin: 0, side: clamp((v.x * right.x + v.z * right.z) / 11, -1, 1)}
  }
  let bank = 0
  const f3 = new THREE.Vector3(), aimEye = new THREE.Vector3(), aimEuler = new THREE.Euler(0, 0, 0, 'YXZ')
  function forward3() { f3.set(0, 0, -1).applyEuler(e.set(pitch, yaw, 0)); forward.copy(f3); return f3 }
  return api
}
