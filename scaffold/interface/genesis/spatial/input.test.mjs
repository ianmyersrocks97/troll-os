// Focus 21 H4 input side: the InputSignal stream, landmark gestures, the 0.95 rule,
// Stop preemption, WCAG 2.5.7 equivalents, the board adapter and the camera loader.
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {spawnSync} from 'node:child_process'
import {existsSync, readFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {Contact} from '../touch-motion.mjs'
import {EVENTS, REST, step} from './scene.mjs'
import {offlineWorld, SPATIAL_ALIASES} from './world.mjs'
import {
  GESTURES, INPUT_REST, KEYS, SENSORS, SOURCES, TUNING, createInputStream, euro, isDragSignal, parseSignal, reduce, tapBoard,
} from './input.mjs'
import {CAMERA_SENSORS, NOT_INSTALLED, createCamera} from './input-camera.mjs'
import {hand} from './fixtures/input/make.mjs'

// Focus 18 standard: a filter that selects nothing must fail loudly, not pass.
let ran = 0
process.on('exit', () => { if (!ran) { console.error('input.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn, options = {}) => test(name, options, (...args) => { ran++; return fn(...args) })

const fixture = name => JSON.parse(readFileSync(new URL(`./fixtures/input/${name}.json`, import.meta.url)))
const world = offlineWorld()
// Deep-freeze each state so any mutation inside the reducer throws (ES modules are strict).
const deepFreeze = v => { if (v && typeof v === 'object' && !Object.isFrozen(v)) { Object.freeze(v); Object.values(v).forEach(deepFreeze) } return v }
const sig = (source, kind, value, seq, t, confidence) =>
  ({source, kind, seq, t, value, ...(confidence === undefined ? {} : {confidence})})

/** Run signals through the pure reducer; each item is [source, kind, value, confidence?, t?]. */
function run(items, {state = INPUT_REST, t0 = 1000, dt = 33, lag = 5, tuning} = {}) {
  const outs = []
  items.forEach(([source, kind, value, confidence, at], i) => {
    const t = at ?? t0 + i * dt
    const r = reduce(deepFreeze(state), sig(source, kind, value, i + (state.seq + 1), t, confidence), t + lag, {world, tuning})
    state = r.state
    outs.push(r.out)
  })
  return {state, outs}
}
const replay = (name, extra = {}) => {
  const fx = fixture(name)
  return run(fx.frames.map(f => [fx.source, 'frame', f.value, f.confidence, 1000 + f.t]), extra)
}
const notable = outs => outs.filter(o => o.type !== 'none' && o.event !== 'input')
const summary = o => [o.type, o.proposal?.payload.action ?? o.event ?? o.reason, o.gesture]

check('closed InputSignal schema: positives pass, unknown, wrong-type, out-of-range and missing fields fail closed', () => {
  const good = [
    sig('touch', 'tap', {x: 0, y: 1}, 0, 0), sig('pointer', 'wheel', {dy: -3}, 0, 0), sig('key', 'press', {key: '+'}, 0, 0),
    sig('voice', 'command', {text: 'stop'}, 0, 0, 0.5), sig('hand', 'frame', {hands: []}, 0, 0, 0),
    sig('hand', 'frame', {hands: [hand()], aspect: 1.33}, 0, 0, 1),
    sig('pose', 'frame', {points: Array(33).fill([0.5, 0.5, 0, 1])}, 0, 0, 0.9),
    sig('touch', 'board', {phase: 'down', x: -1.2, y: 0.3}, 0, 0), sig('key', 'confirm', {id: 'input:hand:4'}, 0, 0),
  ]
  for (const s of good) assert.ok(parseSignal(s), JSON.stringify(s))
  const base = sig('touch', 'tap', {x: 0.5, y: 0.5}, 1, 10)
  const bad = [
    null, 7, 'tap', [], {...base, extra: 1}, {...base, source: 'gaze'}, {...base, source: 'Touch'}, {...base, kind: 'swipe'},
    {...base, kind: 'frame'}, {...base, seq: -1}, {...base, seq: 1.5}, {...base, seq: '1'}, {...base, t: -1}, {...base, t: NaN},
    {...base, value: {x: 1.2, y: 0}}, {...base, value: {x: 0.5}}, {...base, value: {x: 0.5, y: 0.5, grant: true}},
    {...base, value: null}, {...base, confidence: 1}, // trusted sources carry no confidence
    (({value, ...rest}) => rest)(base), (({seq, ...rest}) => rest)(base),
    sig('voice', 'command', {text: 'stop'}, 0, 0), // sensors must carry confidence
    sig('voice', 'command', {text: 'stop'}, 0, 0, 1.01), sig('voice', 'command', {text: 'stop'}, 0, 0, '0.99'),
    sig('voice', 'command', {text: ''}, 0, 0, 1), sig('voice', 'command', {text: 'x'.repeat(121)}, 0, 0, 1),
    sig('key', 'press', {key: 'Escape'}, 0, 0), sig('key', 'press', {key: '__proto__'}, 0, 0), sig('key', 'press', {key: 7}, 0, 0),
    sig('key', 'confirm', {id: 'route:/api/run'}, 0, 0), sig('pointer', 'wheel', {dy: 0}, 0, 0), sig('touch', 'wheel', {dy: 1}, 0, 0),
    sig('hand', 'frame', {hands: [hand().slice(0, 20)]}, 0, 0, 1), sig('hand', 'frame', {hands: [hand(), hand(), hand()]}, 0, 0, 1),
    sig('hand', 'frame', {hands: [hand().map(() => ['0.5', 0.5])]}, 0, 0, 1), sig('hand', 'frame', {hands: [], pixels: 'AA=='}, 0, 0, 1),
    sig('hand', 'frame', {hands: [], aspect: 0}, 0, 0, 1),
    // No mouth or face sensor exists: such a claim is refused whatever its payload.
    sig('mouth', 'frame', {open: 0.2}, 0, 0, 1), sig('mouth', 'frame', {open: 0.5, face: []}, 0, 0, 1),
    sig('face', 'frame', {points: []}, 0, 0, 1), sig('face', 'frame', {open: 0.5}, 0, 0, 1),
    sig('pose', 'frame', {points: Array(32).fill([0, 0])}, 0, 0, 1),
    sig('touch', 'board', {phase: 'drag', x: 0, y: 0}, 0, 0), sig('touch', 'board', {phase: 'down', x: 9, y: 0}, 0, 0),
    Object.assign(Object.create({inherited: 1}), base),
  ]
  for (const s of bad) {
    assert.equal(parseSignal(s), null, JSON.stringify(s))
    const r = reduce(INPUT_REST, s, 20, {world})
    assert.equal(r.out.reason, 'invalid')
    assert.equal(r.state, INPUT_REST) // a malformed signal consumes nothing
  }
  assert.deepEqual([...SOURCES].sort(), ['hand', 'key', 'pointer', 'pose', 'touch', 'voice'])
})

check('recorded fixtures: pinch, pinch-drag, open palm, two-hand zoom; jitter and 0.94 never propose', () => {
  for (const name of ['pinch', 'pinch-drag', 'open-palm', 'two-hand-zoom', 'jitter', 'low-confidence-pinch']) {
    const {outs} = replay(name)
    assert.deepEqual(notable(outs).map(summary), fixture(name).expect, name)
    for (const o of outs) if (o.type === 'event') assert.ok(EVENTS.includes(o.event) && step(REST, o.event, o.arg) !== null, name)
  }
  const drag = notable(replay('pinch-drag').outs)[0].proposal.payload.args
  assert.ok(drag.from[0] < 0.37 && drag.to[0] > 0.49, JSON.stringify(drag)) // follows the pinched hand left to right
  assert.ok(Math.abs(drag.from[1] - drag.to[1]) < 0.01)
  assert.equal(replay('jitter').outs.filter(o => o.type === 'proposal' || o.event === 'stop').length, 0)
})

check('pinch hysteresis: enter below pinchOn, hold up to pinchOff, release above it', () => {
  const raw = {euro: {minCutoff: 1e6, beta: 0, dCutoff: 1}} // smoothing off: test the thresholds alone
  const frames = gaps => gaps.map(gap => ['hand', 'frame', {hands: [hand({gap, fan: 5})]}, 0.99])
  const count = gaps => notable(run(frames(gaps), {tuning: raw}).outs).filter(o => o.type === 'proposal').length
  assert.equal(count([0.6, 0.25, 0.40, 0.44, 0.40, 0.6]), 1) // one pinch, held through 0.40-0.44
  assert.equal(count([0.6, 0.32, 0.31, 0.32, 0.6]), 0)        // never under 0.30: never pinched
  assert.equal(count([0.6, 0.25, 0.46, 0.25, 0.46]), 2)       // two clean releases
  // Without the band (off == on) the same 0.25 / 0.40 / 0.44 wobble fires twice.
  assert.equal(notable(run(frames([0.6, 0.25, 0.40, 0.25, 0.44, 0.6]), {tuning: {...raw, pinchOff: TUNING.pinchOn}}).outs)
    .filter(o => o.type === 'proposal').length, 2)
  assert.equal(count([0.6, 0.25, 0.40, 0.25, 0.44, 0.6]), 1)
  // Hand lost mid-pinch cancels: nothing fires.
  assert.equal(notable(run([...frames([0.6, 0.2, 0.2]), ['hand', 'frame', {hands: []}, 0.99]], {tuning: raw}).outs).length, 0)
})

check('One Euro filter: holds on duplicate time, follows a step, smooths noise', () => {
  let f = euro(null, 0, 0)
  assert.deepEqual(euro(f, 5, 0), f)
  assert.deepEqual(euro(f, 5, -10), f)
  for (let t = 33; t <= 1000; t += 33) f = euro(f, 1, t)
  assert.ok(Math.abs(f.x - 1) < 0.01)
  let g = euro(null, 0.5, 0), worst = 0
  for (let i = 1; i < 60; i++) { g = euro(g, 0.5 + (i % 2 ? 0.01 : -0.01), i * 33); worst = Math.max(worst, Math.abs(g.x - 0.5)) }
  assert.ok(worst < 0.006, String(worst))
})

check('confidence never grants: 0.94 is rejected, 0.95 only proposes, and only a trusted channel confirms', () => {
  const pinch = fixture('pinch').frames
  const at = c => run(pinch.map(f => ['hand', 'frame', f.value, c, 1000 + f.t]))
  assert.deepEqual(notable(at(0.94).outs).map(summary), [['drop', 'low_confidence', 'pinch']])
  assert.equal(at(0.94).state.pending.length, 0)
  const {state, outs} = at(0.95)
  const p = notable(outs)[0]
  assert.equal(p.type, 'proposal')
  assert.equal(p.needs_confirm, true)
  assert.equal(p.proposal.risk_tier, 2)
  assert.equal(p.proposal.signal_score, 0.95)
  assert.equal(state.pending.length, 1)
  const t = 1000 + pinch.at(-1).t + 40
  const confirmWith = (source, kind, value, confidence) =>
    reduce(state, sig(source, kind, value, state.seq + 1, t, confidence), t + 1, {world}).out
  // Sensors have no confirm kind at all; a low-confidence spoken confirm is refused.
  assert.equal(confirmWith('hand', 'confirm', {id: p.proposal.id}, 1).reason, 'invalid')
  assert.equal(confirmWith('voice', 'command', {text: 'confirm'}, 0.94).reason, 'low_confidence')
  assert.deepEqual(confirmWith('voice', 'command', {text: 'Confirm.'}, 0.95), {source: 'voice', seq: state.seq + 1, latency_ms: 1, type: 'confirm', id: p.proposal.id})
  for (const source of ['touch', 'pointer', 'key']) assert.equal(confirmWith(source, 'confirm', {id: p.proposal.id}).type, 'confirm')
  assert.equal(confirmWith('touch', 'confirm', {id: 'input:hand:999'}).reason, 'unknown_proposal')
  // Expiry: a confirm after the TTL is refused.
  const late = t + TUNING.proposalTtlMs + 1
  assert.equal(reduce(state, sig('touch', 'confirm', {id: p.proposal.id}, state.seq + 1, late), late, {world}).out.reason, 'expired')
  // Confirmation is one-shot.
  const once = reduce(state, sig('key', 'confirm', {id: p.proposal.id}, state.seq + 1, t), t, {world})
  assert.equal(reduce(once.state, sig('key', 'confirm', {id: p.proposal.id}, state.seq + 2, t), t, {world}).out.reason, 'unknown_proposal')
  // A trusted act is its own confirmation: proposed, never pending.
  const tap = run([['touch', 'tap', {x: 0.2, y: 0.3}]])
  assert.equal(tap.outs[0].needs_confirm, false)
  assert.equal(tap.outs[0].proposal.risk_tier, 1)
  assert.equal(tap.state.pending.length, 0)
  // Spoken commands at 0.94 do not become a task proposal; view-only zoom follows the view floor.
  assert.equal(run([['voice', 'command', {text: 'summarise my inbox'}, 0.94]]).outs[0].reason, 'low_confidence')
  assert.equal(run([['voice', 'command', {text: 'summarise my inbox'}, 0.95]]).outs[0].proposal.payload.action, 'delegate')
  assert.equal(run([['voice', 'command', {text: 'zoom in'}, 0.6]]).outs[0].event, 'zoom_in')
  assert.equal(run([['voice', 'command', {text: 'zoom in'}, 0.4]]).outs[0].reason, 'low_confidence')
  // Nothing in any output names a route, a tool start or a grant.
  for (const o of [...outs, ...tap.outs]) assert.doesNotMatch(JSON.stringify(o), /"(route|grant|authorized|execute|effect)"/)
})

check('stale, duplicate, out-of-order and future signals are dropped with zero output', () => {
  const tap = (seq, t) => sig('touch', 'tap', {x: 0.5, y: 0.5}, seq, t)
  let r = reduce(INPUT_REST, tap(5, 1000), 1001, {world})
  assert.equal(r.out.type, 'proposal')
  const s = r.state
  assert.equal(reduce(s, tap(5, 1001), 1002, {world}).out.reason, 'duplicate')
  assert.equal(reduce(s, tap(4, 1001), 1002, {world}).out.reason, 'out_of_order')
  assert.equal(reduce(s, tap(6, 1000), 1000 + TUNING.staleMs + 1, {world}).out.reason, 'stale')
  assert.equal(reduce(s, tap(6, 2000), 2000 - TUNING.futureMs - 1, {world}).out.reason, 'future')
  assert.equal(reduce(s, tap(6, 1000), NaN, {world}).out.reason, 'invalid')
  // A stale signal consumes its seq, so its replay is a duplicate, not a late arrival.
  const stale = reduce(s, tap(6, 1000), 2000, {world})
  assert.equal(reduce(stale.state, tap(6, 1990), 2000, {world}).out.reason, 'duplicate')
  // The stream assigns one monotonic seq across every source.
  let clock = 0
  const seen = []
  const stream = createInputStream({world: () => world, now: () => clock, onOutput: o => seen.push(o)})
  stream.push('key', 'press', {key: '+'}); clock = 5
  stream.push('voice', 'command', {text: 'home'}, 0.9); clock = 9
  stream.push('touch', 'board', {phase: 'down', x: 0, y: 0})
  assert.deepEqual(seen.map(o => [o.seq, o.event]), [[0, 'zoom_in'], [1, 'home'], [2, 'input']])
})

check('Stop from open palm, Stop key and spoken "stop" is one event that preempts and wins every race', () => {
  const pending = fixture('pinch').frames.map(f => ['hand', 'frame', f.value, 0.99, 1000 + f.t])
  const end = 1000 + fixture('pinch').frames.at(-1).t
  const primed = run(pending)
  assert.equal(primed.state.pending.length, 1)
  const id = notable(primed.outs)[0].proposal.id
  const palm = fixture('open-palm').frames.map((f, i) => ['hand', 'frame', f.value, 0.6, end + 33 * (i + 1)])
  for (const [label, items] of [['palm', palm], ['key', [['key', 'press', {key: 'Pause'}, undefined, end + 33]]],
    ['BrowserStop', [['key', 'press', {key: 'BrowserStop'}, undefined, end + 33]]],
    ['voice', [['voice', 'command', {text: ' Stop! '}, 0.31, end + 33]]]]) {
    const r = run(items, {state: primed.state})
    const stop = r.outs.find(o => o.event === 'stop')
    assert.ok(stop, label)
    assert.equal(stop.cancelled, 1, label)
    assert.ok(Number.isFinite(stop.latency_ms) && stop.latency_ms >= 0, label)
    if (label === 'palm') assert.ok(stop.onset_ms >= TUNING.palmHoldMs && stop.onset_ms < 300, String(stop.onset_ms))
    assert.equal(r.state.pending.length, 0)
    assert.equal(r.state.stopped, true)
    // The confirm that lost the race finds nothing to confirm.
    const t = end + 33 * (items.length + 1)
    assert.equal(reduce(r.state, sig('touch', 'confirm', {id}, r.state.seq + 1, t), t, {world}).out.reason, 'unknown_proposal', label)
    // While stopped nothing proposes, from any source, until a trusted Resume.
    assert.equal(reduce(r.state, sig('touch', 'tap', {x: 0.5, y: 0.5}, r.state.seq + 1, t), t, {world}).out.reason, 'stopped')
    const resumed = reduce(r.state, sig('pointer', 'resume', {}, r.state.seq + 1, t), t, {world})
    assert.equal(resumed.out.event, 'resume_view')
    assert.equal(reduce(resumed.state, sig('touch', 'tap', {x: 0.5, y: 0.5}, r.state.seq + 2, t), t, {world}).out.type, 'proposal')
    // Sensors cannot resume.
    assert.equal(reduce(r.state, sig('voice', 'command', {text: 'resume'}, r.state.seq + 1, t, 1), t, {world}).out.reason, 'stopped')
  }
  // Same frame: one hand releases a pinch while the other shows an open palm. Stop wins; no proposal.
  const pinchHand = gap => hand({gap, fan: 5, x: 0.3})
  const palmHand = hand({fan: 15, x: 0.7})
  const raw = {euro: {minCutoff: 1e6, beta: 0, dCutoff: 1}}
  const race = other => run([
    ['hand', 'frame', {hands: [pinchHand(0.1), other]}, 0.99, 1000],
    ['hand', 'frame', {hands: [pinchHand(0.1), other]}, 0.99, 1050],
    ['hand', 'frame', {hands: [pinchHand(0.1), other]}, 0.99, 1100],
    ['hand', 'frame', {hands: [pinchHand(0.8), other]}, 0.99, 1130],
  ], {tuning: raw})
  assert.deepEqual(notable(race(palmHand).outs).map(summary), [['event', 'stop', 'open_palm']])
  assert.equal(race(palmHand).state.stopped, true)
  // Control: with a relaxed second hand the same release does propose.
  assert.deepEqual(notable(race(hand({fan: 5, x: 0.7})).outs).map(summary), [['proposal', 'activate', 'pinch']])
  // A held palm fires once, not every frame.
  assert.equal(replay('open-palm').outs.filter(o => o.event === 'stop').length, 1)
})

check('each sensor works alone, and every sensor off leaves touch, pointer and keys whole', () => {
  const alone = {
    hand: replay('pinch').outs,
    pose: run([['pose', 'frame', {points: Array(33).fill([0.5, 0.5, 0, 0.9])}, 0.9]]).outs,
    voice: run([['voice', 'command', {text: 'zoom out'}, 0.9]]).outs,
  }
  assert.deepEqual(Object.keys(alone).sort(), [...SENSORS].sort())
  assert.equal(notable(alone.hand)[0].proposal.payload.action, 'activate')
  assert.equal(alone.pose[0].event, 'input')
  assert.equal(alone.voice[0].event, 'zoom_out')
  // Pose with an invisible torso does nothing; face points are never read.
  assert.equal(run([['pose', 'frame', {points: Array(33).fill([0.5, 0.5, 0, 0.1])}, 0.9]]).outs[0].type, 'none')
  const off = run([['key', 'press', {key: '-'}], ['pointer', 'wheel', {dy: -2}], ['key', 'press', {key: 'Home'}],
    ['touch', 'tap', {x: 0.1, y: 0.9}], ['touch', 'pick', {x: 0.1, y: 0.1}], ['touch', 'place', {x: 0.8, y: 0.8}],
    ['touch', 'place', {x: 0.8, y: 0.8}], ['key', 'press', {key: 'Enter'}]])
  assert.deepEqual(off.outs.map(summary), [['event', 'zoom_out', undefined], ['event', 'zoom_in', undefined], ['event', 'home', undefined],
    ['proposal', 'activate', undefined], ['none', undefined, undefined], ['proposal', 'move', undefined], ['drop', 'no_pick', undefined],
    ['proposal', 'activate', undefined]])
  // Voice aliases resolve through the world map to a jump the scene table admits.
  for (const alias of SPATIAL_ALIASES) {
    const o = run([['voice', 'command', {text: alias.replaceAll('_', ' ')}, 0.8]]).outs[0]
    assert.equal(o.event, 'jump', alias)
    assert.notEqual(step(REST, 'jump', o.arg), null)
  }
  assert.equal(run([['voice', 'command', {text: 'kernel drivers'}, 0.99]]).outs[0].proposal.payload.action, 'delegate')
})

check('WCAG 2.5.7: every gesture has a non-drag single-pointer or key equivalent with the same result', () => {
  const emitted = new Set()
  for (const name of ['pinch', 'pinch-drag', 'open-palm', 'two-hand-zoom']) {
    for (const o of replay(name).outs) if (o.gesture) emitted.add(o.gesture)
  }
  assert.deepEqual([...emitted].sort(), GESTURES.map(g => g.gesture).sort())
  for (const g of GESTURES) {
    assert.ok(g.equivalents.length >= 1, g.gesture)
    for (const seq of g.equivalents) {
      for (const [source, kind] of seq) assert.equal(isDragSignal(source, kind), false, `${g.gesture}: ${source}.${kind}`)
      if (g.drag) assert.ok(seq.every(([source]) => ['touch', 'pointer', 'key'].includes(source)), g.gesture)
      const last = run(seq).outs.at(-1)
      assert.equal(last.type, g.type, g.gesture)
      assert.equal(last.proposal?.payload.action ?? last.event, g.output, g.gesture)
    }
  }
  assert.equal(GESTURES.filter(g => g.drag).map(g => g.gesture).join(), 'pinch_drag')
  for (const [key, [type, name]] of Object.entries(KEYS)) assert.ok(type === 'proposal' || EVENTS.includes(name), key)
})

check('whisper is reachable from explicit trusted touch and pointer inputs, as a plain proposal', () => {
  for (const source of ['touch', 'pointer']) {
    const o = run([[source, 'whisper', {}]]).outs[0]
    assert.equal(o.type, 'proposal', source)
    assert.equal(o.proposal.payload.action, 'whisper_mode', source)
    assert.equal(o.needs_confirm, false, source)
  }
})

check('board adapter: a Contact behaves exactly as before and its contact also enters the stream', () => {
  const script = [[0.016, [{type: 'down', x: 0.2, y: -0.1}]], [0.016, [{type: 'move', x: 0.35, y: 0.05, pinch: 0.2, axisX: 1, axisY: 0}]],
    [0.016, [{type: 'move', x: Infinity, y: 0}, null, 7]], [0.016, [{type: 'up', vx: 1.5, vy: -0.5}]], [0.05, []], [0.016, [{type: 'cancel'}]]]
  const plain = new Contact(), tapped = new Contact()
  const seen = []
  let clock = 0
  const stream = createInputStream({world: () => world, now: () => clock, onOutput: o => seen.push(o)})
  assert.equal(tapBoard(tapped, stream), tapped)
  const fields = c => JSON.stringify(Object.fromEntries(Object.entries(c).filter(([, v]) => typeof v !== 'object')))
  for (const [dt, inputs] of script) {
    clock += 16
    for (const material of ['jelly']) {
      assert.equal(plain.step(dt, inputs, material), plain)
      assert.equal(tapped.step(dt, inputs, material), tapped)
    }
    assert.equal(fields(tapped), fields(plain))
  }
  assert.deepEqual(seen.map(o => [o.type, o.event]), [['event', 'input'], ['none', undefined], ['none', undefined], ['none', undefined], ['none', undefined]])
  assert.equal(stream.state.seq, 4)
  // A stream failure can never break the board.
  const fragile = tapBoard(new Contact(), {push() { throw Error('stream down') }})
  assert.equal(fragile.step(0.016, [{type: 'down', x: 0, y: 0}], 'water').down, true)
})

function fakeBrowser() {
  const calls = {import: 0, gum: 0, frame: 0, created: [], closed: [], tracksStopped: 0}
  const track = {stop: () => calls.tracksStopped++}
  const video = {readyState: 2, videoWidth: 640, videoHeight: 480, srcObject: null, play: async () => {}}
  let tick = null, gate = null, modelGate = null, clock = 0
  const landmarker = sensor => ({createFromOptions: async (files, options) => {
    calls.created.push([sensor, options.baseOptions.modelAssetPath, options.runningMode, options.baseOptions.delegate])
    if (modelGate) await modelGate
    return {close: () => calls.closed.push(sensor), detectForVideo: () => ({
      hand: {landmarks: [hand().map(([x, y, z]) => ({x, y, z}))], handedness: [[{score: 0.97}]]},
      pose: {landmarks: [Array.from({length: 33}, (_, i) => ({x: i / 40, y: 0.5, z: 0, visibility: 0.9}))]},
    })[sensor]}
  }})
  const deps = {
    importModule: async url => { calls.import++; calls.url = url
      return {FilesetResolver: {forVisionTasks: async () => ({})}, HandLandmarker: landmarker('hand'),
        PoseLandmarker: landmarker('pose')} },
    getUserMedia: async constraints => { calls.gum++; calls.constraints = constraints; if (gate) await gate; return {getTracks: () => [track]} },
    createVideo: () => video, frame: cb => { calls.frame++; tick = cb; return 1 }, cancelFrame: () => {}, now: () => (clock += 100),
  }
  const gateOf = set => () => { let open; set(new Promise(r => { open = r })); return () => { set(null); open() } }
  return {calls, deps, video, tickOnce: () => tick?.(), hold: gateOf(p => { gate = p }), holdModels: gateOf(p => { modelGate = p })}
}
const ASSETS = {module: 'vendor/vision_bundle.mjs', wasm: 'vendor/wasm', hand: 'hand.task', pose: 'pose.task'}

check('camera loader: NOT_RUN without assets, nothing loads or is requested until a sensor is switched on', async () => {
  const f = fakeBrowser()
  const pushed = []
  const stream = {push: (...a) => pushed.push(a)}
  const none = createCamera({stream, deps: f.deps})
  for (const sensor of CAMERA_SENSORS) assert.deepEqual(await none.enable(sensor), {ok: false, status: NOT_INSTALLED})
  const partial = createCamera({stream, assets: {module: ASSETS.module, wasm: ASSETS.wasm}, deps: f.deps})
  assert.equal((await partial.enable('hand')).status, NOT_INSTALLED)
  assert.deepEqual([f.calls.import, f.calls.gum, f.calls.frame, f.calls.created.length], [0, 0, 0, 0])
  assert.deepEqual(none.status(), {camera: false, sensors: {hand: false, pose: false}})
  assert.equal((await none.enable('gaze')).error, 'unknown_sensor')
  assert.deepEqual(CAMERA_SENSORS, ['hand', 'pose'])
  assert.equal((await none.enable('mouth')).error, 'unknown_sensor') // no face sensor exists
  // With assets: still nothing until enable.
  const cam = createCamera({stream, assets: ASSETS, deps: f.deps})
  assert.deepEqual([f.calls.import, f.calls.gum], [0, 0])
  assert.equal((await cam.enable('hand')).ok, true)
  assert.deepEqual(f.calls.created, [['hand', 'hand.task', 'VIDEO', 'CPU']])
  assert.deepEqual([f.calls.import, f.calls.gum], [1, 1])
  assert.equal(f.calls.constraints.audio, false)
  f.tickOnce()
  assert.deepEqual(pushed.map(p => [p[0], p[1], p[3]]), [['hand', 'frame', 0.97]])
  assert.ok(parseSignal({source: 'hand', kind: 'frame', seq: 0, t: 0, value: pushed[0][2], confidence: pushed[0][3]}))
  // A second sensor shares the camera and the module.
  assert.equal((await cam.enable('pose')).ok, true)
  assert.deepEqual([f.calls.import, f.calls.gum], [1, 1])
  pushed.length = 0
  f.tickOnce()
  const pose = pushed.find(p => p[0] === 'pose')
  assert.ok(pose[2].points.slice(0, 11).every(p => p.every(n => n === 0))) // face points 0-10 zeroed before they leave
  assert.ok(pose[2].points.slice(11).every(p => p[0] > 0))
  // Switching one off keeps the camera; all off releases it.
  assert.deepEqual(cam.disable('hand'), {camera: true, sensors: {hand: false, pose: true}})
  assert.deepEqual(cam.disable('pose'), {camera: false, sensors: {hand: false, pose: false}})
  assert.deepEqual(f.calls.closed, ['hand', 'pose'])
  assert.equal(f.calls.tracksStopped, 1)
  assert.equal(f.video.srcObject, null)
  assert.deepEqual(cam.stopAll().camera, false)
  // Switched off while the permission prompt is open: the late camera is released at once.
  const g = fakeBrowser()
  const late = createCamera({stream, assets: ASSETS, deps: g.deps})
  const open = g.hold()
  const pending = late.enable('pose')
  await new Promise(r => setTimeout(r, 0))
  late.stopAll()
  open()
  assert.equal((await pending).ok, false)
  assert.equal(g.calls.tracksStopped, 1)
  assert.deepEqual(late.status(), {camera: false, sensors: {hand: false, pose: false}})
})

// Race tests: concurrent enable/disable/stopAll with the model load and permission prompt held open.
const settle = () => new Promise(r => setTimeout(r, 0))
const camWith = f => { const pushed = []; return {pushed, cam: createCamera({stream: {push: (...a) => pushed.push(a)}, assets: ASSETS, deps: f.deps})} }

check('camera race: A and B enable together, A is disabled before the camera opens, the loop runs for B', async () => {
  const f = fakeBrowser()
  const {pushed, cam} = camWith(f)
  const open = f.hold()
  const a = cam.enable('hand'), b = cam.enable('pose')
  await settle()
  assert.equal(f.calls.gum, 1) // both wait on one permission request
  assert.deepEqual(cam.disable('hand'), {camera: false, sensors: {hand: false, pose: true}})
  open()
  assert.equal((await a).ok, false)
  assert.equal((await b).ok, true)
  assert.equal(f.calls.frame, 1) // the loop was started for the sensor still on
  f.tickOnce()
  assert.deepEqual(pushed.map(p => p[0]), ['pose'])
  assert.deepEqual(f.calls.closed, ['hand'])
  assert.deepEqual(cam.status(), {camera: true, sensors: {hand: false, pose: true}})
})

check('camera race: stopAll while the model is still loading leaves no model, no camera, no loop', async () => {
  const f = fakeBrowser()
  const {pushed, cam} = camWith(f)
  const releaseModel = f.holdModels()
  const pending = cam.enable('hand')
  await settle()
  assert.deepEqual(f.calls.created.map(c => c[0]), ['hand'])
  assert.deepEqual(cam.stopAll(), {camera: false, sensors: {hand: false, pose: false}})
  releaseModel()
  assert.equal((await pending).ok, false)
  assert.deepEqual(f.calls.closed, ['hand']) // the late model is closed, not kept
  assert.deepEqual([f.calls.gum, f.calls.frame], [0, 0]) // no camera request, no loop
  f.tickOnce()
  assert.deepEqual(pushed, [])
  assert.deepEqual(cam.status(), {camera: false, sensors: {hand: false, pose: false}})
})

check('camera race: double enable of one sensor makes one model and one loop', async () => {
  const f = fakeBrowser()
  const {pushed, cam} = camWith(f)
  const [a, b] = await Promise.all([cam.enable('hand'), cam.enable('hand')])
  assert.deepEqual([a.ok, b.ok], [true, true])
  assert.deepEqual(f.calls.created.map(c => c[0]), ['hand'])
  assert.deepEqual([f.calls.gum, f.calls.frame], [1, 1])
  f.tickOnce()
  assert.deepEqual(pushed.map(p => p[0]), ['hand'])
  assert.deepEqual(f.calls.closed, [])
})

check('camera race: stopAll, then enable again while the first model loads: the stale model is closed, one loop runs', async () => {
  const f = fakeBrowser()
  const {pushed, cam} = camWith(f)
  const releaseModel = f.holdModels()
  const first = cam.enable('hand')
  await settle()
  cam.stopAll()
  const second = cam.enable('hand')
  await settle()
  releaseModel()
  assert.equal((await first).ok, false)
  assert.equal((await second).ok, true)
  assert.deepEqual(f.calls.created.map(c => c[0]), ['hand', 'hand'])
  assert.deepEqual(f.calls.closed, ['hand']) // exactly the stale model
  assert.deepEqual([f.calls.gum, f.calls.frame], [1, 1])
  f.tickOnce()
  assert.deepEqual(pushed.map(p => p[0]), ['hand'])
  assert.deepEqual(cam.status(), {camera: true, sensors: {hand: true, pose: false}})
})

const PY = process.env.HG_PYTHON ?? 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
check('every Proposal record passes the Harmonia membrane validate_proposal (Python)', t => {
  if (!existsSync(PY)) return t.skip(`NOT_RUN: project Python not found at ${PY}`)
  const records = [
    ...notable(replay('pinch').outs), ...notable(replay('pinch-drag').outs),
    ...run([['touch', 'tap', {x: 0.5, y: 0.5}], ['key', 'press', {key: 'Enter'}], ['voice', 'command', {text: 'open the forge'}, 0.97],
      ['touch', 'whisper', {}]]).outs,
  ].filter(o => o.type === 'proposal').map(o => o.proposal)
  assert.equal(records.length, 6)
  const repo = fileURLToPath(new URL('../../../../', import.meta.url))
  const code = 'import json,sys\nfrom scaffold.harmonia.membrane import validate_proposal\n' +
    'for p in json.load(sys.stdin): assert validate_proposal(p)["id"] == p["id"]\nprint("ok")'
  const r = spawnSync(PY, ['-B', '-c', code], {cwd: repo, input: JSON.stringify(records), encoding: 'utf8', timeout: 60_000})
  assert.equal(r.status, 0, r.stderr)
  assert.equal(r.stdout.trim(), 'ok')
})
