// Stage 6 — Multi-Profile Privacy, Declarative Community Covers (M61) & Offline Planning UI unit tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/stage6-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  createProfilesPanel,
  createCoversPanel,
  createPlanningPanel,
} from './stage6-panels.mjs'

// ---- Minimal DOM stub (with innerHTML trap for XSS verification) ----
const elements = {}
function textOf(k) {
  if (k == null) return ''
  if (typeof k === 'string') return k
  if (typeof k.textContent === 'string') return k.textContent
  return String(k)
}
function makeElement(tag = 'div') {
  const node = {
    nodeType: 1,
    tagName: String(tag).toUpperCase(),
    style: {},
    className: '',
    textContent: '',
    children: [],
    _children: [],
    onclick: null,
    onchange: null,
    value: '',
    files: null,
    disabled: false,
    checked: false,
    options: [],
    isConnected: true,
    parentElement: null,
    dataset: {},
    attributes: {},
    cloneNode() { return makeElement(tag) },
    querySelector() { return null },
    querySelectorAll() { return [] },
    setAttribute(k, v) { this.attributes[k] = String(v) },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null },
    addEventListener() {},
    remove() {},
    focus() {},
    blur() {},
    add(opt) { this.options.push(opt) },
  }
  Object.defineProperty(node, 'innerHTML', {
    get() { return '' },
    set() { throw new Error('XSS violation: innerHTML assignment is forbidden') },
    configurable: true,
  })
  Object.defineProperty(node, 'outerHTML', {
    get() { return '' },
    set() { throw new Error('XSS violation: outerHTML assignment is forbidden') },
    configurable: true,
  })
  node.append = function (...kids) {
    kids.forEach((k) => {
      if (k && typeof k === 'object' && typeof k.nodeType === 'number') {
        node._children.push(k)
        node.children.push(k)
        node.textContent = node.textContent ? node.textContent + ' ' + textOf(k) : textOf(k)
      } else {
        const t = textOf(k)
        node.textContent = node.textContent ? node.textContent + ' ' + t : t
      }
    })
  }
  node.replaceChildren = function (...kids) {
    node._children = []
    node.children = []
    node.textContent = ''
    node.append(...kids)
  }
  node.click = function () { if (node.onclick) return node.onclick() }
  Object.defineProperty(node, 'id', {
    set(v) { elements[v] = node; node._id = v },
    get() { return node._id },
    configurable: true,
  })
  return node
}
const document = {
  createElement(tag) { return makeElement(tag) },
  getElementById(id) {
    if (Object.prototype.hasOwnProperty.call(elements, id)) return elements[id]
    const e = makeElement('div')
    elements[id] = e
    return e
  },
}
globalThis.document = document

function collectTags(node, acc = []) {
  if (!node || typeof node !== 'object') return acc
  if (node.tagName) acc.push(node.tagName)
  for (const ch of (node._children || [])) collectTags(ch, acc)
  return acc
}

function collectText(node) {
  if (!node || typeof node !== 'object') return ''
  if (!node._children || !node._children.length) return String(node.textContent || '')
  return node._children.map(collectText).join(' ')
}

test('all required section and control element ids exist', () => {
  const ctx = { state: { activeSelection: null }, coordinator: { isLive: () => false } }
  const pNodes = createProfilesPanel(ctx).panel()
  const cNodes = createCoversPanel(ctx).panel()
  const plNodes = createPlanningPanel(ctx).panel()

  assert.equal(pNodes.length, 1)
  assert.equal(pNodes[0].id, 's6-profiles')
  assert.equal(cNodes.length, 1)
  assert.equal(cNodes[0].id, 's6-covers')
  assert.equal(plNodes.length, 1)
  assert.equal(plNodes[0].id, 's6-planning')

  const ids = [
    's6-profiles',
    'hgProfileActiveBadge', 'hgGuestBadge', 'hgProfilesRefreshBtn',
    'hgProfileSelect', 'hgProfileSwitchBtn', 'hgProfileRuleInput',
    'hgProfileRuleSaveBtn', 'hgGuestToggleBtn', 'hgProfileRulesOut', 'hgProfilesOut',
    's6-covers',
    'hgCoversListBtn', 'hgCoverSelect', 'hgCoverApplyBtn',
    'hgCoverRemixNameInput', 'hgCoverRemixAuthorInput', 'hgCoverRemixBtn',
    'hgCoverExportBtn', 'hgCoversOut', 'hgCoverActionOut',
    's6-planning',
    'hgMealPantryInput', 'hgMealSwapSlotInput', 'hgMealPlanBtn', 'hgMealSwapBtn', 'hgMealOut',
    'hgDailyEnergySelect', 'hgDailyTasksInput', 'hgDailyPlanBtn', 'hgDailyOut',
    'hgProjectGoalInput', 'hgProjectPlanBtn', 'hgProjectOut',
    'hgMomQueryInput', 'hgMomStatusBtn', 'hgMomOut', 'hgPlanEnd',
  ]
  for (const id of ids) {
    assert.ok(Object.prototype.hasOwnProperty.call(elements, id), 'has element ' + id)
  }
})

test('profiles: live profilesList, profileUpdate, profileSwitch, guestEnter and guestExit forwarding', async () => {
  const calls = []
  const ctx = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      profilesList: async () => {
        calls.push(['profilesList'])
        return {
          active_profile: 'work',
          guest_active: false,
          profiles: [
            { id: 'default', label: 'Personal', scope: 'private', boundary_rules: ['keep personal notes local'] },
            { id: 'work', label: 'Work', scope: 'work', boundary_rules: ['short answers at work'] },
          ],
        }
      },
      profileUpdate: async (payload) => {
        calls.push(['profileUpdate', payload])
        return {
          ok: true,
          profile: {
            id: payload.profile_id,
            boundary_rules: payload.boundary_rules,
          },
        }
      },
      profileSwitch: async (payload) => {
        calls.push(['profileSwitch', payload])
        return {
          ok: true,
          active_profile: payload.profile_id,
          profile: {
            id: payload.profile_id,
            boundary_rules: ['keep personal notes local'],
          },
        }
      },
      guestEnter: async (payload) => {
        calls.push(['guestEnter', payload])
        return { ok: true, guest_active: true, session_id: 'guest-42' }
      },
      guestExit: async (payload) => {
        calls.push(['guestExit', payload])
        return { ok: true, guest_active: false }
      },
    },
  }

  createProfilesPanel(ctx).panel()

  await document.getElementById('hgProfilesRefreshBtn').click()
  assert.equal(calls[0][0], 'profilesList')
  assert.ok(document.getElementById('hgProfileActiveBadge').textContent.includes('work'))
  assert.ok(document.getElementById('hgProfileRulesOut').textContent.includes('short answers at work'))

  const profilesOut = document.getElementById('hgProfilesOut')
  assert.ok(profilesOut.textContent.includes('Work'))
  const markers = profilesOut.textContent.match(/End of profiles\./g) || []
  assert.equal(markers.length, 1, 'single End of profiles. marker')
  assert.ok(profilesOut.textContent.trimEnd().endsWith('End of profiles.'), 'ends with End of profiles.')

  document.getElementById('hgProfileRuleInput').value = 'no personal reminders during work hours'
  await document.getElementById('hgProfileRuleSaveBtn').click()
  assert.equal(calls[1][0], 'profileUpdate')
  assert.equal(calls[1][1].profile_id, 'work')
  assert.equal(calls[1][1].boundary_rule, 'no personal reminders during work hours')
  assert.ok(calls[1][1].boundary_rules.includes('short answers at work'))
  assert.ok(calls[1][1].boundary_rules.includes('no personal reminders during work hours'))
  assert.ok(document.getElementById('hgProfileRulesOut').textContent.includes('no personal reminders during work hours'))

  document.getElementById('hgProfileSelect').value = 'default'
  await document.getElementById('hgProfileSwitchBtn').click()
  assert.equal(calls[2][0], 'profileSwitch')
  assert.equal(calls[2][1].profile_id, 'default')
  assert.ok(document.getElementById('hgProfileActiveBadge').textContent.includes('default'))
  assert.ok(document.getElementById('hgProfileRulesOut').textContent.includes('keep personal notes local'))

  // Toggle guest sandbox ON — must immediately scrub household profiles and boundary rules
  await document.getElementById('hgGuestToggleBtn').click()
  assert.equal(calls[3][0], 'guestEnter')
  assert.equal(calls[3][1].profile_id, 'default')
  assert.ok(document.getElementById('hgGuestBadge').textContent.includes('active'))
  assert.ok(document.getElementById('hgGuestBadge').textContent.includes('guest-42'))
  assert.equal(document.getElementById('hgGuestToggleBtn').textContent, 'Exit guest sandbox')
  assert.ok(!document.getElementById('hgProfileRulesOut').textContent.includes('keep personal notes local'), 'boundary rules scrubbed on guest enter')
  assert.ok(!document.getElementById('hgProfilesOut').textContent.includes('Work'), 'household profiles scrubbed on guest enter')

  // Toggle guest sandbox OFF — must also clear ruleInput
  document.getElementById('hgProfileRuleInput').value = 'temp guest note'
  await document.getElementById('hgGuestToggleBtn').click()
  assert.equal(calls[4][0], 'guestExit')
  assert.equal(calls[4][1].session_id, 'guest-42')
  assert.equal(document.getElementById('hgProfileRuleInput').value, '', 'ruleInput cleared on guest exit')
  assert.ok(document.getElementById('hgGuestBadge').textContent.includes('off'))
  assert.equal(document.getElementById('hgGuestToggleBtn').textContent, 'Enter guest sandbox')
})

test('covers: live coversList, coverApply, coverRemix, coverExport and End of covers. marker', async () => {
  const calls = []
  const ctx = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      coversList: async () => {
        calls.push(['coversList'])
        return {
          covers: [
            {
              id: 'linen-dusk',
              name: 'Linen Dusk',
              author: 'Ada',
              license: 'CC-BY-4.0',
              attribution: 'Original by Ada',
              description: 'Warm paper palette.',
            },
            {
              id: 'pine-mist',
              name: 'Pine Mist',
              author: 'Lin',
              license: 'CC0-1.0',
              attribution: 'Public domain',
            },
          ],
        }
      },
      coverApply: async (payload) => {
        calls.push(['coverApply', payload])
        return {
          ok: true,
          cover: { id: payload.cover_id, name: 'Pine Mist', author: 'Lin', license: 'CC0-1.0', attribution: 'Public domain' },
        }
      },
      coverRemix: async (payload) => {
        calls.push(['coverRemix', payload])
        return {
          ok: true,
          cover: {
            id: 'pine-mist-night',
            name: payload.name,
            author: payload.author,
            license: 'CC-BY-4.0',
            attribution: 'Remixed from Pine Mist (Lin)',
          },
        }
      },
      coverExport: async (payload) => {
        calls.push(['coverExport', payload])
        return {
          ok: true,
          clean: true,
          reason: 'Declarative JSON verified with zero personal data.',
          license: 'CC-BY-4.0',
          attribution: 'Remixed from Pine Mist (Lin)',
        }
      },
    },
  }

  createCoversPanel(ctx).panel()

  await document.getElementById('hgCoversListBtn').click()
  assert.equal(calls[0][0], 'coversList')
  const coversOut = document.getElementById('hgCoversOut')
  assert.ok(coversOut.textContent.includes('Linen Dusk'))
  assert.ok(coversOut.textContent.includes('Author: Ada'))
  assert.ok(coversOut.textContent.includes('License: CC-BY-4.0'))
  assert.ok(coversOut.textContent.includes('Attribution: Original by Ada'))
  const markers = coversOut.textContent.match(/End of covers\./g) || []
  assert.equal(markers.length, 1, 'single End of covers. marker')
  assert.ok(coversOut.textContent.trimEnd().endsWith('End of covers.'), 'ends with End of covers.')

  document.getElementById('hgCoverSelect').value = 'pine-mist'
  await document.getElementById('hgCoverApplyBtn').click()
  assert.equal(calls[1][0], 'coverApply')
  assert.equal(calls[1][1].cover_id, 'pine-mist')
  assert.ok(document.getElementById('hgCoverActionOut').textContent.includes('Cover applied: Pine Mist'))

  document.getElementById('hgCoverRemixNameInput').value = 'Pine Night'
  document.getElementById('hgCoverRemixAuthorInput').value = 'Sam'
  await document.getElementById('hgCoverRemixBtn').click()
  assert.equal(calls[2][0], 'coverRemix')
  assert.equal(calls[2][1].source_cover_id, 'pine-mist')
  assert.equal(calls[2][1].name, 'Pine Night')
  assert.equal(calls[2][1].author, 'Sam')
  assert.ok(document.getElementById('hgCoverActionOut').textContent.includes('Remixed from Pine Mist (Lin)'))

  await document.getElementById('hgCoverExportBtn').click()
  assert.equal(calls[3][0], 'coverExport')
  assert.equal(calls[3][1].cover_id, 'pine-mist')
  assert.ok(document.getElementById('hgCoverActionOut').textContent.includes('Export-clean check: clean'))
})

test('covers XSS safety: adversarial HTML/script payloads render strictly via textContent with zero raw tags', async () => {
  const evilName = '<img src=x onerror=alert(1)><script>globalThis.__s6Xss=1</script>'
  const evilAuthor = '<svg onload=alert(2)>Mallory'
  const evilLicense = '<iframe src="javascript:alert(3)">CC-BY-4.0</iframe>'
  const evilAttribution = '<a href="javascript:alert(4)">Derived from Eve</a>'

  const ctx = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      coversList: async () => ({
        covers: [{
          id: 'evil-cover',
          name: evilName,
          author: evilAuthor,
          license: evilLicense,
          attribution: evilAttribution,
        }],
      }),
      coverApply: async () => ({
        ok: true,
        cover: {
          id: 'evil-cover',
          name: evilName,
          author: evilAuthor,
          license: evilLicense,
          attribution: evilAttribution,
        },
      }),
      coverRemix: async () => ({
        ok: true,
        cover: {
          id: 'evil-remix',
          name: evilName,
          author: evilAuthor,
          license: evilLicense,
          attribution: evilAttribution,
        },
      }),
      coverExport: async () => ({
        ok: false,
        clean: false,
        reason: '<script>globalThis.__s6Xss=2</script> blocked',
        attribution: evilAttribution,
      }),
    },
  }

  createCoversPanel(ctx).panel()
  await document.getElementById('hgCoversListBtn').click()
  await document.getElementById('hgCoverApplyBtn').click()
  await document.getElementById('hgCoverRemixBtn').click()
  await document.getElementById('hgCoverExportBtn').click()

  assert.equal(globalThis.__s6Xss, undefined, 'no script executed')

  const coversOut = document.getElementById('hgCoversOut')
  assert.ok(coversOut.textContent.includes(evilName), 'adversarial name kept as literal text')
  assert.ok(coversOut.textContent.includes(evilAuthor), 'adversarial author kept as literal text')
  assert.ok(coversOut.textContent.includes(evilLicense), 'adversarial license kept as literal text')
  assert.ok(coversOut.textContent.includes(evilAttribution), 'adversarial attribution kept as literal text')

  const forbiddenTags = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const tag of collectTags(coversOut)) {
    assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in coversOut: ' + tag)
  }
  for (const tag of collectTags(document.getElementById('hgCoverActionOut'))) {
    assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in coverActionOut: ' + tag)
  }
})

test('planning: live mealPlan, mealSwap, dailyPlan (.ics), projectPlan (DAG), momCatalogStatus and End of plan.', async () => {
  const calls = []
  let momAttached = false
  const ctx = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      mealPlan: async (payload) => {
        calls.push(['mealPlan', payload])
        return {
          meals: [
            { slot: 'breakfast-1', title: 'Oat Porridge', ingredients: ['oats', 'cinnamon'] },
            { slot: 'dinner-1', title: 'Bean & Rice Bowl', ingredients: ['beans', 'rice'] },
          ],
          grocery_list: ['lime'],
        }
      },
      mealSwap: async (payload) => {
        calls.push(['mealSwap', payload])
        return {
          meal: { slot: payload.slot, title: 'Lentil Soup', ingredients: ['lentils', 'carrots'] },
        }
      },
      dailyPlan: async (payload) => {
        calls.push(['dailyPlan', payload])
        return {
          energy: payload.energy,
          blocks: [
            { start: '09:00', end: '10:30', title: 'Draft outline', energy: 'steady' },
            { start: '14:00', end: '14:45', title: 'Tidy notes', energy: 'low' },
          ],
          ics: 'BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nSUMMARY:Draft outline\nEND:VEVENT\nEND:VCALENDAR',
        }
      },
      projectPlan: async (payload) => {
        calls.push(['projectPlan', payload])
        return {
          goal: payload.goal,
          milestones: [
            { id: 'M1', title: 'Collect parts', depends_on: [] },
            { id: 'M2', title: 'Assemble frame', depends_on: ['M1'] },
          ],
          next_actions: ['Measure shelf width'],
        }
      },
      momCatalogStatus: async (payload) => {
        calls.push(['momCatalogStatus', payload])
        if (!momAttached) {
          return { attached: false, status: 'unattached' }
        }
        return {
          attached: true,
          count: 1,
          resources: [{ title: 'Community Tool Library', summary: 'Local lending directory' }],
        }
      },
    },
  }

  const [section] = createPlanningPanel(ctx).panel()

  // Initial honest MOM Inc status before clicking
  assert.ok(
    document.getElementById('hgMomOut').textContent.includes('Blocked: MOM Inc resource catalog not attached.'),
    'honest initial MOM Inc blocked notice'
  )

  document.getElementById('hgMealPantryInput').value = 'oats, beans, rice'
  await document.getElementById('hgMealPlanBtn').click()
  assert.equal(calls[0][0], 'mealPlan')
  assert.deepEqual(calls[0][1].pantry, ['oats', 'beans', 'rice'])
  assert.ok(document.getElementById('hgMealOut').textContent.includes('Oat Porridge'))
  assert.ok(document.getElementById('hgMealOut').textContent.includes('Grocery list: lime'))

  document.getElementById('hgMealSwapSlotInput').value = 'dinner-1'
  await document.getElementById('hgMealSwapBtn').click()
  assert.equal(calls[1][0], 'mealSwap')
  assert.equal(calls[1][1].slot, 'dinner-1')
  assert.ok(document.getElementById('hgMealOut').textContent.includes('Lentil Soup'))

  document.getElementById('hgDailyEnergySelect').value = 'low'
  document.getElementById('hgDailyTasksInput').value = 'Draft outline, Tidy notes'
  await document.getElementById('hgDailyPlanBtn').click()
  assert.equal(calls[2][0], 'dailyPlan')
  assert.equal(calls[2][1].energy, 'low')
  assert.deepEqual(calls[2][1].tasks, ['Draft outline', 'Tidy notes'])
  const dailyOut = document.getElementById('hgDailyOut')
  assert.ok(dailyOut.textContent.includes('BEGIN:VCALENDAR'))
  assert.ok(dailyOut.textContent.includes('Draft outline'))

  document.getElementById('hgProjectGoalInput').value = 'Build bookshelf'
  await document.getElementById('hgProjectPlanBtn').click()
  assert.equal(calls[3][0], 'projectPlan')
  assert.equal(calls[3][1].goal, 'Build bookshelf')
  const projectOut = document.getElementById('hgProjectOut')
  assert.ok(projectOut.textContent.includes('M1 · Collect parts'))
  assert.ok(projectOut.textContent.includes('Depends on: M1'))
  assert.ok(projectOut.textContent.includes('Measure shelf width'))

  // MOM Inc unattached -> honest blocked text
  document.getElementById('hgMomQueryInput').value = 'tools'
  await document.getElementById('hgMomStatusBtn').click()
  assert.equal(calls[4][0], 'momCatalogStatus')
  assert.equal(calls[4][1].query, 'tools')
  assert.ok(
    document.getElementById('hgMomOut').textContent.includes('Blocked: MOM Inc resource catalog not attached.'),
    'honest unattached MOM Inc message'
  )

  // MOM Inc attached -> renders catalog items
  momAttached = true
  await document.getElementById('hgMomStatusBtn').click()
  assert.equal(calls[5][0], 'momCatalogStatus')
  assert.ok(document.getElementById('hgMomOut').textContent.includes('Community Tool Library'))

  // Finite end marker
  const fullPlanText = collectText(section)
  const markers = fullPlanText.match(/End of plan\./g) || []
  assert.equal(markers.length, 1, 'single End of plan. marker')
  assert.ok(fullPlanText.trimEnd().endsWith('End of plan.'), 'planning panel ends with End of plan.')
})

test('dynamic isLive() check transitions cleanly between offline and live', async () => {
  let live = false
  const calls = []
  const ctx = {
    coordinator: {
      isLive: () => live,
      coversList: async () => {
        calls.push('coversList')
        return { covers: [{ id: 'c1', name: 'Calm Paper', author: 'Jo', license: 'CC-BY-4.0', attribution: 'Jo' }] }
      },
    },
  }

  createCoversPanel(ctx).panel()
  await document.getElementById('hgCoversListBtn').click()
  assert.equal(calls.length, 0, 'dormant while isLive() is false')
  assert.ok(/offline/i.test(document.getElementById('notice').textContent))

  live = true
  await document.getElementById('hgCoversListBtn').click()
  assert.equal(calls.length, 1, 'live call fires once isLive() becomes true')
  assert.ok(document.getElementById('hgCoversOut').textContent.includes('Calm Paper'))

  live = false
  await document.getElementById('hgCoversListBtn').click()
  assert.equal(calls.length, 1, 'returns to dormancy when isLive() flips back to false')
})

test('guard: live coordinator with missing methods says offline and never throws', async () => {
  const ctx = {
    state: { activeSelection: null },
    coordinator: { isLive: () => true }, // no stage 6 methods defined
  }
  createProfilesPanel(ctx).panel()
  createCoversPanel(ctx).panel()
  createPlanningPanel(ctx).panel()

  const buttons = [
    'hgProfilesRefreshBtn', 'hgProfileRuleSaveBtn', 'hgProfileSwitchBtn', 'hgGuestToggleBtn',
    'hgCoversListBtn', 'hgCoverApplyBtn', 'hgCoverRemixBtn', 'hgCoverExportBtn',
    'hgMealPlanBtn', 'hgMealSwapBtn', 'hgDailyPlanBtn', 'hgProjectPlanBtn', 'hgMomStatusBtn',
  ]
  for (const id of buttons) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'missing method says offline for ' + id)
  }

  // Also test missing guestExit after guestEnter succeeds
  const partialCtx = {
    coordinator: {
      isLive: () => true,
      guestEnter: async () => ({ ok: true, guest_active: true, session_id: 'g-1' }),
    },
  }
  createProfilesPanel(partialCtx).panel()
  await document.getElementById('hgGuestToggleBtn').click()
  document.getElementById('notice').textContent = ''
  await document.getElementById('hgGuestToggleBtn').click()
  assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'missing guestExit says offline')
})

test('offline file:// graceful dormancy never throws and keeps honest markers', async () => {
  const ctx = {
    state: { activeSelection: null },
    coordinator: { isLive: () => false },
  }
  createProfilesPanel(ctx).panel()
  createCoversPanel(ctx).panel()
  createPlanningPanel(ctx).panel()

  const buttons = [
    'hgProfilesRefreshBtn', 'hgProfileRuleSaveBtn', 'hgProfileSwitchBtn', 'hgGuestToggleBtn',
    'hgCoversListBtn', 'hgCoverApplyBtn', 'hgCoverRemixBtn', 'hgCoverExportBtn',
    'hgMealPlanBtn', 'hgMealSwapBtn', 'hgDailyPlanBtn', 'hgProjectPlanBtn', 'hgMomStatusBtn',
  ]
  for (const id of buttons) {
    await document.getElementById(id).click() // must not throw
  }

  assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'status says offline')
  assert.ok(document.getElementById('hgProfilesOut').textContent.trimEnd().endsWith('End of profiles.'))
  assert.ok(document.getElementById('hgCoversOut').textContent.trimEnd().endsWith('End of covers.'))
  assert.ok(document.getElementById('hgMomOut').textContent.includes('Blocked: MOM Inc resource catalog not attached.'))
  assert.equal(document.getElementById('hgPlanEnd').textContent, 'End of plan.')
})

test('rejected coordinator calls are caught cleanly without throwing', async () => {
  const fail = async () => { throw new Error('coordinator busy') }
  const ctx = {
    coordinator: {
      isLive: () => true,
      profilesList: fail,
      profileUpdate: fail,
      profileSwitch: fail,
      guestEnter: fail,
      coversList: fail,
      coverApply: fail,
      coverRemix: fail,
      coverExport: fail,
      mealPlan: fail,
      mealSwap: fail,
      dailyPlan: fail,
      projectPlan: fail,
      momCatalogStatus: fail,
    },
  }
  createProfilesPanel(ctx).panel()
  createCoversPanel(ctx).panel()
  createPlanningPanel(ctx).panel()

  document.getElementById('hgProfileRuleInput').value = 'quiet evenings'
  for (const id of [
    'hgProfilesRefreshBtn', 'hgProfileRuleSaveBtn', 'hgProfileSwitchBtn', 'hgGuestToggleBtn',
    'hgCoversListBtn', 'hgCoverApplyBtn', 'hgCoverRemixBtn', 'hgCoverExportBtn',
    'hgMealPlanBtn', 'hgMealSwapBtn', 'hgDailyPlanBtn', 'hgProjectPlanBtn', 'hgMomStatusBtn',
  ]) {
    await document.getElementById(id).click()
  }
  assert.ok(document.getElementById('hgProfilesOut').textContent.includes('coordinator busy'))
  assert.ok(document.getElementById('hgCoversOut').textContent.includes('coordinator busy'))
  assert.ok(document.getElementById('hgMomOut').textContent.includes('coordinator busy'))
})

test('backend shape compatibility: nested boundaries, cover attribution object, prep_schedule and catalog_attached', async () => {
  const ctx = {
    coordinator: {
      isLive: () => true,
      profilesList: async () => ({
        active_profile: 'p_work',
        profiles: [
          { id: 'p_work', name: 'Work Desk', kind: 'adult', boundaries: { notes: ['short answers at work'], quiet_hours: '22:00-07:00' } },
        ],
      }),
      coversList: async () => ({
        covers: [
          {
            id: 'calm-slate',
            name: 'Calm Slate',
            attribution: { author: 'hexGenieOS', license: 'CC0-1.0', remixed_from: ['a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2c3d4e5f6a1b2'] },
          },
        ],
      }),
      mealPlan: async () => ({
        id: 'mp_123',
        prep_schedule: [{ day: 'mon', recipe_id: 'lentil-soup', prep_min: 35 }],
        shopping_list: { lentils_g: 180 },
      }),
      momCatalogStatus: async () => ({
        catalog_attached: false,
        status: 'BLOCKED: needs MOM Inc resource catalog (Sources E / E9)',
        items: [],
      }),
    },
  }
  createProfilesPanel(ctx).panel()
  createCoversPanel(ctx).panel()
  createPlanningPanel(ctx).panel()

  await document.getElementById('hgProfilesRefreshBtn').click()
  assert.ok(document.getElementById('hgProfileRulesOut').textContent.includes('short answers at work'))
  assert.ok(document.getElementById('hgProfileRulesOut').textContent.includes('quiet_hours: 22:00-07:00'))

  await document.getElementById('hgCoversListBtn').click()
  const coversText = document.getElementById('hgCoversOut').textContent
  assert.ok(coversText.includes('Author: hexGenieOS'))
  assert.ok(coversText.includes('License: CC0-1.0'))
  assert.ok(coversText.includes('a1b2c3d4e5f6'))
  assert.ok(!coversText.includes('[object Object]'), 'attribution object rendered cleanly')

  await document.getElementById('hgMealPlanBtn').click()
  assert.ok(document.getElementById('hgMealOut').textContent.includes('lentil-soup'))
  assert.ok(document.getElementById('hgMealOut').textContent.includes('Shopping list: lentils_g: 180'))

  await document.getElementById('hgMomStatusBtn').click()
  assert.ok(document.getElementById('hgMomOut').textContent.includes('Blocked: MOM Inc resource catalog not attached.'))
})

test('Charter M7 & static safety: zero innerHTML, zero network fetches, zero gamification copy', () => {
  const srcPath = resolve(import.meta.dirname, 'stage6-panels.mjs')
  const src = readFileSync(srcPath, 'utf8')

  // Static safety checks
  assert.ok(!/\.innerHTML\b/.test(src), 'no .innerHTML usage')
  assert.ok(!/\.outerHTML\b/.test(src), 'no .outerHTML usage')
  assert.ok(!/insertAdjacentHTML\b/.test(src), 'no insertAdjacentHTML usage')
  assert.ok(!/\beval\s*\(/.test(src), 'no eval()')
  assert.ok(!/\bnew\s+Function\b/.test(src), 'no new Function')
  assert.ok(!/\bfetch\s*\(/.test(src), 'no external fetch()')
  assert.ok(!/https?:\/\//i.test(src), 'no external http/https URLs')
  assert.ok(!/\bXMLHttpRequest\b|\bWebSocket\b/.test(src), 'no XHR or WebSocket')

  // Only imports from ./controls.mjs
  const imports = [...src.matchAll(/^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'], 'imports only from ./controls.mjs')

  // Charter M7: zero streaks/XP/countdowns/gamification in rendered panel text
  const ctx = { state: { activeSelection: null }, coordinator: { isLive: () => false } }
  const allRendered = [
    ...createProfilesPanel(ctx).panel(),
    ...createCoversPanel(ctx).panel(),
    ...createPlanningPanel(ctx).panel(),
  ].map(collectText).join(' ')

  assert.ok(
    !/\bxp\b|streak|countdown|leaderboard|trophy|achievement|daily bonus/i.test(allRendered),
    'zero M7 gamification copy in rendered panels'
  )
})
