// One camera. It follows Genie until a scene asks for a shot, and always eases back.
import * as THREE from 'spatial-three'

export function createEye(stage) {
  const {camera, world} = stage, eye = new THREE.Vector3(10, 6, 20), look = new THREE.Vector3(), wantEye = new THREE.Vector3(), wantLook = new THREE.Vector3()
  let shot = null, age = 0, fov = 50, shake = 0, cut = true, pace = 4
  const me = {
    yaw: .6, pitch: .2, far: 5.8, target: new THREE.Vector3(), calm: false,
    /** shot(seconds, eye, look) fills both vectors and may return a field of view. */
    show(next, {now = false, speed = 4} = {}) { shot = next; age = 0; cut ||= now; pace = speed },
    follow(now = false) { shot = null; cut ||= now; pace = 7 },
    get busy() { return !!shot },
    turn(dx, dy) { me.yaw -= dx; me.pitch = Math.min(1.25, Math.max(-.25, me.pitch + dy)) },
    zoom(k) { me.far = Math.min(26, Math.max(2.2, me.far * k)) },
    shake(k) { if (!me.calm) shake = Math.min(1, Math.max(shake, k)) },
    /** Where a point of the screen (0..1) meets the ground, up to a distance. */
    aim(x, y, far = 60) {
      const ray = new THREE.Vector3(x * 2 - 1, 1 - y * 2, .5).unproject(camera).sub(camera.position).normalize(), p = new THREE.Vector3()
      for (let d = 1; d < far; d += .6) { p.copy(camera.position).addScaledVector(ray, d); const g = world.ground(p.x, p.z); if (p.y <= g) { p.y = g; return p } }
      p.copy(camera.position).addScaledVector(ray, far * .6)
      return p
    },
    update(real) {
      age += real
      let want = 50
      if (shot) want = shot(age, wantEye, wantLook) ?? 50
      else {
        const c = Math.cos(me.pitch)
        wantLook.copy(me.target).y += 1.35
        const aside = camera.aspect < 1 ? 0 : me.far * .16              // over the shoulder: the aim stays clear
        wantLook.x += Math.cos(me.yaw) * aside; wantLook.z -= Math.sin(me.yaw) * aside
        wantEye.set(wantLook.x + Math.sin(me.yaw) * c * me.far, wantLook.y + Math.sin(me.pitch) * me.far, wantLook.z + Math.cos(me.yaw) * c * me.far)
      }
      if (camera.aspect < 1) want = Math.min(78, want * 1.35)          // a phone held upright sees too little otherwise
      wantEye.y = Math.max(wantEye.y, world.place.visible ? world.ground(wantEye.x, wantEye.z) + .45 : -1e9)
      const k = cut ? 1 : 1 - Math.exp(-real * pace)
      eye.lerp(wantEye, k); look.lerp(wantLook, cut ? 1 : 1 - Math.exp(-real * pace * 1.4)); fov += (want - fov) * k
      cut = false
      camera.position.copy(eye); camera.lookAt(look)
      if (shake > .004) {
        const t = performance.now() / 1000, s = shake * shake
        camera.position.x += Math.sin(t * 47) * s * .3; camera.position.y += Math.sin(t * 59 + 1) * s * .3
        camera.rotateZ(Math.sin(t * 41 + 2) * s * .035)
        shake *= Math.exp(-real * 4.6)
      }
      if (Math.abs(camera.fov - fov) > .01) { camera.fov = fov; camera.updateProjectionMatrix() }
    },
  }
  return me
}
