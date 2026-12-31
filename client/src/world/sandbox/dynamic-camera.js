// Dynamic Action-Centering Camera with First-Person & Third-Person perspectives.
// - Smoothly keeps the player + active combat/spell action centered in frame.
// - Dynamically pulls out much farther as action spreads or intensifies (punches, spells, flight, multi-enemy fights).
// - Collision-safe spring arm (fast push-in before walls, smooth pull-out when clear).
// - Outputs exact center-frame focusDistance for Depth-of-Field auto-focus.
// Pure math (zero three.js imports) so Node unit tests verify every behavior directly.

export const CAMERA_PERSPECTIVE = Object.freeze({
  FIRST: 'first',
  THIRD: 'third',
})

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
const mix = (a, b, k) => a + (b - a) * k
const mix3 = (a, b, k) => ({
  x: a.x + (b.x - a.x) * k,
  y: a.y + (b.y - a.y) * k,
  z: a.z + (b.z - a.z) * k,
})
const dist3 = (a, b) => Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z)

export function createDynamicCamera({
  clear = () => 1,
  initialPerspective = CAMERA_PERSPECTIVE.FIRST,
  pullback = 1.15,
  dynamicFraming = true,
} = {}) {
  let perspective = initialPerspective === CAMERA_PERSPECTIVE.THIRD
    ? CAMERA_PERSPECTIVE.THIRD
    : CAMERA_PERSPECTIVE.FIRST
  let pullbackScale = clamp(Number(pullback) || 1.15, 0.5, 2.0)
  let dynamicEnabled = Boolean(dynamicFraming)

  // Smooth spring states
  let thirdBlend = perspective === CAMERA_PERSPECTIVE.THIRD ? 1 : 0
  let actionHeat = 0
  let smoothSpread = 0
  let smoothDist = 6.4 * pullbackScale
  let smoothHeight = 2.35 * pullbackScale
  let smoothFov = 72
  let boomFree = 1
  let smoothPos = null
  let smoothTarget = null
  const recentImpacts = [] // [{x, y, z, weight, ttl}]

  function setPerspective(next) {
    perspective = next === CAMERA_PERSPECTIVE.THIRD
      ? CAMERA_PERSPECTIVE.THIRD
      : CAMERA_PERSPECTIVE.FIRST
    return perspective
  }

  function togglePerspective() {
    return setPerspective(
      perspective === CAMERA_PERSPECTIVE.THIRD
        ? CAMERA_PERSPECTIVE.FIRST
        : CAMERA_PERSPECTIVE.THIRD
    )
  }

  /** Registers an active action/spell/combat burst so the camera pulls out & frames it in center view. */
  function noteAction(at, {intensity = 0.75, duration = 2.2} = {}) {
    actionHeat = clamp(Math.max(actionHeat, intensity), 0, 1.5)
    if (at && [at.x, at.y, at.z].every(Number.isFinite)) {
      recentImpacts.push({
        x: at.x,
        y: at.y,
        z: at.z,
        weight: clamp(intensity, 0.25, 1.5),
        ttl: clamp(duration, 0.4, 5.0),
        maxTtl: clamp(duration, 0.4, 5.0),
      })
      if (recentImpacts.length > 8) recentImpacts.shift()
    }
  }

  function reset() {
    actionHeat = 0
    smoothSpread = 0
    boomFree = 1
    smoothPos = null
    smoothTarget = null
    recentImpacts.length = 0
  }

  /**
   * Computes the action center point and spread radius around the player so the camera
   * keeps the action in center frame and pulls back far enough to show the whole clash.
   */
  function analyzeAction(eye, forward, {target = null, enemies = [], flying = false, inCombat = false, casting = false, punching = false, walkSpeed = 0} = {}) {
    const anchor = {x: eye.x, y: eye.y - 0.18, z: eye.z}
    const points = []
    let maxDist = 0

    // Primary locked target gets highest weight
    if (target && [target.x, target.y, target.z].every(Number.isFinite)) {
      const d = dist3(anchor, target)
      if (d > 0.3 && d < 36) {
        points.push({x: target.x, y: target.y, z: target.z, w: 1.45})
        maxDist = Math.max(maxDist, d)
      }
    }

    // Active nearby enemies within action sightline
    if (Array.isArray(enemies)) {
      for (const e of enemies) {
        if (!e || e.dying) continue
        const ex = e.x ?? e.spot?.x, ey = (e.y ?? e.spot?.y ?? anchor.y) + (e.arch?.height ?? 1.8) * 0.45, ez = e.z ?? e.spot?.z
        if (![ex, ey, ez].every(Number.isFinite)) continue
        const d = Math.hypot(ex - anchor.x, ey - anchor.y, ez - anchor.z)
        if (d < 0.25 || d > 26) continue
        const dirDot = ((ex - anchor.x) * forward.x + (ey - anchor.y) * forward.y + (ez - anchor.z) * forward.z) / d
        if (dirDot < -0.35 && d > 8) continue
        const w = clamp(1.15 - d / 28, 0.2, 1.1) * (dirDot > 0.1 ? 1.2 : 0.65)
        points.push({x: ex, y: ey, z: ez, w})
        maxDist = Math.max(maxDist, d)
      }
    }

    // Recent spell impacts / punch hits
    for (const imp of recentImpacts) {
      const d = dist3(anchor, imp)
      if (d < 42) {
        const fade = clamp(imp.ttl / imp.maxTtl, 0, 1)
        points.push({x: imp.x, y: imp.y, z: imp.z, w: imp.weight * fade * 1.15})
        maxDist = Math.max(maxDist, d)
      }
    }

    let sumW = 0, cx = 0, cy = 0, cz = 0
    for (const p of points) {
      sumW += p.w
      cx += p.x * p.w
      cy += p.y * p.w
      cz += p.z * p.w
    }

    // Target instantaneous heat based on live action signals
    const liveHeat = clamp(
      (inCombat ? 0.55 : 0) +
      (flying ? 0.72 : 0) +
      (casting ? 0.68 : 0) +
      (punching ? 0.42 : 0) +
      Math.min(0.65, points.length * 0.22) +
      clamp((walkSpeed - 4.5) * 0.08, 0, 0.35),
      0,
      1.4
    )

    // Blend center-frame target between player + forward look and the live action centroid
    const lookAheadDist = 8.5
    const defaultLook = {
      x: anchor.x + forward.x * lookAheadDist,
      y: anchor.y + forward.y * lookAheadDist + 0.12,
      z: anchor.z + forward.z * lookAheadDist,
    }
    let focusPoint = {
      x: anchor.x + forward.x * 2.2,
      y: anchor.y + 0.15,
      z: anchor.z + forward.z * 2.2,
    }
    if (sumW > 0.01 && dynamicEnabled) {
      const actionCentroid = {x: cx / sumW, y: cy / sumW, z: cz / sumW}
      // Pull the frame center right onto the midpoint between the player and the action!
      const playerActionMid = mix3(anchor, actionCentroid, 0.48)
      const pullToAction = clamp(0.32 + sumW * 0.24, 0.32, 0.78)
      focusPoint = mix3(focusPoint, playerActionMid, pullToAction)
    } else {
      focusPoint = mix3(anchor, defaultLook, 0.28)
    }

    return {anchor, focusPoint, spread: Math.min(26, maxDist), liveHeat, actionCount: points.length}
  }

  /**
   * Advances camera springs and returns the resolved camera pose.
   * Returns null only when pure first-person has zero pullback active,
   * otherwise returns {perspective, thirdBlend, pos, to, fov, focusDistance, showBody, showFpHands, pullbackDistance, actionHeat}.
   */
  function step(dt, {
    eye,
    forward,
    target = null,
    enemies = [],
    flying = false,
    inCombat = false,
    casting = false,
    punching = false,
    walkSpeed = 0,
    baseFov = 72,
    calm = false,
  }) {
    const safeDt = clamp(Number(dt) || 0, 0, 0.1)
    for (let i = recentImpacts.length - 1; i >= 0; i--) {
      recentImpacts[i].ttl -= safeDt
      if (recentImpacts[i].ttl <= 0) recentImpacts.splice(i, 1)
    }

    const {anchor, focusPoint, spread, liveHeat} = analyzeAction(eye, forward, {
      target, enemies, flying, inCombat, casting, punching, walkSpeed,
    })

    // Smooth action heat: rises rapidly on bursts, relaxes gently so camera doesn't pump
    const targetHeat = Math.max(liveHeat, actionHeat * Math.exp(-safeDt * 0.85))
    const heatRate = targetHeat > actionHeat ? 7.5 : 1.65
    actionHeat += (targetHeat - actionHeat) * (1 - Math.exp(-safeDt * heatRate))
    if (actionHeat < 0.004) actionHeat = 0

    smoothSpread += (spread - smoothSpread) * (1 - Math.exp(-safeDt * (spread > smoothSpread ? 5.5 : 1.8)))

    const wantThird = perspective === CAMERA_PERSPECTIVE.THIRD ? 1 : 0
    const blendRate = calm ? 24 : 7.5
    thirdBlend += (wantThird - thirdBlend) * (1 - Math.exp(-safeDt * blendRate))
    if (Math.abs(wantThird - thirdBlend) < 0.002) thirdBlend = wantThird

    // Compute desired boom distance & height: generously pulled back in 3P, pulling out even FARTHER during action!
    const spreadExtra = dynamicEnabled ? clamp(smoothSpread * 0.34, 0, 7.6) : 0
    const heatExtra = dynamicEnabled ? actionHeat * 3.1 : 0
    const flyExtra = flying ? 2.8 : 0
    const desiredDist = clamp((6.0 + spreadExtra + heatExtra + flyExtra) * pullbackScale, 3.4, 20.5)
    const desiredHeight = clamp((2.2 + smoothSpread * 0.14 + actionHeat * 1.15 + (flying ? 1.2 : 0)) * pullbackScale, 1.1, 8.2)

    smoothDist += (desiredDist - smoothDist) * (1 - Math.exp(-safeDt * 4.5))
    smoothHeight += (desiredHeight - smoothHeight) * (1 - Math.exp(-safeDt * 4.5))

    const flatLen = Math.hypot(forward.x, forward.z) || 1
    const fx = forward.x / flatLen, fz = forward.z / flatLen
    const rx = -fz, rz = fx

    // Subtle right-shoulder offset while calm; slides straight to center-line during combat/action to keep action centered!
    const shoulderSide = mix(0.42, 0.0, clamp(actionHeat * 0.9, 0, 1))
    // Pitch influence lets looking up/down arc smoothly around the player in 3rd person
    const pitchTilt = clamp(-forward.y, -0.75, 0.75)
    const vertOff = smoothHeight + pitchTilt * smoothDist * 0.42
    const horizDist = Math.max(2.2, smoothDist * Math.cos(pitchTilt * 0.35))

    const rawThirdPos = {
      x: anchor.x - fx * horizDist + rx * shoulderSide,
      y: anchor.y + vertOff,
      z: anchor.z - fz * horizDist + rz * shoulderSide,
    }

    // Wall / ground collision shortening (fast snap inward, smooth spring outward)
    const rayFree = clamp(clear(anchor, rawThirdPos), 0.08, 1)
    const distRaw = dist3(anchor, rawThirdPos) || 1
    const safeFree = rayFree >= 1 ? 1 : Math.max(0.08, rayFree - 0.32 / distRaw)
    const boomRate = safeFree < boomFree ? 26 : 5.5
    boomFree += (safeFree - boomFree) * (1 - Math.exp(-safeDt * boomRate))
    const safeThirdPos = mix3(anchor, rawThirdPos, boomFree)

    // Smooth camera position & look-at target
    if (!smoothPos || safeDt === 0) {
      smoothPos = {...safeThirdPos}
      smoothTarget = {...focusPoint}
    } else {
      const kPos = 1 - Math.exp(-safeDt * (calm ? 24 : 11))
      const kTgt = 1 - Math.exp(-safeDt * (calm ? 24 : 12))
      smoothPos = mix3(smoothPos, safeThirdPos, kPos)
      smoothTarget = mix3(smoothTarget, focusPoint, kTgt)
    }

    // Blend between First-Person eye and Dynamic Third-Person spring arm
    const finalPos = mix3(eye, smoothPos, thirdBlend)
    const fpLookTarget = {
      x: eye.x + forward.x * 16,
      y: eye.y + forward.y * 16,
      z: eye.z + forward.z * 16,
    }
    // Even in First Person, subtly nudge framing toward center-frame action focus when dynamicFraming is active
    const fpAim = dynamicEnabled && actionHeat > 0.15
      ? mix3(fpLookTarget, smoothTarget, clamp(actionHeat * 0.18, 0, 0.22))
      : fpLookTarget
    const finalTo = mix3(fpAim, smoothTarget, thirdBlend)

    // Dynamic FOV widens smoothly during intense action & wider pullbacks
    const dynamicFovBoost = (!calm && dynamicEnabled)
      ? clamp(actionHeat * 6.5 + (flying ? 4.5 : 0) + clamp((walkSpeed - 4.5) * 0.9, 0, 3.5), 0, 14)
      : 0
    const targetFov = baseFov + dynamicFovBoost * (0.45 + 0.55 * thirdBlend)
    smoothFov += (targetFov - smoothFov) * (1 - Math.exp(-safeDt * 6))

    const focusDistance = clamp(dist3(finalPos, smoothTarget), 1.2, 85)

    return {
      perspective,
      thirdBlend,
      active: thirdBlend > 0.005,
      pos: finalPos,
      to: finalTo,
      fov: smoothFov,
      focusDistance,
      pullbackDistance: dist3(anchor, finalPos),
      actionHeat,
      spread: smoothSpread,
      showBody: thirdBlend > 0.14,
      showFpHands: thirdBlend < 0.28,
    }
  }

  return {
    get perspective() { return perspective },
    set perspective(v) { setPerspective(v) },
    get isThirdPerson() { return perspective === CAMERA_PERSPECTIVE.THIRD },
    get thirdBlend() { return thirdBlend },
    get pullback() { return pullbackScale },
    set pullback(v) { if (Number.isFinite(Number(v))) pullbackScale = clamp(Number(v), 0.5, 2.0) },
    get dynamicFraming() { return dynamicEnabled },
    set dynamicFraming(v) { dynamicEnabled = Boolean(v) },
    get actionHeat() { return actionHeat },
    setPerspective,
    togglePerspective,
    noteAction,
    reset,
    step,
  }
}
