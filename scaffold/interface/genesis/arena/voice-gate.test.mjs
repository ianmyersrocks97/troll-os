import assert from 'node:assert/strict'
import test from 'node:test'
import {createEar} from './senses.mjs'

const ready = (generation = '4.2.7') => ({
  ok: true, voice_ready: true, speech_input: {ready: true, engine: 'windows-speech-en-us', generation},
})
const vocabulary = () => ['nova']

// No physical audio APIs. Exercise the real gate and its request and teardown paths.
function harness(t, overrides = {}) {
  const calls = {mic: 0, stopped: 0, closed: 0, requests: [], heard: [], errors: []}
  const globals = {
    navigator: {mediaDevices: {getUserMedia: async () => {
      calls.mic++
      return {getTracks: () => [{stop() { calls.stopped++ }}]}
    }}},
    AudioContext: class {
      audioWorklet = {addModule: async () => {}}
      createMediaStreamSource() { return {connect() {}} }
      close() { calls.closed++ }
    },
    AudioWorkletNode: class {
      constructor() { calls.port = this.port = {} }
    },
  }
  for (const [name, value] of Object.entries(globals)) {
    const prior = Object.getOwnPropertyDescriptor(globalThis, name)
    Object.defineProperty(globalThis, name, {value, configurable: true})
    t.after(() => { if (prior) Object.defineProperty(globalThis, name, prior); else delete globalThis[name] })
  }
  const ear = createEar({
    health: async () => ready(),
    send: async (body, signal) => { calls.requests.push({body, signal}); return {ok: true, words: ['nova']} },
    onWords: words => calls.heard.push(...words), onError: err => calls.errors.push(err),
    onStop: () => ear.stop(), ...overrides,
  })
  t.after(() => ear.stop())
  const phrase = () => {
    for (let i = 0; i < 11; ++i) calls.port.onmessage({data: new Float32Array(1024).fill(i < 4 ? .4 : 0)})
  }
  return {ear, calls, phrase}
}

test('Debian, unavailable, malformed and unverified health never request a microphone', async t => {
  let response
  const {ear, calls} = harness(t, {health: async () => response})
  for (response of [
    undefined, {}, {...ready(), ok: false}, {...ready(), voice_ready: false},
    {...ready(), speech_input: {...ready().speech_input, engine: 'debian-pocketsphinx-en-us'}},
    {...ready(), speech_input: {...ready().speech_input, engine: 'windows'}},
    {...ready(), speech_input: {...ready().speech_input, ready: false}},
    ready(0), ready(null), ready('1.2'), ready('1.2.3x'),
  ]) await assert.rejects(ear.start(vocabulary), /unavailable/)
  assert.equal(calls.mic, 0)
  assert.equal(ear.on, false)
})

test('closing while health is pending prevents late microphone access', async t => {
  let resolve
  const {ear, calls} = harness(t, {health: () => new Promise(done => { resolve = done })})
  const pending = ear.start(vocabulary)
  ear.stop()
  resolve(ready())
  assert.equal(await pending, false)
  assert.equal(calls.mic, 0)
})

test('changed generation across a browser permission prompt discards the track before capture', async t => {
  let epoch = 0
  const {ear, calls} = harness(t, {health: async () => ready('4.2.' + (++epoch))})
  await assert.rejects(ear.start(vocabulary), /changed/)
  assert.equal(calls.stopped, 1)
  assert.equal(calls.port, undefined)
  assert.equal(ear.on, false)
})

test('admitted Windows session sends its original generation and closes on stop', async t => {
  const {ear, calls, phrase} = harness(t)
  assert.equal(await ear.start(vocabulary), true)
  phrase()
  await new Promise(setImmediate)
  assert.equal(calls.requests.length, 1)
  const {body, signal} = calls.requests[0]
  assert.equal(body.generation, '4.2.7')
  assert.equal(body.sample_rate, 16000)
  assert.deepEqual(body.vocabulary, vocabulary())
  assert.deepEqual(calls.heard, ['nova'])
  assert.equal(signal.aborted, false)
  ear.stop()
  assert.equal(signal.aborted, true)
  assert.equal(calls.stopped, 1)
  assert.equal(calls.closed, 1)
  phrase()
  assert.equal(calls.requests.length, 1)
})

test('an in-flight chant is aborted and its late result ignored', async t => {
  let resolve, signal
  const {ear, calls, phrase} = harness(t, {
    send: (_, s) => { signal = s; return new Promise(done => { resolve = done }) },
  })
  await ear.start(vocabulary)
  phrase()
  ear.stop()
  assert.equal(signal.aborted, true)
  resolve({ok: true, words: ['nova']})
  await new Promise(setImmediate)
  assert.deepEqual(calls.heard, [])
})

test('transcription errors stop recording immediately', async t => {
  const {ear, calls, phrase} = harness(t, {send: async () => { throw Error('Denied') }})
  await ear.start(vocabulary)
  phrase()
  await new Promise(setImmediate)
  assert.equal(ear.on, false)
  assert.equal(calls.stopped, 1)
  assert.equal(calls.errors[0].message, 'Denied')
  assert.deepEqual(calls.heard, [])
})
