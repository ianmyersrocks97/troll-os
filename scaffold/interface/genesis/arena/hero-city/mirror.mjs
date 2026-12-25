// Second looks at the same town: what the wet street mirrors, and what is on the other side of a rift. Each is one small extra picture.
import * as THREE from 'spatial-three'

/** Tilts the near plane of a camera onto a plane in the world, so nothing before the glass is drawn (Lengyel's oblique projection). */
function cutAt(camera, plane) {
  const p = plane.clone().applyMatrix4(camera.matrixWorldInverse), c = new THREE.Vector4(p.normal.x, p.normal.y, p.normal.z, p.constant), m = camera.projectionMatrix.elements
  const q = new THREE.Vector4((Math.sign(c.x) + m[8]) / m[0], (Math.sign(c.y) + m[9]) / m[5], -1, (1 + m[10]) / m[14])
  c.multiplyScalar(2 / c.dot(q))
  m[2] = c.x; m[6] = c.y; m[10] = c.z + 1; m[14] = c.w
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert()
}
export function createViews({renderer, scene, lean}) {
  const make = mip => new THREE.WebGLRenderTarget(4, 4, {type: THREE.HalfFloatType, generateMipmaps: mip, minFilter: mip ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter, depthBuffer: true})
  const glass = make(true), rifts = lean ? [] : [make(false), make(false)], eye = new THREE.PerspectiveCamera(), matrix = new THREE.Matrix4(), bias = new THREE.Matrix4()
  const at = new THREE.Vector3(), to = new THREE.Vector3(), turn = new THREE.Matrix4(), plane = new THREE.Plane()
  function picture(target, hidden) {
    const shown = hidden.map(o => o.visible), auto = renderer.shadowMap.autoUpdate, before = renderer.getRenderTarget()
    for (const o of hidden) o.visible = false
    renderer.shadowMap.autoUpdate = false
    renderer.setRenderTarget(target); renderer.setClearColor(0x05030c, 1); renderer.clear(); renderer.render(scene, eye)
    renderer.setRenderTarget(before); renderer.shadowMap.autoUpdate = auto
    hidden.forEach((o, i) => { o.visible = shown[i] })
  }
  return {
    texture: glass.texture, matrix, sky: {value: new THREE.Color('#5b4476')}, rifts,
    resize(w, h) { const a = Math.max(4, Math.round(w / 2)), b = Math.max(4, Math.round(h / 2)); if (glass.width !== a || glass.height !== b) { glass.setSize(a, b); for (const t of rifts) t.setSize(a, b) } },
    /** The street as a mirror at height zero. hidden: the street itself and whatever should not double. */
    street(camera, hidden) {
      if (lean) return
      camera.updateMatrixWorld()
      camera.getWorldPosition(at); camera.getWorldDirection(to)
      eye.position.set(at.x, -at.y, at.z); eye.up.set(0, 1, 0).applyQuaternion(camera.quaternion); eye.up.y *= -1
      eye.lookAt(at.x + to.x, -(at.y + to.y), at.z + to.z)
      eye.projectionMatrix.copy(camera.projectionMatrix); eye.projectionMatrixInverse.copy(camera.projectionMatrixInverse); eye.updateMatrixWorld()
      matrix.multiplyMatrices(eye.projectionMatrix, eye.matrixWorldInverse)
      picture(glass, hidden)
    },
    /** Through rift a out of rift b. from, to: their world matrices (+z is where you come out). One bounce: inside, rifts are only light. */
    rift(n, camera, from, into, hidden) {
      if (lean) return
      turn.makeRotationY(Math.PI)
      eye.matrixAutoUpdate = false
      eye.matrix.copy(into).multiply(turn).multiply(bias.copy(from).invert()).multiply(camera.matrixWorld)
      eye.matrixWorld.copy(eye.matrix); eye.matrixWorldInverse.copy(eye.matrixWorld).invert(); eye.matrixWorldAutoUpdate = false
      eye.projectionMatrix.copy(camera.projectionMatrix)
      to.set(0, 0, 1).transformDirection(into); at.setFromMatrixPosition(into)
      cutAt(eye, plane.setFromNormalAndCoplanarPoint(to, at))
      picture(rifts[n], hidden)
      eye.matrixAutoUpdate = eye.matrixWorldAutoUpdate = true
    },
    dispose() { glass.dispose(); for (const t of rifts) t.dispose() },
  }
}
