// The camera of Hero City: orbit in the garage, chase, slow film orbit on autopilot, over the shoulder in a fight, wide in the air.
// It never goes through a wall, and it cuts (instead of flying) when the hero steps through a rift.
import * as THREE from 'spatial-three'

const wrap = a => Math.atan2(Math.sin(a), Math.cos(a)), mix = (a, b, k) => a + (b - a) * k
export function createView({camera, town, look: post}) {
  const at = new THREE.Vector3(), aim = new THREE.Vector3(), wantAt = new THREE.Vector3(), wantAim = new THREE.Vector3(), pivot = new THREE.Vector3()
  let cut = true, fov = 55, shake = 0, orbit = 0, tight = 1, rush = 0, t = 0
  const me = {
    yaw: 0, pitch: .16, off: 0, idle: 9, calm: false, flash: 0,
    /** Right and down are +, in radians. */
    turn(dx, dy) { if (!Number.isFinite(dx) || !Number.isFinite(dy)) return; me.yaw -= dx; me.off -= dx; me.pitch = Math.min(1.2, Math.max(-1.1, me.pitch + dy)); if (dx || dy) me.idle = 0 },
    shake(k) { shake = Math.min(1, Math.max(shake, k)) }, cut() { cut = true }, orbitFrom(a) { orbit = a },
    shift(x, z) { for (const v of [at, aim, wantAt, wantAim]) { v.x += x; v.z += z } camera.position.x += x; camera.position.z += z },
    /** see: {mode, x, y, z, yaw, speed, target: Vector3 | null, garage} */
    update(real, see) {
      t += real; me.idle += real
      const {mode, x, y, z} = see, tall = camera.aspect < 1 ? 1.3 : 1
      let want = 58, pace = 9, far = 5, guard = true
      if (mode === 'GARAGE') {
        orbit += real * .22
        const a = orbit - me.off, g = see.garage, [px, pz] = g.place(Math.sin(a) * 4.3, -7.2 + Math.cos(a) * 5.7)
        wantAt.set(px, 1.75 + Math.sin(t * .23) * .5 + Math.max(-.6, Math.min(1.8, me.pitch - .16)), pz); wantAim.set(x, .75, z); want = 52 * tall; pace = 4; guard = false
      } else if (mode === 'AUTOPILOT') {
        orbit += real * .13
        const a = orbit - me.off, l = 8.6 + Math.sin(t * .19) * 2.2, h = 2.3 + Math.sin(t * .27) * 1.35
        wantAim.set(x - Math.sin(see.yaw) * 2.2, 1.05, z - Math.cos(see.yaw) * 2.2); wantAt.set(x + Math.sin(a) * l, Math.max(.7, h + (me.pitch - .16) * 5), z + Math.cos(a) * l); want = 50 * tall; pace = 3.2
      } else if (mode === 'DRIVE') {
        const k = Math.min(1, see.speed / 47)
        if (me.idle > 1.2) me.off *= Math.exp(-real * 2.4)
        me.yaw = see.yaw + me.off; me.pitch += (.16 - me.pitch) * (me.idle > 1.2 ? real * 2 : 0)
        const a = me.yaw, l = 7 - k * 1.2, back = me.pitch * 5
        wantAim.set(x - Math.sin(see.yaw) * 4, 1.25, z - Math.cos(see.yaw) * 4); wantAt.set(x + Math.sin(a) * l, 2.35 + back * .6, z + Math.cos(a) * l); want = (60 + k * k * 24) * (tall > 1 ? 1.15 : 1); pace = 11
      } else {                                     // on foot and in the air
        const air = see.flying, big = mode === 'KAIJU' && see.target
        far = (air ? big ? 14 : 8.5 + see.speed * .035 : see.target && !big ? 5.6 : 5) * (tall > 1 ? 1.15 : 1)
        if (see.target && me.idle > .5) {         // keep both in the picture
          const dx = see.target.x - x, dy = see.target.y - y - 1.2, dz = see.target.z - z, l = Math.hypot(dx, dz)
          if (l > 1.5) { me.yaw += wrap(Math.atan2(-dx, -dz) + (air ? .1 : .22) - me.yaw) * (1 - Math.exp(-real * 4.2)); me.pitch += (Math.max(-.75, Math.min(.65, (air ? .1 : .2) - Math.atan2(dy, l) * .8)) - me.pitch) * (1 - Math.exp(-real * 3.4)) }
        } else if (air && me.idle > 2 && see.speed < 4) me.pitch += (.1 - me.pitch) * real
        const c = Math.cos(me.pitch), side = tall > 1 ? .1 : .62
        pivot.set(x + Math.cos(me.yaw) * side, y + (air ? 1.35 : 1.55), z - Math.sin(me.yaw) * side)
        wantAim.copy(pivot).add({x: -Math.sin(me.yaw) * c * 6, y: -Math.sin(me.pitch) * 6, z: -Math.cos(me.yaw) * c * 6})
        wantAt.set(pivot.x + Math.sin(me.yaw) * c * far, pivot.y + Math.sin(me.pitch) * far, pivot.z + Math.cos(me.yaw) * c * far)
        wantAt.y = Math.max(wantAt.y, air ? 1.5 : .45); want = (air ? 62 + Math.min(1, see.speed / 46) ** 2 * 20 : 60) * (tall > 1 ? 1.15 : 1); pace = 15
        pivot.y = Math.max(pivot.y, y + 1)
      }
      if (guard) {                                 // walls: come closer at once, go back out slowly
        if (mode === 'DRIVE' || mode === 'AUTOPILOT') pivot.set(x, 1.5, z)
        const free = Math.max(.16, town.clear(pivot, wantAt, .35))
        tight = free < tight ? free : Math.min(free, tight + real * .9)
        wantAt.lerpVectors(pivot, wantAt, tight)
        if (see.cars?.some(c => !c.out && Math.hypot(c.x - wantAt.x, c.z - wantAt.z) < 2.6)) wantAt.y = Math.max(wantAt.y, 2.5)    // over a car, not through it
        if (tight < .45) wantAt.y += (.45 - tight) * 2
      } else tight = 1
      const k = cut ? 1 : 1 - Math.exp(-real * pace), carried = mode === 'DRIVE' || mode === 'AUTOPILOT' || see.speed > 14
      if (carried && !cut && see.dx !== undefined) { at.x += see.dx; at.y += see.dy; at.z += see.dz; aim.x += see.dx; aim.y += see.dy; aim.z += see.dz }    // move with what moves, then settle
      at.lerp(wantAt, k); aim.lerp(wantAim, cut ? 1 : 1 - Math.exp(-real * pace * 1.3)); fov = mix(fov, want, cut ? 1 : 1 - Math.exp(-real * 4)); cut = false
      camera.position.copy(at); camera.lookAt(aim)
      if (shake > .004) {
        const s = me.calm ? 0 : shake * shake
        camera.position.x += Math.sin(t * 47) * s * .28; camera.position.y = Math.max(.25, camera.position.y + Math.sin(t * 59 + 1) * s * .28); camera.rotateZ(Math.sin(t * 41 + 2) * s * .03)
        shake *= Math.exp(-real * 5)
      }
      if (Math.abs(camera.fov - fov) > .01) { camera.fov = fov; camera.updateProjectionMatrix() }
      const fast = mode === 'DRIVE' ? Math.max(0, see.speed - 31) / 16 : see.flying ? Math.max(0, see.speed - 28) / 18 : 0
      rush += (Math.min(1, fast) - rush) * (1 - Math.exp(-real * 5)); me.flash *= Math.exp(-real * 9)
      post.uWarp.value = me.calm || rush < .02 ? 0 : rush * .085; post.uFlash.value = me.calm ? 0 : me.flash < .004 ? 0 : me.flash
      camera.updateMatrixWorld()
    },
  }
  return me
}
