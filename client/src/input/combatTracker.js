// Head, hands and stance. Pure rules first (they take three.js as an argument, so node can test them), the camera last.
// The head comes from MediaPipe's facialTransformationMatrixes, a real 3D turn; two ears on a picture could not tell a lean from a nod.
import {poseOf} from '../../../scaffold/interface/genesis/arena/gesture.mjs'

export const DEAD = 3, ROLL = 15, PALM_S = .6, GUARD_S = .3, CONE = 25, ORBIT_FROM = 10, STILL = .05
const deg = r => r * 180 / Math.PI
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
/** Nothing inside `dead`, and no jump at its edge. */
export const deadzone = (v, dead = DEAD) => Math.abs(v) <= dead ? 0 : v - Math.sign(v) * dead

/** Degrees of the head against its resting place. data: 16 numbers, column by column, as MediaPipe gives them.
 *  In MediaPipe's space the face looks at the lens; the signs here are already those of a first-person camera:
 *  leaning to your right rolls the picture clockwise (negative), turning to your right turns the camera right (negative). */
export function headAngles(THREE, data, neutral = null) {
  if (data?.length !== 16 || !Array.prototype.every.call(data, Number.isFinite)) return null
  const turn = new THREE.Matrix4().extractRotation(new THREE.Matrix4().fromArray(data))
  if (neutral) turn.premultiply(new THREE.Matrix4().makeRotationFromQuaternion(neutral.clone().invert()))
  const e = new THREE.Euler().setFromRotationMatrix(turn, 'YXZ')
  return {yaw: deg(e.y), pitch: deg(-e.x), roll: deg(-e.z)}
}

/** Head to camera: dead zone, roll never past 15 degrees, everything eased. peek is metres to the right. */
export function createHeadLean(THREE, {reach = .32, ease = 10} = {}) {
  let neutral = null, last = null, want = {yaw: 0, pitch: 0, roll: 0, peek: 0}
  const now = {yaw: 0, pitch: 0, roll: 0, peek: 0}
  return {
    now,
    see(data) {
      const raw = headAngles(THREE, data, neutral)
      if (!raw) return false
      last = data
      const roll = clamp(deadzone(raw.roll), -ROLL, ROLL)
      want = {yaw: deadzone(raw.yaw), pitch: deadzone(raw.pitch), roll, peek: -roll / ROLL * reach}
      return true
    },
    /** Without a camera: Z and X lean by hand. side: -1 left .. 1 right */
    lean(side) { want = {yaw: 0, pitch: 0, roll: -side * ROLL, peek: side * reach} },
    recalibrate() {
      if (!last) return false
      neutral = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().extractRotation(new THREE.Matrix4().fromArray(last)))
      want = {yaw: 0, pitch: 0, roll: 0, peek: 0}
      return true
    },
    update(dt) { const k = 1 - Math.exp(-dt * ease); for (const n in now) now[n] += (want[n] - now[n]) * k; return now },
    lost() { last = null; want = {yaw: 0, pitch: 0, roll: 0, peek: 0} },
  }
}

/** True once, when something has been held long enough; it must be let go before it counts again. */
export function createHold(seconds) {
  let t = 0, fired = false
  return (on, dt) => {
    if (!on) { t = 0; fired = false; return false }
    t += dt
    if (fired || t < seconds - 1e-6) return false
    return fired = true
  }
}

/** Sandbox or combat. up: heights, larger is higher (MediaPipe counts downwards: turn them round first). */
export function createStanceGate({calm = 1.5} = {}) {
  const guard = createHold(GUARD_S)
  let mode = 'SANDBOX', raised = false, quiet = 0
  return {
    get mode() { return mode },
    update({hands = null, shoulders = null, key = false, enemy = false}, dt) {
      const up = key || (hands?.length === 2 && Number.isFinite(shoulders) && hands.every(y => y > shoulders))
      if (guard(up, dt)) raised = true
      if (!up) raised = false
      if (enemy || raised) { mode = 'COMBAT'; quiet = 0 }
      // Hands may drop for a moment in a fight; only real quiet ends it.
      else if (mode === 'COMBAT' && (quiet += dt) >= calm) mode = 'SANDBOX'
      return mode
    },
  }
}

/** Time runs as fast as the fastest hand or head. speeds in metres (or shoulder widths) per second. */
export const timeScaleFor = (speeds, full = 2.4) => clamp(Math.max(0, ...speeds.filter(Number.isFinite).map(Math.abs)) / full, STILL, 1)
export function createClock() {
  let scale = 1
  return {get scale() { return scale },
    update(mode, speeds, dt) {
      const want = mode === 'COMBAT' ? timeScaleFor(speeds) : 1
      scale += (want - scale) * (1 - Math.exp(-dt * (want > scale ? 22 : 7)))        // wakes at once, settles softly
      return scale = clamp(scale, STILL, 1)
    }}
}

/** The enemy nearest to the middle of the view, if any is inside the 25 degree cone. Everything {x, y, z}. */
export function pickTarget(eye, forward, enemies, {cone = CONE, far = 30} = {}) {
  let best = null, least = cone
  const f = Math.hypot(forward.x, forward.y, forward.z)
  for (const e of enemies) {
    const x = e.x - eye.x, y = e.y - eye.y, z = e.z - eye.z, d = Math.hypot(x, y, z)
    if (!(d > 0) || d > far) continue
    const a = deg(Math.acos(clamp((x * forward.x + y * forward.y + z * forward.z) / d / f, -1, 1)))
    if (a <= least) { least = a; best = e }
  }
  return best
}
/** How fast to circle the target, radians a second: nothing up to 10 degrees of head yaw, then more the further he turns. */
export const orbitSpeed = yaw => clamp(deadzone(yaw, ORBIT_FROM) / 25, -1, 1) * 1.6
/** One step round the target at the same distance. Turning right (negative yaw) walks to the right of it. */
export function orbit(pos, target, speed, dt) {
  const x = pos.x - target.x, z = pos.z - target.z, a = -speed * dt, c = Math.cos(a), s = Math.sin(a)
  return {x: target.x + x * c + z * s, z: target.z - x * s + z * c}
}

/** Speed of one point, a little smoothed; a gap in the pictures is no movement. On a busy PC two looks at the arms may be half a second apart. */
const GAP = .6
export function createSpeed() {
  let last = null, v = 0
  return (p, t) => {
    if (!p) { last = null; return v = 0 }
    if (last && t > last.t && t - last.t < GAP) v += (Math.hypot(p.x - last.x, p.y - last.y, (p.z ?? 0) - (last.z ?? 0)) / (t - last.t) - v) * .6
    else if (!last || t - last.t >= GAP) v = 0
    if (!last || t > last.t) last = {...p, t}
    return v
  }
}

/** Both wrists. Only a fresh look at the body counts: the same picture twice is no stillness, and the next no punch. */
export function createWrists() {
  const each = [createSpeed(), createSpeed()]
  let v = [0, 0]
  return (wrists, fresh, t) => fresh ? v = each.map((s, i) => s(wrists?.[i] ?? null, t)) : v
}

/** What the page needs from one look at the body. Results of the three landmarkers in, no picture and no face points out. */
export function readBody({face, pose, hand}, aspect = 4 / 3) {
  const out = {matrix: face?.facialTransformationMatrixes?.[0]?.data ?? null, hands: null, shoulders: null, wrists: null, palm: false}
  const p = pose?.landmarks?.[0]
  const sure = i => (p?.[i]?.visibility ?? 0) > .5
  if (p && sure(11) && sure(12)) {
    const at = i => ({x: 1 - p[i].x, y: (1 - p[i].y) / aspect}), l = at(11), r = at(12), wide = Math.max(.05, Math.hypot(l.x - r.x, l.y - r.y))
    out.shoulders = (l.y + r.y) / 2 / wide
    out.wrists = [15, 16].map(i => sure(i) ? {x: at(i).x / wide * .4, y: at(i).y / wide * .4} : null)      // shoulders are about 0.4 m apart
    if (out.wrists.every(Boolean)) out.hands = [15, 16].map(i => at(i).y / wide)
  }
  const hList = hand?.landmarks ?? []
  const hSides = hand?.handednesses ?? []
  if (hList.length) {
    out.handLandmarks = {left: null, right: null}; out.middle = .5 / aspect
    for (let i = 0; i < hList.length; i++) {
      const lm = hList[i]
      if (!lm?.length) continue
      const mirrored = lm.map(({x, y, z}) => ({x: 1 - x, y: y / aspect, z: z ?? 0}))
      const rawSide = String(hSides[i]?.[0]?.categoryName ?? '').toLowerCase()
      const slot = rawSide === 'left' ? 'left' : rawSide === 'right' ? 'right' : (i === 0 ? 'right' : 'left')
      out.handLandmarks[slot] = mirrored
      if (i === 0) out.palm = poseOf(mirrored).pose === 'PALM'
    }
  }
  return out
}

/** Runs beside the page, or the models would take half of every picture's time. One picture in, what was found in it out.
 *  The head every time; body and palm take turns, because each model costs processor time. */
const DETECTOR = `const models = {}, seen = {}; let turn = 0
onmessage = async ({data: d}) => {
  let urls
  try {
    if (d.files) {
      // A file:// page and a worker can have different opaque origins. Make
      // all module/loader URLs inside the worker, where CSP permits blob:.
      urls = []
      const asset = (value, type) => {
        if (typeof value === 'string') return value
        const url = URL.createObjectURL(new Blob([value], {type}))
        urls.push(url)
        return url
      }
      const vision = await import(asset(d.files.module, 'text/javascript'))
      const paths = {
        wasmLoaderPath: asset(d.files.loader, 'text/javascript'),
        wasmBinaryPath: asset(d.files.wasm, 'application/wasm')
      }
      for (const [key, kind, extra] of d.make) if (d.files[key]) {
        const model = d.files[key]
        const source = typeof model === 'string' ? {modelAssetPath:model} : {modelAssetBuffer:model}
        models[key] = await vision[kind].createFromOptions(paths,
          {baseOptions: {...source, delegate: 'CPU'}, runningMode: 'VIDEO', ...extra})
      }
      return postMessage({ready: Object.keys(models)})
    }
    const next = !models.pose || turn++ % 2 ? 'hand' : 'pose'
    for (const k of ['face', next]) if (models[k]) seen[k] = models[k].detectForVideo(d.picture, d.now)
    postMessage({now: d.now, aspect: d.aspect, fresh: next === 'pose', seen: {face: {facialTransformationMatrixes: seen.face?.facialTransformationMatrixes}, pose: {landmarks: seen.pose?.landmarks}, hand: {landmarks: seen.hand?.landmarks, handednesses: seen.hand?.handednesses}}})
  } catch (e) {
    const msg = String(e?.message ?? e)
    postMessage({error: msg.includes('data:') ? 'Could not load the embedded camera model.' : msg.slice(0,240)})
  } finally {
    d.picture?.close()
    if (urls) for (const url of urls) URL.revokeObjectURL(url)
  }
}`
const MAKE = [['face', 'FaceLandmarker', {numFaces: 1, outputFacialTransformationMatrixes: true}], ['pose', 'PoseLandmarker', {numPoses: 1}], ['hand', 'HandLandmarker', {numHands: 2}]]

export const NO_FACE = 'The head model (face_landmarker.task) is not in this build. Lean with Z and X.'
// Allow a cold WASM boot after permission and the first slow CPU sample.
const START_MS = 30000, FRAME_MS = 6000
/** The webcam. The full tracker samples up to 20 Hz. The lighter hand-only path keeps its 32 ms gate. */
export function createCombatCamera({files, offlineFiles, onBody, onEnd, onHand}) {
  let media = null, video = null, worker = null, head = false, pending = false, run = 0
  let loop = null, callback = null, timer = null, cancelLoad = null, unlisten = null
  function stop() {
    run++
    clearTimeout(timer); timer = null
    if (loop !== null) cancelAnimationFrame(loop)
    if (callback !== null) video.cancelVideoFrameCallback?.(callback)
    loop = callback = null
    cancelLoad?.()
    unlisten?.()
    cancelLoad = unlisten = null
    pending = head = false
    if (worker) {
      worker.onmessage = worker.onerror = worker.onmessageerror = null
      worker.terminate(); worker = null
    }
    media?.getTracks().forEach(t => t.stop()); media = null
    if (video) video.srcObject = null
  }
  return {
    get on() { return !!media }, get pending() { return pending }, get head() { return head }, stop,
    async start() {
      stop()
      if (!(offlineFiles?.available ?? files?.module)) throw Error('The camera models are not in this build')
      const mine = run
      const fail = why => {
        if (mine !== run) return
        stop()
        onEnd?.(Error(why))
      }
      const deadline = (ms, why) => {
        clearTimeout(timer)
        const id = timer = setTimeout(() => { if (id === timer) fail(why) }, ms)
      }
      pending = true
      try {
        const got = await navigator.mediaDevices.getUserMedia({audio: false, video: {facingMode: 'user', width: {ideal: 640}, height: {ideal: 480}, frameRate: {ideal: 30}}})
        if (mine !== run) { got.getTracks().forEach(t => t.stop()); return false }
        media = got
        const track = media.getVideoTracks()[0], unplug = () => fail('The camera was unplugged')
        track.addEventListener('ended', unplug, {once: true})
        unlisten = () => track.removeEventListener('ended', unplug)
        const stopped = new Promise(done => { cancelLoad = () => done(null) })
        deadline(START_MS, 'The camera did not start in time.')
        let ready
        const url = URL.createObjectURL(new Blob([DETECTOR], {type: 'text/javascript'}))
        try {
          worker = new Worker(url)
          worker.onmessageerror = () => fail('The camera models sent an unreadable response.')
          ready = await Promise.race([stopped, new Promise((done, no) => {
            worker.onmessage = ({data}) => data.ready ? done(data.ready) : no(Error(data.error))
            worker.onerror = e => { e.preventDefault(); no(Error(e.message || 'The camera models did not start')) }
            const assets = offlineFiles ? offlineFiles.read() : Object.fromEntries(['module', 'loader', 'wasm', 'face', 'pose', 'hand'].map(k => [k, files[k]]))
            const buffers = new Set(Object.values(assets).filter(v => v instanceof Uint8Array).map(v => v.buffer))
            worker.postMessage({make: MAKE, files: assets}, [...buffers])
          })])
          if (mine !== run || !ready) return false
          head = ready.includes('face')
        } finally {
          URL.revokeObjectURL(url)
        }
        let inFlight = null, latest, sampled, last = 0
        const gap = ready.includes('pose') ? 50 : 32
        worker.onmessage = ({data}) => {
          if (mine !== run) return
          if (data.error) return fail(data.error)
          if (inFlight === null || data.now !== inFlight) return
          inFlight = null
          deadline(FRAME_MS, 'The camera stopped sending pictures.')
          if (!data.fresh) onHand?.(data.seen.hand.landmarks?.[0] ?? null, data.now)
          if (mine !== run) return // onHand may stop the camera
          onBody?.(readBody(data.seen, data.aspect), data.now / 1000, data.fresh)
        }
        worker.onerror = e => { e.preventDefault(); fail(e.message || 'The camera models stopped') }
        video ??= Object.assign(document.createElement('video'), {muted: true, playsInline: true})
        video.srcObject = media
        await Promise.race([stopped, video.play()])
        if (mine !== run) return false
        cancelLoad = null
        pending = false
        deadline(FRAME_MS, 'The camera stopped sending pictures.')
        // A new frame may arrive between rate gates. Keep only its token and
        // sample the latest picture when due, even on a 30 Hz source at 20 Hz.
        const presented = typeof video.requestVideoFrameCallback === 'function'
        function fresh(_, info) {
          if (mine !== run) return
          latest = info.presentedFrames ?? info.mediaTime
          callback = video.requestVideoFrameCallback(fresh)
        }
        if (presented) callback = video.requestVideoFrameCallback(fresh)
        async function capture(now) {
          let picture
          try {
            const aspect = video.videoWidth / Math.max(1, video.videoHeight)
            picture = await createImageBitmap(video)
            if (mine !== run) return
            worker.postMessage({picture, now, aspect}, [picture])
            picture = null // ownership passed to the worker
          } catch {
            fail('Could not send a picture to the camera models.')
          } finally { picture?.close() }
        }
        function tick(now) {
          if (mine !== run) return
          loop = requestAnimationFrame(tick)
          if (inFlight !== null || video.readyState < 2 || !video.videoWidth || now - last < gap) return // no size yet, or the camera is changing mode
          const frame = presented ? latest : video.getVideoPlaybackQuality?.().totalVideoFrames || video.currentTime
          if (frame === undefined || frame === sampled) return
          sampled = frame
          last = inFlight = now
          deadline(FRAME_MS, 'The camera models stopped responding.')
          capture(now)
        }
        loop = requestAnimationFrame(tick)
        return true
      } catch (e) { if (mine !== run) return false; stop(); throw e }
    },
  }
}
