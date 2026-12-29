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
    d.picture.close()
    postMessage({now: d.now, aspect: d.aspect, fresh: next === 'pose', seen: {face: {facialTransformationMatrixes: seen.face?.facialTransformationMatrixes}, pose: {landmarks: seen.pose?.landmarks}, hand: {landmarks: seen.hand?.landmarks, handednesses: seen.hand?.handednesses}}})
  } catch (e) {
    const msg = String(e?.message ?? e)
    postMessage({error: msg.includes('data:') ? 'Could not load the embedded camera model.' : msg.slice(0,240)})
  } finally { if (urls) for (const url of urls) URL.revokeObjectURL(url) }
}`
const MAKE = [['face', 'FaceLandmarker', {numFaces: 1, outputFacialTransformationMatrixes: true}], ['pose', 'PoseLandmarker', {numPoses: 1}], ['hand', 'HandLandmarker', {numHands: 2}]]

export const NO_FACE = 'The head model (face_landmarker.task) is not in this build. Lean with Z and X.'
/** The webcam. files: {module, loader, wasm, face, pose, hand} as URLs. onBody(readBody(), seconds, whether the arms were looked at this time) comes at most 20 times a second. */
export function createCombatCamera({files, offlineFiles, onBody, onEnd, onHand}) {
  let media = null, video = null, loop = 0, last = 0, run = 0, worker = null, busy = false, head = false
  let cancelLoad = null, hasPose = false
  function stop() {
    cancelLoad?.()
    cancelLoad = null
    run++; cancelAnimationFrame(loop); busy = head = false
    worker?.terminate(); worker = null
    media?.getTracks().forEach(t => t.stop()); media = null
    if (video) video.srcObject = null
  }
  const fail = why => { stop(); onEnd?.(Error(why)) }
  function tick(now) {
    loop = requestAnimationFrame(tick)
    if (busy || video.readyState < 2 || now - last < (hasPose ? 50 : 32)) return
    last = now; busy = true
    const mine = run, aspect = video.videoWidth / Math.max(1, video.videoHeight)
    createImageBitmap(video).then(picture => { if (mine === run) worker.postMessage({picture, now, aspect}, [picture]); else picture.close() }, () => { if (mine === run) busy = false })
  }
  return {
    get on() { return !!media }, get head() { return head }, stop,
    async start() {
      stop()
      const mine = run, late = () => { if (mine !== run) throw Error('Switched off') }
      if (!(offlineFiles?.available ?? files?.module)) throw Error('The camera models are not in this build')
      const got = await navigator.mediaDevices.getUserMedia({audio: false, video: {facingMode: 'user', width: {ideal: 640}, height: {ideal: 480}, frameRate: {ideal: 30}}})
      if (mine !== run) { got.getTracks().forEach(t => t.stop()); return false }
      media = got
      try {
        media.getVideoTracks()[0].addEventListener('ended', () => { if (mine === run) fail('The camera was unplugged') }, {once: true})
        const url = URL.createObjectURL(new Blob([DETECTOR], {type: 'text/javascript'}))
        try {
          worker = new Worker(url)
          const ready = await new Promise((done, no) => {
            cancelLoad = () => done(null)
            worker.onmessage = ({data}) => data.ready ? done(data.ready) : no(Error(data.error))
            worker.onerror = e => { e.preventDefault(); no(Error(e.message || 'The camera models did not start')) }
            const assets = offlineFiles ? offlineFiles.read() : Object.fromEntries(['module', 'loader', 'wasm', 'face', 'pose', 'hand'].map(k => [k, files[k]]))
            const buffers = new Set(Object.values(assets).filter(v => v instanceof Uint8Array).map(v => v.buffer))
            worker.postMessage({make: MAKE, files: assets}, [...buffers])
          })
          if (mine !== run || !ready) return false
          head = ready.includes('face')
          hasPose = ready.includes('pose')
        } finally {
          if (mine === run) cancelLoad = null
          URL.revokeObjectURL(url)
        }
        worker.onmessage = ({data}) => { if (mine !== run) return; if (data.error) return fail(data.error); busy = false
          if (!data.fresh) onHand?.(data.seen.hand.landmarks?.[0] ?? null, data.now)
          onBody?.(readBody(data.seen, data.aspect), data.now / 1000, data.fresh) }
        worker.onerror = e => { e.preventDefault(); if (mine === run) fail(e.message || 'The camera models stopped') }
        video ??= Object.assign(document.createElement('video'), {muted: true, playsInline: true})
        video.srcObject = media; await video.play(); late()
        loop = requestAnimationFrame(tick)
        return true
      } catch (e) { if (mine !== run) return false; stop(); throw e }
    },
  }
}
