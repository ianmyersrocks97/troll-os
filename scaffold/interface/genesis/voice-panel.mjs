// Charter: 1A-5B, M1-M7, HV4-05, HV4-09 (HANDSFREE_LEVEL = H3).
// Focus 4 Lane 4 — Genesis UI Voice & Session Panel.
// Pure browser ES module importing ONLY from './controls.mjs'.
// Zero external network/CDN calls, zero telemetry, zero streaks/counters (M7).
// Clean offline dormancy on file://.
import { el, p, h, row, button, say } from './controls.mjs'

const OFFLINE = 'Voice panel is offline on this device.'

function earconFreqs(kind){
  switch (kind) {
    case 'listening': return [660, 880]
    case 'done': return [880, 1100]
    case 'error': return [165, 220]
    case 'waiting_confirm': return [523, 659]
    case 'mic_off': return [330]
    case 'stopped': return [440, 330]
    default: return [440]
  }
}

// Synthesizes a short local Web Audio oscillator earcon. Returns false
// silently when quiet is true or no AudioContext is available (offline dormancy).
export function playEarcon(kind, { quiet = false, reduced = false, audioCtxFactory = null } = {}){
  if (quiet) return false
  const AudioContext = globalThis.AudioContext || globalThis.webkitAudioContext
  if (!AudioContext) return false
  const Ctx = audioCtxFactory || AudioContext
  let ctx
  try { ctx = new Ctx() } catch { return false }
  try {
    const freqs = earconFreqs(kind)
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = reduced ? 'sine' : 'square'
    const now = ctx.currentTime
    let t = now
    for (let i = 0; i < freqs.length; i++) {
      osc.frequency.setValueAtTime(freqs[i], t)
      gain.gain.setValueAtTime(0.08, t)
      gain.gain.exponentialRampToValueAtTime(0.001, t + 0.18)
      t += 0.12
    }
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.start(now)
    osc.stop(t + 0.05)
    osc.onended = () => { try { ctx.close() } catch {} }
    return true
  } catch {
    try { ctx.close() } catch {}
    return false
  }
}

export function createVoicePanel(api){
  const state = {
    micEnabled: false,
    quiet: false,
    voiceState: 'idle',
    rotation: 'DORMANT',
    solar: 'day',
  }
  const coord = api.coordinator
  const live = !!coord?.isLive?.()
  const selLabel = () => {
    const s = api.state?.activeSelection
    if (s == null) return '—'
    return s && typeof s.label === 'string' ? s.label : String(s)
  }
  // Never caches or writes api.state.activeSelection — always read live so it
  // is preserved across voice <-> text transitions and barge-in stops.
  const stateBadge = el('span', { id: 'hgVoiceStateBadge', role: 'status', 'aria-live': 'polite' }, 'idle')
  const rotationBadge = el('span', { id: 'hgRotationBadge', 'aria-live': 'polite' }, 'DORMANT')
  const solarBadge = el('span', { id: 'hgSolarBadge', 'aria-live': 'polite' }, 'day')
  const selectionNote = el('span', { id: 'hgVoiceSelectionNote' }, selLabel())
  function refreshBadges(){
    stateBadge.textContent = state.voiceState
    rotationBadge.textContent = state.rotation
    solarBadge.textContent = state.solar
    selectionNote.textContent = selLabel()
  }
  async function refresh(){
    if (!live) return
    try {
      const st = await coord.voiceStatus()
      state.voiceState = st.voice_state ?? st.state ?? state.voiceState
      state.rotation = st.rotation ?? st.harmonia_rotation ?? state.rotation
      state.solar = st.solar ?? st.solar_phase ?? state.solar
      refreshBadges()
    } catch {}
  }
  if (live) refresh()

  const micToggle = button('Mic off', async () => {
    if (!live) { say(OFFLINE); return }
    try {
      state.micEnabled = !state.micEnabled
      await coord.setVoiceMic(state.micEnabled)
      micToggle.textContent = state.micEnabled ? 'Mic on' : 'Mic off'
      state.voiceState = state.micEnabled ? 'listening' : 'idle'
      refreshBadges()
      playEarcon(state.micEnabled ? 'listening' : 'mic_off', { quiet: state.quiet })
      say(state.micEnabled ? 'Microphone on.' : 'Microphone off.')
    } catch (e) { say(e.message) }
  }); micToggle.id = 'hgMicToggle'

  const quietToggle = button('Quiet mode', async () => {
    if (!live) { say(OFFLINE); return }
    try {
      state.quiet = !state.quiet
      await coord.setVoiceQuiet(state.quiet)
      quietToggle.textContent = state.quiet ? 'Quiet mode on' : 'Quiet mode off'
      refreshBadges()
      say(state.quiet ? 'Quiet mode on.' : 'Quiet mode off.')
    } catch (e) { say(e.message) }
  }); quietToggle.id = 'hgQuietToggle'

  const stopBtn = button('Barge-in Stop', async () => {
    const selection = api.state?.activeSelection
    api.stopLocal?.()
    try {
      if (live) await coord.voiceBargeIn(selection)
      state.voiceState = 'idle'
      refreshBadges()
      playEarcon('stopped', { quiet: state.quiet })
      say('Barge-in stop · selection preserved: ' + selLabel())
    } catch (e) { say(e.message) }
  }, 'primary'); stopBtn.id = 'hgVoiceStopBtn'

  const cmdInput = el('input', { id: 'hgVoiceCmdInput', type: 'text', placeholder: 'Ask Trollie or use a voice control' })
  const cmdBtn = button('Run voice command', async () => {
    const text = cmdInput.value.trim()
    if (/^(?:stop|cancel|pause)[.!]?$/i.test(text)) api.stopLocal?.()
    if (!live) { say(OFFLINE); return }
    if (!text) return say('Say a command first.')
    try {
      state.voiceState = 'listening'; refreshBadges()
      const res = await coord.sendVoiceCommand(text, api.state?.activeSelection)
      state.voiceState = res?.state ?? 'idle'
      if (res?.rotation) state.rotation = res.rotation
      refreshBadges()
      playEarcon('done', { quiet: state.quiet })
      if(res?.route==='free_text' && api.runIntent){
        cmdInput.value=''
        return api.runIntent(text,'speech')
      }
      intentOut.replaceChildren(p((res?.spoken_summary ?? res?.reply ?? ('Command: ' + (res?.command ?? text))), 'quiet'))
      say('Voice command run: ' + text)
    } catch (e) {
      state.voiceState = 'error'; refreshBadges()
      playEarcon('error', { quiet: state.quiet })
      say(e.message)
    }
  }); cmdBtn.id = 'hgVoiceCmdBtn'

  const speakText = el('input', { id: 'hgVoiceSpeakText', type: 'text', placeholder: 'Text to speak aloud' })
  const speakBtn = button('Speak reply', async () => {
    if (!live) { say(OFFLINE); return }
    const text = speakText.value.trim()
    if (!text) return say('Nothing to speak.')
    try {
      state.voiceState = 'speaking'; refreshBadges()
      await coord.speakVoice(text, 3)
      state.voiceState = 'idle'; refreshBadges()
      playEarcon('done', { quiet: state.quiet })
    } catch (e) {
      state.voiceState = 'error'; refreshBadges()
      playEarcon('error', { quiet: state.quiet })
      say(e.message)
    }
  }); speakBtn.id = 'hgVoiceSpeakBtn'

  const upload = el('input', { id: 'hgVoiceUpload', type: 'file', accept: '.wav' })
  upload.onchange = async () => {
    const file = upload.files?.[0]
    if (!file) return
    if (!live) { say(OFFLINE); upload.value = ''; return }
    try {
      state.voiceState = 'listening'; refreshBadges()
      if(api.speech?.fromFile){
        try{return await api.speech.fromFile(file)}
        finally{state.voiceState='idle'; refreshBadges()}
      }
      const ab = await file.arrayBuffer()
      const bytes = new Uint8Array(ab)
      let b64
      if (typeof Buffer === 'function') b64 = Buffer.from(bytes).toString('base64')
      else { let bin = ''; for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]); b64 = btoa(bin) }
      const res=await coord.sendVoiceUtterance(b64, api.state?.activeSelection)
      state.voiceState = 'idle'; refreshBadges()
      playEarcon('done', { quiet: state.quiet })
      if(res?.route==='free_text' && res?.stt?.text && api.runIntent)return api.runIntent(res.stt.text,'speech')
      if(res?.route==='no_speech')return say('I could not hear speech. Try again closer to the microphone.')
      if(res?.route==='ignored')return say('Voice input is off or the sound was filtered as an echo.')
      say('Utterance sent: ' + file.name)
    } catch (e) {
      state.voiceState = 'error'; refreshBadges()
      playEarcon('error', { quiet: state.quiet })
      say(e.message)
    } finally { upload.value = '' }
  }

  const intentInput = el('input', { id: 'hgVoiceIntentInput', type: 'text', placeholder: 'What are we finishing right now?' })
  const doneWhenInput = el('input', { id: 'hgVoiceDoneWhenInput', type: 'text', placeholder: 'Done when...' })
  const intentOut = el('div', { id: 'hgVoiceOut', 'aria-live': 'polite' })

  const intentStartBtn = button('Start intent', async () => {
    if (!live) { say(OFFLINE); return }
    try {
      await coord.harmoniaIntent(intentInput.value, doneWhenInput.value)
      state.rotation = 'ACTIVE'; refreshBadges()
      playEarcon('done', { quiet: state.quiet })
      intentOut.replaceChildren(
        p('Intent anchored: ' + intentInput.value + (doneWhenInput.value ? ' · done when ' + doneWhenInput.value : ''), 'quiet'))
    } catch (e) {
      intentOut.replaceChildren(p(e.message))
      playEarcon('error', { quiet: state.quiet })
    }
  }); intentStartBtn.id = 'hgVoiceIntentStart'

  const intentReadbackBtn = button('What was I doing?', async () => {
    if (!live) { intentOut.replaceChildren(p('Offline: no active intent anchor on this device.')); return }
    try {
      const res = await coord.harmoniaIntentReadback()
      const msg = res?.spoken_summary || (res?.intent ? String(res.intent) : 'No active intent anchor.')
      intentOut.replaceChildren(p(msg, 'quiet'))
      playEarcon('waiting_confirm', { quiet: state.quiet })
    } catch (e) {
      intentOut.replaceChildren(p(e.message))
      playEarcon('error', { quiet: state.quiet })
    }
  }); intentReadbackBtn.id = 'hgVoiceIntentReadback'

  const windDownBtn = button('Wind down', async () => {
    if (!live) { say(OFFLINE); return }
    try {
      const res = await coord.harmoniaWindDown({ mode: 'wind_down' })
      state.rotation = res?.rotation ?? 'CONSOLIDATING'; refreshBadges()
      intentOut.replaceChildren(p('Wind down snapshot saved · rotation ' + state.rotation, 'quiet'))
      playEarcon('stopped', { quiet: state.quiet })
      say('Wind down complete.')
    } catch (e) { say(e.message) }
  }); windDownBtn.id = 'hgVoiceWindDownBtn'

  const notNowBtn = button('Not now', async () => {
    if (!live) { say(OFFLINE); return }
    try {
      await coord.harmoniaOverride('not_now', null, null)
      refreshBadges()
      say('Non-urgent voice items held.')
    } catch (e) { say(e.message) }
  }); notNowBtn.id = 'hgVoiceNotNowBtn'

  const digestOut = el('div', { id: 'hgVoiceDigestOut' })
  const digestBtn = button('Load digest', async () => {
    if (!live) {
      digestOut.replaceChildren(p('Offline: morning digest requires the loopback Coordinator.'))
      return
    }
    try {
      digestOut.replaceChildren(p('Loading digest…', 'quiet'))
      const res = await coord.harmoniaDigest()
      const items = Array.isArray(res?.items) ? res.items : (res ? [res] : [])
      const rendered = items.map((it) =>
        el('div', { className: 'hold-frame' },
          el('strong', {}, it.heading ?? it.item ?? String(it)),
          p(it.body ?? it.text ?? '', 'quiet')))
      digestOut.replaceChildren(...rendered, p('End of digest.', 'quiet'))
      playEarcon('done', { quiet: state.quiet })
    } catch (e) {
      digestOut.replaceChildren(p(e.message))
      playEarcon('error', { quiet: state.quiet })
    }
  }); digestBtn.id = 'hgVoiceDigestBtn'

  function handleVoiceEvent(ev){
    if (!ev || typeof ev !== 'object') return
    const { type, payload } = ev
    if (type === 'voice_state') state.voiceState = (payload && (payload.state ?? payload.voice_state)) ?? state.voiceState
    else if (type === 'rotation') state.rotation = payload?.rotation ?? state.rotation
    else if (type === 'solar') state.solar = payload?.solar ?? state.solar
    else if (type === 'listening') state.voiceState = 'listening'
    else if (type === 'done') state.voiceState = 'idle'
    else if (type === 'error') state.voiceState = 'error'
    else if (type === 'mic_off') state.micEnabled = false
    refreshBadges()
    if (type === 'listening') playEarcon('listening', { quiet: state.quiet })
    else if (type === 'done') playEarcon('done', { quiet: state.quiet })
    else if (type === 'error') playEarcon('error', { quiet: state.quiet })
    else if (type === 'stopped') playEarcon('stopped', { quiet: state.quiet })
    else if (type === 'mic_off') playEarcon('mic_off', { quiet: state.quiet })
  }

  function panel(){
    refreshBadges()
    if (live) refresh()
    return [
      h('Voice & Session Panel (H3 · handsfree)'),
      p('Closed-grammar voice commands, intent anchor, wind-down and morning digest. All audio is local Web Audio synthesis; nothing leaves this device.', 'quiet'),
      row(stateBadge, rotationBadge, solarBadge),
      el('label', { className: 'line' }, 'Active selection', selectionNote),
      row(micToggle, quietToggle, stopBtn),
      h('Ask Trollie or use a voice control'),
      row(cmdInput, cmdBtn),
      row(speakText, speakBtn),
      el('label', { className: 'line' }, 'Upload utterance (.wav)', upload),
      h('Intent anchor & wind-down (1A / 1B · H3 / H5)'),
      el('label', { className: 'line' }, 'Intent', intentInput),
      el('label', { className: 'line' }, 'Done when', doneWhenInput),
      row(intentStartBtn, intentReadbackBtn, windDownBtn, notNowBtn),
      intentOut,
      h('Finite morning digest (2B · H4)'),
      row(digestBtn),
      digestOut,
    ]
  }

  return { panel, handleVoiceEvent, state, refresh }
}
