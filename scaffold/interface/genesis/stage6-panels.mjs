// Charter: 1A-5B, M1-M7, M61, HV4-05, HV4-09 (HANDSFREE_LEVEL = H3).
// Stage 6 — Genesis UI Multi-Profile Privacy, Declarative Community Covers (M61) & Offline Planning Panels.
// Pure browser ES module importing ONLY from './controls.mjs'.
// Zero external network/CDN calls, zero innerHTML, zero eval, zero streaks/XP/countdowns (M7).
// Clean offline dormancy on file://.
import { el, p, h, row, button, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const MOM_BLOCKED = 'Blocked: MOM Inc resource catalog not attached.'

function textNode(tag, text, attr = {}) {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}

function splitCsv(raw) {
  return String(raw ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
}

function extractList(res, keys) {
  if (Array.isArray(res)) return res
  if (!res || typeof res !== 'object') return []
  for (const k of keys) {
    if (Array.isArray(res[k])) return res[k]
  }
  return []
}

function profileIdOf(item, fallback = 'default') {
  if (typeof item === 'string') return item
  if (item && typeof item === 'object') {
    return String(item.id ?? item.profile_id ?? item.name ?? fallback)
  }
  return fallback
}

function profileRulesOf(item) {
  if (!item || typeof item !== 'object') return []
  const raw = item.boundary_rules ?? item.rules ?? item.boundaries
  if (Array.isArray(raw)) return raw.map((r) => String(r)).filter(Boolean)
  if (typeof raw === 'string' && raw.trim()) return [raw.trim()]
  if (raw && typeof raw === 'object') {
    const out = []
    if (Array.isArray(raw.notes)) {
      for (const n of raw.notes) {
        if (n != null && String(n).trim()) out.push(String(n).trim())
      }
    }
    for (const [k, v] of Object.entries(raw)) {
      if (k === 'notes' || v == null) continue
      out.push(String(k) + ': ' + String(v))
    }
    return out
  }
  return []
}

function coverMetaOf(c) {
  const attrObj = (c && typeof c.attribution === 'object' && c.attribution !== null)
    ? c.attribution
    : null
  const author = String(c?.author ?? attrObj?.author ?? 'unknown')
  const license = String(c?.license ?? attrObj?.license ?? 'CC-BY-4.0')
  let attribution
  if (typeof c?.attribution === 'string' && c.attribution.trim()) {
    attribution = c.attribution
  } else if (attrObj) {
    const lineage = Array.isArray(attrObj.remixed_from) && attrObj.remixed_from.length
      ? ' · remixed from ' + attrObj.remixed_from.map((h) => String(h).slice(0, 12)).join(', ')
      : ''
    attribution = author + ' (' + license + ')' + lineage
  } else {
    attribution = String(c?.derived_from ?? 'original')
  }
  return { author, license, attribution }
}

export function createProfilesPanel(ctx = {}) {
  const isLive = () => !!ctx?.coordinator?.isLive?.()

  let activeProfileId = 'default'
  let guestActive = false
  let guestSessionId = null
  let loadedProfiles = []
  let activeRules = []

  const section = el('section', { id: 's6-profiles', 'aria-label': 'Multi-Profile Privacy' })

  const activeBadge = textNode('span', 'Active profile: default', {
    id: 'hgProfileActiveBadge',
    role: 'status',
    'aria-live': 'polite',
  })
  const guestBadge = textNode('span', 'Guest sandbox: off', {
    id: 'hgGuestBadge',
    role: 'status',
    'aria-live': 'polite',
  })

  const profileSelect = el('select', { id: 'hgProfileSelect', 'aria-label': 'Household profile' })
  function syncSelectOptions(ids) {
    const unique = []
    for (const id of ids) {
      const s = String(id ?? '').trim()
      if (s && !unique.includes(s)) unique.push(s)
    }
    if (!unique.length) unique.push('default', 'work', 'household')
    profileSelect.replaceChildren(
      ...unique.map((id) => textNode('option', id, { value: id }))
    )
    if (unique.includes(activeProfileId)) profileSelect.value = activeProfileId
    else profileSelect.value = unique[0]
  }
  syncSelectOptions(['default', 'work', 'household'])

  const ruleInput = el('input', {
    id: 'hgProfileRuleInput',
    type: 'text',
    value: '',
    placeholder: 'e.g. short answers at work',
    maxLength: 260,
    'aria-label': 'Boundary rule',
  })

  const rulesOut = el('div', { id: 'hgProfileRulesOut', 'aria-live': 'polite' })
  const profilesOut = el('div', { id: 'hgProfilesOut', 'aria-live': 'polite' })

  function renderBadges() {
    activeBadge.textContent = guestActive
      ? 'Active profile: guest (isolated from ' + activeProfileId + ')'
      : 'Active profile: ' + activeProfileId
    guestBadge.textContent = guestActive
      ? 'Guest sandbox: active (isolated · zero profile memory)'
        + (guestSessionId ? ' · session ' + String(guestSessionId) : '')
      : 'Guest sandbox: off'
    guestToggleBtn.textContent = guestActive ? 'Exit guest sandbox' : 'Enter guest sandbox'
  }

  function renderRules(rules) {
    activeRules = Array.isArray(rules) ? rules.map((r) => String(r)).filter(Boolean) : []
    if (!activeRules.length) {
      rulesOut.replaceChildren(
        textNode('p', 'No boundary rules saved for ' + activeProfileId + ' yet.', { className: 'quiet' })
      )
      return
    }
    rulesOut.replaceChildren(
      ...activeRules.map((rule, i) =>
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Boundary rule ' + (i + 1)),
          textNode('p', rule, { className: 'quiet' })))
    )
  }

  function renderProfiles(profiles, note = '') {
    const kids = []
    if (note) kids.push(textNode('p', note, { className: 'quiet' }))
    if (!profiles.length && !note) {
      kids.push(textNode('p', 'No household profiles loaded yet.', { className: 'quiet' }))
    }
    for (const item of profiles) {
      const id = profileIdOf(item)
      const label = (item && typeof item === 'object' && (item.label || item.name))
        ? String(item.label || item.name)
        : id
      const scopeVal = item && typeof item === 'object' ? (item.scope || item.privacy_scope || item.kind) : ''
      const scope = scopeVal ? ' · ' + String(scopeVal) : ''
      const rules = profileRulesOf(item)
      const summary = rules.length ? 'Boundary rules: ' + rules.join('; ') : 'No boundary rules'
      const marker = id === activeProfileId ? ' (active)' : ''
      kids.push(
        el('div', { className: 'hold-frame' },
          textNode('strong', label + marker + scope),
          textNode('p', summary, { className: 'quiet' }))
      )
    }
    kids.push(textNode('p', 'End of profiles.', { className: 'quiet' }))
    profilesOut.replaceChildren(...kids)
  }

  const refreshBtn = button('Refresh profiles', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.profilesList === 'function')) {
      say(OFFLINE)
      renderProfiles([], OFFLINE)
      return
    }
    try {
      const res = await coord.profilesList()
      loadedProfiles = extractList(res, ['profiles', 'items'])
      if (res && typeof res === 'object') {
        if (res.active_profile != null) activeProfileId = profileIdOf(res.active_profile, activeProfileId)
        else if (res.active != null) activeProfileId = profileIdOf(res.active, activeProfileId)
        if (res.guest_active !== undefined) guestActive = !!res.guest_active
        else if (res.guest_sandbox !== undefined) guestActive = !!res.guest_sandbox
        if (res.guest_session_id !== undefined) guestSessionId = res.guest_session_id || null
      }
      const ids = loadedProfiles.map((pr) => profileIdOf(pr))
      if (ids.length) syncSelectOptions(ids)
      const current = loadedProfiles.find((pr) => profileIdOf(pr) === activeProfileId)
      if (current) renderRules(profileRulesOf(current))
      else if (res && typeof res === 'object' && res.active_profile && typeof res.active_profile === 'object') {
        renderRules(profileRulesOf(res.active_profile))
      } else if (res && typeof res === 'object' && (res.boundary_rules || res.boundaries)) {
        renderRules(profileRulesOf(res))
      }
      renderBadges()
      renderProfiles(loadedProfiles)
    } catch (e) {
      renderProfiles([], String(e?.message ?? e))
    }
  })
  refreshBtn.id = 'hgProfilesRefreshBtn'

  const ruleSaveBtn = button('Save boundary rule', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.profileUpdate === 'function')) {
      say(OFFLINE)
      return
    }
    const rule = String(ruleInput.value ?? '').trim()
    if (!rule) {
      say('Enter a boundary rule first.')
      return
    }
    const nextRules = activeRules.includes(rule) ? activeRules.slice() : [...activeRules, rule]
    try {
      const res = await coord.profileUpdate({
        profile_id: activeProfileId,
        rule,
        boundary_rule: rule,
        boundary_rules: nextRules,
        boundaries: { notes: nextRules },
      })
      const updated = (res && typeof res === 'object')
        ? (res.profile
          ? profileRulesOf(res.profile)
          : profileRulesOf(res))
        : []
      renderRules(updated.length ? updated : nextRules)
      ruleInput.value = ''
      say('Boundary rule saved for ' + activeProfileId + '.')
    } catch (e) {
      rulesOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  ruleSaveBtn.id = 'hgProfileRuleSaveBtn'

  const switchBtn = button('Switch profile', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.profileSwitch === 'function')) {
      say(OFFLINE)
      return
    }
    const targetId = String(profileSelect.value ?? '').trim() || 'default'
    try {
      const res = await coord.profileSwitch({ profile_id: targetId })
      activeProfileId = profileIdOf(
        res?.active_profile ?? res?.profile ?? res?.profile_id ?? targetId,
        targetId
      )
      if (res?.guest_active !== undefined) guestActive = !!res.guest_active
      const resRules = res?.profile
        ? profileRulesOf(res.profile)
        : (res?.active_profile && typeof res.active_profile === 'object'
          ? profileRulesOf(res.active_profile)
          : (res?.boundary_rules || res?.boundaries ? profileRulesOf(res) : null))
      if (resRules) {
        renderRules(resRules)
      } else {
        const match = loadedProfiles.find((pr) => profileIdOf(pr) === activeProfileId)
        renderRules(match ? profileRulesOf(match) : [])
      }
      renderBadges()
      if (loadedProfiles.length) renderProfiles(loadedProfiles)
      say('Switched to profile: ' + activeProfileId + '.')
    } catch (e) {
      profilesOut.replaceChildren(
        textNode('p', String(e?.message ?? e)),
        textNode('p', 'End of profiles.', { className: 'quiet' })
      )
    }
  })
  switchBtn.id = 'hgProfileSwitchBtn'

  const guestToggleBtn = button('Enter guest sandbox', async () => {
    const coord = ctx?.coordinator
    if (!guestActive) {
      if (!(isLive() && typeof coord?.guestEnter === 'function')) {
        say(OFFLINE)
        return
      }
      try {
        const res = await coord.guestEnter({ profile_id: activeProfileId })
        guestActive = res?.guest_active !== undefined ? !!res.guest_active : true
        guestSessionId = res?.session_id ?? res?.guest_session_id ?? res?.guest_id ?? null
        loadedProfiles = []
        activeRules = []
        ruleInput.value = ''
        renderBadges()
        rulesOut.replaceChildren(textNode('p', 'Guest sandbox active — household boundary rules are sealed.', { className: 'quiet' }))
        renderProfiles([], 'Guest sandbox active — household profiles are sealed.')
        say('Guest sandbox active — profile memory isolated.')
      } catch (e) {
        say(String(e?.message ?? e))
      }
    } else {
      if (!(isLive() && typeof coord?.guestExit === 'function')) {
        say(OFFLINE)
        return
      }
      try {
        const res = await coord.guestExit({ session_id: guestSessionId })
        guestActive = res?.guest_active !== undefined ? !!res.guest_active : false
        guestSessionId = null
        loadedProfiles = []
        activeRules = []
        ruleInput.value = ''
        renderBadges()
        renderRules([])
        renderProfiles([], 'Guest sandbox exited. Press Refresh profiles to load household profiles.')
        say('Guest sandbox exited and scrubbed.')
      } catch (e) {
        say(String(e?.message ?? e))
      }
    }
  })
  guestToggleBtn.id = 'hgGuestToggleBtn'

  renderBadges()
  renderRules([])
  renderProfiles([], isLive() ? 'Press Refresh profiles to load household profiles.' : OFFLINE)

  function panel() {
    renderBadges()
    section.replaceChildren(
      h('Multi-Profile Privacy & Guest Sandbox'),
      p('Keep household profiles separated with explicit boundary rules and an isolated Guest Sandbox. Dormant on file://.', 'quiet'),
      row(activeBadge, guestBadge),
      row(refreshBtn, guestToggleBtn),
      el('label', { className: 'line' }, 'Household profile', profileSelect),
      row(switchBtn),
      el('label', { className: 'line' }, 'Boundary rule', ruleInput),
      row(ruleSaveBtn),
      rulesOut,
      profilesOut
    )
    return [section]
  }

  return { panel }
}

export function createCoversPanel(ctx = {}) {
  const isLive = () => !!ctx?.coordinator?.isLive?.()

  let loadedCovers = []

  const section = el('section', { id: 's6-covers', 'aria-label': 'Declarative Community Covers' })

  const coverSelect = el('select', { id: 'hgCoverSelect', 'aria-label': 'Community cover' })
  function syncCoverOptions(covers) {
    if (!covers.length) {
      coverSelect.replaceChildren(textNode('option', 'calm-slate', { value: 'calm-slate' }))
      coverSelect.value = 'calm-slate'
      return
    }
    coverSelect.replaceChildren(
      ...covers.map((c) => {
        const id = typeof c === 'string' ? c : String(c?.id ?? c?.cover_id ?? c?.name ?? 'cover')
        const label = typeof c === 'string' ? c : String(c?.name ?? c?.title ?? id)
        return textNode('option', label, { value: id })
      })
    )
    const first = covers[0]
    coverSelect.value = typeof first === 'string'
      ? first
      : String(first?.id ?? first?.cover_id ?? first?.name ?? 'cover')
  }
  syncCoverOptions([])

  const remixNameInput = el('input', {
    id: 'hgCoverRemixNameInput',
    type: 'text',
    value: '',
    placeholder: 'Remix cover name',
    maxLength: 120,
    'aria-label': 'Remix cover name',
  })
  const remixAuthorInput = el('input', {
    id: 'hgCoverRemixAuthorInput',
    type: 'text',
    value: '',
    placeholder: 'Remix author / attribution',
    maxLength: 120,
    'aria-label': 'Remix author',
  })

  const coversOut = el('div', { id: 'hgCoversOut', 'aria-live': 'polite' })
  const coverActionOut = el('div', { id: 'hgCoverActionOut', 'aria-live': 'polite' })

  function renderCovers(covers, note = '') {
    const kids = []
    if (note) kids.push(textNode('p', note, { className: 'quiet' }))
    if (!covers.length && !note) {
      kids.push(textNode('p', 'No declarative community covers loaded yet.', { className: 'quiet' }))
    }
    for (const c of covers) {
      if (typeof c === 'string') {
        kids.push(
          el('div', { className: 'hold-frame' },
            textNode('strong', c),
            textNode('p', 'Declarative offline cover', { className: 'quiet' }))
        )
        continue
      }
      const title = String(c?.name ?? c?.title ?? c?.id ?? 'untitled cover')
      const meta = coverMetaOf(c)
      const desc = c?.description ? String(c.description) : ''
      const cardKids = [
        textNode('strong', title),
        textNode('p', 'Author: ' + meta.author + ' · License: ' + meta.license, { className: 'quiet' }),
        textNode('p', 'Attribution: ' + meta.attribution, { className: 'quiet' }),
      ]
      if (desc) cardKids.push(textNode('p', desc, { className: 'quiet' }))
      kids.push(el('div', { className: 'hold-frame' }, ...cardKids))
    }
    kids.push(textNode('p', 'End of covers.', { className: 'quiet' }))
    coversOut.replaceChildren(...kids)
  }

  const listBtn = button('Load covers', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.coversList === 'function')) {
      say(OFFLINE)
      renderCovers([], OFFLINE)
      return
    }
    try {
      const res = await coord.coversList()
      loadedCovers = extractList(res, ['covers', 'items'])
      syncCoverOptions(loadedCovers)
      renderCovers(loadedCovers)
    } catch (e) {
      renderCovers([], String(e?.message ?? e))
    }
  })
  listBtn.id = 'hgCoversListBtn'

  const applyBtn = button('Preview / Apply cover', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.coverApply === 'function')) {
      say(OFFLINE)
      return
    }
    const coverId = String(coverSelect.value ?? '').trim()
    try {
      const res = await coord.coverApply({ cover_id: coverId })
      const cover = res?.cover ?? res ?? {}
      const name = String(cover.name ?? cover.title ?? cover.cover_id ?? coverId)
      const hasMeta = cover.author != null || cover.license != null || cover.attribution != null
      const meta = hasMeta ? coverMetaOf(cover) : null
      const detail = meta
        ? 'Declarative offline cover · Author: ' + meta.author + ' · License: ' + meta.license + ' · Attribution: ' + meta.attribution
        : 'Declarative offline cover'
      const status = (res && res.ok === false) ? 'refused' : 'applied'
      coverActionOut.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Cover ' + status + ': ' + name),
          textNode('p', detail, { className: 'quiet' }))
      )
      say('Cover ' + status + ': ' + name)
    } catch (e) {
      coverActionOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  applyBtn.id = 'hgCoverApplyBtn'

  const remixBtn = button('Remix with attribution', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.coverRemix === 'function')) {
      say(OFFLINE)
      return
    }
    const sourceId = String(coverSelect.value ?? '').trim()
    const name = String(remixNameInput.value ?? '').trim()
    const author = String(remixAuthorInput.value ?? '').trim()
    try {
      const res = await coord.coverRemix({
        source_cover_id: sourceId,
        base_id: sourceId,
        cover_id: sourceId,
        name,
        new_name: name,
        author,
      })
      const remix = res?.cover ?? res?.remix ?? res ?? {}
      const remixName = String(remix.name ?? (name || (sourceId + '-remix')))
      const meta = coverMetaOf({
        ...remix,
        author: remix.author ?? remix.attribution?.author ?? (author || 'local'),
        derived_from: remix.derived_from ?? ('Remixed from ' + sourceId),
      })
      coverActionOut.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Remixed cover: ' + remixName),
          textNode('p', 'Author: ' + meta.author + ' · License: ' + meta.license, { className: 'quiet' }),
          textNode('p', 'Attribution: ' + meta.attribution, { className: 'quiet' }))
      )
      say('Cover remixed with attribution preserved.')
    } catch (e) {
      coverActionOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  remixBtn.id = 'hgCoverRemixBtn'

  const exportBtn = button('Export-clean check', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.coverExport === 'function')) {
      say(OFFLINE)
      return
    }
    const coverId = String(coverSelect.value ?? '').trim()
    try {
      const res = await coord.coverExport({ cover_id: coverId })
      const leaks = Array.isArray(res?.leaks) ? res.leaks : []
      const clean = leaks.length === 0 && !!(res?.clean ?? res?.export_clean ?? res?.ok)
      const detail = res?.reason
        ?? res?.why_plain
        ?? (leaks.length ? 'Leaks: ' + leaks.map(String).join('; ') : null)
        ?? (clean ? 'No private data or scripts detected.' : 'Blocked by export safety check.')
      const hasMeta = res?.author != null || res?.license != null || res?.attribution != null
      const meta = hasMeta ? coverMetaOf(res) : null
      const metaSuffix = meta ? ' · License: ' + meta.license + ' · Attribution: ' + meta.attribution : ''
      coverActionOut.replaceChildren(
        el('div', { className: 'hold-frame' },
          textNode('strong', 'Export-clean check: ' + (clean ? 'clean' : 'blocked')),
          textNode('p', String(detail) + metaSuffix, { className: 'quiet' }))
      )
      say('Export-clean check: ' + (clean ? 'clean.' : 'blocked.'))
    } catch (e) {
      coverActionOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  exportBtn.id = 'hgCoverExportBtn'

  renderCovers([], isLive() ? 'Press Load covers to inspect declarative offline covers.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Declarative Community Covers (M61)'),
      p('Offline declarative skins with plain-text author, license and attribution metadata. No scripts or remote assets.', 'quiet'),
      row(listBtn),
      el('label', { className: 'line' }, 'Selected cover', coverSelect),
      row(applyBtn, exportBtn),
      el('label', { className: 'line' }, 'Remix name', remixNameInput),
      el('label', { className: 'line' }, 'Remix author', remixAuthorInput),
      row(remixBtn),
      coverActionOut,
      coversOut
    )
    return [section]
  }

  return { panel }
}

export function createPlanningPanel(ctx = {}) {
  const isLive = () => !!ctx?.coordinator?.isLive?.()

  let lastMealPlanId = null

  const section = el('section', { id: 's6-planning', 'aria-label': 'Offline Planning' })

  // 1. Meal / Pantry planner + swap
  const pantryInput = el('input', {
    id: 'hgMealPantryInput',
    type: 'text',
    value: '',
    placeholder: 'Pantry items (comma-separated, e.g. oats, beans, rice)',
    maxLength: 260,
    'aria-label': 'Pantry items',
  })
  const swapSlotInput = el('input', {
    id: 'hgMealSwapSlotInput',
    type: 'text',
    value: '',
    placeholder: 'Meal slot or day to swap (e.g. mon or dinner-1)',
    maxLength: 120,
    'aria-label': 'Meal slot to swap',
  })
  const mealOut = el('div', { id: 'hgMealOut', 'aria-live': 'polite' })

  function renderMeals(res, headingLabel) {
    if (res && typeof res === 'object' && (res.id || res.plan_id)) {
      lastMealPlanId = String(res.id ?? res.plan_id)
    }
    const meals = extractList(res, ['meals', 'prep_schedule', 'plan', 'items'])
    const kids = [textNode('strong', headingLabel)]
    if (meals.length) {
      for (const m of meals) {
        if (typeof m === 'string') {
          kids.push(textNode('p', m, { className: 'quiet' }))
        } else {
          const title = String(m?.slot ?? m?.day ?? 'meal')
            + ' · ' + String(m?.title ?? m?.name ?? m?.recipe_id ?? m?.meal ?? 'dish')
          const ing = Array.isArray(m?.ingredients)
            ? 'Ingredients: ' + m.ingredients.map(String).join(', ')
            : (m?.prep_min != null ? 'Prep: ' + String(m.prep_min) + ' min' : String(m?.notes ?? ''))
          kids.push(el('div', { className: 'hold-frame' }, textNode('strong', title), textNode('p', ing, { className: 'quiet' })))
        }
      }
    } else if (res?.meal && typeof res.meal === 'object') {
      const m = res.meal
      const title = String(m.slot ?? m.day ?? 'meal') + ' · ' + String(m.title ?? m.name ?? m.recipe_id ?? 'dish')
      const ing = Array.isArray(m.ingredients) ? 'Ingredients: ' + m.ingredients.map(String).join(', ') : String(m.notes ?? '')
      kids.push(el('div', { className: 'hold-frame' }, textNode('strong', title), textNode('p', ing, { className: 'quiet' })))
    } else if (res?.days && typeof res.days === 'object') {
      for (const [day, recipe] of Object.entries(res.days)) {
        kids.push(el('div', { className: 'hold-frame' }, textNode('strong', day + ' · ' + String(recipe))))
      }
    } else {
      kids.push(textNode('p', String(res?.summary ?? 'Meal plan updated.'), { className: 'quiet' }))
    }
    if (Array.isArray(res?.grocery_list) && res.grocery_list.length) {
      kids.push(textNode('p', 'Grocery list: ' + res.grocery_list.map(String).join(', '), { className: 'quiet' }))
    } else if (res?.shopping_list && typeof res.shopping_list === 'object') {
      const entries = Object.entries(res.shopping_list).map(([k, v]) => k + ': ' + String(v))
      if (entries.length) {
        kids.push(textNode('p', 'Shopping list: ' + entries.join(', '), { className: 'quiet' }))
      }
    }
    mealOut.replaceChildren(...kids)
  }

  const mealPlanBtn = button('Build meal plan', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.mealPlan === 'function')) {
      say(OFFLINE)
      mealOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      return
    }
    try {
      const res = await coord.mealPlan({ pantry: splitCsv(pantryInput.value) })
      renderMeals(res, 'Offline Meal Plan')
    } catch (e) {
      mealOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  mealPlanBtn.id = 'hgMealPlanBtn'

  const mealSwapBtn = button('Swap meal', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.mealSwap === 'function')) {
      say(OFFLINE)
      mealOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      return
    }
    const slot = String(swapSlotInput.value ?? '').trim() || 'mon'
    try {
      const payload = { slot, day: slot, pantry: splitCsv(pantryInput.value) }
      if (lastMealPlanId) payload.plan_id = lastMealPlanId
      const res = await coord.mealSwap(payload)
      renderMeals(res, 'Swapped Meal · ' + slot)
    } catch (e) {
      mealOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  mealSwapBtn.id = 'hgMealSwapBtn'

  // 2. Daily .ics energy planner
  const energySelect = el('select', { id: 'hgDailyEnergySelect', 'aria-label': 'Daily energy level' })
  for (const level of ['low', 'medium', 'high']) {
    energySelect.append(textNode('option', level, { value: level }))
  }
  energySelect.value = 'medium'

  const dailyTasksInput = el('input', {
    id: 'hgDailyTasksInput',
    type: 'text',
    value: '',
    placeholder: 'Tasks for today (comma-separated)',
    maxLength: 260,
    'aria-label': 'Daily tasks',
  })
  const dailyOut = el('div', { id: 'hgDailyOut', 'aria-live': 'polite' })

  const dailyPlanBtn = button('Plan day (.ics)', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.dailyPlan === 'function')) {
      say(OFFLINE)
      dailyOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      return
    }
    const level = String(energySelect.value ?? 'medium')
    try {
      const res = await coord.dailyPlan({
        energy: level,
        energy_level: level,
        tasks: splitCsv(dailyTasksInput.value),
      })
      const blocks = extractList(res, ['blocks', 'events', 'schedule'])
      const kids = [textNode('strong', 'Daily Energy Plan · ' + String(res?.energy_level ?? res?.energy ?? level))]
      for (const b of blocks) {
        if (typeof b === 'string') {
          kids.push(textNode('p', b, { className: 'quiet' }))
        } else {
          const span = [b?.start, b?.end].filter(Boolean).join('–')
          const title = (span ? span + ' · ' : '') + String(b?.title ?? b?.task ?? b?.summary ?? 'block')
          const note = b?.energy
            ? 'Energy: ' + String(b.energy)
            : (b?.kind ? String(b.kind) : String(b?.notes ?? ''))
          kids.push(el('div', { className: 'hold-frame' }, textNode('strong', title), textNode('p', note, { className: 'quiet' })))
        }
      }
      if (typeof res?.ics === 'string' && res.ics.trim()) {
        kids.push(textNode('pre', res.ics.slice(0, 800), { className: 'quiet' }))
      }
      dailyOut.replaceChildren(...kids)
    } catch (e) {
      dailyOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  dailyPlanBtn.id = 'hgDailyPlanBtn'

  // 3. Project DAG milestones / next-actions
  const projectGoalInput = el('input', {
    id: 'hgProjectGoalInput',
    type: 'text',
    value: '',
    placeholder: 'Project goal or milestone',
    maxLength: 260,
    'aria-label': 'Project goal',
  })
  const projectOut = el('div', { id: 'hgProjectOut', 'aria-live': 'polite' })

  const projectPlanBtn = button('Plan project DAG', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.projectPlan === 'function')) {
      say(OFFLINE)
      projectOut.replaceChildren(textNode('p', OFFLINE, { className: 'quiet' }))
      return
    }
    try {
      const res = await coord.projectPlan({ goal: String(projectGoalInput.value ?? '').trim() })
      const milestones = extractList(res, ['milestones', 'nodes', 'dag'])
      const nextActions = extractList(res, ['next_actions', 'actions'])
      const kids = [textNode('strong', 'Project DAG · ' + String(res?.goal ?? (projectGoalInput.value || 'plan')))]
      for (const m of milestones) {
        if (typeof m === 'string') {
          kids.push(textNode('p', 'Milestone: ' + m, { className: 'quiet' }))
        } else {
          const title = String(m?.id ? (m.id + ' · ') : '') + String(m?.title ?? m?.name ?? 'milestone')
          const deps = Array.isArray(m?.depends_on) && m.depends_on.length
            ? 'Depends on: ' + m.depends_on.map(String).join(', ')
            : 'No prerequisites'
          kids.push(el('div', { className: 'hold-frame' }, textNode('strong', title), textNode('p', deps, { className: 'quiet' })))
        }
      }
      if (nextActions.length) {
        kids.push(textNode('strong', 'Next actions'))
        for (const a of nextActions) {
          const line = typeof a === 'string' ? a : String(a?.title ?? a?.action ?? a?.id ?? '')
          kids.push(textNode('p', line, { className: 'quiet' }))
        }
      }
      projectOut.replaceChildren(...kids)
    } catch (e) {
      projectOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  projectPlanBtn.id = 'hgProjectPlanBtn'

  // 4. Honest MOM Inc Resource Discovery panel
  const momQueryInput = el('input', {
    id: 'hgMomQueryInput',
    type: 'text',
    value: '',
    placeholder: 'Resource topic (optional)',
    maxLength: 200,
    'aria-label': 'MOM Inc resource query',
  })
  const momOut = el('div', { id: 'hgMomOut', 'aria-live': 'polite' })
  momOut.replaceChildren(textNode('p', MOM_BLOCKED, { className: 'quiet' }))

  const momStatusBtn = button('Check MOM Inc catalog', async () => {
    const coord = ctx?.coordinator
    if (!(isLive() && typeof coord?.momCatalogStatus === 'function')) {
      say(OFFLINE)
      momOut.replaceChildren(
        textNode('p', MOM_BLOCKED, { className: 'quiet' }),
        textNode('p', OFFLINE, { className: 'quiet' })
      )
      return
    }
    try {
      const res = await coord.momCatalogStatus({ query: String(momQueryInput.value ?? '').trim() })
      const resources = extractList(res, ['resources', 'items', 'entries'])
      const attachedFlag = res?.catalog_attached ?? res?.attached
      const isUnattached = !res
        || attachedFlag === false
        || res.status === 'unattached'
        || res.blocked === true
        || (typeof res.status === 'string' && /^blocked/i.test(res.status))
        || (attachedFlag !== true && !resources.length)
      if (isUnattached) {
        const extra = res?.why_plain ?? res?.reason ?? (typeof res?.status === 'string' && res.status !== 'unattached' ? res.status : '')
        const kids = [textNode('p', MOM_BLOCKED, { className: 'quiet' })]
        if (extra && String(extra) !== MOM_BLOCKED) {
          kids.push(textNode('p', String(extra), { className: 'quiet' }))
        }
        momOut.replaceChildren(...kids)
        return
      }
      const kids = [
        textNode('strong', 'MOM Inc Resource Catalog · attached (' + String(res.count ?? resources.length) + ')'),
      ]
      for (const r of resources) {
        if (typeof r === 'string') {
          kids.push(textNode('p', r, { className: 'quiet' }))
        } else {
          const metaParts = [r?.summary ?? r?.category ?? '', r?.source ? 'Source: ' + String(r.source) : '', r?.date ? String(r.date) : ''].filter(Boolean)
          kids.push(
            el('div', { className: 'hold-frame' },
              textNode('strong', String(r?.title ?? r?.name ?? r?.id ?? 'resource')),
              textNode('p', metaParts.join(' · '), { className: 'quiet' }))
          )
        }
      }
      momOut.replaceChildren(...kids)
    } catch (e) {
      momOut.replaceChildren(textNode('p', String(e?.message ?? e)))
    }
  })
  momStatusBtn.id = 'hgMomStatusBtn'

  const planEnd = textNode('p', 'End of plan.', { id: 'hgPlanEnd', className: 'quiet' })

  function panel() {
    section.replaceChildren(
      h('Offline Planning (Meals, Daily .ics, Project DAG & MOM Inc)'),
      p('Plan meals from your pantry, generate local .ics energy blocks, map project milestones, and inspect MOM Inc resource availability without external fetches.', 'quiet'),
      h('Meal & Pantry Planner'),
      el('label', { className: 'line' }, 'Pantry', pantryInput),
      el('label', { className: 'line' }, 'Swap slot', swapSlotInput),
      row(mealPlanBtn, mealSwapBtn),
      mealOut,
      h('Daily .ics Energy Planner'),
      el('label', { className: 'line' }, 'Energy level', energySelect),
      el('label', { className: 'line' }, 'Daily tasks', dailyTasksInput),
      row(dailyPlanBtn),
      dailyOut,
      h('Project DAG Milestones & Next-Actions'),
      el('label', { className: 'line' }, 'Project goal', projectGoalInput),
      row(projectPlanBtn),
      projectOut,
      h('MOM Inc Resource Discovery'),
      el('label', { className: 'line' }, 'Resource query', momQueryInput),
      row(momStatusBtn),
      momOut,
      planEnd
    )
    return [section]
  }

  return { panel }
}
