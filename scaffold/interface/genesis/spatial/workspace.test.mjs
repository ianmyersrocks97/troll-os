// Focus 21 H3 tests (node): the wait state machine with an injected clock, the driver's
// single timer, observation-only, truth words and the role display identity.
// A filter that selects nothing must fail loudly, not pass.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import {WAIT, createWait, createWaitDriver, roleIdentity, waitTruth, waitView, waitWords} from './workspace.mjs'
import {createRoleRegistry} from '../role-registry.mjs'
import {parseScene} from './scene.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('workspace.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, (...a) => { ran++; return fn(...a) })

const rig = () => { let t = 1000; return {clock: () => t, at: ms => { t = 1000 + ms }} }
// One launch, the surface arriving `ms` after it began.
const launchAt = ms => {
  const c = rig(), w = createWait(c.clock)
  w.begin('launch', {role: 'image', source: 'harness'})
  c.at(ms); w.surface()
  return w.view()
}

check('the thresholds are the ones S gives', () => {
  assert.deepEqual({...WAIT}, {coldMs: 800, chipMs: 4000, abortMs: 10000})
})

check('utterance trigger: feedback is immediate at t = 0 and lasts until the surface, with no timeout and no timer', () => {
  const c = rig(), w = createWait(c.clock)
  assert.equal(w.view().phase, 'idle')
  w.begin('utterance', {role: 'plan'})
  const v = w.view()
  assert.equal(v.phase, 'feedback'); assert.equal(v.corridor, true); assert.equal(v.elapsedMs, 0)
  for (const ms of [1, 799, 801, 4001, 10001, 600000]) { c.at(ms); assert.equal(w.view().phase, 'feedback', ms + ' ms'); assert.equal(w.wake(), null) }
  w.surface(); assert.equal(w.view().phase, 'ready'); assert.equal(w.view().seen, true)
})

check('utterance trigger: a failure ends it, and a cancel clears it', () => {
  const c = rig(), w = createWait(c.clock)
  w.begin('utterance'); w.fail()
  assert.equal(w.view().phase, 'aborted'); assert.equal(w.view().reason, 'failed')
  w.begin('utterance'); w.cancel(); assert.equal(w.view().phase, 'idle')
})

check('launch trigger: nothing is shown until the wait EXCEEDS 800 ms; the corridor then the chip at 4 s then abort at 10 s', () => {
  const c = rig(), w = createWait(c.clock)
  w.begin('launch', {role: 'image', source: 'harness'})
  const phaseAt = ms => { c.at(ms); return w.view().phase }
  assert.equal(phaseAt(0), 'launching'); assert.equal(w.view().corridor, false)
  assert.equal(phaseAt(799), 'launching')
  assert.equal(phaseAt(800), 'launching', 'exactly 800 ms has not exceeded 800 ms')
  assert.equal(phaseAt(801), 'corridor'); assert.equal(w.view().chip, false)
  assert.equal(phaseAt(3999), 'corridor')
  assert.equal(phaseAt(4000), 'chip'); assert.equal(w.view().corridor, true)
  assert.equal(phaseAt(9999), 'chip')
  assert.equal(phaseAt(10000), 'aborted'); assert.equal(w.view().reason, 'timeout')
  assert.equal(phaseAt(60000), 'aborted')
})

check('a surface that arrives at 799 / 801 / 3999 / 4001 / 9999 / 10001 ms', () => {
  const at799 = launchAt(799), at801 = launchAt(801), at3999 = launchAt(3999), at4001 = launchAt(4001),
    at9999 = launchAt(9999), at10001 = launchAt(10001)
  // 799: before the corridor ever showed.
  assert.deepEqual([at799.phase, at799.corridorShown, at799.chipShown, at799.seen], ['ready', false, false, true])
  // 801: the corridor showed, the chip did not.
  assert.deepEqual([at801.phase, at801.corridorShown, at801.chipShown, at801.seen], ['ready', true, false, true])
  // 3999: still no chip.
  assert.deepEqual([at3999.phase, at3999.corridorShown, at3999.chipShown], ['ready', true, false])
  // 4001: the chip had shown.
  assert.deepEqual([at4001.phase, at4001.corridorShown, at4001.chipShown], ['ready', true, true])
  // 9999: ready, not aborted.
  assert.deepEqual([at9999.phase, at9999.chipShown, at9999.late], ['ready', true, false])
  // 10001: the wait was already aborted; the late surface is recorded, never shown as ready.
  assert.deepEqual([at10001.phase, at10001.reason, at10001.late, at10001.seen], ['aborted', 'timeout', true, false])
})

check('exact boundaries, semantics kept: a surface at EXACTLY 800 ms is still inside the quiet window (corridor never shown); at EXACTLY 4000 ms the chip had shown; at EXACTLY 10000 ms it is already aborted and late', () => {
  const at800 = launchAt(800), at4000 = launchAt(4000), at10000 = launchAt(10000)
  assert.deepEqual([at800.phase, at800.corridorShown, at800.chipShown, at800.seen, at800.late], ['ready', false, false, true, false], '800 does not exceed 800')
  assert.deepEqual([at4000.phase, at4000.corridorShown, at4000.chipShown, at4000.seen, at4000.late], ['ready', true, true, true, false], '4000 is inclusive: chip shown, not aborted')
  assert.deepEqual([at10000.phase, at10000.reason, at10000.late, at10000.seen, at10000.chipShown], ['aborted', 'timeout', true, false, true], '10000 is inclusive: aborted, the surface is late')
  assert.equal(launchAt(801).corridorShown, true); assert.equal(launchAt(3999).chipShown, false); assert.equal(launchAt(9999).phase, 'ready')
})

check('a failure at exactly 800 / 4000 / 10000 ms keeps the same inequalities', () => {
  const failAt = ms => { const c = rig(), w = createWait(c.clock); w.begin('launch'); c.at(ms); w.fail(); return w.view() }
  assert.deepEqual([failAt(800).corridorShown, failAt(800).chipShown, failAt(800).reason], [false, false, 'failed'])
  assert.deepEqual([failAt(801).corridorShown, failAt(4000).chipShown, failAt(3999).chipShown], [true, true, false])
  // A failure keeps its own reason even at or past 10 s (current semantics: failed is checked before the timeout).
  assert.deepEqual([failAt(10000).reason, failAt(10000).chipShown], ['failed', true])
})

check('clock going backwards: elapsed is clamped to 0, nothing is shown, and the wait resumes from its own start', () => {
  const c = rig(), w = createWait(c.clock)
  w.begin('launch', {role: 'image'}); c.at(900)
  assert.equal(w.view().phase, 'corridor')
  c.at(-5000) // the clock jumps behind the start
  assert.equal(w.view().phase, 'launching'); assert.equal(w.view().elapsedMs, 0); assert.equal(w.wake(), 801)
  c.at(4000); assert.equal(w.view().phase, 'chip')
  c.at(-1); w.surface() // a surface while the clock is behind: elapsed 0, seen, no corridor
  const v = w.view(); assert.deepEqual([v.phase, v.corridorShown, v.elapsedMs, v.seen], ['ready', false, 0, true])
  // A rolled-back clock never makes the driver throw or arm a negative timer.
  const f = driver(); f.d.observe({type: 'launch'}); f.f.advance(100)
  assert.equal(f.f.count, 1)
})

check('duplicate surface: the first one wins; a second changes nothing, not even the elapsed time', () => {
  const c = rig(), w = createWait(c.clock)
  w.begin('launch'); c.at(900); w.surface()
  const first = JSON.stringify(w.view())
  c.at(9000); w.surface(); w.surface()
  assert.equal(JSON.stringify(w.view()), first)
  c.at(20000); w.fail() // a failure after a surface cannot rewrite it either
  assert.equal(JSON.stringify(w.view()), first)
  const {f, d, views} = driver()
  d.observe({type: 'launch'}); f.advance(900); d.observe({type: 'surface'}); const n = views.length
  d.observe({type: 'surface'}); d.observe({type: 'surface'})
  assert.equal(views.length, n, 'a duplicate emits no new view'); assert.equal(f.count, 0)
})

check('surface after abort and after stop-watching: both are inert and leave no timer', () => {
  const a = driver()
  a.d.observe({type: 'launch'}); a.f.advance(10000)
  assert.equal(a.d.view().phase, 'aborted'); assert.equal(a.f.count, 0)
  a.d.observe({type: 'surface'}); assert.deepEqual([a.d.view().phase, a.d.view().seen, a.d.view().late], ['aborted', false, true])
  assert.equal(a.f.count, 0)
  const b = driver()
  b.d.observe({type: 'launch'}); b.f.advance(1000); b.d.observe({type: 'stop_watching'})
  assert.equal(b.d.view().phase, 'idle')
  const n = b.views.length
  b.d.observe({type: 'surface'}); b.d.observe({type: 'surface_failed'})
  assert.equal(b.d.view().phase, 'idle', 'a late surface after stop watching shows nothing'); assert.equal(b.views.length, n); assert.equal(b.f.count, 0)
  b.f.advance(60000); assert.equal(b.views.length, n)
})

check('overlapping waits: the newest wait replaces the old one, with its own clock, trigger and one timer; the old one cannot end it', () => {
  const {f, d, phases} = driver()
  d.observe({type: 'launch', role: 'image'}); f.advance(4000)
  assert.equal(d.view().phase, 'chip')
  d.observe({type: 'utterance_end', role: 'plan'})
  assert.deepEqual([d.view().trigger, d.view().phase, d.view().role], ['utterance', 'feedback', 'plan']); assert.equal(f.count, 0, 'the old threshold timer is gone')
  f.advance(20000); assert.equal(d.view().phase, 'feedback', 'the old launch cannot abort the new wait')
  d.observe({type: 'launch', role: 'craft'}); assert.equal(f.count, 1); f.advance(801)
  assert.deepEqual([d.view().role, d.view().phase], ['craft', 'corridor'])
  d.observe({type: 'launch', role: 'sound'}); assert.equal(f.count, 1)
  assert.deepEqual([d.view().role, d.view().phase], ['sound', 'launching'])
  f.advance(100000); assert.equal(f.count, 0); assert.equal(phases().at(-1), 'aborted')
})

check('driver, exact thresholds with the real timer: 800 ms is not yet the corridor, the next ms is; 4000 is the chip; 10000 is the abort', () => {
  const {f, d, phases} = driver()
  d.observe({type: 'launch'})
  f.advance(800); assert.equal(d.view().phase, 'launching'); assert.deepEqual(phases(), ['launching'])
  f.advance(1); assert.equal(d.view().phase, 'corridor')
  f.advance(3199); assert.equal(d.view().phase, 'chip', 'at exactly 4000 ms')
  f.advance(5999); assert.equal(d.view().phase, 'chip', '9999 ms')
  f.advance(1); assert.equal(d.view().phase, 'aborted', 'at exactly 10000 ms')
  // A surface arriving exactly on each boundary through the driver.
  for (const [ms, want] of [[800, ['ready', false]], [4000, ['ready', true]], [10000, ['aborted', true]]]) {
    const x = driver(); x.d.observe({type: 'launch'}); x.f.advance(ms); x.d.observe({type: 'surface'})
    assert.deepEqual([x.d.view().phase, x.d.view().corridorShown], want, ms + ' ms')
  }
})

check('a failed launch (client crash) aborts at once, and the two triggers do not share state', () => {
  const c = rig(), w = createWait(c.clock)
  w.begin('launch', {source: 'harness'}); c.at(100); w.fail()
  const v = w.view()
  assert.deepEqual([v.phase, v.reason, v.corridorShown], ['aborted', 'failed', false])
  w.begin('utterance'); assert.equal(w.view().trigger, 'utterance')
  w.begin('launch'); assert.equal(w.view().trigger, 'launch'); assert.equal(w.view().phase, 'launching')
  assert.throws(() => w.begin('hover'), /unknown wait trigger/)
})

check('wake: exactly one next threshold, null once the wait is over', () => {
  const c = rig(), w = createWait(c.clock)
  assert.equal(w.wake(), null)
  w.begin('launch')
  assert.equal(w.wake(), 801); c.at(801); assert.equal(w.wake(), 3199)
  c.at(4000); assert.equal(w.wake(), 6000)
  c.at(10000); assert.equal(w.wake(), null)
  w.begin('launch'); c.at(5000); w.surface(); assert.equal(w.wake(), null)
})

// ---- the driver ------------------------------------------------------------------------------
const fakeTimers = () => {
  let now = 0, next = 1
  const timers = new Map()
  return {
    clock: () => now,
    setTimer: (fn, ms) => { const id = next++; timers.set(id, {fn, at: now + ms}); return id },
    clearTimer: id => timers.delete(id),
    get count() { return timers.size },
    advance(ms) {
      const end = now + ms
      for (;;) {
        const due = [...timers].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0]
        if (!due) break
        now = due[1].at; timers.delete(due[0]); due[1].fn()
      }
      now = end
    },
  }
}
const driver = () => {
  const f = fakeTimers(), views = []
  const d = createWaitDriver({clock: f.clock, setTimer: f.setTimer, clearTimer: f.clearTimer, onView: v => views.push(v)})
  return {f, d, views, phases: () => views.map(v => v.phase)}
}

// Real timers fire a fraction of a millisecond early against performance.now(), and the clock moves
// between two reads inside one step. Neither may make the driver skip a phase or stop without emitting
// the last one (the browser flake: data-wait stayed 'chip' with no timer left while the clock said aborted).
check('driver: no phase is skipped or left unemitted when a timer fires early or the clock moves between reads', () => {
  for (const early of [0, 0.3, 0.6, 0.99]) for (const drift of [0, 0.25, 0.75]) {
    let now = 0, id = 0
    const timers = new Map(), views = []
    const d = createWaitDriver({clock: () => { const t = now; now += drift; return t },
      setTimer: (fn, ms) => { timers.set(++id, {fn, at: now + ms}); return id }, clearTimer: i => timers.delete(i),
      onView: v => views.push(v)})
    d.observe({type: 'launch', role: 'image', source: 'harness'})
    for (let n = 0; timers.size && n < 40; n++) {
      const [key, t] = [...timers].sort((a, b) => a[1].at - b[1].at)[0]
      timers.delete(key); now = Math.max(now + 1, t.at - early); t.fn() // a timer never runs sooner than 1 ms after it was set
    }
    const label = 'early ' + early + ' drift ' + drift
    assert.deepEqual(views.map(v => v.phase).filter((p, i, all) => p !== all[i - 1]), ['launching', 'corridor', 'chip', 'aborted'], label)
    assert.equal(timers.size, 0, label + ': no timer left')
    assert.equal(views.at(-1).phase, 'aborted', label + ': the last emitted view is the one the clock shows')
  }
})

check('driver: a launch walks launching, corridor, chip, aborted with one timer at a time and none left at the end', () => {
  const {f, d, phases} = driver()
  assert.equal(f.count, 0)
  d.observe({type: 'launch', role: 'image', source: 'harness'})
  assert.equal(f.count, 1)
  f.advance(799); assert.deepEqual(phases(), ['launching'])
  f.advance(2); assert.deepEqual(phases(), ['launching', 'corridor'])
  f.advance(3198); assert.deepEqual(phases(), ['launching', 'corridor'])
  f.advance(1); assert.deepEqual(phases(), ['launching', 'corridor', 'chip'])
  assert.equal(f.count, 1)
  f.advance(6000); assert.deepEqual(phases(), ['launching', 'corridor', 'chip', 'aborted'])
  assert.equal(f.count, 0, 'the timer stops when the wait ends')
  f.advance(60000); assert.equal(phases().length, 4, 'nothing fires afterwards')
})

check('driver: the surface ends the wait and clears the timer; late surface after the abort stays aborted', () => {
  const a = driver()
  a.d.observe({type: 'launch', source: 'harness'}); a.f.advance(1500)
  a.d.observe({type: 'surface'})
  assert.equal(a.f.count, 0); assert.equal(a.d.view().phase, 'ready'); assert.equal(a.d.view().corridorShown, true)
  const b = driver()
  b.d.observe({type: 'launch', source: 'harness'}); b.f.advance(10001)
  b.d.observe({type: 'surface'})
  assert.equal(b.d.view().phase, 'aborted'); assert.equal(b.d.view().late, true)
})

check('driver: stop stops the timer; hidden pauses it, the clock still decides the state when visible again', () => {
  const a = driver()
  a.d.observe({type: 'launch', source: 'harness'}); assert.equal(a.f.count, 1)
  a.d.hide(true); assert.equal(a.f.count, 0, 'hidden: no timer')
  a.f.advance(5000); assert.equal(a.phases().length, 1, 'nothing emitted while hidden')
  a.d.hide(false)
  assert.equal(a.d.view().phase, 'chip'); assert.equal(a.phases().at(-1), 'chip'); assert.equal(a.f.count, 1)
  a.d.stop(); assert.equal(a.f.count, 0); assert.equal(a.d.view().phase, 'idle')
  assert.equal(a.d.observe({type: 'launch'}), false, 'a stopped driver ignores observations')
  assert.equal(a.f.count, 0)
})

check('driver: restoring from hidden reads the clock once, so a wait crossing 10 s between two reads is never non-final with no timer', () => {
  let t = 0, script = []
  const clock = () => script.length ? script.shift() : t
  const timers = new Map(); let id = 0
  const views = []
  const d = createWaitDriver({clock, setTimer: (fn, ms) => { timers.set(++id, fn); return id }, clearTimer: i => timers.delete(i), onView: v => views.push(v)})
  d.observe({type: 'launch', source: 'harness'})
  d.hide(true)
  script = [9999, 10001]
  d.hide(false)
  const last = views.at(-1)
  assert.ok(last.phase === 'aborted' || timers.size === 1, 'phase ' + last.phase + ', timers ' + timers.size)
})

check('driver: a new wait replaces the old timer; stop_watching clears; unknown and hostile observations are ignored', () => {
  const {f, d, phases} = driver()
  d.observe({type: 'launch'}); f.advance(700); d.observe({type: 'launch'})
  assert.equal(f.count, 1); f.advance(700); assert.equal(d.view().phase, 'launching', 'the clock restarted')
  d.observe({type: 'stop_watching'}); assert.equal(f.count, 0); assert.equal(d.view().phase, 'idle')
  for (const bad of [null, undefined, 3, 'launch', {}, {type: 'place'}, {type: 'launch_now'}, {type: '__proto__'}, {type: ['launch']}]) {
    assert.equal(d.observe(bad), false, JSON.stringify(bad))
  }
  assert.equal(phases().at(-1), 'idle')
})

check('driver: utterance feedback needs no timer at all', () => {
  const {f, d} = driver()
  d.observe({type: 'utterance_end', role: 'plan', source: 'harness'})
  assert.equal(d.view().phase, 'feedback'); assert.equal(f.count, 0)
  f.advance(20000); assert.equal(d.view().phase, 'feedback')
  d.observe({type: 'surface'}); assert.equal(d.view().phase, 'ready')
})

check('observation only: the module imports no navigation, stage or room code, and its driver has one output', () => {
  const src = readFileSync(new URL('./workspace.mjs', import.meta.url), 'utf8')
  const imports = [...src.matchAll(/^import .* from '([^']+)'/gm)].map(m => m[1])
  assert.deepEqual(imports.sort(), ['../role-registry.mjs'])
  assert.doesNotMatch(src, /\b(fetch|XMLHttpRequest|WebSocket|sendBeacon|navigate|place[A-Z]\w*|launch[A-Z]\w*|spawn|exec)\s*\(/)
  const {f, d} = driver()
  const keys = Object.keys(d).sort()
  assert.deepEqual(keys, ['hide', 'observe', 'pending', 'stop', 'view'])
  d.observe({type: 'launch', command: 'place', window: 'x', source: 'harness'}) // extra fields are inert data
  f.advance(20000)
  assert.equal(d.view().phase, 'aborted')
})

// ---- truth and words -----------------------------------------------------------------------------
check('truth: Live only when a VERIFIED channel reported it, while connected, and only after the surface was seen; source:"harness" proves nothing', () => {
  const states = {}
  for (const source of ['harness', 'fixture', undefined]) for (const verified of [true, false, undefined, 'true', 1]) for (const connected of [true, false]) {
    for (const ms of [null, 100, 900, 4500, 10500]) {
      const c = rig(), w = createWait(c.clock)
      w.begin('launch', {source, verified})
      if (ms !== null) { c.at(ms); w.surface() }
      const t = waitTruth(w.view(), {connected})
      if (t.truth === 'live') {
        assert.equal(verified, true); assert.equal(connected, true); assert.equal(w.view().seen, true)
      }
      if (verified !== true || !connected) assert.equal(t.truth, 'fixture', `${source}/${verified}/${connected}/${ms}`)
      states[`${source}/${typeof verified}:${verified}/${connected}/${ms}`] = t.truth
    }
  }
  for (const source of ['harness', 'fixture', undefined]) {
    assert.equal(states[`${source}/boolean:true/true/100`], 'live')
    assert.equal(states[`${source}/boolean:true/true/4500`], 'live')
    assert.equal(states[`${source}/boolean:true/true/10500`], 'unavailable', 'late surface was not seen')
    assert.equal(states[`${source}/boolean:true/true/null`], 'unavailable', 'unseen')
    assert.equal(states[`${source}/boolean:true/false/100`], 'fixture')
  }
  assert.equal(waitTruth(waitView(null, 0), {connected: true}).truth, 'unavailable')
})

check('truth, through the driver: an observation is never verified by what it says; only the caller capability verifies', () => {
  const claims = [{source: 'harness'}, {source: 'harness', verified: true}, {source: 'harness', role: 'image', trusted: true, live: true}, {verified: 'true'}]
  for (const claim of claims) {
    for (const type of ['launch', 'utterance_end']) {
      const {d} = driver()
      d.observe({type, ...claim}); d.observe({type: 'surface', ...claim})
      assert.equal(d.view().verified, false, JSON.stringify(claim))
      assert.equal(waitTruth(d.view(), {connected: true}).truth, 'fixture', 'a page-reachable claim of source harness is never Live: ' + JSON.stringify(claim))
    }
  }
  // The same events through the verified capability are Live (this is the future bridge's path).
  const ok = driver()
  ok.d.observe({type: 'launch', role: 'image'}, true); ok.d.observe({type: 'surface'}, true)
  assert.equal(ok.d.view().verified, true); assert.equal(waitTruth(ok.d.view(), {connected: true}).truth, 'live')
  assert.equal(waitTruth(ok.d.view(), {connected: false}).truth, 'fixture')
  // Only the real boolean true counts as the capability.
  for (const fake of [1, 'true', {}, [], 'harness']) {
    const {d} = driver()
    d.observe({type: 'launch'}, fake); d.observe({type: 'surface'}, fake)
    assert.equal(waitTruth(d.view(), {connected: true}).truth, 'fixture', String(fake))
  }
  // An unverified surface or failure can never be upgraded, and demotes a verified launch.
  const mixed = driver()
  mixed.d.observe({type: 'launch'}, true); mixed.d.observe({type: 'surface', source: 'harness'})
  assert.equal(mixed.d.view().verified, false); assert.equal(waitTruth(mixed.d.view(), {connected: true}).truth, 'fixture')
  const verifiedLaunchThenUnverifiedFail = driver()
  verifiedLaunchThenUnverifiedFail.d.observe({type: 'launch'}, true); verifiedLaunchThenUnverifiedFail.d.observe({type: 'surface_failed'})
  assert.equal(verifiedLaunchThenUnverifiedFail.d.view().verified, false)
  // An unverified launch followed by a verified surface is still not Live: the launch was never verified.
  const other = driver()
  other.d.observe({type: 'launch'}); other.d.observe({type: 'surface'}, true)
  assert.equal(waitTruth(other.d.view(), {connected: true}).truth, 'fixture')
})

check('words: every phase has plain words, none uses a percentage or a spinner, and none promises a cancel it cannot do', () => {
  const who = roleIdentity('image')
  const c = rig(), w = createWait(c.clock)
  const seen = new Set()
  w.begin('utterance'); seen.add(waitWords(w.view(), who))
  w.begin('launch'); for (const ms of [900, 4100, 10100]) { c.at(ms); seen.add(waitWords(w.view(), who)) }
  c.at(0); w.begin('launch'); w.surface(); seen.add(waitWords(w.view(), who))
  assert.equal(seen.size, 5)
  for (const s of seen) { assert.ok(s.length > 10); assert.doesNotMatch(s, /%|spinner|loading\b|Force Open/i) }
  assert.match(waitWords(waitView(null, 0), who), /^$/)
  assert.match([...seen].join(' '), /Poseidon/)
})

// ---- role display identity -------------------------------------------------------------------------
check('role identity: the six launch roles name themselves and are the only projectable ones', () => {
  for (const id of ['craft', 'image', 'model3d', 'plan', 'device', 'sound']) {
    const r = roleIdentity(id)
    assert.equal(r.kind, 'launch'); assert.equal(r.projectable, true); assert.equal(r.id, id); assert.ok(r.name.length > 2)
  }
  assert.equal(roleIdentity('image').name, 'Poseidon')
})

check('role identity: an unknown or hostile role is an honest "Unknown role", never a crash, never echoed', () => {
  const hostile = ['', 'nobody', '__proto__', 'constructor', 'toString', 'IMAGE', ' image', 'x'.repeat(5000), '<img src=x onerror=1>',
    null, undefined, 7, {}, [], ['image'], {id: 'image'}, Symbol.iterator, () => 1]
  for (const id of hostile) {
    const r = roleIdentity(id)
    assert.equal(r.kind, 'unknown', String(typeof id)); assert.equal(r.name, 'Unknown role'); assert.equal(r.label, 'Unknown role')
    assert.equal(r.projectable, false); assert.equal(r.id, null)
  }
  assert.ok(Object.isFrozen(roleIdentity('zzz')))
})

check('role identity: a registered non-launch role is labelled as one, cleaned, and still not projectable', () => {
  const reg = createRoleRegistry()
  reg.register({id: 'scribe', display_name: 'Thoth <b>the</b> Scribe', title: 'Notes', skill_tree_id: 'tree.scribe', theme_skin: 'ink',
    default_pose: 'resting', allowed_scopes: ['notes.read']})
  const r = roleIdentity('scribe', reg)
  assert.equal(r.kind, 'registered'); assert.equal(r.projectable, false); assert.match(r.label, /not a launch role$/)
  assert.doesNotMatch(r.name, /[<>]/)
  assert.equal(roleIdentity('scribe').kind, 'unknown', 'without the registry it is unknown')
  assert.equal(roleIdentity('image', reg).kind, 'launch')
  assert.equal(roleIdentity('nobody', reg).kind, 'unknown')
})

check('the closed RoleId is untouched: a scene still rejects every non-launch role', () => {
  const scene = role => ({version: 'hive.scene.v1', place: 'Z3', depth: 3, slot_id: 'slot:place:P04', cursor: null, panels: [], ...(role ? {role} : {})})
  assert.equal(parseScene(scene('image')).ok, true)
  assert.equal(parseScene(scene('scribe')).ok, false)
  assert.equal(parseScene(scene('nobody')).ok, false)
})
