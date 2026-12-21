// Focus 21 H4, input side only: one typed InputSignal stream. Touch, pointer, keys,
// voice transcripts and camera landmarks become either a local presentation event
// for scene.mjs `step` or a Proposal record shaped like the Harmonia §5.3 Proposal
// (membrane.validate_proposal). Nothing here calls a route, starts a tool, opens a
// sensor or grants anything: a Proposal is data a later membrane bridge may submit.
// Sensor confidence never grants execution. No I/O.
import {EVENTS, closed, unit} from './scene.mjs'
import {resolveAlias} from './world.mjs'

const freeze = Object.freeze
export const SOURCES = freeze(['touch', 'pointer', 'key', 'voice', 'hand', 'pose'])
// Sensor sources carry a 0-1 confidence; trusted sources carry none and can confirm.
export const SENSORS = freeze(['voice', 'hand', 'pose'])
const TRUSTED = ['touch', 'pointer', 'key']

// Calibration knobs. Every value is a first guess from synthetic fixtures and the
// Focus 17 port; tune them on the real camera and screen before trusting them.
export const TUNING = freeze({
  propose: 0.95,      // a sensor signal below this records no Proposal at all
  view: 0.5,          // sensor confidence for view-only zoom, home, jump and wake
  stop: 0,            // Stop is always safe, so any confidence may stop
  staleMs: 500, futureMs: 50, proposalTtlMs: 10_000, maxPending: 8, wakeMs: 1000,
  pinchOn: 0.30, pinchOff: 0.45, // thumb-index tip distance / palm span (wrist to middle MCP)
  dragMin: 0.06,      // normalized travel that turns a pinch into a pinch-drag
  palmSpread: 0.40, palmHoldMs: 120,
  zoomRatio: 1.35,    // change in two-hand pinch distance that is one zoom step
  // One Euro (Casiez, Roussel and Vogel 2012): Hz, 1/(units/s), Hz. Same defaults
  // as harmonia_channels.gestures_and_audit.OneEuroFilter.
  euro: freeze({minCutoff: 1.5, beta: 2.0, dCutoff: 1.0}),
})

// ---- One Euro filter, as a pure step over plain state {x, dx, t} (t in ms) ---------
const alpha = (cutoff, dt) => 1 / (1 + 1 / (2 * Math.PI * cutoff * dt))
export function euro(prev, x, t, {minCutoff, beta, dCutoff} = TUNING.euro) {
  if (!prev) return {x, dx: 0, t}
  const dt = (t - prev.t) / 1000
  if (!(dt > 0)) return prev // duplicate or out-of-order timestamp: hold the last output
  const ad = alpha(dCutoff, dt)
  const dx = ad * (x - prev.x) / dt + (1 - ad) * prev.dx
  const a = alpha(minCutoff + beta * Math.abs(dx), dt)
  return {x: a * x + (1 - a) * prev.x, dx, t}
}

// ---- Closed signal schema ------------------------------------------------------------
const num = (v, lim) => Number.isFinite(v) && Math.abs(v) <= lim
const xy = v => closed(v, ['x', 'y']) && unit(v.x) && unit(v.y)
const empty = v => closed(v, [])
const proposalId = /^input:[a-z]+:\d{1,15}$/
const idOf = v => closed(v, ['id']) && typeof v.id === 'string' && proposalId.test(v.id)
const point = p => Array.isArray(p) && p.length >= 2 && p.length <= 4 && p.every(n => num(n, 10))
const BOARD_PHASES = freeze(['down', 'move', 'up', 'cancel'])
// key -> [output, name]. Escape and F2 stay with Genesis; arrows stay with the stage.
export const KEYS = freeze({
  '+': ['event', 'zoom_in'], '=': ['event', 'zoom_in'], '-': ['event', 'zoom_out'], Home: ['event', 'home'],
  Pause: ['event', 'stop'], BrowserStop: ['event', 'stop'], MediaStop: ['event', 'stop'],
  Enter: ['proposal', 'activate'],
})
const pointerKinds = {tap: xy, pick: xy, place: xy, whisper: empty, confirm: idOf, resume: empty}
const KINDS = {
  touch: {...pointerKinds, board: v => closed(v, ['phase', 'x', 'y']) && BOARD_PHASES.includes(v.phase) && num(v.x, 2) && num(v.y, 2)},
  pointer: {...pointerKinds, wheel: v => closed(v, ['dy']) && num(v.dy, 10_000) && v.dy !== 0},
  key: {press: v => closed(v, ['key']) && typeof v.key === 'string' && Object.hasOwn(KEYS, v.key), confirm: idOf},
  voice: {command: v => closed(v, ['text']) && typeof v.text === 'string' && v.text.length > 0 && v.text.length <= 120},
  hand: {frame: v => closed(v, ['hands'], ['aspect']) && Array.isArray(v.hands) && v.hands.length <= 2 &&
    v.hands.every(h => Array.isArray(h) && h.length === 21 && h.every(point)) &&
    (!Object.hasOwn(v, 'aspect') || (num(v.aspect, 10) && v.aspect >= 0.1))},
  pose: {frame: v => closed(v, ['points']) && Array.isArray(v.points) && v.points.length === 33 && v.points.every(point)},
}

/** Structural check only. Any unknown key, source, kind or out-of-range value is refused. */
export function parseSignal(s) {
  const sensor = SENSORS.includes(s?.source)
  if (!closed(s, ['source', 'kind', 'seq', 't', 'value'], sensor ? ['confidence'] : []) ||
    !SOURCES.includes(s.source) || typeof s.kind !== 'string' || !Object.hasOwn(KINDS[s.source], s.kind) ||
    !Number.isSafeInteger(s.seq) || s.seq < 0 || !num(s.t, 1e13) || s.t < 0 ||
    (sensor && !unit(s.confidence)) || !KINDS[s.source][s.kind](s.value)) return null
  return s
}

// ---- Gesture table (WCAG 2.5.7: every drag has a single-pointer, non-drag equivalent) --
const at = {x: 0.5, y: 0.5}
export const GESTURES = freeze([
  ['pinch', 'proposal', 'activate', false, [[['touch', 'tap', at]], [['pointer', 'tap', at]], [['key', 'press', {key: 'Enter'}]]]],
  ['pinch_drag', 'proposal', 'move', true, [[['touch', 'pick', at], ['touch', 'place', {x: 0.7, y: 0.5}]],
    [['pointer', 'pick', at], ['pointer', 'place', {x: 0.7, y: 0.5}]]]],
  ['open_palm', 'event', 'stop', false, [[['key', 'press', {key: 'Pause'}]], [['voice', 'command', {text: 'stop'}, 0.6]]]],
  ['two_hand_spread', 'event', 'zoom_in', false, [[['key', 'press', {key: '+'}]], [['pointer', 'wheel', {dy: -1}]]]],
  ['two_hand_close', 'event', 'zoom_out', false, [[['key', 'press', {key: '-'}]], [['pointer', 'wheel', {dy: 1}]]]],
].map(([gesture, type, output, drag, equivalents]) => freeze({gesture, type, output, drag, equivalents})))
// Signals that are, or come from, continuous movement rather than one tap or key.
export const isDragSignal = (source, kind) => (source === 'touch' && kind === 'board') || ['hand', 'pose'].includes(source)

// ---- Reducer ---------------------------------------------------------------------------
const noHand = freeze({count: 0, filters: [], pinched: [], drag: null, palm: null, zoom: null})
export const INPUT_REST = freeze({seq: -1, stopped: false, pending: freeze([]), pick: null,
  hand: noHand, wake: -Infinity})

const STOP_WORDS = ['stop', 'cancel', 'pause'] // the Charter §3.3 closed grammar main.mjs uses
const VOICE_VIEW = {'zoom in': 'zoom_in', 'zoom out': 'zoom_out', home: 'home', 'room home': 'home'}
const WHY = {
  activate: 'Select the item under the pointer or hand.',
  move: 'Move the selected item to the new position.',
  whisper_mode: 'Start whisper listening for a spoken command.',
  delegate: 'Hand the spoken command to HIVE as a task.',
}
const round = n => Math.round(n * 1e4) / 1e4
const normalize = text => text.trim().toLowerCase().replace(/\s+/g, ' ').replace(/[.!?,]+$/, '')

function shape(p, aspect) {
  const d = (a, b) => Math.hypot((p[a][0] - p[b][0]) * aspect, p[a][1] - p[b][1])
  const span = d(0, 9)
  if (span < 0.025) return null
  const extended = [8, 12, 16, 20].every(i => d(i, 0) > d(i - 2, 0) * 1.25)
  const spread = (d(8, 12) + d(12, 16) + d(16, 20)) / 3 / span
  const pinch = d(4, 8) / span
  return {pinch, open: extended && d(4, 5) / span > 0.55, spread,
    tip: [(p[4][0] + p[8][0]) / 2, (p[4][1] + p[8][1]) / 2]}
}

/**
 * One pure step: reduce(state, signal, now, {world, tuning}) -> {state, out}.
 * out.type is event | proposal | confirm | drop | none. A dropped or malformed
 * signal leaves state unchanged except that a well-formed seq is consumed.
 */
export function reduce(state, signal, now, {world = null, tuning = {}} = {}) {
  const T = {...TUNING, ...tuning}
  const s = parseSignal(signal)
  const drop = (reason, next = state, extra = {}) => ({state: next, out: freeze({type: 'drop', reason, ...extra})})
  if (!s || !Number.isFinite(now)) return drop('invalid')
  if (s.seq === state.seq) return drop('duplicate')
  if (s.seq < state.seq) return drop('out_of_order')
  let next = {...state, seq: s.seq, pending: state.pending.filter(p => p.expires > now)}
  if (s.t > now + T.futureMs) return drop('future', freeze(next))
  if (now - s.t > T.staleMs) return drop('stale', freeze(next))
  const conf = SENSORS.includes(s.source) ? s.confidence : 1
  const base = {source: s.source, seq: s.seq, latency_ms: now - s.t}
  const done = out => ({state: freeze(next), out: freeze({...base, ...out})})
  const none = () => done({type: 'none'})
  const event = (name, arg, extra = {}) => {
    if (!EVENTS.includes(name)) return drop('invalid', freeze(next))
    if (name === 'stop') {
      if (conf < T.stop) return drop('low_confidence', freeze(next), extra)
      const cancelled = next.pending.length
      next = {...next, stopped: true, pending: freeze([]), pick: null,
        hand: {...next.hand, drag: null, zoom: null}}
      return done({type: 'event', event: 'stop', cancelled, ...extra})
    }
    if (conf < T.view) return drop('low_confidence', freeze(next), extra)
    return done({type: 'event', event: name, ...(arg === undefined ? {} : {arg}), ...extra})
  }
  const propose = (action, args, extra = {}) => {
    const sensor = SENSORS.includes(s.source)
    if (next.stopped) return drop('stopped', freeze(next), extra)
    if (sensor && conf < T.propose) return drop('low_confidence', freeze(next), extra)
    const id = `input:${s.source}:${s.seq}`
    const proposal = freeze({id, source: 'tool:genesis.input', kind: 'ask_approval', interruption_class: 'timely',
      risk_tier: sensor ? 2 : 1, data_class: 'P0',
      payload: {action, args, input: {source: s.source, kind: s.kind, seq: s.seq}},
      provenance: {rule_id: 'genesis.input.' + action, why_plain: WHY[action],
        signals: [{source: s.source, seq: s.seq, ...(sensor ? {confidence: conf} : {})}]},
      overrides: [], ...(sensor ? {signal_score: conf} : {})})
    // A sensor proposal waits for a trusted confirmation; the trusted act is its own.
    if (sensor) next = {...next, pending: freeze([...next.pending, freeze({id, expires: now + T.proposalTtlMs})].slice(-T.maxPending))}
    return done({type: 'proposal', proposal, needs_confirm: sensor, ...extra})
  }
  const confirm = id => {
    if (!next.pending.some(p => p.id === id)) return drop(state.pending.some(p => p.id === id) ? 'expired' : 'unknown_proposal', freeze(next))
    next = {...next, pending: freeze(next.pending.filter(p => p.id !== id))}
    return done({type: 'confirm', id})
  }
  const wake = () => {
    if (now - next.wake < T.wakeMs || conf < T.view) return none()
    next = {...next, wake: now}
    return done({type: 'event', event: 'input'})
  }
  const v = s.value

  if (TRUSTED.includes(s.source)) {
    if (s.kind === 'confirm') return confirm(v.id)
    if (s.kind === 'resume') { next = {...next, stopped: false}; return done({type: 'event', event: 'resume_view'}) }
    if (s.kind === 'press') { const [type, name] = KEYS[v.key]; return type === 'event' ? event(name) : propose(name, {focus: true}) }
    if (s.kind === 'wheel') return event(v.dy < 0 ? 'zoom_in' : 'zoom_out')
    if (s.kind === 'board') { if (v.phase !== 'down') return none(); next = {...next, wake: now}; return done({type: 'event', event: 'input'}) }
    if (s.kind === 'tap') return propose('activate', {x: v.x, y: v.y})
    if (s.kind === 'whisper') return propose('whisper_mode', {})
    if (s.kind === 'pick') { next = {...next, pick: {x: v.x, y: v.y}}; return none() }
    // place
    if (!next.pick) return drop('no_pick', freeze(next))
    const from = [next.pick.x, next.pick.y]
    next = {...next, pick: null}
    return propose('move', {from, to: [v.x, v.y]})
  }

  if (s.source === 'voice') {
    const text = normalize(v.text)
    if (STOP_WORDS.includes(text)) return event('stop')
    if (Object.hasOwn(VOICE_VIEW, text)) return event(VOICE_VIEW[text])
    if (text === 'confirm') {
      // An explicit spoken confirmation is trusted only at the proposal bar.
      if (conf < T.propose) return drop('low_confidence', freeze(next))
      const newest = next.pending.at(-1)
      return newest ? confirm(newest.id) : drop('unknown_proposal', freeze(next))
    }
    const target = resolveAlias(world, text.replaceAll(' ', '_'))
    if (target) return event('jump', freeze({...target}))
    return propose('delegate', {text})
  }

  if (s.source === 'pose') {
    // Landmarks only; face points 0-10 are never read. Presence wakes the view.
    const torso = [11, 12, 23, 24].every(i => (v.points[i][3] ?? 1) >= 0.5)
    return torso ? wake() : none()
  }

  // hand
  const aspect = v.aspect ?? 1
  const prev = next.hand
  const reset = v.hands.length !== prev.count
  const filters = v.hands.map((h, i) => h.map((p, j) => {
    const old = reset ? null : prev.filters[i][j]
    return [euro(old?.[0], p[0], s.t, T.euro), euro(old?.[1], p[1], s.t, T.euro)]
  }))
  const shapes = filters.map(h => shape(h.map(([x, y]) => [x.x, y.x]), aspect))
  const pinched = shapes.map((sh, i) => !!sh && (!reset && prev.pinched[i] ? sh.pinch <= T.pinchOff : sh.pinch < T.pinchOn))
  let hand = {count: v.hands.length, filters, pinched, drag: reset ? null : prev.drag, palm: prev.palm, zoom: reset ? null : prev.zoom}
  next = {...next, hand}
  const gap = (a, b) => Math.hypot((a[0] - b[0]) * aspect, a[1] - b[1])

  // 1. Open palm = Stop. It preempts a pinch released in the same frame.
  const palm = shapes.some((sh, i) => sh?.open && sh.spread >= T.palmSpread && !pinched[i] && sh.pinch > T.pinchOff)
  hand.palm = !palm ? null : hand.palm ?? {since: s.t, fired: false}
  if (hand.palm && !hand.palm.fired && s.t - hand.palm.since >= T.palmHoldMs) {
    hand.palm = {...hand.palm, fired: true}
    return event('stop', undefined, {gesture: 'open_palm', onset_ms: now - hand.palm.since})
  }
  // 2. Two pinching hands: spread or close by one ratio step = one zoom step.
  if (shapes.length === 2 && pinched[0] && pinched[1]) {
    hand.drag = null
    const d = gap(shapes[0].tip, shapes[1].tip)
    hand.zoom ??= {base: d}
    const ratio = d / hand.zoom.base
    const step = ratio >= T.zoomRatio ? 'zoom_in' : ratio <= 1 / T.zoomRatio ? 'zoom_out' : null
    if (!step) return none()
    hand.zoom = {base: d}
    return event(step, undefined, {gesture: step === 'zoom_in' ? 'two_hand_spread' : 'two_hand_close'})
  }
  hand.zoom = null
  // 3. One pinch: release without travel = pinch, with travel = pinch-drag.
  if (hand.drag) {
    const sh = shapes[hand.drag.idx]
    if (!sh) { hand.drag = null; return none() } // hand lost mid-pinch: cancel, never fire
    if (pinched[hand.drag.idx]) { hand.drag = {...hand.drag, to: sh.tip}; return none() }
    const {from, to} = hand.drag
    hand.drag = null
    return gap(from, to) < T.dragMin
      ? propose('activate', {x: round(to[0]), y: round(to[1])}, {gesture: 'pinch'})
      : propose('move', {from: from.map(round), to: to.map(round)}, {gesture: 'pinch_drag'})
  }
  const idx = pinched.indexOf(true)
  if (idx >= 0) hand.drag = {idx, from: shapes[idx].tip, to: shapes[idx].tip}
  return v.hands.length ? wake() : none()
}

// ---- Stream: one seq counter for every source ------------------------------------------
/**
 * Proposals are collected, capped and counted; nothing is sent anywhere.
 * `world` is a getter so the alias table follows the room's current map.
 */
export function createInputStream({world = () => null, now = () => performance.now(), onOutput = () => {}, tuning} = {}) {
  let state = INPUT_REST, seq = 0
  const proposals = [] // ponytail: last 32 only; the membrane bridge (H4 kiosk) owns durable records
  function feed(signal) {
    const r = reduce(state, signal, now(), {world: world(), tuning})
    state = r.state
    if (r.out.type === 'proposal') proposals.splice(0, Math.max(0, proposals.push(r.out.proposal) - 32))
    onOutput(r.out)
    return r.out
  }
  return {
    feed,
    push: (source, kind, value, confidence) =>
      feed({source, kind, seq: seq++, t: now(), value, ...(confidence === undefined ? {} : {confidence})}),
    get state() { return state },
    get proposals() { return proposals.length },
    get pending() { return state.pending.length },
  }
}

/**
 * Touch-physics board adapter: every Contact input is also an InputSignal on the
 * stream. The board receives exactly the same inputs and returns the same value.
 */
export function tapBoard(contact, stream) {
  const step = contact.step
  const coord = n => (Number.isFinite(n) ? Math.max(-2, Math.min(2, n)) : 0)
  contact.step = function (delta, inputs, ...rest) {
    if (Array.isArray(inputs)) for (const e of inputs) {
      if (e && typeof e === 'object' && BOARD_PHASES.includes(e.type)) {
        try { stream.push('touch', 'board', {phase: e.type, x: coord(e.x), y: coord(e.y)}) } catch {}
      }
    }
    return step.call(this, delta, inputs, ...rest)
  }
  return contact
}
