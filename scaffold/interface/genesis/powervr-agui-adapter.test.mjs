// Charter: v4 §4 3.5, 5.2, B14, X28, 3B offline.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {
  AGUI_PROTOCOL,
  ORB_STATES,
  applyAgUiEvent,
  bindContextRecovery,
  connectAgUiStream,
  createInitialAgUiState,
  createVisibilityPacer,
  detectGpuGuardrails,
} from './powervr-agui-adapter.mjs'

function makeEventTarget() {
  const map = new Map()
  return {
    addEventListener(type, fn) {
      if (!map.has(type)) map.set(type, new Set())
      map.get(type).add(fn)
    },
    removeEventListener(type, fn) {
      map.get(type)?.delete(fn)
    },
    dispatch(type, event = {}) {
      for (const fn of [...(map.get(type) ?? [])]) fn(event)
    },
    listenerCount(type) {
      return map.get(type)?.size ?? 0
    },
  }
}

test('detectGpuGuardrails flags PowerVR / DXT-48-1536 / Imagination and preserves safe defaults otherwise', () => {
  for (const renderer of [
    'PowerVR Rogue GE8320',
    'Imagination Technologies PowerVR B-Series DXT-48-1536',
    'IMG DXT-48-1536 OpenGL ES 3.2',
    'Imagination GPU',
  ]) {
    const g = detectGpuGuardrails(renderer)
    assert.equal(g.isPowerVR, true)
    assert.equal(g.disableShadowMaps, true)
    assert.equal(g.disableCopyBufferSubData, true)
    assert.equal(g.webGpuAllowed, false)
    assert.equal(g.poseFpsCap, 10)
  }

  // Unknown / missing renderer: conservative guardrails, flagged unknownRenderer
  for (const renderer of ['', '   ', null, undefined, 42]) {
    const g = detectGpuGuardrails(renderer)
    assert.equal(g.isPowerVR, false)
    assert.equal(g.unknownRenderer, true)
    assert.equal(g.disableShadowMaps, true)
    assert.equal(g.disableCopyBufferSubData, true)
    assert.equal(g.webGpuAllowed, false)
    assert.equal(g.poseFpsCap, 10)
  }

  for (const renderer of ['ANGLE (NVIDIA GeForce RTX 4090)', 'AMD Radeon RX 7900']) {
    const g = detectGpuGuardrails(renderer)
    assert.equal(g.isPowerVR, false)
    assert.equal(g.unknownRenderer, false)
    assert.equal(g.disableShadowMaps, false)
    assert.equal(g.disableCopyBufferSubData, false)
    assert.equal(g.webGpuAllowed, true)
    assert.equal(g.poseFpsCap, 30)
  }
})

test('bindContextRecovery prevents default on webglcontextlost, fires callbacks, and cleans up via unbind', () => {
  const canvas = makeEventTarget()
  const events = []
  let prevented = false

  const unbind = bindContextRecovery(canvas, {
    onLost: e => events.push(['lost', e]),
    onRestored: e => events.push(['restored', e]),
  })

  assert.equal(canvas.listenerCount('webglcontextlost'), 1)
  assert.equal(canvas.listenerCount('webglcontextrestored'), 1)

  const lostEvt = {preventDefault() { prevented = true }}
  canvas.dispatch('webglcontextlost', lostEvt)
  assert.equal(prevented, true)
  assert.equal(events.length, 1)
  assert.equal(events[0][0], 'lost')

  const restoredEvt = {type: 'webglcontextrestored'}
  canvas.dispatch('webglcontextrestored', restoredEvt)
  assert.equal(events.length, 2)
  assert.equal(events[1][0], 'restored')

  unbind()
  unbind() // idempotent
  assert.equal(canvas.listenerCount('webglcontextlost'), 0)
  assert.equal(canvas.listenerCount('webglcontextrestored'), 0)

  canvas.dispatch('webglcontextlost', {preventDefault() { throw Error('should not be called after unbind') }})
  assert.equal(events.length, 2)
})

test('createVisibilityPacer pauses GPU frames when hidden, tracks prefers-reduced-motion, and destroys cleanly', () => {
  const doc = Object.assign(makeEventTarget(), {hidden: false})
  const mql = Object.assign(makeEventTarget(), {matches: false})
  const matchMedia = query => {
    assert.equal(query, '(prefers-reduced-motion: reduce)')
    return mql
  }

  const seen = []
  const pacer = createVisibilityPacer(doc, s => seen.push(s), {matchMedia})

  assert.deepEqual(pacer.getState(), {hidden: false, paused: false, reducedMotion: false, maxFps: 60})

  // Tab hidden -> zero GPU frames
  doc.hidden = true
  doc.dispatch('visibilitychange')
  assert.deepEqual(pacer.getState(), {hidden: true, paused: true, reducedMotion: false, maxFps: 0})
  assert.equal(seen.length, 1)

  // Reduced motion enabled while hidden -> stays paused at 0 fps
  mql.matches = true
  mql.dispatch('change')
  assert.deepEqual(pacer.getState(), {hidden: true, paused: true, reducedMotion: true, maxFps: 0})
  assert.equal(seen.length, 2)

  // Tab visible with reduced motion -> resumes at reduced motion cap
  doc.hidden = false
  doc.dispatch('visibilitychange')
  assert.deepEqual(pacer.getState(), {hidden: false, paused: false, reducedMotion: true, maxFps: 15})
  assert.equal(seen.length, 3)

  pacer.destroy()
  pacer.destroy() // idempotent
  assert.equal(doc.listenerCount('visibilitychange'), 0)
  assert.equal(mql.listenerCount('change'), 0)

  doc.hidden = true
  doc.dispatch('visibilitychange')
  assert.equal(seen.length, 3)
})

test('applyAgUiEvent validates ag-ui/1.0, <=7 ORB_STATES, stale seq rejection, and STATE_SNAPSHOT resync', () => {
  assert.ok(ORB_STATES.length <= 7, 'B14: at most 7 Orb states')
  assert.equal(AGUI_PROTOCOL, 'ag-ui/1.0')

  let st = createInitialAgUiState()
  assert.equal(st.orbState, 'idle')
  assert.equal(st.seq, 0)

  // Valid incremental event
  st = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 1,
    type: 'STATE_DELTA',
    orb_state: 'listening',
    outcome: null,
    ts_utc: '2026-12-18T12:00:00Z',
    payload: {source_event: 'avsr.lock'},
  })
  assert.equal(st.applied, true)
  assert.equal(st.orbState, 'listening')
  assert.equal(st.seq, 1)

  // Stale / duplicate / out-of-order seq ignored without mutating state
  const dup = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 1,
    type: 'STATE_DELTA',
    orb_state: 'working',
    outcome: null,
  })
  assert.equal(dup.applied, false)
  assert.equal(dup.ignoredReason, 'stale_seq')
  assert.equal(dup.orbState, 'listening')
  assert.equal(dup.seq, 1)

  const older = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 0,
    type: 'STATE_DELTA',
    orb_state: 'idle',
    outcome: null,
  })
  assert.equal(older.applied, false)
  assert.equal(older.ignoredReason, 'stale_seq')

  // Reject wrong protocol
  const badProto = applyAgUiEvent(st, {
    protocol: 'ag-ui/2.0',
    seq: 2,
    type: 'STATE_DELTA',
    orb_state: 'working',
    outcome: null,
  })
  assert.equal(badProto.applied, false)
  assert.equal(badProto.ignoredReason, 'invalid_protocol')

  // Reject unknown 8th Orb state
  const badOrb = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 2,
    type: 'STATE_DELTA',
    orb_state: 'celebrating',
    outcome: null,
  })
  assert.equal(badOrb.applied, false)
  assert.equal(badOrb.ignoredReason, 'invalid_orb_state')

  // Reject terminal without done|error outcome
  const badTerminal = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 2,
    type: 'RUN_FINISHED',
    orb_state: 'terminal',
    outcome: null,
  })
  assert.equal(badTerminal.applied, false)
  assert.equal(badTerminal.ignoredReason, 'invalid_terminal_outcome')

  // Accept valid terminal done
  st = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 5,
    type: 'RUN_FINISHED',
    orb_state: 'terminal',
    outcome: 'done',
    payload: {task_id: 't42'},
  })
  assert.equal(st.applied, true)
  assert.equal(st.orbState, 'terminal')
  assert.equal(st.outcome, 'done')
  assert.equal(st.seq, 5)

  // STATE_SNAPSHOT with a LOWER seq than current state must be rejected (no rollback)
  const rollback = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 2,
    type: 'STATE_SNAPSHOT',
    orb_state: 'needs-you',
    outcome: null,
  })
  assert.equal(rollback.applied, false)
  assert.equal(rollback.ignoredReason, 'stale_snapshot')
  assert.equal(rollback.seq, 5)
  assert.equal(rollback.orbState, 'terminal')

  // STATE_SNAPSHOT authoritatively resyncs at an equal or newer seq
  const snap = applyAgUiEvent(st, {
    protocol: 'ag-ui/1.0',
    seq: 5,
    type: 'STATE_SNAPSHOT',
    orb_state: 'needs-you',
    outcome: null,
    payload: {resync_reason: 'buffer_evicted'},
  })
  assert.equal(snap.applied, true)
  assert.equal(snap.orbState, 'needs-you')
  assert.equal(snap.outcome, null)
  assert.equal(snap.seq, 5)
  assert.equal(snap.resyncCount, 1)
})

function flushMicrotasks() {
  return new Promise(resolve => queueMicrotask(() => queueMicrotask(resolve)))
}

test('connectAgUiStream stays completely dormant when coordinator is offline or absent', () => {
  let snapCalls = 0
  let sseCalls = 0
  const offlineCoord = {
    isLive: () => false,
    aguiSnapshot: async () => { snapCalls++; return {} },
    connectAgUiEvents: () => { sseCalls++; return () => {} },
  }

  const seen = []
  const stream = connectAgUiStream(offlineCoord, {onState: s => seen.push(s)})
  assert.equal(snapCalls, 0, 'aguiSnapshot must not be called offline')
  assert.equal(sseCalls, 0, 'connectAgUiEvents must not be called offline')
  assert.equal(stream.getState().orbState, 'idle')
  assert.equal(stream.getState().seq, 0)

  // Null coordinator also stays dormant
  const nullStream = connectAgUiStream(null)
  assert.equal(nullStream.getState().orbState, 'idle')
  nullStream.close()
  nullStream.close() // idempotent

  // Idempotent close on dormant stream
  stream.close()
  stream.close()
  const afterClose = stream.apply({
    protocol: AGUI_PROTOCOL,
    seq: 1,
    type: 'STATE_DELTA',
    orb_state: 'listening',
    outcome: null,
  })
  assert.equal(afterClose.applied, false)
  assert.equal(afterClose.ignoredReason, 'closed')
  assert.equal(seen.length, 0)
})

test('connectAgUiStream bootstraps from snapshot, advances via SSE, resyncs via lastSeq, and rejects stale seq', async () => {
  const calls = []
  let sseEmit = null
  let sseOpts = null
  let unsubCount = 0

  const coord = {
    isLive: () => true,
    aguiSnapshot: async () => {
      calls.push('aguiSnapshot')
      return {
        protocol: AGUI_PROTOCOL,
        seq: 3,
        type: 'STATE_SNAPSHOT',
        orb_state: 'thinking',
        outcome: null,
        ts_utc: '2026-12-18T12:00:00Z',
        payload: {last_seq: 3},
      }
    },
    connectAgUiEvents: (onEvent, opts) => {
      calls.push(['connectAgUiEvents', opts.lastSeq(), opts.reconnectMs])
      sseEmit = onEvent
      sseOpts = opts
      return () => { unsubCount++ }
    },
  }

  const states = []
  const stream = connectAgUiStream(coord, {
    reconnectMs: 1500,
    onState: (st, ev) => states.push({seq: st.seq, orbState: st.orbState, type: ev.type, resyncCount: st.resyncCount}),
  })

  await flushMicrotasks()

  // Snapshot applied before SSE subscription, so initial lastSeq() === 3
  assert.deepEqual(calls, ['aguiSnapshot', ['connectAgUiEvents', 3, 1500]])
  assert.equal(stream.getState().seq, 3)
  assert.equal(stream.getState().orbState, 'thinking')
  assert.equal(stream.getState().resyncCount, 1)
  assert.equal(states.length, 1)

  // Live SSE incremental advance
  sseEmit({
    protocol: AGUI_PROTOCOL,
    seq: 4,
    type: 'RUN_STARTED',
    orb_state: 'working',
    outcome: null,
    payload: {task_id: 't1'},
  })
  assert.equal(stream.getState().seq, 4)
  assert.equal(stream.getState().orbState, 'working')
  assert.equal(sseOpts.lastSeq(), 4, 'lastSeq() tracks latest sequence for reconnect')
  assert.equal(states.length, 2)

  // Stale / duplicate seq rejected without firing onState or mutating state
  sseEmit({
    protocol: AGUI_PROTOCOL,
    seq: 4,
    type: 'STATE_DELTA',
    orb_state: 'idle',
    outcome: null,
  })
  sseEmit({
    protocol: AGUI_PROTOCOL,
    seq: 2,
    type: 'STATE_DELTA',
    orb_state: 'blocked',
    outcome: null,
  })
  sseEmit({
    protocol: AGUI_PROTOCOL,
    seq: 3,
    type: 'STATE_SNAPSHOT',
    orb_state: 'idle',
    outcome: null,
  })
  assert.equal(stream.getState().seq, 4)
  assert.equal(stream.getState().orbState, 'working')
  assert.equal(states.length, 2, 'stale/rollback events do not fire onState')

  // Simulate reconnect resync: transport reads lastSeq() === 4 and receives evicted STATE_SNAPSHOT at seq 10
  assert.equal(sseOpts.lastSeq(), 4)
  sseEmit({
    protocol: AGUI_PROTOCOL,
    seq: 10,
    type: 'STATE_SNAPSHOT',
    orb_state: 'needs-you',
    outcome: null,
    payload: {resync_reason: 'buffer_evicted'},
  })
  assert.equal(stream.getState().seq, 10)
  assert.equal(stream.getState().orbState, 'needs-you')
  assert.equal(stream.getState().resyncCount, 2)
  assert.equal(sseOpts.lastSeq(), 10)
  assert.equal(states.length, 3)

  // Clean idempotent close ignores subsequent SSE deliveries
  stream.close()
  stream.close()
  assert.equal(unsubCount, 1, 'unsubscribe called exactly once')

  sseEmit({
    protocol: AGUI_PROTOCOL,
    seq: 11,
    type: 'RUN_FINISHED',
    orb_state: 'terminal',
    outcome: 'done',
  })
  assert.equal(stream.getState().seq, 10, 'post-close SSE event ignored')
  assert.equal(states.length, 3)
})

test('connectAgUiStream protects against post-close async snapshot resolution and rejection', async () => {
  // Case 1: close() before snapshot resolves
  let resolveSnap
  let sseStarted = false
  const seen = []
  const errors = []

  const coord1 = {
    isLive: () => true,
    aguiSnapshot: () => new Promise(r => { resolveSnap = r }),
    connectAgUiEvents: () => { sseStarted = true; return () => {} },
  }

  const s1 = connectAgUiStream(coord1, {
    onState: st => seen.push(st),
    onError: err => errors.push(err),
  })
  s1.close()

  resolveSnap({
    protocol: AGUI_PROTOCOL,
    seq: 7,
    type: 'STATE_SNAPSHOT',
    orb_state: 'working',
    outcome: null,
  })
  await flushMicrotasks()

  assert.equal(s1.getState().seq, 0, 'late snapshot resolution ignored after close')
  assert.equal(s1.getState().orbState, 'idle')
  assert.equal(seen.length, 0, 'onState not invoked after close')
  assert.equal(sseStarted, false, 'connectAgUiEvents never invoked after close')
  assert.equal(errors.length, 0)

  // Case 2: close() before snapshot rejects
  let rejectSnap
  let sseStarted2 = false
  const errors2 = []
  const coord2 = {
    isLive: () => true,
    aguiSnapshot: () => new Promise((_, rej) => { rejectSnap = rej }),
    connectAgUiEvents: () => { sseStarted2 = true; return () => {} },
  }

  const s2 = connectAgUiStream(coord2, {onError: err => errors2.push(err)})
  s2.close()
  rejectSnap(new Error('network reset'))
  await flushMicrotasks()

  assert.equal(errors2.length, 0, 'late snapshot rejection ignored after close')
  assert.equal(sseStarted2, false, 'connectAgUiEvents not started after close')
})

test('connectAgUiStream forwards snapshot and SSE errors while open and still subscribes cleanly', async () => {
  const errors = []
  let sseOpts = null
  let sseEmit = null
  const coord = {
    isLive: () => true,
    aguiSnapshot: async () => { throw new Error('snapshot timeout') },
    connectAgUiEvents: (onEvent, opts) => {
      sseEmit = onEvent
      sseOpts = opts
      return () => {}
    },
  }

  const stream = connectAgUiStream(coord, {
    onError: err => errors.push(err.message),
  })
  await flushMicrotasks()

  assert.deepEqual(errors, ['snapshot timeout'])
  assert.ok(sseEmit, 'still subscribes to SSE after initial snapshot error')
  assert.equal(sseOpts.lastSeq(), 0)

  sseOpts.onError(new Error('sse hiccup'))
  assert.deepEqual(errors, ['snapshot timeout', 'sse hiccup'])

  sseEmit({
    protocol: AGUI_PROTOCOL,
    seq: 1,
    type: 'STATE_DELTA',
    orb_state: 'listening',
    outcome: null,
  })
  assert.equal(stream.getState().orbState, 'listening')
  assert.equal(stream.getState().seq, 1)

  // Post-close SSE error also ignored
  stream.close()
  sseOpts.onError(new Error('post-close error'))
  assert.deepEqual(errors, ['snapshot timeout', 'sse hiccup'])
})
