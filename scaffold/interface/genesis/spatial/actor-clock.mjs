// Focus 21 H1c: the actor-only stepped clock. Only the animated guide is
// quantized to a low cadence; the camera and the interface are never read from
// this clock and may redraw at any time. Pure arithmetic over caller-supplied
// times: no timers, no globals. The stage owns the single wake-up timer and asks
// this clock how long to sleep. After the pose window `delay` is null, so
// nothing is scheduled and the room sleeps.
export const CADENCE = Object.freeze({'3D': 12, other: 10, walk: 24})   // exposures per second
export const POSE_MS = Object.freeze({'3D': 750, other: 500})
export const LIFE_MS = 20_000   // how long he keeps breathing after the last visit, touch or gesture
export const WAKE_MS = 600      // ramp-up time when waking from sleep or mid-fade (B4)
export const SLEEP_MS = 1500    // fade-out time before settling to rest
const MIN_DELAY = 4

/**
 * Pure breath-envelope step (0..1): ramps smoothly UP over WAKE_MS on wake (including
 * mid-fade re-wakes) and ramps smoothly DOWN over SLEEP_MS before settling at exact 0.
 */
export function stepBreathe({level = 0, now = 0, born = 0, awake = 0, dtMs = 0} = {}) {
  if (now >= awake || awake <= born) return 0
  const up = Math.min(1, Math.max(0, (now - born) / WAKE_MS))
  const down = Math.min(1, Math.max(0, (awake - now) / SLEEP_MS))
  const target = Math.min(up, down)
  const cur = Math.min(1, Math.max(0, Number.isFinite(level) ? level : 0))
  if (target <= cur) return target
  const maxRise = Math.max(0, Math.min(100, dtMs)) / WAKE_MS
  return Math.min(target, cur + maxRise)
}

export const cadenceFor = style => (style === '3D' ? CADENCE['3D'] : CADENCE.other)

export function createActorClock() {
  let epoch = 0, until = 0
  const beat = (now, cadence) => Math.floor(Math.max(0, now - epoch) * cadence / 1000)
  return {
    begin(now, ms) { epoch = now; until = now + ms },
    stop() { epoch = until = 0 },
    active: now => now < until,
    beat,
    /** 3D pose time in seconds, held to the 12 Hz exposure grid and capped at 9 exposures. */
    seconds: now => Math.floor(Math.min(Math.max(0, now - epoch), 750) * CADENCE['3D'] / 1000) / 12,
    /** Ms to the next exposure, or null when the pose window is over. */
    delay(now, cadence) {
      if (now >= until) return null
      return Math.max(MIN_DELAY, epoch + (beat(now, cadence) + 1) * 1000 / cadence - now)
    },
    get epoch() { return epoch },
  }
}

/**
 * An idle pose must leave time to handle keys and local replies. If only
 * breathing is scheduled and three consecutive exposures miss the 12 Hz
 * cadence by more than a quarter, start the normal fade from the current
 * amplitude. Camera movement, entrances and requested actions never count.
 * A focused command field takes priority straight away. The next interaction
 * gets a fresh budget.
 */
export function createBreathBudget() {
  const lateAfter = 1.25 * 1000 / CADENCE['3D']
  let last = null, misses = 0
  function reset() { last = null; misses = 0 }
  function deadline(now, awake, level, ambient, typing = false) {
    if (!ambient || now >= awake) {
      reset()
      return awake
    }
    misses = last !== null && now - last > lateAfter ? misses + 1 : 0
    last = now
    return !typing && misses < 3 ? awake : Math.min(awake, now + level * SLEEP_MS)
  }
  return {reset, deadline}
}
