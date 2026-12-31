// The camera steps back the more he weaves: up to two signs stay in his eyes, three or four show him from behind,
// five or more go up over the spell, and the last enemy falls in slow motion. Rules only: no three.js. Runs on real time, or slow motion would slow the camera too.
export const TIER = Object.freeze({EYES: 0, SHOULDER: 1, SKY: 2, KILL: 3})
export const tierFor = signs => signs >= 5 ? TIER.SKY : signs >= 3 ? TIER.SHOULDER : TIER.EYES
export const KILL_REST = 10
const SHOT = {1: {out: .16, hold: .85, back: .3}, 2: {out: .4, hold: 1.8, back: .5}, 3: {out: .22, hold: 1.65, back: .4}}
const smooth = k => { k = Math.min(1, Math.max(0, k)); return k * k * (3 - 2 * k) }
const mix = (a, b, k) => ({x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, z: a.z + (b.z - a.z) * k})

/** clear(from, to): how far, 0..1, the way is free. pullbackScale: >1 pulls action shots farther back and frames the cast center. */
export function createCastCamera({clear = () => 1, pullbackScale = 1}) {
  let now = null, t = 0, rest = 0, from = null
  const scale = Number.isFinite(pullbackScale) && pullbackScale > 0 ? pullbackScale : 1
  const start = (tier, more) => { if (now && now.tier >= tier) return false; from = now ? {k: now.k} : null; now = {tier, k: from?.k ?? 0, ...more}; t = 0; return true }
  /** Out from anchor to where the picture is best, shortened before a wall. */
  const boom = (anchor, to) => { const d = Math.hypot(to.x - anchor.x, to.y - anchor.y, to.z - anchor.z) || 1, free = clear(anchor, to); return free >= 1 ? to : mix(anchor, to, Math.max(.05, free - .25 / d)) }
  return {
    get tier() { return now?.tier ?? 0 }, get busy() { return !!now },
    /** signs: how many were woven. at: where it lands. */
    cast(signs, {at}) { const tier = tierFor(signs); return tier && start(tier, {at: {...at}, side: Math.random() < .5 ? -1 : 1}) ? tier : 0 },
    /** foe: {x, y, z} its middle, tall: its height. Only for the last one, and not again at once. */
    kill(foe, tall = 2, last = true) { if (!last || rest > 0 || !start(TIER.KILL, {foe, tall, side: Math.random() < .5 ? -1 : 1})) return false; rest = KILL_REST; return true },
    /** He wants to go on: straight back into his eyes. Not in the first moment, or the blow that felled the last one would end its own picture.
     *  True: the key was for the camera, not for a fist. */
    cancel() { if (!now) return false; const {tier, k} = now; if (t <= SHOT[tier].hold && (tier === TIER.SHOULDER || t > .55)) { now.quick = true; now.top = k; t = SHOT[tier].hold } return tier > TIER.SHOULDER },
    stop() { now = null },
    /** eye, look: where he is and looks. Null: his own eyes. Else {k, pos, to, time, fov, body}: how far out, where from, what at. */
    step(real, eye, look) {
      rest = Math.max(0, rest - real)
      if (!now) return null
      const s = SHOT[now.tier], back = now.quick ? .14 : s.back; t += real
      if (t >= s.hold + back) { now = null; return null }
      const k = now.k = t < s.hold ? Math.max(from?.k ?? 0, smooth(t / s.out)) : (now.top ?? 1) * (1 - smooth((t - s.hold) / back)), flat = Math.hypot(look.x, look.z) || 1, f = {x: look.x / flat, z: look.z / flat}, r = {x: -f.z, z: f.x}
      const behind = (b, u, side) => ({x: eye.x - f.x * b + r.x * side, y: eye.y + u, z: eye.z - f.z * b + r.z * side})
      const ahead = {x: eye.x + look.x * 14, y: eye.y + look.y * 14, z: eye.z + look.z * 14}
      let pos, to = ahead, time = 1, fov = 66
      if (now.tier === TIER.SHOULDER) {
        pos = boom(eye, behind(2.5 * scale, .42 * scale, .75 * (scale > 1.05 ? .55 : 1)))
        if (scale > 1.05 && now.at) to = mix(ahead, mix(eye, now.at, .55), .65)
        time = t < .12 ? .85 : 1
        fov = scale > 1.05 ? 74 : 66
      } else if (now.tier === TIER.SKY) {
        // First back, so that he is seen casting; then up over it, looking 65 to 75 degrees down, and slowly along.
        const mid = {x: eye.x + (now.at.x - eye.x) * .72, y: Math.max(now.at.y, eye.y - 1.6), z: eye.z + (now.at.z - eye.z) * .72}, d = Math.hypot(now.at.x - eye.x, now.at.z - eye.z), high = Math.min(46, Math.max(15 * scale, d * .95 * scale)), u = smooth((t - s.out) / 1)
        const drift = (t - s.out) * 1.7 * now.side, top = boom({...mid, y: mid.y + 2}, {x: mid.x - f.x * high * .38 + r.x * drift, y: mid.y + high, z: mid.z - f.z * high * .38 + r.z * drift}), low = boom(eye, behind(4.4 * scale, 1.5 * scale, .9))
        pos = mix(low, top, u); pos.y += Math.sin(u * Math.PI) * 2; to = mix(ahead, mid, smooth(u * 1.5)); time = .3; fov = scale > 1.05 ? 68 : 62
      } else {
        // Low, three quarters round it, the thing itself large against the sky.
        const c = {x: now.foe.x, y: now.foe.y, z: now.foe.z}, from = now.from ??= Math.atan2(eye.x - c.x, eye.z - c.z), far = (1.9 + now.tall * .95) * (1 + (scale - 1) * .45)
        const spot = (w, at) => { const a = from + w.side * (.55 + at * .42); return {x: c.x + Math.sin(a) * far, y: c.y + now.tall * w.up, z: c.z + Math.cos(a) * far} }
        // Where nothing stands before it: low if that goes, higher if not, and stays with that choice.
        now.way ??= [-.22, .35, 1.3].flatMap(up => [now.side, -now.side].map(side => ({up, side}))).map(w => ({...w, free: Math.min(clear(c, spot(w, 0)), clear(c, spot(w, .8)), clear(c, spot(w, 1.6))) - Math.max(0, w.up) * .12})).reduce((a, b) => b.free > a.free + .01 ? b : a)
        pos = boom(c, spot(now.way, t)); to = {...c, y: c.y + now.tall * .12}; time = .18; fov = 54
      }
      return {tier: now.tier, k, pos, to, fov, time: 1 + (time - 1) * (now.tier === TIER.SHOULDER ? 1 : k), body: k > .12}
    },
  }
}
