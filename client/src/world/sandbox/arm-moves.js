// How his own fists move, in first person: drawn back, thrown, held at the end, brought home in a curve. Numbers only, so it can be tested.
// x: outward from the middle, y: up, z: away from him is negative. rx, ry, rz: pitch, yaw and roll, roll inward positive.
export const BLOW = Object.freeze({wind: .065, strike: .045, hold: .055, back: .28})
export const BLOW_TIME = BLOW.wind + BLOW.strike + BLOW.hold + BLOW.back, CONTACT = BLOW.wind + BLOW.strike
export const HITSTOP = .045
const O = {x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0}, KEYS = Object.keys(O)
const lerp = (a, b, k) => Object.fromEntries(KEYS.map(n => [n, a[n] + (b[n] - a[n]) * k]))
// [drawn back, thrown]. The fists end beside the middle of the picture, never on it: whom he hits stays in sight.
const MOVES = {
  cross: [{x: .07, y: -.03, z: .13, rx: .12, ry: -.1, rz: -.15}, {x: -.2, y: .13, z: -.46, rx: -.1, ry: .12, rz: 1.05}],
  hook: [{x: .16, y: -.05, z: .08, rx: .05, ry: -.45, rz: -.2}, {x: -.31, y: .1, z: -.34, rx: -.05, ry: .85, rz: .85}],
  upper: [{x: .03, y: -.24, z: .1, rx: -.35, ry: 0, rz: -.3}, {x: -.17, y: .33, z: -.34, rx: .95, ry: .1, rz: .8}],
}
/** t: seconds since it began; from: where the hand was (the last blow may still be on its way home). Null when it is over. */
export function blowPose(kind, t, power = 1, from = O) {
  const [wind, hit] = MOVES[kind], far = lerp(O, hit, .85 + .15 * power)
  if (t < BLOW.wind) { const k = t / BLOW.wind; return lerp(from, lerp(O, wind, power), k * (2 - k)) }
  if ((t -= BLOW.wind) < BLOW.strike) { const k = t / BLOW.strike, p = lerp(lerp(O, wind, power), lerp(O, far, 1.1), k ** .35); if (kind === 'hook') p.x += Math.sin(k * Math.PI) * .1; return p }
  if ((t -= BLOW.strike) < BLOW.hold) return lerp(lerp(O, far, 1.1), far, t / BLOW.hold)
  if ((t -= BLOW.hold) >= BLOW.back) return null
  const k = t / BLOW.back, p = lerp(far, O, 1 - (1 - k) ** 3), bow = Math.sin(k * Math.PI)
  p.x += .07 * bow; p.y -= (kind === 'upper' ? .02 : .08) * bow                     // home by another way than it came
  return p
}
/** Fists up: the left leads, lower and ahead; the right waits by the jaw. The middle stays open. side: -1 left, 1 right. */
export const guardOf = side => side < 0 ? {x: -.03, y: .02, z: -.1, rz: .3} : {x: .03, y: .1, z: .05, rz: .42}
/** What the other hand does meanwhile. */
export const counter = t => t < CONTACT ? Math.sin(t / CONTACT * Math.PI / 2) : Math.max(0, 1 - (t - CONTACT) / (BLOW_TIME - CONTACT))
