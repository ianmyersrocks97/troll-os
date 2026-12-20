// Charter: 1A-5B, M1-M7, B11, B18, B21, B22, DEC-28 (HANDSFREE_LEVEL = H3).
// Focus 9 — Genesis UI Inspect Layer (B22), Weekly Report (B18), User Routing Override (B11),
// 30-Day Holding/Oblivion Drawer (DEC-28) & 16 GB VRAM Fit-Trial Model Seats (§5.1).
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, calm plain-text copy.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const CONFIRM_OBLIVION_PHRASE = 'CONFIRM OBLIVION'
const D10_SHADOW_NOTE = 'Learned router runs in read-only shadow mode. D10 prevents auto-promotion without a user-signed grant.'

function textNode(tag, text, attr = {}) {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}

function formatUsd(val) {
  const n = Number(val)
  return Number.isFinite(n) ? n.toFixed(2) : '0.00'
}

function formatUtc(val) {
  if (val == null || val === '') return 'not set'
  const num = Number(val)
  if (Number.isFinite(num) && num > 0) {
    const ms = num < 1e12 ? num * 1000 : num
    const d = new Date(ms)
    if (!Number.isNaN(d.getTime())) {
      return d.toISOString().slice(0, 19).replace('T', ' ') + ' UTC'
    }
  }
  return String(val)
}

function formatShadowPrediction(sp) {
  if (sp == null) return 'No shadow prediction recorded yet.'
  if (typeof sp === 'string') return sp.trim() || 'No shadow prediction recorded yet.'
  if (typeof sp !== 'object') return String(sp)
  const label = sp.shadow_label ?? sp.label ?? sp.prediction ?? null
  if (!label) return 'No shadow prediction recorded yet.'
  const parts = [String(label)]
  const conf = sp.shadow_confidence ?? sp.confidence
  if (conf != null && Number.isFinite(Number(conf))) {
    parts.push('confidence ' + Number(conf).toFixed(2))
  }
  if (sp.disagreed === true) parts.push('disagreed with deterministic route')
  else if (sp.disagreed === false) parts.push('matched deterministic route')
  if (sp.p2_exact_lock === true) parts.push('P2 exact lock')
  return parts.join(' · ')
}

function extractShadowLatest(whyRes, entry, shadowRes) {
  if (whyRes?.shadow_prediction != null) return whyRes.shadow_prediction
  if (entry?.shadow_prediction != null) return entry.shadow_prediction
  if (shadowRes && typeof shadowRes === 'object') {
    if (shadowRes.shadow_prediction != null) return shadowRes.shadow_prediction
    if (shadowRes.latest != null) return shadowRes.latest
    if (shadowRes.last_entry != null) return shadowRes.last_entry
    const log = Array.isArray(shadowRes.shadow_log)
      ? shadowRes.shadow_log
      : (Array.isArray(shadowRes.entries) ? shadowRes.entries : null)
    if (log && log.length) return log[log.length - 1]
  }
  return null
}

function extractRetentionItems(res) {
  if (Array.isArray(res)) return res
  if (!res || typeof res !== 'object') return []
  if (Array.isArray(res.items)) return res.items
  if (Array.isArray(res.entries)) return res.entries
  if (Array.isArray(res.holding)) return res.holding
  return []
}

function isP07State(state) {
  const s = String(state ?? '').toUpperCase()
  return s === 'P07_HOLDING' || s === 'P07'
}

function isP08State(state) {
  const s = String(state ?? '').toUpperCase()
  return s === 'P08_OBLIVION_QUEUE' || s === 'P08'
}

function normalizeSeats(res) {
  if (!res || typeof res !== 'object') return []
  if (Array.isArray(res.seats)) {
    return res.seats.map((s) => (s && typeof s === 'object' ? s : { seat_id: String(s) }))
  }
  if (res.seats && typeof res.seats === 'object') {
    return Object.entries(res.seats).map(([seatId, obj]) => ({
      seat_id: seatId,
      ...(obj && typeof obj === 'object' ? obj : {}),
    }))
  }
  if (Array.isArray(res.items)) return res.items
  return []
}

function seatPolicyText(seat) {
  if (typeof seat?.policy === 'string' && seat.policy.trim()) return seat.policy.trim()
  const tags = []
  if (seat?.on_demand_only) tags.push('on_demand_only')
  if (seat?.night_or_idle_only) tags.push('night_or_idle_only')
  if (seat?.idle_or_night_for_long_ctx) tags.push('idle_or_night_for_long_ctx')
  return tags.length ? tags.join(', ') : 'standard'
}

function validSeatTiming(probe, limit = null) {
  if (probe?.status !== 'MEASURED' || probe.max_tokens !== 16) return false
  if (limit !== null && (probe.context_tokens !== limit || probe.prompt_tokens !== limit - 16)) return false
  const { completion_tokens: n, elapsed_ms: ms, tok_per_s: rate, ttft_ms: first } = probe
  const halfStep = limit === null ? .005 : .00005
  return Number.isInteger(n) && n >= 1 && n <= 16
    && Number.isFinite(ms) && ms > 0 && ms <= (limit === null ? 30000 : 300000)
    && Number.isFinite(first) && first >= 0 && first <= ms
    && Number.isFinite(rate) && rate > 0
    && (rate - halfStep) * (ms - .05) <= n * 1000
    && (rate + halfStep) * (ms + .05) >= n * 1000
}

function seatMeasurementText(seat) {
  const explicit = seat?.measurement_status ?? seat?.status
  const m = seat?.measurements
  if (explicit === 'MEASURED') {
    const probe = m?.short_probe
    const count = probe?.completion_tokens
    const speed = probe?.tok_per_s
    const first = probe?.ttft_ms
    const short = validSeatTiming(probe)
      ? 'Short run · ' + count + (count === 1 ? ' token' : ' tokens') + ' · ' + speed.toFixed(2)
        + ' tok/s · ' + Math.round(first) + ' ms to first token'
      : 'Short run · NOT_RUN'
    const contexts = ['32k', '128k', '512k']
    const tiers = contexts.map(key => {
      const tier = m?.[key]
      const limit = Number.parseInt(key, 10) * 1024
      if (!validSeatTiming(tier, limit)) return 'NOT_RUN'
      const rate = tier.tok_per_s
      return rate.toFixed(rate < 0.1 ? 4 : 2) + ' tok/s · ' + Math.round(tier.ttft_ms) + ' ms to first token'
    })
    return short + ' · ' + (tiers.every(value => value === 'NOT_RUN')
      ? contexts.join(' / ') + ' NOT_RUN'
      : contexts.map((key, i) => key + ' ' + tiers[i]).join(' · '))
  }
  return 'NOT_RUN'
}

function attachFieldId(labelNode, id, placeholder = '') {
  const kids = labelNode?._children ?? labelNode?.children ?? []
  let field = null
  for (let i = 0; i < kids.length; i++) {
    if (kids[i]?.tagName === 'INPUT') { field = kids[i]; break }
  }
  if (!field && typeof labelNode?.querySelector === 'function') {
    field = labelNode.querySelector('input')
  }
  if (field) {
    field.id = id
    if (placeholder) field.placeholder = placeholder
  }
  return field
}

export function createInspectPanel(api = {}) {
  const isLive = () => !!api?.coordinator?.isLive?.()

  let inspectOpen = false
  let lastWeeklySpeech = ''

  const section = el('section', {
    id: 'f9-inspect',
    'aria-label': 'Inspect Layer, Weekly Report and Routing Override',
  })

  // 1. B22 One-Gesture Inspect Layer
  const inspectDetail = el('div', { id: 'hgInspectDetail', 'aria-live': 'polite', hidden: true })
  const shadowSummary = el('div', { id: 'hgShadowSummary', 'aria-live': 'polite' })

  function renderShadowSummary(shadowRes, latestShadow) {
    const kids = [
      textNode('strong', 'Learned Router Shadow View (Read-Only)'),
      textNode('p', D10_SHADOW_NOTE, { className: 'quiet' }),
    ]
    if (!isLive()) {
      kids.push(textNode('p', OFFLINE, { className: 'quiet' }))
    } else if (shadowRes && typeof shadowRes === 'object') {
      const total = Array.isArray(shadowRes.shadow_log)
        ? shadowRes.shadow_log.length
        : (Array.isArray(shadowRes.entries)
          ? shadowRes.entries.length
          : (shadowRes.total_observations ?? shadowRes.count ?? 0))
      const modelVer = shadowRes.version ?? shadowRes.artifact_version ?? 'none'
      const prov = shadowRes.provenance ?? 'unloaded'
      kids.push(textNode('p', 'Artifact: ' + String(modelVer) + ' · Provenance: ' + String(prov) + ' · Observations: ' + String(total), { className: 'quiet' }))
      kids.push(textNode('p', 'Latest shadow prediction: ' + formatShadowPrediction(latestShadow), { className: 'quiet' }))
    } else {
      kids.push(textNode('p', 'Latest shadow prediction: ' + formatShadowPrediction(latestShadow), { className: 'quiet' }))
    }
    shadowSummary.replaceChildren(...kids)
  }

  const inspectToggleBtn = button('Inspect last route', async () => {
    inspectOpen = !inspectOpen
    inspectDetail.hidden = !inspectOpen
    inspectToggleBtn.setAttribute('aria-expanded', String(inspectOpen))
    inspectToggleBtn.textContent = inspectOpen ? 'Hide inspect details' : 'Inspect last route'
    if (!inspectOpen) {
      say('Inspect layer closed.')
      return
    }

    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4RouteWhy === 'function')) {
      inspectDetail.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Inspect Layer (B22)'),
          textNode('p', OFFLINE, { className: 'quiet' })),
        textNode('p', 'End of inspect.', { className: 'quiet' })
      )
      renderShadowSummary(null, null)
      say(OFFLINE)
      return
    }

    try {
      const whyRes = await coord.v4RouteWhy()
      let shadowRes = null
      if (typeof coord?.v4RouterShadow === 'function') {
        try {
          shadowRes = await coord.v4RouterShadow()
        } catch {
          shadowRes = null
        }
      }
      const entry = whyRes?.last_entry ?? whyRes?.entry ?? whyRes ?? {}
      const actionId = String(entry.action_id ?? whyRes?.action_id ?? 'none')
      const target = String(entry.target ?? whyRes?.target ?? 'none')
      const mode = String(entry.mode ?? whyRes?.mode ?? 'none')
      const costUsd = formatUsd(entry.cost_usd ?? whyRes?.cost_usd ?? 0)
      const whySpoken = String(whyRes?.why_spoken ?? entry.why_line ?? 'No routed action recorded yet.')
      const latestShadow = extractShadowLatest(whyRes, entry, shadowRes)
      const shadowText = formatShadowPrediction(latestShadow)

      inspectDetail.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Latest Routed Action'),
          textNode('p', 'Action ID: ' + actionId, { className: 'quiet' }),
          textNode('p', 'Target: ' + target + ' · Mode: ' + mode + ' · Cost: $' + costUsd, { className: 'quiet' }),
          textNode('p', 'Why: ' + whySpoken, { className: 'quiet' }),
          textNode('p', 'Shadow prediction: ' + shadowText, { className: 'quiet' })),
        textNode('p', 'End of inspect.', { className: 'quiet' })
      )
      renderShadowSummary(shadowRes, latestShadow)
      say('Inspect layer opened.')
    } catch (e) {
      inspectDetail.replaceChildren(
        textNode('p', String(e?.message ?? e)),
        textNode('p', 'End of inspect.', { className: 'quiet' })
      )
      say(String(e?.message ?? e))
    }
  })
  inspectToggleBtn.id = 'hgInspectToggleBtn'
  inspectToggleBtn.setAttribute('aria-expanded', 'false')
  inspectToggleBtn.setAttribute('aria-controls', 'hgInspectDetail')

  // 2. B18 Weekly Capability Report
  const weeklyOut = el('div', { id: 'hgWeeklyReportOut', 'aria-live': 'polite' })

  function renderWeeklyReport(res) {
    const report = res?.b18_weekly ?? res?.weekly ?? res ?? {}
    const learned = Array.isArray(report.learned) ? report.learned.map(String) : []
    const nowZero = Array.isArray(report.now_zero_model) ? report.now_zero_model.map(String) : []
    const retired = Array.isArray(report.retired) ? report.retired.map(String) : []
    const estRaw = report.estimated_seconds
    const estNum = estRaw != null && Number.isFinite(Number(estRaw)) ? Number(estRaw) : null
    const builtSpeech = [
      'Weekly capability report.',
      learned.length ? 'Learned: ' + learned.join(', ') + '.' : 'Nothing new learned.',
      nowZero.length ? 'Now zero-model: ' + nowZero.join(', ') + '.' : 'Nothing newly zero-model.',
      retired.length ? 'Retired: ' + retired.join(', ') + '.' : 'Nothing retired.',
    ].join(' ')
    const speechText = String(report.speech_text ?? '').trim() || builtSpeech
    lastWeeklySpeech = speechText

    const durationLine = estNum != null
      ? 'Estimated duration: ' + estNum.toFixed(1) + 's (under 60s budget)'
      : 'Estimated duration: under 60s budget'

    weeklyOut.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Weekly Capability Report (B18)'),
        textNode('p', 'Learned: ' + (learned.length ? learned.join(', ') : 'none'), { className: 'quiet' }),
        textNode('p', 'Now zero-model: ' + (nowZero.length ? nowZero.join(', ') : 'none'), { className: 'quiet' }),
        textNode('p', 'Retired: ' + (retired.length ? retired.join(', ') : 'none'), { className: 'quiet' }),
        textNode('p', durationLine, { className: 'quiet' }),
        textNode('p', 'Spoken text: ' + speechText, { className: 'quiet' })),
      textNode('p', 'End of weekly report.', { className: 'quiet' })
    )
    return speechText
  }

  const weeklyReportBtn = button('Load weekly report', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4EpisodesReport === 'function')) {
      weeklyOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    try {
      const res = await coord.v4EpisodesReport()
      renderWeeklyReport(res)
      say('Weekly report loaded.')
    } catch (e) {
      weeklyOut.replaceChildren(textNode('p', String(e?.message ?? e)))
      say(String(e?.message ?? e))
    }
  })
  weeklyReportBtn.id = 'hgWeeklyReportBtn'

  const weeklySpeakBtn = button('Speak weekly report', async () => {
    const coord = api?.coordinator
    const hasVoiceSpeak = typeof coord?.voiceSpeak === 'function'
    const hasSpeakVoice = typeof coord?.speakVoice === 'function'
    if (!(isLive() && (hasVoiceSpeak || hasSpeakVoice))) {
      say(OFFLINE)
      return
    }
    try {
      let textToSpeak = lastWeeklySpeech
      if (!textToSpeak && typeof coord?.v4EpisodesReport === 'function') {
        const res = await coord.v4EpisodesReport()
        textToSpeak = renderWeeklyReport(res)
      }
      if (!textToSpeak) textToSpeak = 'Weekly capability report has no new updates.'
      if (hasVoiceSpeak) {
        await coord.voiceSpeak({ text: textToSpeak })
      } else {
        await coord.speakVoice(textToSpeak, 6)
      }
      say('Weekly report spoken.')
    } catch (e) {
      say(String(e?.message ?? e))
    }
  })
  weeklySpeakBtn.id = 'hgWeeklySpeakBtn'

  // 3. B11 User Routing Override
  let overrideKeyDraft = ''
  const overrideKeyRow = input('Override key', '', (val) => { overrideKeyDraft = val }, 160)
  const overrideKeyInput = attachFieldId(overrideKeyRow, 'hgOverrideKeyInput', 'e.g. summarize_note or resize_photo')

  const overrideModeSelect = el('select', { id: 'hgOverrideModeSelect', 'aria-label': 'Override routing mode' })
  for (const modeOpt of ['zero-model', 'local-model', 'decline']) {
    overrideModeSelect.append(textNode('option', modeOpt, { value: modeOpt }))
  }
  overrideModeSelect.value = 'zero-model'

  const overrideStatus = el('div', { id: 'hgOverrideStatus', 'aria-live': 'polite' })

  const overrideApplyBtn = button('Apply override', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4RouterOverride === 'function')) {
      overrideStatus.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    const key = String(overrideKeyInput?.value ?? overrideKeyDraft ?? '').trim()
    const mode = String(overrideModeSelect.value ?? 'zero-model').trim()
    if (!key) {
      overrideStatus.replaceChildren(textNode('p', 'Enter an override key first.', { className: 'quiet' }))
      say('Enter an override key first.')
      return
    }
    try {
      const res = await coord.v4RouterOverride({ key, mode })
      const appliedKey = String(res?.key ?? key)
      const appliedMode = String(res?.mode ?? mode)
      overrideStatus.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Override active: ' + appliedKey + ' -> ' + appliedMode),
          textNode('p', 'User override takes priority over learned shadow weights (B11).', { className: 'quiet' }))
      )
      say('Routing override applied: ' + appliedKey + ' -> ' + appliedMode + '.')
    } catch (e) {
      overrideStatus.replaceChildren(textNode('p', String(e?.message ?? e)))
      say(String(e?.message ?? e))
    }
  })
  overrideApplyBtn.id = 'hgOverrideApplyBtn'

  const overrideUndoBtn = button('Undo override', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4RouterOverrideUndo === 'function')) {
      overrideStatus.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    try {
      const res = await coord.v4RouterOverrideUndo()
      const undoneKey = res?.undone?.key ?? res?.key ?? null
      const note = undoneKey
        ? 'Undid routing override for ' + String(undoneKey) + '.'
        : (res?.undone === false ? 'No routing override to undo.' : 'Last routing override undone.')
      overrideStatus.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Override undo'),
          textNode('p', note, { className: 'quiet' }))
      )
      say(note)
    } catch (e) {
      overrideStatus.replaceChildren(textNode('p', String(e?.message ?? e)))
      say(String(e?.message ?? e))
    }
  })
  overrideUndoBtn.id = 'hgOverrideUndoBtn'

  // Initial graceful copy
  weeklyOut.replaceChildren(
    textNode('p', isLive() ? 'Press Load weekly report to view the B18 summary.' : OFFLINE, { className: 'quiet' })
  )
  overrideStatus.replaceChildren(
    textNode('p', isLive() ? 'No routing override applied yet.' : OFFLINE, { className: 'quiet' })
  )
  renderShadowSummary(null, null)

  function panel() {
    section.replaceChildren(
      h('Inspect Layer (B22)'),
      p('One gesture reveals why the latest action was routed, its cost, and the read-only shadow prediction.', 'quiet'),
      row(inspectToggleBtn),
      inspectDetail,
      h('Weekly Capability Report (B18)'),
      p('Plain summary of what was learned, what now runs with zero model, and what was retired (under 60 seconds spoken).', 'quiet'),
      row(weeklyReportBtn, weeklySpeakBtn),
      weeklyOut,
      h('User Routing Override (B11) & Shadow Router (D10)'),
      overrideKeyRow,
      el('label', { className: 'line' }, 'Routing mode', overrideModeSelect),
      row(overrideApplyBtn, overrideUndoBtn),
      overrideStatus,
      shadowSummary
    )
    return [section]
  }

  return { panel }
}

export function createHoldingPanel(api = {}) {
  const isLive = () => !!api?.coordinator?.isLive?.()

  let loadedItems = []

  const section = el('section', {
    id: 'f9-holding',
    'aria-label': '30-Day Holding and Oblivion Drawer',
  })

  const holdingStatus = el('div', { id: 'hgHoldingStatus', 'aria-live': 'polite' })
  const holdingList = el('div', { id: 'hgHoldingList', 'aria-live': 'polite' })

  let holdItemDraft = ''
  const holdItemRow = input('Item ID to hold', '', (val) => { holdItemDraft = val }, 160)
  const holdItemInput = attachFieldId(holdItemRow, 'hgHoldItemInput', 'e.g. note-draft-42')

  let holdReasonDraft = ''
  const holdReasonRow = input('Hold reason', '', (val) => { holdReasonDraft = val }, 200)
  const holdReasonInput = attachFieldId(holdReasonRow, 'hgHoldReasonInput', 'e.g. superseded draft')

  const oblivionItemSelect = el('select', {
    id: 'hgOblivionItemSelect',
    'aria-label': 'P08 item awaiting oblivion confirmation',
  })

  let oblivionConfirmDraft = ''
  const oblivionConfirmRow = input('Confirmation phrase', '', (val) => { oblivionConfirmDraft = val }, 40)
  const oblivionConfirmInput = attachFieldId(oblivionConfirmRow, 'hgOblivionConfirmInput', 'Type CONFIRM OBLIVION')

  function syncOblivionSelect(items) {
    const p08Items = items.filter((it) => isP08State(it?.state))
    if (!p08Items.length) {
      oblivionItemSelect.replaceChildren(textNode('option', 'No P08 items awaiting confirmation', { value: '' }))
      oblivionItemSelect.value = ''
      return
    }
    oblivionItemSelect.replaceChildren(
      ...p08Items.map((it) => {
        const id = String(it.item_id ?? '')
        return textNode('option', id + ' (' + String(it.kind ?? 'note') + ')', { value: id })
      })
    )
    oblivionItemSelect.value = String(p08Items[0].item_id ?? '')
  }

  async function restoreItem(itemId) {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4RetentionRestore === 'function')) {
      holdingStatus.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    try {
      const res = await coord.v4RetentionRestore({ item_id: itemId })
      const nextState = String(res?.state ?? 'RESTORED')
      loadedItems = loadedItems.map((it) => (
        String(it?.item_id) === String(itemId) ? { ...it, state: nextState } : it
      ))
      renderHoldingList(loadedItems)
      holdingStatus.replaceChildren(
        textNode('p', 'Restored ' + String(itemId) + ' -> ' + nextState + '.', { className: 'quiet' })
      )
      say('Restored item ' + String(itemId) + '.')
    } catch (e) {
      holdingStatus.replaceChildren(textNode('p', String(e?.message ?? e)))
      say(String(e?.message ?? e))
    }
  }

  function renderHoldingList(items, note = '') {
    syncOblivionSelect(items)
    const kids = []
    if (note) kids.push(textNode('p', note, { className: 'quiet' }))
    if (!items.length && !note) {
      kids.push(textNode('p', 'No items in holding or oblivion queue.', { className: 'quiet' }))
    }
    for (const item of items) {
      const itemId = String(item?.item_id ?? 'unknown')
      const kind = String(item?.kind ?? 'note')
      const state = String(item?.state ?? 'P07_HOLDING')
      const reason = String(item?.reason ?? 'none')
      const holdUntil = formatUtc(item?.hold_until_utc)
      const cardKids = [
        textNode('strong', itemId + ' · ' + kind + ' · ' + state),
        textNode('p', 'Reason: ' + reason + ' · Hold until: ' + holdUntil, { className: 'quiet' }),
      ]
      if (isP07State(state) || isP08State(state)) {
        const restoreBtn = button('Restore ' + itemId, () => restoreItem(itemId))
        restoreBtn.setAttribute('data-item-id', itemId)
        restoreBtn.setAttribute('data-action', 'restore')
        cardKids.push(row(restoreBtn))
      }
      kids.push(el('div', { className: 'hold-frame', 'data-item-id': itemId, 'data-state': state }, ...cardKids))
    }
    kids.push(textNode('p', 'End of holding list.', { className: 'quiet' }))
    holdingList.replaceChildren(...kids)
  }

  const refreshBtn = button('Refresh holding list', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4RetentionList === 'function')) {
      renderHoldingList([], OFFLINE)
      say(OFFLINE)
      return
    }
    try {
      const res = await coord.v4RetentionList()
      loadedItems = extractRetentionItems(res)
      renderHoldingList(loadedItems)
      say('Holding list updated.')
    } catch (e) {
      renderHoldingList([], String(e?.message ?? e))
      say(String(e?.message ?? e))
    }
  })
  refreshBtn.id = 'hgHoldingRefreshBtn'

  const holdBtn = button('Place in 30-day holding', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4RetentionHold === 'function')) {
      holdingStatus.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    const itemId = String(holdItemInput?.value ?? holdItemDraft ?? '').trim()
    const reason = String(holdReasonInput?.value ?? holdReasonDraft ?? '').trim() || 'user_hold'
    if (!itemId) {
      holdingStatus.replaceChildren(textNode('p', 'Enter an item ID to place in holding.', { className: 'quiet' }))
      say('Enter an item ID to place in holding.')
      return
    }
    try {
      const res = await coord.v4RetentionHold({
        item_id: itemId,
        kind: 'note',
        payload_ref: itemId,
        reason,
      })
      const heldRecord = {
        item_id: String(res?.item_id ?? itemId),
        kind: String(res?.kind ?? 'note'),
        state: String(res?.state ?? 'P07_HOLDING'),
        reason: String(res?.reason ?? reason),
        hold_until_utc: res?.hold_until_utc ?? null,
      }
      loadedItems = [
        ...loadedItems.filter((it) => String(it?.item_id) !== heldRecord.item_id),
        heldRecord,
      ]
      if (holdItemInput) holdItemInput.value = ''
      if (holdReasonInput) holdReasonInput.value = ''
      holdItemDraft = ''
      holdReasonDraft = ''
      renderHoldingList(loadedItems)
      holdingStatus.replaceChildren(
        textNode('p', 'Placed ' + heldRecord.item_id + ' in ' + heldRecord.state + ' (hold until ' + formatUtc(heldRecord.hold_until_utc) + ').', { className: 'quiet' })
      )
      say('Item placed in 30-day holding.')
    } catch (e) {
      holdingStatus.replaceChildren(textNode('p', String(e?.message ?? e)))
      say(String(e?.message ?? e))
    }
  })
  holdBtn.id = 'hgHoldBtn'

  const oblivionConfirmBtn = button('Confirm permanent oblivion', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4RetentionOblivion === 'function')) {
      holdingStatus.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    const itemId = String(oblivionItemSelect.value ?? '').trim()
    const phrase = String(oblivionConfirmInput?.value ?? oblivionConfirmDraft ?? '').trim()
    if (!itemId) {
      holdingStatus.replaceChildren(textNode('p', 'No P08 item selected for oblivion.', { className: 'quiet' }))
      say('No P08 item selected for oblivion.')
      return
    }
    if (phrase !== CONFIRM_OBLIVION_PHRASE) {
      holdingStatus.replaceChildren(
        textNode('p', 'Type CONFIRM OBLIVION exactly to confirm permanent erasure. Nothing was erased.', { className: 'quiet' })
      )
      say('Type CONFIRM OBLIVION to confirm permanent erasure.')
      return
    }
    try {
      const res = await coord.v4RetentionOblivion({
        item_id: itemId,
        confirm_phrase: phrase,
      })
      const nextState = String(res?.state ?? 'CONFIRMED_ERASED')
      loadedItems = loadedItems.map((it) => (
        String(it?.item_id) === itemId ? { ...it, state: nextState } : it
      ))
      if (oblivionConfirmInput) oblivionConfirmInput.value = ''
      oblivionConfirmDraft = ''
      renderHoldingList(loadedItems)
      holdingStatus.replaceChildren(
        textNode('p', 'Confirmed oblivion for ' + itemId + ' -> ' + nextState + '.', { className: 'quiet' })
      )
      say('Oblivion confirmed for ' + itemId + '.')
    } catch (e) {
      holdingStatus.replaceChildren(textNode('p', String(e?.message ?? e)))
      say(String(e?.message ?? e))
    }
  })
  oblivionConfirmBtn.id = 'hgOblivionConfirmBtn'

  holdingStatus.replaceChildren(
    textNode('p', isLive() ? 'Holding drawer ready. Nothing is erased without explicit confirmation.' : OFFLINE, { className: 'quiet' })
  )
  renderHoldingList([], isLive() ? 'Press Refresh holding list to view held items.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('30-Day Holding Drawer (DEC-28 · P07 / P08)'),
      p('Items wait in P07 Holding for 30 days and move to P08 Oblivion Queue only after expiry. Permanent erasure never happens automatically.', 'quiet'),
      row(refreshBtn),
      holdingStatus,
      holdingList,
      h('Place Item in Holding (P07)'),
      holdItemRow,
      holdReasonRow,
      row(holdBtn),
      h('Explicit Oblivion Confirmation (P08 Only)'),
      p('Only items already in P08 Oblivion Queue can be permanently erased, and only after typing CONFIRM OBLIVION.', 'quiet'),
      el('label', { className: 'line' }, 'P08 item', oblivionItemSelect),
      oblivionConfirmRow,
      row(oblivionConfirmBtn)
    )
    return [section]
  }

  return { panel }
}

export function createModelSeatsPanel(api = {}) {
  const isLive = () => !!api?.coordinator?.isLive?.()

  const section = el('section', {
    id: 'f9-models',
    'aria-label': '16 GB VRAM Fit-Trial Model Seats',
  })

  const vramOut = el('div', { id: 'hgModelSeatsVram', 'aria-live': 'polite' })
  const tableOut = el('div', { id: 'hgModelSeatsTable', 'aria-live': 'polite' })

  function renderVram(res, note = '') {
    if (note) {
      vramOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const v = res?.vram ?? res?.vram_snapshot ?? res?.gpu ?? res ?? {}
    const freeMib = v.free_vram_mib ?? v.free_mib ?? v.vram_free_mib ?? null
    const totalMib = v.total_vram_mib ?? v.total_mib ?? v.vram_total_mib ?? null
    const minFreeMib = v.min_free_vram_mib ?? res?.watermark_mib ?? 2048
    const safeCeilingGib = v.safe_vram_ceiling_gib ?? 14.7
    const watermarkOk = v.watermark_ok !== undefined
      ? !!v.watermark_ok
      : (freeMib != null && Number.isFinite(Number(freeMib)) ? Number(freeMib) >= Number(minFreeMib) : null)

    let summary
    if (freeMib != null && Number.isFinite(Number(freeMib))) {
      const statusLabel = watermarkOk ? 'OK' : 'BELOW FLOOR'
      summary = 'VRAM watermark: ' + statusLabel
        + ' · Free: ' + String(Math.round(Number(freeMib))) + ' MiB'
        + (totalMib != null && Number.isFinite(Number(totalMib)) ? ' / ' + String(Math.round(Number(totalMib))) + ' MiB' : '')
        + ' · Floor: ' + String(minFreeMib) + ' MiB · Safe ceiling: ' + String(safeCeilingGib) + ' GiB'
    } else {
      summary = 'VRAM watermark: not measured · Floor: ' + String(minFreeMib) + ' MiB · Safe ceiling: ' + String(safeCeilingGib) + ' GiB'
    }
    vramOut.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Live VRAM Watermark Check (B4)'),
        textNode('p', summary, { className: 'quiet' }))
    )
  }

  function renderSeats(seats, note = '') {
    if (note) {
      tableOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of model seats.', { className: 'quiet' })
      )
      return
    }
    if (!seats.length) {
      tableOut.replaceChildren(
        textNode('p', 'No model seats reported.', { className: 'quiet' }),
        textNode('p', 'End of model seats.', { className: 'quiet' })
      )
      return
    }
    const headerRow = el('tr', {},
      textNode('th', 'Seat ID'),
      textNode('th', 'Model'),
      textNode('th', 'License Gate'),
      textNode('th', 'Policy'),
      textNode('th', 'Recorded performance')
    )
    const bodyRows = seats.map((seat) => {
      const seatId = String(seat?.seat_id ?? seat?.id ?? 'unknown')
      const model = String(seat?.model ?? seat?.model_name ?? seat?.name ?? 'unknown')
      const gate = seat?.license_gate_status ?? seat?.license_gate
      const licenseGate = ['cleared', 'blocked_pending_artifact_review', 'blocked_unlicensed_drafter'].includes(gate)
        ? gate : 'unavailable'
      const gateLabel = licenseGate === 'blocked_pending_artifact_review'
        ? 'Blocked · Model file review pending' : licenseGate
      const policy = seatPolicyText(seat)
      const status = seatMeasurementText(seat)
      return el('tr', { 'data-seat-id': seatId, 'data-license-gate': licenseGate },
        textNode('td', seatId),
        textNode('td', model),
        textNode('td', gateLabel),
        textNode('td', policy),
        textNode('td', status)
      )
    })
    const table = el('table', { className: 'hold-frame' },
      el('thead', {}, headerRow),
      el('tbody', {}, ...bodyRows)
    )
    tableOut.replaceChildren(
      textNode('p', 'Saved trial results include prompt processing time. The memory reading above is live when available.', { className: 'quiet' }),
      table,
      textNode('p', 'End of model seats.', { className: 'quiet' })
    )
  }

  const refreshBtn = button('Refresh model seats', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4ModelSeats === 'function')) {
      renderVram(null, OFFLINE)
      renderSeats([], OFFLINE)
      say(OFFLINE)
      return
    }
    try {
      const res = await coord.v4ModelSeats()
      const seats = normalizeSeats(res)
      renderVram(res)
      renderSeats(seats)
      say('Model results loaded.')
    } catch (e) {
      renderVram(null, String(e?.message ?? e))
      renderSeats([], String(e?.message ?? e))
      say(String(e?.message ?? e))
    }
  })
  refreshBtn.id = 'hgModelSeatsRefreshBtn'

  renderVram(null, isLive() ? 'Press Refresh model seats to check live VRAM watermark.' : OFFLINE)
  renderSeats([], isLive() ? 'Press Refresh model seats to inspect 16 GB VRAM fit-trial seats.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('16 GB VRAM Fit-Trial Model Seats (Spec v4 §5.1)'),
      p('Refresh checks available GPU memory. Performance comes from the last recorded trial. NOT_RUN means no verified measurement.', 'quiet'),
      row(refreshBtn),
      vramOut,
      tableOut
    )
    return [section]
  }

  return { panel }
}
