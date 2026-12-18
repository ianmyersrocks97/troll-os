// Focus 4 Lane 4 — Voice & Session Panel + Audio Studio Panel unit tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus4-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { playEarcon, createVoicePanel } from './voice-panel.mjs'
import { createAudioPanel } from './audio-panel.mjs'

// ---- Minimal DOM stub ----
const elements = {}
function textOf(k){
  if (k == null) return ''
  if (typeof k === 'string') return k
  if (typeof k.textContent === 'string') return k.textContent
  return String(k)
}
function makeElement(){
  const node = {
    nodeType: 1, style: {}, className: '', textContent: '', children: [], _children: [],
    onclick: null, onchange: null, value: '', files: null, disabled: false, checked: false,
    options: [], currentTime: 0, duration: 0, playbackRate: 1, src: '', loop: false,
    play(){ return Promise.resolve() }, pause(){}, load(){},
    cloneNode(){ return makeElement() },
    querySelector(){ return null }, querySelectorAll(){ return [] }, getContext(){ return null },
    isConnected: true, parentElement: null, dataset: {}, scrollIntoView(){},
    setAttribute(){}, getAttribute(){ return null },
    addEventListener(){}, remove(){}, focus(){}, blur(){},
  }
  node.append = function(...kids){
    kids.forEach((k) => {
      if (k && typeof k === 'object' && typeof k.nodeType === 'number'){
        node._children.push(k); node.children.push(k)
        node.textContent = node.textContent ? node.textContent + ' ' + textOf(k) : textOf(k)
      } else {
        const t = textOf(k)
        node.textContent = node.textContent ? node.textContent + ' ' + t : t
      }
    })
  }
  node.replaceChildren = function(...kids){
    node._children = []; node.children = []; node.textContent = ''
    node.append(...kids)
  }
  node.click = function(){ if (node.onclick) return node.onclick() }
  Object.defineProperty(node, 'id', {
    set(v){ elements[v] = node; node._id = v },
    get(){ return node._id },
    configurable: true,
  })
  return node
}
const document = {
  createElement(){ return makeElement() },
  getElementById(id){
    if (Object.prototype.hasOwnProperty.call(elements, id)) return elements[id]
    const e = makeElement(); elements[id] = e; return e
  },
}
globalThis.document = document

test('playEarcon: quiet suppression and oscillator invocation', () => {
  let oscCalls = 0
  class FakeOscillator {
    constructor(){ oscCalls += 1 }
    connect(){}
    start(){}
    stop(){}
    frequency = { setValueAtTime(){}, setTargetAtTime(){}, linearRampToValueAtTime(){}, exponentialRampToValueAtTime(){}, value: 0 }
  }
  class FakeGain {
    constructor(){ this.gain = { setValueAtTime(){}, exponentialRampToValueAtTime(){}, value: 0 } }
    connect(){}
  }
  class FakeAudioContext {
    constructor(){ this.currentTime = 0; this.destination = {} }
    createOscillator(){ return new FakeOscillator() }
    createGain(){ return new FakeGain() }
    close(){ return Promise.resolve() }
  }
  const orig = globalThis.AudioContext
  globalThis.AudioContext = FakeAudioContext
  try {
    assert.equal(playEarcon('listening', { quiet: true }), false, 'quiet suppresses earcon')
    assert.equal(oscCalls, 0)
    assert.equal(playEarcon('done'), true, 'done earcon returns true with AudioContext')
    assert.equal(oscCalls, 1, 'oscillator invoked once')
    assert.equal(playEarcon('error'), true)
    assert.equal(oscCalls, 2)
  } finally {
    globalThis.AudioContext = orig
  }
})

test('playEarcon: no AudioContext returns false silently', () => {
  const orig = globalThis.AudioContext
  delete globalThis.AudioContext
  try {
    assert.equal(playEarcon('done'), false, 'no AudioContext returns false')
  } finally {
    globalThis.AudioContext = orig
  }
})

test('barge-in preserves api.state.activeSelection across voice <-> text', async () => {
  const activeSelection = { label: 'Document A', id: 'sel-1' }
  let bargeInArg = null
  let cmdArg = null
  const api = {
    state: { activeSelection },
    coordinator: {
      isLive: () => true,
      voiceStatus: async () => ({ voice_state: 'idle', rotation: 'ACTIVE', solar: 'morning' }),
      voiceBargeIn: async (sel) => { bargeInArg = sel; return { ok: true } },
      sendVoiceCommand: async (text, sel) => { cmdArg = sel; return { ok: true } },
      speakVoice: async () => ({ ok: true }),
      sendVoiceUtterance: async () => ({ ok: true }),
      setVoiceMic: async () => ({ ok: true }),
      setVoiceQuiet: async () => ({ ok: true }),
      harmoniaRotation: async () => ({ rotation: 'ACTIVE' }),
      harmoniaDigest: async () => ({ items: [] }),
      harmoniaWindDown: async () => ({ ok: true }),
      harmoniaIntentReadback: async () => ({ intent: null }),
      harmoniaIntent: async () => ({ ok: true }),
      harmoniaOverride: async () => ({ ok: true }),
    },
  }
  const { panel, handleVoiceEvent, state, refresh } = createVoicePanel(api)
  panel()
  await refresh()
  assert.equal(state.voiceState, 'idle')
  assert.equal(state.rotation, 'ACTIVE')

  // Barge-in stop receives activeSelection and never discards it.
  await document.getElementById('hgVoiceStopBtn').click()
  assert.deepEqual(bargeInArg, activeSelection, 'barge-in received activeSelection')
  assert.deepEqual(api.state.activeSelection, activeSelection, 'activeSelection not discarded by barge-in')

  // Voice command forwards activeSelection without discarding it.
  document.getElementById('hgVoiceCmdInput').value = 'open the pod bay doors'
  await document.getElementById('hgVoiceCmdBtn').click()
  assert.deepEqual(cmdArg, activeSelection, 'voice command forwarded activeSelection')
  assert.deepEqual(api.state.activeSelection, activeSelection, 'activeSelection not discarded by voice command')

  // Voice <-> text transition: selection changes live and is reflected, never discarded.
  api.state.activeSelection = { label: 'Text doc', id: 'sel-2' }
  await refresh()
  assert.equal(document.getElementById('hgVoiceSelectionNote').textContent, 'Text doc', 'selection note reflects text-mode selection')
  assert.deepEqual(api.state.activeSelection, { label: 'Text doc', id: 'sel-2' })

  // handleVoiceEvent updates state without touching activeSelection.
  handleVoiceEvent({ type: 'voice_state', payload: { state: 'listening' } })
  assert.equal(state.voiceState, 'listening')
  assert.deepEqual(api.state.activeSelection, { label: 'Text doc', id: 'sel-2' })
})

test('finite digest ends with End of digest. and is never endless', async () => {
  const api = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      harmoniaDigest: async () => ({ items: [
        { heading: 'Morning', body: 'Light admin' },
        { heading: 'Noon', body: 'Calls' },
        { heading: 'Night', body: 'Wind down' },
      ] }),
    },
  }
  const { panel } = createVoicePanel(api)
  panel()
  await document.getElementById('hgVoiceDigestBtn').click()
  const out = document.getElementById('hgVoiceDigestOut')
  const markers = (out.textContent.match(/End of digest\./g) || [])
  assert.equal(markers.length, 1, 'exactly one end-of-digest marker')
  assert.ok(out.textContent.trimEnd().endsWith('End of digest.'), 'digest ends with end marker')
  assert.ok(out.textContent.includes('Morning'), 'digest items rendered')
})

test('offline file:// graceful degradation never throws', async () => {
  const api = {
    state: { activeSelection: { label: 'Doc' } },
    coordinator: { isLive: () => false },
  }
  const { panel } = createVoicePanel(api)
  panel()
  const offlineIds = [
    'hgMicToggle','hgQuietToggle','hgVoiceStopBtn','hgVoiceCmdBtn','hgVoiceSpeakBtn',
    'hgVoiceIntentStart','hgVoiceIntentReadback','hgVoiceWindDownBtn','hgVoiceNotNowBtn','hgVoiceDigestBtn',
  ]
  for (const id of offlineIds) {
    await document.getElementById(id).click() // must not throw
  }
  await document.getElementById('hgMicToggle').click()
  assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'status says offline')
  await document.getElementById('hgVoiceDigestBtn').click()
  assert.ok(/offline/i.test(document.getElementById('hgVoiceDigestOut').textContent), 'digest says offline')
  await document.getElementById('hgVoiceIntentReadback').click()
  assert.ok(/offline/i.test(document.getElementById('hgVoiceOut').textContent), 'intent says offline')
})

test('audio EDL add_trim -> undo -> render coordinator calls', async () => {
  const calls = []
  const api = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      uploadAudio: async (name, b64) => { calls.push(['uploadAudio', name]); return { ok: true } },
      audioEdl: async (body) => { calls.push(['audioEdl', body]); return { ok: true } },
      audioHum: async () => ({ notes: [{ note: 'C4', confidence: 0.9 }] }),
      audioNarration: async () => ({ cleaned: true, level: 'normal', captions: [] }),
    },
  }
  const { panel } = createAudioPanel(api)
  panel()
  document.getElementById('hgAudioEdlStart').value = '1'
  document.getElementById('hgAudioEdlEnd').value = '3'
  document.getElementById('hgAudioEdlGain').value = '0.5'
  await document.getElementById('hgAudioTrimBtn').click()
  await document.getElementById('hgAudioUndoBtn').click()
  await document.getElementById('hgAudioRenderBtn').click()
  assert.equal(calls.length, 3)
  assert.equal(calls[0][0], 'audioEdl')
  assert.equal(calls[0][1].op, 'trim')
  assert.equal(calls[0][1].start, 1)
  assert.equal(calls[0][1].end, 3)
  assert.equal(calls[0][1].gain, 0.5)
  assert.equal(calls[1][1].op, 'undo')
  assert.equal(calls[2][1].op, 'render')
  assert.deepEqual(calls[2][1].ops, [])
  assert.ok(/No EDL ops yet/.test(document.getElementById('hgAudioEdlOut').textContent), 'EDL empty after undo')
})

test('offline local playback queue is finite and ends with End of queue.', async () => {
  const api = {
    state: { activeSelection: null },
    coordinator: { isLive: () => false },
  }
  const { panel } = createAudioPanel(api)
  panel()
  const fileInput = document.getElementById('hgAudioFileInput')
  fileInput.files = [{ name: 'a.wav', arrayBuffer: async () => new ArrayBuffer(16) }]
  await fileInput.onchange()
  fileInput.files = [{ name: 'b.wav', arrayBuffer: async () => new ArrayBuffer(16) }]
  await fileInput.onchange()
  fileInput.files = [{ name: 'c.mp3', arrayBuffer: async () => new ArrayBuffer(16) }]
  await fileInput.onchange()
  const queueOut = document.getElementById('hgAudioQueueOut')
  const markers = (queueOut.textContent.match(/End of queue\./g) || [])
  assert.equal(markers.length, 1, 'single end-of-queue marker (finite)')
  assert.ok(queueOut.textContent.trimEnd().endsWith('End of queue.'), 'queue ends with end marker')
  assert.ok(queueOut.textContent.includes('a.wav'), 'queued offline file a')
  assert.ok(queueOut.textContent.includes('b.wav'), 'queued offline file b')
  assert.ok(queueOut.textContent.includes('c.mp3'), 'queued offline file c')
  const player = document.getElementById('hgAudioPlayer')
  assert.ok(player.src && player.src.length > 0, 'player src set for offline playback')

  // A-B loop range behavior
  document.getElementById('hgAudioLoopStart').value = '1'
  document.getElementById('hgAudioLoopEnd').value = '3'
  await document.getElementById('hgAudioLoopBtn').click()
  assert.equal(player.loop, true, 'loop enabled for valid A-B range')
  player.currentTime = 3.2
  player.ontimeupdate()
  assert.equal(player.currentTime, 1, 'timeupdate loops back to A-B start')
})

test('audioMime mappings, 64-item eviction revocation, live upload Blob URL & error revocation', async () => {
  const origCreate = URL.createObjectURL
  const origRevoke = URL.revokeObjectURL
  const mimes = []
  const revoked = []
  let seq = 0
  URL.createObjectURL = (blob) => {
    mimes.push(blob.type)
    return 'blob:test-' + (++seq)
  }
  URL.revokeObjectURL = (u) => {
    revoked.push(u)
  }
  try {
    const offlineApi = {
      state: { activeSelection: null },
      coordinator: { isLive: () => false },
    }
    const { panel: offlinePanel } = createAudioPanel(offlineApi)
    offlinePanel()
    const fileInput = document.getElementById('hgAudioFileInput')
    for (const name of ['t.mp3', 't.ogg', 't.aac', 't.flac', 't.m4a', 't.opus', 't.wav']) {
      fileInput.files = [{ name, arrayBuffer: async () => new ArrayBuffer(16) }]
      await fileInput.onchange()
    }
    assert.deepEqual(mimes, [
      'audio/mpeg', 'audio/ogg', 'audio/aac', 'audio/flac', 'audio/mp4', 'audio/opus', 'audio/wav',
    ])

    // 7 + 58 = 65 total uploads -> exceeds 64 cap and evicts blob:test-1 (t.mp3)
    for (let i = 0; i < 58; i++) {
      fileInput.files = [{ name: `evict-${i}.wav`, arrayBuffer: async () => new ArrayBuffer(8) }]
      await fileInput.onchange()
    }
    assert.ok(revoked.includes('blob:test-1'), 'evicted oldest blob URL was revoked')
    const queueText = document.getElementById('hgAudioQueueOut').textContent
    assert.ok(!queueText.includes('t.mp3'), 'evicted first item removed from queue UI')
    assert.ok(queueText.includes('evict-57.wav'), 'newest item kept in queue UI')
    assert.ok(queueText.trimEnd().endsWith('End of queue.'), 'bounded queue keeps finite marker')

    // Live upload creates local playable Blob URL and renders duration
    const liveOkApi = {
      state: { activeSelection: null },
      coordinator: {
        isLive: () => true,
        uploadAudio: async () => ({ ok: true, track: { duration_s: 2.5 } }),
      },
    }
    const { panel: liveOkPanel } = createAudioPanel(liveOkApi)
    liveOkPanel()
    const liveInput = document.getElementById('hgAudioFileInput')
    const livePlayer = document.getElementById('hgAudioPlayer')
    liveInput.files = [{ name: 'live.ogg', arrayBuffer: async () => new ArrayBuffer(16) }]
    await liveInput.onchange()
    assert.equal(mimes.at(-1), 'audio/ogg')
    assert.ok(livePlayer.src.startsWith('blob:test-'), 'live upload sets local playable blob URL')
    const liveQueueText = document.getElementById('hgAudioQueueOut').textContent
    assert.ok(liveQueueText.includes('live.ogg') && liveQueueText.includes('playable · 2.5s'))

    // Live upload failure revokes created Blob URL and leaves player.src untouched
    const liveErrApi = {
      state: { activeSelection: null },
      coordinator: {
        isLive: () => true,
        uploadAudio: async () => { throw new Error('disk full') },
      },
    }
    const { panel: liveErrPanel } = createAudioPanel(liveErrApi)
    liveErrPanel()
    const errInput = document.getElementById('hgAudioFileInput')
    const errPlayer = document.getElementById('hgAudioPlayer')
    errPlayer.src = 'previous.wav'
    const expectedFailedUrl = 'blob:test-' + (seq + 1)
    errInput.files = [{ name: 'fail.mp3', arrayBuffer: async () => new ArrayBuffer(16) }]
    await errInput.onchange()
    assert.ok(revoked.includes(expectedFailedUrl), 'failed live upload revoked created blob URL')
    assert.equal(errPlayer.src, 'previous.wav', 'failed upload left existing player.src intact')
  } finally {
    URL.createObjectURL = origCreate
    URL.revokeObjectURL = origRevoke
  }
})

test('Settings privacy copy accurately reflects local opt-in voice', () => {
  const placesSrc = readFileSync(new URL('./places.mjs', import.meta.url), 'utf8')
  assert.ok(
    placesSrc.includes('No external accounts, background scans or persistent voice uploads. Voice stays local & opt-in; only files you open are read.'),
    'places.mjs Settings contains updated local opt-in voice privacy copy',
  )
  assert.ok(
    !placesSrc.includes('No external accounts, microphone'),
    'stale microphone copy removed from places.mjs',
  )
})
