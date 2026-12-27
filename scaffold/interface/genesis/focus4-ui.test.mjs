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
const audioStatus = async () => ({ok:true, can_mutate:true, profile_generation:3, stop_generation:2})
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
  const order = []
  let bargeInArg = null
  let cmdArg = null
  const api = {
    state: { activeSelection },
    stopLocal(){order.push('clear')},
    coordinator: {
      isLive: () => true,
      voiceStatus: async () => ({ voice_state: 'idle', rotation: 'ACTIVE', solar: 'morning' }),
      voiceBargeIn: async (sel) => { order.push('post'); bargeInArg = sel; return { ok: true } },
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
  assert.deepEqual(order, ['clear','post'])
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
      audioStatus,
      uploadAudio: async (name, b64) => { calls.push(['uploadAudio', name]); return { ok: true, track_id:'audio-test' } },
      audioEdl: async body => {
        calls.push(['audioEdl', body])
        return body.op==='render' ? {ok:true,task_id:'audio-1',output_url:true} : {ok:true}
      },
      audioOutput: async () => new Blob(['audio'], {type:'audio/wav'}),
      audioHum: async () => ({ notes: [{ note: 'C4', confidence: 0.9 }] }),
      audioNarration: async () => ({ cleaned: true, level: 'normal', captions: [] }),
    },
  }
  const { panel } = createAudioPanel(api)
  panel()
  const pick = document.getElementById('hgAudioFileInput')
  pick.files = [{name:'test.wav', arrayBuffer:async()=>new ArrayBuffer(24)}]
  await pick.onchange()
  assert.deepEqual(calls.shift(), ['uploadAudio','test.wav'])
  document.getElementById('hgAudioEdlStart').value = '1'
  document.getElementById('hgAudioEdlEnd').value = '3'
  document.getElementById('hgAudioEdlGain').value = '0.5'
  await document.getElementById('hgAudioTrimBtn').click()
  await document.getElementById('hgAudioUndoBtn').click()
  await document.getElementById('hgAudioRenderBtn').click()
  assert.equal(calls.length, 3)
  assert.equal(calls[0][0], 'audioEdl')
  assert.ok(calls.every(([,body]) => body.profile_generation === 3 && body.stop_generation === 2 && body.track_id === 'audio-test'))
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
        audioStatus,
        uploadAudio: async () => ({ ok: true, track_id:'audio-test', track: { duration_s: 2.5 } }),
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
        audioStatus,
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

test('STOP through audio reads, pending upload and late narration erases private results', async () => {
  const wait = () => {
    let resolve, reject
    const promise = new Promise((r,j) => {resolve=r; reject=j})
    return {promise,resolve,reject}
  }
  const select = (read) => {
    const field = document.getElementById('hgAudioFileInput')
    field.files = [{name:'Private.wav',size:16,arrayBuffer:read}]
    return field.onchange()
  }
  const uploads = [], read = wait(), started = wait(), transfer = wait(), transferred = wait()
  const narration = wait(), cleaning = wait()
  const coord = {
    isLive:()=>true, audioStatus,
    uploadAudio:async (name,data,guard) => {
      assert.deepEqual(guard,{profile_generation:3,stop_generation:2})
      uploads.push(name)
      if (uploads.length === 1) { transferred.resolve(); return transfer.promise }
      return {ok:true,track_id:'track-2'}
    },
    audioNarration:async () => {cleaning.resolve(); return narration.promise},
    audioHum:async () => ({notes:[{note:'C4'}]}),
  }
  const api = createAudioPanel({coordinator:coord})
  api.panel()
  const early = select(() => {started.resolve(); return read.promise})
  await started.promise
  api.reset()
  read.resolve(new ArrayBuffer(16))
  await early
  assert.equal(uploads.length,0)

  const mid = select(async()=>new ArrayBuffer(16))
  await transferred.promise
  api.reset()
  transfer.resolve({ok:true,track_id:'track-1'})
  await mid
  assert.equal(elements.hgAudioPlayer.src,'')
  assert.equal(elements.hgAudioQueueOut.textContent,'')
  await select(async()=>new ArrayBuffer(16))
  const url = elements.hgAudioPlayer.src
  assert.match(url,/^blob:/)
  await elements.hgAudioHumBtn.click()
  assert.match(elements.hgAudioHumOut.textContent,/C4/)
  const late = elements.hgAudioNarrationBtn.click()
  await cleaning.promise
  elements.hgAudioLoopStart.value = '7'
  api.reset()
  elements.notice.textContent = 'Another profile'
  narration.reject(Error('Private.wav'))
  await late
  for (const id of ['hgAudioQueueOut','hgAudioHumOut','hgAudioEdlOut','hgAudioNarrationOut','hgAudioResultOut']) {
    assert.equal(elements[id].textContent,'')
  }
  assert.equal(elements.hgAudioLoopStart.value,'')
  assert.equal(elements.hgAudioPlayer.src,'')
  assert.equal(elements.notice.textContent,'Another profile')
  await assert.rejects(()=>fetch(url))
})

test('guest audio and a changed profile between status reads never publish a recording', async () => {
  let generation = 7, guest = true, reads = 0
  const api = createAudioPanel({coordinator:{
    isLive:()=>true,
    audioStatus:async()=>({can_mutate:!guest,profile_generation:generation,stop_generation:0}),
    uploadAudio:async()=>{generation++;return {track_id:'old'}},
  }})
  api.panel()
  const input = elements.hgAudioFileInput
  input.files = [{name:'private.wav',arrayBuffer:async()=>{reads++;return new ArrayBuffer(64)}}]
  await input.onchange()
  assert.equal(reads,0)
  guest = false
  await input.onchange()
  assert.equal(reads,1)
  assert.equal(elements.hgAudioQueueOut.textContent,'')
  assert.equal(elements.hgAudioPlayer.src,'')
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

test('Audio Studio revokes old copies on edit, undo, failed render and lost profile access', async () => {
  let error = null, denied = false
  const produced = {ok:true, cleaned:true, output_url:true, task_id:'audio-2', srt:'Private text'}
  const coordinator = {
    isLive:()=>true, audioStatus,
    uploadAudio:async()=>({ok:true,track_id:'track-1'}),
    audioHum:async()=>({notes:[{note:'C4'}]}),
    audioEdl:async body=>{
      if (body.op !== 'render') return {ok:true}
      if (denied) throw Object.assign(Error('Unavailable'), {status:503})
      return produced
    },
    audioNarration:async()=>produced,
    audioOutput:async()=>{
      if(error)throw error
      return new Blob(['private'],{type:'audio/wav'})
    },
  }
  const api=createAudioPanel({coordinator})
  api.panel()
  const picker=elements.hgAudioFileInput, player=elements.hgAudioPlayer
  picker.files=[{name:'Personal.wav',arrayBuffer:async()=>new ArrayBuffer(10)}]
  await picker.onchange()
  const source=player.src
  const render=async()=>{
    error=null;denied=false
    await elements.hgAudioRenderBtn.click()
    assert.match(elements.hgAudioResultOut.textContent,/Save the working copy/)
    assert.notEqual(player.src,source)
    return player.src
  }
  const stale=async url=>{
    assert.equal(elements.hgAudioResultOut.textContent,'')
    assert.equal(elements.hgAudioNarrationOut.textContent,'')
    assert.doesNotMatch(elements.hgAudioEdlOut.textContent,/Rendered/)
    assert.equal(player.src,source)
    await assert.rejects(()=>fetch(url))
  }
  let old=await render()
  await elements.hgAudioTrimBtn.click()
  await stale(old)
  old=await render()
  await elements.hgAudioUndoBtn.click()
  await stale(old)
  old=await render()
  denied=true
  await elements.hgAudioRenderBtn.click()
  await stale(old)
  old=await render()
  error=Error('Invalid checksum')
  await elements.hgAudioNarrationBtn.click()
  await stale(old)
  old=await render()
  await elements.hgAudioHumBtn.click()
  assert.match(elements.hgAudioHumOut.textContent,/C4/)
  error=Object.assign(Error('Not found'), {status:404})
  await elements.hgAudioRenderBtn.click()
  assert.equal(player.src,'')
  for(const id of ['hgAudioQueueOut','hgAudioHumOut','hgAudioEdlOut','hgAudioNarrationOut','hgAudioResultOut']){
    assert.equal(elements[id].textContent,'')
  }
  await assert.rejects(()=>fetch(old))
  await assert.rejects(()=>fetch(source))
})

test('Barge-in clears local sessions synchronously while disconnected', () => {
  let stopped=false
  const {panel}=createVoicePanel({state:{},coordinator:{isLive:()=>false},stopLocal(){stopped=true}})
  panel()
  elements.hgVoiceStopBtn.click()
  assert.equal(stopped,true)
})
