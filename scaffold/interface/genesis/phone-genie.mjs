// Single-Genie Phone Interface: one transforming stop-motion Genie at a time.
// Zero WebGL; uses genie-core.mjs single-body rule + actor-clock.mjs stepped exposure cadence.
// Dual transport: Android native bridge (window.GenieAndroid), loopback PC HTTP (/phone), or offline demo.

import {createLibrary, createBus, splitAllowed} from './genie-core.mjs'
import {createActorClock, LIFE_MS} from './spatial/actor-clock.mjs'
import shapes from './shapes.json'
import phoneForms from './phone-forms.json'
import genieForms from './genie-forms.json'

const $ = id => document.getElementById(id)
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]'])
const DEFAULT_BREATHE = [
  '      .====.      ',
  '    .*######*.    ',
  '   +#@: .. :@#+   ',
  '   +@#: ** :#@+   ',
  '    +#%@@@@%#+    ',
  '     :*@@@@*:     ',
  '      .=##=.      ',
  '        ::        ',
]
const QUICK_CHIPS = [
  'Status',
  'Inspect photo',
  'Draft notes',
  'Build APK',
  'Delete old drafts',
  'Stop',
]
const PREVIEW_TOOLS = ['tool-bench', 'tool-lens', 'tool-anvil', 'tool-desk', 'tool-lyre', 'tool-scale']

function makeIdempotencyKey() {
  if (globalThis.crypto?.randomUUID) return 'ph-' + globalThis.crypto.randomUUID()
  return 'ph-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10)
}

function readCoordinatorMeta() {
  try {
    if (location.protocol !== 'http:' || !LOOPBACK_HOSTS.has(location.hostname)) return null
    const raw = document.querySelector('meta[name="hg-coordinator"]')?.getAttribute('content')
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed?.baseUrl || !parsed?.token) return null
    const url = new URL(parsed.baseUrl)
    if (url.protocol !== 'http:' || !LOOPBACK_HOSTS.has(url.hostname)) return null
    return {baseUrl: url.origin, token: String(parsed.token)}
  } catch { return null }
}

function createOfflineDemoTransport() {
  let seq = 0
  let stopLatched = false
  let active = null
  const queue = []
  const receipts = []
  const classify = text => {
    const t = text.toLowerCase()
    if (/photo|image|crop|inspect|scan/.test(t)) return ['tool-lens', 'lens']
    if (/build|forge|render|apk|mesh/.test(t)) return ['tool-anvil', 'anvil']
    if (/note|doc|draft|write|pdf/.test(t)) return ['tool-desk', 'desk']
    if (/audio|music|song|voice/.test(t)) return ['tool-lyre', 'lyre']
    if (/compare|plan|schedule/.test(t)) return ['tool-scale', 'scale']
    if (/file|vault|backup|save/.test(t)) return ['tool-chest', 'chest']
    return ['tool-bench', 'bench']
  }
  const snap = () => ({
    ok: true,
    single_body: true,
    active_task: active,
    active_form: stopLatched ? 'tool-shield' : active ? active.active_form : 'breathe',
    tool_form: stopLatched ? 'shield' : active ? active.tool_form : 'idle',
    queue_depth: queue.length,
    queued_preview: queue.slice(0, 6).map(t => ({task_id: t.task_id, text: t.text, tool_form: t.tool_form})),
    pending_approval: active && active.state === 'waiting_approval' ? active : null,
    recent_receipts: receipts.slice(0, 5),
    stop_latched: stopLatched,
    device_id: 'offline-demo',
    paired_devices_count: 0,
    hardware_tested: false,
  })
  return {
    mode: 'offline',
    label: 'Offline Demo',
    async getState() { return snap() },
    async sendCommand(text, _idemp) {
      if (/^\s*(stop|halt)\s*$/i.test(text)) {
        stopLatched = true
        if (active) { active.state = 'stopped'; active.active_form = 'tool-shield'; receipts.unshift(active); active = null }
        return {...snap(), disposition: 'stopped'}
      }
      if (stopLatched) stopLatched = false
      const [shapeId, tool] = classify(text)
      const needsAppr = /\b(approve|delete|remove|publish|ship|send)\b/i.test(text)
      const task = {
        task_id: `demo-${++seq}`,
        revision: 1,
        text,
        tool_form: tool,
        active_form: needsAppr ? 'tool-orb' : shapeId,
        state: needsAppr ? 'waiting_approval' : 'active',
        needs_approval: needsAppr,
      }
      if (!active) { active = task; return {...snap(), disposition: 'active', task} }
      queue.push(task)
      return {...snap(), disposition: 'queued', queue_position: queue.length, task}
    },
    async approve(taskId, decision, revision) {
      if (!active || active.task_id !== taskId || active.revision !== revision) {
        throw Error('Task changed — refresh first.')
      }
      active.revision += 1
      if (decision === 'approve' && active.state === 'waiting_approval') {
        active.state = 'active'
        active.active_form = 'tool-' + active.tool_form
      } else {
        active.state = decision === 'reject' ? 'rejected' : 'completed'
        receipts.unshift({...active})
        active = queue.shift() || null
        if (active) {
          active.state = active.needs_approval ? 'waiting_approval' : 'active'
          active.active_form = active.needs_approval ? 'tool-orb' : 'tool-' + active.tool_form
        }
      }
      return snap()
    },
    async stop() {
      stopLatched = true
      if (active) { active.state = 'stopped'; receipts.unshift({...active}); active = null }
      return snap()
    },
    async pair(_bundle) {
      throw Error('Open from your PC Coordinator or Android companion app to pair live.')
    },
  }
}

function createTransport() {
  const bridge = globalThis.GenieAndroid
  if (bridge && typeof bridge.getState === 'function') {
    const parse = raw => {
      const obj = typeof raw === 'string' ? JSON.parse(raw) : raw
      if (obj && obj.ok === false) throw Error(obj.error || obj.detail || 'Bridge error')
      return obj
    }
    return {
      mode: 'android',
      label: 'PC Paired',
      getState: async () => parse(bridge.getState()),
      sendCommand: async (text, idemp) => parse(bridge.sendCommand(text, idemp)),
      approve: async (id, decision, rev) => parse(bridge.approve(id, decision, rev)),
      stop: async () => parse(bridge.stop()),
      pair: async bundle => parse(bridge.pair(typeof bundle === 'string' ? bundle : JSON.stringify(bundle))),
    }
  }
  const meta = readCoordinatorMeta()
  if (meta) {
    const req = async (path, method = 'GET', body) => {
      const headers = {'X-HG-Token': meta.token}
      const init = {method, headers, cache: 'no-store'}
      if (body !== undefined) { headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body) }
      const res = await fetch(meta.baseUrl + path, init)
      const data = await res.json().catch(() => ({}))
      if (!res.ok) throw Error(data?.detail || `HTTP ${res.status}`)
      return data
    }
    return {
      mode: 'http',
      label: 'PC Local',
      getState: () => req('/api/v4/phone/state'),
      sendCommand: (text, idemp) => req('/api/v4/phone/command', 'POST', {text, idempotency_key: idemp}),
      approve: (id, decision, rev) => req('/api/v4/phone/approve', 'POST', {task_id: id, decision, revision: rev}),
      stop: () => req('/api/v4/phone/stop', 'POST', {}),
      pair: async () => req('/api/v4/phone/pair/start', 'POST', {device_name: 'Phone Browser'}),
    }
  }
  return createOfflineDemoTransport()
}

function getFramesForShape(library, formId) {
  const shape = library.get(formId) || library.trigger(formId)
  if (shape?.source === 'frames' && shape.frames?.length) {
    return {frames: shape.frames, fps: Math.min(8, Math.max(2, shape.fps || 6))}
  }
  if (formId === 'joy' || formId === 'broken' || formId === 'perk' || formId === 'sleep') {
    const gf = genieForms.find(g => g.on === formId || g.id === 'genie-' + formId)
    if (gf?.frames?.length) return {frames: gf.frames, fps: 4}
  }
  return {frames: [DEFAULT_BREATHE], fps: 2}
}

function drawAsciiFrame(canvas, rows, colour, beat) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const dpr = Math.min(devicePixelRatio || 1, 2)
  const rect = canvas.getBoundingClientRect()
  const w = Math.max(160, Math.round(rect.width || 300))
  const h = Math.max(160, Math.round(rect.height || 260))
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr)
    canvas.height = Math.round(h * dpr)
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  const maxCols = Math.max(1, ...rows.map(r => r.length))
  const cellW = Math.floor((w * 0.9) / maxCols)
  const cellH = Math.floor((h * 0.86) / Math.max(1, rows.length))
  const fontSize = Math.max(6, Math.min(24, Math.min(cellW * 1.55, cellH)))
  ctx.font = `700 ${fontSize}px Glyph, ui-monospace, monospace`
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  const bobY = Math.sin(beat * 0.9) * 3
  const stepX = (w * 0.9) / maxCols
  const stepY = Math.min(fontSize * 1.12, (h * 0.88) / Math.max(1, rows.length))
  const startY = h / 2 - ((rows.length - 1) * stepY) / 2 + bobY
  const startX = w / 2 - ((maxCols - 1) * stepX) / 2
  ctx.fillStyle = colour
  for (let r = 0; r < rows.length; r++) {
    const line = rows[r]
    for (let c = 0; c < line.length; c++) {
      const ch = line[c]
      if (ch && ch !== ' ') ctx.fillText(ch, startX + c * stepX, startY + r * stepY)
    }
  }
}

function startPhoneGenie() {
  const library = createLibrary([...shapes, ...phoneForms])
  const bus = createBus(library, {allow: e => (e.type === 'split' && !splitAllowed('genie') ? 'One body at this tier.' : null)})
  const clock = createActorClock()
  const transport = createTransport()
  const canvas = $('genie-canvas')
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches

  let activeForm = 'breathe'
  let currentState = null
  let timer = 0
  let currentBeat = 0
  let pollHandle = 0

  function formColour(form) {
    if (form === 'tool-shield' || form === 'broken') return '#ff5d7c'
    if (form === 'tool-orb') return '#ffc27a'
    if (form === 'joy') return '#6ff0da'
    return '#8fe6ff'
  }

  function renderNow() {
    const {frames} = getFramesForShape(library, activeForm)
    const idx = reduced ? 0 : currentBeat % frames.length
    drawAsciiFrame(canvas, frames[idx], formColour(activeForm), reduced ? 0 : currentBeat)
  }

  function scheduleTick() {
    clearTimeout(timer)
    if (reduced || activeForm === 'tool-shield' || activeForm === 'sleep') return
    const now = performance.now()
    const {fps} = getFramesForShape(library, activeForm)
    const delay = clock.delay(now, Math.min(8, Math.max(2, fps)))
    if (delay === null) return
    timer = setTimeout(() => {
      currentBeat = clock.beat(performance.now(), Math.min(8, Math.max(2, fps)))
      renderNow()
      scheduleTick()
    }, delay)
  }

  function morphTo(formId) {
    activeForm = formId || 'breathe'
    $('form-pill').textContent = activeForm
    clock.begin(performance.now(), LIFE_MS)
    currentBeat = 0
    renderNow()
    scheduleTick()
  }

  function applyState(snap) {
    currentState = snap
    const connPill = $('conn-pill')
    connPill.textContent = snap.stop_latched ? 'STOPPED' : transport.label
    connPill.classList.toggle('stopped', Boolean(snap.stop_latched))
    const q = Number(snap.queue_depth) || 0
    $('queue-pill').textContent = `${q} waiting on PC`
    morphTo(snap.active_form || 'breathe')

    const card = $('context-card')
    const body = $('context-body')
    const actions = $('card-actions')
    const progWrap = $('progress-wrap')
    const progBar = $('progress-bar')
    actions.replaceChildren()

    if (snap.stop_latched) {
      $('caption').textContent = 'Stopped — waiting for you on PC.'
      $('sub').textContent = 'Single body halted · clear STOP on PC or send a command in demo.'
      card.hidden = true
      progWrap.hidden = true
      return
    }
    const task = snap.active_task
    if (!task) {
      $('caption').textContent = q > 0 ? `Next queued task starting... (${q} waiting)` : 'One Genie, ready.'
      $('sub').textContent = 'Single body mode · extra tasks wait on your PC'
      card.hidden = true
      progWrap.hidden = true
      return
    }

    $('caption').textContent = task.text
    $('sub').textContent = task.state === 'waiting_approval' ? 'Needs your approval' : `Working as ${task.tool_form} · rev ${task.revision}`
    card.hidden = false
    card.classList.toggle('approval', task.state === 'waiting_approval')
    $('context-title').textContent = task.state === 'waiting_approval' ? 'NEEDS APPROVAL' : 'ACTIVE TASK'
    body.textContent = q > 0 ? `${task.text} (${q} more queued on PC)` : task.text
    progWrap.hidden = task.state === 'waiting_approval'
    progBar.style.width = task.state === 'active' ? '62%' : '0%'

    if (task.state === 'waiting_approval') {
      const appr = document.createElement('button')
      appr.type = 'button'; appr.className = 'primary'; appr.textContent = 'Approve'
      appr.onclick = () => decide(task, 'approve')
      const rej = document.createElement('button')
      rej.type = 'button'; rej.className = 'warn'; rej.textContent = 'Reject'
      rej.onclick = () => decide(task, 'reject')
      actions.append(appr, rej)
    } else {
      const done = document.createElement('button')
      done.type = 'button'; done.className = 'primary'; done.textContent = 'Mark Done'
      done.onclick = () => decide(task, 'complete')
      const cancel = document.createElement('button')
      cancel.type = 'button'; cancel.textContent = 'Reject'
      cancel.onclick = () => decide(task, 'reject')
      actions.append(done, cancel)
    }
  }

  async function decide(task, decision) {
    try {
      const snap = await transport.approve(task.task_id, decision, task.revision)
      applyState(snap)
    } catch (e) {
      $('caption').textContent = String(e.message || e)
    }
  }

  async function sendText(rawText) {
    const text = String(rawText || '').trim()
    if (!text) return
    $('cmd-input').value = ''
    try {
      const snap = await transport.sendCommand(text, makeIdempotencyKey())
      applyState(snap)
      if (snap.disposition === 'queued') {
        $('sub').textContent = `Queued #${snap.queue_position} on PC — one Genie at a time.`
      }
    } catch (e) {
      $('caption').textContent = String(e.message || e)
    }
  }

  // Chips: quick commands + offline tool morph preview when idle
  const chipsEl = $('chips')
  for (const label of QUICK_CHIPS) {
    const b = document.createElement('button')
    b.type = 'button'; b.textContent = label
    b.onclick = () => sendText(label)
    chipsEl.append(b)
  }
  if (transport.mode === 'offline') {
    for (const tool of PREVIEW_TOOLS) {
      const b = document.createElement('button')
      b.type = 'button'; b.textContent = tool.replace('tool-', 'Morph: ')
      b.onclick = () => {
        if (!currentState?.active_task) { morphTo(tool); $('sub').textContent = `Previewing ${tool} (single body)` }
      }
      chipsEl.append(b)
    }
  }

  $('prompt').addEventListener('submit', e => { e.preventDefault(); sendText($('cmd-input').value) })
  $('btn-stop').addEventListener('click', async () => {
    try { applyState(await transport.stop()) } catch (e) { $('caption').textContent = String(e.message || e) }
  })
  $('btn-mic').addEventListener('click', () => {
    const SR = globalThis.SpeechRecognition || globalThis.webkitSpeechRecognition
    if (!SR) { $('sub').textContent = 'Voice API unavailable here — tap a quick chip or type.'; return }
    try {
      const rec = new SR()
      rec.lang = 'en-US'; rec.interimResults = false
      rec.onresult = ev => { const txt = ev.results?.[0]?.[0]?.transcript; if (txt) sendText(txt) }
      rec.onerror = () => { $('sub').textContent = 'Voice input unavailable — use quick chips.' }
      morphTo('perk')
      rec.start()
    } catch { $('sub').textContent = 'Voice input unavailable — use quick chips.' }
  })

  // Pairing modal
  $('btn-pair').addEventListener('click', () => { $('pair-modal').hidden = false; $('pair-status').textContent = '' })
  $('btn-pair-cancel').addEventListener('click', () => { $('pair-modal').hidden = true })
  $('btn-pair-go').addEventListener('click', async () => {
    try {
      const raw = $('pair-input').value.trim()
      const res = await transport.pair(raw ? JSON.parse(raw) : {})
      $('pair-status').textContent = res.pairing_bundle
        ? 'Pairing bundle created: ' + JSON.stringify(res.pairing_bundle)
        : 'Paired successfully!'
      applyState(await transport.getState())
    } catch (e) {
      $('pair-status').textContent = String(e.message || e)
    }
  })

  async function refresh() {
    try { applyState(await transport.getState()) } catch (e) { $('sub').textContent = String(e.message || e) }
  }

  refresh()
  if (transport.mode !== 'offline') pollHandle = setInterval(refresh, 4000)
  addEventListener('resize', renderNow)
  addEventListener('pagehide', () => { clearTimeout(timer); clearInterval(pollHandle) })
  $('app').dataset.ready = 'true'
  globalThis.phoneGenie = {
    get state() { return currentState },
    get activeForm() { return activeForm },
    get bus() { return bus },
    transportMode: transport.mode,
    sendText,
    morphTo,
    refresh,
  }
}

startPhoneGenie()
