// Focus 21 H4 input side, browser only: lazy MediaPipe Tasks Vision landmarkers that
// feed spatial/input.mjs. Importing this file loads nothing and opens no camera.
// Each sensor (hand, pose) is switched on separately by the user; all off is a
// supported state and releases the camera. Only landmarks and a confidence leave
// this module: never pixels, never face points. A page that passes `readFace` also gets a
// 'face' sensor: only the few numbers that function returns leave this module.
// No assets are bundled: the caller passes module, wasm and model URLs. Missing
// URLs report NOT_RUN before anything is fetched or requested.
export const NOT_INSTALLED = 'NOT_RUN: MediaPipe assets not installed'
export const CAMERA_SENSORS = Object.freeze(['hand', 'pose'])
const TASKS = {hand: 'HandLandmarker', pose: 'PoseLandmarker', face: 'FaceLandmarker'}
const OPTIONS = {
  hand: {numHands: 2, minHandDetectionConfidence: 0.6, minTrackingConfidence: 0.6},
  pose: {numPoses: 1, minPoseDetectionConfidence: 0.5, minTrackingConfidence: 0.5},
  face: {numFaces: 1, minFaceDetectionConfidence: 0.5, minTrackingConfidence: 0.5},
}
const FRAME_MS = 50

/**
 * assets: {module, wasm, hand, pose} URLs (pin them: see HANDBACK-input.md).
 * deps are injectable for tests; the defaults are the browser's.
 */
export function createCamera({stream, assets = {}, deps = {}, readFace = null} = {}) {
  const SENSORS = readFace ? [...CAMERA_SENSORS, 'face'] : CAMERA_SENSORS
  const {
    importModule = url => import(/* @vite-ignore */ url),
    getUserMedia = constraints => navigator.mediaDevices.getUserMedia(constraints),
    createVideo = () => Object.assign(document.createElement('video'), {muted: true, playsInline: true}),
    frame = cb => requestAnimationFrame(cb), cancelFrame = id => cancelAnimationFrame(id),
    now = () => performance.now(),
  } = deps
  let vision = null, files = null, media = null, video = null, loop = 0, last = -Infinity, opening = null
  const on = {}, models = {}
  // Bumped by disable() and stopAll(). An enable() call that sees a different value
  // after an await is stale: it creates nothing more and closes what it made.
  const gen = Object.fromEntries(SENSORS.map(s => [s, 0]))

  function release() {
    if (loop) cancelFrame(loop)
    loop = 0
    for (const track of media?.getTracks?.() ?? []) track.stop()
    if (video) video.srcObject = null
    media = null
  }
  function disable(sensor) {
    gen[sensor]++
    on[sensor] = false
    models[sensor]?.close?.()
    delete models[sensor]
    if (!SENSORS.some(s => on[s])) release()
    return status()
  }
  const stopAll = () => { for (const s of SENSORS) disable(s); return status() }
  const status = () => ({camera: !!media, sensors: Object.fromEntries(SENSORS.map(s => [s, !!on[s]]))})

  function tick() {
    loop = 0
    if (!media) return
    const t = now()
    if (video.readyState >= 2 && t - last >= FRAME_MS) {
      last = t
      try {
        for (const sensor of SENSORS) if (models[sensor]) read(sensor, models[sensor].detectForVideo(video, t))
      } catch { stopAll(); return }
    }
    loop = frame(tick)
  }
  function read(sensor, result) {
    if (sensor === 'hand') {
      const hands = (result.landmarks ?? []).slice(0, 2).map(h => h.map(p => [p.x, p.y, p.z ?? 0]))
      const scores = (result.handedness ?? result.handednesses ?? []).map(h => h?.[0]?.score ?? 0)
      const aspect = Math.max(0.1, Math.min(10, video.videoWidth / Math.max(1, video.videoHeight)))
      stream.push('hand', 'frame', {hands, aspect}, hands.length ? Math.min(...scores.slice(0, hands.length)) : 0)
    } else if (sensor === 'pose') {
      const lm = result.landmarks?.[0]
      if (!lm) return
      // Face points 0-10 are zeroed before they leave this module, as in coerce_pose.
      const points = lm.map((p, i) => i <= 10 ? [0, 0, 0, 0] : [p.x, p.y, p.z ?? 0, p.visibility ?? 0])
      const torso = points.slice(11, 25).map(p => p[3])
      stream.push('pose', 'frame', {points}, torso.reduce((a, b) => a + b, 0) / torso.length)
    } else {
      const lm = result.faceLandmarks?.[0]
      stream.push('face', 'frame', lm ? readFace(lm, video.videoWidth / Math.max(1, video.videoHeight)) : null, lm ? 1 : 0)
    }
  }

  async function enable(sensor) {
    if (!SENSORS.includes(sensor)) return {ok: false, error: 'unknown_sensor'}
    if (!assets.module || !assets.wasm || !assets[sensor]) return {ok: false, status: NOT_INSTALLED}
    if (on[sensor]) return {ok: true, ...status()}
    on[sensor] = true
    const g = gen[sensor]
    const stale = () => gen[sensor] !== g
    const switchedOff = () => ({ok: false, error: 'switched_off', ...status()})
    try {
      vision ??= await importModule(assets.module)
      if (stale()) return switchedOff()
      files ??= await vision.FilesetResolver.forVisionTasks(assets.wasm)
      if (stale()) return switchedOff()
      const model = await vision[TASKS[sensor]].createFromOptions(files,
        {baseOptions: {modelAssetPath: assets[sensor], delegate: 'CPU'}, runningMode: 'VIDEO', ...OPTIONS[sensor]})
      if (stale()) { model.close?.(); return switchedOff() }
      models[sensor] = model
      if (!media) {
        // One request even when two sensors are switched on together.
        opening ??= getUserMedia({audio: false,
          video: {facingMode: 'user', width: {ideal: 640}, height: {ideal: 480}, frameRate: {ideal: 20, max: 30}}})
          .finally(() => { opening = null })
        const opened = await opening
        if (!SENSORS.some(s => on[s])) {
          // Everything was switched off while the permission prompt was open.
          if (!media) for (const track of opened.getTracks?.() ?? []) track.stop()
        } else if (!media) {
          media = opened
          video ??= createVideo()
          video.srcObject = media
          await video.play?.()
        }
      }
      // Whichever continuation completes the shared open starts the loop, even when its
      // own sensor was switched off meanwhile, as long as another sensor still wants it.
      if (media && !loop && SENSORS.some(s => on[s])) loop = frame(tick)
      return stale() ? switchedOff() : {ok: true, ...status()}
    } catch (error) {
      // A stale call must not switch off a newer enable of the same sensor.
      if (!stale()) disable(sensor)
      return {ok: false, error: String(error?.message ?? error), ...status()}
    }
  }
  return {enable, disable, stopAll, status}
}
