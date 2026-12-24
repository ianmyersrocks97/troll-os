// Hand landmarks to a small vocabulary of poses. No model of our own and no pixels: 21 points per hand in, one frame of features out.
// Ported from Ian's GestureWorker.ts. Changed after reading it closely: a fist brings the thumb to the index tip and read as a pinch, a
// hand that left the view and came back read as a flick, and one missed frame looked like a release.
const WRIST = 0, THUMB = 4, INDEX = 8, MIDDLE_MCP = 9, MIDDLE = 12
const FINGERS = [[8, 6], [12, 10], [16, 14], [20, 18]]
export const LOST_MS = 220                      // a hand may blink out this long and still be the same hand
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z)

/** 1-Euro filter (Casiez et al.): heavy smoothing at rest, almost no lag in a flick. */
export function oneEuro(minCutoff = 1.2, beta = .05, dCutoff = 1) {
  let last = null, slope = 0, at = 0
  const alpha = (cutoff, dt) => 1 / (1 + 1 / (2 * Math.PI * cutoff) / dt)
  return {
    reset() { last = null; slope = 0 },
    filter(value, seconds) {
      if (last === null) { last = value; at = seconds; return value }
      const dt = Math.max(seconds - at, 1e-4), a = alpha(dCutoff, dt)
      at = seconds
      slope = a * (value - last) / dt + (1 - a) * slope
      const b = alpha(minCutoff + beta * Math.abs(slope), dt)
      return last = b * value + (1 - b) * last
    },
  }
}

const EMPTY = Object.freeze({x: .5, y: .5, z: 0}), STILL = Object.freeze({x: 0, y: 0, z: 0})

/** One hand's pose from its shape alone. */
export function poseOf(hand) {
  const scale = Math.max(dist(hand[WRIST], hand[MIDDLE_MCP]), .03)
  const [index, middle, ring, pinky] = FINGERS.map(([tip, pip]) => dist(hand[tip], hand[WRIST]) > dist(hand[pip], hand[WRIST]) * 1.12)
  const pinch = dist(hand[THUMB], hand[INDEX]) / scale
  // In a fist every fingertip is home at the palm; in a pinch the index reaches out to meet the thumb.
  const reach = dist(hand[INDEX], hand[MIDDLE_MCP]) / scale
  let pose = 'NONE'
  if (pinch < .34 && (middle || ring || reach > .62)) pose = 'PINCH'
  else if (index && middle && !ring && !pinky) {
    // Crossed: the tips have changed sides compared with their knuckles.
    const knuckles = hand[5].x - hand[MIDDLE_MCP].x, tips = hand[INDEX].x - hand[MIDDLE].x
    pose = knuckles * tips <= 0 && dist(hand[INDEX], hand[MIDDLE]) / scale < .4 ? 'CROSSED' : 'TWO_FINGERS'
  } else if (index && !middle && !ring && !pinky) pose = 'POINT'
  else if (index && middle && ring && pinky) pose = 'PALM'
  else if (!index && !middle && !ring && !pinky) pose = 'FIST'
  return {pose, scale, pinch}
}

export function createHands() {
  const smooth = [oneEuro(), oneEuro(), oneEuro(1, .03)], speed = [oneEuro(3, .2), oneEuro(3, .2), oneEuro(3, .2)]
  let wrist = null, at = 0, size = 0, seen = -Infinity, gap = null
  return {
    /** hands: arrays of 21 {x, y, z} in 0..1 picture space, x already mirrored. */
    read(hands, ms) {
      const t = ms / 1000
      if (ms - seen > LOST_MS) { wrist = null; gap = null; for (const f of [...smooth, ...speed]) f.reset() }
      if (!hands?.length) {
        return {ms, pose: 'NONE', hands: 0, lost: ms - seen > LOST_MS, aim: EMPTY, velocity: STILL, push: 0, pinch: 1, apart: null, closing: 0}
      }
      const [hand, other] = hands, {pose: alone, scale, pinch} = poseOf(hand)
      let apart = null, closing = 0, pose = alone
      if (other) {
        apart = dist(hand[MIDDLE_MCP], other[MIDDLE_MCP]) / scale
        if (gap && t > gap.t) closing = (gap.apart - apart) / (t - gap.t)
        gap = {apart, t}
        if (apart < 1.05) pose = 'CLASP'
        else if (apart < 3.2 && alone === 'PALM' && poseOf(other).pose === 'PALM') pose = 'MOLD'
      } else gap = null
      const raw = alone === 'POINT' || alone === 'PINCH' || alone === 'TWO_FINGERS' ? hand[INDEX] : hand[MIDDLE_MCP]
      const aim = {x: smooth[0].filter(raw.x, t), y: smooth[1].filter(raw.y, t), z: smooth[2].filter(raw.z ?? 0, t)}
      let velocity = STILL, push = 0
      const w = hand[WRIST]
      if (wrist && t > at) {
        const dt = t - at
        velocity = {x: speed[0].filter((w.x - wrist.x) / dt, t), y: speed[1].filter((w.y - wrist.y) / dt, t), z: 0}
        push = speed[2].filter((scale - size) / size / dt, t)     // a hand coming at the lens grows; one lens sees no better depth than that
      }
      wrist = {...w}; at = t; size = scale; seen = ms
      return {ms, pose, hands: hands.length, lost: false, aim, velocity, push, pinch, apart, closing}
    },
  }
}

const PRIMES = {PINCH_DRAG: ['PINCH'], INDEX_POINT: ['POINT'], FIST_CLENCH: ['FIST'], PALM_OPEN: ['PALM'], TWO_FINGER_POINT: ['TWO_FINGERS'],
  INDEX_MIDDLE_CROSS: ['CROSSED'], TWO_HAND_CLASP: ['CLASP'], MOLD_TWO_HANDS: ['MOLD']}
export const FLICK = 1.35, PUSH = 1.1, CLAP = 5
/** Is this frame the held pose that starts the gesture? */
export const primes = (gesture, frame) => PRIMES[gesture]?.includes(frame.pose) ?? false
/** Is this frame the moment that lets it go? from: the gesture that started it. */
export function releases(gesture, frame, from) {
  if (frame.lost || !frame.hands) return false
  const speed = Math.hypot(frame.velocity.x, frame.velocity.y)
  switch (gesture) {
    case 'FORWARD_FLICK': return speed > FLICK || frame.push > PUSH * 1.4
    case 'PALM_PUSH_OUT': return (frame.pose === 'PALM' || frame.pose === 'MOLD') && (frame.push > PUSH || speed > FLICK) || from === 'MOLD_TWO_HANDS' && frame.apart > 3.2
    case 'PINCH_OPEN': return frame.pose !== 'PINCH' && frame.pinch > .5
    case 'CLAP_IMPACT': return frame.pose === 'CLASP' || frame.closing > CLAP && frame.apart < 2
    default: return primes(gesture, frame)
  }
}
