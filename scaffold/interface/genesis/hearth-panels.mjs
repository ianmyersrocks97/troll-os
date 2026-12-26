// Wave 1 — Hearth Ledger (read-only P0), Calm Hearth toggle, In-App Encrypted Notes, and Wave 2 Module Status.
// Zero innerHTML (textNode/el only); clears all P0 DOM on profile/guest reset(); drops stale async replies.
import { button, el, h, p, row, say, store } from './controls.mjs'

const OFFLINE = 'Offline mode: connect the loopback HIVE Coordinator to view the local P0 Hearth Ledger and encrypted notes.'

function textNode(tag, text, attrs = {}) {
  const n = el(tag, attrs)
  n.textContent = String(text ?? '')
  return n
}

function isClientLive(opts) {
  return Boolean(opts?.coordinator?.isLive?.())
}

function getClient(opts) {
  return opts?.coordinator ?? null
}

function resolveMethod(client, ...names) {
  if (!client) return null
  for (const name of names) {
    if (typeof client[name] === 'function') return (...args) => client[name](...args)
  }
  return null
}

export function buildHearthPanel(opts = {}) {
  let scopeGen = 0
  let vaultEncrypted = false
  const section = el('section', { id: 'hgHearthSection', className: 'hearth-panel' })
  const statusEl = el('div', { id: 'hgHearthStatus', 'aria-live': 'polite' })
  const ledgerOut = el('div', { id: 'hgHearthLedgerOut' })
  const notesListOut = el('div', { id: 'hgHearthNotesListOut' })
  const notesStatusOut = el('div', { id: 'hgHearthNotesStatusOut', 'aria-live': 'polite' })
  const modulesOut = el('div', { id: 'hgHearthModulesOut' })

  const noteNameInput = el('input', {
    id: 'hgHearthNoteName',
    type: 'text',
    value: 'hearth-note.md',
    placeholder: 'note-name.md',
    'aria-label': 'Encrypted note filename',
    maxLength: 67,
  })
  const noteBodyInput = el('textarea', {
    id: 'hgHearthNoteBody',
    rows: 5,
    placeholder: 'Write a private note (requires unlocked encrypted vault; stored encrypted per profile).',
    'aria-label': 'Encrypted note body',
  })

  function formatUsd(val) {
    if (val === null || val === undefined || val === '') return 'Unknown'
    const num = Number(val)
    if (!Number.isFinite(num)) return 'Unknown'
    return '$' + num.toFixed(6).replace(/(\.\d{2})\d*?0+$/, '$1')
  }

  function renderLedger(data, note = '') {
    if (note) {
      ledgerOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const spend = data?.spend_ledger ?? {}
    const ops = data?.ops_summary ?? {}
    const why = data?.provenance_latest
    const whyLine = why ? String(why.why_plain ?? why.action_id ?? 'Recorded') : 'None yet'
    ledgerOut.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Spend Ledger (D16 $0)'),
        textNode('p', 'Chain verified: ' + (spend.verified ? 'Yes' : 'No') + ' · Total USD: ' + formatUsd(spend.total_usd), { className: 'quiet' })),
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Latest Provenance & Digest'),
        textNode('p', whyLine + ' · Pending digest items: ' + String(data?.digest_pending_count ?? 0), { className: 'quiet' })),
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Local Ops Summary (' + String(ops.month ?? 'current') + ')'),
        textNode('p', 'Envelopes: ' + String(ops.envelope_count ?? 0) + ' · Contacts: ' + String(ops.contacts ?? 0) + ' · Workouts: ' + String(ops.workouts ?? 0), { className: 'quiet' })),
    )
  }

  function renderNotesList(notes, encrypted = false, note = '') {
    vaultEncrypted = Boolean(encrypted)
    saveNoteBtn.disabled = !vaultEncrypted
    if (note) {
      notesListOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    if (!vaultEncrypted) {
      notesListOut.replaceChildren(
        textNode('p', 'Vault locked: restart Coordinator with --passphrase-env to enable encrypted notes.', { className: 'quiet' }),
      )
      return
    }
    const list = Array.isArray(notes) ? notes : []
    if (!list.length) {
      notesListOut.replaceChildren(textNode('p', 'No encrypted vault notes saved yet for this profile.', { className: 'quiet' }))
      return
    }
    notesListOut.replaceChildren(
      textNode('p', 'Encrypted at rest (.enc) · scoped to active profile', { className: 'quiet' }),
      ...list.map((n) => el('div', { className: 'hold-frame' },
        textNode('strong', String(n?.name ?? 'note.md')),
        textNode('p', String(n?.content ?? '').slice(0, 160), { className: 'quiet' }),
        row(
          button('Load', () => {
            noteNameInput.value = String(n?.name ?? '')
            noteBodyInput.value = String(n?.content ?? '')
          }),
          button('Delete', async () => {
            const targetName = String(n?.name ?? '')
            if (typeof globalThis.confirm === 'function' && !globalThis.confirm('Delete vault note ' + targetName + '?')) {
              return
            }
            const myGen = scopeGen
            const delFn = resolveMethod(getClient(opts), 'deleteHearthNote')
            if (!(isClientLive(opts) && delFn)) {
              notesStatusOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
              return
            }
            try {
              await delFn(targetName)
              if (myGen !== scopeGen) return
              notesStatusOut.replaceChildren(textNode('p', 'Deleted ' + targetName + '.', { className: 'quiet' }))
              await refreshAll()
            } catch (e) {
              if (myGen !== scopeGen) return
              notesStatusOut.replaceChildren(textNode('p', String(e?.message ?? e)))
            }
          }),
        ),
      )),
    )
  }

  function renderModules(data, note = '') {
    if (note) {
      modulesOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const list = Array.isArray(data?.modules) ? data.modules : []
    const floorVal = String(data?.c_floor_gb ?? 25)
    const floorLine = data?.c_free_gb == null
      ? 'C: free N/A (non-Windows) · Owner floor: ' + floorVal + ' GB'
      : 'C: free ' + String(data.c_free_gb) + ' GB · Owner floor: ' + floorVal + ' GB · ' + (data?.c_floor_ok ? 'PASS' : 'HOLD')
    modulesOut.replaceChildren(
      textNode('p', floorLine, { className: 'quiet' }),
      ...list.map((m) => el('div', { className: 'hold-frame' },
        textNode('strong', String(m?.label ?? m?.id ?? 'Module') + ' · ' + String(m?.status ?? 'UNKNOWN')),
        textNode('p', (m?.port ? 'Port: ' + String(m.port) + ' · ' : '') + String(m?.license_policy ?? ''), { className: 'quiet' }))),
    )
  }

  async function refreshAll() {
    const myGen = ++scopeGen
    const client = getClient(opts)
    const getLedger = resolveMethod(client, 'getHearthLedger')
    const getNotes = resolveMethod(client, 'getHearthNotes')
    const getMods = resolveMethod(client, 'getHearthModules')
    if (!(isClientLive(opts) && getLedger)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderLedger(null, OFFLINE)
      renderNotesList([], false, OFFLINE)
      renderModules(null, OFFLINE)
      say(OFFLINE)
      return
    }
    const [ledRes, notesRes, modsRes] = await Promise.allSettled([
      getLedger(),
      getNotes ? getNotes() : Promise.resolve({ notes: [], encrypted: false }),
      getMods ? getMods() : Promise.resolve({ modules: [] }),
    ])
    if (myGen !== scopeGen) return
    let failures = 0
    if (ledRes.status === 'fulfilled') {
      renderLedger(ledRes.value)
    } else {
      failures++
      renderLedger(null, 'Ledger error: ' + String(ledRes.reason?.message ?? ledRes.reason))
    }
    if (notesRes.status === 'fulfilled') {
      renderNotesList(notesRes.value?.notes, Boolean(notesRes.value?.encrypted))
    } else {
      failures++
      renderNotesList([], false, 'Notes error: ' + String(notesRes.reason?.message ?? notesRes.reason))
    }
    if (modsRes.status === 'fulfilled') {
      renderModules(modsRes.value)
    } else {
      failures++
      renderModules(null, 'Modules error: ' + String(modsRes.reason?.message ?? modsRes.reason))
    }
    const msg = failures === 0
      ? 'Hearth Ledger refreshed.'
      : 'Hearth refreshed with ' + String(failures) + ' section error(s).'
    statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
    say(msg)
  }

  const refreshBtn = button('Refresh Hearth Ledger', refreshAll)
  refreshBtn.id = 'hgHearthRefreshBtn'

  const calmBtn = button('Calm Hearth: ' + (opts?.state?.calm ? 'On' : 'Off'), () => {
    if (opts?.state) {
      opts.state.calm = !opts.state.calm
      if (typeof opts.refresh === 'function') opts.refresh()
      store('access', {
        motion: opts.state.motion,
        contrast: opts.state.contrast,
        size: opts.state.size,
        calm: opts.state.calm,
        devMode: Boolean(opts.state.devMode),
      })
      calmBtn.textContent = 'Calm Hearth: ' + (opts.state.calm ? 'On' : 'Off')
      say(opts.state.calm ? 'Calm Hearth on · zero idle redraw.' : 'Calm Hearth off.')
    }
  })
  calmBtn.id = 'hgHearthCalmBtn'

  const saveNoteBtn = button('Save encrypted note', async () => {
    const myGen = scopeGen
    if (!vaultEncrypted) {
      notesStatusOut.replaceChildren(
        textNode('p', 'Vault locked: restart Coordinator with --passphrase-env to enable encrypted notes.', { className: 'quiet' }),
      )
      return
    }
    const saveFn = resolveMethod(getClient(opts), 'saveHearthNote')
    if (!(isClientLive(opts) && saveFn)) {
      notesStatusOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      return
    }
    try {
      const res = await saveFn(String(noteNameInput.value ?? '').trim(), String(noteBodyInput.value ?? ''))
      if (myGen !== scopeGen) return
      notesStatusOut.replaceChildren(textNode('p', 'Saved ' + String(res?.name ?? '') + ' (encrypted).', { className: 'quiet' }))
      await refreshAll()
    } catch (e) {
      if (myGen !== scopeGen) return
      notesStatusOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  saveNoteBtn.id = 'hgHearthSaveNoteBtn'
  saveNoteBtn.disabled = true

  const live = isClientLive(opts)
  statusEl.replaceChildren(textNode('p', live ? 'Press Refresh Hearth Ledger to load local P0 status.' : OFFLINE, { className: 'quiet' }))
  renderLedger(null, live ? 'Ledger not loaded yet.' : OFFLINE)
  renderNotesList([], false, live ? 'Notes not loaded yet.' : OFFLINE)
  renderModules(null, live ? 'Modules not loaded yet.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Hearth Ledger (Read-Only P0)'),
      p('Zero-telemetry view of your $0 spend ledger, latest provenance, ops counts, encrypted vault notes, and Wave 2 sidecars.', 'quiet'),
      row(refreshBtn, calmBtn),
      statusEl,
      ledgerOut,
      h('In-App Encrypted Notes'),
      el('label', { className: 'line' }, 'Note name', noteNameInput),
      noteBodyInput,
      row(saveNoteBtn),
      notesStatusOut,
      notesListOut,
      h('Wave 2 Modular Sidecars'),
      modulesOut,
    )
    return [section]
  }

  function reset(reason = '') {
    scopeGen++
    const note = reason ? 'Cleared (' + String(reason) + ').' : 'Cleared.'
    noteNameInput.value = 'hearth-note.md'
    noteBodyInput.value = ''
    vaultEncrypted = false
    saveNoteBtn.disabled = true
    statusEl.replaceChildren(textNode('p', note, { className: 'quiet' }))
    renderLedger(null, note)
    renderNotesList([], false, note)
    renderModules(null, note)
    notesStatusOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
  }

  function dispose() {
    scopeGen++
  }

  return { panel, reset, dispose, refresh: refreshAll }
}

export const createHearthPanel = buildHearthPanel
