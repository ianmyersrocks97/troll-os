export function createWizardTargets(THREE, scene, camera, low) {
  const raycaster = new THREE.Raycaster()
  const planeNormal = new THREE.Vector3()
  const normalMatrix = new THREE.Matrix3()
  const instance = new THREE.Matrix4(), inverse = new THREE.Matrix4()
  const localRay = new THREE.Ray(), end = new THREE.Vector3(), bounds = new THREE.Box3()
  const point = new THREE.Vector3(), step = new THREE.Vector3(), time = new THREE.Vector3(), stride = new THREE.Vector3()
  let mesh = null
  const cellsByMesh = new WeakMap()
  const candidates = [], hits = []
  const cellKey = (x, y, z) => x + ':' + y + ':' + z
  let age = Infinity

  function visibleTarget(o) {
    if (!o.visible || o.userData.wizardIgnore) return false
    if (o.userData.wizardSurface) return true
    if (o.userData.citizenId || o.userData.monsterId || o.userData.bot || o.userData.job || o.userData.portal || o.userData.pin) return false
    const name = o.name.toLowerCase()
    return !/(^|[ _-])(sky|fog|helper|hitbox)([ _-]|$)/.test(name)
  }

  function refresh() {
    age = 0
    scene.updateMatrixWorld()
    candidates.length = 0
    function gather(o) {
      if (!visibleTarget(o)) return
      const mats = Array.isArray(o.material) ? o.material : [o.material]
      if (o.isMesh && o.geometry?.attributes.position && !o.isSkinnedMesh &&
          (o.userData.wizardSurface || mats.some(m => m?.visible && !m.transparent && m.side !== THREE.BackSide))) {
        candidates.push(o)
      }
      for (const child of o.children) gather(child)
    }
    for (const child of scene.children) gather(child)
  }

  function getBlocks(obj) {
    const attr = obj.instanceMatrix
    const version = attr.version
    const cached = cellsByMesh.get(obj)
    if (cached?.version === version && cached.count === obj.count) return cached.blocks
    const cells = new Map()
    let blocks = cells
    const attrArray = attr.array
    const count = obj.count
    for (let i = 0; i < count; i++) {
      const start = i * 16, x = attrArray[start + 12] - .5, y = attrArray[start + 13] - .5, z = attrArray[start + 14] - .5
      if (!Number.isInteger(x) || !Number.isInteger(y) || !Number.isInteger(z)) { blocks = null; break }
      if ([0, 5, 10, 15].some(k => attrArray[start + k] !== 1) ||
          [1, 2, 3, 4, 6, 7, 8, 9, 11].some(k => attrArray[start + k] !== 0)) { blocks = null; break }
      cells.set(cellKey(x, y, z), i)
    }
    cellsByMesh.set(obj, {version, count, blocks})
    return blocks
  }

  function intersectBlocks(obj, blocks, min, max, groundOnly) {
    inverse.copy(obj.matrixWorld).invert()
    localRay.copy(raycaster.ray).applyMatrix4(inverse)
    const origin = localRay.origin, dir = localRay.direction
    const worldLength = raycaster.ray.at(max, end).applyMatrix4(inverse).distanceTo(origin)
    const x = Math.floor(origin.x), y = Math.floor(origin.y), z = Math.floor(origin.z)
    point.set(x, y, z)
    step.set(Math.sign(dir.x), Math.sign(dir.y), Math.sign(dir.z))
    for (const axis of ['x', 'y', 'z']) {
      time[axis] = dir[axis] ? (point[axis] + Number(step[axis] > 0) - origin[axis]) / dir[axis] : Infinity
      stride[axis] = dir[axis] ? 1 / Math.abs(dir[axis]) : Infinity
    }
    let travelled = 0
    let found = false
    mesh ??= new THREE.Mesh(obj.geometry, obj.material)
    mesh.geometry = obj.geometry
    mesh.material = obj.material
    while (travelled <= worldLength && !found) {
      const id = blocks.get(cellKey(point.x, point.y, point.z))
      if (id !== undefined) {
        obj.getMatrixAt(id, instance)
        mesh.matrixWorld.multiplyMatrices(obj.matrixWorld, instance)
        const first = hits.length
        mesh.raycast(raycaster, hits)
        for (let i = first; i < hits.length; i++) {
          hits[i].object = obj
          hits[i].instanceId = id
          if (hits[i].distance >= min && (!groundOnly || hits[i].face.normal.y > .55)) found = true
        }
      }
      const axis = time.x <= time.y && time.x <= time.z ? 'x' : time.y <= time.z ? 'y' : 'z'
      travelled = time[axis]
      point[axis] += step[axis]
      time[axis] += stride[axis]
    }
  }

  function trace(origin, direction, max = 20, min = .06, groundOnly = false, accept = null) {
    if (age > (low ? .5 : .32)) refresh()
    raycaster.set(origin, direction)
    raycaster.near = min
    raycaster.far = max
    hits.length = 0
    for (const o of candidates) {
      if (!o.parent || !o.layers.test(camera.layers)) continue
      let visible = true
      for (let ancestor = o; ancestor !== scene; ancestor = ancestor.parent) {
        if (!ancestor || !visibleTarget(ancestor)) { visible = false; break }
      }
      if (!visible) continue
      if (o.isInstancedMesh && o.geometry.getAttribute('aKind') && o.geometry.type === 'BoxGeometry') {
        if (!o.geometry.boundingBox) o.geometry.computeBoundingBox()
        bounds.copy(o.geometry.boundingBox)
        if (bounds.min.x === -.5 && bounds.min.y === -.5 && bounds.min.z === -.5 &&
            bounds.max.x === .5 && bounds.max.y === .5 && bounds.max.z === .5) {
          const blocks = getBlocks(o)
          if (blocks) { intersectBlocks(o, blocks, min, max, groundOnly); continue }
        }
      }
      o.raycast(raycaster, hits)
    }
    hits.sort((a, b) => a.distance - b.distance)
    for (const hit of hits) {
      if (!hit.face || hit.distance > max || hit.distance < min) continue
      instance.copy(hit.object.matrixWorld)
      if (hit.object.isInstancedMesh && Number.isInteger(hit.instanceId)) {
        hit.object.getMatrixAt(hit.instanceId, inverse)
        instance.multiply(inverse)
      }
      normalMatrix.getNormalMatrix(instance)
      planeNormal.copy(hit.face.normal).applyMatrix3(normalMatrix).normalize()
      if (groundOnly && planeNormal.y < .55) continue
      if (accept && !accept(hit)) continue
      return {...hit, normal: planeNormal.clone()}
    }
    return null
  }

  return {trace, update(dt) { age += dt }, invalidate() { age = Infinity }}
}
