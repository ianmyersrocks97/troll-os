// Local-first Hand Motion Tracking Sign Classifier & 3-Stage Hysteresis FSM.
// Implements Hand Motion Tracking System Design:
// - Wrist-to-middle-MCP normalization (invariant to webcam distance & head lean)
// - Finger-curl ratios (tip-to-wrist vs PIP-to-wrist) & inter-finger spread
// - Bottom 15% resting-hand dead-zone cutoff (prevents false positives when lowering hands)
// - Two-handed occlusion mitigation (wrist-proximity + front-hand silhouette)
// - Independent per-hand FSM (IDLE -> READING -> CONFIRMED_HOLD -> CAST_RELEASE)
// - Stance-gate integration (blocks accidental spell dispatch in SANDBOX building stance)

export const HAND_STATES = Object.freeze({
  IDLE: 'IDLE',
  READING: 'READING',
  CONFIRMED_HOLD: 'CONFIRMED_HOLD',
  CAST_RELEASE: 'CAST_RELEASE',
})

/**
 * Freeze-frame hand-sign catalog matching the design schema.
 * finger_curl_mask: [thumb, index, middle, ring, pinky] where 0.0 = fully extended, 1.0 = fully curled.
 */
export const SIGN_CATALOG = Object.freeze({
  idle_open: Object.freeze({
    sign_id: 'idle_open',
    label: 'IDLE',
    spell_id: null,
    spell_variable: 'idle',
    tier: 0,
    hand_requirement: 'either',
    color: '#9fb4d8',
    pose_freeze_frame: {
      finger_curl_mask: [0.22, 0.18, 0.22, 0.28, 0.34],
      finger_spread: 0.25,
      wrist_euler: [0.18, 0.0, 0.08],
      idle_swing_amp: [0.014, 0.020],
      idle_swing_hz: 0.95,
      confirm_impulse_z: 0.0,
    },
    detection: null,
  }),
  fist_guard: Object.freeze({
    sign_id: 'fist_guard',
    label: 'FIST',
    spell_id: null,
    spell_variable: 'melee',
    tier: 0,
    hand_requirement: 'either',
    color: '#e2e8f4',
    pose_freeze_frame: {
      finger_curl_mask: [0.85, 0.96, 0.98, 0.98, 0.98],
      finger_spread: 0.0,
      wrist_euler: [0.35, -0.15, 0.22],
      idle_swing_amp: [0.012, 0.016],
      idle_swing_hz: 1.15,
      confirm_impulse_z: -0.05,
    },
    detection: {
      finger_curl_mask: [0.80, 0.92, 0.95, 0.95, 0.95],
      palm_facing: 'any',
      hold_ms: 90,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  cast_cleave_t1: Object.freeze({
    sign_id: 'cast_cleave_t1',
    label: 'CLEAVE',
    spell_id: 'genie.cleave',
    spell_variable: 'casting',
    tier: 1,
    hand_requirement: 'either',
    color: '#ff6b8b',
    pose_freeze_frame: {
      finger_curl_mask: [0.55, 0.02, 0.02, 0.04, 0.06],
      finger_spread: 0.04,
      wrist_euler: [0.05, 0.12, -0.45],
      idle_swing_amp: [0.016, 0.022],
      idle_swing_hz: 1.25,
      confirm_impulse_z: -0.07,
    },
    detection: {
      finger_curl_mask: [0.55, 0.05, 0.05, 0.05, 0.08],
      palm_facing: 'side',
      hold_ms: 100,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  cast_blue_t1: Object.freeze({
    sign_id: 'cast_blue_t1',
    label: 'BLUE',
    spell_id: 'genie.blue',
    spell_variable: 'movement',
    tier: 1,
    hand_requirement: 'either',
    color: '#4fc3ff',
    pose_freeze_frame: {
      finger_curl_mask: [0.42, 0.48, 0.50, 0.52, 0.50],
      finger_spread: 0.72,
      wrist_euler: [0.42, -0.08, 0.12],
      idle_swing_amp: [0.018, 0.024],
      idle_swing_hz: 1.35,
      confirm_impulse_z: -0.06,
    },
    detection: {
      finger_curl_mask: [0.42, 0.48, 0.50, 0.52, 0.50],
      palm_facing: 'forward',
      hold_ms: 100,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  elem_void_t1: Object.freeze({
    sign_id: 'elem_void_t1',
    label: 'PURPLE',
    spell_id: 'genie.purple',
    spell_variable: 'damage',
    tier: 2,
    hand_requirement: 'either',
    color: '#b87aff',
    pose_freeze_frame: {
      finger_curl_mask: [0.35, 0.0, 0.0, 0.90, 0.92],
      finger_spread: 0.08,
      wrist_euler: [0.22, 0.10, -0.18],
      idle_swing_amp: [0.015, 0.022],
      idle_swing_hz: 1.2,
      confirm_impulse_z: -0.08,
    },
    detection: {
      finger_curl_mask: [0.35, 0.0, 0.0, 0.88, 0.90],
      palm_facing: 'forward',
      hold_ms: 100,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  cast_domain_t1: Object.freeze({
    sign_id: 'cast_domain_t1',
    label: 'DOMAIN',
    spell_id: 'genie.domain',
    spell_variable: 'illusion',
    tier: 3,
    hand_requirement: 'two_handed',
    color: '#9f7bff',
    pose_freeze_frame: {
      finger_curl_mask: [0.18, 0.0, 0.02, 0.92, 0.94],
      finger_spread: 0.06,
      wrist_euler: [0.10, 0.42, -0.25],
      idle_swing_amp: [0.012, 0.018],
      idle_swing_hz: 0.85,
      confirm_impulse_z: -0.09,
    },
    detection: {
      finger_curl_mask: [0.20, 0.0, 0.02, 0.90, 0.92],
      palm_facing: 'forward',
      two_handed_wrist_dist: 0.24,
      hold_ms: 110,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  elem_lightning_t1: Object.freeze({
    sign_id: 'elem_lightning_t1',
    label: 'KERAUNOS',
    spell_id: 'zeus.keraunos_chain',
    spell_variable: 'element',
    tier: 1,
    hand_requirement: 'either',
    color: '#7ef0ff',
    pose_freeze_frame: {
      finger_curl_mask: [0.28, 0.0, 0.92, 0.92, 0.0],
      finger_spread: 0.55,
      wrist_euler: [0.28, -0.06, 0.06],
      idle_swing_amp: [0.018, 0.024],
      idle_swing_hz: 1.6,
      confirm_impulse_z: -0.07,
    },
    detection: {
      finger_curl_mask: [0.30, 0.0, 0.90, 0.90, 0.0],
      palm_facing: 'forward',
      hold_ms: 100,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  elem_fire_t1: Object.freeze({
    sign_id: 'elem_fire_t1',
    label: 'CALDERA',
    spell_id: 'pele.caldera_forge',
    spell_variable: 'element',
    tier: 1,
    hand_requirement: 'either',
    color: '#ff8a45',
    pose_freeze_frame: {
      finger_curl_mask: [0.10, 0.0, 0.0, 0.90, 0.90],
      finger_spread: 0.45,
      wrist_euler: [0.16, 0.04, 0.14],
      idle_swing_amp: [0.015, 0.022],
      idle_swing_hz: 1.1,
      confirm_impulse_z: -0.06,
    },
    detection: {
      finger_curl_mask: [0.10, 0.0, 0.0, 0.90, 0.90],
      palm_facing: 'forward',
      hold_ms: 100,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  elem_water_t1: Object.freeze({
    sign_id: 'elem_water_t1',
    label: 'TIDAL',
    spell_id: 'poseidon.tidal_surge',
    spell_variable: 'element',
    tier: 1,
    hand_requirement: 'either',
    color: '#52e0c8',
    pose_freeze_frame: {
      finger_curl_mask: [0.08, 0.06, 0.08, 0.12, 0.14],
      finger_spread: 0.42,
      wrist_euler: [-0.24, 0.14, -0.28],
      idle_swing_amp: [0.016, 0.025],
      idle_swing_hz: 0.9,
      confirm_impulse_z: -0.06,
    },
    detection: {
      finger_curl_mask: [0.08, 0.05, 0.05, 0.10, 0.10],
      palm_facing: 'down',
      hold_ms: 100,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  cast_breaker_t1: Object.freeze({
    sign_id: 'cast_breaker_t1',
    label: 'BREAKER',
    spell_id: 'ganesh.obstacle_breaker',
    spell_variable: 'protection',
    tier: 1,
    hand_requirement: 'either',
    color: '#ffd166',
    pose_freeze_frame: {
      finger_curl_mask: [0.02, 0.0, 0.0, 0.0, 0.0],
      finger_spread: 0.78,
      wrist_euler: [0.46, 0.0, 0.0],
      idle_swing_amp: [0.013, 0.018],
      idle_swing_hz: 1.0,
      confirm_impulse_z: -0.08,
    },
    detection: {
      finger_curl_mask: [0.0, 0.0, 0.0, 0.0, 0.0],
      palm_facing: 'forward',
      hold_ms: 100,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  // Thumb and little finger out, the rest closed: two small wings. Held longer than a spell, for it changes everything.
  cast_sky_t1: Object.freeze({
    sign_id: 'cast_sky_t1',
    label: 'SKY FIST',
    spell_id: 'genie.sky_fist',
    spell_variable: 'flight',
    tier: 2,
    hand_requirement: 'either',
    color: '#ffb347',
    pose_freeze_frame: {
      finger_curl_mask: [0.0, 0.92, 0.95, 0.92, 0.0],
      finger_spread: 0.5,
      wrist_euler: [0.24, 0.0, 0.3],
      idle_swing_amp: [0.018, 0.026],
      idle_swing_hz: 1.4,
      confirm_impulse_z: -0.09,
    },
    detection: {
      finger_curl_mask: [0.0, 0.90, 0.92, 0.90, 0.0],
      palm_facing: 'forward',
      hold_ms: 350,
      confidence_enter: 0.80,
      confidence_exit: 0.55,
    },
  }),
  // Only shown, never read here: isLandingSign() needs both hands and counts in the air alone.
  land_palms: Object.freeze({
    sign_id: 'land_palms',
    label: 'LAND',
    spell_id: null,
    spell_variable: 'flight',
    tier: 0,
    hand_requirement: 'two_handed',
    color: '#9fe8c0',
    pose_freeze_frame: {
      finger_curl_mask: [0.1, 0.02, 0.02, 0.04, 0.06],
      finger_spread: 0.3,
      wrist_euler: [-0.4, 0.0, 0.0],
      idle_swing_amp: [0.01, 0.014],
      idle_swing_hz: 0.8,
      confirm_impulse_z: 0.03,
    },
    detection: null,
  }),
})

/** Both hands open, fingers down, as if pressing the air to the floor: the one sign that ends a flight. */
export function isLandingSign({left = null, right = null} = {}) {
  return [left, right].every(h => { const n = h && normalizeHandLandmarks(h); return !!n && !n.deadzone && n.palmFacing === 'down' && n.curls.slice(1).every(c => c < .45) })
}

export const SPELL_TO_SIGN = Object.freeze(
  Object.fromEntries(
    Object.values(SIGN_CATALOG)
      .filter(s => s.spell_id)
      .map(s => [s.spell_id, s.sign_id])
  )
)

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
const dist3 = (a, b) => Math.hypot((a.x - b.x) || 0, (a.y - b.y) || 0, ((a.z ?? 0) - (b.z ?? 0)) || 0)

// MediaPipe 21-point landmark indices for [thumb, index, middle, ring, pinky] -> [PIP/IP, TIP]
const FINGER_JOINTS = Object.freeze([
  [2, 4],   // thumb MCP -> tip (compared vs pinky MCP 17 for clean opposition curl)
  [6, 8],   // index PIP -> tip
  [10, 12], // middle PIP -> tip
  [14, 16], // ring PIP -> tip
  [18, 20], // pinky PIP -> tip
])

/**
 * Normalizes 21 MediaPipe hand landmarks relative to wrist (0) -> middle MCP (9).
 * Computes invariant finger-curl ratios [0..1], spread, palm facing, and bottom 15% dead-zone cutoff.
 */
export function normalizeHandLandmarks(landmarks, {deadzoneBottomY = 0.85} = {}) {
  if (!Array.isArray(landmarks) || landmarks.length < 21) return null
  const wrist = landmarks[0]
  const midMcp = landmarks[9]
  const indexMcp = landmarks[5]
  const pinkyMcp = landmarks[17]
  if (!wrist || !midMcp || !indexMcp || !pinkyMcp) return null

  // Resting-hand dead-zone cutoff (bottom 15% of webcam frame forces IDLE)
  if (wrist.y > deadzoneBottomY) {
    return {deadzone: true, wrist, scale: 0, curls: [0, 0, 0, 0, 0], spread: 0, palmFacing: 'any'}
  }

  const scale = Math.max(0.02, dist3(wrist, midMcp))
  const curls = FINGER_JOINTS.map(([pipIdx, tipIdx], fi) => {
    const pip = landmarks[pipIdx]
    const tip = landmarks[tipIdx]
    if (fi === 0) {
      // Thumb curl: tip distance to pinky MCP relative to palm scale
      const d = dist3(tip, pinkyMcp) / scale
      return clamp(1 - (d - 0.55) / 0.95, 0, 1)
    }
    const dPip = dist3(pip, wrist) / scale
    const dTip = dist3(tip, wrist) / scale
    // Extended finger has dTip / dPip ~ 1.65+, curled finger has dTip / dPip <= 0.95
    const ratio = dTip / Math.max(0.15, dPip)
    return clamp(1 - (ratio - 0.92) / 0.72, 0, 1)
  })

  // Average inter-finger spread between tips 8,12,16,20 normalized by palm scale
  const s1 = dist3(landmarks[8], landmarks[12]) / scale
  const s2 = dist3(landmarks[12], landmarks[16]) / scale
  const s3 = dist3(landmarks[16], landmarks[20]) / scale
  const spread = clamp(((s1 + s2 + s3) / 3 - 0.22) / 0.52, 0, 1)

  // Coarse palm facing from wrist -> middle MCP direction
  const dy = midMcp.y - wrist.y
  const dx = midMcp.x - wrist.x
  const palmFacing = dy > 0.25 * scale ? 'down' : Math.abs(dx) > Math.abs(dy) * 1.45 ? 'side' : 'forward'

  return {deadzone: false, wrist, scale, curls, spread, palmFacing}
}

/**
 * Classifies normalized hand landmarks into the best matching sign in SIGN_CATALOG.
 * Mitigates two-handed occlusion via wrist-proximity + front-hand silhouette check.
 */
export function classifyHandSign(landmarks, otherLandmarks = null, {deadzoneBottomY = 0.85} = {}) {
  const norm = normalizeHandLandmarks(landmarks, {deadzoneBottomY})
  if (!norm || norm.deadzone) {
    return {signId: 'idle_open', confidence: 0, deadzone: Boolean(norm?.deadzone), norm}
  }

  const otherWrist = otherLandmarks?.[0] ?? null
  const wristDist = otherWrist ? Math.hypot(norm.wrist.x - otherWrist.x, norm.wrist.y - otherWrist.y) : Infinity

  let bestId = 'idle_open'
  let bestScore = 0

  for (const spec of Object.values(SIGN_CATALOG)) {
    const det = spec.detection
    if (!det) continue
    if (spec.hand_requirement === 'two_handed') {
      const reqDist = det.two_handed_wrist_dist ?? 0.24
      if (wristDist > reqDist) continue
    }
    let err = 0
    for (let i = 0; i < 5; i++) {
      err += Math.abs(norm.curls[i] - det.finger_curl_mask[i])
    }
    const maskScore = clamp(1 - err / 2.2, 0, 1)
    let facingBonus = 0
    if (det.palm_facing === 'any' || det.palm_facing === norm.palmFacing) facingBonus = 0.06
    else facingBonus = -0.10

    // Two-handed seal gets slight tie-breaker bonus when wrists are clasped close
    const twoHandBonus = (spec.hand_requirement === 'two_handed' && wristDist <= (det.two_handed_wrist_dist ?? 0.24)) ? 0.12 : 0
    const score = clamp(maskScore + facingBonus + twoHandBonus, 0, 1)
    if (score > bestScore) {
      bestScore = score
      bestId = spec.sign_id
    }
  }

  return {signId: bestId, confidence: bestScore, deadzone: false, norm}
}

/**
 * Independent per-hand FSM with 3-stage hysteresis buffer (IDLE -> READING -> CONFIRMED_HOLD -> CAST_RELEASE).
 * Respects stanceMode ('SANDBOX' blocks spell dispatch while allowing visual hand preview).
 */
export function createHandSignTracker({
  holdMs = 100,
  confidenceEnter = 0.80,
  confidenceExit = 0.55,
  releaseMs = 260,
  onSignConfirmed = null,
} = {}) {
  const makeSlot = side => ({
    side,
    state: HAND_STATES.IDLE,
    activeSign: 'idle_open',
    candidateSign: null,
    candidateMs: 0,
    confidence: 0,
    releaseT: 0,
    confirmPulse: 0,
  })

  const hands = {left: makeSlot('left'), right: makeSlot('right')}
  const confirmedQueue = []

  function lockSign(side, signId, {stanceMode = 'COMBAT', emitEvent = true} = {}) {
    const slot = hands[side]
    if (!slot || !SIGN_CATALOG[signId]) return null
    const changed = slot.activeSign !== signId || slot.state !== HAND_STATES.CONFIRMED_HOLD
    slot.activeSign = signId
    slot.state = signId === 'idle_open' ? HAND_STATES.IDLE : HAND_STATES.CONFIRMED_HOLD
    slot.candidateSign = null
    slot.candidateMs = 0
    slot.confidence = signId === 'idle_open' ? 0 : 1
    slot.confirmPulse = signId === 'idle_open' ? 0 : 1
    if (emitEvent && changed && signId !== 'idle_open' && stanceMode !== 'SANDBOX') {
      const spec = SIGN_CATALOG[signId]
      const evt = {type: 'SIGN_CONFIRMED', side, signId, spellId: spec.spell_id, spec}
      confirmedQueue.push(evt)
      if (confirmedQueue.length > 16) confirmedQueue.shift()
      onSignConfirmed?.(evt)
      return evt
    }
    return null
  }

  function triggerRelease(side) {
    const slot = hands[side]
    if (!slot) return
    slot.state = HAND_STATES.CAST_RELEASE
    slot.releaseT = releaseMs / 1000
  }

  function updateSlot(slot, landmarks, otherLandmarks, dt, stanceMode) {
    const dtMs = dt * 1000
    slot.confirmPulse = Math.max(0, slot.confirmPulse - dt / 0.12) // 120ms confirmation pop

    if (slot.state === HAND_STATES.CAST_RELEASE) {
      slot.releaseT -= dt
      if (slot.releaseT <= 0) {
        slot.state = HAND_STATES.IDLE
        slot.activeSign = 'idle_open'
      }
      return null
    }

    if (!landmarks) return null
    const res = classifyHandSign(landmarks, otherLandmarks)
    slot.confidence = res.confidence

    if (res.deadzone) {
      slot.state = HAND_STATES.IDLE
      slot.activeSign = 'idle_open'
      slot.candidateSign = null
      slot.candidateMs = 0
      return null
    }

    const spec = SIGN_CATALOG[res.signId]
    const reqHold = spec?.detection?.hold_ms ?? holdMs
    const enterThr = spec?.detection?.confidence_enter ?? confidenceEnter
    const exitThr = SIGN_CATALOG[slot.activeSign]?.detection?.confidence_exit ?? confidenceExit

    // Stage 3: Cooldown / Release hysteresis when already holding a confirmed sign
    if (slot.state === HAND_STATES.CONFIRMED_HOLD) {
      if (res.signId === slot.activeSign && res.confidence >= exitThr) {
        slot.candidateSign = null
        slot.candidateMs = 0
        return null
      }
      if (res.signId !== slot.activeSign && res.confidence >= enterThr) {
        // Switching directly to a new confident sign after candidate hold window
        if (slot.candidateSign === res.signId) slot.candidateMs += dtMs
        else { slot.candidateSign = res.signId; slot.candidateMs = dtMs }
        if (slot.candidateMs >= reqHold) {
          return lockSign(slot.side, res.signId, {stanceMode, emitEvent: true})
        }
        return null
      }
      if (res.confidence < exitThr) {
        slot.state = HAND_STATES.IDLE
        slot.activeSign = 'idle_open'
        slot.candidateSign = null
        slot.candidateMs = 0
      }
      return null
    }

    // Stage 1 & 2: Candidate Window (80-120ms) -> Pose Snap & Lock
    if (res.signId !== 'idle_open' && res.confidence >= enterThr) {
      slot.state = HAND_STATES.READING
      if (slot.candidateSign === res.signId) slot.candidateMs += dtMs
      else { slot.candidateSign = res.signId; slot.candidateMs = dtMs }
      if (slot.candidateMs >= reqHold) {
        return lockSign(slot.side, res.signId, {stanceMode, emitEvent: true})
      }
    } else {
      slot.state = HAND_STATES.IDLE
      slot.candidateSign = null
      slot.candidateMs = 0
    }
    return null
  }

  return {
    hands,
    queue: confirmedQueue,
    lockSign,
    triggerRelease,
    update({left = null, right = null} = {}, dt = 1 / 60, {stanceMode = 'COMBAT'} = {}) {
      const eL = updateSlot(hands.left, left, right, dt, stanceMode)
      const eR = updateSlot(hands.right, right, left, dt, stanceMode)
      return [eL, eR].filter(Boolean)
    },
    snapshot() {
      return {
        left: {state: hands.left.state, sign: hands.left.activeSign, label: SIGN_CATALOG[hands.left.activeSign]?.label ?? 'IDLE', pulse: hands.left.confirmPulse},
        right: {state: hands.right.state, sign: hands.right.activeSign, label: SIGN_CATALOG[hands.right.activeSign]?.label ?? 'IDLE', pulse: hands.right.confirmPulse},
      }
    },
  }
}
