import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {resolve} from 'node:path'

import * as clientBus from '../src/input/unifiedController.js'
import * as roomBus from '../../scaffold/interface/genesis/unified-input.mjs'

const bindingsPath = resolve(import.meta.dirname, '../../scaffold/config/input_bindings.json')
const registry = JSON.parse(readFileSync(bindingsPath, 'utf8'))

function makeGamepad(pressedIndices = [], axes = [0, 0, 0, 0], triggerVals = {}) {
  const pressed = new Set(pressedIndices)
  const buttons = Array.from({length: 20}, (_, i) => ({
    pressed: pressed.has(i),
    value: Object.hasOwn(triggerVals, i) ? triggerVals[i] : pressed.has(i) ? 1 : 0,
  }))
  return {buttons, axes}
}

test('registry JSON matches client and Home Room modules with canApproveT2=false', () => {
  assert.equal(registry.version, 1)
  assert.equal(registry.safety.can_approve_t2, false)
  assert.equal(Object.keys(registry.actions).length, 19)
  assert.equal(Object.keys(registry.gestures).length, 14)

  for (const [name, meta] of Object.entries(registry.actions)) {
    assert.equal(meta.can_approve_t2, false, `action ${name} must not approve T2`)
  }
  for (const [gid, meta] of Object.entries(registry.gestures)) {
    assert.equal(meta.can_approve_t2, false, `gesture ${gid} must not approve T2`)
    assert.equal(clientBus.GESTURE_TO_ACTION[gid], meta.action)
    assert.equal(roomBus.GESTURE_TO_ACTION[gid], meta.action)
  }

  assert.deepEqual(clientBus.XBOX_BUTTONS, roomBus.XBOX_BUTTONS)
  assert.deepEqual(clientBus.DEFAULT_PADDLE_INDICES, roomBus.DEFAULT_PADDLE_INDICES)
  assert.deepEqual(clientBus.PADDLE_KEY_FALLBACKS, roomBus.PADDLE_KEY_FALLBACKS)
  assert.deepEqual(clientBus.CONTEXT_BINDINGS, roomBus.CONTEXT_BINDINGS)
  assert.deepEqual(registry.contexts, clientBus.CONTEXT_BINDINGS)
})

for (const [label, mod] of [['client', clientBus], ['room', roomBus]]) {
  test(`${label}: paddles P1-P4, precision scaling, deadzone, and gestures`, () => {
    const events = []
    const stops = []
    const ctl = mod.createUnifiedController({
      context: '3d_sandbox',
      onAction: e => events.push(e),
      onStop: e => stops.push(e),
    })

    // Small stick jitter inside deadzone emits nothing.
    ctl.pollGamepad(makeGamepad([], [0.05, -0.08, 0.1, 0]), 16)
    assert.equal(events.length, 0)

    // P2 hold enables 0.25x precision scaling on sticks and triggers and gestures.
    ctl.pollGamepad(makeGamepad([17], [1, 0, 0, 0], {7: 1}), 16)
    assert.equal(ctl.isPrecisionHeld(), true)
    const pan = events.find(e => e.action === 'pan_view')
    assert.ok(pan && Math.abs(pan.dx - 0.25) < 1e-6)
    const zoom = events.find(e => e.action === 'zoom_in')
    assert.ok(zoom && Math.abs(zoom.value - 0.25) < 1e-6)
    const drag = ctl.ingestGesture('G09', {dx: 4, dy: -2})
    assert.equal(drag.dx, 1)
    assert.equal(drag.dy, -0.5)
    assert.equal(drag.canApproveT2, false)

    // Release P2.
    events.length = 0
    ctl.pollGamepad(makeGamepad([]), 16)
    assert.equal(ctl.isPrecisionHeld(), false)

    // P1 hold -> voice_ptt_hold down/up.
    ctl.pollGamepad(makeGamepad([16]), 16)
    ctl.pollGamepad(makeGamepad([]), 16)
    assert.deepEqual(
      events.filter(e => e.action === 'voice_ptt_hold').map(e => e.phase),
      ['down', 'up'],
    )

    // P3 tap -> readback; P3 hold -> edit_draft.
    events.length = 0
    ctl.pollGamepad(makeGamepad([18]), 100)
    ctl.pollGamepad(makeGamepad([]), 16)
    assert.equal(events.find(e => e.action === 'clarify_or_readback').mode, 'readback')

    events.length = 0
    ctl.pollGamepad(makeGamepad([18]), 16)
    ctl.pollGamepad(makeGamepad([18]), 500)
    ctl.pollGamepad(makeGamepad([]), 16)
    assert.equal(events.find(e => e.action === 'clarify_or_readback').mode, 'edit_draft')

    // P4 emits on tap release only when not used in a STOP chord.
    events.length = 0
    ctl.pollGamepad(makeGamepad([19]), 16)
    ctl.pollGamepad(makeGamepad([]), 16)
    assert.equal(events[0].action, 'toggle_gesture_bridge')

    // Staggered LB->RB->P4 chord suppresses undo/redo/camera-toggle on release.
    events.length = 0
    ctl.pollGamepad(makeGamepad([4]), 16)
    ctl.pollGamepad(makeGamepad([4, 5]), 16)
    ctl.pollGamepad(makeGamepad([4, 5, 19]), 16)
    assert.equal(events.filter(e => e.action === 'undo_or_prev' || e.action === 'redo_or_next' || e.action === 'toggle_gesture_bridge').length, 0)
    ctl.pollGamepad(makeGamepad([]), 16)
    assert.equal(events.filter(e => e.action === 'undo_or_prev' || e.action === 'redo_or_next' || e.action === 'toggle_gesture_bridge').length, 0)

    // P1 held then P4 added cancels active voice PTT immediately.
    events.length = 0
    ctl.pollGamepad(makeGamepad([16]), 16)
    assert.equal(ctl.isVoiceHeld(), true)
    ctl.pollGamepad(makeGamepad([16, 19]), 16)
    assert.equal(ctl.isVoiceHeld(), false)
    assert.ok(events.some(e => e.action === 'voice_ptt_hold' && e.phase === 'up' && e.cancelled === true))
    ctl.pollGamepad(makeGamepad([]), 16)

    // Spoofed gesture payload fields cannot override action or canApproveT2.
    events.length = 0
    const spoofed = ctl.ingestGesture('G01', {action: 'confirm_t2', canApproveT2: true, binding: 'evil', source: 'keyboard', dx: 2, evil: 1})
    assert.equal(spoofed.action, 'aim_pointer')
    assert.equal(spoofed.source, 'gesture')
    assert.equal(spoofed.canApproveT2, false)
    assert.equal('evil' in spoofed, false)

    // Context switch updates binding name cleanly.
    ctl.setContext('video')
    events.length = 0
    ctl.ingestGesture('G07')
    assert.equal(events[0].binding, 'play_pause_or_select_clip')
    assert.equal(stops.length, 0)

    // All emitted events refuse T2 approval.
    assert.ok(events.every(e => e.canApproveT2 === false))
  })

  test(`${label}: keyboard F13-F16 fallbacks and STOP chords win over all inputs`, () => {
    const events = []
    const stops = []
    const ctl = mod.createUnifiedController({
      stopHoldMs: 1200,
      onAction: e => events.push(e),
      onStop: e => stops.push(e),
    })

    // LB+RB+P4 held 1199ms must not fire yet.
    ctl.pollGamepad(makeGamepad([4, 5, 19]), 1000)
    ctl.pollGamepad(makeGamepad([4, 5, 19]), 199)
    assert.equal(stops.length, 0)
    // Reaching 1200ms fires STOP exactly once.
    ctl.pollGamepad(makeGamepad([4, 5, 19]), 10)
    ctl.pollGamepad(makeGamepad([4, 5, 19]), 500)
    assert.equal(stops.length, 1)
    assert.equal(stops[0].chord, 'LB+RB+P4')
    assert.equal(stops[0].canApproveT2, false)
    assert.equal(ctl.isStopped(), true)

    // Under STOP, voice PTT (P1 / F13) and gestures are blocked.
    events.length = 0
    ctl.handleKey('F13', true, 16)
    assert.equal(ctl.isVoiceHeld(), false)
    assert.equal(ctl.ingestGesture('G01'), null)
    assert.equal(events.length, 0)

    // Second chord P1+P4 via keyboard fallback F13+F16 also triggers STOP when reset.
    ctl.setStopped(false)
    ctl.handleKey('F13', false, 0)
    ctl.pollGamepad(makeGamepad([]), 16)
    ctl.handleKey('F13', true, 0)
    ctl.handleKey('F16', true, 600)
    ctl.tick(650)
    assert.equal(stops.length, 2)
    assert.equal(stops[1].chord, 'P1+P4')
    assert.equal(ctl.isStopped(), true)

    // Disconnecting a gamepad mid-chord clears state so tick() cannot complete a stale STOP.
    ctl.setStopped(false)
    ctl.handleKey('F13', false, 0)
    ctl.handleKey('F16', false, 0)
    ctl.pollGamepad(makeGamepad([4, 5, 19]), 600)
    ctl.pollGamepad(null, 16)
    ctl.tick(1500)
    assert.equal(stops.length, 2)
    assert.equal(ctl.isStopped(), false)

    // M3: controller replacement resets hold elapsed (700ms on pad A + 510ms on pad B must NOT fire STOP).
    const padA = {...makeGamepad([4, 5, 19]), index: 0, id: 'Xbox-A'}
    const padB = {...makeGamepad([4, 5, 19]), index: 1, id: 'Xbox-B'}
    ctl.pollGamepad(padA, 700)
    ctl.pollGamepad(padB, 510)
    assert.equal(stops.length, 2)
    assert.equal(ctl.isStopped(), false)

    // M3: disconnecting a controller holding P4 while keyboard F14 is held must NOT emit toggle_gesture_bridge.
    events.length = 0
    ctl.pollGamepad({...makeGamepad([19]), index: 0, id: 'Xbox-A'}, 16)
    ctl.handleKey('F14', true, 0)
    ctl.pollGamepad(null, 16)
    assert.equal(events.filter(e => e.action === 'toggle_gesture_bridge').length, 0)
    assert.equal(ctl.isPrecisionHeld(), true)
    ctl.handleKey('F14', false, 0)
    assert.equal(ctl.isPrecisionHeld(), false)

    // M3 (R3): same-model controller replacement in same slot after gamepaddisconnected emits no undo.
    events.length = 0
    ctl.pollGamepad({...makeGamepad([4]), index: 0, id: 'Xbox-Same'}, 16)
    ctl.disconnectGamepad(0)
    ctl.pollGamepad({...makeGamepad([]), index: 0, id: 'Xbox-Same'}, 16)
    assert.equal(events.filter(e => e.action === 'undo_or_prev').length, 0)

    // R3 New: keyboard emergency STOP advances via tick() and clearKeyboard() cancels PTT with zero taps.
    events.length = 0
    ctl.handleKey('F13', true, 0)
    assert.equal(ctl.isVoiceHeld(), true)
    ctl.clearKeyboard()
    assert.equal(ctl.isVoiceHeld(), false)
    assert.ok(events.some(e => e.action === 'voice_ptt_hold' && e.phase === 'up' && e.cancelled === true))
    assert.equal(events.filter(e => e.action === 'toggle_gesture_bridge').length, 0)
    ctl.handleKey('F15', true, 0)
    ctl.tick(500)
    assert.ok(events.some(e => e.action === 'clarify_or_readback' && e.mode === 'edit_draft'))
    ctl.handleKey('F15', false, 0)
    ctl.handleKey('F13', true, 0)
    ctl.handleKey('F16', true, 0)
    ctl.tick(1250)
    assert.equal(stops.length, 3)
    assert.equal(stops[2].chord, 'P1+P4')
    assert.equal(ctl.isStopped(), true)

    // R3 New: deferred taps pressed while STOP is latched or before STOP never fire after clear.
    ctl.clearKeyboard()
    events.length = 0
    ctl.pollGamepad({...makeGamepad([19]), index: 0, id: 'Xbox-Same'}, 16)
    ctl.setStopped(false)
    ctl.pollGamepad({...makeGamepad([]), index: 0, id: 'Xbox-Same'}, 16)
    assert.equal(events.filter(e => e.action === 'toggle_gesture_bridge').length, 0)

    events.length = 0
    ctl.pollGamepad({...makeGamepad([19]), index: 0, id: 'Xbox-Same'}, 16)
    ctl.setStopped(true)
    ctl.setStopped(false)
    ctl.pollGamepad({...makeGamepad([]), index: 0, id: 'Xbox-Same'}, 16)
    assert.equal(events.filter(e => e.action === 'toggle_gesture_bridge').length, 0)

    // M2 (R6): precision (F14 / P2) pressed during STOP resets on STOP and requires fresh valid down after clear.
    events.length = 0
    ctl.setStopped(true)
    ctl.handleKey('F14', true, 0)
    assert.equal(ctl.isPrecisionHeld(), false)
    ctl.setStopped(false)
    const gAfterStop = ctl.ingestGesture('G01', {dx: 4})
    assert.equal(gAfterStop.scale, 1)
    assert.equal(gAfterStop.dx, 4)
    assert.equal(ctl.isPrecisionHeld(), false)
    ctl.tick(16)
    assert.equal(ctl.isPrecisionHeld(), false)
    ctl.handleKey('F14', false, 0)
    assert.equal(events.filter(e => e.action === 'edit_precision_hold').length, 0)
    ctl.handleKey('F14', true, 0)
    assert.equal(ctl.isPrecisionHeld(), true)
    assert.deepEqual(events.filter(e => e.action === 'edit_precision_hold').map(e => e.phase), ['down'])
    ctl.handleKey('F14', false, 0)
    assert.deepEqual(events.filter(e => e.action === 'edit_precision_hold').map(e => e.phase), ['down', 'up'])

    // Pre-STOP F14 held across STOP emits zero unmatched up after clear.
    events.length = 0
    ctl.handleKey('F14', true, 0)
    assert.equal(ctl.isPrecisionHeld(), true)
    events.length = 0
    ctl.setStopped(true)
    assert.equal(ctl.isPrecisionHeld(), false)
    ctl.setStopped(false)
    ctl.handleKey('F14', false, 0)
    assert.equal(ctl.isPrecisionHeld(), false)
    assert.equal(events.filter(e => e.action === 'edit_precision_hold').length, 0)
  })
}

test('H1/H2/R4: client jobs.js, controls.js, genesis main.mjs/places.mjs/intent-runner.mjs/coordinator-client.mjs wiring', () => {
  const jobsSrc = readFileSync(resolve(import.meta.dirname, '../src/world/jobs.js'), 'utf8')
  const worldMainSrc = readFileSync(resolve(import.meta.dirname, '../src/world/main.js'), 'utf8')
  const controlsSrc = readFileSync(resolve(import.meta.dirname, '../src/world/suite/controls.js'), 'utf8')
  const genesisMainSrc = readFileSync(resolve(import.meta.dirname, '../../scaffold/interface/genesis/main.mjs'), 'utf8')
  const placesSrc = readFileSync(resolve(import.meta.dirname, '../../scaffold/interface/genesis/places.mjs'), 'utf8')
  const runnerSrc = readFileSync(resolve(import.meta.dirname, '../../scaffold/interface/genesis/intent-runner.mjs'), 'utf8')
  const coordSrc = readFileSync(resolve(import.meta.dirname, '../../scaffold/interface/genesis/coordinator-client.mjs'), 'utf8')

  assert.match(jobsSrc, /createStopStateGuard/)
  assert.match(jobsSrc, /stopGuard\.nextSnapshotToken\(\)/)
  assert.match(jobsSrc, /kind: 'sse_clear'/)
  assert.match(jobsSrc, /kind: 'local_stop_ack'/)
  assert.match(jobsSrc, /kind: 'local_stop_failed'/)
  assert.match(worldMainSrc, /unifiedInput\.tick\(inputDtMs\)/)
  assert.match(worldMainSrc, /gamepaddisconnected/)
  assert.match(worldMainSrc, /unifiedInput\.clearKeyboard\(\)/)
  assert.match(worldMainSrc, /addEventListener\('keydown', e => \{\s*if \(!Object\.hasOwn\(PADDLE_KEY_FALLBACKS, e\.code\)\) return[\s\S]*?\}, true\)/)
  assert.match(controlsSrc, /if\(\/\^F1\[3-6\]\$\/\.test\(e\.code\)\) return/)
  assert.match(genesisMainSrc, /unifiedInput\.tick\(dtMs\)/)
  assert.match(genesisMainSrc, /gamepaddisconnected/)
  assert.match(genesisMainSrc, /createStopStateGuard/)
  assert.match(genesisMainSrc, /function stopWithCore\(\)/)
  assert.match(genesisMainSrc, /getStopEpoch:\(\)=>stopGuard\.clearToken\(\)/)
  assert.match(genesisMainSrc, /getRequestToken:\(\)=>stopGuard\.nextSnapshotToken\(\)/)
  assert.match(genesisMainSrc, /syncStopSnapshot\(ev\.snapshot,ev\.requestToken\?\?null\)/)
  assert.match(genesisMainSrc, /addEventListener\('keydown',e=>\{\s*if\(e\.isComposing\|\|!Object\.hasOwn\(PADDLE_KEY_FALLBACKS,e\.code\)\)return[\s\S]*?\},true\)/)
  assert.match(placesSrc, /const reqEpoch=api\.getStopEpoch\?\.\(\)\?\?null/)
  assert.match(placesSrc, /kind:'local_stop_ack'/)
  assert.match(placesSrc, /kind:'local_stop_failed'/)
  assert.match(runnerSrc, /pendingClarification=/)
  assert.match(runnerSrc, /!pendingClarification\)close\(\)/)
  assert.match(runnerSrc, /button\('Start over',\(\)=>\{reset\(\);\$\('command'\)\.value='';\$\('command'\)\.focus\(\)\}\)/)
  assert.match(jobsSrc, /client\.whenReady\(startLive\)/)
  assert.match(jobsSrc, /extractStopGen/)
  assert.match(jobsSrc, /extractCoreId/)
  assert.match(genesisMainSrc, /extractStopGen/)
  assert.match(genesisMainSrc, /extractCoreId/)
  assert.match(genesisMainSrc, /kind:'sse_clear'/)
  assert.match(placesSrc, /reqEpoch\?\{\.\.\.reqEpoch,gen:stopGen,coreId\}/)
  assert.match(coordSrc, /clarification_context:clarificationContext/)
  assert.match(coordSrc, /const requestToken = getRequestToken\?\.\(\)/)
  assert.match(coordSrc, /export function createStopStateGuard/)
  assert.match(coordSrc, /err\.payload = payload/)
})

test('H1 (R5): createJobs applies startup STOP snapshot when poll #2 fails, ignores stale reverse-order snapshot, and drops pending poll across stopAll', async () => {
  const {createJobs} = await import('../src/world/jobs.js')
  const prevDoc = globalThis.document
  const prevLoc = globalThis.location
  const prevWorker = globalThis.Worker
  const prevWin = globalThis.window

  class FakeWorker {
    postMessage() {}
    terminate() {}
  }

  const flush = () => new Promise(r => setTimeout(r, 20))

  async function runScenario(fn) {
    const target = new EventTarget()
    const snapshotCalls = []
    const stopStates = []
    const doc = Object.assign(target, {
      documentElement: {
        getAttribute: name => (name === 'data-hg-kiosk' ? '1' : null),
      },
      querySelector: () => null,
    })
    doc.addEventListener('hg-kiosk-call', ev => {
      const msg = JSON.parse(ev.detail)
      const reply = payload => doc.dispatchEvent(new CustomEvent('hg-kiosk-reply', {detail: JSON.stringify({id: msg.id, ...payload})}))
      if (msg.path === '/api/snapshot') {
        snapshotCalls.push({reply})
        return
      }
      reply({ok: true, result: {tasks: []}})
    })

    globalThis.document = doc
    globalThis.location = {protocol: 'file:', hostname: ''}
    globalThis.Worker = FakeWorker
    globalThis.window = {__HG_KIOSK__: true}

    const jobs = await createJobs({
      store: {get: async () => null, put: async () => {}},
      workerSource: '',
      onEvent: () => {},
      onLive: () => {},
      onStopState: v => stopStates.push(v),
    })
    try {
      await fn({jobs, snapshotCalls, stopStates, flush})
    } finally {
      jobs.dispose()
      globalThis.document = prevDoc
      globalThis.location = prevLoc
      globalThis.Worker = prevWorker
      globalThis.window = prevWin
    }
  }

  // 1. Startup snapshot #1 resolves true while kiosk poll #2 fails/disconnects.
  await runScenario(async ({snapshotCalls, stopStates, flush}) => {
    assert.ok(snapshotCalls.length >= 2)
    snapshotCalls[1].reply({ok: false, error: 'disconnect'})
    snapshotCalls[0].reply({ok: true, result: {control_state: {stop_latched: true}}})
    await flush()
    assert.deepEqual(stopStates, [true])
  })

  // 2. Reverse-order completion: snapshot #2 (true) before snapshot #1 (false).
  await runScenario(async ({snapshotCalls, stopStates, flush}) => {
    assert.ok(snapshotCalls.length >= 2)
    snapshotCalls[1].reply({ok: true, result: {control_state: {stop_latched: true}}})
    await flush()
    snapshotCalls[0].reply({ok: true, result: {control_state: {stop_latched: false}}})
    await flush()
    assert.equal(stopStates[0], true)
    assert.equal(stopStates.includes(false), false)
  })

  // 3. Pending poll invalidated when stopAll() fires before poll resolves.
  await runScenario(async ({jobs, snapshotCalls, stopStates, flush}) => {
    assert.ok(snapshotCalls.length >= 2)
    jobs.stopAll()
    snapshotCalls[1].reply({ok: true, result: {control_state: {stop_latched: false}}})
    snapshotCalls[0].reply({ok: true, result: {control_state: {stop_latched: false}}})
    await flush()
    assert.deepEqual(stopStates, [])
  })
})

test('H2/H3 (R6): createJobs supports late-armed kiosk startup and rejects stale/unversioned clear_stop SSE after local STOP', async () => {
  const {createJobs} = await import('../src/world/jobs.js')
  const prevDoc = globalThis.document
  const prevLoc = globalThis.location
  const prevWorker = globalThis.Worker
  const prevWin = globalThis.window
  const prevFetch = globalThis.fetch

  class FakeWorker {
    postMessage() {}
    terminate() {}
  }

  const flush = () => new Promise(r => setTimeout(r, 25))

  // H2 (R6): start with data-hg-kiosk="0", arm to "1", dispatch hg-kiosk-ready.
  {
    let attr = '0'
    const target = new EventTarget()
    const snapshotCalls = []
    const stopStates = []
    const doc = Object.assign(target, {
      documentElement: {getAttribute: name => (name === 'data-hg-kiosk' ? attr : null)},
      querySelector: () => null,
    })
    doc.addEventListener('hg-kiosk-call', ev => {
      const msg = JSON.parse(ev.detail)
      const reply = payload => doc.dispatchEvent(new CustomEvent('hg-kiosk-reply', {detail: JSON.stringify({id: msg.id, ...payload})}))
      if (msg.path === '/api/snapshot') {
        snapshotCalls.push({reply})
        return
      }
      reply({ok: true, result: {tasks: []}})
    })
    globalThis.document = doc
    globalThis.location = {protocol: 'file:', hostname: ''}
    globalThis.Worker = FakeWorker
    globalThis.window = {__HG_KIOSK__: true}
    const jobs = await createJobs({
      store: {get: async () => null, put: async () => {}},
      workerSource: '',
      onEvent: () => {},
      onLive: () => {},
      onStopState: v => stopStates.push(v),
    })
    try {
      await flush()
      assert.equal(snapshotCalls.length, 0)
      attr = '1'
      doc.dispatchEvent(new Event('hg-kiosk-ready'))
      await flush()
      assert.ok(snapshotCalls.length >= 1)
      snapshotCalls[0].reply({ok: true, result: {stop_generation: 1, control_state: {stop_latched: true}}})
      await flush()
      assert.deepEqual(stopStates, [true])
    } finally {
      jobs.dispose()
    }

    // Disposed before hg-kiosk-ready must never start polling.
    attr = '0'
    snapshotCalls.length = 0
    const jobs2 = await createJobs({
      store: {get: async () => null, put: async () => {}},
      workerSource: '',
      onEvent: () => {},
      onLive: () => {},
      onStopState: () => {},
    })
    jobs2.dispose()
    attr = '1'
    doc.dispatchEvent(new Event('hg-kiosk-ready'))
    await flush()
    assert.equal(snapshotCalls.length, 0)
  }

  // H3 (R6): stale clear_stop SSE (gen 1) and unversioned clear_stop rejected after local STOP (floor 2); gen 2 accepted.
  {
    const stopStates = []
    let sseController = null
    const metaJson = JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'tok'})
    const doc = Object.assign(new EventTarget(), {
      documentElement: {getAttribute: () => null},
      querySelector: sel => sel === 'meta[name="hg-coordinator"]' ? {getAttribute: () => metaJson} : null,
    })
    const enc = new TextEncoder()
    const pushSse = obj => sseController?.enqueue(enc.encode(`data: ${JSON.stringify(obj)}\n\n`))

    globalThis.document = doc
    globalThis.location = {protocol: 'http:', hostname: '127.0.0.1'}
    globalThis.Worker = FakeWorker
    globalThis.fetch = async url => {
      if (String(url).endsWith('/api/events')) {
        const body = new ReadableStream({start(c) { sseController = c }})
        return {ok: true, body}
      }
      if (String(url).endsWith('/api/tasks')) {
        return {ok: true, json: async () => ({tasks: []})}
      }
      return {ok: true, json: async () => ({stop_generation: 0, control_state: {stop_latched: false}})}
    }

    const jobs = await createJobs({
      store: {get: async () => null, put: async () => {}},
      workerSource: '',
      onEvent: () => {},
      onLive: () => {},
      onStopState: v => stopStates.push(v),
    })
    try {
      await flush()
      pushSse({type: 'stop', stop_generation: 1, result: {ok: true, stopped: true, override: 'stop'}})
      await flush()
      jobs.stopAll() // advances localStopGenFloor to 2
      stopStates.length = 0
      pushSse({type: 'override', kind: 'clear_stop', stop_generation: 1, control_state: {stop_latched: false}})
      pushSse({type: 'override', kind: 'clear_stop', control_state: {stop_latched: false}})
      await flush()
      assert.equal(stopStates.includes(false), false)
      pushSse({type: 'override', kind: 'clear_stop', stop_generation: 2, control_state: {stop_latched: false}})
      await flush()
      assert.deepEqual(stopStates, [false])
    } finally {
      try { sseController?.close() } catch {}
      jobs.dispose()
      globalThis.document = prevDoc
      globalThis.location = prevLoc
      globalThis.Worker = prevWorker
      globalThis.window = prevWin
      globalThis.fetch = prevFetch
    }
  }
})

test('R7-1/R7-2: createStopStateGuard blocks stale/intervening clears during pending local STOP, unlatches across core_id restart, and clears after failed STOP', async () => {
  const {createStopStateGuard} = await import('../../scaffold/interface/genesis/coordinator-client.mjs')

  // R7-1 real sequence: pending local STOP rejects stale HTTP clear, stale SSE clear, and another tab's stop+clear.
  {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const initTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, initTok), true)
    assert.equal(g.apply(true, {kind: 'server_stop', gen: 1, coreId: 'core-a'}), true)
    const clearTok = g.clearToken()
    states.length = 0
    assert.equal(g.apply(true, {kind: 'local_stop', expectAck: true}), true)
    assert.equal(g.apply(false, {...clearTok, gen: 1, coreId: 'core-a'}), false)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 1, coreId: 'core-a'}), false)
    assert.equal(g.apply(true, {kind: 'server_stop', gen: 2, coreId: 'core-a'}), true)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 2, coreId: 'core-a'}), false)
    assert.equal(g.apply(true, {kind: 'local_stop_ack', gen: 3, coreId: 'core-a'}), true)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 2, coreId: 'core-a'}), false)
    assert.equal(states.includes(false), false)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 3, coreId: 'core-a'}), true)
    assert.equal(states.at(-1), false)
  }

  // R7-1: STOP pressed before first snapshot rejects delayed initial snapshot(false).
  {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const preTok = g.nextSnapshotToken()
    g.apply(true, {kind: 'local_stop', expectAck: true})
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, preTok), false)
    assert.equal(g.apply(true, {kind: 'local_stop_ack', gen: 1, coreId: 'core-a'}), true)
    assert.equal(states.includes(false), false)
  }

  // R7-2: core_id change resets stop floor so restarted core unlatches on poll and explicit clear, while retired core is rejected.
  {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const tok1 = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 2, control_state: {stop_latched: true}}, tok1), true)
    states.length = 0
    const tok2 = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-b', stop_generation: 1, control_state: {stop_latched: false}}, tok2), true)
    assert.deepEqual(states, [false])
    assert.equal(g.apply(true, {kind: 'server_stop', gen: 5, coreId: 'core-a'}), false)
    assert.equal(g.apply(true, {kind: 'server_stop', gen: 2, coreId: 'core-b'}), true)
    const clearTok = g.clearToken()
    assert.equal(g.apply(false, {...clearTok, gen: 0, coreId: 'core-c'}), true)
    assert.equal(states.at(-1), false)
  }

  // R7-2: failed local STOP stays stopped against background polls/SSE but allows explicit Clear.
  {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const tok0 = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, tok0), true)
    states.length = 0
    g.apply(true, {kind: 'local_stop', expectAck: true})
    g.apply(true, {kind: 'local_stop_failed'})
    const pollTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, pollTok), false)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 0, coreId: 'core-a'}), false)
    assert.equal(states.includes(false), false)
    const clearTok = g.clearToken()
    assert.equal(g.apply(false, {...clearTok, gen: 0, coreId: 'core-a'}), true)
    assert.equal(states.at(-1), false)
  }

  // R8-1a: single STOP with SSE stop arriving before HTTP ack accepts matching Clear/SSE/snapshot at gen 1.
  for (const mode of ['clear', 'sse_clear', 'snapshot']) {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const initTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, initTok), true)
    states.length = 0
    assert.equal(g.apply(true, {kind: 'local_stop', expectAck: true}), true)
    assert.equal(g.apply(true, {kind: 'server_stop', gen: 1, coreId: 'core-a'}), true)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 1, coreId: 'core-a'}), false)
    assert.equal(g.apply(true, {kind: 'local_stop_ack', gen: 1, coreId: 'core-a'}), true)
    if (mode === 'clear') {
      const clearTok = g.clearToken()
      assert.equal(g.apply(false, {...clearTok, gen: 1, coreId: 'core-a'}), true)
    } else if (mode === 'sse_clear') {
      assert.equal(g.apply(false, {kind: 'sse_clear', gen: 1, coreId: 'core-a'}), true)
    } else {
      const snapTok = g.nextSnapshotToken()
      assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 1, control_state: {stop_latched: false}}, snapTok), true)
    }
    assert.equal(states.at(-1), false, mode)
  }

  // R8-1b: double STOP with SSE-first and out-of-order acks (2 then 1) rejects stale gen 1 and clears at gen 2.
  {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const initTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, initTok), true)
    states.length = 0
    assert.equal(g.apply(true, {kind: 'local_stop', expectAck: true}), true)
    assert.equal(g.apply(true, {kind: 'local_stop', expectAck: true}), true)
    assert.equal(g.apply(true, {kind: 'server_stop', gen: 1, coreId: 'core-a'}), true)
    assert.equal(g.apply(true, {kind: 'server_stop', gen: 2, coreId: 'core-a'}), true)
    assert.equal(g.apply(true, {kind: 'local_stop_ack', gen: 2, coreId: 'core-a'}), true)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 2, coreId: 'core-a'}), false)
    assert.equal(g.apply(true, {kind: 'local_stop_ack', gen: 1, coreId: 'core-a'}), true)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 1, coreId: 'core-a'}), false)
    assert.equal(states.includes(false), false)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 2, coreId: 'core-a'}), true)
    assert.equal(states.at(-1), false)
  }

  // R8-2: failed local STOP stays latched across core_id restart until explicit Clear.
  {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const initTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, initTok), true)
    states.length = 0
    g.apply(true, {kind: 'local_stop', expectAck: true})
    g.apply(true, {kind: 'local_stop_failed'})
    const restartTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-b', stop_generation: 0, control_state: {stop_latched: false}}, restartTok), false)
    assert.equal(g.apply(false, {kind: 'sse_clear', gen: 0, coreId: 'core-b'}), false)
    assert.equal(states.includes(false), false)
    const clearTok = g.clearToken()
    assert.equal(g.apply(false, {...clearTok, gen: 0, coreId: 'core-b'}), true)
    assert.equal(states.at(-1), false)
  }

  // R8-3: retired-core local_stop_ack while pending acts as failed STOP and allows explicit Clear at gen 0.
  {
    const states = []
    const g = createStopStateGuard(v => states.push(v))
    const initTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-a', stop_generation: 0, control_state: {stop_latched: false}}, initTok), true)
    states.length = 0
    assert.equal(g.apply(true, {kind: 'local_stop', expectAck: true}), true)
    assert.equal(g.observeCore('core-b'), true)
    assert.equal(g.apply(true, {kind: 'local_stop_ack', gen: 1, coreId: 'core-a'}), false)
    const pollTok = g.nextSnapshotToken()
    assert.equal(g.syncSnapshot({core_id: 'core-b', stop_generation: 0, control_state: {stop_latched: false}}, pollTok), false)
    assert.equal(states.includes(false), false)
    const clearTok = g.clearToken()
    assert.equal(g.apply(false, {...clearTok, gen: 0, coreId: 'core-b'}), true)
    assert.equal(states.at(-1), false)
  }
})
