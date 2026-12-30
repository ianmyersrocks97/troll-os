// Hands, head and eyes to one dot on the Home Room. Numbers in, small steps out: no camera, no page, no pixels here.
// A step is {x, y, act}: x and y are 0..1 across the Home Room, act is move, click, scroll, zoom_in, zoom_out, stop or hide.
import {createHands, oneEuro} from './gesture.mjs'

// Every number is a first guess, tried on made-up movements only. Tune them with a real person at the real camera.
export const TUNING = {
  edge: .18,           // hand: this much of the picture at each side is not needed to reach the screen's edge
  pinchOpen: .5,       // hand: thumb and finger this far apart (in hand sizes) lets go
  pinchMaxMs: 1500,    // hand: a longer pinch is a rest, not a press
  palmMs: 800,         // hand: an open palm held still this long is Stop
  palmStill: .35,      // hand: picture widths a second
  scroll: 3,           // hand: two fingers, screen heights for one picture height
  zoomRatio: 1.35,     // two hands: this much further apart or closer is one step
  yaw: 5, pitch: 6,    // head: screens for one face width or height of turning
  centreFrames: 12,    // head: looks at the middle this many pictures first
  shut: .55,           // eyes: shut is this part of the person's own open eye
  blinkMinMs: 350, blinkMaxMs: 1500, // eyes: shorter is a natural blink, longer is a rest
  lostMs: 400,
}
const clamp = n => Math.min(1, Math.max(0, n))
const gap = (a, b, k = 1) => Math.hypot((a.x - b.x) * k, a.y - b.y)

/** 478 face points to three numbers. Straight ahead is about yaw 0; the points themselves go no further. */
export function readFace(p, aspect = 1) {
  const at = i => ({x: p[i].x * aspect, y: p[i].y})
  const [nose, left, right, top, chin] = [1, 234, 454, 10, 152].map(at)
  const w = Math.max(gap(left, right), 1e-3), h = Math.max(gap(top, chin), 1e-3)
  // Measured along the face's own sideways line, so a tilted head does not move the dot.
  const ux = (right.x - left.x) / w, uy = (right.y - left.y) / w
  const eye = (up, down, a, b) => gap(at(up), at(down)) / Math.max(gap(at(a), at(b)), 1e-3)
  return {
    yaw: ((nose.x - (left.x + right.x) / 2) * ux + (nose.y - (left.y + right.y) / 2) * uy) / w,
    pitch: (-(nose.x - (top.x + chin.x) / 2) * uy + (nose.y - (top.y + chin.y) / 2) * ux) / h,
    open: Math.max(eye(159, 145, 33, 133), eye(386, 374, 263, 362)), // the eye that is more open: a wink is not a press
  }
}

export function createHandPointer(T = TUNING) {
  const hands = createHands()
  let dot = null, pinch = null, palm = null, two = null, scrollY = null
  return (raw, ms) => {
    // The picture is mirrored so that right is right.
    const f = hands.read(raw.map(h => h.map(([x, y, z]) => ({x: 1 - x, y, z}))), ms)
    if (!f.hands) {
      pinch = palm = two = scrollY = null // a hand that leaves in the middle of a pinch never presses
      if (!f.lost || !dot) return null
      dot = null
      return {x: .5, y: .5, act: 'hide'}
    }
    const span = v => clamp((v - T.edge) / (1 - 2 * T.edge))
    const step = act => ({...dot, act})
    if (f.hands > 1 && f.apart !== null) {
      pinch = palm = scrollY = null
      dot ??= {x: .5, y: .5}
      two ??= f.apart
      const act = f.apart > two * T.zoomRatio ? 'zoom_in' : f.apart < two / T.zoomRatio ? 'zoom_out' : null
      if (act) two = f.apart
      return act && step(act)
    }
    two = null
    if (f.pose === 'PALM' && Math.hypot(f.velocity.x, f.velocity.y) < T.palmStill) {
      palm ??= {since: ms, done: false}
      if (!palm.done && ms - palm.since >= T.palmMs) { palm.done = true; dot ??= {x: .5, y: .5}; return step('stop') }
    } else palm = null
    if (pinch) { // the dot waits where the pinch began: closing the fingers must not move it
      if (f.pinch < T.pinchOpen) return null
      const press = ms - pinch.since <= T.pinchMaxMs
      pinch = null
      return press ? step('click') : null
    }
    if (f.pose === 'PINCH') { if (dot) pinch = {since: ms}; return null }
    if (f.pose === 'TWO_FINGERS') {
      const dy = scrollY === null ? 0 : (f.aim.y - scrollY) * T.scroll
      scrollY = f.aim.y
      return dot && dy ? {...step('scroll'), dy: Math.max(-1, Math.min(1, dy))} : null
    }
    scrollY = null
    if (f.pose !== 'POINT') return null
    dot = {x: span(f.aim.x), y: span(f.aim.y)}
    return step('move')
  }
}

export function createHeadPointer(T = TUNING) {
  const smooth = [oneEuro(1, .6), oneEuro(1, .6)]
  let base = null, sum = null, dot = null, shut = null, seen = -Infinity
  const push = (face, ms) => {
    if (!face) {
      shut = null
      if (!dot || ms - seen < T.lostMs) return null
      dot = null
      return {x: .5, y: .5, act: 'hide'}
    }
    seen = ms
    if (!base) {
      sum ??= {yaw: 0, pitch: 0, open: 0, n: 0}
      for (const k of ['yaw', 'pitch', 'open']) sum[k] += face[k]
      if (++sum.n < T.centreFrames) return null
      base = {yaw: sum.yaw / sum.n, pitch: sum.pitch / sum.n, open: sum.open / sum.n}
    }
    if (face.open < base.open * T.shut) { shut ??= ms; return null } // the dot waits while the eyes are shut
    if (shut !== null) {
      const held = ms - shut
      shut = null
      if (dot && held >= T.blinkMinMs && held <= T.blinkMaxMs) return {...dot, act: 'click'}
    }
    dot = {x: clamp(.5 - smooth[0].filter((face.yaw - base.yaw) * T.yaw, ms / 1000)),
      y: clamp(.5 + smooth[1].filter((face.pitch - base.pitch) * T.pitch, ms / 1000))}
    return {...dot, act: 'move'}
  }
  push.centre = () => { base = sum = null; for (const f of smooth) f.reset() }
  return push
}

/** How long no picture came, looked at a few times a second. A page that froze saw no pictures either, so one look adds at most `most` ms. */
export function createQuiet(now, most = 500) {
  let last = now, total = 0
  return {
    reset() { total = 0 },
    look(ms) { total += Math.min(Math.max(0, ms - last), most); last = ms; return total },
  }
}
