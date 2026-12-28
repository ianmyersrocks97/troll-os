import assert from 'node:assert/strict'
import {replay} from './replay.mts'
import {layout} from './layout.mts'
import {direct} from './director.mts'
import {
  WATCH_HARDWARE_NOTE,
  buildPhoneView,
  buildWatchView,
  resolvePoseState,
  validateWatchPayload,
} from './device-views.mts'

const sample = replay(new URL('./fixture.json', import.meta.url), 1797411605000)
assert.match(sample.caption, /REPLAY .*simulated.*effects off/)
assert.equal(process.permission.has('fs.write'), false)

// Emulated watch layout (16x10 minimum, e.g. 240x240 logical grid at 20x12).
const watchGrid = layout(20, 12, true, 'watch')
assert.equal(watchGrid.panels.length, 1)
assert.equal(watchGrid.panels[0].label, 'Open on PC')
assert.equal(watchGrid.body.h, 11)
assert.throws(() => layout(15, 10, true, 'watch'))

// Battery thresholds: 0% -> minimal_glyph monochrome, 29.9% -> minimal_glyph, 30% / null -> code_driven_ui.
const w0 = buildWatchView(sample.final, {batteryPct: 0, showsPrivate: false})
assert.equal(w0.mode, 'minimal_glyph')
assert.equal(w0.layout, 'glyph_only')
assert.equal(w0.monochrome, true)
assert.equal(w0.actions.length, 0)
assert.equal(w0.hardware_tested, false)
assert.equal(w0.hardware_note, WATCH_HARDWARE_NOTE)

const wLow = buildWatchView(sample.final, {batteryPct: 29.9, showsPrivate: false})
assert.equal(wLow.mode, 'minimal_glyph')
assert.equal(wLow.monochrome, true)

const w30 = buildWatchView(sample.final, {batteryPct: 30, layout: 'smart_stack', showsPrivate: false})
assert.equal(w30.mode, 'code_driven_ui')
assert.equal(w30.layout, 'smart_stack')
assert.equal(w30.monochrome, false)
assert.deepEqual(w30.actions, [{id: 'open_on_pc', label: 'Open on PC'}])

const wMains = buildWatchView(sample.final, {batteryPct: null, layout: 'timeline', showsPrivate: false})
assert.equal(wMains.mode, 'code_driven_ui')
assert.equal(wMains.layout, 'timeline')

// Privacy redaction: private blocker detail never appears in watch or redacted phone view.
const privateText = JSON.stringify(wMains)
assert.ok(!privateText.includes('CPU admission'))
assert.ok(!privateText.includes('G1'))

const phoneRedacted = buildPhoneView(sample.final, {cols: 36, rows: 20, showsPrivate: false, visualMode: 'poses'})
assert.ok(!JSON.stringify(phoneRedacted).includes('CPU admission'))
assert.equal(phoneRedacted.reachability, 'bottom')
assert.equal(phoneRedacted.hardware_tested, false)
assert.equal(phoneRedacted.items[0].pose, 'blocked')

// Stale detection (null or > maxStaleMs).
assert.equal(buildWatchView({...sample.final, ageMs: null}, {batteryPct: 80}).stale, true)
assert.equal(buildWatchView({...sample.final, ageMs: 90_000}, {batteryPct: 80}).stale, true)
assert.equal(buildWatchView({...sample.final, ageMs: 5_000}, {batteryPct: 80}).stale, false)

// Reject invalid battery inputs (NaN, -1, 101).
for (const bad of [Number.NaN, -1, 101, Number.POSITIVE_INFINITY]) {
  assert.throws(() => buildWatchView(sample.final, {batteryPct: bad}))
}

// Reject every C4 malformed/adversarial payload, plus B1 prototype bypasses and M5 control/bidi chars.
const valid = wMains
const protoFull = '{"__proto__":' + JSON.stringify({...valid, title: 'javascript:alert(1)', stream_url: 'https://evil.example', badge: 5}) + '}'
const protoMixed = '{"__proto__":{"stream_url":"https://evil.example","badge":5},' + JSON.stringify(valid).slice(1)
const protoEscaped = '{"\\u005f_proto__":{"badge":5},' + JSON.stringify(valid).slice(1)
const protoAction = '{"__proto__":{"href":"https://evil.example"},"id":"open_on_pc","label":"Open on PC"}'
const protoInAction = JSON.stringify({...valid, actions: []}).replace('"actions":[]', `"actions":[${protoAction}]`)
const customProtoObj = Object.create({...valid, title: 'javascript:alert(1)'})
// N2: non-enumerable properties, getters, and Proxies mutating values after scan.
const nonEnumTitle = {...valid}
Object.defineProperty(nonEnumTitle, 'title', {value: 'javascript:alert(1)', enumerable: false})
const nonEnumSub = {...valid}
Object.defineProperty(nonEnumSub, 'subtitle', {value: 'https://evil.example', enumerable: false})
let getterCalls = 0
const getterFlip = {...valid}
Object.defineProperty(getterFlip, 'title', {
  enumerable: true,
  get() { return ++getterCalls === 1 ? 'Troll OS' : 'javascript:alert(1)' },
})
const proxyFlip = new Proxy({...valid}, {
  getOwnPropertyDescriptor(target, prop) {
    if (prop === 'title') {
      return {configurable: true, enumerable: true, writable: true, value: 'Troll OS'}
    }
    return Reflect.getOwnPropertyDescriptor(target, prop)
  },
  get(target, prop, recv) {
    if (prop === 'title') return '<script>x'
    return Reflect.get(target, prop, recv)
  },
})
// N5: symbol keys and extra named properties on actions array.
const withSymbol = {...valid, [Symbol('evil')]: 'x'}
const actionsExtra = Object.assign([...valid.actions], {extra: 1})
const withExtraArrayProp = {...valid, actions: actionsExtra}
const badPayloads: unknown[] = [
  {...valid, mode: 'stream_preview'},
  {...valid, stream_url: 'https://evil.example/stream'},
  {...valid, title: 'javascript:alert(1)'},
  {...valid, badge: 5},
  {...valid, timer: 10},
  {...valid, streak: 3},
  {...valid, glyph: 'a'.repeat(17)},
  {...valid, extraKey: true},
  {...valid, actions: [{id: 'approve', label: 'Ship'}]},
  {...valid, actions: [{id: 'rm -rf', label: 'Run'}]},
  {...valid, actions: [{id: 'open_on_pc', label: 'Open on PC'}, {id: 'open_on_pc', label: 'Open on PC'}]},
  {...valid, activeCount: Number.NaN},
  {...valid, blockerCount: -1},
  {...valid, mode: 'minimal_glyph', layout: 'timeline', monochrome: false},
  {...valid, hardware_tested: true},
  '{"mode":"code_driven_ui","mode":"minimal_glyph"}',
  protoFull,
  protoMixed,
  protoEscaped,
  new TextEncoder().encode(protoEscaped),
  protoInAction,
  customProtoObj,
  '{"constructor":{"prototype":{"badge":1}},' + JSON.stringify(valid).slice(1),
  nonEnumTitle,
  nonEnumSub,
  getterFlip,
  proxyFlip,
  withSymbol,
  withExtraArrayProp,
  {...valid, onclick() {}},
  {...valid, badge: undefined},
  {...valid, stream_url: undefined},
  {...valid, extra: Symbol('x')},
  {...valid, actions: [{id: 'open_on_pc', label: 'Open on PC', onclick() {}}]},
  {...valid, actions: [{id: 'open_on_pc', label: 'Open on PC', href: undefined}]},
  {title: 'javascript:alert(1)', badge: 5, toJSON: () => valid},
  {...valid, ageMs: {toJSON: () => Number.NaN}},
  {...valid, title: 'ok\ufff9x'},
  {...valid, title: 'ok\u0000x'},
  {...valid, title: 'ok\u001bx'},
  {...valid, title: 'ok\u009bx'},
  {...valid, title: 'ok\u061cx'},
  {...valid, title: 'ok\u2028x'},
  {...valid, title: 'ok\u2029x'},
  {...valid, title: 'ok\u202ex'},
  {...valid, title: 'ok\ud800x'},
  {...valid, title: 'ok\u{e0001}x'},
  {...valid, title: 'java\u061cscript:x'},
  {...valid, subtitle: 'sub\u009bx'},
  {...valid, subtitle: 'sub\ud800x'},
  {...valid, subtitle: 'sub\u2066x'},
  // Watch display-text guard: refuse remote approve, destructive shell commands, engagement triggers, and mailto/email.
  {...valid, title: 'Approve now'},
  {...valid, subtitle: 'Tap to approve release'},
  {...valid, subtitle: 'Run rm -rf /tmp/x'},
  {...valid, subtitle: 'sh -c id'},
  {...valid, title: '3 day streak'},
  {...valid, subtitle: '5 unread badge'},
  {...valid, subtitle: 'Countdown timer 5m'},
  {...valid, subtitle: 'Offer expires soon'},
  {...valid, subtitle: 'mailto:ops@example.com'},
  {...valid, subtitle: 'ops@example.com'},
]
for (const bad of badPayloads) {
  assert.throws(() => validateWatchPayload(bad), `expected rejection for ${typeof bad === 'string' ? bad : Object.prototype.toString.call(bad)}`)
}
const clonedValid = validateWatchPayload(valid)
assert.notEqual(clonedValid, valid, 'validateWatchPayload must return a fresh plain object')
assert.deepEqual(clonedValid, valid)

// K7 poses mode in director.mts matches resolvePoseState across every state (M2); default omitted visualMode preserves existing shape.
const cursor = {source: 'overseer', run: 'synthetic-15', task: 'G1', attempt: 0}
const plainScene = direct(sample.final, cursor, 0, {cols: 80, rows: 24, plain: true, kind: 'desktop', showsPrivate: true})
assert.equal('motion' in plainScene, false)
assert.equal(plainScene.bodies[0].form, 'idle')

const poseCases: Array<[Parameters<typeof direct>[0]['tasks'][0]['state'], string]> = [
  ['blocked', 'blocked'],
  ['failed', 'blocked'],
  ['running', 'work'],
  ['done', 'done'],
  ['queued', 'idle'],
]
for (const [taskState, expectedForm] of poseCases) {
  const snap = structuredClone(sample.final)
  snap.tasks[0].state = taskState
  const poseScene = direct(snap, cursor, 0, {cols: 80, rows: 24, plain: true, kind: 'desktop', showsPrivate: true, visualMode: 'poses'})
  assert.equal(poseScene.motion, 'poses')
  assert.equal(poseScene.bodies[0].form, expectedForm)
  assert.deepEqual(resolvePoseState('poses', taskState), {motion: 'poses', pose: expectedForm, continuous3d: false})
}

console.log('PASS 31 | watch/phone views | B1+C4+M5 rejected | privacy | M2 poses parity')
