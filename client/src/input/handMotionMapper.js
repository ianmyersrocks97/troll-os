// Motion-control hand mapping layer for always-floating disconnected hands.
// Converts MediaPipe 21-landmark hand tracking, WebXR XRHand joints, or external 6-DoF
// motion controller poses into smooth floating 3D wrist transforms + 5-finger articulation.
// Pure math + THREE passed as argument so Node unit tests run with zero browser globals.

const FINGER_CHAINS = Object.freeze([
  [1, 2, 3, 4],     // thumb: CMC -> MCP -> IP -> TIP
  [5, 6, 7, 8],     // index: MCP -> PIP -> DIP -> TIP
  [9, 10, 11, 12],  // middle
  [13, 14, 15, 16], // ring
  [17, 18, 19, 20], // pinky
])

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
const sub3 = (a, b) => ({x: a.x - b.x, y: a.y - b.y, z: (a.z ?? 0) - (b.z ?? 0)})
const dot3 = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z
const len3 = a => Math.hypot(a.x, a.y, a.z)
const norm3 = a => {
  const l = len3(a)
  return l > 1e-6 ? {x: a.x / l, y: a.y / l, z: a.z / l} : {x: 0, y: 0, z: -1}
}
const cross3 = (a, b) => ({
  x: a.y * b.z - a.z * b.y,
  y: a.z * b.x - a.x * b.z,
  z: a.x * b.y - a.y * b.x,
})

/** Computes a normalized curl (0 = straight, 1 = curled fist) for each of the 5 fingers and per-joint [MCP, PIP, DIP] bends. */
export function extractFingerJoints(landmarks) {
  if (!Array.isArray(landmarks) || landmarks.length < 21) return null
  const wrist = landmarks[0]
  const curls = [0, 0, 0, 0, 0]
  const joints = []
  const spreads = [0, 0, 0, 0, 0]

  const palmAxis = norm3(sub3(landmarks[9], wrist))
  const acrossAxis = norm3(sub3(landmarks[17], landmarks[5]))

  for (let f = 0; f < 5; f++) {
    const [a, b, c, d] = FINGER_CHAINS[f]
    const p0 = f === 0 ? wrist : landmarks[0]
    const pa = landmarks[a], pb = landmarks[b], pc = landmarks[c], pd = landmarks[d]
    const v0 = norm3(sub3(pa, p0))
    const v1 = norm3(sub3(pb, pa))
    const v2 = norm3(sub3(pc, pb))
    const v3 = norm3(sub3(pd, pc))

    // Angle between consecutive phalanges (0 = straight, PI/2..PI = curled)
    const bend1 = clamp(Math.acos(clamp(dot3(v0, v1), -1, 1)) / (f === 0 ? 1.15 : 1.35), 0, 1)
    const bend2 = clamp(Math.acos(clamp(dot3(v1, v2), -1, 1)) / (f === 0 ? 1.15 : 1.45), 0, 1)
    const bend3 = clamp(Math.acos(clamp(dot3(v2, v3), -1, 1)) / (f === 0 ? 1.05 : 1.30), 0, 1)

    curls[f] = clamp(bend1 * 0.28 + bend2 * 0.44 + bend3 * 0.28, 0, 1)
    joints.push([bend1, bend2, bend3])

    // Lateral spread relative to palm centerline
    const s = dot3(v1, acrossAxis)
    const expected = (f - 2) * 0.16
    spreads[f] = clamp((s - expected) * 2.2, -1, 1)
  }

  // Pinch distance normalized by palm scale (thumb tip 4 to index tip 8)
  const palmScale = Math.max(0.03, len3(sub3(landmarks[9], wrist)))
  const pinchDist = len3(sub3(landmarks[4], landmarks[8])) / palmScale
  const pinch = clamp(1 - (pinchDist - 0.18) / 0.55, 0, 1)
  const grip = clamp((curls[1] + curls[2] + curls[3] + curls[4]) * 0.25, 0, 1)

  return {curls, joints, spreads, pinch, grip, palmScale, palmAxis}
}

/**
 * Maps 21 MediaPipe hand landmarks (normalized image coords x,y in 0..1, z relative)
 * into a 3D floating hand pose in viewmodel/player-local space (x right, y up, -z forward).
 */
export function mapLandmarksToFloatingPose(THREE, side, landmarks, {
  mirrorX = true,
  anchor = null,
  reach = {x: 0.78, y: 0.56, z: 0.55},
} = {}) {
  const fingerData = extractFingerJoints(landmarks)
  if (!fingerData) return null

  const sideSign = side === 'left' ? -1 : 1
  const wrist = landmarks[0]
  const indexMcp = landmarks[5]
  const middleMcp = landmarks[9]
  const pinkyMcp = landmarks[17]

  // Normalized screen coords -> centered camera-relative floating coordinates
  const nx = mirrorX ? (0.5 - wrist.x) * 2 : (wrist.x - 0.5) * 2
  const ny = (0.52 - wrist.y) * 2
  // Larger apparent palm scale = hand is closer to camera (pushed forward/nearer)
  const depthBias = clamp((fingerData.palmScale - 0.14) * 2.6, -0.35, 0.38)
  const baseZ = anchor?.z ?? -0.56

  const position = {
    x: clamp(nx * reach.x * 0.58 + (anchor ? anchor.x * 0.18 : sideSign * 0.06), -0.68, 0.68),
    y: clamp(ny * reach.y * 0.56 - 0.06, -0.44, 0.42),
    z: clamp(baseZ - depthBias * reach.z + (wrist.z ?? 0) * 0.45, -0.96, -0.28),
  }

  // Orthonormal palm frame in viewmodel space (fingers point -Z, back of hand +Y, thumb inner)
  const toSpace = p => ({
    x: mirrorX ? -(p.x - wrist.x) : (p.x - wrist.x),
    y: -(p.y - wrist.y),
    z: (p.z ?? 0) - (wrist.z ?? 0) - 0.08,
  })
  const fwdRaw = norm3(toSpace(middleMcp))
  const idxVec = toSpace(indexMcp)
  const pnkVec = toSpace(pinkyMcp)
  // Lateral vector pointing toward thumb side (-sideSign in viewmodel space)
  const acrossRaw = norm3({
    x: (idxVec.x - pnkVec.x) * -sideSign,
    y: (idxVec.y - pnkVec.y) * -sideSign,
    z: (idxVec.z - pnkVec.z) * -sideSign,
  })
  // Z axis points backward (from fingertips toward wrist), X right, Y back-of-hand up
  const zAxis = norm3({x: -fwdRaw.x, y: -fwdRaw.y, z: -fwdRaw.z})
  const yRaw = cross3(zAxis, acrossRaw)
  const yAxis = len3(yRaw) > 1e-4 ? norm3(yRaw) : {x: 0, y: 1, z: 0}
  const xAxis = norm3(cross3(yAxis, zAxis))

  let quaternion = {x: 0, y: 0, z: 0, w: 1}
  if (THREE?.Matrix4 && THREE?.Quaternion && THREE?.Vector3) {
    const m = new THREE.Matrix4().makeBasis(
      new THREE.Vector3(xAxis.x, xAxis.y, xAxis.z),
      new THREE.Vector3(yAxis.x, yAxis.y, yAxis.z),
      new THREE.Vector3(zAxis.x, zAxis.y, zAxis.z),
    )
    const q = new THREE.Quaternion().setFromRotationMatrix(m)
    quaternion = {x: q.x, y: q.y, z: q.z, w: q.w}
  }

  return {
    side,
    source: 'mediapipe',
    position,
    quaternion,
    fingerCurls: fingerData.curls,
    fingerJoints: fingerData.joints,
    fingerSpreads: fingerData.spreads,
    pinch: fingerData.pinch,
    grip: fingerData.grip,
    confidence: 1,
  }
}

/**
 * Stateful 2-hand motion mapper with smooth confidence blending and timeout fallback.
 * Ready for MediaPipe webcam hand landmarks, WebXR XRHand/controllers, or custom external mocap.
 */
export function createHandMotionMapper(THREE, {
  smoothPos = 18,
  smoothRot = 16,
  smoothFinger = 22,
  staleMs = 280,
  mirrorX = true,
} = {}) {
  const makeChannel = side => ({
    side,
    sideSign: side === 'left' ? -1 : 1,
    active: false,
    weight: 0,
    source: null,
    lastAt: -Infinity,
    position: THREE ? new THREE.Vector3(side === 'left' ? -0.34 : 0.34, -0.22, -0.58) : {x: side === 'left' ? -0.34 : 0.34, y: -0.22, z: -0.58},
    targetPos: THREE ? new THREE.Vector3(side === 'left' ? -0.34 : 0.34, -0.22, -0.58) : {x: side === 'left' ? -0.34 : 0.34, y: -0.22, z: -0.58},
    quaternion: THREE ? new THREE.Quaternion() : {x: 0, y: 0, z: 0, w: 1},
    targetQuat: THREE ? new THREE.Quaternion() : {x: 0, y: 0, z: 0, w: 1},
    fingerCurls: [0.18, 0.14, 0.16, 0.22, 0.32],
    targetCurls: [0.18, 0.14, 0.16, 0.22, 0.32],
    fingerJoints: [[0.18, 0.18, 0.18], [0.14, 0.14, 0.14], [0.16, 0.16, 0.16], [0.22, 0.22, 0.22], [0.32, 0.32, 0.32]],
    targetJoints: [[0.18, 0.18, 0.18], [0.14, 0.14, 0.14], [0.16, 0.16, 0.16], [0.22, 0.22, 0.22], [0.32, 0.32, 0.32]],
    fingerSpreads: [0, 0, 0, 0, 0],
    targetSpreads: [0, 0, 0, 0, 0],
    pinch: 0,
    grip: 0,
    confidence: 0,
    worldSpace: false,
  })

  const hands = {left: makeChannel('left'), right: makeChannel('right')}
  let enabled = true

  function applyPose(side, pose, now = performance?.now?.() ?? Date.now()) {
    const ch = hands[side]
    if (!ch || !pose) return false
    if (pose.position && [pose.position.x, pose.position.y, pose.position.z].every(Number.isFinite)) {
      if (ch.targetPos.set) ch.targetPos.set(pose.position.x, pose.position.y, pose.position.z)
      else Object.assign(ch.targetPos, pose.position)
    }
    if (pose.quaternion && [pose.quaternion.x, pose.quaternion.y, pose.quaternion.z, pose.quaternion.w].every(Number.isFinite)) {
      if (ch.targetQuat.set) ch.targetQuat.set(pose.quaternion.x, pose.quaternion.y, pose.quaternion.z, pose.quaternion.w).normalize()
      else Object.assign(ch.targetQuat, pose.quaternion)
    }
    if (Array.isArray(pose.fingerCurls) && pose.fingerCurls.length === 5) {
      for (let i = 0; i < 5; i++) {
        const c = clamp(Number(pose.fingerCurls[i]) || 0, 0, 1)
        ch.targetCurls[i] = c
        if (!Array.isArray(pose.fingerJoints)) ch.targetJoints[i] = [c, c, c]
      }
    }
    if (Array.isArray(pose.fingerJoints) && pose.fingerJoints.length === 5) {
      for (let i = 0; i < 5; i++) {
        const j = pose.fingerJoints[i]
        if (Array.isArray(j) && j.length >= 3) {
          ch.targetJoints[i] = [clamp(+j[0] || 0, 0, 1), clamp(+j[1] || 0, 0, 1), clamp(+j[2] || 0, 0, 1)]
        }
      }
    }
    if (Array.isArray(pose.fingerSpreads) && pose.fingerSpreads.length === 5) {
      for (let i = 0; i < 5; i++) ch.targetSpreads[i] = clamp(Number(pose.fingerSpreads[i]) || 0, -1, 1)
    }
    if (Number.isFinite(pose.pinch)) ch.pinch = clamp(pose.pinch, 0, 1)
    if (Number.isFinite(pose.grip)) ch.grip = clamp(pose.grip, 0, 1)
    ch.confidence = clamp(Number.isFinite(pose.confidence) ? pose.confidence : 1, 0, 1)
    ch.source = pose.source || 'external'
    ch.worldSpace = Boolean(pose.worldSpace)
    ch.lastAt = now
    ch.active = ch.confidence > 0.05
    return true
  }

  /** Convenience helper for MediaPipe handLandmarks ({left, right}). */
  function setLandmarks(handLandmarks, now = performance?.now?.() ?? Date.now()) {
    if (!handLandmarks || typeof handLandmarks !== 'object') return {left: false, right: false}
    const out = {left: false, right: false}
    for (const side of ['left', 'right']) {
      const lm = handLandmarks[side]
      if (Array.isArray(lm) && lm.length >= 21) {
        const mapped = mapLandmarksToFloatingPose(THREE, side, lm, {mirrorX})
        if (mapped) out[side] = applyPose(side, mapped, now)
      }
    }
    return out
  }

  /** Convenience helper for external 6-DoF XR / mocap controllers. */
  function setExternalPose(side, pose, now = performance?.now?.() ?? Date.now()) {
    return applyPose(side, {...pose, source: pose?.source || 'xr'}, now)
  }

  function clear(side = null) {
    const list = side && hands[side] ? [hands[side]] : [hands.left, hands.right]
    for (const ch of list) {
      ch.active = false
      ch.confidence = 0
      ch.lastAt = -Infinity
      ch.source = null
    }
  }

  function update(dt, now = performance?.now?.() ?? Date.now()) {
    const kPos = 1 - Math.exp(-dt * smoothPos)
    const kRot = 1 - Math.exp(-dt * smoothRot)
    const kFin = 1 - Math.exp(-dt * smoothFinger)
    const kBlend = 1 - Math.exp(-dt * 12)

    for (const side of ['left', 'right']) {
      const ch = hands[side]
      const fresh = enabled && ch.active && (now - ch.lastAt) <= staleMs
      const targetW = fresh ? ch.confidence : 0
      ch.weight += (targetW - ch.weight) * kBlend
      if (ch.weight < 0.002 && !fresh) {
        ch.weight = 0
        ch.active = false
      }
      if (!fresh && ch.weight === 0) continue

      if (ch.position.lerp) ch.position.lerp(ch.targetPos, kPos)
      else {
        ch.position.x += (ch.targetPos.x - ch.position.x) * kPos
        ch.position.y += (ch.targetPos.y - ch.position.y) * kPos
        ch.position.z += (ch.targetPos.z - ch.position.z) * kPos
      }

      if (ch.quaternion.slerp) ch.quaternion.slerp(ch.targetQuat, kRot)
      else Object.assign(ch.quaternion, ch.targetQuat)

      for (let i = 0; i < 5; i++) {
        ch.fingerCurls[i] += (ch.targetCurls[i] - ch.fingerCurls[i]) * kFin
        ch.fingerSpreads[i] += (ch.targetSpreads[i] - ch.fingerSpreads[i]) * kFin
        for (let j = 0; j < 3; j++) {
          ch.fingerJoints[i][j] += (ch.targetJoints[i][j] - ch.fingerJoints[i][j]) * kFin
        }
      }
    }
    return hands
  }

  function snapshot() {
    const pick = ch => ({
      side: ch.side,
      active: ch.active,
      weight: ch.weight,
      source: ch.source,
      worldSpace: ch.worldSpace,
      position: {x: ch.position.x, y: ch.position.y, z: ch.position.z},
      quaternion: {x: ch.quaternion.x, y: ch.quaternion.y, z: ch.quaternion.z, w: ch.quaternion.w},
      fingerCurls: [...ch.fingerCurls],
      fingerJoints: ch.fingerJoints.map(j => [...j]),
      fingerSpreads: [...ch.fingerSpreads],
      pinch: ch.pinch,
      grip: ch.grip,
    })
    return {enabled, left: pick(hands.left), right: pick(hands.right)}
  }

  return {
    hands,
    get enabled() { return enabled },
    set enabled(v) { enabled = Boolean(v); if (!enabled) clear() },
    setLandmarks,
    setExternalPose,
    applyPose,
    clear,
    update,
    snapshot,
  }
}
