// Charter: 1A-5B, M1-M7, B21, X51, D13, D16, P0 (HANDSFREE_LEVEL = H3, DATA_CLASS_MAX = P0).
// Wave 4 — Local P0 Ops Panel (envelopes summary, contacts & private workout counts, external HOLD list).
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, calm plain-text copy.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const LOCAL_ONLY_NOTE = 'Strictly local P0 data. No network sync, no automatic posting, and historical workout scores stay untouched.'
const HOLD_NOTE = 'Actual Budget (v26.12.0-alpine) and wger (2.7.0) are PINNED_NOT_PULLED; Bigcapital is kept external (HIVE-488); Firefly III is REJECTED_DUPLICATE; Dolibarr, ERPNext, and Twenty CRM are HOLD_UNTIL_NEEDED; all remain HOLD (D13 counsel).'

function localYearMonth() {
  const d = new Date()
  return String(d.getFullYear()) + '-' + String(d.getMonth() + 1).padStart(2, '0')
}

function textNode(tag, text, attr = {}) {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}

function getClient(opts) {
  return opts?.coordinator ?? opts?.client ?? null
}

function isClientLive(opts) {
  const c = getClient(opts)
  if (!c) return false
  return typeof c.isLive === 'function' ? !!c.isLive() : true
}

function resolveMethod(client, ...names) {
  if (!client || typeof client !== 'object') return null
  for (const name of names) {
    if (typeof client[name] === 'function') return client[name].bind(client)
  }
  return null
}

function formatCents(cents) {
  if (typeof cents !== 'number' || !Number.isFinite(cents)) return '$0.00'
  const sign = cents < 0 ? '-' : ''
  const abs = Math.abs(Math.trunc(cents))
  return sign + '$' + String(Math.floor(abs / 100)) + '.' + String(abs % 100).padStart(2, '0')
}

export function buildOpsPanel(opts = {}) {
  let scopeGen = 0
  let monthDraft = localYearMonth()

  const section = el('section', {
    id: 'w4-ops',
    'aria-label': 'Local P0 Operations Panel',
  })
  const statusEl = el('div', { id: 'hgOpsStatus', 'aria-live': 'polite' })
  const financeOut = el('div', { id: 'hgOpsFinanceOut', 'aria-live': 'polite' })
  const personalOut = el('div', { id: 'hgOpsPersonalOut', 'aria-live': 'polite' })
  const holdOut = el('div', { id: 'hgOpsHoldOut', 'aria-live': 'polite' })

  const monthRow = input('Envelope month (YYYY-MM)', monthDraft, (val) => { monthDraft = val }, 7)
  const monthInput = monthRow.querySelector('input')
  if (monthInput) {
    monthInput.id = 'hgOpsMonthInput'
    monthInput.placeholder = 'YYYY-MM'
  }

  function renderEnvelopes(envelopes, note = '', fallbackMonth = '') {
    if (note) {
      financeOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const list = Array.isArray(envelopes) ? envelopes : []
    if (!list.length) {
      financeOut.replaceChildren(textNode('p', 'No local finance envelopes recorded yet.', { className: 'quiet' }))
      return
    }
    const cards = list.map((env) => {
      const period = String(env?.month ?? fallbackMonth ?? '').trim()
      const periodSuffix = period ? ' (' + period + ')' : ''
      return el('div', {
        className: 'hold-frame',
        'data-envelope-id': String(env?.envelope_id ?? ''),
      },
      textNode('strong', String(env?.name ?? env?.envelope_id ?? 'Envelope') + periodSuffix),
      textNode('p', 'Cap: ' + formatCents(env?.monthly_cap_cents) + ' · Net: ' + formatCents(env?.net_cents) + ' · Remaining: ' + formatCents(env?.remaining_cents), { className: 'quiet' }))
    })
    financeOut.replaceChildren(...cards)
  }

  function renderPersonal(counts, note = '') {
    if (note) {
      personalOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const cCount = Number.isFinite(counts?.contacts) ? counts.contacts : 0
    const wCount = Number.isFinite(counts?.workouts) ? counts.workouts : 0
    personalOut.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Private Local Records (P0)'),
        textNode('p', 'Contacts: ' + String(cCount) + ' · Private workout log entries: ' + String(wCount), { className: 'quiet' })))
  }

  function renderHold(apps) {
    const list = Array.isArray(apps) && apps.length ? apps : []
    if (!list.length) {
      holdOut.replaceChildren(textNode('p', HOLD_NOTE, { className: 'quiet' }))
      return
    }
    holdOut.replaceChildren(...list.map((a) => {
      const portSuffix = a?.port ? ' · Port: ' + String(a.port) : ''
      return el('div', { className: 'hold-frame' },
        textNode('strong', String(a?.app ?? 'App') + ' · ' + String(a?.pin ?? 'HOLD_UNTIL_NEEDED')),
        textNode('p', 'Licence: ' + String(a?.licence ?? 'unknown') + portSuffix + ' · Legal: ' + String(a?.legal ?? 'HOLD (D13)'), { className: 'quiet' }))
    }))
  }

  const refreshBtn = button('Refresh local ops', async () => {
    const myGen = ++scopeGen
    const client = getClient(opts)
    const getStatus = resolveMethod(client, 'getOpsStatus', 'opsStatus')
    if (!(isClientLive(opts) && getStatus)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderEnvelopes([], OFFLINE)
      renderPersonal(null, OFFLINE)
      say(OFFLINE)
      return
    }
    const requestedMonth = String(monthInput?.value ?? monthDraft ?? '').trim()
    try {
      const res = await getStatus(requestedMonth || undefined)
      if (myGen !== scopeGen) return
      renderEnvelopes(res?.envelopes, '', res?.month ?? requestedMonth)
      renderPersonal(res?.counts)
      renderHold(res?.external_apps)
      const msg = 'Local P0 ops status refreshed.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      if (typeof opts?.onStatus === 'function') opts.onStatus(msg)
      say(msg)
    } catch (e) {
      if (myGen !== scopeGen) return
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderEnvelopes([], msg)
      renderPersonal(null, msg)
      say(msg)
    }
  })
  refreshBtn.id = 'hgOpsRefreshBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(textNode('p', live ? 'Press Refresh local ops to view local P0 records.' : OFFLINE, { className: 'quiet' }))
  renderEnvelopes([], live ? 'No local envelopes loaded yet.' : OFFLINE)
  renderPersonal(null, live ? 'No local counts loaded yet.' : OFFLINE)
  renderHold([])

  function panel() {
    section.replaceChildren(
      h('Local P0 Operations'),
      p(LOCAL_ONLY_NOTE, 'quiet'),
      monthRow,
      row(refreshBtn),
      statusEl,
      h('Finance Envelopes (Local CSV & Exact Cents)'),
      financeOut,
      h('Contacts & Private Workout Log'),
      personalOut,
      h('External Apps (Pin & HOLD Status)'),
      holdOut
    )
    return [section]
  }

  function reset(reason = '') {
    scopeGen += 1
    const liveNow = isClientLive(opts)
    const note = reason ? 'View cleared (' + String(reason) + ').' : (liveNow ? 'Press Refresh local ops to view local P0 records.' : OFFLINE)
    statusEl.replaceChildren(textNode('p', note, { className: 'quiet' }))
    renderEnvelopes([], liveNow ? 'No local envelopes loaded yet.' : OFFLINE)
    renderPersonal(null, liveNow ? 'No local counts loaded yet.' : OFFLINE)
    renderHold([])
  }

  function dispose() {
    reset('left panel')
  }

  return { panel, reset, dispose }
}

export const createOpsPanel = buildOpsPanel
