export function pixelGrid(width, height, pixelHeight) {
  const scale = Math.max(1, Math.round(Math.max(width, height) / (pixelHeight * 16 / 9)))
  const baseWidth = Math.ceil(width / scale), baseHeight = Math.ceil(height / scale)
  return {
    scale, baseWidth, baseHeight,
    offsetX: Math.floor((baseWidth * scale - width) / 2),
    offsetY: Math.floor((baseHeight * scale - height) / 2)
  }
}

// Lock a reference plane to the display grid. Moving the projection's principal
// point keeps interaction, camera transforms, and near/far clipping intact.
export function snapProjection(T, camera, width, height, grid, distance, enabled) {
  const original = camera.projectionMatrix.clone()
  const inverse = camera.projectionMatrixInverse.clone()
  camera.updateWorldMatrix(true, false)
  const view = camera.matrixWorldInverse.elements, p = camera.projectionMatrix.elements
  const shift = new T.Vector2()
  p[0] *= width / (grid.baseWidth * grid.scale)
  p[5] *= height / (grid.baseHeight * grid.scale)
  if (enabled) {
    const perspective = Boolean(camera.isPerspectiveCamera)
    const depth = perspective ? Math.max(camera.near * 2, distance) : 1
    const x = view[12] * p[0] / depth + (perspective ? -p[8] : p[12])
    const y = view[13] * p[5] / depth + (perspective ? -p[9] : p[13])
    const xPixel = (x + 1) * grid.baseWidth / 2 - .5
    const yPixel = (y + 1) * grid.baseHeight / 2 - .5
    shift.set(2 * (Math.round(xPixel) - xPixel) / grid.baseWidth,
      2 * (Math.round(yPixel) - yPixel) / grid.baseHeight)
    if (perspective) { p[8] -= shift.x; p[9] -= shift.y }
    else { p[12] += shift.x; p[13] += shift.y }
  }
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert()
  return {
    shift,
    projection: camera.projectionMatrix.clone(),
    inverseProjection: camera.projectionMatrixInverse.clone(),
    cameraWorld: camera.matrixWorld.clone(),
    cameraView: camera.matrixWorldInverse.clone(),
    restore() {
      camera.projectionMatrix.copy(original)
      camera.projectionMatrixInverse.copy(inverse)
    }
  }
}

export function stepWind(object, restorers) {
  const source = object.material
  if (!source) return
  const list = Array.isArray(source) ? source : [source]
  for (const material of list) {
    if (!object.userData.arenaBlades && !object.userData.pixelWind && !material?.userData?.pixelWind) continue
    const uniforms = material?.uniforms, time = uniforms?.uTime
    if (!time || !Number.isFinite(time.value)) continue
    uniforms.uTime = {value: Math.floor(time.value * 8) / 8}
    restorers.push(() => { uniforms.uTime = time })
  }
}

// Scoped shadow atlases keep the host's cached maps and update policy intact.
// In r187 the orthographic frustum and the sampling matrix are produced together.
export function snapShadow(light, atlas, renderShadows, restorers) {
  const {shadow} = light, camera = shadow?.camera
  if (!light.isDirectionalLight || !light.castShadow || !renderShadows.enabled ||
      !camera?.isOrthographicCamera || typeof shadow._updateMatrix !== 'function') return
  const saved = {
    map: shadow.map, mapPass: shadow.mapPass, needs: shadow.needsUpdate, radius: shadow.radius,
    matrix: shadow.matrix.clone(), frustum: shadow.getFrustum().clone(),
    method: shadow.updateMatrices, ownsMethod: Object.hasOwn(shadow,'updateMatrices'), projection: camera.projectionMatrix.clone(),
    inverse: camera.projectionMatrixInverse.clone(), position: camera.position.clone(),
    quaternion: camera.quaternion.clone(), matrixWorld: camera.matrixWorld.clone(),
    matrixWorldInverse: camera.matrixWorldInverse.clone(), local: camera.matrix.clone(),
    worldDirty: camera.matrixWorldNeedsUpdate
  }
  const entry = atlas.get(light) ?? {map: null, mapPass: null}
  atlas.set(light, entry)
  shadow.map = entry.map
  shadow.mapPass = entry.mapPass
  shadow.needsUpdate = saved.needs || !entry.map
  if (!entry.map) renderShadows.needsUpdate = true
  // Preserve the host shadow technique and remove the per-fragment PCF disk
  // rotation from directional lighting. Hardware AA remains at a single tap.
  shadow.radius = 0
  shadow.updateMatrices = function (...args) {
    camera.projectionMatrix.copy(saved.projection)
    saved.method.apply(this, args)
    const x = shadow.matrix.elements[12] * shadow.mapSize.x
    const y = shadow.matrix.elements[13] * shadow.mapSize.y
    const dx = (Math.round(x) - x) / shadow.mapSize.x
    const dy = (Math.round(y) - y) / shadow.mapSize.y
    camera.projectionMatrix.elements[12] += 2 * dx
    camera.projectionMatrix.elements[13] += 2 * dy
    camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert()
    this._updateMatrix(camera, this.matrix, this.getFrustum())
  }
  restorers.push(() => {
    entry.map = shadow.map
    entry.mapPass = shadow.mapPass
    shadow.map = saved.map
    shadow.mapPass = saved.mapPass
    shadow.needsUpdate = saved.needs
    shadow.radius = saved.radius
    shadow.matrix.copy(saved.matrix)
    shadow.getFrustum().copy(saved.frustum)
    if (saved.ownsMethod) shadow.updateMatrices = saved.method
    else delete shadow.updateMatrices
    camera.projectionMatrix.copy(saved.projection)
    camera.projectionMatrixInverse.copy(saved.inverse)
    camera.position.copy(saved.position)
    camera.quaternion.copy(saved.quaternion)
    camera.matrixWorld.copy(saved.matrixWorld)
    camera.matrixWorldInverse.copy(saved.matrixWorldInverse)
    camera.matrix.copy(saved.local)
    camera.matrixWorldNeedsUpdate = saved.worldDirty
  })
}
