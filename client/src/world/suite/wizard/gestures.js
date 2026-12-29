import {normalizeHandLandmarks} from '../../../input/handSigns.js'

const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, (a.z ?? 0) - (b.z ?? 0))
const clamp = (value, lo, hi) => Math.max(lo, Math.min(hi, value))
const fingerTips = [8, 12, 16, 20]
const holdMs = 125
const maxFrameGap = 220

export function readWizardHand(points) {
  if (!Array.isArray(points) || points.length !== 21) return null
  for (const p of points) {
    if (!p || !Number.isFinite(p.x) || !Number.isFinite(p.y) || !Number.isFinite(p.z ?? 0)) return null
    if (Math.abs(p.x) > 2 || Math.abs(p.y) > 2 || Math.abs(p.z ?? 0) > 2) return null
  }
  const scale = distance(points[0], points[9])
  if (scale < .024 || scale > 1) return null
  const hand = normalizeHandLandmarks(points, {deadzoneBottomY: .92})
  if (hand.deadzone || hand.curls.some(curl => !Number.isFinite(curl))) return null
  const straight = fingerTips.map(tip => {
    const a = points[tip - 3], b = points[tip - 2], c = points[tip - 1], d = points[tip]
    const chain = distance(a, b) + distance(b, c) + distance(c, d)
    return chain > scale * .27 && chain < scale * 2.7 ? distance(a, d) / chain : -1
  })
  if (straight.some(ratio => ratio < 0)) return null
  const extended = straight.map((ratio, i) => ratio > .88 || hand.curls[i + 1] < .31)
  const landmarks = points.map(p => ({x: p.x, y: p.y, z: p.z ?? 0}))
  const thumb = landmarks[4], wrist = landmarks[0]
  const index = distance(thumb, landmarks[8]) / scale
  const middle = distance(thumb, landmarks[12]) / scale
  const pinchTip = index <= middle ? 8 : 12
  const pinch = Math.min(index, middle)
  const mid = landmarks[9]
  const roll = clamp(Math.atan2(mid.x - wrist.x, wrist.y - mid.y), -.85, .85)
  const thumbTucked = hand.curls[0] > .58 && distance(thumb, mid) / scale < .87
  const pinkyTucked = hand.curls[4] > .62 && straight[3] < .84
  return {
    curls: hand.curls, spread: hand.spread, pinch, pinchTip, roll, scale,
    landmarks, wrist, point: landmarks[pinchTip], tips: [landmarks[8], landmarks[12]],
    forward: {x: (mid.x - wrist.x) / scale, y: (wrist.y - mid.y) / scale},
    summon: extended[0] && extended[1] && extended[2] && thumbTucked && pinkyTucked && pinch > .34,
    extended,
  }
}

export function createWizardGestures({onSummon, onCharge, onFlick, onCancel}) {
  let previous = null, last = -Infinity, summonAt = null, pinchAt = null
  let summonRest = null, pinchRest = null
  let summonArmed = true, pinchArmed = true, charged = false, chargedTip = null, releasedAt = null
  let nextSummon = -Infinity, nextFlick = -Infinity

  function reset() {
    if (charged) onCancel()
    previous = null
    last = -Infinity
    summonAt = pinchAt = releasedAt = summonRest = pinchRest = null
    summonArmed = pinchArmed = true
    charged = false
    chargedTip = null
    nextSummon = nextFlick = -Infinity
  }

  function sample(hand, time) {
    if (!hand || !Number.isFinite(time)) { reset(); return }
    if (time <= last) return
    if (time - last > maxFrameGap) reset()
    const elapsed = (time - last) / 1000
    last = time

    if (hand.summon) {
      summonRest = null
      summonAt ??= time
      if (summonArmed && time - summonAt >= holdMs && time >= nextSummon) {
        summonArmed = false
        nextSummon = time + 950
        onSummon()
      }
    } else {
      summonAt = null
      summonRest ??= time
      if (time - summonRest > 95) summonArmed = true
    }

    if (hand.pinch < .23) {
      pinchRest = null
      pinchAt ??= time
      if (!charged && pinchArmed && time - pinchAt >= holdMs && time >= nextFlick) {
        charged = onCharge() !== false
        chargedTip = hand.pinchTip
        pinchArmed = false
      }
    } else if (hand.pinch > .38) {
      pinchRest ??= time
      pinchAt = null
      if (time - pinchRest > 70) pinchArmed = true
    } else {
      pinchRest = null
    }

    if (charged && previous && elapsed > 0) {
      const index = chargedTip === 8 ? 0 : 1
      const stretch = (hand.pinch - previous.pinch) / elapsed
      const snap = (distance(hand.tips[index], hand.wrist) / hand.scale -
        distance(previous.tips[index], previous.wrist) / previous.scale) / elapsed
      const wristSpeed = distance(hand.wrist, previous.wrist) / hand.scale / elapsed
      if (hand.pinch > .30 && stretch > 3.7 && (snap > 2.2 || wristSpeed > 3.4)) releasedAt = time
      if (releasedAt !== null && time - releasedAt > 155) releasedAt = null
      if (hand.pinch > .38 && hand.extended[index] && releasedAt !== null && time >= nextFlick) {
        charged = false
        chargedTip = releasedAt = null
        nextFlick = time + 510
        onFlick(hand)
      }
    }
    previous = hand
  }

  return {sample, reset, consumeCharge() { charged = false; chargedTip = releasedAt = null }}
}
