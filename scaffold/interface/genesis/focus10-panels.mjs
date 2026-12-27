// Charter: 1A-5B, M1-M7, B4, B15, B21, X51, T06, T54, T55 (HANDSFREE_LEVEL = H3).
// Focus 10 — Interactive 12-Act Onboarding & Edition/Pack Persistence (T06, T55),
// Needs-You Return Digest, Quiet Window & Sensor Privacy Contract (B4, B15, DEC-31),
// Public Projection & Verifier Calibration Views (T54, DEC-15).
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, calm plain-text copy.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device: coordinator unavailable.'
const PACK_OPTIONS = [
  ['plain', 'Plain'],
  ['greek', 'Greek'],
  ['starship', 'Starship'],
]
const EDITION_OPTIONS = [
  ['edition.butler', 'Butler (simple)'],
  ['edition.genie', 'Trollie (guided)'],
  ['edition.pantheon', 'Pantheon (full)'],
]
const SENSOR_KINDS = ['camera', 'microphone', 'hand_pose', 'room_sensor']
const MAX_DIGEST_ITEMS = 3

function textNode(tag, text, attr = {}) {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}

function attachFieldId(labelNode, id, opts = {}) {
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
    if (opts.placeholder) field.placeholder = opts.placeholder
    if (opts.type) field.type = opts.type
    if (opts.min !== undefined) field.min = String(opts.min)
    if (opts.max !== undefined) field.max = String(opts.max)
  }
  return field
}

function formatHour(hour) {
  const n = Number(hour)
  if (!Number.isInteger(n) || n < 0 || n > 23) return String(hour)
  return String(n).padStart(2, '0') + ':00'
}

function parseHourInput(raw) {
  const trimmed = String(raw ?? '').trim()
  if (!/^\d{1,2}$/.test(trimmed)) return null
  const n = Number(trimmed)
  if (!Number.isInteger(n) || n < 0 || n > 23) return null
  return n
}

function countCollection(val) {
  if (Array.isArray(val)) return val.length
  if (typeof val === 'number' && Number.isFinite(val)) return val
  if (val && typeof val === 'object') return Object.keys(val).length
  return 0
}

function defaultSensorMap() {
  const map = {}
  for (const kind of SENSOR_KINDS) {
    map[kind] = {
      enabled: false,
      ram_only: true,
      retention_window_s: 0,
      hosted_egress_allowed: false,
      keep_non_locked_speaker: false,
    }
  }
  return map
}

function extractOnboarding(res) {
  if (!res || typeof res !== 'object') return {}
  if (res.onboarding && typeof res.onboarding === 'object') return res.onboarding
  if (res.status && typeof res.status === 'object' && Array.isArray(res.status.acts)) return res.status
  return res
}

function extractDigest(res) {
  if (!res || typeof res !== 'object') return {}
  if (res.digest && typeof res.digest === 'object') return res.digest
  return res
}

function extractSensors(res) {
  if (!res || typeof res !== 'object') return { sensors: defaultSensorMap(), indicator_visible: false, audit: null }
  const statusObj = (res.status && typeof res.status === 'object' && res.status.sensors) ? res.status : res
  const rawSensors = statusObj.sensors && typeof statusObj.sensors === 'object' ? statusObj.sensors : {}
  const sensors = defaultSensorMap()
  for (const kind of SENSOR_KINDS) {
    if (rawSensors[kind] && typeof rawSensors[kind] === 'object') {
      sensors[kind] = {
        ...sensors[kind],
        ...rawSensors[kind],
        enabled: !!rawSensors[kind].enabled,
      }
    }
  }
  const anyEnabled = SENSOR_KINDS.some((k) => !!sensors[k].enabled)
  const indicatorVisible = statusObj.indicator_visible !== undefined
    ? !!statusObj.indicator_visible
    : anyEnabled
  const audit = (res.audit && typeof res.audit === 'object')
    ? res.audit
    : ((statusObj.audit && typeof statusObj.audit === 'object') ? statusObj.audit : null)
  return { sensors, indicator_visible: indicatorVisible, audit }
}

function extractVerifiers(res) {
  if (Array.isArray(res)) return res
  if (!res || typeof res !== 'object') return []
  if (Array.isArray(res.verifiers)) return res.verifiers
  if (Array.isArray(res.reports)) return res.reports
  if (Array.isArray(res.items)) return res.items
  return []
}

export function createOnboardingPanel(api = {}) {
  const isLive = () => !!api?.coordinator?.isLive?.()

  let hasLoaded = false
  let currentNextActId = null

  const section = el('section', {
    id: 'f10-onboarding',
    'aria-label': 'Interactive 12-Act Onboarding, Theme Pack and Edition',
  })

  const progressEl = el('div', { id: 'hgOnboardProgress', 'aria-live': 'polite' })
  const statusEl = el('div', { id: 'hgOnboardStatus', 'aria-live': 'polite' })
  const actListEl = el('div', { id: 'hgOnboardActList', 'aria-live': 'polite' })

  const packSelect = el('select', {
    id: 'hgOnboardPackSelect',
    'aria-label': 'Theme pack',
  })
  for (const [val, label] of PACK_OPTIONS) {
    packSelect.append(textNode('option', label, { value: val }))
  }
  packSelect.value = 'plain'

  const editionSelect = el('select', {
    id: 'hgOnboardEditionSelect',
    'aria-label': 'Edition',
  })
  for (const [val, label] of EDITION_OPTIONS) {
    editionSelect.append(textNode('option', label, { value: val }))
  }
  editionSelect.value = 'edition.butler'

  function renderOnboarding(rawRes) {
    const snap = extractOnboarding(rawRes)
    const acts = Array.isArray(snap.acts) ? snap.acts : []
    const total = Number.isFinite(Number(snap.total_acts))
      ? Number(snap.total_acts)
      : (acts.length || 12)
    const completedCount = Number.isFinite(Number(snap.completed_count))
      ? Number(snap.completed_count)
      : acts.filter((a) => !!a?.completed).length

    const pack = String(snap.pack ?? packSelect.value ?? 'plain')
    if (PACK_OPTIONS.some(([v]) => v === pack)) packSelect.value = pack

    const edition = String(snap.edition ?? editionSelect.value ?? 'edition.butler')
    if (EDITION_OPTIONS.some(([v]) => v === edition)) editionSelect.value = edition

    if (snap.next_act_id !== undefined) {
      currentNextActId = snap.next_act_id == null ? null : String(snap.next_act_id)
    } else {
      const firstPending = acts.find((a) => !a?.completed)
      currentNextActId = firstPending ? String(firstPending.act_id ?? '') : null
    }
    hasLoaded = true

    progressEl.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Completed ' + String(completedCount) + ' of ' + String(total) + ' acts.'),
        textNode('p', 'Pack: ' + pack + ' · Edition: ' + edition + (currentNextActId ? ' · Next act: ' + currentNextActId : ' · All acts completed'), { className: 'quiet' })),
      textNode('p', 'End of onboarding acts.', { className: 'quiet' })
    )

    if (!acts.length) {
      actListEl.replaceChildren(
        textNode('p', 'No onboarding acts reported yet.', { className: 'quiet' })
      )
      return
    }

    const cards = acts.map((act, idx) => {
      const actId = String(act?.act_id ?? 'act-' + String(idx + 1))
      const orderNum = act?.index != null ? String(act.index) : String(idx + 1)
      const plainTitle = String(act?.plain_title ?? act?.title ?? actId)
      const displayTitle = String(act?.display_title ?? plainTitle)
      const headingText = displayTitle !== plainTitle
        ? orderNum + '. ' + displayTitle + ' (' + plainTitle + ')'
        : orderNum + '. ' + plainTitle
      const slotIds = Array.isArray(act?.slot_ids) ? act.slot_ids.map(String) : []
      const done = !!act?.completed
      const stateLabel = done ? 'done' : 'pending'
      const slotText = slotIds.length ? slotIds.join(', ') : 'none'
      const kids = [
        textNode('strong', headingText + ' · ' + stateLabel),
        textNode('p', 'Act ID: ' + actId + ' · Slots: ' + slotText, { className: 'quiet' }),
      ]
      if (act?.summary) {
        kids.push(textNode('p', String(act.summary), { className: 'quiet' }))
      }
      return el('div', {
        className: 'hold-frame',
        'data-act-id': actId,
        'data-completed': String(done),
      }, ...kids)
    })
    actListEl.replaceChildren(...cards)
  }

  const refreshBtn = button('Refresh onboarding', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4OnboardingStatus === 'function')) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    try {
      const res = await coord.v4OnboardingStatus()
      renderOnboarding(res)
      statusEl.replaceChildren(textNode('p', 'Onboarding status refreshed.', { className: 'quiet' }))
      say('Onboarding status refreshed.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      say(msg)
    }
  })
  refreshBtn.id = 'hgOnboardRefreshBtn'

  packSelect.onchange = async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4OnboardingPack === 'function')) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    const pack = String(packSelect.value ?? 'plain')
    try {
      const res = await coord.v4OnboardingPack({ pack })
      renderOnboarding(res)
      const note = 'Theme pack switched to ' + pack + ' (display labels only).'
      statusEl.replaceChildren(textNode('p', note, { className: 'quiet' }))
      say(note)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      say(msg)
    }
  }

  editionSelect.onchange = async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4OnboardingEdition === 'function')) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    const edition = String(editionSelect.value ?? 'edition.butler')
    try {
      const res = await coord.v4OnboardingEdition({ edition })
      renderOnboarding(res)
      const deleted = res?.records_deleted != null ? Number(res.records_deleted) : 0
      const note = 'Edition switched to ' + edition + ' (records deleted: ' + String(deleted) + ').'
      statusEl.replaceChildren(textNode('p', note, { className: 'quiet' }))
      say(note)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      say(msg)
    }
  }

  const completeBtn = button('Complete next act', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4OnboardingComplete === 'function')) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    try {
      if (!hasLoaded && typeof coord?.v4OnboardingStatus === 'function') {
        const snap = await coord.v4OnboardingStatus()
        renderOnboarding(snap)
      }
      const actId = currentNextActId || (!hasLoaded ? 'intro' : null)
      if (!actId) {
        const doneMsg = 'All onboarding acts are already completed.'
        statusEl.replaceChildren(textNode('p', doneMsg, { className: 'quiet' }))
        say(doneMsg)
        return
      }
      const res = await coord.v4OnboardingComplete({ act_id: actId })
      renderOnboarding(res)
      const completedId = String(res?.completed_act ?? actId)
      const note = 'Completed act ' + completedId + '.'
      statusEl.replaceChildren(textNode('p', note, { className: 'quiet' }))
      say(note)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      say(msg)
    }
  })
  completeBtn.id = 'hgOnboardCompleteBtn'

  progressEl.replaceChildren(
    textNode('p', isLive() ? 'Completed 0 of 12 acts. Press Refresh onboarding to load progress.' : OFFLINE, { className: 'quiet' }),
    textNode('p', 'End of onboarding acts.', { className: 'quiet' })
  )
  actListEl.replaceChildren(
    textNode('p', isLive() ? 'Press Refresh onboarding to view the 12 canonical acts.' : OFFLINE, { className: 'quiet' })
  )
  statusEl.replaceChildren(
    textNode('p', isLive() ? 'Onboarding ready. Switching pack or edition preserves all completed acts.' : OFFLINE, { className: 'quiet' })
  )

  function panel() {
    section.replaceChildren(
      h('Interactive 12-Act Onboarding (T06 · T55)'),
      p('Plain canonical acts in Spec v4 order. Theme packs change display labels only; edition switches delete zero records.', 'quiet'),
      row(refreshBtn, completeBtn),
      el('label', { className: 'line' }, 'Theme pack', packSelect),
      el('label', { className: 'line' }, 'Edition', editionSelect),
      statusEl,
      progressEl,
      actListEl
    )
    return [section]
  }

  return { panel }
}

export function createNeedsYouSensorsPanel(api = {}) {
  const isLive = () => !!api?.coordinator?.isLive?.()

  let currentDigestItems = []
  let currentDeferredCount = 0
  let currentQuietActive = false
  let currentSensors = defaultSensorMap()
  let currentIndicatorVisible = false

  const section = el('section', {
    id: 'f10-sensors',
    'aria-label': 'Needs-You Return Digest, Quiet Window and Sensor Privacy Contract',
  })

  // 1. B4 Return Digest
  const digestList = el('div', { id: 'hgDigestList', 'aria-live': 'polite' })

  async function resolveDigestItem(itemId) {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4NeedsYouResolve === 'function')) {
      renderDigestList([], 0, currentQuietActive, OFFLINE)
      say(OFFLINE)
      return
    }
    try {
      await coord.v4NeedsYouResolve({ item_id: itemId, decision: 'ack' })
      currentDigestItems = currentDigestItems.filter((it) => String(it?.item_id ?? it?.id) !== String(itemId))
      renderDigestList(currentDigestItems, currentDeferredCount, currentQuietActive)
      say('Resolved needs-you item ' + String(itemId) + '.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderDigestList(currentDigestItems, currentDeferredCount, currentQuietActive, msg)
      say(msg)
    }
  }

  function renderDigestList(items, deferredCount, quietActive, note = '', endMarker = 'End of return digest.') {
    const capped = Array.isArray(items) ? items.slice(0, MAX_DIGEST_ITEMS) : []
    const extraDeferred = Array.isArray(items) && items.length > MAX_DIGEST_ITEMS
      ? items.length - MAX_DIGEST_ITEMS
      : 0
    const effectiveDeferred = Math.max(Number.isFinite(Number(deferredCount)) ? Number(deferredCount) : 0, extraDeferred)

    const kids = []
    if (note) kids.push(textNode('p', note, { className: 'quiet' }))
    kids.push(
      textNode(
        'p',
        'Quiet window: ' + (quietActive ? 'active' : 'inactive') + ' · Deferred items: ' + String(effectiveDeferred),
        { className: 'quiet' }
      )
    )
    if (!capped.length && !note) {
      kids.push(textNode('p', 'No pending items waiting for you.', { className: 'quiet' }))
    }
    for (const item of capped) {
      const itemId = String(item?.item_id ?? item?.id ?? 'unknown')
      const missionId = String(item?.mission_id ?? 'general')
      const question = String(item?.question ?? '')
      const defaultAction = String(item?.default_action ?? 'defer')
      const priorityLabel = item?.urgent ? 'urgent' : 'normal'
      const resolveBtn = button('Acknowledge ' + itemId, () => resolveDigestItem(itemId))
      resolveBtn.setAttribute('data-action', 'resolve')
      resolveBtn.setAttribute('data-item-id', itemId)
      kids.push(
        el('div', { className: 'hold-frame', 'data-item-id': itemId },
          textNode('strong', itemId + ' · ' + missionId + ' (' + priorityLabel + ')'),
          textNode('p', question, { className: 'quiet' }),
          textNode('p', 'Non-acting default on expiry: ' + defaultAction, { className: 'quiet' }),
          row(resolveBtn))
      )
    }
    kids.push(textNode('p', String(endMarker || 'End of return digest.'), { className: 'quiet' }))
    digestList.replaceChildren(...kids)
  }

  const digestRefreshBtn = button('Refresh return digest', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4NeedsYouDigest === 'function')) {
      renderDigestList([], 0, false, OFFLINE)
      say(OFFLINE)
      return
    }
    try {
      const res = await coord.v4NeedsYouDigest()
      const digest = extractDigest(res)
      const rawItems = Array.isArray(digest.items) ? digest.items : []
      currentDigestItems = rawItems.slice(0, MAX_DIGEST_ITEMS)
      const extra = Math.max(0, rawItems.length - MAX_DIGEST_ITEMS)
      const reportedDeferred = Number.isFinite(Number(digest.deferred_count)) ? Number(digest.deferred_count) : 0
      currentDeferredCount = Math.max(reportedDeferred, extra)
      currentQuietActive = !!digest.quiet_active
      const qh = digest.quiet_hours ?? res?.quiet_hours
      if (qh && typeof qh === 'object') {
        if (qh.start_hour != null && quietStartInput) quietStartInput.value = String(qh.start_hour)
        if (qh.end_hour != null && quietEndInput) quietEndInput.value = String(qh.end_hour)
      }
      renderDigestList(
        rawItems,
        currentDeferredCount,
        currentQuietActive,
        '',
        String(digest.end_marker ?? 'End of return digest.')
      )
      say('Return digest refreshed.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderDigestList([], 0, false, msg)
      say(msg)
    }
  })
  digestRefreshBtn.id = 'hgDigestRefreshBtn'

  // 2. DEC-31 Quiet Hours
  let quietStartDraft = '22'
  const quietStartRow = input('Quiet start hour (0-23 UTC)', '22', (val) => { quietStartDraft = val }, 2)
  const quietStartInput = attachFieldId(quietStartRow, 'hgQuietStartInput', { type: 'number', min: 0, max: 23 })

  let quietEndDraft = '7'
  const quietEndRow = input('Quiet end hour (0-23 UTC)', '7', (val) => { quietEndDraft = val }, 2)
  const quietEndInput = attachFieldId(quietEndRow, 'hgQuietEndInput', { type: 'number', min: 0, max: 23 })

  const quietStatus = el('div', { id: 'hgQuietStatus', 'aria-live': 'polite' })

  const quietSaveBtn = button('Save quiet hours', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4QuietHoursSet === 'function')) {
      quietStatus.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      say(OFFLINE)
      return
    }
    const startHour = parseHourInput(quietStartInput?.value ?? quietStartDraft)
    const endHour = parseHourInput(quietEndInput?.value ?? quietEndDraft)
    if (startHour === null || endHour === null) {
      const errMsg = 'Enter whole hours between 0 and 23.'
      quietStatus.replaceChildren(textNode('p', errMsg, { className: 'quiet' }))
      say(errMsg)
      return
    }
    try {
      const res = await coord.v4QuietHoursSet({ start_hour: startHour, end_hour: endHour })
      const savedStart = res?.start_hour ?? startHour
      const savedEnd = res?.end_hour ?? endHour
      const summary = Number(savedStart) === Number(savedEnd)
        ? 'Quiet hours saved: disabled (' + formatHour(savedStart) + ' to ' + formatHour(savedEnd) + ' UTC).'
        : 'Quiet hours saved: ' + formatHour(savedStart) + ' to ' + formatHour(savedEnd) + ' UTC.'
      quietStatus.replaceChildren(textNode('p', summary, { className: 'quiet' }))
      say(summary)
    } catch (e) {
      const msg = String(e?.message ?? e)
      quietStatus.replaceChildren(textNode('p', msg))
      say(msg)
    }
  })
  quietSaveBtn.id = 'hgQuietSaveBtn'

  // 3. B15 Sensor Privacy Contract
  const sensorIndicator = el('div', { id: 'hgSensorIndicator', 'aria-live': 'polite' })
  const sensorList = el('div', { id: 'hgSensorList', 'aria-live': 'polite' })
  const sensorAuditOut = el('div', { id: 'hgSensorAuditOut', 'aria-live': 'polite' })

  function renderSensorIndicator(sensors, indicatorVisible) {
    const activeKinds = SENSOR_KINDS.filter((k) => !!sensors[k]?.enabled)
    const active = !!indicatorVisible || activeKinds.length > 0
    sensorIndicator.setAttribute('data-indicator', active ? 'active' : 'off')
    const label = active
      ? 'Sensor active' + (activeKinds.length ? ' · ' + activeKinds.join(', ') : '')
      : 'Sensors off'
    sensorIndicator.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', label),
        textNode('p', active ? 'RAM-only local buffer; zero hosted sensor egress.' : 'All local sensors are off.', { className: 'quiet' }))
    )
  }

  function renderSensorAudit(audit, note = '') {
    if (note) {
      sensorAuditOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    if (!audit || typeof audit !== 'object') {
      sensorAuditOut.replaceChildren(
        textNode('p', 'Sensor privacy audit not loaded yet.', { className: 'quiet' })
      )
      return
    }
    const passVal = audit.pass === true ? 'true' : 'false'
    const indicatorConsistent = audit.indicator_consistent === true ? 'true' : 'false'
    const diskWrites = audit.disk_writes ?? 0
    const outboundSockets = audit.outbound_sockets ?? 0
    sensorAuditOut.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Sensor Privacy Audit (B15)'),
        textNode('p', 'pass: ' + passVal + ' · indicator_consistent: ' + indicatorConsistent, { className: 'quiet' }),
        textNode('p', 'disk_writes: ' + String(diskWrites) + ' · outbound_sockets: ' + String(outboundSockets), { className: 'quiet' }))
    )
  }

  async function toggleSensor(kind) {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4SensorToggle === 'function')) {
      renderSensorAudit(null, OFFLINE)
      say(OFFLINE)
      return
    }
    const nextEnabled = !currentSensors[kind]?.enabled
    try {
      const toggleRes = await coord.v4SensorToggle({
        kind,
        enabled: nextEnabled,
        retention_window_s: 0,
      })
      let snapshotRes = toggleRes
      if (typeof coord?.v4SensorsStatus === 'function') {
        snapshotRes = await coord.v4SensorsStatus()
      }
      const parsed = extractSensors(snapshotRes)
      currentSensors = parsed.sensors
      currentIndicatorVisible = parsed.indicator_visible
      renderSensorIndicator(currentSensors, currentIndicatorVisible)
      renderSensorList(currentSensors)
      if (parsed.audit) renderSensorAudit(parsed.audit)
      say(kind + ' turned ' + (currentSensors[kind]?.enabled ? 'on' : 'off') + '.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderSensorAudit(null, msg)
      say(msg)
    }
  }

  function renderSensorList(sensors) {
    const cards = SENSOR_KINDS.map((kind) => {
      const s = sensors[kind] || { enabled: false, ram_only: true, retention_window_s: 0, hosted_egress_allowed: false }
      const isEnabled = !!s.enabled
      const toggleBtn = button(
        (isEnabled ? 'Turn off ' : 'Turn on ') + kind,
        () => toggleSensor(kind)
      )
      toggleBtn.setAttribute('data-action', 'toggle-sensor')
      toggleBtn.setAttribute('data-sensor', kind)
      return el('div', {
        className: 'hold-frame',
        'data-sensor': kind,
        'data-enabled': String(isEnabled),
      },
        textNode('strong', kind + ' · ' + (isEnabled ? 'on' : 'off')),
        textNode('p', 'RAM-only: ' + String(s.ram_only !== false) + ' · Retention: ' + String(s.retention_window_s ?? 0) + 's · Hosted egress: ' + String(!!s.hosted_egress_allowed), { className: 'quiet' }),
        row(toggleBtn))
    })
    sensorList.replaceChildren(...cards)
  }

  const sensorKillBtn = button('Kill all sensors', async () => {
    const coord = api?.coordinator
    if (!(isLive() && typeof coord?.v4SensorKill === 'function')) {
      renderSensorAudit(null, OFFLINE)
      say(OFFLINE)
      return
    }
    try {
      const killRes = await coord.v4SensorKill({ reason: 'user_kill_switch' })
      let parsed = extractSensors(killRes)
      if (!parsed.audit && typeof coord?.v4SensorsStatus === 'function') {
        const statusRes = await coord.v4SensorsStatus()
        parsed = extractSensors(statusRes)
      }
      currentSensors = parsed.sensors
      currentIndicatorVisible = parsed.indicator_visible
      renderSensorIndicator(currentSensors, currentIndicatorVisible)
      renderSensorList(currentSensors)
      renderSensorAudit(parsed.audit)
      say('All sensors killed.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderSensorAudit(null, msg)
      say(msg)
    }
  })
  sensorKillBtn.id = 'hgSensorKillBtn'

  // Initial graceful copy
  renderDigestList([], 0, false, isLive() ? 'Press Refresh return digest to check pending items.' : OFFLINE)
  quietStatus.replaceChildren(
    textNode('p', isLive() ? 'Default quiet window: 22:00 to 07:00 UTC.' : OFFLINE, { className: 'quiet' })
  )
  renderSensorIndicator(currentSensors, false)
  renderSensorList(currentSensors)
  renderSensorAudit(null, isLive() ? 'Sensors default off. Toggle a sensor or press Kill all sensors to inspect audit status.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Needs-You Return Digest (B4)'),
      p('Shows at most 3 pending items per return. Expired items take their non-acting default.', 'quiet'),
      row(digestRefreshBtn),
      digestList,
      h('Quiet Hours (DEC-31)'),
      quietStartRow,
      quietEndRow,
      row(quietSaveBtn),
      quietStatus,
      h('Sensor Privacy Contract (B15)'),
      p('All sensors default off, stay RAM-only with zero hosted egress, and stop immediately via the kill switch.', 'quiet'),
      sensorIndicator,
      row(sensorKillBtn),
      sensorList,
      sensorAuditOut
    )
    return [section]
  }

  return { panel }
}

export function createProjectionPanel(api = {}) {
  const isLive = () => !!api?.coordinator?.isLive?.()

  const section = el('section', {
    id: 'f10-projection',
    'aria-label': 'Public Projection and Verifier Calibration',
  })

  const projSummary = el('div', { id: 'hgProjSummary', 'aria-live': 'polite' })
  const projValidation = el('div', { id: 'hgProjValidation', 'aria-live': 'polite' })
  const calibSummary = el('div', { id: 'hgCalibSummary', 'aria-live': 'polite' })

  function renderProjection(res, note = '') {
    if (note) {
      projSummary.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of projection.', { className: 'quiet' })
      )
      projValidation.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const proj = (res?.projection && typeof res.projection === 'object') ? res.projection : (res || {})
    const reg = (proj?.registry && typeof proj.registry === 'object') ? proj.registry : proj
    const schema = String(proj?.schema ?? 'unknown')
    const positions = countCollection(reg?.positions)
    const places = countCollection(reg?.places)
    const domains = countCollection(reg?.domains)
    const capabilities = countCollection(reg?.capabilities ?? proj?.capabilities)
    const systemAreas = countCollection(reg?.system_areas ?? proj?.system_areas)
    const recipeTemplates = countCollection(reg?.recipe_templates ?? proj?.recipe_templates)

    projSummary.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Public Projection · ' + schema),
        textNode('p', 'Positions: ' + String(positions) + ' · Places: ' + String(places) + ' · Domains: ' + String(domains), { className: 'quiet' }),
        textNode('p', 'Capabilities: ' + String(capabilities) + ' · System areas: ' + String(systemAreas) + ' · Recipe templates: ' + String(recipeTemplates), { className: 'quiet' })),
      textNode('p', 'End of projection.', { className: 'quiet' })
    )

    const validation = res?.validation ?? res?.projection_validation ?? null
    if (validation && typeof validation === 'object') {
      const errs = Array.isArray(validation.errors) ? validation.errors.map(String) : []
      if (validation.ok === true && errs.length === 0) {
        projValidation.replaceChildren(
          el('div', { className: 'hold-frame' },
            textNode('strong', 'Validation: Valid'),
            textNode('p', 'Zero schema, path, or pack-leak violations.', { className: 'quiet' }))
        )
      } else {
        projValidation.replaceChildren(
          el('div', { className: 'hold-frame' },
            textNode('strong', 'Validation: Invalid'),
            ...errs.map((err) => textNode('p', err, { className: 'quiet' })))
        )
      }
    } else if (res?.valid === true || (proj?.schema === 'hive-public-projection-v1' && res?.ok !== false)) {
      projValidation.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Validation: Valid'),
          textNode('p', 'Projection schema matched.', { className: 'quiet' }))
      )
    } else {
      projValidation.replaceChildren(
        textNode('p', 'Validation: Invalid', { className: 'quiet' })
      )
    }
  }

  function renderCalibration(res, note = '') {
    if (note) {
      calibSummary.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of calibration.', { className: 'quiet' })
      )
      return
    }
    const verifiers = extractVerifiers(res)
    if (!verifiers.length) {
      calibSummary.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Verifier Calibration (DEC-15)'),
          textNode('p', 'Registered verifiers: none registered', { className: 'quiet' })),
        textNode('p', 'End of calibration.', { className: 'quiet' })
      )
      return
    }
    const cards = verifiers.map((v) => {
      const vid = String(v?.verifier_id ?? v?.id ?? 'unknown')
      const nAccepts = v?.n_accepts != null ? String(v.n_accepts) : '0'
      const upper = v?.upper_error_bound != null && Number.isFinite(Number(v.upper_error_bound))
        ? Number(v.upper_error_bound).toFixed(4)
        : 'not computed'
      const stage5 = v?.stage_5pct_passed === true ? 'passed' : 'not met'
      const stage1 = v?.stage_1pct_passed === true ? 'passed' : 'not met'
      return el('div', { className: 'hold-frame', 'data-verifier-id': vid },
        textNode('strong', vid),
        textNode('p', 'n_accepts: ' + nAccepts + ' · upper_error_bound: ' + upper, { className: 'quiet' }),
        textNode('p', 'Stage 5%: ' + stage5 + ' · Stage 1%: ' + stage1, { className: 'quiet' }))
    })
    calibSummary.replaceChildren(
      ...cards,
      textNode('p', 'End of calibration.', { className: 'quiet' })
    )
  }

  const refreshBtn = button('Refresh projection & calibration', async () => {
    const coord = api?.coordinator
    const hasProj = typeof coord?.v4Projection === 'function'
    const hasCalib = typeof coord?.v4Calibration === 'function'
    if (!(isLive() && (hasProj || hasCalib))) {
      renderProjection(null, OFFLINE)
      renderCalibration(null, OFFLINE)
      say(OFFLINE)
      return
    }
    let lastError = null
    if (hasProj) {
      try {
        const projRes = await coord.v4Projection()
        renderProjection(projRes)
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderProjection(null, lastError)
      }
    } else {
      renderProjection(null, OFFLINE)
    }
    if (hasCalib) {
      try {
        const calibRes = await coord.v4Calibration()
        renderCalibration(calibRes)
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderCalibration(null, lastError)
      }
    } else {
      renderCalibration(null, OFFLINE)
    }
    say(lastError || 'Projection and calibration refreshed.')
  })
  refreshBtn.id = 'hgProjRefreshBtn'

  projSummary.replaceChildren(
    textNode('p', isLive() ? 'Press Refresh projection & calibration to load the public projection.' : OFFLINE, { className: 'quiet' }),
    textNode('p', 'End of projection.', { className: 'quiet' })
  )
  projValidation.replaceChildren(
    textNode('p', isLive() ? 'Validation pending refresh.' : OFFLINE, { className: 'quiet' })
  )
  calibSummary.replaceChildren(
    textNode('p', isLive() ? 'Press Refresh projection & calibration to inspect registered verifiers.' : OFFLINE, { className: 'quiet' }),
    textNode('p', 'End of calibration.', { className: 'quiet' })
  )

  function panel() {
    section.replaceChildren(
      h('Public Projection & Verifier Calibration (T54 · DEC-15)'),
      p('Inspects the sanitized public projection registry, validation status, and Clopper-Pearson verifier calibration floors.', 'quiet'),
      row(refreshBtn),
      projSummary,
      projValidation,
      calibSummary
    )
    return [section]
  }

  return { panel }
}
