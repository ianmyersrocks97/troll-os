// Charter: 1A-5B, M1-M7, B21, X51, D10, R2, W07c, W08a, W10, W12, W13 (HANDSFREE_LEVEL = H3).
// Focus 12 — Adapter Foundry & Compounding Harness (W13, W08a MS3, D10),
// Full 26-Capability / 11-System Coverage & Sanitized Projection Publisher (W12, W07c),
// Isolated Side-Tasks, Offline Local Mail Drafts & Calm Milestones (W10, R2).
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, calm plain-text copy.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const FOUNDRY_HW_NOTICE = 'Hardware status: W13 contract & Ed25519 gated-serving verified (live LoRA weight training deferred)'
const FOUNDRY_GRANT_NOTICE = 'Adapter & compounding promotions require an explicit user-signed Ed25519 grant — HIVE never auto-promotes.'
const PUBLISH_NO_DEPLOY_NOTICE = 'Local staging preview only — HIVE never pushes or deploys to public websites automatically.'
const MAIL_OFFLINE_NOTICE = 'Email accounts are off by default (R2) — local draft grouping only; nothing is sent.'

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
  }
  return field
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

function notify(opts, msg) {
  const text = String(msg ?? '')
  if (typeof opts?.onStatus === 'function') opts.onStatus(text)
  say(text)
}

function shortHash(sha) {
  const s = String(sha ?? '').trim()
  if (!s) return 'none'
  return s.length > 12 ? s.slice(0, 12) : s
}

function countCollection(val) {
  if (Array.isArray(val)) return val.length
  if (typeof val === 'number' && Number.isFinite(val)) return val
  if (val && typeof val === 'object') return Object.keys(val).length
  return 0
}

// ---- Panel 1: W13 Adapter Foundry + W08a MS3 Compounding Harness ------------------------------------------

export function buildFoundryPanel(opts = {}) {
  const section = el('section', {
    id: 'f12-foundry',
    'aria-label': 'Adapter Foundry and Compounding Harness',
  })

  const hwNotice = el('div', { id: 'hgFoundryHwNotice', className: 'hold-frame' },
    textNode('strong', 'Adapter Foundry Hardware Status'),
    textNode('p', FOUNDRY_HW_NOTICE, { className: 'quiet' }))

  const grantNotice = el('div', { id: 'hgFoundryGrantNotice', className: 'hold-frame' },
    textNode('strong', 'D10 Promotion Gate Policy'),
    textNode('p', FOUNDRY_GRANT_NOTICE, { className: 'quiet' }))

  const statusEl = el('div', { id: 'hgFoundryStatus', 'aria-live': 'polite' })
  const adaptersOut = el('div', { id: 'hgFoundryAdaptersOut', 'aria-live': 'polite' })
  const compoundingOut = el('div', { id: 'hgCompoundingOut', 'aria-live': 'polite' })

  function renderAdapters(res, note = '') {
    if (note) {
      adaptersOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of adapter foundry.', { className: 'quiet' })
      )
      return
    }
    const adapters = Array.isArray(res?.adapters) ? res.adapters : []
    const hwLive = res?.hardware_live_trained === true
    const kids = [
      el('div', { className: 'hold-frame', 'data-hardware-live-trained': String(hwLive) },
        textNode('strong', 'W13 Adapter Foundry Registry (' + String(adapters.length) + ')'),
        textNode('p', 'hardware_live_trained: ' + String(hwLive) + ' · Ed25519 gated serving active', { className: 'quiet' })),
    ]

    if (!adapters.length) {
      kids.push(textNode('p', 'No adapters registered in the local foundry yet.', { className: 'quiet' }))
    } else {
      for (let i = 0; i < adapters.length; i++) {
        const ad = adapters[i]
        const aid = String(ad?.adapter_id ?? ad?.id ?? 'adapter-' + String(i + 1))
        const domain = String(ad?.domain ?? ad?.base_model ?? ad?.task ?? 'general')
        const st = String(ad?.status ?? ad?.state ?? 'staged')
        const grant = String(ad?.grant_status ?? (ad?.grant_id ? 'signed (' + String(ad.grant_id) + ')' : 'awaiting user Ed25519 grant'))
        const digest = shortHash(ad?.sha256 ?? ad?.weights_sha256 ?? ad?.manifest_sha256)
        const cardKids = [
          textNode('strong', aid + ' · ' + domain + ' · ' + st),
          textNode('p', 'Status: ' + st + ' · Grant: ' + grant + ' · Digest: ' + digest, { className: 'quiet' }),
        ]
        if (ad?.note ?? ad?.summary) {
          cardKids.push(textNode('p', String(ad.note ?? ad.summary), { className: 'quiet' }))
        }
        kids.push(el('div', {
          className: 'hold-frame',
          'data-adapter-id': aid,
          'data-status': st,
        }, ...cardKids))
      }
    }
    kids.push(textNode('p', 'End of adapter foundry.', { className: 'quiet' }))
    adaptersOut.replaceChildren(...kids)
  }

  function renderCompounding(res, note = '') {
    if (note) {
      compoundingOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of compounding trials.', { className: 'quiet' })
      )
      return
    }
    let trials = []
    if (Array.isArray(res?.trials)) trials = res.trials
    else if (res?.trial && typeof res.trial === 'object') trials = [res.trial]
    else if (res?.cycle && typeof res.cycle === 'object') trials = [res.cycle]

    const summary = (res?.summary && typeof res.summary === 'object') ? res.summary : {}
    const total = Number.isFinite(Number(summary.total ?? summary.trials)) ? Number(summary.total ?? summary.trials) : trials.length
    const passed = Number.isFinite(Number(summary.passed ?? summary.improved))
      ? Number(summary.passed ?? summary.improved)
      : trials.filter((t) => t?.passed === true || t?.ok === true || String(t?.decision ?? t?.status ?? '').toLowerCase() === 'eligible').length
    const autoPromoted = summary.auto_promoted === true || res?.auto_promoted === true

    const kids = [
      el('div', { className: 'hold-frame', 'data-auto-promoted': String(autoPromoted) },
        textNode('strong', 'W08a MS3 Compounding Harness (' + String(passed) + ' of ' + String(total) + ' eligible)'),
        textNode('p', 'Trials: ' + String(total) + ' · auto_promoted: ' + String(autoPromoted) + ' · Ed25519 user grant required', { className: 'quiet' })),
    ]

    if (!trials.length) {
      kids.push(textNode('p', 'No compounding trials recorded yet.', { className: 'quiet' }))
    } else {
      for (let i = 0; i < trials.length; i++) {
        const tr = trials[i]
        const tid = String(tr?.trial_id ?? tr?.cycle_id ?? tr?.id ?? 'trial-' + String(i + 1))
        const st = String(tr?.status ?? tr?.decision ?? tr?.outcome ?? (tr?.passed === true ? 'eligible' : 'held'))
        const scorePart = tr?.score !== undefined ? ' · Score: ' + String(tr.score) : ''
        const deltaPart = tr?.delta !== undefined ? ' · Delta: ' + String(tr.delta) : ''
        const cardKids = [
          textNode('strong', tid + ' · ' + st),
          textNode('p', 'Decision: ' + st + scorePart + deltaPart, { className: 'quiet' }),
        ]
        if (tr?.note ?? tr?.reason ?? tr?.summary) {
          cardKids.push(textNode('p', String(tr.note ?? tr.reason ?? tr.summary), { className: 'quiet' }))
        }
        kids.push(el('div', {
          className: 'hold-frame',
          'data-trial-id': tid,
          'data-status': st,
        }, ...cardKids))
      }
    }
    kids.push(textNode('p', 'End of compounding trials.', { className: 'quiet' }))
    compoundingOut.replaceChildren(...kids)
  }

  const refreshBtn = button('Refresh foundry & compounding', async () => {
    const client = getClient(opts)
    const getAdapters = resolveMethod(client, 'getFoundryAdapters', 'v4FoundryAdapters')
    const getCompounding = resolveMethod(client, 'getCompoundingStatus', 'v4CompoundingStatus')
    if (!(isClientLive(opts) && (getAdapters || getCompounding))) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderAdapters(null, OFFLINE)
      renderCompounding(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    let lastError = null
    if (getAdapters) {
      try {
        renderAdapters(await getAdapters())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderAdapters(null, lastError)
      }
    } else {
      renderAdapters(null, OFFLINE)
    }
    if (getCompounding) {
      try {
        renderCompounding(await getCompounding())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderCompounding(null, lastError)
      }
    } else {
      renderCompounding(null, OFFLINE)
    }
    const msg = lastError || 'Adapter foundry and compounding harness refreshed.'
    statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
    notify(opts, msg)
  })
  refreshBtn.id = 'hgFoundryRefreshBtn'

  const runCompoundingBtn = button('Run compounding cycle', async () => {
    const client = getClient(opts)
    const runCycle = resolveMethod(client, 'runCompoundingCycle', 'v4CompoundingRun')
    if (!(isClientLive(opts) && runCycle)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await runCycle()
      const getCompounding = resolveMethod(client, 'getCompoundingStatus', 'v4CompoundingStatus')
      if (Array.isArray(res?.trials)) {
        renderCompounding(res)
      } else if (getCompounding) {
        try {
          renderCompounding(await getCompounding())
        } catch {
          renderCompounding(res)
        }
      } else {
        renderCompounding(res)
      }
      const msg = 'Compounding evaluation cycle completed (Ed25519 user grant required before promotion).'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderCompounding(null, msg)
      notify(opts, msg)
    }
  })
  runCompoundingBtn.id = 'hgCompoundingRunBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(
    textNode('p', live ? 'Press Refresh foundry & compounding to inspect W13 adapters and W08a MS3 trials.' : OFFLINE, { className: 'quiet' })
  )
  renderAdapters(null, live ? 'Press Refresh foundry & compounding to inspect W13 adapter registry.' : OFFLINE)
  renderCompounding(null, live ? 'Press Refresh foundry & compounding or Run compounding cycle to inspect trials.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Adapter Foundry & Compounding Harness (W13 · W08a)'),
      p('Inspects Ed25519-gated adapter manifests and bounded compounding trials without automatic promotion.', 'quiet'),
      hwNotice,
      grantNotice,
      row(refreshBtn, runCompoundingBtn),
      statusEl,
      h('W13 Adapter Foundry'),
      adaptersOut,
      h('W08a MS3 Compounding Trials'),
      compoundingOut
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 2: W12 Full 26-Cap/11-Sys Coverage + W07c Sanitized Projection Publisher -----------------------

export function buildPublishPanel(opts = {}) {
  let lastPreview = null

  const section = el('section', {
    id: 'f12-publish',
    'aria-label': 'W12 Full Coverage and Sanitized Projection Publisher',
  })

  const noDeployNotice = el('div', { id: 'hgPublishNoDeployNotice', className: 'hold-frame' },
    textNode('strong', 'Local Staging Boundary'),
    textNode('p', PUBLISH_NO_DEPLOY_NOTICE, { className: 'quiet' }))

  const statusEl = el('div', { id: 'hgPublishStatus', 'aria-live': 'polite' })
  const w12Out = el('div', { id: 'hgW12Out', 'aria-live': 'polite' })
  const publishOut = el('div', { id: 'hgPublishOut', 'aria-live': 'polite' })

  function renderW12(res, note = '') {
    if (note) {
      w12Out.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of W12 coverage.', { className: 'quiet' })
      )
      return
    }
    const caps = Array.isArray(res?.capabilities) ? res.capabilities : []
    const areas = Array.isArray(res?.system_areas) ? res.system_areas : []
    const summary = (res?.summary && typeof res.summary === 'object') ? res.summary : {}
    const totalCaps = Number.isFinite(Number(summary.total_capabilities ?? summary.total))
      ? Number(summary.total_capabilities ?? summary.total)
      : caps.length
    const passedCaps = Number.isFinite(Number(summary.passed_capabilities ?? summary.passed))
      ? Number(summary.passed_capabilities ?? summary.passed)
      : caps.filter((c) => c?.passed === true || c?.ok === true || String(c?.readiness ?? c?.status ?? '').toLowerCase() === 'ready').length
    const totalAreas = Number.isFinite(Number(summary.total_system_areas ?? summary.system_areas_total))
      ? Number(summary.total_system_areas ?? summary.system_areas_total)
      : areas.length
    const passedAreas = Number.isFinite(Number(summary.passed_system_areas ?? summary.system_areas_passed))
      ? Number(summary.passed_system_areas ?? summary.system_areas_passed)
      : areas.filter((a) => a?.passed === true || a?.ok === true || String(a?.status ?? a?.readiness ?? '').toLowerCase() === 'ready').length
    const modelCalls = Number.isFinite(Number(summary.model_calls))
      ? Number(summary.model_calls)
      : (Number.isFinite(Number(res?.model_calls)) ? Number(res.model_calls) : 0)

    const kids = [
      el('div', { className: 'hold-frame', 'data-model-calls': String(modelCalls) },
        textNode('strong', 'W12 Full Matrix (' + String(passedCaps) + ' of ' + String(totalCaps) + ' capabilities · ' + String(passedAreas) + ' of ' + String(totalAreas) + ' system areas)'),
        textNode('p', 'model_calls: ' + String(modelCalls) + ' · Deterministic local verification', { className: 'quiet' })),
    ]

    if (!caps.length && !areas.length) {
      kids.push(textNode('p', 'No W12 coverage entries returned yet.', { className: 'quiet' }))
    } else {
      for (const cap of caps) {
        const cid = String(cap?.capability_id ?? cap?.id ?? cap?.code ?? 'cap')
        const cname = String(cap?.name ?? cap?.label ?? cid)
        const state = String(cap?.readiness ?? cap?.status ?? (cap?.passed === true || cap?.ok === true ? 'ready' : 'pending'))
        const cardKids = [
          textNode('strong', cid + ' · ' + cname + ' · ' + state),
          textNode('p', 'Readiness: ' + state, { className: 'quiet' }),
        ]
        if (cap?.note ?? cap?.detail) {
          cardKids.push(textNode('p', String(cap.note ?? cap.detail), { className: 'quiet' }))
        }
        kids.push(el('div', { className: 'hold-frame', 'data-capability-id': cid, 'data-readiness': state }, ...cardKids))
      }
      for (const area of areas) {
        const aid = String(area?.area_id ?? area?.system_area_id ?? area?.id ?? 'sys')
        const aname = String(area?.name ?? area?.label ?? aid)
        const state = String(area?.status ?? area?.readiness ?? (area?.passed === true || area?.ok === true ? 'ready' : 'pending'))
        const cardKids = [
          textNode('strong', aid + ' · ' + aname + ' · ' + state),
          textNode('p', 'System area status: ' + state, { className: 'quiet' }),
        ]
        if (area?.note ?? area?.detail) {
          cardKids.push(textNode('p', String(area.note ?? area.detail), { className: 'quiet' }))
        }
        kids.push(el('div', { className: 'hold-frame', 'data-system-area-id': aid, 'data-status': state }, ...cardKids))
      }
    }
    kids.push(textNode('p', 'End of W12 coverage.', { className: 'quiet' }))
    w12Out.replaceChildren(...kids)
  }

  function renderPublish(res, note = '') {
    if (note) {
      publishOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of publication preview.', { className: 'quiet' })
      )
      return
    }
    const merged = (res && typeof res === 'object') ? res : {}
    const projection = (merged.projection && typeof merged.projection === 'object')
      ? merged.projection
      : (lastPreview?.projection && typeof lastPreview.projection === 'object' ? lastPreview.projection : {})
    const validation = (merged.validation && typeof merged.validation === 'object')
      ? merged.validation
      : (lastPreview?.validation && typeof lastPreview.validation === 'object' ? lastPreview.validation : {})
    const rulesOk = typeof merged.export_rules_ok === 'boolean'
      ? merged.export_rules_ok
      : (typeof lastPreview?.export_rules_ok === 'boolean' ? lastPreview.export_rules_ok : validation.ok === true)

    const projKeys = Object.keys(projection)
    const valIssues = Array.isArray(validation.issues)
      ? validation.issues
      : (Array.isArray(validation.errors) ? validation.errors : [])

    const kids = [
      el('div', { className: 'hold-frame', 'data-export-rules-ok': String(rulesOk) },
        textNode('strong', 'W07c Sanitized Projection Preview · export_rules_ok: ' + String(rulesOk)),
        textNode('p', 'Projection fields: ' + String(projKeys.length) + ' · Validation issues: ' + String(valIssues.length), { className: 'quiet' })),
    ]

    if (merged.bundle_path || merged.stage_dir || merged.bundle_id || merged.staged === true) {
      const stageId = String(merged.bundle_id ?? merged.stage_id ?? 'local-stage')
      const stagePath = String(merged.bundle_path ?? merged.stage_dir ?? merged.output_dir ?? 'local staging directory')
      const digest = shortHash(merged.manifest_sha256 ?? merged.bundle_sha256 ?? merged.sha256)
      kids.push(el('div', { className: 'hold-frame', 'data-staged': 'true' },
        textNode('strong', 'Staged Local Bundle · ' + stageId),
        textNode('p', 'Path: ' + stagePath + ' · Digest: ' + digest, { className: 'quiet' })))
    }

    if (projKeys.length) {
      for (const k of projKeys.slice(0, 12)) {
        const val = projection[k]
        const summaryVal = (val && typeof val === 'object')
          ? 'entries: ' + String(countCollection(val))
          : String(val ?? '')
        kids.push(el('div', { className: 'hold-frame', 'data-projection-key': k },
          textNode('strong', k),
          textNode('p', summaryVal, { className: 'quiet' })))
      }
    } else {
      kids.push(textNode('p', 'No sanitized projection fields loaded yet.', { className: 'quiet' }))
    }

    if (valIssues.length) {
      for (const issue of valIssues) {
        kids.push(textNode('p', 'Validation note: ' + String(issue), { className: 'quiet' }))
      }
    }

    kids.push(textNode('p', 'End of publication preview.', { className: 'quiet' }))
    publishOut.replaceChildren(...kids)
  }

  const refreshBtn = button('Refresh W12 & publish preview', async () => {
    const client = getClient(opts)
    const getW12 = resolveMethod(client, 'getCoverageW12', 'v4CoverageW12')
    const getPreview = resolveMethod(client, 'getPublishPreview', 'v4PublishPreview')
    if (!(isClientLive(opts) && (getW12 || getPreview))) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderW12(null, OFFLINE)
      renderPublish(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    let lastError = null
    if (getW12) {
      try {
        renderW12(await getW12())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderW12(null, lastError)
      }
    } else {
      renderW12(null, OFFLINE)
    }
    if (getPreview) {
      try {
        const prev = await getPreview()
        lastPreview = prev
        renderPublish(prev)
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderPublish(null, lastError)
      }
    } else {
      renderPublish(null, OFFLINE)
    }
    const msg = lastError || 'W12 coverage matrix and sanitized publication preview refreshed.'
    statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
    notify(opts, msg)
  })
  refreshBtn.id = 'hgPublishRefreshBtn'

  const runW12Btn = button('Run W12 26-cap / 11-sys coverage', async () => {
    const client = getClient(opts)
    const runW12 = resolveMethod(client, 'runCoverageW12', 'v4CoverageW12Run')
    if (!(isClientLive(opts) && runW12)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await runW12()
      renderW12(res)
      const callsCount = Number.isFinite(Number(res?.summary?.model_calls))
        ? Number(res.summary.model_calls)
        : (Number.isFinite(Number(res?.model_calls)) ? Number(res.model_calls) : 0)
      const msg = 'W12 deterministic coverage run completed (model_calls: ' + String(callsCount) + ').'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderW12(null, msg)
      notify(opts, msg)
    }
  })
  runW12Btn.id = 'hgW12RunBtn'

  const stageBtn = button('Stage local publication bundle', async () => {
    const client = getClient(opts)
    const stageBundle = resolveMethod(client, 'stagePublishBundle', 'v4PublishStage')
    if (!(isClientLive(opts) && stageBundle)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await stageBundle()
      if (res?.projection) lastPreview = res
      renderPublish(res)
      const msg = 'Local publication bundle staged (export_rules_ok: ' + String(res?.export_rules_ok !== false) + '; nothing deployed).'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderPublish(null, msg)
      notify(opts, msg)
    }
  })
  stageBtn.id = 'hgPublishStageBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(
    textNode('p', live ? 'Press Refresh W12 & publish preview to inspect full coverage and local staging rules.' : OFFLINE, { className: 'quiet' })
  )
  renderW12(null, live ? 'Press Refresh W12 & publish preview or Run W12 26-cap / 11-sys coverage.' : OFFLINE)
  renderPublish(null, live ? 'Press Refresh W12 & publish preview to inspect sanitized projection export rules.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Full Coverage & Sanitized Publisher (W12 · W07c)'),
      p('Deterministic 26-capability / 11-system verification with zero model calls and local-only sanitized publication staging.', 'quiet'),
      noDeployNotice,
      row(refreshBtn, runW12Btn, stageBtn),
      statusEl,
      h('W12 26-Capability / 11-System Coverage'),
      w12Out,
      h('W07c Sanitized Projection Preview'),
      publishOut
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 3: W10 Isolated Side-Task + Rank 24 Offline Local Mail Drafts + Rank 16 Calm Milestones -------

export function buildSideTaskPanel(opts = {}) {
  let currentSideTasks = []
  let currentMilestones = []
  let currentMailOffline = true
  let currentMailDrafts = []

  const section = el('section', {
    id: 'f12-sidetask',
    'aria-label': 'Isolated Side Tasks, Local Mail Drafts and Calm Milestones',
  })

  const mailNotice = el('div', { id: 'hgMailOfflineNotice', className: 'hold-frame' },
    textNode('strong', 'R2 Local Mail Policy'),
    textNode('p', MAIL_OFFLINE_NOTICE, { className: 'quiet' }))

  const statusEl = el('div', { id: 'hgSideTaskStatus', 'aria-live': 'polite' })
  const sideTaskOut = el('div', { id: 'hgSideTaskOut', 'aria-live': 'polite' })
  const milestonesOut = el('div', { id: 'hgMilestonesOut', 'aria-live': 'polite' })

  let queryDraft = ''
  const queryRow = input('Isolated side-task query', '', (val) => { queryDraft = val }, 160)
  const queryInput = attachFieldId(queryRow, 'hgSideTaskQueryInput', { placeholder: 'e.g. group local drafts by topic' })

  let milestoneTitleDraft = ''
  const milestoneTitleRow = input('Calm milestone title', '', (val) => { milestoneTitleDraft = val }, 120)
  const milestoneTitleInput = attachFieldId(milestoneTitleRow, 'hgMilestoneTitleInput', { placeholder: 'e.g. Finished chapter outline' })

  let milestoneDomainDraft = 'learning'
  const milestoneDomainRow = input('Milestone domain', 'learning', (val) => { milestoneDomainDraft = val }, 48)
  const milestoneDomainInput = attachFieldId(milestoneDomainRow, 'hgMilestoneDomainInput', { placeholder: 'e.g. learning, code, craft' })

  function renderSideTasks(sideTasks, mailOffline, mailDrafts, note = '') {
    if (note) {
      sideTaskOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of side tasks.', { className: 'quiet' })
      )
      return
    }
    const list = Array.isArray(sideTasks) ? sideTasks : []
    const drafts = Array.isArray(mailDrafts) ? mailDrafts : []
    const offlineFlag = mailOffline !== false

    const kids = [
      el('div', { className: 'hold-frame', 'data-mail-offline-default': String(offlineFlag) },
        textNode('strong', 'W10 Isolated Side-Tasks & Local Draft Groups'),
        textNode('p', 'mail_offline_default: ' + String(offlineFlag) + ' · Side tasks: ' + String(list.length) + ' · Local draft groups: ' + String(drafts.length), { className: 'quiet' })),
    ]

    if (!list.length) {
      kids.push(textNode('p', 'No isolated side tasks recorded yet.', { className: 'quiet' }))
    } else {
      for (let i = 0; i < list.length; i++) {
        const st = list[i]
        const tid = String(st?.task_id ?? st?.side_task_id ?? st?.id ?? 'sidetask-' + String(i + 1))
        const state = String(st?.status ?? st?.state ?? 'completed')
        const query = String(st?.query ?? st?.prompt ?? st?.title ?? st?.kind ?? tid)
        const isolated = st?.isolated !== false
        const cardKids = [
          textNode('strong', tid + ' · ' + state),
          textNode('p', 'Query: ' + query + ' · isolated: ' + String(isolated), { className: 'quiet' }),
        ]
        if (st?.result ?? st?.summary ?? st?.output) {
          const outText = typeof (st.result ?? st.summary ?? st.output) === 'string'
            ? String(st.result ?? st.summary ?? st.output)
            : JSON.stringify(st.result ?? st.summary ?? st.output)
          cardKids.push(textNode('p', 'Result: ' + outText, { className: 'quiet' }))
        }
        kids.push(el('div', {
          className: 'hold-frame',
          'data-side-task-id': tid,
          'data-status': state,
        }, ...cardKids))
      }
    }

    if (drafts.length) {
      for (let i = 0; i < drafts.length; i++) {
        const dr = drafts[i]
        const did = String(dr?.draft_id ?? dr?.group_id ?? dr?.id ?? 'draft-' + String(i + 1))
        const subj = String(dr?.subject ?? dr?.topic ?? dr?.title ?? did)
        const grp = String(dr?.group ?? dr?.folder ?? 'local')
        kids.push(el('div', { className: 'hold-frame', 'data-draft-id': did },
          textNode('strong', 'Local Draft · ' + subj),
          textNode('p', 'Group: ' + grp + ' · Offline draft only (never sent)', { className: 'quiet' })))
      }
    }

    kids.push(textNode('p', 'End of side tasks.', { className: 'quiet' }))
    sideTaskOut.replaceChildren(...kids)
  }

  function renderMilestones(milestones, note = '') {
    if (note) {
      milestonesOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of milestones.', { className: 'quiet' })
      )
      return
    }
    const list = Array.isArray(milestones) ? milestones : []
    const kids = [
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Calm Milestones Log'),
        textNode('p', 'Quiet personal record of completed work — no timers, no pressure.', { className: 'quiet' })),
    ]

    if (!list.length) {
      kids.push(textNode('p', 'No milestones recorded yet.', { className: 'quiet' }))
    } else {
      for (let i = 0; i < list.length; i++) {
        const ms = list[i]
        const mid = String(ms?.milestone_id ?? ms?.id ?? 'milestone-' + String(i + 1))
        const title = String(ms?.title ?? ms?.label ?? ms?.name ?? mid)
        const domain = String(ms?.domain ?? ms?.category ?? 'general')
        const stamp = ms?.recorded_at ?? ms?.created_at ?? ''
        const meta = 'Domain: ' + domain + (stamp ? ' · Recorded: ' + String(stamp) : '')
        kids.push(el('div', {
          className: 'hold-frame',
          'data-milestone-id': mid,
          'data-domain': domain,
        },
          textNode('strong', title),
          textNode('p', meta, { className: 'quiet' })))
      }
    }

    kids.push(textNode('p', 'End of milestones.', { className: 'quiet' }))
    milestonesOut.replaceChildren(...kids)
  }

  function applyStatusResponse(res) {
    currentSideTasks = Array.isArray(res?.side_tasks) ? res.side_tasks : []
    currentMilestones = Array.isArray(res?.milestones) ? res.milestones : []
    currentMailOffline = res?.mail_offline_default !== false
    currentMailDrafts = Array.isArray(res?.mail_drafts)
      ? res.mail_drafts
      : (Array.isArray(res?.draft_groups) ? res.draft_groups : [])
    renderSideTasks(currentSideTasks, currentMailOffline, currentMailDrafts)
    renderMilestones(currentMilestones)
  }

  const refreshBtn = button('Refresh side tasks & milestones', async () => {
    const client = getClient(opts)
    const getStatus = resolveMethod(client, 'getSideTasksStatus', 'v4SideTasksStatus')
    if (!(isClientLive(opts) && getStatus)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderSideTasks([], true, [], OFFLINE)
      renderMilestones([], OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      applyStatusResponse(await getStatus())
      const msg = 'Side tasks, local mail drafts, and calm milestones refreshed.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderSideTasks([], true, [], msg)
      renderMilestones([], msg)
      notify(opts, msg)
    }
  })
  refreshBtn.id = 'hgSideTaskRefreshBtn'

  const runSideTaskBtn = button('Run isolated side task', async () => {
    const client = getClient(opts)
    const runTask = resolveMethod(client, 'runSideTask', 'v4SideTaskRun')
    if (!(isClientLive(opts) && runTask)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    const query = String(queryInput?.value ?? queryDraft ?? '').trim()
    if (!query) {
      const errMsg = 'Enter a query for the isolated side task.'
      statusEl.replaceChildren(textNode('p', errMsg, { className: 'quiet' }))
      notify(opts, errMsg)
      return
    }
    try {
      const res = await runTask({ query })
      const getStatus = resolveMethod(client, 'getSideTasksStatus', 'v4SideTasksStatus')
      if (getStatus) {
        try {
          applyStatusResponse(await getStatus())
        } catch {
          const item = res?.side_task ?? res?.task ?? { task_id: res?.task_id ?? 'side-task', query, status: res?.status ?? 'completed', isolated: true }
          currentSideTasks = [...currentSideTasks, item]
          renderSideTasks(currentSideTasks, currentMailOffline, currentMailDrafts)
        }
      } else {
        const item = res?.side_task ?? res?.task ?? { task_id: res?.task_id ?? 'side-task', query, status: res?.status ?? 'completed', isolated: true }
        currentSideTasks = Array.isArray(res?.side_tasks) ? res.side_tasks : [...currentSideTasks, item]
        renderSideTasks(currentSideTasks, currentMailOffline, currentMailDrafts)
      }
      const msg = 'Isolated side task finished without touching main thread context.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  runSideTaskBtn.id = 'hgSideTaskRunBtn'

  const saveMilestoneBtn = button('Record calm milestone', async () => {
    const client = getClient(opts)
    const saveMs = resolveMethod(client, 'recordMilestone', 'v4MilestoneRecord')
    if (!(isClientLive(opts) && saveMs)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    const title = String(milestoneTitleInput?.value ?? milestoneTitleDraft ?? '').trim()
    const domain = String(milestoneDomainInput?.value ?? milestoneDomainDraft ?? '').trim() || 'general'
    if (!title) {
      const errMsg = 'Enter a milestone title to record.'
      statusEl.replaceChildren(textNode('p', errMsg, { className: 'quiet' }))
      notify(opts, errMsg)
      return
    }
    try {
      const res = await saveMs({ title, domain })
      const getStatus = resolveMethod(client, 'getSideTasksStatus', 'v4SideTasksStatus')
      if (getStatus) {
        try {
          applyStatusResponse(await getStatus())
        } catch {
          const item = res?.milestone ?? { milestone_id: res?.milestone_id ?? 'ms', title, domain }
          currentMilestones = [...currentMilestones, item]
          renderMilestones(currentMilestones)
        }
      } else {
        const item = res?.milestone ?? { milestone_id: res?.milestone_id ?? 'ms', title, domain }
        currentMilestones = Array.isArray(res?.milestones) ? res.milestones : [...currentMilestones, item]
        renderMilestones(currentMilestones)
      }
      const msg = 'Recorded calm milestone: ' + title + ' (' + domain + ').'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  saveMilestoneBtn.id = 'hgMilestoneSaveBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(
    textNode('p', live ? 'Press Refresh side tasks & milestones to inspect W10 tasks, local mail drafts, and milestones.' : OFFLINE, { className: 'quiet' })
  )
  renderSideTasks([], true, [], live ? 'Press Refresh side tasks & milestones to load isolated side tasks.' : OFFLINE)
  renderMilestones([], live ? 'Press Refresh side tasks & milestones to load calm milestones.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Isolated Side-Tasks, Local Mail Drafts & Milestones (W10 · R2)'),
      p('Runs isolated local side queries, organizes offline draft mail locally, and records calm personal milestones.', 'quiet'),
      mailNotice,
      row(refreshBtn),
      statusEl,
      h('W10 Isolated Side-Task'),
      queryRow,
      row(runSideTaskBtn),
      sideTaskOut,
      h('Calm Milestones'),
      milestoneTitleRow,
      milestoneDomainRow,
      row(saveMilestoneBtn),
      milestonesOut
    )
    return [section]
  }

  return { panel }
}

export const createFoundryPanel = buildFoundryPanel
export const createPublishPanel = buildPublishPanel
export const createSideTaskPanel = buildSideTaskPanel
