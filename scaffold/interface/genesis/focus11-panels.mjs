// Charter: 1A-5B, M1-M7, B21, X51, W07a, W09c, W14, W15, U04, U07, D-PHONE (HANDSFREE_LEVEL = H3).
// Focus 11 — Capability Coverage, Schedule Dependency Gate & Recipe Graph (W09c, U07, U04),
// Bounded Reforge Proposals, R3 Grants & 1-Step Rollback (W15),
// Device Mesh RT-X02/RT-X04 & Cosmetic Slot Label Editor (W14, W07a, D-PHONE).
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, calm plain-text copy.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const R3_GRANT_NOTICE = 'R3 Reforge code changes require an explicit user-signed Ed25519 grant — HIVE never auto-grants.'
const HARDWARE_STATUS_NOTE = 'Hardware status: software-verified (physical Pixel 10 deferred per D-PHONE)'
const COSMETIC_SLOT_NOTE = 'Cosmetic display label only — never changes lock, level, or permissions.'
const CANONICAL_W09C_CAPS = ['C02', 'C03', 'C07', 'C08', 'C09', 'C20']
const CANONICAL_U07_INVARIANTS = ['X01', 'X02', 'X03']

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

function countCollection(val) {
  if (Array.isArray(val)) return val.length
  if (typeof val === 'number' && Number.isFinite(val)) return val
  if (val && typeof val === 'object') return Object.keys(val).length
  return 0
}

function shortHash(sha) {
  const s = String(sha ?? '').trim()
  if (!s) return 'none'
  return s.length > 12 ? s.slice(0, 12) : s
}

function formatInvariantSummary(res) {
  const inv = res?.invariants
  if (Array.isArray(inv) && inv.length) {
    return inv.map((item) => {
      if (typeof item === 'string') return item
      const id = String(item?.id ?? item?.code ?? 'invariant')
      const state = item?.ok === false || item?.passed === false ? 'fail' : 'ok'
      return id + ': ' + state
    }).join(' · ')
  }
  if (inv && typeof inv === 'object') {
    const keys = Object.keys(inv)
    if (keys.length) {
      return keys.map((k) => {
        const v = inv[k]
        if (typeof v === 'boolean') return k + ': ' + (v ? 'ok' : 'fail')
        if (v && typeof v === 'object') {
          const ok = v.ok === false || v.passed === false ? 'fail' : 'ok'
          return k + ': ' + ok
        }
        return k + ': ' + String(v ?? 'ok')
      }).join(' · ')
    }
  }
  const orderOk = res?.dependency_order_ok === true ? 'ok' : 'blocked'
  return CANONICAL_U07_INVARIANTS.map((code) => code + ': ' + orderOk).join(' · ')
}

export function buildCoveragePanel(opts = {}) {
  const section = el('section', {
    id: 'f11-coverage',
    'aria-label': 'Capability Coverage, Schedule Dependency Gate and Recipe Graph',
  })

  const statusEl = el('div', { id: 'hgCovStatus', 'aria-live': 'polite' })
  const smokeOut = el('div', { id: 'hgCovSmokeOut', 'aria-live': 'polite' })
  const scheduleOut = el('div', { id: 'hgCovScheduleOut', 'aria-live': 'polite' })
  const recipesOut = el('div', { id: 'hgCovRecipesOut', 'aria-live': 'polite' })

  function renderSmoke(res, note = '') {
    if (note) {
      smokeOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of capability coverage.', { className: 'quiet' })
      )
      return
    }
    const caps = Array.isArray(res?.capabilities) ? res.capabilities : []
    const summary = (res?.summary && typeof res.summary === 'object') ? res.summary : {}
    const total = Number.isFinite(Number(summary.total)) ? Number(summary.total) : caps.length
    const passed = Number.isFinite(Number(summary.passed))
      ? Number(summary.passed)
      : caps.filter((c) => c?.passed === true || c?.ok === true || String(c?.readiness ?? c?.status ?? '').toLowerCase() === 'ready').length
    const modelCalls = Number.isFinite(Number(summary.model_calls))
      ? Number(summary.model_calls)
      : (Number.isFinite(Number(res?.model_calls)) ? Number(res.model_calls) : 0)

    const kids = [
      el('div', { className: 'hold-frame' },
        textNode('strong', 'W09c 6-Capability Smoke (' + String(passed) + ' of ' + String(total) + ' ready)'),
        textNode('p', 'Scope: ' + CANONICAL_W09C_CAPS.join(' / ') + ' · model_calls: ' + String(modelCalls), { className: 'quiet' })),
    ]

    if (!caps.length) {
      kids.push(textNode('p', 'No capability smoke records returned yet.', { className: 'quiet' }))
    } else {
      for (const cap of caps) {
        const capId = String(cap?.capability_id ?? cap?.id ?? cap?.code ?? 'unknown')
        const capName = String(cap?.name ?? cap?.label ?? capId)
        const readiness = String(cap?.readiness ?? cap?.status ?? (cap?.passed === true || cap?.ok === true ? 'ready' : 'pending'))
        const capCalls = Number.isFinite(Number(cap?.model_calls)) ? Number(cap.model_calls) : 0
        const detail = cap?.note ?? cap?.detail ?? cap?.verifier ?? ''
        const cardKids = [
          textNode('strong', capId + ' · ' + capName + ' · ' + readiness),
          textNode('p', 'Readiness: ' + readiness + ' · model_calls: ' + String(capCalls), { className: 'quiet' }),
        ]
        if (detail) cardKids.push(textNode('p', String(detail), { className: 'quiet' }))
        kids.push(el('div', {
          className: 'hold-frame',
          'data-capability-id': capId,
          'data-readiness': readiness,
        }, ...cardKids))
      }
    }
    kids.push(textNode('p', 'End of capability coverage.', { className: 'quiet' }))
    smokeOut.replaceChildren(...kids)
  }

  function renderSchedule(res, note = '') {
    if (note) {
      scheduleOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of schedule gate.', { className: 'quiet' })
      )
      return
    }
    const orderOk = res?.dependency_order_ok === true
    const orders = Array.isArray(res?.work_orders) ? res.work_orders : []
    const invariantLine = formatInvariantSummary(res)

    const kids = [
      el('div', { className: 'hold-frame', 'data-dependency-order-ok': String(orderOk) },
        textNode('strong', 'U07 Schedule Dependency Gate · ' + (orderOk ? 'Valid' : 'Blocked')),
        textNode('p', 'Invariants (' + CANONICAL_U07_INVARIANTS.join(' / ') + '): ' + invariantLine, { className: 'quiet' }),
        textNode('p', 'Work orders evaluated: ' + String(orders.length), { className: 'quiet' })),
    ]

    if (!orders.length) {
      kids.push(textNode('p', 'No scheduled work orders in queue.', { className: 'quiet' }))
    } else {
      for (const wo of orders) {
        const woId = String(wo?.work_order_id ?? wo?.id ?? 'unknown')
        const st = String(wo?.status ?? wo?.state ?? 'queued')
        const deps = Array.isArray(wo?.depends_on) ? wo.depends_on.map(String) : []
        const blockedBy = Array.isArray(wo?.blocked_by) ? wo.blocked_by.map(String) : []
        const meta = 'State: ' + st
          + ' · Depends on: ' + (deps.length ? deps.join(', ') : 'none')
          + (blockedBy.length ? ' · Blocked by: ' + blockedBy.join(', ') : '')
        kids.push(el('div', {
          className: 'hold-frame',
          'data-work-order-id': woId,
          'data-status': st,
        },
          textNode('strong', woId + ' · ' + st),
          textNode('p', meta, { className: 'quiet' })))
      }
    }
    kids.push(textNode('p', 'End of schedule gate.', { className: 'quiet' }))
    scheduleOut.replaceChildren(...kids)
  }

  function renderRecipes(res, note = '') {
    if (note) {
      recipesOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of recipe graph.', { className: 'quiet' })
      )
      return
    }
    const recipes = Array.isArray(res?.recipes) ? res.recipes : []
    const staleCount = Number.isFinite(Number(res?.stale_count))
      ? Number(res.stale_count)
      : recipes.filter((r) => r?.stale === true || String(r?.state ?? r?.status ?? '').toLowerCase() === 'stale').length

    const kids = [
      el('div', { className: 'hold-frame', 'data-stale-count': String(staleCount) },
        textNode('strong', 'U04 Recipe Graph Requalification'),
        textNode('p', 'Recipes: ' + String(recipes.length) + ' · stale_count: ' + String(staleCount), { className: 'quiet' })),
    ]

    if (!recipes.length) {
      kids.push(textNode('p', 'No recipes registered in the graph.', { className: 'quiet' }))
    } else {
      for (const rcp of recipes) {
        const rcpId = String(rcp?.recipe_id ?? rcp?.id ?? 'unknown')
        const st = String(rcp?.state ?? rcp?.status ?? (rcp?.stale ? 'stale' : 'qualified'))
        const isStale = rcp?.stale === true || st.toLowerCase() === 'stale'
        const deps = Array.isArray(rcp?.depends_on ?? rcp?.dependencies)
          ? (rcp.depends_on ?? rcp.dependencies).map(String)
          : []
        kids.push(el('div', {
          className: 'hold-frame',
          'data-recipe-id': rcpId,
          'data-stale': String(isStale),
        },
          textNode('strong', rcpId + ' · ' + st),
          textNode('p', 'Stale: ' + String(isStale) + ' · Dependencies: ' + (deps.length ? deps.join(', ') : 'none'), { className: 'quiet' })))
      }
    }
    kids.push(textNode('p', 'End of recipe graph.', { className: 'quiet' }))
    recipesOut.replaceChildren(...kids)
  }

  const refreshBtn = button('Refresh coverage & gates', async () => {
    const client = getClient(opts)
    const getSmoke = resolveMethod(client, 'getCoverageSmoke', 'v4CoverageSmoke')
    const getGate = resolveMethod(client, 'getScheduleGate', 'v4ScheduleGate')
    const getGraph = resolveMethod(client, 'getRecipeGraph', 'v4RecipesGraph', 'v4RecipeGraph')
    if (!(isClientLive(opts) && (getSmoke || getGate || getGraph))) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderSmoke(null, OFFLINE)
      renderSchedule(null, OFFLINE)
      renderRecipes(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    let lastError = null
    if (getSmoke) {
      try {
        renderSmoke(await getSmoke())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderSmoke(null, lastError)
      }
    } else {
      renderSmoke(null, OFFLINE)
    }
    if (getGate) {
      try {
        renderSchedule(await getGate())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderSchedule(null, lastError)
      }
    } else {
      renderSchedule(null, OFFLINE)
    }
    if (getGraph) {
      try {
        renderRecipes(await getGraph())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderRecipes(null, lastError)
      }
    } else {
      renderRecipes(null, OFFLINE)
    }
    const msg = lastError || 'Coverage, schedule gate, and recipe graph refreshed.'
    statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
    notify(opts, msg)
  })
  refreshBtn.id = 'hgCovRefreshBtn'

  const runSmokeBtn = button('Run 6-capability smoke', async () => {
    const client = getClient(opts)
    const runSmoke = resolveMethod(client, 'runCoverageSmoke', 'v4CoverageSmokeRun')
    if (!(isClientLive(opts) && runSmoke)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await runSmoke()
      renderSmoke(res)
      const msg = '6-capability deterministic smoke completed (model_calls: 0).'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderSmoke(null, msg)
      notify(opts, msg)
    }
  })
  runSmokeBtn.id = 'hgCovRunSmokeBtn'

  // Initial graceful copy
  const live = isClientLive(opts)
  statusEl.replaceChildren(
    textNode('p', live ? 'Press Refresh coverage & gates to inspect W09c, U07, and U04 status.' : OFFLINE, { className: 'quiet' })
  )
  renderSmoke(null, live ? 'Press Refresh coverage & gates or Run 6-capability smoke to inspect C02/C03/C07/C08/C09/C20.' : OFFLINE)
  renderSchedule(null, live ? 'Press Refresh coverage & gates to inspect U07 invariants (X01/X02/X03).' : OFFLINE)
  renderRecipes(null, live ? 'Press Refresh coverage & gates to inspect U04 recipe graph requalification.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Capability Coverage & Dependency Gates (W09c · U07 · U04)'),
      p('Deterministic local verification across C02, C03, C07, C08, C09, and C20 with zero model calls, U07 dependency invariants (X01/X02/X03), and U04 recipe requalification.', 'quiet'),
      row(refreshBtn, runSmokeBtn),
      statusEl,
      h('W09c 6-Capability Smoke'),
      smokeOut,
      h('U07 Schedule Dependency Gate'),
      scheduleOut,
      h('U04 Recipe Graph Requalification'),
      recipesOut
    )
    return [section]
  }

  return { panel }
}

export function buildReforgePanel(opts = {}) {
  let currentProposals = []
  let currentForbiddenZones = []

  const section = el('section', {
    id: 'f11-reforge',
    'aria-label': 'Bounded Reforge Proposals, R3 Grants and Rollback',
  })

  const grantNotice = el('div', { id: 'hgReforgeGrantNotice', className: 'hold-frame' },
    textNode('strong', 'R3 Grant Policy'),
    textNode('p', R3_GRANT_NOTICE, { className: 'quiet' }))
  const statusEl = el('div', { id: 'hgReforgeStatus', 'aria-live': 'polite' })
  const zonesOut = el('div', { id: 'hgReforgeZonesOut', 'aria-live': 'polite' })
  const proposalsOut = el('div', { id: 'hgReforgeProposalsOut', 'aria-live': 'polite' })

  function renderZones(zones, note = '') {
    if (note) {
      zonesOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const list = Array.isArray(zones) ? zones.map(String) : []
    if (!list.length) {
      zonesOut.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Immutable Forbidden Zones'),
          textNode('p', 'No forbidden zones reported yet.', { className: 'quiet' }))
      )
      return
    }
    zonesOut.replaceChildren(
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Immutable Forbidden Zones (' + String(list.length) + ')'),
        ...list.map((z) => textNode('p', z, { className: 'quiet' })))
    )
  }

  async function handleRollback(proposalId) {
    const client = getClient(opts)
    const rollbackFn = resolveMethod(client, 'rollbackReforge', 'v4ReforgeRollback')
    if (!(isClientLive(opts) && rollbackFn)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await rollbackFn(proposalId)
      const getProposals = resolveMethod(client, 'getReforgeProposals', 'v4ReforgeProposals')
      if (getProposals) {
        const refreshed = await getProposals()
        currentForbiddenZones = Array.isArray(refreshed?.forbidden_zones) ? refreshed.forbidden_zones : currentForbiddenZones
        currentProposals = Array.isArray(refreshed?.proposals) ? refreshed.proposals : currentProposals
        renderZones(currentForbiddenZones)
        renderProposals(currentProposals)
      } else {
        currentProposals = currentProposals.map((item) => {
          const id = String(item?.proposal_id ?? item?.id ?? '')
          if (id === String(proposalId)) {
            return { ...item, status: String(res?.status ?? 'rolled_back') }
          }
          return item
        })
        renderProposals(currentProposals)
      }
      const msg = 'Rolled back proposal ' + String(proposalId) + '.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  }

  function renderProposals(proposals, note = '') {
    if (note) {
      proposalsOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of reforge proposals.', { className: 'quiet' })
      )
      return
    }
    const list = Array.isArray(proposals) ? proposals : []
    if (!list.length) {
      proposalsOut.replaceChildren(
        textNode('p', 'No bounded reforge proposals recorded.', { className: 'quiet' }),
        textNode('p', 'End of reforge proposals.', { className: 'quiet' })
      )
      return
    }
    const cards = list.map((prop, idx) => {
      const pid = String(prop?.proposal_id ?? prop?.id ?? 'proposal-' + String(idx + 1))
      const cls = String(prop?.adaptation_class ?? prop?.class ?? 'unknown')
      const st = String(prop?.status ?? 'proposed')
      const shaPrefix = shortHash(prop?.proposal_sha256 ?? prop?.sha256)
      const grantState = prop?.grant_status ?? prop?.r3_grant_status ?? (prop?.grant_id ? 'signed (' + String(prop.grant_id) + ')' : 'none')
      const kids = [
        textNode('strong', pid + ' · ' + cls + ' · ' + st),
        textNode('p', 'adaptation_class: ' + cls + ' · status: ' + st + ' · proposal_sha256: ' + shaPrefix, { className: 'quiet' }),
        textNode('p', 'Grant status: ' + String(grantState), { className: 'quiet' }),
      ]
      if (prop?.target_path) {
        kids.push(textNode('p', 'Target: ' + String(prop.target_path), { className: 'quiet' }))
      }
      if (prop?.summary) {
        kids.push(textNode('p', String(prop.summary), { className: 'quiet' }))
      }
      if (st.toLowerCase() === 'applied') {
        const rbBtn = button('Rollback ' + pid, () => handleRollback(pid))
        rbBtn.setAttribute('data-action', 'rollback-reforge')
        rbBtn.setAttribute('data-proposal-id', pid)
        kids.push(row(rbBtn))
      }
      return el('div', {
        className: 'hold-frame',
        'data-proposal-id': pid,
        'data-status': st,
      }, ...kids)
    })
    proposalsOut.replaceChildren(
      ...cards,
      textNode('p', 'End of reforge proposals.', { className: 'quiet' })
    )
  }

  const refreshBtn = button('Refresh reforge proposals', async () => {
    const client = getClient(opts)
    const getProposals = resolveMethod(client, 'getReforgeProposals', 'v4ReforgeProposals')
    if (!(isClientLive(opts) && getProposals)) {
      statusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderZones([], OFFLINE)
      renderProposals([], OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await getProposals()
      currentForbiddenZones = Array.isArray(res?.forbidden_zones) ? res.forbidden_zones : []
      currentProposals = Array.isArray(res?.proposals) ? res.proposals : []
      renderZones(currentForbiddenZones)
      renderProposals(currentProposals)
      const msg = 'Reforge proposals refreshed.'
      statusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      statusEl.replaceChildren(textNode('p', msg))
      renderZones([], msg)
      renderProposals([], msg)
      notify(opts, msg)
    }
  })
  refreshBtn.id = 'hgReforgeRefreshBtn'

  const live = isClientLive(opts)
  statusEl.replaceChildren(
    textNode('p', live ? 'Press Refresh reforge proposals to inspect proposals, R3 grants, and forbidden zones.' : OFFLINE, { className: 'quiet' })
  )
  renderZones([], live ? 'Immutable forbidden zones will appear after refresh.' : OFFLINE)
  renderProposals([], live ? 'Press Refresh reforge proposals to load proposals.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Bounded Reforge & R3 Grants (W15)'),
      p('Inspects bounded reforge proposals, immutable forbidden zones, R3 grant requirements, and 1-step rollback.', 'quiet'),
      grantNotice,
      row(refreshBtn),
      statusEl,
      h('Immutable Forbidden Zones'),
      zonesOut,
      h('Reforge Proposals'),
      proposalsOut
    )
    return [section]
  }

  return { panel }
}

export function buildMeshPanel(opts = {}) {
  let currentDevices = []
  let currentWorkers = []
  let currentLeases = []

  const section = el('section', {
    id: 'f11-mesh',
    'aria-label': 'Device Mesh and Cosmetic Slot Label Editor',
  })

  const hardwareBanner = el('div', { id: 'hgMeshHardwareStatus', className: 'hold-frame' },
    textNode('strong', 'Mesh Hardware Verification'),
    textNode('p', HARDWARE_STATUS_NOTE, { className: 'quiet' }))

  const meshStatusEl = el('div', { id: 'hgMeshStatus', 'aria-live': 'polite' })
  const lanPolicyOut = el('div', { id: 'hgMeshLanPolicyOut', 'aria-live': 'polite' })
  const dutiesOut = el('div', { id: 'hgMeshDutiesOut', 'aria-live': 'polite' })
  const challengeOut = el('div', { id: 'hgMeshChallengeOut', 'aria-live': 'polite' })
  const devicesOut = el('div', { id: 'hgMeshDevicesOut', 'aria-live': 'polite' })
  const leasesOut = el('div', { id: 'hgMeshLeasesOut', 'aria-live': 'polite' })
  const offloadOut = el('div', { id: 'hgMeshOffloadOut', 'aria-live': 'polite' })
  const companionOut = el('div', { id: 'hgMeshCompanionOut', 'aria-live': 'polite' })

  function renderLanPolicy(policy, note = '', policyError = '') {
    if (note) {
      lanPolicyOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    if (!policy || typeof policy !== 'object') {
      lanPolicyOut.replaceChildren(textNode('p', 'No LAN policy reported.', { className: 'quiet' }))
      return
    }
    const errText = typeof policyError === 'string' ? policyError.trim() : ''
    const mode = errText
      ? 'Config error (fallback loopback-only)'
      : (policy.lan_enabled === true ? 'opt-in private LAN' : 'loopback-only (default)')
    const mdns = policy.mdns_enabled === true ? 'enabled' : 'disabled'
    const ports = Array.isArray(policy.blocked_model_ports) ? policy.blocked_model_ports.map(String).join(', ') : 'none'
    const kids = [
      textNode('strong', 'OD14 Transport Policy · ' + mode),
    ]
    if (errText) {
      kids.push(textNode('p', 'Policy error: ' + errText))
    }
    kids.push(
      textNode('p', 'Bind: ' + String(policy.bind_host ?? '127.0.0.1') + ':' + String(policy.port ?? 8765) + ' · mDNS: ' + mdns, { className: 'quiet' }),
      textNode('p', 'Wildcard bind refused · Blocked model ports: ' + ports + ' · Hardware tested: false', { className: 'quiet' })
    )
    lanPolicyOut.replaceChildren(el('div', { className: 'hold-frame' }, ...kids))
  }

  function formatAge(ageSeconds) {
    if (ageSeconds == null || typeof ageSeconds !== 'number' || !Number.isFinite(ageSeconds) || ageSeconds < 0) {
      return 'no presence report'
    }
    const whole = Math.floor(ageSeconds)
    if (whole < 120) return String(whole) + 's ago'
    return String(Math.floor(whole / 60)) + 'm ago'
  }

  function renderDuties(duties, note = '') {
    if (note) {
      dutiesOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const assignments = (duties && typeof duties === 'object' && duties.assignments && typeof duties.assignments === 'object')
      ? Object.values(duties.assignments)
      : []
    if (!assignments.length) {
      dutiesOut.replaceChildren(textNode('p', 'No advisory duties computed yet.', { className: 'quiet' }))
      return
    }
    const authority = String(duties?.authority ?? 'coordinator_advisory')
    const headerKids = [
      textNode('strong', 'Advisory Duties (' + authority + ')'),
      textNode('p', 'Local PC keeps authority. Physical multi-device hardware is not run.', { className: 'quiet' }),
    ]
    if (typeof duties?.advisory_note === 'string' && duties.advisory_note.trim()) {
      headerKids.push(textNode('p', duties.advisory_note, { className: 'quiet' }))
    }
    const kids = [el('div', { className: 'hold-frame' }, ...headerKids)]
    for (const item of assignments) {
      const did = String(item?.device_id ?? 'device')
      const dutyList = Array.isArray(item?.duties) && item.duties.length ? item.duties.map(String).join(', ') : 'none'
      const vMode = String(item?.visual_mode ?? 'unknown')
      const prov = String(item?.provenance ?? 'paired-device')
      kids.push(el('div', { className: 'hold-frame', 'data-duty-device': did },
        textNode('strong', did + ' · ' + dutyList),
        textNode('p', 'Visual mode: ' + vMode + ' · Provenance: ' + prov + ' (advisory label)', { className: 'quiet' })))
    }
    dutiesOut.replaceChildren(...kids)
  }

  let deviceNameDraft = ''
  const deviceNameRow = input('Pairing device label', '', (val) => { deviceNameDraft = val }, 64)
  const deviceNameInput = attachFieldId(deviceNameRow, 'hgMeshDeviceNameInput', { placeholder: 'e.g. tablet-living-room' })

  async function handleRevokeDevice(deviceId) {
    const client = getClient(opts)
    const revokeFn = resolveMethod(client, 'revokeMeshDevice', 'v4MeshRevoke')
    if (!(isClientLive(opts) && revokeFn)) {
      meshStatusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      await revokeFn(deviceId)
      const getMesh = resolveMethod(client, 'getMeshStatus', 'v4MeshStatus')
      if (getMesh) {
        const snap = await getMesh()
        renderMesh(snap)
      } else {
        currentDevices = currentDevices.map((d) => {
          const id = String(d?.device_id ?? d?.id ?? '')
          return id === String(deviceId) ? { ...d, status: 'revoked', revoked: true } : d
        })
        renderDevices(currentDevices)
      }
      const msg = 'Revoked mesh device ' + String(deviceId) + '.'
      meshStatusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      meshStatusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  }

  function renderDevices(devices, note = '') {
    if (note) {
      devicesOut.replaceChildren(textNode('p', note, { className: 'quiet' }))
      return
    }
    const list = Array.isArray(devices) ? devices : []
    if (!list.length) {
      devicesOut.replaceChildren(textNode('p', 'No paired mesh devices yet.', { className: 'quiet' }))
      return
    }
    const cards = list.map((dev, idx) => {
      const devId = String(dev?.device_id ?? dev?.id ?? 'device-' + String(idx + 1))
      const name = String(dev?.device_name ?? dev?.name ?? dev?.label ?? devId)
      const role = String(dev?.device_role ?? dev?.role ?? dev?.platform ?? 'peer')
      const revoked = dev?.revoked === true || String(dev?.status ?? '').toLowerCase() === 'revoked'
      const st = revoked ? 'revoked' : String(dev?.status ?? 'paired')
      const freshness = revoked
        ? 'revoked'
        : (dev?.report_fresh === true ? 'fresh' : (dev?.report_age_s != null ? 'stale' : 'unreported'))
      const ageLabel = formatAge(dev?.report_age_s)
      const prov = String(dev?.provenance ?? (revoked ? 'revoked-device' : 'paired-device'))
      const dutiesText = Array.isArray(dev?.advised_duties) && dev.advised_duties.length
        ? dev.advised_duties.map(String).join(', ')
        : 'none'
      const visualText = dev?.advised_visual_mode ? String(dev.advised_visual_mode) : 'unreported'
      const kids = [
        textNode('strong', name + ' (' + devId + ') · ' + st),
        textNode('p', 'Role: ' + role + ' · Status: ' + st, { className: 'quiet' }),
        textNode('p', 'Duties: ' + dutiesText + ' · Visual mode: ' + visualText, { className: 'quiet' }),
        textNode('p', 'Presence: ' + freshness + ' (' + ageLabel + ') · Provenance: ' + prov + ' (advisory label)', { className: 'quiet' }),
      ]
      if (!revoked) {
        const revBtn = button('Revoke ' + devId, () => handleRevokeDevice(devId))
        revBtn.setAttribute('data-action', 'revoke-device')
        revBtn.setAttribute('data-device-id', devId)
        kids.push(row(revBtn))
      }
      return el('div', {
        className: 'hold-frame',
        'data-device-id': devId,
        'data-status': st,
        'data-freshness': freshness,
        'data-provenance': prov,
      }, ...kids)
    })
    devicesOut.replaceChildren(...cards)
  }

  function renderLeases(workers, leases, note = '') {
    if (note) {
      leasesOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of device mesh.', { className: 'quiet' })
      )
      return
    }
    const wList = Array.isArray(workers) ? workers : []
    const lList = Array.isArray(leases) ? leases : []
    const kids = [
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Workers & Leases'),
        textNode('p', 'Workers: ' + String(wList.length) + ' · Active leases: ' + String(lList.length), { className: 'quiet' })),
    ]
    for (const w of wList) {
      const wid = String(w?.worker_id ?? w?.id ?? 'worker')
      const wst = String(w?.status ?? w?.state ?? 'online')
      const caps = Array.isArray(w?.capabilities) ? w.capabilities.map(String).join(', ') : ''
      kids.push(el('div', { className: 'hold-frame', 'data-worker-id': wid },
        textNode('strong', 'Worker ' + wid + ' · ' + wst),
        textNode('p', caps ? 'Capabilities: ' + caps : 'State: ' + wst, { className: 'quiet' })))
    }
    if (!lList.length) {
      kids.push(textNode('p', 'No active worker leases.', { className: 'quiet' }))
    } else {
      for (const ls of lList) {
        const lid = String(ls?.job_id ?? ls?.lease_id ?? ls?.id ?? 'lease')
        const wid = String(ls?.worker_id ?? 'unassigned')
        const task = String(ls?.required_capability ?? ls?.task_id ?? ls?.work_order_id ?? 'none')
        const st = String(ls?.state ?? ls?.status ?? 'active')
        kids.push(el('div', { className: 'hold-frame', 'data-lease-id': lid },
          textNode('strong', 'Lease ' + lid + ' · ' + st),
          textNode('p', 'Worker: ' + wid + ' · Capability/Task: ' + task, { className: 'quiet' })))
      }
    }
    kids.push(textNode('p', 'End of device mesh.', { className: 'quiet' }))
    leasesOut.replaceChildren(...kids)
  }

  function renderMesh(res) {
    currentDevices = Array.isArray(res?.devices) ? res.devices : []
    currentWorkers = Array.isArray(res?.workers) ? res.workers : []
    currentLeases = Array.isArray(res?.leases) ? res.leases : []
    renderLanPolicy(res?.lan_policy, '', res?.lan_policy_error)
    renderDuties(res?.duties)
    renderDevices(currentDevices)
    renderLeases(currentWorkers, currentLeases)
  }

  // Worker Registration & Lease Failover Controls
  let workerIdDraft = ''
  const workerIdRow = input('Worker ID', '', (val) => { workerIdDraft = val }, 64)
  const workerIdInput = attachFieldId(workerIdRow, 'hgMeshWorkerIdInput', { placeholder: 'e.g. wrk-office-1' })

  let workerCapsDraft = 'render'
  const workerCapsRow = input('Capabilities (comma-separated)', 'render', (val) => { workerCapsDraft = val }, 128)
  const workerCapsInput = attachFieldId(workerCapsRow, 'hgMeshWorkerCapsInput', { placeholder: 'render, gpu' })

  let workerDeviceIdDraft = ''
  const workerDeviceIdRow = input('Paired device ID (optional)', '', (val) => { workerDeviceIdDraft = val }, 64)
  const workerDeviceIdInput = attachFieldId(workerDeviceIdRow, 'hgMeshWorkerDeviceIdInput', { placeholder: 'e.g. dev-office-1' })

  const workerRegBtn = button('Register worker', async () => {
    const client = getClient(opts)
    const regFn = resolveMethod(client, 'registerMeshWorker', 'v4MeshRegisterWorker')
    if (!(isClientLive(opts) && regFn)) {
      meshStatusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    const wid = String(workerIdInput?.value ?? workerIdDraft ?? '').trim()
    const caps = String(workerCapsInput?.value ?? workerCapsDraft ?? '').split(',').map((s) => s.trim()).filter(Boolean)
    const did = String(workerDeviceIdInput?.value ?? workerDeviceIdDraft ?? '').trim()
    if (!wid || !caps.length) {
      const msg = 'Enter a worker ID and at least one capability.'
      meshStatusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
      return
    }
    try {
      const body = did
        ? { worker_id: wid, capabilities: caps, device_id: did }
        : { worker_id: wid, capabilities: caps }
      await regFn(body)
      const getMesh = resolveMethod(client, 'getMeshStatus', 'v4MeshStatus')
      if (getMesh) renderMesh(await getMesh())
      const msg = 'Registered worker ' + wid + '.'
      meshStatusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      meshStatusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  workerRegBtn.id = 'hgMeshWorkerRegisterBtn'

  const failoverBtn = button('Failover expired leases', async () => {
    const client = getClient(opts)
    const foFn = resolveMethod(client, 'failoverMeshJobs', 'v4MeshFailoverJobs')
    if (!(isClientLive(opts) && foFn)) {
      meshStatusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await foFn({ require_fresh_report: true })
      const getMesh = resolveMethod(client, 'getMeshStatus', 'v4MeshStatus')
      if (getMesh) renderMesh(await getMesh())
      const msg = 'Failover checked: ' + String(res?.reassigned_count ?? 0) + ' reassigned, ' + String(res?.orphaned_count ?? 0) + ' orphaned.'
      meshStatusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      meshStatusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  failoverBtn.id = 'hgMeshFailoverBtn'

  const offloadBtn = button('Check offload advice', async () => {
    const client = getClient(opts)
    const advFn = resolveMethod(client, 'adviseMeshOffload', 'v4MeshOffloadAdvise')
    if (!(isClientLive(opts) && advFn)) {
      offloadOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await advFn({
        data_class: 'P0',
        bytes_up: 1024,
        bytes_down: 1024,
        queue_local_s: 0.2,
        load_local_s: 0.3,
        run_local_s: 1.5,
      })
      const evaluated = Array.isArray(res?.evaluated) ? res.evaluated : []
      let heading = 'Offload advice: stay_local'
      let detail = ''
      if (res?.preferred_worker_id) {
        heading = 'Offload advice: ' + String(res.preferred_worker_id)
        detail = 'Reason: ' + String(res?.reason ?? 'faster_remote') + ' · Private, P2, and speech tasks always stay local.'
      } else if (evaluated.length > 0 && evaluated.every((e) => e?.reason === 'unknown_or_invalid_term')) {
        heading = 'Offload advice: stay_local (not enough measurements)'
        detail = 'Evaluated ' + String(evaluated.length) + ' worker(s): remote runtime measurements are not reported yet (unknown_or_invalid_term). Private, P2, and speech tasks always stay local.'
      } else if (evaluated.length > 0) {
        const summary = evaluated.map((e) => String(e?.worker_id ?? 'worker') + ': ' + String(e?.reason ?? 'stay_local')).join('; ')
        detail = 'Reason: ' + String(res?.reason ?? 'stay_local') + ' (' + summary + ') · Private, P2, and speech tasks always stay local.'
      } else {
        detail = 'Reason: ' + String(res?.reason ?? 'stay_local') + ' (no eligible remote workers) · Private, P2, and speech tasks always stay local.'
      }
      offloadOut.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', heading),
          textNode('p', detail, { className: 'quiet' }))
      )
      notify(opts, 'Offload advice updated.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      offloadOut.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  offloadBtn.id = 'hgMeshOffloadBtn'

  const companionBtn = button('Preview watch view', async () => {
    const client = getClient(opts)
    const prevFn = resolveMethod(client, 'getMeshCompanionPreview', 'v4MeshCompanionPreview')
    if (!(isClientLive(opts) && prevFn)) {
      companionOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    try {
      const res = await prevFn({ form: 'watch' })
      const title = String(res?.title ?? 'HexGenie Mesh')
      const subtitle = String(res?.subtitle ?? '')
      const vMode = String(res?.visual_mode ?? 'still')
      const profile = res?.still_profile ? ' / ' + String(res.still_profile) : ''
      const actions = Array.isArray(res?.actions) ? res.actions.map((a) => String(a?.label ?? a?.id ?? '')).filter(Boolean).join(', ') : 'Open on PC'
      companionOut.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', title),
          textNode('p', subtitle, { className: 'quiet' }),
          textNode('p', 'Mode: ' + vMode + profile + ' · Action: ' + actions, { className: 'quiet' }),
          textNode('p', 'Emulated preview only; physical watch and phone hardware not run.', { className: 'quiet' }))
      )
      notify(opts, 'Companion preview refreshed.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      companionOut.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  companionBtn.id = 'hgMeshCompanionBtn'

  // Cosmetic Slot Label Editor (W07a)
  let slotIdDraft = 'slot:position:S01'
  const slotIdRow = input('Slot ID', 'slot:position:S01', (val) => { slotIdDraft = val }, 80)
  const slotIdInput = attachFieldId(slotIdRow, 'hgSlotIdInput', { placeholder: 'slot:position:S01' })

  let slotLabelDraft = ''
  const slotLabelRow = input('Cosmetic display label', '', (val) => { slotLabelDraft = val }, 64)
  const slotLabelInput = attachFieldId(slotLabelRow, 'hgSlotLabelInput', { placeholder: 'Display label only' })

  const slotStatusEl = el('div', { id: 'hgSlotStatus', 'aria-live': 'polite' })
  const slotsWorldOut = el('div', { id: 'hgSlotsWorldOut', 'aria-live': 'polite' })

  function renderSlotsWorld(res, note = '') {
    if (note) {
      slotsWorldOut.replaceChildren(
        textNode('p', note, { className: 'quiet' }),
        textNode('p', 'End of slot catalog.', { className: 'quiet' })
      )
      return
    }
    const pack = String(res?.pack ?? 'plain')
    const menuCount = countCollection(res?.menus)
    const worldCount = countCollection(res?.world_map)
    const customLabels = (res?.custom_labels && typeof res.custom_labels === 'object')
      ? res.custom_labels
      : ((res?.labels && typeof res.labels === 'object') ? res.labels : {})
    const customEntries = Object.entries(customLabels)

    const kids = [
      el('div', { className: 'hold-frame' },
        textNode('strong', 'Slot World Catalog · Pack: ' + pack),
        textNode('p', 'Menus: ' + String(menuCount) + ' · World map entries: ' + String(worldCount), { className: 'quiet' }),
        textNode('p', COSMETIC_SLOT_NOTE, { className: 'quiet' })),
    ]

    if (customEntries.length) {
      for (const [sid, lbl] of customEntries) {
        kids.push(el('div', { className: 'hold-frame', 'data-slot-id': String(sid) },
          textNode('strong', String(sid)),
          textNode('p', 'Display label: ' + String(lbl), { className: 'quiet' })))
      }
    } else if (Array.isArray(res?.slots) && res.slots.length) {
      for (const s of res.slots.slice(0, 12)) {
        const sid = String(s?.slot_id ?? s?.id ?? 'slot')
        const lbl = String(s?.display_label ?? s?.label ?? s?.plain_name ?? sid)
        kids.push(el('div', { className: 'hold-frame', 'data-slot-id': sid },
          textNode('strong', sid),
          textNode('p', 'Display label: ' + lbl, { className: 'quiet' })))
      }
    } else {
      kids.push(textNode('p', 'No custom cosmetic slot overrides set.', { className: 'quiet' }))
    }
    kids.push(textNode('p', 'End of slot catalog.', { className: 'quiet' }))
    slotsWorldOut.replaceChildren(...kids)
  }

  const refreshBtn = button('Refresh mesh & slots', async () => {
    const client = getClient(opts)
    const getMesh = resolveMethod(client, 'getMeshStatus', 'v4MeshStatus')
    const getSlots = resolveMethod(client, 'getSlotsWorld', 'v4SlotsWorld')
    if (!(isClientLive(opts) && (getMesh || getSlots))) {
      meshStatusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      renderLanPolicy(null, OFFLINE)
      renderDuties(null, OFFLINE)
      renderDevices([], OFFLINE)
      renderLeases([], [], OFFLINE)
      renderSlotsWorld(null, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    let lastError = null
    if (getMesh) {
      try {
        renderMesh(await getMesh())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderLanPolicy(null, lastError)
        renderDuties(null, lastError)
        renderDevices([], lastError)
        renderLeases([], [], lastError)
      }
    } else {
      renderLanPolicy(null, OFFLINE)
      renderDuties(null, OFFLINE)
      renderDevices([], OFFLINE)
      renderLeases([], [], OFFLINE)
    }
    if (getSlots) {
      try {
        renderSlotsWorld(await getSlots())
      } catch (e) {
        lastError = String(e?.message ?? e)
        renderSlotsWorld(null, lastError)
      }
    } else {
      renderSlotsWorld(null, OFFLINE)
    }
    const msg = lastError || 'Device mesh and slot catalog refreshed.'
    meshStatusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
    notify(opts, msg)
  })
  refreshBtn.id = 'hgMeshRefreshBtn'

  const challengeBtn = button('Create pairing challenge', async () => {
    const client = getClient(opts)
    const createChallenge = resolveMethod(client, 'createPairingChallenge', 'v4MeshPairChallenge', 'v4MeshChallenge')
    if (!(isClientLive(opts) && createChallenge)) {
      challengeOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    const deviceLabel = String(deviceNameInput?.value ?? deviceNameDraft ?? '').trim()
    try {
      const payload = deviceLabel ? { device_name: deviceLabel } : {}
      const res = await createChallenge(payload)
      const cid = String(res?.challenge_id ?? res?.id ?? 'challenge')
      const code = String(res?.code ?? res?.pairing_code ?? res?.nonce ?? 'issued')
      const expires = res?.expires_at ? ' · Expires: ' + String(res.expires_at) : ''
      challengeOut.replaceChildren(
        el('div', { className: 'hold-frame', 'data-challenge-id': cid },
          textNode('strong', 'Pairing challenge ' + cid),
          textNode('p', 'Code: ' + code + expires, { className: 'quiet' }))
      )
      notify(opts, 'Pairing challenge created.')
    } catch (e) {
      const msg = String(e?.message ?? e)
      challengeOut.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  challengeBtn.id = 'hgMeshChallengeBtn'

  const slotSaveBtn = button('Save slot label', async () => {
    const client = getClient(opts)
    const setLabel = resolveMethod(client, 'setSlotLabel', 'v4SlotLabelSet', 'v4SlotsLabel')
    if (!(isClientLive(opts) && setLabel)) {
      slotStatusEl.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      notify(opts, OFFLINE)
      return
    }
    const slotId = String(slotIdInput?.value ?? slotIdDraft ?? '').trim()
    const label = String(slotLabelInput?.value ?? slotLabelDraft ?? '').trim()
    if (!slotId || !label) {
      const errMsg = 'Enter both a slot ID and a cosmetic display label.'
      slotStatusEl.replaceChildren(textNode('p', errMsg, { className: 'quiet' }))
      notify(opts, errMsg)
      return
    }
    try {
      const res = await setLabel(slotId, label)
      const savedId = String(res?.slot_id ?? slotId)
      const savedLabel = String(res?.label ?? res?.display_label ?? label)
      const msg = 'Saved cosmetic label for ' + savedId + ': ' + savedLabel + ' (' + COSMETIC_SLOT_NOTE + ')'
      slotStatusEl.replaceChildren(textNode('p', msg, { className: 'quiet' }))
      const getSlots = resolveMethod(client, 'getSlotsWorld', 'v4SlotsWorld')
      if (getSlots) {
        try { renderSlotsWorld(await getSlots()) } catch {}
      }
      notify(opts, msg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      slotStatusEl.replaceChildren(textNode('p', msg))
      notify(opts, msg)
    }
  })
  slotSaveBtn.id = 'hgSlotSaveBtn'

  const live = isClientLive(opts)
  meshStatusEl.replaceChildren(
    textNode('p', live ? 'Press Refresh mesh & slots to inspect paired devices, worker leases, and slot labels.' : OFFLINE, { className: 'quiet' })
  )
  challengeOut.replaceChildren(
    textNode('p', live ? 'No active pairing challenge.' : OFFLINE, { className: 'quiet' })
  )
  renderLanPolicy(null, live ? 'Press Refresh mesh & slots to inspect OD14 transport policy.' : OFFLINE)
  renderDuties(null, live ? 'Press Refresh mesh & slots to load advisory duties.' : OFFLINE)
  renderDevices([], live ? 'Press Refresh mesh & slots to load paired devices.' : OFFLINE)
  renderLeases([], [], live ? 'Press Refresh mesh & slots to load workers and leases.' : OFFLINE)
  offloadOut.replaceChildren(textNode('p', live ? 'Private, P2, and speech tasks always stay local.' : OFFLINE, { className: 'quiet' }))
  companionOut.replaceChildren(textNode('p', live ? 'Emulated preview only; physical watch and phone hardware not run.' : OFFLINE, { className: 'quiet' }))
  slotStatusEl.replaceChildren(
    textNode('p', live ? COSMETIC_SLOT_NOTE : OFFLINE, { className: 'quiet' })
  )
  renderSlotsWorld(null, live ? 'Press Refresh mesh & slots to inspect the slot world catalog.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Device Mesh & Cosmetic Slot Editor (W14 · W07a)'),
      hardwareBanner,
      row(refreshBtn),
      meshStatusEl,
      h('OD14 Transport Policy'),
      lanPolicyOut,
      h('Advisory Node Duties'),
      dutiesOut,
      h('Device Pairing (RT-X02 / RT-X04)'),
      deviceNameRow,
      row(challengeBtn),
      challengeOut,
      h('Paired Devices'),
      devicesOut,
      h('Workers & Leases'),
      workerIdRow,
      workerCapsRow,
      workerDeviceIdRow,
      row(workerRegBtn, failoverBtn),
      leasesOut,
      h('Offload Advisor'),
      row(offloadBtn),
      offloadOut,
      h('Emulated Companion View'),
      row(companionBtn),
      companionOut,
      h('Cosmetic Slot Label Editor (W07a)'),
      p(COSMETIC_SLOT_NOTE, 'quiet'),
      slotIdRow,
      slotLabelRow,
      row(slotSaveBtn),
      slotStatusEl,
      slotsWorldOut
    )
    return [section]
  }

  return { panel }
}

export const createCoveragePanel = buildCoveragePanel
export const createReforgePanel = buildReforgePanel
export const createMeshPanel = buildMeshPanel
