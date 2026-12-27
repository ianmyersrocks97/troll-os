// Single-Genie Phone Interface: one transforming stop-motion Genie at a time.
// Zero WebGL; uses genie-core.mjs single-body rule + actor-clock.mjs stepped exposure cadence.

import {createLibrary, createBus, splitAllowed} from './genie-core.mjs'
import {createActorClock, LIFE_MS} from './spatial/actor-clock.mjs'
import {createTransport, STATUS_LABELS, isStopText} from './phone-transports.mjs'
import shapes from './shapes.json'
import phoneForms from './phone-forms.json'
import genieForms from './genie-forms.json'

const $ = id => document.getElementById(id)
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
const QUICK_CHIPS = ['Status', 'Inspect photo', 'Draft notes', 'Build APK', 'Delete old drafts', 'Stop']
const PREVIEW_TOOLS = ['tool-bench', 'tool-lens', 'tool-anvil', 'tool-desk', 'tool-lyre', 'tool-scale']

function makeIdempotencyKey() {
  if (globalThis.crypto?.randomUUID) return 'ph-' + globalThis.crypto.randomUUID()
  return 'ph-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10)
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
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr)
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  const maxCols = Math.max(1, ...rows.map(r => r.length))
  const fontSize = Math.max(6, Math.min(24, Math.min(Math.floor((w * 0.9) / maxCols) * 1.55, Math.floor((h * 0.86) / Math.max(1, rows.length)))))
  ctx.font = `700 ${fontSize}px Glyph, ui-monospace, monospace`
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
  const bobY = Math.sin(beat * 0.9) * 3
  const stepX = (w * 0.9) / maxCols
  const stepY = Math.min(fontSize * 1.12, (h * 0.88) / Math.max(1, rows.length))
  const startY = h / 2 - ((rows.length - 1) * stepY) / 2 + bobY
  const startX = w / 2 - ((maxCols - 1) * stepX) / 2
  ctx.fillStyle = colour
  for (let r = 0; r < rows.length; r++) {
    const line = rows[r]
    for (let c = 0; c < line.length; c++) if (line[c] && line[c] !== ' ') ctx.fillText(line[c], startX + c * stepX, startY + r * stepY)
  }
}

function startPhoneGenie() {
  const library = createLibrary([...shapes, ...phoneForms])
  const bus = createBus(library, {allow: e => (e.type === 'split' && !splitAllowed('genie') ? 'One body at this tier.' : null)})
  const clock = createActorClock()
  const transport = createTransport()
  const canvas = $('genie-canvas')
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches

  let activeForm = 'breathe', currentState = null, timer = 0, currentBeat = 0, pollHandle = 0, inFlightRefresh = false, clockStarts = 0, incompleteStopWarning = null
  const formColour = form => form === 'tool-shield' || form === 'broken' ? '#ff5d7c' : form === 'tool-orb' ? '#ffc27a' : form === 'joy' ? '#6ff0da' : '#8fe6ff'
  const activeIncompleteMsg = (snap = currentState) => incompleteStopWarning || (snap?.stop_incomplete ? ((Array.isArray(snap.stop_errors) && snap.stop_errors.length) ? snap.stop_errors.join('; ') : 'PC shutdown was incomplete') : null)

  function renderNow() {
    const {frames} = getFramesForShape(library, activeForm)
    drawAsciiFrame(canvas, frames[reduced ? 0 : currentBeat % frames.length], formColour(activeForm), reduced ? 0 : currentBeat)
  }

  function scheduleTick() {
    clearTimeout(timer)
    if (reduced || activeForm === 'tool-shield' || activeForm === 'sleep') return
    const {fps} = getFramesForShape(library, activeForm)
    const delay = clock.delay(performance.now(), Math.min(8, Math.max(2, fps)))
    if (delay === null) return
    timer = setTimeout(() => { currentBeat = clock.beat(performance.now(), Math.min(8, Math.max(2, fps))); renderNow(); scheduleTick() }, delay)
  }

  function morphTo(formId, {force = false} = {}) {
    const next = formId || 'breathe'
    $('form-pill').textContent = next
    if (!force && next === activeForm) return
    activeForm = next
    clock.begin(performance.now(), LIFE_MS)
    clockStarts++
    currentBeat = 0
    renderNow()
    scheduleTick()
  }

  function renderIncompleteStopCard(msg) {
    morphTo('tool-shield')
    $('caption').textContent = 'STOP incomplete — ' + msg
    $('sub').textContent = 'Shutdown was incomplete — retry STOP or verify PC shutdown.'
    const card = $('context-card'), body = $('context-body'), actions = $('card-actions')
    actions.replaceChildren()
    card.hidden = false; card.classList.add('approval')
    $('context-title').textContent = 'INCOMPLETE SHUTDOWN'
    body.textContent = msg
    const retryBtn = document.createElement('button')
    retryBtn.type = 'button'; retryBtn.className = 'primary'; retryBtn.textContent = 'Retry STOP'
    retryBtn.onclick = runStop
    actions.append(retryBtn)
    $('progress-wrap').hidden = true
  }

  function updateConnPill(stopLatched = false) {
    const status = transport.getStatus()
    const hasIncomplete = Boolean(activeIncompleteMsg())
    const connPill = $('conn-pill')
    let text = STATUS_LABELS[status] || status
    if (hasIncomplete) {
      text = status === 'disconnected' ? (stopLatched ? 'STOPPED · Disconnected' : 'Disconnected')
        : (status === 'unpaired' || status === 'revoked' || status === 'auth_error') ? text
          : 'STOP INCOMPLETE'
    } else if (stopLatched) {
      text = status === 'disconnected' ? 'STOPPED · Disconnected'
        : (status === 'unpaired' || status === 'revoked' || status === 'auth_error') ? text
          : 'STOPPED'
    }
    connPill.textContent = text
    connPill.classList.toggle('stopped', Boolean(hasIncomplete || stopLatched || status === 'revoked' || status === 'forbidden' || status === 'auth_error'))
    const resetBtn = $('btn-pair-reset')
    if (resetBtn) resetBtn.hidden = !(transport.mode === 'android' && (status === 'paired' || status === 'revoked' || status === 'forbidden' || status === 'disconnected'))
  }

  function applyState(snap) {
    currentState = snap
    updateConnPill(Boolean(snap.stop_latched))
    const q = Number(snap.queue_depth) || 0
    $('queue-pill').textContent = `${q} waiting on PC`
    const incMsg = activeIncompleteMsg(snap)
    if (incMsg) { renderIncompleteStopCard(incMsg); return }
    morphTo(snap.active_form || 'breathe')

    const card = $('context-card'), body = $('context-body'), actions = $('card-actions')
    const progWrap = $('progress-wrap'), progBar = $('progress-bar')
    actions.replaceChildren()

    if (snap.stop_latched) {
      if (transport.mode === 'offline') {
        $('caption').textContent = 'Stopped — offline demo halted.'
        $('sub').textContent = 'Tap Clear STOP & Resume to continue.'
        card.hidden = false; card.classList.remove('approval')
        $('context-title').textContent = 'OFFLINE STOP'
        body.textContent = q > 0 ? `${q} waiting task${q === 1 ? '' : 's'} paused in local queue.` : 'Resume offline demo when ready.'
        const resBtn = document.createElement('button')
        resBtn.type = 'button'; resBtn.className = 'primary'; resBtn.textContent = 'Clear STOP & Resume'
        resBtn.onclick = resumeQueue
        actions.append(resBtn)
      } else {
        $('caption').textContent = 'Stopped — waiting for you on PC.'
        $('sub').textContent = 'Single body halted · clear STOP on PC to resume queued work.'
        card.hidden = true
      }
      progWrap.hidden = true
      return
    }
    const task = snap.active_task
    if (!task) {
      if (q > 0) {
        $('caption').textContent = `${q} task${q === 1 ? '' : 's'} paused in PC queue.`
        $('sub').textContent = 'STOP cleared · resume explicitly when ready.'
        card.hidden = false; card.classList.remove('approval')
        $('context-title').textContent = 'PAUSED QUEUE'
        body.textContent = `${q} waiting task${q === 1 ? '' : 's'} ready on your PC.`
        const resBtn = document.createElement('button')
        resBtn.type = 'button'; resBtn.className = 'primary'; resBtn.textContent = 'Resume Next'
        resBtn.onclick = resumeQueue
        actions.append(resBtn)
      } else {
        $('caption').textContent = 'One Genie, ready.'
        $('sub').textContent = transport.mode === 'offline' ? 'Offline demo · extra tasks wait in local queue' : 'Single body mode · extra tasks wait on your PC'
        card.hidden = true
      }
      progWrap.hidden = true
      return
    }

    $('caption').textContent = task.text
    $('sub').textContent = task.state === 'waiting_approval' ? 'Needs your approval' : `Governed task on PC (${task.tool_form} · rev ${task.revision}) · mark done when complete`
    card.hidden = false
    card.classList.toggle('approval', task.state === 'waiting_approval')
    $('context-title').textContent = task.state === 'waiting_approval' ? 'NEEDS APPROVAL' : 'ACTIVE TASK'
    body.textContent = q > 0 ? `${task.text} (${q} more queued on PC)` : task.text
    const hasRealProgress = typeof task.progress === 'number' && Number.isFinite(task.progress) && task.progress > 0
    progWrap.hidden = !hasRealProgress
    if (hasRealProgress) progBar.style.width = `${Math.round(Math.max(0, Math.min(1, task.progress)) * 100)}%`

    if (task.state === 'waiting_approval') {
      const appr = document.createElement('button'); appr.type = 'button'; appr.className = 'primary'; appr.textContent = 'Approve'; appr.onclick = () => decide(task, 'approve')
      const rej = document.createElement('button'); rej.type = 'button'; rej.className = 'warn'; rej.textContent = 'Reject'; rej.onclick = () => decide(task, 'reject')
      actions.append(appr, rej)
    } else {
      const done = document.createElement('button'); done.type = 'button'; done.className = 'primary'; done.textContent = 'Mark Done'; done.onclick = () => decide(task, 'complete')
      const cancel = document.createElement('button'); cancel.type = 'button'; cancel.textContent = 'Reject'; cancel.onclick = () => decide(task, 'reject')
      actions.append(done, cancel)
    }
  }

  function handleError(e) {
    if (e?.stale) return
    updateConnPill(Boolean(currentState?.stop_latched))
    if (incompleteStopWarning) renderIncompleteStopCard(incompleteStopWarning)
    else $('caption').textContent = String(e?.message || e)
  }
  async function runStop() {
    try { const snap = await transport.stop(); incompleteStopWarning = null; applyState(snap) }
    catch (e) { if (!e?.stale) incompleteStopWarning = String(e?.message || 'STOP shutdown incomplete'); handleError(e) }
  }
  async function decide(task, decision) { try { applyState(await transport.approve(task.task_id, decision, task.revision, task.effect_id)) } catch (e) { handleError(e) } }
  async function resumeQueue() {
    try { const snap = await transport.resume(); if (!snap.stop_latched && !snap.stop_incomplete) incompleteStopWarning = null; applyState(snap) }
    catch (e) { handleError(e) }
  }

  async function sendText(rawText) {
    const text = String(rawText || '').trim()
    if (!text) return
    $('cmd-input').value = ''
    const stopOp = isStopText(text)
    try {
      const snap = await transport.sendCommand(text, makeIdempotencyKey())
      if (stopOp) incompleteStopWarning = null
      applyState(snap)
      if (snap.disposition === 'queued') $('sub').textContent = `Queued #${snap.queue_position} on PC — one Genie at a time.`
    } catch (e) {
      if (stopOp && !e?.stale) incompleteStopWarning = String(e?.message || 'STOP shutdown incomplete')
      handleError(e)
    }
  }

  const chipsEl = $('chips')
  for (const label of QUICK_CHIPS) {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = label; b.onclick = () => sendText(label); chipsEl.append(b)
  }
  if (transport.mode === 'offline') {
    for (const tool of PREVIEW_TOOLS) {
      const b = document.createElement('button'); b.type = 'button'; b.textContent = tool.replace('tool-', 'Morph: ')
      b.onclick = () => { if (!currentState?.active_task) { morphTo(tool, {force: true}); $('sub').textContent = `Previewing ${tool} (single body)` } }
      chipsEl.append(b)
    }
  }

  $('prompt').addEventListener('submit', e => { e.preventDefault(); sendText($('cmd-input').value) })
  $('btn-stop').addEventListener('click', runStop)
  $('btn-mic').addEventListener('click', async () => {
    if (transport.mode === 'offline' || transport.mode === 'android' || navigator.onLine === false) {
      $('sub').textContent = 'Offline / local mode: cloud speech disabled — use quick chips or type.'
      return
    }
    const SR = globalThis.SpeechRecognition || globalThis.webkitSpeechRecognition
    if (!SR || typeof SR.available !== 'function') { $('sub').textContent = 'On-device speech unavailable — use quick chips or type.'; return }
    try {
      const avail = await SR.available({langs: ['en-US'], processLocally: true})
      if (avail !== 'available') { $('sub').textContent = 'On-device speech unavailable — use quick chips or type.'; return }
      const rec = new SR()
      rec.lang = 'en-US'; rec.interimResults = false; rec.processLocally = true
      rec.onresult = ev => { const txt = ev.results?.[0]?.[0]?.transcript; if (txt) sendText(txt) }
      rec.onerror = () => { $('sub').textContent = 'Voice input unavailable — use quick chips.' }
      morphTo('perk', {force: true})
      rec.start()
    } catch { $('sub').textContent = 'On-device speech unavailable — use quick chips or type.' }
  })

  $('btn-pair').addEventListener('click', () => { updateConnPill(Boolean(currentState?.stop_latched)); $('pair-modal').hidden = false; $('pair-status').textContent = '' })
  $('btn-pair-cancel').addEventListener('click', () => { $('pair-modal').hidden = true })
  $('btn-pair-reset').addEventListener('click', async () => {
    try {
      await transport.unpair(); $('pair-input').value = ''; currentState = null; incompleteStopWarning = null
      applyState({ok: true, active_task: null, active_form: 'breathe', queue_depth: 0, stop_latched: false})
      $('pair-status').textContent = 'Unpaired. Paste a fresh PC pairing bundle to re-pair.'
    } catch (e) { $('pair-status').textContent = String(e.message || e) }
  })
  $('btn-pair-go').addEventListener('click', async () => {
    try {
      const raw = $('pair-input').value.trim()
      const res = await transport.pair(raw ? JSON.parse(raw) : {})
      incompleteStopWarning = null
      $('pair-input').value = ''
      $('pair-status').textContent = res.pairing_bundle ? 'Pairing bundle created: ' + JSON.stringify(res.pairing_bundle) : 'Paired successfully!'
      updateConnPill(false)
      if (!res.pairing_bundle) await refresh()
    } catch (e) {
      if (e?.stale) return
      const msg = String(e.message || e)
      if (e?.errorCode === 'pairing_expired' || e?.errorCode === 'pairing_invalid' || /expired|used|consumed|invalid pairing_secret/i.test(msg)) $('pair-input').value = ''
      $('pair-status').textContent = msg; updateConnPill(Boolean(currentState?.stop_latched))
    }
  })

  async function refresh() {
    if (inFlightRefresh) return
    if (transport.mode === 'android' && transport.getStatus() === 'unpaired') { updateConnPill(false); $('caption').textContent = 'Not paired yet — tap Pair to connect.'; return }
    inFlightRefresh = true
    try { applyState(await transport.getState()) }
    catch (e) {
      if (e?.stale) return
      updateConnPill(Boolean(currentState?.stop_latched)); $('sub').textContent = String(e.message || e)
    }
    finally { inFlightRefresh = false }
  }

  morphTo('breathe', {force: true})
  refresh()
  if (transport.mode !== 'offline') pollHandle = setInterval(refresh, 4000)
  addEventListener('resize', renderNow)
  addEventListener('pagehide', () => { clearTimeout(timer); clearInterval(pollHandle) })
  $('app').dataset.ready = 'true'
  globalThis.phoneGenie = {
    get state() { return currentState }, get activeForm() { return activeForm }, get clockStarts() { return clockStarts },
    get connStatus() { return transport.getStatus() }, get incompleteStop() { return incompleteStopWarning }, get bus() { return bus }, transportMode: transport.mode,
    sendText, morphTo, refresh, resumeQueue,
  }
}

startPhoneGenie()
