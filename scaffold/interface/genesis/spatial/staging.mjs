// Who stands where, doing what, at a given moment of a performance. Pure arithmetic over
// elapsed milliseconds: no timers, no globals, no Three. space.mjs poses the guides from it.
// Everything here is show. It knows of no job, starts none and reports on none.
export const HOME = Object.freeze({x: -2.32, z: 1.07, yaw: .11})   // the guide's place; yaw 0 looks at the camera
export const STRIDE = 2.3          // room units per pair of steps
export const HIT_MS = 950          // how long one effect of the item lasts
const PACE = 1.6                   // room units a second
const UP = 350, DOWN = 450         // ms to reach that pace and to stop from it
const SPIN = 260                   // ms per radian of turning on the spot
const SHADOW = 650                 // ms to step out of, or back into, the dark between the pillars
const BLEND = 260                  // ms between standing and acting
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v))
const ease = t => { t = clamp(t); return t * t * (3 - 2 * t) }
const nearest = (a, b) => a + Math.atan2(Math.sin(b - a), Math.cos(b - a))   // b, by the short way round from a

// Alone, a guide comes in by the middle arch at the back. When another is leaving by the arch on the left, he
// comes by the one behind the tree instead. All ways keep a step from the lamp hung at (-3.37, .12), at head height.
const IN = [[-2.82, -3.83], [-2.62, -1.7]], BESIDE = [[-1.05, -3.7], [-1.5, -1.5]], OUT = [[-2.75, -.55], [-3.7, -1.55], [-5.2, -2.6]]

/** A smooth line through floor points, measured once so it can be walked at an even pace. */
export function route(points) {
  const at = i => points[clamp(i, 0, points.length - 1)], line = []
  for (let i = 0; i < points.length - 1; i++) for (let j = 0; j < 16; j++) line.push([0, 1].map(k => {
    const t = j / 16, [a, b, c, d] = [at(i - 1), at(i), at(i + 1), at(i + 2)].map(p => p[k])
    return b + t / 2 * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)))
  }))
  line.push(points.at(-1))
  const far = [0]
  for (let i = 1; i < line.length; i++) far.push(far[i - 1] + Math.hypot(line[i][0] - line[i - 1][0], line[i][1] - line[i - 1][1]))
  return {length: far.at(-1), at(d) {
    d = clamp(d, 0, far.at(-1))
    const i = clamp(far.findIndex(f => f >= d), 1, line.length - 1), [a, b] = [line[i - 1], line[i]]
    const t = clamp((d - far[i - 1]) / (far[i] - far[i - 1] || 1))
    return {x: a[0] + t * (b[0] - a[0]), z: a[1] + t * (b[1] - a[1])}
  }}
}

/** One walk from standing to standing: at(ms) gives place, heading, and how much of a stride he is in. */
export function walk(points, from, to, {out = false, into = false} = {}) {
  const way = route(points), top = PACE / 1000
  const up = into ? 0 : UP, down = out ? 0 : DOWN          // he is already walking when he comes into view
  const cruise = Math.max(0, way.length / top - (up + down) / 2)
  const ahead = d => { const a = way.at(d - .12), b = way.at(d + .12); return Math.atan2(b.x - a.x, b.z - a.z) }
  const first = into ? ahead(0) : nearest(from, ahead(0))
  const spin = into ? 0 : Math.abs(first - from) * SPIN, wait = spin * .55   // the first step falls inside the turn
  const total = wait + up + cruise + down
  const gone = t => t <= 0 ? 0 : t < up ? top * t * t / (2 * up) : t < up + cruise ? top * (t - up / 2) :
    way.length - top * Math.max(0, up + cruise + down - t) ** 2 / (2 * (down || 1))
  return {total, at(ms) {
    const t = clamp(ms - wait, 0, total - wait), d = gone(t), turned = spin ? ease(ms / spin) : 1
    const speed = ms >= total ? 0 : (into ? 1 : clamp(t / up)) * (out ? 1 : clamp((total - ms) / down))
    let yaw = first + (nearest(first, ahead(d)) - first) * clamp(t / 200)
    yaw = from === undefined ? yaw : from + (nearest(from, yaw) - from) * turned
    if (!out) yaw += (nearest(yaw, to) - yaw) * ease((ms - total + 520) / 520)
    return {...way.at(d), yaw,
      walk: Math.max(clamp(speed * 2), turned > 0 && turned < 1 ? .75 * Math.sin(Math.PI * turned) : 0),
      strides: (d - way.length - (1 - turned) * .5) / STRIDE + 8,      // his feet are together when he arrives
      shade: into ? ease(ms / SHADOW) : out ? ease((total - ms) / SHADOW) : 1}
  }}
}

const stand = (x, z, yaw) => ({x, z, yaw, walk: 0, strides: 0, shade: 1})
const weigh = (ms, length) => ease(ms / BLEND) * ease((length - ms) / BLEND)
/** The blows of a looping task that can still be seen, as {id, age in ms}. seconds counts on past the loop's end. */
export function blows({hit, duration}, seconds, loops, rate = 1) {
  const seen = []
  for (let n = 0; n < loops; n++) hit.forEach((h, i) => {
    const age = (seconds - n * duration - h) * 1000 / rate
    if (age >= 0 && age < HIT_MS) seen.push({id: n * hit.length + i, age})
  })
  return seen
}
/** How brightly the item glows: it gathers just before a blow and fades after it. */
export function shine({hit, duration}, seconds, loops, rate = 1) {
  let best = 0
  for (let n = 0; n < loops; n++) for (const h of hit) {
    const age = (seconds - n * duration - h) * 1000 / rate
    best = Math.max(best, age < 0 ? .7 * ease(1 + age / 260) : 1 - ease(age / 700))
  }
  return best
}
function working(work, ms, loops, rate) {
  const length = work.duration * loops * 1000 / rate
  if (ms < 0 || ms >= length + HIT_MS) return null
  const seconds = ms * rate / 1000
  return {act: ms < length ? {name: 'WORK', time: seconds, weight: weigh(ms, length)} : undefined,
    blows: blows(work, seconds, loops, rate), glow: ms < length ? shine(work, seconds, loops, rate) * weigh(ms, length) : 0}
}

/** A new guide comes in while the old one, if any, turns and leaves. dress: the pedestal is his from now on. */
export function changePlan(old) {
  const enter = walk([...(old ? BESIDE : IN), [HOME.x, HOME.z]], undefined, HOME.yaw, {into: true}), delay = old ? 600 : 0
  const leave = old && walk([[old.x, old.z], ...(old.z > -.4 ? OUT : OUT.slice(1))], old.yaw, 0, {out: true})
  const total = Math.max(enter.total + delay, leave?.total ?? 0), dressing = old ? 1000 : 0
  return {total, at: ms => ({
    lead: {...enter.at(ms - delay), hidden: ms < delay},
    other: old && ms < leave.total ? leave.at(ms) : null,
    dress: ms >= dressing, spark: old && ms >= dressing - 350 ? ms - dressing + 350 : null,
    done: ms >= total})}
}

/** He does his task twice, then settles. */
export function taskPlan(work) {
  const total = work.duration * 2000 + HIT_MS
  return {total, at: ms => ({lead: {...stand(HOME.x, HOME.z, HOME.yaw), ...working(work, ms, 2, 1)}, other: null, dress: true, done: ms >= total})}
}

/**
 * One guide hands his work to another. `reach`: how far apart they stand, so that the two palms meet.
 * The giver works at the guide's place, steps out in front of the table, gives, and leaves behind the
 * receiver's back; the receiver waits clear of the entrance pier and then takes the guide's place.
 */
export function handPlan({giver: g, taker: t, reach = 2.2}) {
  const pace = work => Math.max(1, work.duration / 2.8), first = g.duration * 1000 / pace(g), last = t.duration * 1000 / pace(t)
  const D = clamp(reach, 1.7, 2.9), mid = -1.95, open = .34                       // both stay a little open to the camera
  const G = {x: mid + D / 2, z: 1.85, yaw: -Math.PI / 2 + open}, T = {x: mid - D / 2, z: 1.5, yaw: Math.PI / 2 - open}
  const step = walk([[HOME.x, HOME.z], [G.x, G.z]], HOME.yaw, G.yaw)
  const enter = walk([...IN, [-2.5, .25], [T.x, T.z]], undefined, T.yaw, {into: true})
  const meet = Math.max(first + step.total + 80, first + enter.total - 1500, enter.total), coming = meet - enter.total   // he passes once the place is free
  const leave = walk([[G.x, G.z], [-1.3, .4], BESIDE[1], BESIDE[0]], G.yaw, 0, {out: true})
  const place = walk([[T.x, T.z], [HOME.x, HOME.z]], T.yaw, HOME.yaw)
  const RATE = .8, clip = 1600 / RATE, lag = 260                                  // TAKE starts a moment later
  const off = meet + clip * .32, on = meet + lag + clip * .52, taken = meet + lag + clip * .8
  const hitAt = meet + clip * .42                                                   // palm contact arc cue (M13)
  const going = meet + clip * .9, settling = going + 900, again = settling + place.total
  const total = Math.max(going + leave.total, again + last + HIT_MS), held = {time: 0, weight: 0}
  const act = (name, ms) => ms <= 0 || ms >= clip ? undefined : {...held, name, time: ms * RATE / 1000, weight: weigh(ms, clip)}
  return {total, meet, taken, spots: {giver: G, taker: T}, at(ms) {
    const giver = ms < first ? stand(HOME.x, HOME.z, HOME.yaw) : ms < going ? step.at(ms - first) : leave.at(ms - going)
    const taker = ms < settling ? enter.at(ms - coming) : place.at(ms - settling)
    Object.assign(giver, working(g, ms, 1, pace(g)))
    if (ms > meet) giver.act = act('GIVE', ms - meet)
    Object.assign(taker, working(t, ms - again, 1, pace(t)))
    if (ms > meet && ms < again) taker.act = act('TAKE', ms - meet - lag)
    taker.hidden = ms < coming
    const near = ease((ms - first + 900) / 1500) * (1 - ease((ms - settling) / 1500))
    return {giver: ms < going + leave.total ? giver : null, taker, near, sweeping: near > 0 && near < 1, taken: ms >= taken,
      // The parcel: 0 in the giver's palm, 1 in the receiver's. It grows out of the one and into the other.
      parcel: ms > meet + 260 && ms < taken + 200 ? {way: ease((ms - off) / (on - off)), size: ease((ms - meet - 260) / 380) * ease((taken + 200 - ms) / 320), age: ms - meet} : null,
      // Palm-contact convergence arc (M13: adds forked lightning + rising crystal burst without changing duration).
      contact: ms >= hitAt && ms < hitAt + HIT_MS ? ms - hitAt : null,
      dress: ms >= settling, spark: ms >= settling - 350 ? ms - settling + 350 : null, done: ms >= total}
  }}
}

/**
 * Lightning Split choreography (M11, M12): centered on x ~ -1.95 (clear of table, pier, lamp).
 * Begins once both godA and godB packs are loaded behind the condensed Genie cloud:
 *   0..320 ms     condensed Genie cloud charges
 *   320..1220 ms  vertical lightning strike + floor shockwave + violet mist columns; godA & godB materialize
 *   1220..2650 ms both step into a palm-clasp high-five -> forked convergence lightning + rising shards
 *   2650..total   godA claims HOME & pedestal; godB walks out behind the arch
 */
export function splitPlan({reach = 2.1} = {}) {
  const D = clamp(reach, 1.7, 2.35), mid = -1.95, open = .32
  const A = {x: mid - D / 2, z: 1.52, yaw: Math.PI / 2 - open}   // godA (left, becomes selected guide)
  const B = {x: mid + D / 2, z: 1.78, yaw: -Math.PI / 2 + open}  // godB (right, departs cleanly)
  const CHARGE = 320, STRIKE = 320, MATERIALIZE = 520, HIGHFIVE = 1280
  const RATE = .85, clip = 1400 / RATE
  const contactAt = HIGHFIVE + clip * .42
  const going = HIGHFIVE + clip * .86
  const settling = going + 720
  const toHome = walk([[A.x, A.z], [HOME.x, HOME.z]], A.yaw, HOME.yaw)
  const leave = walk([[B.x, B.z], [-1.3, .4], BESIDE[1], BESIDE[0]], B.yaw, 0, {out: true})
  const total = Math.max(settling + toHome.total, going + leave.total) + 200
  const act = (name, ms) => ms <= 0 || ms >= clip ? undefined : {name, time: ms * RATE / 1000, weight: weigh(ms, clip)}
  return {
    total,
    strikeAt: STRIKE,
    contactAt,
    center: {x: mid, z: 1.65},
    spots: {godA: A, godB: B},
    at(ms) {
      const m = clamp(ms, 0, total)
      const appear = ease((m - MATERIALIZE) / 560)
      const godA = m < settling
        ? {...stand(A.x, A.z, A.yaw), shade: appear, hidden: m < MATERIALIZE, act: m >= HIGHFIVE ? act('TAKE', m - HIGHFIVE) : undefined}
        : toHome.at(m - settling)
      const godB = m < going
        ? {...stand(B.x, B.z, B.yaw), shade: appear, hidden: m < MATERIALIZE, act: m >= HIGHFIVE ? act('GIVE', m - HIGHFIVE) : undefined}
        : m < going + leave.total ? leave.at(m - going) : null
      const near = ease((m - 120) / 700) * (1 - ease((m - settling) / 1100))
      return {
        godA,
        godB,
        condense: m < MATERIALIZE + 180 ? 1 - ease((m - MATERIALIZE) / 180) : 0,
        bolt: m >= STRIKE && m < STRIKE + HIT_MS ? m - STRIKE : null,
        shockwave: m >= STRIKE + 40 && m < STRIKE + 40 + HIT_MS ? m - STRIKE - 40 : null,
        mist: m >= STRIKE + 90 && m < STRIKE + 90 + HIT_MS ? m - STRIKE - 90 : null,
        contact: m >= contactAt && m < contactAt + HIT_MS ? m - contactAt : null,
        flashStrike: m >= STRIKE && m < STRIKE + 240,
        flashContact: m >= contactAt && m < contactAt + 240,
        near,
        sweeping: near > 0 && near < 1,
        taken: m >= settling,
        dress: m >= settling,
        spark: m >= settling - 320 && m < settling + 580 ? m - settling + 320 : null,
        done: m >= total,
      }
    },
  }
}
