// From a street fight to a siege. Who may be alive, when it gets bigger, and what gives way when the picture gets slow. Numbers only.
export const CAPS = Object.freeze({small: 10, big: 5, titan: 3, kaiju: 1})
const ORDER = ['small', 'big', 'titan', 'kaiju', 'done']
export const FLOOR = Object.freeze({desktop: 55, lean: 45})

/** Frames per second over the last second, and whether that is enough. */
export function createFrameBudget({floor = FLOOR.desktop, rest = 6} = {}) {
  const frames = []
  let sum = 0, low = 0, wait = 0
  return {
    floor,
    get fps() { return sum > 0 ? frames.length / sum : 60 },
    get below() { return sum >= .9 && frames.length / sum < floor },
    /** One frame. True at the moment the enemies have to become fewer. */
    push(seconds) {
      if (!(seconds > 0) || !Number.isFinite(seconds)) return false
      frames.push(seconds); sum += seconds
      while (frames.length > 1 && sum - frames[0] >= 1) sum -= frames.shift()
      wait = Math.max(0, wait - seconds)
      low = this.below ? low + seconds : 0
      if (low < .5 || wait > 0) return false
      wait = rest; low = 0
      return true
    },
    reset() { frames.length = 0; sum = low = wait = 0 },
  }
}

export function createLadder({rest = 14} = {}) {
  const alive = {small: 0, big: 0, titan: 0, kaiju: 0}, cleared = {...alive}
  let stage = 'small', heat = 0, round = 1, pause = 0
  function go(next) { stage = next; if (next === 'done') pause = rest }
  function look() {
    const k = ORDER.indexOf(stage)
    if (stage !== 'done' && (cleared[stage] >= CAPS[stage] || k < 3 && heat >= k + 1)) go(ORDER[k + 1])
  }
  return {
    alive, cleared,
    get stage() { return stage }, get heat() { return heat }, get round() { return round },
    get tier() { return stage === 'small' || stage === 'big' ? 1 : stage === 'titan' ? 2 : 3 },
    get flight() { return ORDER.indexOf(stage) >= 2 || heat >= 2 },
    warm(amount) { if (Number.isFinite(amount) && stage !== 'done') { heat = Math.min(3, Math.max(0, heat + amount)); look() } },
    /** How many of the present kind should arrive now. A slow picture stops the small ones. */
    want(slow = false) {
      if (stage === 'done' || slow && stage === 'small') return 0
      const room = (stage === 'big' ? Math.min(CAPS.big, 1 + cleared.big) : CAPS[stage]) - alive[stage]
      return Math.max(0, Math.min(CAPS[stage] - cleared[stage] - alive[stage], room))
    },
    arrived(kind) { alive[kind]++ },
    /** Gone without a fight: fled or left behind. */
    left(kind) { alive[kind] = Math.max(0, alive[kind] - 1) },
    beaten(kind) { alive[kind] = Math.max(0, alive[kind] - 1); cleared[kind]++; look() },
    /** Fewer and larger: {kind, take, give, make} or null. Fewer bodies than before and never over a cap. */
    merge() {
      const k = ORDER.indexOf(stage), n = alive[stage]
      if (k > 2 || n < 2) return null
      const kind = stage, give = ORDER[k + 1], make = Math.min(CAPS[give], k === 0 ? Math.ceil(n / 3) : 1)
      cleared[kind] += n; alive[kind] = 0
      go(give)
      return {kind, take: n, give, make}
    },
    /** True when a new round begins after the siege. */
    tick(dt) {
      if (stage !== 'done') { heat = Math.max(0, heat - dt * .004); return false }
      heat = Math.max(0, heat - dt * .25); pause -= dt
      if (pause > 0) return false
      round++; heat = 0; stage = 'small'
      for (const k in cleared) cleared[k] = 0
      return true
    },
  }
}
