// A real body to punches and leaning: 33 MediaPipe pose points in, events out. No pixels and no model here.
// Punch rule ported from Ian's Coach / MYR5 D:/Repos/coach-app/arcade/cover/cover-input.mjs (hard extension snap, fires on the way out);
// lean from arcade/runner/pose-input.mjs, here as nose against the middle of the shoulders, or shoulders against hips.
export const PUNCH = Object.freeze({peak: 4, radial: 4, reach: .6, home: .4, rearm: 140, rest: 300, between: 150, elbow: 105, seen: .5})
export const LEAN = Object.freeze({dead: .12, full: .75, dodge: .6, rearm: .28})
const ARMS = [{hand: 'left', s: 11, e: 13, w: 15}, {hand: 'right', s: 12, e: 14, w: 16}]
const sub = (a, b, k) => [(a.x - b.x) * k, a.y - b.y, ((a.z ?? 0) - (b.z ?? 0)) * k], len = v => Math.hypot(...v)
const good = p => !!p && Number.isFinite(p.x) && Number.isFinite(p.y) && (p.visibility ?? 1) >= PUNCH.seen

/** Degrees at the elbow; 180 is a straight arm. */
export function elbowAngle(s, e, w, aspect = 1) {
  const a = sub(s, e, aspect), b = sub(w, e, aspect), l = len(a) * len(b)
  return l > 0 ? Math.acos(Math.min(1, Math.max(-1, (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / l))) * 180 / Math.PI : 180
}
/** -1..1, right is +. The camera sees the person the other way round unless the picture is mirrored. */
export function leanOf(points, {mirrored = false} = {}) {
  if (![11, 12].every(i => good(points?.[i]))) return 0
  const wide = Math.abs(points[11].x - points[12].x)
  if (wide < .02) return 0
  // The arena's camera blanks the face before anything leaves it; then the shoulders are measured against the hips.
  const middle = (points[11].x + points[12].x) / 2, face = good(points[0])
  if (!face && ![23, 24].every(i => good(points[i]))) return 0
  const off = (face ? points[0].x - middle : middle - (points[23].x + points[24].x) / 2) / wide * (mirrored ? 1 : -1), l = Math.abs(off)
  return l < LEAN.dead ? 0 : Math.sign(off) * Math.min(1, (l - LEAN.dead) / (LEAN.full - LEAN.dead))
}
export function createPoseCombat({aspect = 4 / 3, mirrored = false} = {}) {
  const arms = ARMS.map(a => ({...a, at: null, rel: null, out: 0, armed: true, fired: -1e9}))
  let last = -1e9, lean = 0, ready = true, seen = null
  return {
    get lean() { return lean },
    /** -> {lean, punches: [{hand, power}], dodge: 'left' | 'right' | null} */
    read(points, ms) {
      if (!Array.isArray(points) || points.length < 17 || !Number.isFinite(ms) || seen !== null && ms <= seen) { lean = 0; return {lean, punches: [], dodge: null} }
      const since = seen === null ? .06 : Math.min(.2, (ms - seen) / 1000), punches = []
      seen = ms
      for (const a of arms) {
        const s = points[a.s], e = points[a.e], w = points[a.w]
        if (![s, e, w].every(good)) { a.at = null; continue }
        const arm = len(sub(s, e, aspect)) + len(sub(e, w, aspect))
        if (arm < .02) { a.at = null; continue }
        const rel = sub(w, s, aspect), out = len(rel) / arm, dt = a.at === null ? 0 : (ms - a.at) / 1000
        let speed = 0, grow = 0
        if (dt > 0 && dt < .3) { speed = Math.hypot(rel[0] - a.rel[0], rel[1] - a.rel[1], rel[2] - a.rel[2]) / dt / arm; grow = (out - a.out) / dt }
        Object.assign(a, {rel, out, at: ms})
        if (!a.armed && (out < PUNCH.home || grow < 0 && ms - a.fired >= PUNCH.rearm)) a.armed = true
        // At 15 pictures a second a snap is spread over few of them, so the threshold is softer there.
        const slow = dt > .045 ? .6 : 1
        if (a.armed && speed >= PUNCH.peak * slow && grow >= PUNCH.radial * slow && out >= PUNCH.reach && elbowAngle(s, e, w, aspect) >= PUNCH.elbow &&
            ms - a.fired >= PUNCH.rest && ms - last >= PUNCH.between) {
          a.armed = false; a.fired = last = ms
          punches.push({hand: a.hand, power: Math.min(2, speed / PUNCH.peak)})
        }
      }
      lean += (leanOf(points, {mirrored}) - lean) * (1 - Math.exp(-since / .06))
      let dodge = null
      if (Math.abs(lean) < LEAN.rearm) ready = true
      else if (ready && Math.abs(lean) > LEAN.dodge) { ready = false; dodge = lean > 0 ? 'right' : 'left' }
      return {lean, punches, dodge}
    },
  }
}
