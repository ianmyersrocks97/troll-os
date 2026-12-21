// Focus 21 H3: the wait states of the workspace view, as data. Pure: no DOM, no I/O.
// The view only OBSERVES a surface that something else (the harness) launches. It
// issues no placement, no window command and no job request: the only output of
// anything here is a view value (waitView) handed to a callback.
// Sources: S:88 (two triggers), S:338 (corridor after 800 ms), S:339 (chip at 4 s,
// abort at 10 s). S = "HIVE 3D / AR Interface - Condensed Architecture & Spatial Spec".
import {LAUNCH_ROLES} from '../role-registry.mjs'

const freeze = Object.freeze

// Calibration knobs. S gives these three numbers; "exceeds 800 ms" is strict, the
// two later thresholds are "at t = 4.0 s" and "at t = 10.0 s", so they are inclusive.
export const WAIT = freeze({coldMs: 800, chipMs: 4000, abortMs: 10000})
export const TRIGGERS = freeze(['utterance', 'launch'])
export const PHASES = freeze(['idle', 'launching', 'feedback', 'corridor', 'chip', 'ready', 'aborted'])

/**
 * A wait session. `launch` = a cold start of a surface: nothing is shown for the first
 * 800 ms, then the corridor, then a chip at 4 s, then an abort at 10 s. `utterance`
 * = an utterance just ended: feedback is immediate and lasts until the first token or
 * surface arrives (S:88). S gives that trigger no timeout; see the handback.
 * The clock is injected, so every threshold is testable without waiting.
 */
export function createWait(clock) {
  let s = null
  const demote = x => { x.info = freeze({...x.info, verified: false}) }
  const must = trigger => { if (!TRIGGERS.includes(trigger)) throw new Error('unknown wait trigger') }
  return {
    begin(trigger, info = {}) { must(trigger); s = {trigger, start: clock(), end: null, how: null, info: freeze({...info})} },
    // The first token / committed surface. A surface at or after the abort time is late: it is recorded, never shown.
    // `trusted` = the channel that reported it was verified; an unverified report can only take trust away.
    surface(trusted = true) { if (s && s.end === null) { s.end = clock(); s.how = 'surface'; if (!trusted) demote(s) } },
    fail(trusted = true) { if (s && s.end === null) { s.end = clock(); s.how = 'failed'; if (!trusted) demote(s) } },
    cancel() { s = null },
    // `now` lets a caller read the view and the next wake from ONE clock sample.
    view: (now = clock()) => waitView(s, now),
    // Milliseconds until the view next changes by itself, or null when it cannot.
    wake: (now = clock()) => wakeIn(s, now),
  }
}

/** The view value of a session at time `now`. Pure function of the session and the clock. */
export function waitView(s, now) {
  const idle = freeze({phase: 'idle', trigger: null, seen: false, corridor: false, chip: false,
    corridorShown: false, chipShown: false, late: false, reason: null, role: null, source: null, verified: false})
  if (!s) return idle
  const elapsed = Math.max(0, Math.floor((s.end ?? now) - s.start))
  const base = {trigger: s.trigger, role: s.info.role ?? null, source: s.info.source ?? null, verified: s.info.verified === true, elapsedMs: elapsed}
  const done = (phase, extra) => freeze({...idle, ...base, phase, ...extra})
  if (s.trigger === 'utterance') {
    if (s.how === 'failed') return done('aborted', {reason: 'failed'})
    if (s.how === 'surface') return done('ready', {seen: true, corridorShown: true})
    return done('feedback', {corridor: true})
  }
  const timedOut = elapsed >= WAIT.abortMs
  if (s.how === 'failed') return done('aborted', {reason: 'failed', corridorShown: elapsed > WAIT.coldMs, chipShown: elapsed >= WAIT.chipMs})
  if (timedOut) return done('aborted', {reason: 'timeout', late: s.how === 'surface', corridorShown: true, chipShown: true})
  const corridor = elapsed > WAIT.coldMs, chip = elapsed >= WAIT.chipMs
  if (s.how === 'surface') return done('ready', {seen: true, corridorShown: corridor, chipShown: chip})
  return done(chip ? 'chip' : corridor ? 'corridor' : 'launching', {corridor, chip, corridorShown: corridor, chipShown: chip})
}

// The next threshold is found with the SAME whole-millisecond elapsed that waitView uses, so a timer
// that fires a fraction early (or a clock read that lands just past a threshold) can never make the
// next wake skip a phase. The delay is rounded up, so it never fires early twice in a row.
function wakeIn(s, now) {
  if (!s || s.end !== null || s.trigger !== 'launch') return null
  const raw = Math.max(0, now - s.start), whole = Math.floor(raw)
  const next = whole <= WAIT.coldMs ? WAIT.coldMs + 1 : whole < WAIT.chipMs ? WAIT.chipMs : whole < WAIT.abortMs ? WAIT.abortMs : null
  return next === null ? null : Math.max(1, Math.ceil(next - raw))
}

export const OBSERVATIONS = freeze(['utterance_end', 'launch', 'surface', 'surface_failed', 'stop_watching'])

/**
 * Drives a wait with at most ONE pending timer, set for the next threshold and never
 * for a frame. The timer is cleared when the wait ends, on `stop()` (teardown) and
 * while the page is hidden; hiding changes no state because the view is computed from
 * the clock. `onView` is the only output.
 */
export function createWaitDriver({clock, setTimer, clearTimer, onView}) {
  const wait = createWait(clock)
  let timer = null, hidden = false, dead = false, last = ''
  // One clock sample per step: the view that is emitted and the timer that is set come from the same
  // instant, so a threshold crossed between the two can never be left without an emit.
  const emit = now => {
    const v = wait.view(now), key = JSON.stringify(v)
    if (key !== last) { last = key; onView(v) }
  }
  const arm = now => {
    if (timer !== null) { clearTimer(timer); timer = null }
    const ms = dead || hidden ? null : wait.wake(now)
    if (ms !== null) timer = setTimer(() => { timer = null; step() }, ms)
  }
  const step = () => { const now = clock(); emit(now); arm(now) }
  return {
    // `verified` is the CALLER's capability, never a field of the event: only a channel the room trusts
    // passes true. An event's own `source` / `verified` fields are display data and prove nothing.
    observe(event, verified = false) {
      if (dead || !event || !OBSERVATIONS.includes(event.type)) return false
      const ok = verified === true, info = {...event, verified: ok}
      if (event.type === 'utterance_end') wait.begin('utterance', info)
      else if (event.type === 'launch') wait.begin('launch', info)
      else if (event.type === 'surface') wait.surface(ok)
      else if (event.type === 'surface_failed') wait.fail(ok)
      else wait.cancel()
      step()
      return true
    },
    hide(value) { hidden = !!value; if (hidden) arm(clock()); else step() },
    get pending() { return timer !== null },
    view: wait.view,
    stop() { dead = true; wait.cancel(); arm(clock()) },
  }
}

// ---- Truth and words -----------------------------------------------------------------
/**
 * Live only when a VERIFIED channel reported it (view.verified, set by the driver from the
 * caller's capability, never from an event field such as source:'harness'), the room is
 * connected AND the surface has actually been seen. Anything else is a Fixture, and a
 * surface that has not been seen is never Live.
 */
export function waitTruth(view, {connected}) {
  if (view.phase === 'idle') return freeze({truth: 'unavailable', note: 'Nothing is being awaited'})
  if (view.verified !== true || !connected) return freeze({truth: 'fixture', note: 'Simulated wait · no real surface'})
  if (view.phase === 'ready' && view.seen) return freeze({truth: 'live', note: 'Surface seen'})
  return freeze({truth: 'unavailable', note: view.phase === 'aborted' ? 'Surface not seen' : 'Surface not seen yet'})
}

export const waitWords = (view, who) => {
  const name = who?.name ?? 'The guide'
  switch (view.phase) {
    case 'feedback': return name + ' is thinking. Waiting for the first answer.'
    case 'corridor': return name + ' is opening the workspace. Waiting more than ' + (WAIT.coldMs / 1000) + ' s.'
    case 'chip': return 'Still waiting for the workspace (over ' + (WAIT.chipMs / 1000) + ' s). You can stop watching; nothing is cancelled.'
    case 'ready': return 'The workspace appeared.'
    case 'aborted': return view.reason === 'failed' ? 'The workspace did not open. Stopped watching.'
      : 'The workspace did not appear within ' + (WAIT.abortMs / 1000) + ' s. Stopped watching.'
    default: return ''
  }
}

// ---- Role display identity -------------------------------------------------------------
// The interface RoleId (U:238, replay.mts) is a closed six-literal union; the registry is
// extensible. This is a SEPARATE display identity: it names a role for the eye and is
// never accepted as a RoleId. scene.mjs parseScene still rejects every non-launch role.
const clean = (value, max) => String(value).replace(/[^\p{L}\p{N} .,'·&-]/gu, '').trim().slice(0, max)
export function roleIdentity(id, registry = null) {
  if (typeof id === 'string') {
    const launch = LAUNCH_ROLES.find(r => r.id === id)
    if (launch) return freeze({kind: 'launch', id, name: launch.display_name, label: launch.display_name + ' · ' + launch.title, projectable: true})
    const known = registry?.get?.(id)
    const name = known && clean(known.display_name, 40)
    if (name) return freeze({kind: 'registered', id, name, label: name + ' · not a launch role', projectable: false})
  }
  // Never echo the raw value: it may be hostile or very long.
  return freeze({kind: 'unknown', id: null, name: 'Unknown role', label: 'Unknown role', projectable: false})
}

