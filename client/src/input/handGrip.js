// What a hand in the camera's picture does with things: closing takes, thumb to index pinches, opening lets go, rolling the wrist twists.
// Points come from readBody() (combatTracker.js): x to his right, y down, z smaller towards the lens. Numbers only, no picture.
export const LOST_S = .5                                          // a hand the camera loses this long still holds
const SHUT = .6, OPEN = .38, WIDE = .2, PINCH = .34, UNPINCH = .62     // takes above SHUT, lets go below OPEN: a shaky picture lies between them
const dist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z), clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))

/** How far a finger is bent over the palm, 0..1: the angle between the palm's line and the finger's. The sign reader's own curl compares lengths and calls a real straight finger .4 shut. */
const bent = (lm, knuckle) => {
  const w = lm[0], k = lm[knuckle], t = lm[knuckle + 3], a = {x: k.x - w.x, y: k.y - w.y, z: k.z - w.z}, b = {x: t.x - k.x, y: t.y - k.y, z: t.z - k.z}
  return clamp(Math.acos(clamp((a.x * b.x + a.y * b.y + a.z * b.z) / (Math.hypot(a.x, a.y, a.z) * Math.hypot(b.x, b.y, b.z) || 1), -1, 1)) / 2.2, 0, 1)
}
/** One look at one hand: how shut its four fingers are, 0..1, how far thumb and index are apart in palms, and what that means after `was`. */
export function gripOf(lm, was = 'open') {
  if (!(lm?.length >= 21)) return null
  const [index, ...rest] = [5, 9, 13, 17].map(k => bent(lm, k)), three = (rest[0] + rest[1] + rest[2]) / 3, shut = (index + three * 3) / 4, apart = dist(lm[4], lm[8]) / Math.max(.02, dist(lm[0], lm[9]))
  const state = was !== 'open' ? (shut > OPEN || apart < UNPINCH ? was : 'open') : apart < PINCH && three < SHUT ? 'pinch' : shut > SHUT ? 'grab' : 'open'
  return {state, shut, apart, wide: shut < WIDE && apart > UNPINCH}
}

/** Which way the knuckles lie round the line of the hand, as he sees it himself: more is clockwise when the hand points away from him. since: an earlier answer. */
export function rollOf(lm, since = null) {
  const v = (a, b) => [lm[b].x - lm[a].x, lm[a].y - lm[b].y, (lm[b].z ?? 0) - (lm[a].z ?? 0)], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
  const flat = k => { const d = dot(k, a); return k.map((c, i) => c - a[i] * d) }, a = v(0, 9), k = v(17, 5), long = Math.hypot(...a) || 1
  for (let i = 0; i < 3; i++) a[i] /= long
  const now = flat(k)
  if (!since) return {k: now, angle: 0}
  const from = flat(since.k), x = [from[1] * now[2] - from[2] * now[1], from[2] * now[0] - from[0] * now[2], from[0] * now[1] - from[1] * now[0]]
  let angle = Math.atan2(dot(x, a), dot(from, now))
  angle += Math.round((since.angle - angle) / 2 / Math.PI) * 2 * Math.PI     // past half a turn it goes on counting
  return {k: since.k, angle}
}

/** One hand over time. see() is called every picture; the same points twice are one look. */
export function createGrip() {
  let state = 'open', lost = 0, was = '', loose = 0, turn = null, size = 0
  const g = {
    seen: false, shut: 0, roll: 0, at: {x: 0, y: 0, z: 0}, get state() { return state },
    /** Returns 'grab', 'pinch', 'open' or 'lost' when that has just happened. middle: how far down the middle of the picture is. */
    see(lm, dt, middle = .375) {
      if (!lm) {
        g.seen = false; lost += dt
        if (lost <= LOST_S) return null
        size = 0; was = ''
        if (state === 'open') return null
        state = 'open'; return 'lost'
      }
      lost = 0
      const mark = [0, 4, 8, 12, 17].map(i => lm[i].x + ',' + lm[i].y).join()
      if (mark === was) return null
      was = mark
      const r = gripOf(lm, state); if (!r) return null
      const wide = Math.max(dist(lm[0], lm[9]), dist(lm[5], lm[17]) * 1.25), mean = k => (lm[0][k] + lm[5][k] + lm[9][k] + lm[17][k]) / 4
      // One lens sees no better depth than this: a hand that comes at it grows.
      if (!size) size = wide; else if (state === 'open') size += (wide - size) * .08
      g.seen = true; g.shut = r.shut; g.at = {x: mean('x') - .5, y: middle - mean('y'), z: clamp(-Math.log(wide / size) * .45, -.35, .15)}
      if (state !== 'open') {
        turn = rollOf(lm, turn); g.roll = turn.angle
        loose = r.state === 'open' ? loose + 1 : 0
        if (loose < (r.wide ? 1 : 2)) return null
        state = 'open'; loose = 0; return 'open'
      }
      if (r.state === 'open') return null
      state = r.state; loose = 0; turn = rollOf(lm); g.roll = 0
      return state
    },
  }
  return g
}

/** Hands that are busy with a thing are not shown to the sign reader, so they cast nothing. */
export const freeHands = (hands, busy) => ({left: busy('left') ? null : hands?.left ?? null, right: busy('right') ? null : hands?.right ?? null})

/** The speed a thing leaves with. trail: [{x, y, z, t}], oldest first. The fastest short stretch of the last moments counts, for the fingers open a little
 *  after the flick; a hand that hardly moved drops it. A real flick is helped along a little, for nobody throws hard at his own screen. */
export function throwSpeed(trail, now, {window = .24, stretch = .07, most = 13} = {}) {
  const near = trail.filter(p => now - p.t <= window), out = {x: 0, y: 0, z: 0}
  let best = 0
  for (let i = 0; i < near.length; i++) for (let j = i + 1; j < near.length; j++) {
    const a = near[i], b = near[j], dt = b.t - a.t; if (dt < stretch) continue
    const v = {x: (b.x - a.x) / dt, y: (b.y - a.y) / dt, z: (b.z - a.z) / dt}, s = Math.hypot(v.x, v.y, v.z)
    if (s > best) { best = s; Object.assign(out, v) }
    break
  }
  if (best < .45) return {x: 0, y: 0, z: 0}
  const k = Math.min(most / best, 1 + 1.5 * clamp((best - .5) / 1.2, 0, 1))
  return {x: out.x * k, y: out.y * k, z: out.z * k}
}
