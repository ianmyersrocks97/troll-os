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
    'hgMealHouseholdInput', 'hgMealBudgetInput', 'hgMealMaxPrepInput', 'hgMealDietInput',
    'hgMealPantryInput', 'hgMealSwapSlotInput', 'hgMealPlanBtn', 'hgMealSwapBtn', 'hgMealOut',
    'hgDailyEnergySelect', 'hgDailyTasksInput', 'hgDailyIcsInput', 'hgDailyPlanBtn', 'hgDailyOut',
    'hgProjectGoalInput', 'hgProjectPlanBtn',
    'hgProjectMilestoneInput', 'hgProjectAddMilestoneBtn',
    'hgProjectTaskTitleInput', 'hgProjectTaskDepsInput', 'hgProjectTaskDeliverableInput', 'hgProjectAddTaskBtn',
    'hgProjectZoomSelect', 'hgProjectZoomBtn', 'hgProjectZoomOut', 'hgProjectOut',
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
    'hgMealPlanBtn', 'hgMealSwapBtn', 'hgDailyPlanBtn',
    'hgProjectPlanBtn', 'hgProjectAddMilestoneBtn', 'hgProjectAddTaskBtn', 'hgProjectZoomBtn',
    'hgMomStatusBtn',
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
    'hgMealPlanBtn', 'hgMealSwapBtn', 'hgDailyPlanBtn',
    'hgProjectPlanBtn', 'hgProjectAddMilestoneBtn', 'hgProjectAddTaskBtn', 'hgProjectZoomBtn',
    'hgMomStatusBtn',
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
    'hgMealPlanBtn', 'hgMealSwapBtn', 'hgDailyPlanBtn',
    'hgProjectPlanBtn', 'hgProjectAddMilestoneBtn', 'hgProjectAddTaskBtn', 'hgProjectZoomBtn',
    'hgMomStatusBtn',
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

test('Rank 19 meal planner controls, payload shape, and cost/prep summary rendering', async () => {
  const calls = []
  const ctx = {
    coordinator: {
      isLive: () => true,
      mealPlan: async (payload) => {
        calls.push(payload)
        return {
          id: 'mp_r19',
          household_size: payload.household_size,
          budget_usd: payload.budget_usd,
          max_prep_min: payload.max_prep_min,
          total_cost_usd: 42.5,
          shopping_cost_usd: 31.25,
          prep_total_min: 175,
          prep_schedule: [
            { day: 'mon', recipe_id: 'lentil-soup', prep_min: 35 },
            { day: 'tue', recipe_id: 'chickpea-curry', prep_min: 30 },
          ],
          shopping_list: { lentils_g: 360, carrot: 2 },
        }
      },
    },
  }

  createPlanningPanel(ctx).panel()

  const hh = document.getElementById('hgMealHouseholdInput')
  const bud = document.getElementById('hgMealBudgetInput')
  const prep = document.getElementById('hgMealMaxPrepInput')
  const diet = document.getElementById('hgMealDietInput')

  assert.equal(hh.type, 'number')
  assert.equal(hh.min, 1)
  assert.equal(hh.max, 20)
  assert.equal(hh.value, '2')
  assert.equal(hh.getAttribute('aria-label'), 'Household size')

  assert.equal(bud.type, 'number')
  assert.equal(bud.min, 10)
  assert.equal(bud.max, 1000)
  assert.equal(bud.value, '120')
  assert.equal(bud.getAttribute('aria-label'), 'Weekly budget (USD)')

  assert.equal(prep.type, 'number')
  assert.equal(prep.min, 10)
  assert.equal(prep.max, 180)
  assert.equal(prep.value, '60')
  assert.equal(prep.getAttribute('aria-label'), 'Max prep minutes')

  assert.equal(diet.type, 'text')
  assert.equal(diet.placeholder, 'e.g. vegan, nuts, dairy')
  assert.equal(diet.getAttribute('aria-label'), 'Dietary exclusions')

  hh.value = '4'
  bud.value = '95.5'
  prep.value = '40'
  diet.value = 'Vegan, Nuts, dairy'
  document.getElementById('hgMealPantryInput').value = 'rice_g, onion'

  await document.getElementById('hgMealPlanBtn').click()
  assert.equal(calls.length, 1)
  assert.deepEqual(calls[0], {
    household_size: 4,
    budget_usd: 95.5,
    max_prep_min: 40,
    pantry: ['rice_g', 'onion'],
    dietary_exclusions: ['vegan', 'nuts', 'dairy'],
  })

  const mealOutText = document.getElementById('hgMealOut').textContent
  assert.ok(mealOutText.includes('Total: $42.50 · Shopping: $31.25 · Prep: 175 min'), 'displays cost & prep summary')
  assert.ok(mealOutText.includes('mon · lentil-soup'))
  assert.ok(mealOutText.includes('Shopping list: lentils_g: 360, carrot: 2'))
})

test('Rank 21 daily planner .ics import passes ics only when non-empty', async () => {
  const calls = []
  const ctx = {
    coordinator: {
      isLive: () => true,
      dailyPlan: async (payload) => {
        calls.push(payload)
        return {
          energy_level: payload.energy_level,
          blocks: [{ start: '2026-12-18T10:00:00', end: '2026-12-18T11:00:00', title: 'Standup', kind: 'event' }],
          ics: 'BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n',
        }
      },
    },
  }

  createPlanningPanel(ctx).panel()

  const icsInput = document.getElementById('hgDailyIcsInput')
  assert.equal(icsInput.tagName, 'TEXTAREA')
  assert.equal(icsInput.placeholder, 'Optional: paste VCALENDAR .ics events')
  assert.equal(icsInput.getAttribute('aria-label'), 'Import .ics calendar')

  // Whitespace-only -> omit ics key
  icsInput.value = '   \n  '
  document.getElementById('hgDailyTasksInput').value = 'Review PR'
  await document.getElementById('hgDailyPlanBtn').click()
  assert.equal(calls.length, 1)
  assert.equal(Object.prototype.hasOwnProperty.call(calls[0], 'ics'), false, 'omits ics when blank')

  // Non-empty VCALENDAR -> pass ics
  const sampleIcs = 'BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20261218T100000\nDTEND:20261218T110000\nSUMMARY:Standup\nEND:VEVENT\nEND:VCALENDAR'
  icsInput.value = sampleIcs
  await document.getElementById('hgDailyPlanBtn').click()
  assert.equal(calls.length, 2)
  assert.equal(calls[1].ics, sampleIcs)
  assert.ok(document.getElementById('hgDailyOut').textContent.includes('Standup'))
})

test('Rank 22 project milestone, task, and deliverable zoom UI flow + XSS safety', async () => {
  const calls = []
  const ctx = {
    coordinator: {
      isLive: () => true,
      projectPlan: async (payload) => {
        calls.push(['projectPlan', payload])
        return {
          project_id: 'prj_alpha',
          goal: payload.goal,
          milestones: [],
          tasks: [
            { id: 't_1', title: 'Define scope', depends_on: [] },
          ],
          next_actions: [{ id: 't_1', title: 'Define scope', status: 'todo' }],
        }
      },
      projectAddMilestone: async (projectId, body) => {
        calls.push(['projectAddMilestone', projectId, body])
        return { ok: true, milestone_id: 'ms_1', name: body.name }
      },
      projectAddTask: async (projectId, body) => {
        calls.push(['projectAddTask', projectId, body])
        return {
          ok: true,
          task_id: 't_2',
          title: body.title,
          milestone_id: body.milestone_id,
          depends_on: body.depends_on,
          deliverables: body.deliverables,
        }
      },
      projectZoomDeliverable: async (projectId, taskId) => {
        calls.push(['projectZoomDeliverable', projectId, taskId])
        return {
          task: { id: taskId, title: 'Ship <script>alert(1)</script> bundle' },
          status: 'doing',
          milestone: { id: 'ms_1', name: 'Beta Release' },
          deliverables: ['HexGenieOS.html', 'qa-notes.md'],
          ancestors: [{ id: 't_1', title: 'Define scope', status: 'todo' }],
          blocked_by: ['t_1'],
        }
      },
    },
  }

  createPlanningPanel(ctx).panel()

  // Plan project
  document.getElementById('hgProjectGoalInput').value = 'Ship Stage 6'
  await document.getElementById('hgProjectPlanBtn').click()
  assert.equal(calls[0][0], 'projectPlan')
  const zoomSelect = document.getElementById('hgProjectZoomSelect')
  assert.equal(zoomSelect.value, 't_1', 'zoom select populated with initial task')

  // Add milestone
  document.getElementById('hgProjectMilestoneInput').value = 'Beta Release'
  await document.getElementById('hgProjectAddMilestoneBtn').click()
  assert.deepEqual(calls[1], ['projectAddMilestone', 'prj_alpha', { name: 'Beta Release' }])
  assert.equal(document.getElementById('hgProjectMilestoneInput').value, '')
  assert.ok(document.getElementById('hgProjectOut').textContent.includes('ms_1 · Beta Release'))

  // Add task linked to latest milestone with deps & deliverables
  document.getElementById('hgProjectTaskTitleInput').value = 'Ship bundle'
  document.getElementById('hgProjectTaskDepsInput').value = 't_1'
  document.getElementById('hgProjectTaskDeliverableInput').value = 'HexGenieOS.html, qa-notes.md'
  await document.getElementById('hgProjectAddTaskBtn').click()
  assert.deepEqual(calls[2], [
    'projectAddTask',
    'prj_alpha',
    {
      title: 'Ship bundle',
      milestone_id: 'ms_1',
      depends_on: ['t_1'],
      deliverables: ['HexGenieOS.html', 'qa-notes.md'],
    },
  ])
  assert.equal(zoomSelect.value, 't_2', 'zoom select updates and selects added task')

  // Zoom deliverable
  await document.getElementById('hgProjectZoomBtn').click()
  assert.deepEqual(calls[3], ['projectZoomDeliverable', 'prj_alpha', 't_2'])
  const zoomOut = document.getElementById('hgProjectZoomOut')
  const zoomText = zoomOut.textContent
  assert.ok(zoomText.includes('Ship <script>alert(1)</script> bundle'), 'task title rendered as literal text')
  assert.ok(zoomText.includes('Status: doing'), 'status rendered')
  assert.ok(zoomText.includes('Milestone: Beta Release'), 'milestone name rendered')
  assert.ok(zoomText.includes('Deliverables: HexGenieOS.html, qa-notes.md'), 'deliverables rendered')
  assert.ok(zoomText.includes('Ancestors: t_1 Define scope (todo)'), 'ancestor chain rendered')
  assert.ok(zoomText.includes('Blocked by: t_1'), 'blocked_by rendered')
  for (const tag of collectTags(zoomOut)) {
    assert.notEqual(tag, 'SCRIPT', 'no script tag injected in zoom output')
  }
})

test('Rank 22 guest-mode enter and exit scrub tracked project state and planning DOM', async () => {
  const calls = []
  const ctx = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      guestEnter: async () => ({ ok: true, guest_active: true, session_id: 'guest-99' }),
      guestExit: async () => ({ ok: true, guest_active: false }),
      projectPlan: async () => ({
        project_id: 'prj_secret',
        goal: 'Household budget',
        tasks: [{ id: 't_sec1', title: 'Private audit', depends_on: [] }],
        milestones: [{ id: 'ms_sec1', name: 'Q4 Close' }],
        next_actions: [{ id: 't_sec1', title: 'Private audit' }],
      }),
      projectAddMilestone: async (pid, body) => {
        calls.push(['projectAddMilestone', pid, body])
        return { ok: true, milestone_id: 'ms_2', name: body.name }
      },
      projectAddTask: async (pid, body) => {
        calls.push(['projectAddTask', pid, body])
        return { ok: true, task_id: 't_2', title: body.title }
      },
      projectZoomDeliverable: async (pid, tid) => {
        calls.push(['projectZoomDeliverable', pid, tid])
        return {
          task: { id: tid, title: 'Private audit' },
          status: 'todo',
          milestone: { id: 'ms_sec1', name: 'Q4 Close' },
          deliverables: ['ledger.csv'],
          ancestors: [],
          blocked_by: [],
        }
      },
    },
  }

  createProfilesPanel(ctx).panel()
  createPlanningPanel(ctx).panel()

  document.getElementById('hgProjectGoalInput').value = 'Household budget'
  await document.getElementById('hgProjectPlanBtn').click()
  await document.getElementById('hgProjectZoomBtn').click()
  assert.equal(calls.length, 1)
  assert.ok(document.getElementById('hgProjectOut').textContent.includes('Private audit'))
  assert.ok(document.getElementById('hgProjectZoomOut').textContent.includes('ledger.csv'))

  // Enter guest sandbox -> scrubs all tracked project IDs/tasks/milestones and DOM
  await document.getElementById('hgGuestToggleBtn').click()
  assert.ok(!document.getElementById('hgProjectOut').textContent.includes('Private audit'), 'projectOut scrubbed on guest enter')
  assert.equal(document.getElementById('hgProjectZoomOut').textContent, '', 'projectZoomOut scrubbed on guest enter')
  assert.equal(document.getElementById('hgProjectZoomSelect').value, '', 'zoom select cleared on guest enter')
  assert.equal(document.getElementById('hgProjectGoalInput').value, '', 'goal input cleared on guest enter')

  // Subsequent add/zoom attempts must NOT fire against old household lastProjectId
  document.getElementById('hgProjectMilestoneInput').value = 'Guest attempt'
  document.getElementById('hgProjectTaskTitleInput').value = 'Guest task'
  await document.getElementById('hgProjectAddMilestoneBtn').click()
  await document.getElementById('hgProjectAddTaskBtn').click()
  await document.getElementById('hgProjectZoomBtn').click()
  assert.equal(calls.length, 1, 'no milestone/task/zoom calls sent with scrubbed project id')

  // Exit guest sandbox -> remains cleanly scrubbed
  await document.getElementById('hgGuestToggleBtn').click()
  assert.equal(document.getElementById('hgProjectZoomSelect').value, '', 'zoom select remains cleared on guest exit')
  assert.equal(document.getElementById('hgProjectMilestoneInput').value, '', 'milestone input cleared on guest exit')
  assert.equal(document.getElementById('hgProjectTaskTitleInput').value, '', 'task title input cleared on guest exit')
})

test('Rank 22 older coordinator mock without projectAddMilestone/projectAddTask/projectZoomDeliverable guards gracefully', async () => {
  const ctx = {
    coordinator: {
      isLive: () => true,
      projectPlan: async () => ({
        project_id: 'prj_legacy',
        goal: 'Legacy plan',
        tasks: [{ id: 't_1', title: 'Step 1', depends_on: [] }],
        next_actions: [],
      }),
    },
  }

  createPlanningPanel(ctx).panel()
  await document.getElementById('hgProjectPlanBtn').click()

  for (const id of ['hgProjectAddMilestoneBtn', 'hgProjectAddTaskBtn', 'hgProjectZoomBtn']) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'graceful offline guard for ' + id)
  }
})

test('Rank 22 rejected projectAddMilestone/projectAddTask/projectZoomDeliverable calls render errors cleanly', async () => {
  const ctx = {
    coordinator: {
      isLive: () => true,
      projectPlan: async () => ({
        project_id: 'prj_err',
        goal: 'Error check',
        tasks: [{ id: 't_1', title: 'Init', depends_on: [] }],
        next_actions: [],
      }),
      projectAddMilestone: async () => { throw new Error('milestone rejected') },
      projectAddTask: async () => { throw new Error('cycle detected') },
      projectZoomDeliverable: async () => { throw new Error('zoom failed') },
    },
  }

  createPlanningPanel(ctx).panel()
  await document.getElementById('hgProjectPlanBtn').click()

  document.getElementById('hgProjectMilestoneInput').value = 'M-err'
  await document.getElementById('hgProjectAddMilestoneBtn').click()
  assert.ok(document.getElementById('hgProjectOut').textContent.includes('milestone rejected'))

  document.getElementById('hgProjectTaskTitleInput').value = 'T-err'
  await document.getElementById('hgProjectAddTaskBtn').click()
  assert.ok(document.getElementById('hgProjectOut').textContent.includes('cycle detected'))

  await document.getElementById('hgProjectZoomBtn').click()
  assert.ok(document.getElementById('hgProjectZoomOut').textContent.includes('zoom failed'))
})
