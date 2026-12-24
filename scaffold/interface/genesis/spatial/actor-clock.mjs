// Focus 21 H1c: the actor-only stepped clock. Only the animated guide is
// quantized to a low cadence; the camera and the interface are never read from
// this clock and may redraw at any time. Pure arithmetic over caller-supplied
// times: no timers, no globals. The stage owns the single wake-up timer and asks
// this clock how long to sleep. After the pose window `delay` is null, so
// nothing is scheduled and the room sleeps.
export const CADENCE = Object.freeze({'3D': 12, other: 10, walk: 24})   // exposures per second
export const POSE_MS = Object.freeze({'3D': 750, other: 500})
export const LIFE_MS = 20_000   // how long he keeps breathing after the last visit, touch or gesture
const MIN_DELAY = 4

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
