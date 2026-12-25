// Damped Camera Zoom Controller for Level 1 Realms.
// Pairs smooth exponential dolly zoom with subtle pitch and FOV shifts so zooming in/out
// feels tactile while the screen-space locked ASCII grid reveals finer 3D geometry.

const DEG_TO_RAD = Math.PI / 180

export const DEFAULT_CAMERA_BOUNDS = Object.freeze({
  minDistance: 4.5,
  maxDistance: 15.5,
  minPitchRad: 14 * DEG_TO_RAD, // Close-up angle (flatter, eye-level)
  maxPitchRad: 34 * DEG_TO_RAD, // Overview angle (higher, diorama-like)
  minFov: 36,
  maxFov: 50,
})

function clamp(v, lo, hi) {
  return Math.min(hi, Math.max(lo, v))
}

function lerp(a, b, t) {
  return a + (b - a) * t
}

function aspectPadFor(camera) {
  return camera && Number.isFinite(camera.aspect) && camera.aspect > 0
    ? Math.max(1.0, 0.9 / camera.aspect)
    : 1.0
}

export class RealmCameraController {
  constructor(THREE, camera, bounds = DEFAULT_CAMERA_BOUNDS) {
    this.THREE = THREE
    this.camera = camera
    this.bounds = {...DEFAULT_CAMERA_BOUNDS, ...bounds}

    this.target = new THREE.Vector3(0, 1.8, 0)
    this.targetGoal = new THREE.Vector3(0, 1.8, 0)

    this.zoomNormalized = 0.55 // 0 = closest, 1 = widest
    this.zoomGoal = 0.55
    this.azimuth = 0
    this.azimuthGoal = 0
    this.pitchOffset = 0
    this.pitchOffsetGoal = 0

    if (camera) this.update(1.0)
  }

  onWheel(deltaY, sensitivity = 0.0008) {
    if (!Number.isFinite(deltaY)) return this.zoomGoal
    this.zoomGoal = clamp(this.zoomGoal + deltaY * sensitivity, 0.0, 1.0)
    return this.zoomGoal
  }

  orbit(deltaYaw = 0, deltaPitch = 0) {
    if (Number.isFinite(deltaYaw)) this.azimuthGoal += deltaYaw
    if (Number.isFinite(deltaPitch)) {
      this.pitchOffsetGoal = clamp(this.pitchOffsetGoal + deltaPitch, -0.35, 0.45)
    }
  }

  setFocus(worldTarget, zoomLevel, azimuthOffset = undefined) {
    if (worldTarget) {
      let tx, ty, tz
      if (Array.isArray(worldTarget)) {
        [tx, ty, tz] = worldTarget
      } else {
        tx = worldTarget.x; ty = worldTarget.y; tz = worldTarget.z
      }
      if (Number.isFinite(tx) && Number.isFinite(ty) && Number.isFinite(tz)) {
        this.targetGoal.set(tx, ty, tz)
      }
    }
    if (Number.isFinite(zoomLevel)) this.zoomGoal = clamp(zoomLevel, 0.0, 1.0)
    if (Number.isFinite(azimuthOffset)) this.azimuthGoal = azimuthOffset
    this.pitchOffsetGoal = 0
  }

  /** Reset focus target and zoom while preserving the user's current orbit azimuth (M2). */
  resetZoom(zoomLevel = 0.48) {
    if (!Number.isFinite(this.target.x) || !Number.isFinite(this.target.y) || !Number.isFinite(this.target.z)) {
      this.target.set(0, 1.8, 0)
    }
    this.targetGoal.set(0, 1.8, 0)
    this.zoomGoal = clamp(Number.isFinite(zoomLevel) ? zoomLevel : 0.48, 0.0, 1.0)
    this.pitchOffsetGoal = 0
  }

  reset(zoomLevel = 0.52) {
    this.resetZoom(zoomLevel)
    if (!Number.isFinite(this.azimuth)) this.azimuth = 0
    this.azimuthGoal = 0
  }

  snapIntro(startZoom = 0.92, endZoom = 0.48) {
    this.target.set(0, 1.8, 0)
    this.targetGoal.set(0, 1.8, 0)
    this.azimuth = 0
    this.azimuthGoal = 0
    this.pitchOffset = 0
    this.pitchOffsetGoal = 0
    this.zoomNormalized = clamp(startZoom, 0.0, 1.0)
    this.zoomGoal = clamp(endZoom, 0.0, 1.0)
  }

  /** Goal-space state for consistent read/write properties like eye.far += delta (M4). */
  getGoalState(camera = this.camera) {
    const pad = aspectPadFor(camera)
    const distance = lerp(this.bounds.minDistance, this.bounds.maxDistance, this.zoomGoal) * pad
    const basePitch = lerp(this.bounds.minPitchRad, this.bounds.maxPitchRad, this.zoomGoal)
    const pitch = clamp(basePitch + this.pitchOffsetGoal, 0.05, 1.15)
    const fov = lerp(this.bounds.minFov, this.bounds.maxFov, this.zoomGoal)
    return {
      zoomGoal: this.zoomGoal,
      azimuthGoal: this.azimuthGoal,
      distance,
      unpaddedDistance: lerp(this.bounds.minDistance, this.bounds.maxDistance, this.zoomGoal),
      pitch,
      fov,
    }
  }

  getState(camera = this.camera) {
    const pad = aspectPadFor(camera)
    const dist = lerp(this.bounds.minDistance, this.bounds.maxDistance, this.zoomNormalized) * pad
    const basePitch = lerp(this.bounds.minPitchRad, this.bounds.maxPitchRad, this.zoomNormalized)
    const pitch = clamp(basePitch + this.pitchOffset, 0.05, 1.15)
    const fov = lerp(this.bounds.minFov, this.bounds.maxFov, this.zoomNormalized)
    return {
      zoomNormalized: this.zoomNormalized,
      zoomGoal: this.zoomGoal,
      azimuth: this.azimuth,
      azimuthGoal: this.azimuthGoal,
      distance: dist,
      pitch,
      fov,
      target: [this.target.x, this.target.y, this.target.z],
    }
  }

  update(dt, camera = this.camera) {
    const step = Number.isFinite(dt) && dt > 0 ? Math.min(dt, 1.0) : 0
    const damping = 1.0 - Math.exp(-6.5 * step)

    this.zoomNormalized = lerp(this.zoomNormalized, this.zoomGoal, damping)
    this.azimuth = lerp(this.azimuth, this.azimuthGoal, damping)
    this.pitchOffset = lerp(this.pitchOffset, this.pitchOffsetGoal, damping)
    this.target.lerp(this.targetGoal, damping)

    const pad = aspectPadFor(camera)
    const dist = lerp(this.bounds.minDistance, this.bounds.maxDistance, this.zoomNormalized) * pad
    const basePitch = lerp(this.bounds.minPitchRad, this.bounds.maxPitchRad, this.zoomNormalized)
    const pitch = clamp(basePitch + this.pitchOffset, 0.05, 1.15)
    const fov = lerp(this.bounds.minFov, this.bounds.maxFov, this.zoomNormalized)

    if (camera) {
      if (Math.abs(camera.fov - fov) > 0.01) {
        camera.fov = fov
        camera.updateProjectionMatrix?.()
      }
      const horizDist = Math.cos(pitch) * dist
      const vertDist = Math.sin(pitch) * dist
      camera.position.set(
        this.target.x + Math.sin(this.azimuth) * horizDist,
        this.target.y + vertDist,
        this.target.z + Math.cos(this.azimuth) * horizDist,
      )
      camera.lookAt(this.target)
    }

    return {distance: dist, pitch, fov}
  }
}
