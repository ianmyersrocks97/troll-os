// Camera and microphone. Both stay shut until he switches them on, and both can be shut at any moment.
// Camera: 21 points per hand leave this file, never a picture. Microphone: short clips go to the speech model on this computer only.
import {createCamera, NOT_INSTALLED} from '../spatial/input-camera.mjs'
import {createHands} from './gesture.mjs'

const bytesOf = id => { const t = document.getElementById(id); return t ? Uint8Array.from(atob(t.innerHTML), c => c.charCodeAt(0)) : null }
let urls = null
function handFiles() {
  if (urls) return urls
  const [module, loader, wasm, hand, pose] = ['mp-module', 'mp-loader', 'mp-wasm', 'mp-hand', 'mp-pose'].map(bytesOf)
  if (!module || !loader || !wasm || !hand || !pose) return null
  const url = (b, type) => URL.createObjectURL(new Blob([b], {type}))
  return urls = {module: url(module, 'text/javascript'), loader: url(loader, 'text/javascript'), wasm: url(wasm, 'application/wasm'), hand: url(hand, 'application/octet-stream'), pose: url(pose, 'application/octet-stream')}
}

/** onFrame(frame) hears a hand pose about 20 times a second while the camera is on; onPoints gets the raw points for the little preview.
 *  start('pose') watches the body instead and tells onBody(points, ms). One at a time: each costs a model. */
export function createHandCamera({onFrame, onPoints, onBody}) {
  let hands = createHands(), camera = null
  const stream = {push(sensor, _type, {hands: found, aspect, points}) {
    if (sensor === 'pose') { onPoints?.([points.slice(11, 25).map(([x, y]) => [1 - x, y])]); onBody?.(points.map(([x, y, z, visibility]) => ({x, y, z, visibility})), performance.now()); return }
    // Mirrored, and with both directions in the same measure, or a wide picture would bend every pose.
    const list = found.map(h => h.map(([x, y, z]) => ({x: 1 - x, y: y / aspect, z})))
    onPoints?.(found.map(h => h.map(([x, y]) => [1 - x, y])))
    const frame = hands.read(list, performance.now())
    onFrame({...frame, aim: {...frame.aim, y: Math.min(1, frame.aim.y * aspect)}})
  }}
  return {
    get installed() { return !!document.getElementById('mp-hand') },
    async start(what = 'hand') {
      const f = handFiles()
      if (!f) return {ok: false, error: NOT_INSTALLED}
      if (!navigator.mediaDevices?.getUserMedia) return {ok: false, error: 'This browser gives no camera to this page'}
      camera ??= createCamera({stream, assets: {module: f.module, wasm: 'embedded', hand: f.hand, pose: f.pose}, deps: {
        importModule: async url => { const vision = await import(/* @vite-ignore */ url); return {HandLandmarker: vision.HandLandmarker, PoseLandmarker: vision.PoseLandmarker, FilesetResolver: {forVisionTasks: async () => ({wasmLoaderPath: f.loader, wasmBinaryPath: f.wasm})}} }}})
      hands = createHands()
      camera.stopAll()
      return camera.enable(what)
    },
    stop() { camera?.stopAll(); onPoints?.([]) },
  }
}

const RATE = 16000
import {wav} from '../speech-codec.mjs'
export {wav}
/** Cuts speech out of the stream: starts on sound, ends after a short silence, never longer than four seconds. */
export function createGate({floor = .012, hold = .35, longest = 4, rate = RATE, onPhrase}) {
  let talk = [], quiet = 0, live = false, before = []
  return block => {
    let sum = 0
    for (const s of block) sum += s * s
    const loud = Math.sqrt(sum / block.length) > floor
    if (!live) { before.push(block); if (before.length > 4) before.shift(); if (loud) { live = true; talk = before; before = []; quiet = 0 } return }
    talk.push(block)
    quiet = loud ? 0 : quiet + block.length / rate
    const n = talk.reduce((a, b) => a + b.length, 0)
    if (quiet < hold && n < longest * rate) return
    live = false
    const all = new Float32Array(n)
    let o = 0
    for (const b of talk) { all.set(b, o); o += b.length }
    talk = []
    if (n - quiet * rate > .15 * rate) onPhrase(all)
  }
}
function chantGeneration(reply) {
  const input = reply?.speech_input
  // Debian speech is approved for editable dictation only. Never request a mic
  // if the authenticated Coordinator cannot establish a supported session.
  if (reply?.ok !== true || reply.voice_ready !== true || input?.ready !== true ||
      input.engine !== 'windows-speech-en-us' || typeof input.generation !== 'string' ||
      !/^\d{1,18}\.\d{1,18}\.\d{1,18}$/.test(input.generation)) {
    throw Error('Voice spells are unavailable here. Type the word instead.')
  }
  return input.generation
}

export function createEar({health, send, onWords, onStop, onError}) {
  let media = null, ctx = null, current = null, starting = 0
  const api = {
    get on() { return !!media },
    async start(vocabulary) {
      api.stop()
      const mine = starting
      current = new AbortController()
      const {signal} = current
      const generation = chantGeneration(await health(signal))
      if (mine !== starting) return false
      const got = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true}})
      if (mine !== starting) { got.getTracks().forEach(t => t.stop()); return false }
      media = got
      try {
        // The browser permission prompt may have stayed open across a profile change.
        if (chantGeneration(await health(signal)) !== generation) throw Error('The speech session changed.')
      } catch (error) {
        if (mine === starting) api.stop()
        throw error
      }
      if (mine !== starting) return false
      ctx = new AudioContext({sampleRate: RATE})
      const url = URL.createObjectURL(new Blob(['registerProcessor("ear",class extends AudioWorkletProcessor{constructor(){super();this.b=new Float32Array(1024);this.n=0}process([[c]]){if(c)for(const s of c){this.b[this.n++]=s;if(this.n===1024){this.port.postMessage(this.b.slice());this.n=0}}return true}})'], {type: 'text/javascript'}))
      try { await ctx.audioWorklet.addModule(url) } finally { URL.revokeObjectURL(url) }
      if (mine !== starting) return false
      let busy = false
      const node = new AudioWorkletNode(ctx, 'ear', {numberOfOutputs: 0}), gate = createGate({onPhrase: async samples => {
        if (busy || mine !== starting) return
        busy = true
        const spoken = performance.now()
        try {
          const bytes = wav(samples)
          let text = ''
          for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192))
          const heard = await send({audio_b64: btoa(text), sample_rate: RATE, vocabulary: vocabulary(), generation}, signal)
          if (mine !== starting) return                          // switched off while it was being understood
          if (heard?.ok !== true || !Array.isArray(heard.words)) throw Error('Invalid speech reply.')
          if (heard.stop) onStop(); else if (heard.words?.length) onWords(heard.words, spoken)
        } catch (e) { if (mine === starting) { api.stop(); onError(e) } } finally { busy = false }
      }})
      node.port.onmessage = e => gate(e.data)
      ctx.createMediaStreamSource(media).connect(node)
      return true
    },
    stop() { starting++; current?.abort(); current = null; media?.getTracks().forEach(t => t.stop()); media = null; ctx?.close(); ctx = null },
  }
  return api
}
