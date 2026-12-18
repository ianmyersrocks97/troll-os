// Charter: 1A-5B, M1-M7, HV4-05, HV4-09 (HANDSFREE_LEVEL = H2).
// Focus 4 Lane 4 — Genesis UI Audio Studio Panel.
// Pure browser ES module importing ONLY from './controls.mjs'.
// Zero external network/CDN calls, zero telemetry, zero streaks/counters (M7).
// Clean offline dormancy on file://.
import { el, p, h, row, button, say } from './controls.mjs'

const OFFLINE = 'Audio studio is offline on this device.'

function audioMime(name){
  const ext = String(name || '').split('.').pop().toLowerCase()
  if (ext === 'mp3') return 'audio/mpeg'
  if (ext === 'ogg') return 'audio/ogg'
  if (ext === 'aac') return 'audio/aac'
  if (ext === 'flac') return 'audio/flac'
  if (ext === 'm4a') return 'audio/mp4'
  if (ext === 'opus') return 'audio/opus'
  return 'audio/wav'
}

export function createAudioPanel(api){
  const coord = api.coordinator
  const live = !!coord?.isLive?.()
  const queue = []
  const edlOps = []
  let loopRange = null

  const fileInput = el('input', { id: 'hgAudioFileInput', type: 'file', accept: '.wav,.mp3,.ogg,.aac,.flac,.m4a,.opus' })
  const queueOut = el('div', { id: 'hgAudioQueueOut' })
  const loopStart = el('input', { id: 'hgAudioLoopStart', type: 'number', placeholder: 'start s' })
  const loopEnd = el('input', { id: 'hgAudioLoopEnd', type: 'number', placeholder: 'end s' })
  const player = el('audio', { id: 'hgAudioPlayer', controls: true, preload: 'metadata' })
  player.ontimeupdate = () => {
    if (loopRange && player.currentTime >= loopRange.end) {
      try { player.currentTime = loopRange.start } catch {}
    }
  }
  const applyLoopBtn = button('Apply loop', () => {
    const s = Number(loopStart.value), e = Number(loopEnd.value)
    if (loopStart.value !== '' && loopEnd.value !== '' && Number.isFinite(s) && Number.isFinite(e) && s >= 0 && e > s) {
      loopRange = { start: s, end: e }
      try {
        player.loop = true
        if (player.currentTime < s || player.currentTime >= e) player.currentTime = s
      } catch {}
    } else {
      loopRange = null
      try { player.loop = false } catch {}
    }
  }); applyLoopBtn.id = 'hgAudioLoopBtn'
  const speed = el('select', { id: 'hgAudioSpeed' })
  for (const v of ['0.75', '1', '1.25', '1.5']) speed.append(el('option', { value: v }, v))
  speed.value = '1'
  speed.onchange = () => { try { player.playbackRate = Number(speed.value) } catch {} }

  function renderQueue(){
    const items = queue.map((q) =>
      el('div', { className: 'hold-frame' },
        el('strong', {}, q.name),
        p(q.url ? ('playable · ' + q.duration) : 'queued', 'quiet')))
    items.push(p('End of queue.', 'quiet'))
    queueOut.replaceChildren(...items)
  }

  fileInput.onchange = async () => {
    const file = fileInput.files?.[0]
    if (!file) return
    if (queue.length >= 64) {
      const evicted = queue.shift()
      if (evicted?.url?.startsWith('blob:')) { try { URL.revokeObjectURL(evicted.url) } catch {} }
    }
    const ab = await file.arrayBuffer()
    let url = null
    try {
      url = URL.createObjectURL(new Blob([ab], { type: audioMime(file.name) }))
    } catch { if (!live) url = 'local://' + file.name }
    if (!live) {
      // 100% offline local playback via <audio> Blob URL (or local fallback).
      queue.push({ name: file.name, url, duration: 'local' })
      renderQueue()
      player.src = url
      say('Offline playback queued: ' + file.name)
      fileInput.value = ''
      return
    }
    try {
      const bytes = new Uint8Array(ab)
      let b64
      if (typeof Buffer === 'function') b64 = Buffer.from(bytes).toString('base64')
      else { let bin = ''; for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]); b64 = btoa(bin) }
      const up = await coord.uploadAudio(file.name, b64)
      const dur = up?.track?.duration_s != null ? (Number(up.track.duration_s).toFixed(1) + 's') : 'server'
      queue.push({ name: file.name, url, duration: dur })
      renderQueue()
      if (url) player.src = url
      say('Uploaded: ' + file.name)
    } catch (e) {
      if (url?.startsWith('blob:')) { try { URL.revokeObjectURL(url) } catch {} }
      say(e.message)
    }
    finally { fileInput.value = '' }
  }

  const edlStart = el('input', { id: 'hgAudioEdlStart', type: 'number', placeholder: 'start s' })
  const edlEnd = el('input', { id: 'hgAudioEdlEnd', type: 'number', placeholder: 'end s' })
  const edlGain = el('input', { id: 'hgAudioEdlGain', type: 'number', placeholder: 'gain', value: '1.0', step: '0.1' })
  const edlOut = el('div', { id: 'hgAudioEdlOut', 'aria-live': 'polite' })
  function renderEdl(){
    edlOut.replaceChildren(
      ...edlOps.map((op, i) =>
        el('div', { className: 'hold-frame' },
          el('strong', {}, 'Op ' + (i + 1) + ' · ' + op.kind),
          p('start ' + op.start + ' · end ' + op.end + ' · gain ' + op.gain, 'quiet'))),
      p(edlOps.length ? (edlOps.length + ' reversible EDL op(s)') : 'No EDL ops yet.', 'quiet'))
  }

  const trimBtn = button('Add trim', async () => {
    const op = { kind: 'add_trim', start: Number(edlStart.value), end: Number(edlEnd.value), gain: Number(edlGain.value) }
    edlOps.push(op)
    renderEdl()
    if (live) {
      try { await coord.audioEdl({ op: 'trim', start: op.start, end: op.end, gain: op.gain }); say('Trim added.') }
      catch (e) { say(e.message) }
    }
  }); trimBtn.id = 'hgAudioTrimBtn'

  const undoBtn = button('Undo op', async () => {
    const op = edlOps.pop()
    renderEdl()
    if (live) {
      try { await coord.audioEdl({ op: 'undo' }); say('Undid: ' + (op ? op.kind : 'nothing')) }
      catch (e) { say(e.message) }
    } else { say(op ? 'Undid local op: ' + op.kind : 'Nothing to undo.') }
  }); undoBtn.id = 'hgAudioUndoBtn'

  const renderBtn = button('Render working copy', async () => {
    if (live) {
      try {
        const res = await coord.audioEdl({ op: 'render', ops: edlOps.slice() })
        const outLabel = res?.download || res?.render?.output_path || 'rendered'
        const outSha = res?.render?.sha256 ? (' · sha256 ' + res.render.sha256.slice(0, 12)) : ''
        renderEdl()
        edlOut.append(p('Rendered working copy: ' + outLabel + outSha, 'quiet'))
        say('Rendered working copy.' + (res && res.download ? ' · ' + res.download : ''))
      } catch (e) { say(e.message) }
    } else {
      say('Offline: ' + edlOps.length + ' reversible op(s) kept locally (no server render).')
    }
  }); renderBtn.id = 'hgAudioRenderBtn'

  const humOut = el('div', { id: 'hgAudioHumOut', 'aria-live': 'polite' })
  const humBtn = button('Analyze hum -> notes', async () => {
    if (!live) { humOut.replaceChildren(p('Offline: hum analysis requires the Coordinator.')); return }
    try {
      humOut.replaceChildren(p('Analyzing hum…', 'quiet'))
      const res = await coord.audioHum({})
      const notes = Array.isArray(res?.notes) ? res.notes : []
      humOut.replaceChildren(
        ...notes.map((n) =>
          el('div', { className: 'hold-frame' },
            el('strong', {}, n.note_name ?? n.note ?? n.pitch ?? 'note'),
            p(n.hz_median != null ? (n.hz_median + ' Hz · midi ' + n.midi) : (n.confidence != null ? 'confidence ' + n.confidence : ''), 'quiet'))),
        p('Hum analysis complete (' + notes.length + ' note(s)).'))
    } catch (e) { humOut.replaceChildren(p(e.message)) }
  }); humBtn.id = 'hgAudioHumBtn'

  const narrationOut = el('div', { id: 'hgAudioNarrationOut', 'aria-live': 'polite' })
  const narrationBtn = button('Clean, level & caption', async () => {
    if (!live) { narrationOut.replaceChildren(p('Offline: narration cleanup requires the Coordinator.')); return }
    try {
      narrationOut.replaceChildren(p('Cleaning, leveling and captioning…', 'quiet'))
      const res = await coord.audioNarration({})
      const kids = [p('Cleaned: ' + (res && res.cleaned ? 'yes' : 'no') + ' · Level: ' + ((res && res.level) ?? 'normal') + ' · Captions: ' + ((res && res.captions) ? res.captions.length : 0))]
      if (res?.srt) kids.push(el('pre', { className: 'quiet', style: 'white-space:pre-wrap;margin:4px 0' }, String(res.srt).slice(0, 600)))
      narrationOut.replaceChildren(...kids)
    } catch (e) { narrationOut.replaceChildren(p(e.message)) }
  }); narrationBtn.id = 'hgAudioNarrationBtn'

  function panel(){
    return [
      h('Audio Studio Panel (H3 · Rank 31-33)'),
      p('Music library, A-B loop, reversible EDL, hum-to-note and narration cleanup. Local <audio> playback works fully offline.', 'quiet'),
      h('Music library & playback (Rank 31 · offline)'),
      el('label', { className: 'line' }, 'Local audio file', fileInput),
      row(loopStart, loopEnd, applyLoopBtn),
      row(speed),
      player,
      queueOut,
      h('Reversible Audio EDL (Ranks 32-33)'),
      el('label', { className: 'line' }, 'Start (s)', edlStart),
      el('label', { className: 'line' }, 'End (s)', edlEnd),
      el('label', { className: 'line' }, 'Gain', edlGain),
      row(trimBtn, undoBtn, renderBtn),
      edlOut,
      h('Hum-to-note (Rank 32)'),
      row(humBtn),
      humOut,
      h('Narration clean, level & captions (Rank 33)'),
      row(narrationBtn),
      narrationOut,
    ]
  }

  return { panel }
}
