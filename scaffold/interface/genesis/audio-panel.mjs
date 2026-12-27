// Charter: 1A-5B, M1-M7, HV4-05, HV4-09 (HANDSFREE_LEVEL = H2).
// Focus 4 Lane 4 — Genesis UI Audio Studio Panel.
// Pure browser ES module importing ONLY from './controls.mjs'.
// Zero external network/CDN calls, zero telemetry, zero streaks/counters (M7).
// Clean offline dormancy on file://.
import { el, p, h, row, button, say } from './controls.mjs'

const MAX_AUDIO = 32 * 1024 * 1024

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
  let revision = 0, pending = false, ticket = null, trackId = null
  const urls = new Set()
  function release(url){
    if (urls.delete(url)) { try { URL.revokeObjectURL(url) } catch {} }
  }
  function playable(blob){
    const url = URL.createObjectURL(blob)
    urls.add(url)
    return url
  }
  function busy(value){
    pending = value
    for (const node of [fileInput, trimBtn, undoBtn, renderBtn, humBtn, narrationBtn]) node.disabled = value
  }
  function reset(){
    revision++
    busy(false)
    ticket = trackId = loopRange = null
    player.pause()
    player.loop = false
    player.playbackRate = 1
    speed.value = '1'
    if (player.removeAttribute) player.removeAttribute('src')
    else player.src = ''
    player.load()
    for (const url of urls) release(url)
    fileInput.value = loopStart.value = loopEnd.value = edlStart.value = edlEnd.value = ''
    edlGain.value = '1.0'
    queue.length = edlOps.length = 0
    queueOut.replaceChildren()
    edlOut.replaceChildren()
    humOut.replaceChildren()
    narrationOut.replaceChildren()
    resultOut.replaceChildren()
    resultUrl = null
  }

  async function bind(current){
    if (!live) return true
    const status = await coord.audioStatus()
    if (!current()) return false
    const {profile_generation, stop_generation} = status
    if (!status.can_mutate || !Number.isSafeInteger(profile_generation) || !Number.isSafeInteger(stop_generation)
        || (ticket && (ticket.profile_generation !== profile_generation || ticket.stop_generation !== stop_generation))) {
      reset()
      say('Audio session changed. Select your recording again.')
      return false
    }
    ticket = {profile_generation, stop_generation}
    return true
  }

  // Serialize edits, re-check the session before publishing any result, and
  // ignore late completions after STOP, guest entry or a profile change.
  async function act(run, publish, failure, uploading=false){
    if (pending) return
    if (live && !uploading && !trackId) return say('Select a recording to edit.')
    const start = revision, current = () => start === revision
    busy(true)
    try {
      if (!await bind(current) || !current()) return
      const response = await run({...ticket, ...(trackId ? {track_id:trackId} : {})}, current)
      if (!current()) return
      if (response?.ok === false) throw Error('This action needs review.')
      if (!await bind(current) || !current()) return
      publish(response)
    } catch (e) {
      if (!current()) return
      if ([403,404,409,423].includes(e?.status)) reset()
      else {
        failure?.()
        if (ticket && live) {
          try { if (!await bind(current) || !current()) return }
          catch { if (!current()) return; reset() }
        }
      }
      say('Audio action did not finish. Check the recording and current session.')
    } finally {
      if (current()) busy(false)
    }
  }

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

  let pickerRevision = null
  fileInput.onclick = () => { pickerRevision = revision }
  fileInput.oncancel = () => { pickerRevision = null }
  fileInput.onchange = async () => {
    const selected = pickerRevision
    pickerRevision = null
    const file = fileInput.files?.[0]
    fileInput.value = ''
    if (!file || (selected !== null && selected !== revision)) return
    if (file.size === 0 || file.size > MAX_AUDIO) return say('Select a nonempty audio file up to 32 MiB.')
    let url = null, queued = false
    try {
      await act(async (session, current) => {
        const ab = await file.arrayBuffer()
        if (!current()) return
        if (!ab.byteLength || ab.byteLength > MAX_AUDIO || (file.size != null && file.size !== ab.byteLength)) {
          throw Error('Recording size changed.')
        }
        url = playable(new Blob([ab], {type:audioMime(file.name)}))
        if (!live) return {}
        const {profile_generation, stop_generation} = session
        return coord.uploadAudio(file.name, ab, {profile_generation, stop_generation})
      }, up => {
        if (live && !up?.track_id) throw Error('Recording was not saved.')
        if (queue.length >= 64) release(queue.shift().url)
        const duration = up?.track?.duration_s != null ? (Number(up.track.duration_s).toFixed(1) + 's') : 'local'
        queue.push({name:file.name, url, duration})
        queued = true
        trackId = up?.track_id ?? null
        edlOps.length = 0
        edlOut.replaceChildren()
        humOut.replaceChildren()
        narrationOut.replaceChildren()
        clearResult()
        loopRange = null
        player.loop = false
        loopStart.value = loopEnd.value = ''
        renderQueue()
        player.src = url
        say(live ? 'Recording added.' : 'Recording ready for local playback.')
      }, null, true)
    } finally {
      if (!queued) release(url)
    }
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

  const trimBtn = button('Add trim', () => {
    const op = {kind:'add_trim', start:Number(edlStart.value), end:Number(edlEnd.value), gain:Number(edlGain.value)}
    return act(session => live ? coord.audioEdl({...session, op:'trim', start:op.start, end:op.end, gain:op.gain}) : null,
      () => { edlOps.push(op); invalidateResult(); say('Trim added.') })
  }); trimBtn.id = 'hgAudioTrimBtn'

  const undoBtn = button('Undo op', () =>
    act(session => live ? coord.audioEdl({...session, op:'undo'}) : null,
      () => { const op = edlOps.pop(); invalidateResult(); say(op ? 'Last edit undone.' : 'Nothing to undo.') })
  ); undoBtn.id = 'hgAudioUndoBtn'

  const resultOut = el('div',{id:'hgAudioResultOut','aria-live':'polite'})
  let resultUrl = null
  function clearResult(){
    if (resultUrl && player.src === resultUrl) {
      player.pause()
      if (queue.length) player.src = queue[queue.length - 1].url
      else if (player.removeAttribute) player.removeAttribute('src')
      else player.src = ''
      player.load()
    }
    release(resultUrl)
    resultUrl = null
    resultOut.replaceChildren()
  }
  function invalidateResult(){
    clearResult()
    renderEdl()
    narrationOut.replaceChildren()
  }
  async function withOutput(request, current){
    const res = await request
    if (!current()) return
    if (!res?.output_url || typeof res.task_id !== 'string' || !res.task_id) throw Error('Missing working copy.')
    const blob = await coord.audioOutput(res.task_id)
    if (!blob?.size) throw Error('Empty working copy.')
    if (current()) return {...res, blob}
  }
  function showResult(res){
    clearResult()
    if (!res?.blob) return
    resultUrl = playable(res.blob)
    const ext = {'audio/mpeg':'mp3','audio/flac':'flac','audio/ogg':'ogg'}[res.blob.type] || 'wav'
    const name = 'hive-audio.' + ext
    player.src = resultUrl
    resultOut.append(el('a', {href:resultUrl, download:name}, 'Save the working copy'))
  }
  const renderBtn = button('Render working copy', () => {
    if (!live) return say('Edits are kept locally. Connect to HIVE to render audio.')
    if (pending) return
    invalidateResult()
    return act((session,current) => withOutput(coord.audioEdl({...session, op:'render', ops:edlOps.slice()}), current),
      res => {
        showResult(res)
        renderEdl()
        edlOut.append(p('Rendered working copy.', 'quiet'))
        say('Rendered working copy.')
      }, invalidateResult)
  }); renderBtn.id = 'hgAudioRenderBtn'

  const humOut = el('div', { id: 'hgAudioHumOut', 'aria-live': 'polite' })
  const humBtn = button('Analyze hum -> notes', () => {
    if (!live) { humOut.replaceChildren(p('Connect to HIVE to analyze a recording.')); return }
    return act(session => {
      humOut.replaceChildren(p('Analyzing hum…', 'quiet'))
      return coord.audioHum(session)
    }, res => {
      const notes = Array.isArray(res?.notes) ? res.notes : []
      humOut.replaceChildren(
        ...notes.map((n) =>
          el('div', { className: 'hold-frame' },
            el('strong', {}, n.note_name ?? n.note ?? n.pitch ?? 'note'),
            p(n.hz_median != null ? (n.hz_median + ' Hz · midi ' + n.midi) : (n.confidence != null ? 'confidence ' + n.confidence : ''), 'quiet'))),
        p('Hum analysis complete (' + notes.length + ' note(s)).'))
    }, () => humOut.replaceChildren())
  }); humBtn.id = 'hgAudioHumBtn'

  const narrationOut = el('div', { id: 'hgAudioNarrationOut', 'aria-live': 'polite' })
  const narrationBtn = button('Clean, level & caption', () => {
    if (!live) { narrationOut.replaceChildren(p('Connect to HIVE for narration cleanup.')); return }
    if (pending) return
    invalidateResult()
    return act((session,current) => {
      narrationOut.replaceChildren(p('Cleaning, leveling and captioning…', 'quiet'))
      return withOutput(coord.audioNarration(session), current)
    }, res => {
      showResult(res)
      const kids = [p('Cleaned: ' + (res?.cleaned ? 'yes' : 'no') + ' · Level: ' + (res?.level ?? 'normal') + ' · Captions: ' + (res?.captions?.length ?? 0))]
      if (res?.srt) kids.push(el('pre', { className: 'quiet', style: 'white-space:pre-wrap;margin:4px 0' }, String(res.srt).slice(0, 600)))
      narrationOut.replaceChildren(...kids)
    }, invalidateResult)
  }); narrationBtn.id = 'hgAudioNarrationBtn'

  function panel(){
    return [
      h('Audio Studio'),
      p(live ? 'Listen to a recording, edit a copy or turn a hum into notes. Your original stays on this device.' :
        'Listen and set a loop offline. Editing and analysis need the local HIVE connection.', 'quiet'),
      h('Recording and playback'),
      el('label', { className: 'line' }, 'Local audio file', fileInput),
      row(loopStart, loopEnd, applyLoopBtn),
      row(speed),
      player,
      resultOut,
      queueOut,
      h('Edit a copy'),
      el('label', { className: 'line' }, 'Start (s)', edlStart),
      el('label', { className: 'line' }, 'End (s)', edlEnd),
      el('label', { className: 'line' }, 'Gain', edlGain),
      row(trimBtn, undoBtn, renderBtn),
      edlOut,
      h('Find notes in a hum'),
      row(humBtn),
      humOut,
      h('Narration clean, level & captions (Rank 33)'),
      row(narrationBtn),
      narrationOut,
    ]
  }

  return { panel, reset }
}
