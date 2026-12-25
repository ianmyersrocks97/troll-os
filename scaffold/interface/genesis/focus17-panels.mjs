// Charter: 1A-5B, M1-M7, B21, X51, I3, I9, I24, HV4-09 (HANDSFREE_LEVEL = H3).
// Focus 17: Motion & Gestures, Speaking Avatar and Teaching Studio panels.
// Pure browser ES module importing ONLY from './controls.mjs'. Offline-first: every server call goes
// through api.coordinator.*, every file leaves through controls.download, text is set with textContent only,
// and nothing here runs on a timer. Landmarks come from a recorded file the person chooses.
import { el, p, h, row, button, upload, download } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const TOO_LONG = 'This recording is too long for one request. Record a shorter clip.'
const NOT_LANDMARKS = 'This file is not a recorded landmark file.'
const HAND_FRAMES_MAX = 600
const HAND_BODY_MAX = 1048576
const POSE_FRAMES_MAX = 1800
const POSE_BODY_MAX = 2097152
const POSE_VOWELS = ['a', 'i', 'u', 'e', 'o', 'n']
const REP_MODES = ['curl', 'pushup', 'squat']
const PLOT_W = 320
const PLOT_H = 200

const txt = (tag, text, attr = {}) => {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}
const q = (text) => txt('p', text, { className: 'quiet' })
const safeId = (s) => String(s).replace(/[^A-Za-z0-9_-]/g, '_')
const bodyBytes = (body) => new TextEncoder().encode(JSON.stringify(body)).length
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? String(Math.round(v * 1e4) / 1e4) : String(v))
const failText = (e) => String(e?.message || e || 'The request did not complete.')

// ---- Scope (plan 3.3): one generation counter; a response is used only when its generation is unchanged ----
export function createScope() {
  let gen = 0
  let last = ''
  return {
    get gen() { return gen },
    get reason() { return last },
    bump(reason) { gen += 1; last = String(reason ?? ''); return gen },
    capture() { return { gen } },
    live(token) { return !!token && token.gen === gen },
  }
}

// ---- Plot (pure): one stroke per run of finite points; axes use fillRect so strokes equal runs ----
export function plotToCanvas(ctx, plot, { width, height } = {}) {
  if (!ctx) return 0
  const W = Number(width) || PLOT_W
  const H = Number(height) || PLOT_H
  ctx.clearRect(0, 0, W, H)
  const pts = Array.isArray(plot?.points) ? plot.points : []
  const finite = pts.filter((pt) => Array.isArray(pt) && Number.isFinite(pt[0]) && Number.isFinite(pt[1]))
  if (!finite.length) return 0
  const pad = 12
  const xs = finite.map((pt) => pt[0])
  const ys = finite.map((pt) => pt[1])
  let x0 = Number.isFinite(plot.x_min) ? plot.x_min : Math.min(...xs)
  let x1 = Number.isFinite(plot.x_max) ? plot.x_max : Math.max(...xs)
  let y0 = Number.isFinite(plot.y_min) ? plot.y_min : Math.min(...ys)
  let y1 = Number.isFinite(plot.y_max) ? plot.y_max : Math.max(...ys)
  if (!(x1 > x0)) { x0 -= 0.5; x1 += 0.5 }
  if (!(y1 > y0)) { y0 -= 0.5; y1 += 0.5 }
  const sx = (x) => pad + ((x - x0) / (x1 - x0)) * (W - 2 * pad)
  const sy = (y) => H - pad - ((y - y0) / (y1 - y0)) * (H - 2 * pad)
  ctx.fillStyle = '#8a8f98'
  if (x0 <= 0 && x1 >= 0) ctx.fillRect(sx(0) - 0.5, pad, 1, H - 2 * pad)
  if (y0 <= 0 && y1 >= 0) ctx.fillRect(pad, sy(0) - 0.5, W - 2 * pad, 1)
  ctx.strokeStyle = '#1a56c4'
  ctx.lineWidth = 2
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  let segments = 0
  let open = false
  const close = () => { if (open) { ctx.stroke(); segments += 1; open = false } }
  for (const pt of pts) {
    const ok = Array.isArray(pt) && Number.isFinite(pt[0]) && Number.isFinite(pt[1])
    if (!ok) { close(); continue }
    const X = sx(pt[0])
    const Y = sy(pt[1])
    if (!open) {
      ctx.beginPath()
      ctx.moveTo(X, Y)
      ctx.lineTo(X, Y)
      open = true
    } else {
      ctx.lineTo(X, Y)
    }
  }
  close()
  return segments
}

// ---- Shared request machinery for one panel ----
function createKit(api) {
  const scope = api.scope ?? createScope()
  const nodes = new Set()
  const privateInputs = []
  const clearHooks = []
  const save = typeof api.download === 'function' ? api.download : download

  const client = () => {
    const c = api.coordinator
    if (!c) return null
    if (typeof c.isLive === 'function' && !c.isLive()) return null
    return c
  }
  // A thunk that calls one coordinator method, or null when it is not there (offline).
  const rpc = (name, ...args) => {
    const c = client()
    return c && typeof c[name] === 'function' ? () => c[name](...args) : null
  }
  const seqOf = (n) => Number(n.getAttribute('data-seq'))
  const wipe = (n) => { n.setAttribute('data-state', 'idle'); n.replaceChildren() }

  function result(id) {
    const n = el('div', { id, className: 'f17-result', 'aria-live': 'polite', 'data-state': 'idle', 'data-seq': '0' })
    nodes.add(n)
    return n
  }
  function forget(list) { for (const n of list) nodes.delete(n) }

  // A refusal that sends no request still takes the node's next sequence number.
  function fail(n, message) {
    wipe(n)
    n.setAttribute('data-seq', String(seqOf(n) + 1))
    n.replaceChildren(q(message))
    n.setAttribute('data-state', 'error')
    return 'error'
  }

  // The request discipline (I3, I9). Returns 'done' | 'error' when this response was used, null when dropped.
  async function run(n, thunk, render, onError) {
    wipe(n)
    const mySeq = seqOf(n) + 1
    n.setAttribute('data-seq', String(mySeq))
    if (!thunk) {
      n.replaceChildren(q(OFFLINE))
      n.setAttribute('data-state', 'error')
      return 'error'
    }
    n.setAttribute('data-state', 'busy')
    const tok = scope.capture()
    const mine = () => seqOf(n) === mySeq
    const still = () => scope.live(tok) && mine()
    let res
    let err = null
    try { res = await thunk() } catch (e) { err = e }
    if (!still()) {
      if (mine() && n.getAttribute('data-state') === 'busy') wipe(n)
      return null
    }
    let kids
    let state = 'done'
    try {
      if (err) { state = 'error'; kids = onError ? onError(err) : [q(failText(err))] }
      else kids = render(res, still)
    } catch {
      state = 'error'
      kids = [q('The response could not be shown.')]
    }
    n.replaceChildren(...(kids || []))
    n.setAttribute('data-state', state)
    return state
  }

  // A file control whose token is taken when the person activates it, before the file is read (I24).
  function guardedUpload(id, label, accept, limit, fn) {
    let sequence = 0
    const node = upload(label, accept, limit, fn, () => {
      const token = scope.capture()
      const selected = ++sequence
      return () => selected === sequence && scope.live(token)
    })
    node.id = id
    return node
  }

  function field(id, label, { area = false, maxLength = 200, placeholder = '' } = {}) {
    const input = area
      ? el('textarea', { id, rows: 3, maxLength, placeholder, 'aria-label': label })
      : el('input', { id, maxLength, placeholder, 'aria-label': label })
    input.value = ''
    privateInputs.push(input)
    return { input, wrap: el('label', { className: 'line' }, txt('span', label), input) }
  }

  function settleBusy(except) {
    for (const n of nodes) if (n !== except && n.getAttribute('data-state') === 'busy') wipe(n)
  }
  function clearAll() {
    for (const input of privateInputs) input.value = ''
    for (const fn of clearHooks) fn()
    for (const n of nodes) wipe(n)
  }
  return { scope, save, rpc, client, result, forget, fail, run, guardedUpload, field, settleBusy, clearAll, nodes, onClear: (fn) => clearHooks.push(fn) }
}

function parseFrames(text, key) {
  let data
  try { data = JSON.parse(text) } catch { return { error: NOT_LANDMARKS } }
  const frames = data?.frames
  if (!Array.isArray(frames) || !frames.every((f) => f && typeof f === 'object' && typeof f.t === 'number' && Array.isArray(f[key]))) {
    return { error: NOT_LANDMARKS }
  }
  return { frames }
}

function sensorErrors(e) {
  if (e?.status === 409) return [q('Camera is off or was stopped.'), q(failText(e))]
  if (e?.status === 423) return [q('STOP is on.')]
  return [q(failText(e))]
}

const frame = (title, ...lines) => el('div', { className: 'hold-frame' }, txt('strong', title), ...lines.map(q))

// ---- Motion & Gestures ----
export function createMotionPanel(api = {}) {
  const k = createKit(api)
  const section = el('section', { id: 'f17-motionstudio', 'data-f17-panel': 'motionstudio', 'aria-label': 'Motion and Gestures' })
  const nStatus = k.result('hgF17MotionStatus')
  const nToggle = k.result('hgF17MotionToggle')
  const nKill = k.result('hgF17MotionKill')
  const nDetect = k.result('hgF17MotionDetect')
  const nReps = k.result('hgF17MotionReps')

  const modeSelect = el('select', { id: 'hgF17MotionRepMode', 'aria-label': 'Exercise' })
  const setModes = (list) => {
    const keep = modeSelect.value
    modeSelect.replaceChildren()
    for (const m of list) modeSelect.add(new Option(m[0].toUpperCase() + m.slice(1), m))
    modeSelect.value = list.includes(keep) ? keep : list[0]
  }
  setModes(REP_MODES)

  const statusKids = (s) => {
    const cam = s.camera
    const lines = []
    if (s.gestures.length) lines.push('Gestures detected from recorded files only: ' + s.gestures.join(', '))
    lines.push(s.gesture_approval === 'NOT_RUN' ? 'Gesture approval is not available in this build' : 'Gesture approval: ' + s.gesture_approval)
    lines.push(s.face_inference === false ? 'No face, mood or identity inference' : 'Face inference: ' + String(s.face_inference))
    lines.push('Live camera capture: ' + cam.live_capture)
    lines.push(cam.analysis_open === true ? 'Analysis is open' : 'Analysis is closed')
    lines.push('Frames kept on disk: ' + cam.frames_on_disk)
    lines.push('Body model (Fast SAM 3D Body): ' + s.fast_sam_3d_body.status)
    for (const reason of s.fast_sam_3d_body.block_reasons) lines.push(reason)
    if (Array.isArray(s.rep_modes) && s.rep_modes.length) setModes(s.rep_modes)
    return [frame('Motion status', ...lines)]
  }
  const refreshStatus = () => k.run(nStatus, k.rpc('f17MotionStatus'), statusKids)

  const toggle = async (enabled) => {
    if (!enabled) { k.scope.bump('camera-off'); k.settleBusy() }
    const state = await k.run(nToggle, k.rpc('v4SensorToggle', { kind: 'camera', enabled }),
      () => [q(enabled ? 'Camera is on. Recorded files can be analysed.' : 'Camera is off.')])
    if (state) await refreshStatus()
  }
  // Kill: bump first so nothing already in flight can land, then ask the server, then read the real state.
  const kill = async () => {
    k.scope.bump('kill')
    k.settleBusy(nKill)
    const state = await k.run(nKill, k.rpc('v4SensorKill', { reason: 'user_kill_switch' }),
      (res) => [q('Stop sent. killed: ' + String(res.killed))])
    if (state) await refreshStatus()
  }

  const detectFile = (text) => {
    const parsed = parseFrames(text, 'hands')
    if (parsed.error) return k.fail(nDetect, parsed.error)
    const body = { frames: parsed.frames }
    if (parsed.frames.length > HAND_FRAMES_MAX || bodyBytes(body) > HAND_BODY_MAX) return k.fail(nDetect, TOO_LONG)
    return k.run(nDetect, k.rpc('f17MotionDetect', body), (res) => [
      res.gestures.length
        ? frame('Gestures found', ...res.gestures.map((g) => g.gesture + ' at ' + num(g.t) + ' s'), 'Frames read: ' + res.frames_seen)
        : frame('No gestures found in this file.', 'Frames read: ' + res.frames_seen),
    ], (e) => sensorErrors(e))
  }
  const repsFile = (text) => {
    const parsed = parseFrames(text, 'pose')
    if (parsed.error) return k.fail(nReps, parsed.error)
    if (!parsed.frames.length) return k.fail(nReps, 'This file has no frames.')
    const body = { mode: modeSelect.value, frames: parsed.frames }
    if (parsed.frames.length > POSE_FRAMES_MAX || bodyBytes(body) > POSE_BODY_MAX) return k.fail(nReps, TOO_LONG)
    return k.run(nReps, k.rpc('f17MotionRepsCount', body), (res) => [
      frame('Reps counted: ' + res.count, res.message, ...res.events.map((ev) => 'Rep ' + ev.n + ' at ' + num(ev.t) + ' s')),
    ], (e) => sensorErrors(e))
  }

  const handsFile = k.guardedUpload('hgF17MotionHandsFile', 'Hand landmark file', '.json', HAND_BODY_MAX, detectFile)
  const poseFile = k.guardedUpload('hgF17MotionPoseFile', 'Pose landmark file', '.json', POSE_BODY_MAX, repsFile)
  const btn = (id, label, fn) => { const b = button(label, fn); b.id = id; return b }

  section.replaceChildren(
    h('Motion & Gestures'),
    p('Analysis uses recorded landmark files you choose. Nothing is captured from a camera here.', 'quiet'),
    row(btn('hgF17MotionRefreshBtn', 'Refresh status', refreshStatus)),
    nStatus,
    h('Camera analysis'),
    row(btn('hgF17MotionCameraOnBtn', 'Turn camera on', () => toggle(true)), btn('hgF17MotionCameraOffBtn', 'Turn camera off', () => toggle(false))),
    nToggle,
    row(btn('hgF17MotionKillBtn', 'Kill switch', kill)),
    nKill,
    h('Detect gestures from a recorded file'),
    handsFile,
    nDetect,
    h('Count reps from a recorded file'),
    el('label', { className: 'line' }, txt('span', 'Exercise'), modeSelect),
    poseFile,
    nReps,
  )

  return {
    panel() { void refreshStatus(); return [section] },
    dispose() { k.scope.bump('dispose'); k.clearAll() },
    reset(reason) { k.scope.bump(reason ?? 'reset'); k.clearAll() },
  }
}

// ASCII emoticon Genie face renderer for Speaking Avatar (keeps imports restricted to './controls.mjs').
const AVATAR_VOWEL_FACES = Object.freeze({ a: ':O', i: ':D', u: ':o', e: ':E', o: ':0', n: ':)' })
function drawAsciiGenieAvatar(ctx2d, vowel, { width = 128, height = 128 } = {}) {
  if (!ctx2d) return
  const w = Number.isFinite(width) && width > 0 ? width : 128
  const h = Number.isFinite(height) && height > 0 ? height : 128
  const cx = w / 2, cy = h / 2, r = Math.min(w, h) * 0.42
  const face = Object.hasOwn(AVATAR_VOWEL_FACES, vowel) ? AVATAR_VOWEL_FACES[vowel] : ':)'
  ctx2d.clearRect(0, 0, w, h)
  if (typeof ctx2d.fillRect === 'function') { ctx2d.fillStyle = '#090711'; ctx2d.fillRect(0, 0, w, h) }
  ctx2d.fillStyle = '#532578'; ctx2d.strokeStyle = '#cd92ff'; ctx2d.lineWidth = Math.max(1.5, r * 0.06)
  ctx2d.beginPath()
  ctx2d.arc(cx, cy - r * 0.14, r * 0.72, Math.PI * 0.9, Math.PI * 0.1, false)
  if (typeof ctx2d.quadraticCurveTo === 'function') {
    ctx2d.quadraticCurveTo(cx + r * 0.65, cy + r * 0.55, cx + r * 0.12, cy + r * 0.95)
    ctx2d.quadraticCurveTo(cx - r * 0.15, cy + r * 0.75, cx - r * 0.28, cy + r * 0.58)
    ctx2d.quadraticCurveTo(cx - r * 0.68, cy + r * 0.35, cx - r * 0.68, cy + r * 0.08)
  }
  ctx2d.closePath(); ctx2d.fill(); ctx2d.stroke()
  ctx2d.fillStyle = '#140a24'
  ctx2d.beginPath(); ctx2d.ellipse(cx, cy - r * 0.16, r * 0.52, r * 0.28, 0, 0, Math.PI * 2); ctx2d.fill()
  if (typeof ctx2d.fillText === 'function') {
    ctx2d.textAlign = 'center'; ctx2d.textBaseline = 'middle'
    ctx2d.fillStyle = '#fdf6ff'; ctx2d.font = `700 ${Math.max(14, Math.round(r * 0.48))}px JetBrains, monospace`
    ctx2d.fillText(face, cx, cy - r * 0.14)
    ctx2d.fillStyle = '#b578e4'; ctx2d.font = `700 ${Math.max(9, Math.round(r * 0.22))}px JetBrains, monospace`
    ctx2d.fillText('@', cx - r * 0.82, cy - r * 0.58)
    ctx2d.fillText('#', cx + r * 0.84, cy - r * 0.52)
    ctx2d.fillText('*', cx + r * 0.76, cy + r * 0.36)
  }
}

// ---- Speaking Avatar ----
export function createAvatarPanel(api = {}) {
  const k = createKit(api)
  const section = el('section', { id: 'f17-avatarstudio', 'data-f17-panel': 'avatarstudio', 'aria-label': 'Speaking Avatar' })
  const nStatus = k.result('hgF17AvatarStatus')
  const nSpeak = k.result('hgF17AvatarSpeak')
  const note = el('p', { id: 'hgF17AvatarNote', className: 'quiet' })
  const canvas = el('canvas', { id: 'hgF17AvatarCanvas', width: 240, height: 240, 'aria-label': 'Speaking avatar' })
  canvas.setAttribute('role', 'img')
  const text = k.field('hgF17AvatarText', 'Text to speak', { area: true, maxLength: 2000, placeholder: 'Type what the avatar should say' })
  let puppet = null

  function ensurePuppet() {
    if (puppet) return
    const make = api.avatar?.createGlyphAvatar
    if (typeof make !== 'function') { note.textContent = 'Avatar not loaded in this build.'; return }
    try {
      puppet = make({
        canvas,
        raf: (cb) => globalThis.requestAnimationFrame(cb),
        caf: (id) => globalThis.cancelAnimationFrame(id),
        now: () => globalThis.performance.now(),
        render: api.avatar?.render ?? drawAsciiGenieAvatar,
      })
      note.textContent = ''
    } catch {
      puppet = null
      note.textContent = 'Avatar not loaded in this build.'
    }
  }

  const statusKids = (s) => [frame('Avatar status',
    'Engine: ' + s.engine.name + ' (' + s.engine.kind + ', ' + s.engine.license + ')',
    s.engine.face_tracking_included === false ? 'No face tracking' : 'Face tracking is included',
    s.engine.webgl_required === false ? 'WebGL is not needed' : 'WebGL is needed',
    'Text to mouth shapes: ' + (s.lipsync_ready ? 'ready' : 'not ready'),
    'Vowels: ' + s.vowels.join(' '),
    'Longest text: ' + s.max_lipsync_chars + ' characters',
    s.face_inference === false ? 'No face inference' : 'Face inference: ' + String(s.face_inference))]
  const refreshStatus = () => k.run(nStatus, k.rpc('f17AvatarStatus'), statusKids)

  const speak = () => {
    const value = text.input.value
    if (!value.trim()) return k.fail(nSpeak, 'Type some text to speak.')
    return k.run(nSpeak, k.rpc('f17AvatarLipsync', { text: value }), (res, still) => {
      if (puppet && still()) {
        try { Promise.resolve(puppet.speak(res.frames)).catch(() => {}) } catch { /* the vowel text below still shows */ }
      }
      return [frame('Vowels', res.frames.map((f) => f.vowel).join(' '), 'Duration: ' + num(res.duration_s) + ' s')]
    })
  }
  const stop = () => {
    k.scope.bump('stop')
    k.settleBusy()
    if (puppet) puppet.stop()
  }
  const btn = (id, label, fn) => { const b = button(label, fn); b.id = id; return b }
  const poseButtons = POSE_VOWELS.map((v) => btn('hgF17AvatarPose-' + v, 'Pose ' + v, () => { if (puppet) puppet.pose(v) }))

  section.replaceChildren(
    h('Speaking Avatar'),
    p('A simple first-party glyph face. Mouth shapes follow vowels in your text. No camera, no face tracking.', 'quiet'),
    row(btn('hgF17AvatarRefreshBtn', 'Refresh status', refreshStatus)),
    nStatus,
    canvas,
    note,
    text.wrap,
    row(btn('hgF17AvatarSpeakBtn', 'Speak', speak), btn('hgF17AvatarStopBtn', 'Stop', stop)),
    nSpeak,
    h('Manual poses'),
    row(...poseButtons),
  )

  return {
    panel() { ensurePuppet(); void refreshStatus(); return [section] },
    dispose() {
      k.scope.bump('dispose')
      if (puppet) { puppet.destroy(); puppet = null }
      k.clearAll()
    },
    reset(reason) {
      k.scope.bump(reason ?? 'reset')
      if (puppet) puppet.stop()
      k.clearAll()
    },
  }
}

// ---- Teaching Studio ----
export function createTeachPanel(api = {}) {
  const k = createKit(api)
  const section = el('section', { id: 'f17-teachstudio', 'data-f17-panel': 'teachstudio', 'aria-label': 'Teaching Studio' })
  const nStatus = k.result('hgF17TeachStatus')
  const nCourse = k.result('hgF17TeachCourse')
  const nPlot = k.result('hgF17TeachPlot')
  const nAdd = k.result('hgF17TeachCardAdd')
  const nDue = k.result('hgF17TeachCardsDue')
  const nReview = k.result('hgF17TeachCardReview')
  const nExport = k.result('hgF17TeachExport')
  const nPackage = k.result('hgF17TeachPackage')

  const deck = k.field('hgF17TeachDeck', 'Deck', { maxLength: 80, placeholder: 'maths' })
  const front = k.field('hgF17TeachCardFront', 'Card front', { maxLength: 500 })
  const back = k.field('hgF17TeachCardBack', 'Card back', { maxLength: 500 })
  const tags = k.field('hgF17TeachCardTags', 'Tags (comma separated)', { maxLength: 200 })
  const plotExpr = k.field('hgF17TeachPlotExpr', 'Formula', { maxLength: 200, placeholder: '2*x+1' })
  const plotMin = k.field('hgF17TeachPlotXMin', 'x from', { maxLength: 20 })
  const plotMax = k.field('hgF17TeachPlotXMax', 'x to', { maxLength: 20 })

  let sandboxReason = ''
  let courseId = ''
  let dueCards = []
  let dueList = null
  let dueCount = null
  let removedDuringLoad = null
  const grading = new Set()
  k.onClear(() => { grading.clear(); removedDuringLoad = null; dueCount = null })
  let saved = { exported: null, html: null, text: null }
  let stepNodes = []
  const clearSaved = () => { saved = { exported: null, html: null, text: null } }
  k.onClear(() => { clearSaved(); dueCards = []; dueList = null; courseId = ''; k.forget(stepNodes); stepNodes = [] })

  const btn = (id, label, fn) => { const b = button(label, fn); b.id = id; return b }

  // -- plots (free box and plot steps) --
  const plotKids = (res, alt, base) => {
    if (res.finite_count === 0) return [q('Nothing to draw in this range')]
    const canvas = el('canvas', { id: base + '-canvas', width: PLOT_W, height: PLOT_H, 'aria-label': alt })
    canvas.setAttribute('role', 'img')
    plotToCanvas(canvas.getContext('2d'), res, { width: PLOT_W, height: PLOT_H })
    const shown = res.points.slice(0, 50)
    const table = el('table', { id: base + '-table' },
      txt('caption', 'Points on the line'),
      el('thead', {}, el('tr', {}, txt('th', 'x'), txt('th', 'y'))),
      el('tbody', {}, ...shown.map((pt) => el('tr', {}, txt('td', num(pt[0])), txt('td', pt[1] === null ? 'no value' : num(pt[1]))))))
    const kids = [canvas, q(alt), table]
    if (res.points.length > shown.length) kids.push(q('Showing the first 50 of ' + res.points.length + ' points.'))
    return kids
  }
  const plotRun = (n, body, alt, base) => k.run(n, k.rpc('f17TeachPlot', body), (res) => plotKids(res, alt(res), base))
  const freePlot = () => {
    const expr = plotExpr.input.value.trim()
    if (!expr) return k.fail(nPlot, 'Type a formula such as 2*x+1.')
    const body = { expr }
    const lo = plotMin.input.value.trim()
    const hi = plotMax.input.value.trim()
    if (lo || hi) {
      const a = Number(lo)
      const b = Number(hi)
      if (!lo || !hi || !Number.isFinite(a) || !Number.isFinite(b)) return k.fail(nPlot, 'Enter numbers for both ends of the range.')
      body.x_min = a
      body.x_max = b
    }
    return plotRun(nPlot, body, (res) => 'Graph of ' + res.expr, 'hgF17TeachPlot')
  }

  // -- cards --
  const addCard = (n, d, f, b, tagList) => {
    if (!d || !f || !b) return k.fail(n, 'Enter a deck, a front and a back.')
    if (tagList.length > 8) return k.fail(n, 'Use at most 8 tags.')
    const body = { deck: d, front: f, back: b }
    if (tagList.length) body.tags = tagList
    const draft = [deck, front, back, tags].map(field => field.input.value)
    return k.run(n, k.rpc('f17TeachCardAdd', body), (res) => {
      if (n === nAdd && [deck, front, back, tags].every((field, i) => field.input.value === draft[i])) {
        front.input.value = ''; back.input.value = ''; tags.input.value = ''
      }
      return [q('Card added: ' + res.card.front)]
    })
  }
  const renderDue = () => {
    if (!dueList) return
    dueCount.textContent = 'Ready to review: ' + dueCards.length
    dueList.replaceChildren(...(dueCards.length ? dueCards.map(cardRow) : [q('No cards are ready right now.')]))
  }
  const grade = (card, g) => {
    if (grading.has(card.id) || !dueCards.includes(card)) return
    const send = k.rpc('f17TeachCardReview', { card_id: card.id, grade: g })
    const token = k.scope.capture()
    // The status line belongs to the most recent click. Every completed write owns its own row.
    return k.run(nReview, send && (async () => {
      grading.add(card.id)
      renderDue()
      try {
        const res = await send()
        if (k.scope.live(token)) {
          removedDuringLoad?.add(card.id)
          dueCards = dueCards.filter(c => c.id !== card.id)
        }
        return res
      } finally {
        if (k.scope.live(token)) { grading.delete(card.id); renderDue() }
      }
    }), res => [q('Saved. Next review: ' + res.card.due)])
  }
  function cardRow(card) {
    const answer = txt('p', card.back, { className: 'quiet' })
    answer.hidden = true
    const gradeButtons = [0, 1, 2, 3, 4, 5].map((g) => {
      const b = btn('hgF17TeachGrade-' + safeId(card.id) + '-' + g, String(g), () => grade(card, g))
      b.disabled = grading.has(card.id)
      b.setAttribute('aria-label', 'Grade ' + g)
      return b
    })
    return el('div', { className: 'f17-card' },
      txt('p', card.front),
      answer,
      row(button('Show answer', () => { answer.hidden = false })),
      row(...gradeButtons))
  }
  const loadDue = () => {
    const d = deck.input.value.trim()
    if (!d) return k.fail(nDue, 'Enter a deck name.')
    const removed = removedDuringLoad = new Set()
    return k.run(nDue, k.rpc('f17TeachCardsDue', d), (res) => {
      dueCards = res.cards.filter(card => !removed.has(card.id))
      removedDuringLoad = null
      dueCount = txt('strong', '')
      dueList = el('div', { id: 'hgF17TeachDueList' })
      renderDue()
      return [dueCount, dueList]
    })
  }
  const exportDeck = () => {
    const d = deck.input.value.trim()
    if (!d) return k.fail(nExport, 'Enter a deck name.')
    return k.run(nExport, k.rpc('f17TeachCardsExport', { deck: d }), (res) => {
      saved.exported = { tok: k.scope.capture(), filename: res.filename, text: res.text }
      return [frame('Deck export', 'Rows: ' + res.rows, 'Bytes: ' + res.bytes),
        btn('hgF17TeachExportSave', 'Save file', () => {
          const s = saved.exported
          if (s && k.scope.live(s.tok)) k.save(s.filename, s.text)
        })]
    })
  }

  // -- lesson files --
  const makePackage = (lessonId) => k.run(nPackage, k.rpc('f17TeachLessonPackage', { course_id: courseId, lesson_id: lessonId }), (res) => {
    const tok = k.scope.capture()
    saved.html = { tok, filename: res.filename_html, text: res.html }
    saved.text = { tok, filename: res.filename_txt, text: res.txt }
    const saver = (slot, mime) => () => {
      const s = saved[slot]
      if (s && k.scope.live(s.tok)) k.save(s.filename, s.text, mime)
    }
    return [frame('Lesson file ready', 'Bytes: ' + res.bytes,
      'Content security policy: ' + res.csp,
      'Language: ' + res.a11y.lang + '; headings in order: ' + res.a11y.headings_ok +
        '; images without text: ' + res.a11y.images_without_alt + '; text version: ' + res.a11y.has_text_alternative),
      row(btn('hgF17TeachSaveHtml', 'Save HTML', saver('html', 'text/html')), btn('hgF17TeachSaveText', 'Save text', saver('text', 'text/plain')))]
  })

  // -- courses --
  function stepView(course, step, exercises, used) {
    let base = 'hgF17Step-' + safeId(course.id) + '-' + safeId(step.id)
    while (used.has(base)) base += '_'
    used.add(base)
    const box = el('div', { className: 'f17-step' })
    if (step.kind === 'explain') {
      box.append(txt('p', step.text))
    } else if (step.kind === 'problem') {
      box.append(txt('p', step.text), q('Kind: ' + step.problem_kind))
    } else if (step.kind === 'code') {
      const ex = Array.isArray(exercises) ? exercises.find((e) => e.id === step.exercise_id) : null
      box.append(txt('p', step.text))
      if (ex) box.append(txt('strong', ex.title), txt('p', ex.prompt), txt('pre', ex.starter))
      else box.append(q(exercises === null ? 'Exercises could not be loaded.' : 'Exercise not available.'))
      box.append(q('Running code: NOT_RUN in this build'))
      if (sandboxReason) box.append(q(sandboxReason))
    } else if (step.kind === 'plot') {
      const out = k.result(base + '-plot')
      stepNodes.push(out)
      box.append(txt('p', step.text), q('y = ' + step.expr),
        btn(base + '-plotBtn', 'Plot', () => plotRun(out, { expr: step.expr, x_min: step.x_min, x_max: step.x_max }, () => step.alt, base)),
        out)
    } else if (step.kind === 'card') {
      const out = k.result(base + '-add')
      stepNodes.push(out)
      box.append(txt('p', step.text), txt('p', 'Front: ' + step.front), txt('p', 'Back: ' + step.back),
        btn(base + '-addBtn', 'Add to deck', () => addCard(out, deck.input.value.trim(), step.front, step.back, [])),
        out)
    } else {
      box.append(txt('p', step.text))
    }
    return box
  }
  const courseKids = ({ course, exercises }) => {
    k.forget(stepNodes)
    stepNodes = []
    courseId = course.id
    const used = new Set()
    const kids = [txt('h3', course.title), q(course.summary)]
    for (const lesson of course.lessons) {
      kids.push(txt('h4', lesson.title),
        btn('hgF17TeachPackageBtn-' + safeId(lesson.id), 'Prepare lesson file', () => makePackage(lesson.id)))
      for (const step of lesson.steps) kids.push(stepView(course, step, exercises, used))
    }
    return kids
  }
  const openCourse = (id) => {
    const c = k.client()
    const thunk = c && typeof c.f17TeachCourse === 'function'
      ? async () => {
          const got = await c.f17TeachCourse(id)
          let exercises = []
          const needs = got.course.lessons.some((l) => l.steps.some((s) => s.kind === 'code'))
          if (needs) {
            try { exercises = (await c.f17TeachExercises()).exercises } catch { exercises = null }
          }
          return { course: got.course, exercises }
        }
      : null
    return k.run(nCourse, thunk, courseKids)
  }
  const statusKids = (s) => {
    sandboxReason = s.code_sandbox.reason
    return [frame('Teaching status',
      'Running code: ' + s.code_sandbox.execution + ' in this build',
      s.code_sandbox.reason,
      'Card export formats: ' + s.anki_export_formats.join(', ')),
    txt('strong', 'Courses'),
    row(...s.courses.map((c) => btn('hgF17TeachOpen-' + safeId(c.id), c.title + ' (' + c.lesson_count + (c.lesson_count === 1 ? ' lesson)' : ' lessons)'), () => openCourse(c.id))))]
  }
  const refreshStatus = () => k.run(nStatus, k.rpc('f17TeachStatus'), statusKids)

  section.replaceChildren(
    h('Teaching Studio'),
    p('Courses, formula plots and review cards. All lessons are open. Progress is not saved.', 'quiet'),
    row(btn('hgF17TeachRefreshBtn', 'Refresh status', refreshStatus)),
    nStatus,
    nCourse,
    h('Plot a formula'),
    plotExpr.wrap, plotMin.wrap, plotMax.wrap,
    row(btn('hgF17TeachPlotBtn', 'Plot', freePlot)),
    nPlot,
    h('Cards'),
    deck.wrap, front.wrap, back.wrap, tags.wrap,
    row(
      btn('hgF17TeachCardAddBtn', 'Add card', () => addCard(nAdd, deck.input.value.trim(), front.input.value, back.input.value,
        tags.input.value.split(',').map((t) => t.trim()).filter(Boolean))),
      btn('hgF17TeachDueBtn', 'Ready to review', loadDue),
      btn('hgF17TeachExportBtn', 'Export deck', exportDeck)),
    nAdd, nDue, nReview, nExport,
    nPackage,
  )

  return {
    panel() { void refreshStatus(); return [section] },
    dispose() { k.scope.bump('dispose'); k.clearAll() },
    reset(reason) { k.scope.bump(reason ?? 'reset'); k.clearAll() },
  }
}
