// Focus 10 — Interactive 12-Act Onboarding (T06, T55), Needs-You Digest & Quiet Hours (B4, DEC-31),
// Sensor Privacy Contract (B15), and Public Projection & Verifier Calibration (T54, DEC-15) UI unit tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus10-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  createOnboardingPanel,
  createNeedsYouSensorsPanel,
  createProjectionPanel,
} from './focus10-panels.mjs'

// ---- Minimal DOM stub (matching focus9-ui.test.mjs with innerHTML/outerHTML/insertAdjacentHTML XSS traps) ----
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
    hidden: false,
    disabled: false,
    checked: false,
    options: [],
    isConnected: true,
    parentElement: null,
    dataset: {},
    attributes: {},
    cloneNode() { return makeElement(tag) },
    insertAdjacentHTML() {
      throw new Error('XSS violation: insertAdjacentHTML is forbidden')
    },
    querySelector(sel) {
      const all = this.querySelectorAll(sel)
      return all.length ? all[0] : null
    },
    querySelectorAll(sel) {
      const out = []
      const tagMatch = /^[a-z0-9]+$/i.test(sel) ? sel.toUpperCase() : null
      const attrMatch = /^\[([a-z0-9_-]+)=["']?([^"'\]]+)["']?\]$/i.exec(sel)
      const walk = (n) => {
        for (const ch of (n._children || [])) {
          if (tagMatch && ch.tagName === tagMatch) out.push(ch)
          else if (attrMatch && ch.getAttribute(attrMatch[1]) === attrMatch[2]) out.push(ch)
          walk(ch)
        }
      }
      walk(this)
      return out
    },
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

function findButtons(node, acc = []) {
  if (!node || typeof node !== 'object') return acc
  if (node.tagName === 'BUTTON') acc.push(node)
  for (const ch of (node._children || [])) findButtons(ch, acc)
  return acc
}

test('all required Focus 10 section and control element IDs exist', () => {
  const api = { coordinator: { isLive: () => false } }
  const oNodes = createOnboardingPanel(api).panel()
  const sNodes = createNeedsYouSensorsPanel(api).panel()
  const pNodes = createProjectionPanel(api).panel()

  assert.equal(oNodes.length, 1)
  assert.equal(oNodes[0].id, 'f10-onboarding')
  assert.equal(sNodes.length, 1)
  assert.equal(sNodes[0].id, 'f10-sensors')
  assert.equal(pNodes.length, 1)
  assert.equal(pNodes[0].id, 'f10-projection')

  const ids = [
    'f10-onboarding',
    'hgOnboardRefreshBtn', 'hgOnboardProgress',
    'hgOnboardPackSelect', 'hgOnboardEditionSelect',
    'hgOnboardActList', 'hgOnboardCompleteBtn', 'hgOnboardStatus',
    'f10-sensors',
    'hgDigestRefreshBtn', 'hgDigestList',
    'hgQuietStartInput', 'hgQuietEndInput', 'hgQuietSaveBtn', 'hgQuietStatus',
    'hgSensorIndicator', 'hgSensorList', 'hgSensorKillBtn', 'hgSensorAuditOut',
    'f10-projection',
    'hgProjRefreshBtn', 'hgProjSummary', 'hgProjValidation', 'hgCalibSummary',
  ]
  for (const id of ids) {
    assert.ok(Object.prototype.hasOwnProperty.call(elements, id), 'has element ' + id)
  }

  // Pack and edition select options match spec exactly
  const packOpts = document.getElementById('hgOnboardPackSelect')._children.map((o) => o.value)
  assert.deepEqual(packOpts, ['plain', 'greek', 'starship'])
  const editionOpts = document.getElementById('hgOnboardEditionSelect')._children.map((o) => o.value)
  assert.deepEqual(editionOpts, ['edition.butler', 'edition.genie', 'edition.pantheon'])

  // Sensor list defaults to all 4 canonical sensors off
  const sensorBtns = findButtons(document.getElementById('hgSensorList'))
    .filter((b) => b.getAttribute('data-action') === 'toggle-sensor')
  assert.deepEqual(
    sensorBtns.map((b) => b.getAttribute('data-sensor')),
    ['camera', 'microphone', 'hand_pose', 'room_sensor']
  )
  assert.ok(collectText(document.getElementById('hgSensorIndicator')).includes('Sensors off'))
})

test('Onboarding panel (T06 / T55): refresh, complete act, pack switch, and edition switch preserve progress', async () => {
  const calls = []
  let state = {
    pack: 'plain',
    edition: 'edition.butler',
    completed: new Set(),
  }
  const baseActs = [
    { index: 1, act_id: 'intro', slot_ids: [], plain_title: 'Introduction', greek_title: 'Olympus Prelude' },
    { index: 2, act_id: 'slot:position:S01', slot_ids: ['slot:position:S01'], plain_title: 'Coordinator Seat', greek_title: 'High Seat' },
    { index: 3, act_id: 'slot:place:P11', slot_ids: ['slot:place:P11'], plain_title: 'Permissions Gate', greek_title: 'Gatehouse' },
  ]
  function buildStatus(extra = {}) {
    const acts = baseActs.map((a) => ({
      index: a.index,
      act_id: a.act_id,
      slot_ids: a.slot_ids,
      plain_title: a.plain_title,
      display_title: state.pack === 'greek' ? a.greek_title : a.plain_title,
      completed: state.completed.has(a.act_id),
    }))
    const nextAct = acts.find((a) => !a.completed)
    return {
      ok: true,
      pack: state.pack,
      edition: state.edition,
      completed_count: state.completed.size,
      total_acts: 12,
      completed_act_ids: [...state.completed],
      next_act_id: nextAct ? nextAct.act_id : null,
      acts,
      ...extra,
    }
  }

  const api = {
    coordinator: {
      isLive: () => true,
      v4OnboardingStatus: async () => {
        calls.push(['v4OnboardingStatus'])
        return buildStatus()
      },
      v4OnboardingComplete: async (payload) => {
        calls.push(['v4OnboardingComplete', payload])
        state.completed.add(payload.act_id)
        return buildStatus({ completed_act: payload.act_id })
      },
      v4OnboardingPack: async (payload) => {
        calls.push(['v4OnboardingPack', payload])
        state.pack = payload.pack
        return buildStatus()
      },
      v4OnboardingEdition: async (payload) => {
        calls.push(['v4OnboardingEdition', payload])
        state.edition = payload.edition
        return buildStatus({ records_deleted: 0 })
      },
    },
  }

  createOnboardingPanel(api).panel()

  // 1. Refresh
  await document.getElementById('hgOnboardRefreshBtn').click()
  assert.equal(calls[0][0], 'v4OnboardingStatus')
  const prog0 = collectText(document.getElementById('hgOnboardProgress'))
  assert.ok(prog0.includes('Completed 0 of 12 acts.'))
  assert.ok(prog0.trimEnd().endsWith('End of onboarding acts.'))

  const actListEl = document.getElementById('hgOnboardActList')
  const actCards = actListEl.querySelectorAll('[data-act-id="slot:position:S01"]')
  assert.equal(actCards.length, 1, 'renders data-act-id attribute')
  const actListTxt0 = collectText(actListEl)
  assert.ok(actListTxt0.includes('Introduction'))
  assert.ok(actListTxt0.includes('slot:position:S01'))
  assert.ok(actListTxt0.includes('pending'))

  // 2. Complete next act (intro)
  await document.getElementById('hgOnboardCompleteBtn').click()
  assert.deepEqual(calls[1], ['v4OnboardingComplete', { act_id: 'intro' }])
  assert.ok(collectText(document.getElementById('hgOnboardProgress')).includes('Completed 1 of 12 acts.'))
  const introCard = actListEl.querySelector('[data-act-id="intro"]')
  assert.equal(introCard.getAttribute('data-completed'), 'true')
  assert.ok(collectText(introCard).includes('done'))

  // 3. Switch pack to greek (cosmetic only; progress preserved)
  const packSel = document.getElementById('hgOnboardPackSelect')
  packSel.value = 'greek'
  await packSel.onchange()
  assert.deepEqual(calls[2], ['v4OnboardingPack', { pack: 'greek' }])
  assert.ok(collectText(document.getElementById('hgOnboardProgress')).includes('Completed 1 of 12 acts.'))
  assert.ok(collectText(document.getElementById('hgOnboardProgress')).includes('Pack: greek'))
  assert.ok(collectText(actListEl).includes('Olympus Prelude'))

  // 4. Switch edition to edition.pantheon (zero records deleted; progress preserved)
  const edSel = document.getElementById('hgOnboardEditionSelect')
  edSel.value = 'edition.pantheon'
  await edSel.onchange()
  assert.deepEqual(calls[3], ['v4OnboardingEdition', { edition: 'edition.pantheon' }])
  assert.ok(collectText(document.getElementById('hgOnboardProgress')).includes('Completed 1 of 12 acts.'))
  assert.ok(collectText(document.getElementById('hgOnboardProgress')).includes('Edition: edition.pantheon'))
  assert.ok(collectText(document.getElementById('hgOnboardStatus')).includes('records deleted: 0'))
})

test('Needs-You digest (<=3 cap, resolve) & DEC-31 quiet hours validation/persistence', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      v4NeedsYouDigest: async () => {
        calls.push(['v4NeedsYouDigest'])
        return {
          ok: true,
          items: [
            { item_id: 'ny-1', mission_id: 'm1', question: 'Approve budget?', default_action: 'defer', urgent: true },
            { item_id: 'ny-2', mission_id: 'm2', question: 'Confirm schedule?', default_action: 'skip', urgent: false },
            { item_id: 'ny-3', mission_id: 'm3', question: 'Review draft?', default_action: 'pause', urgent: false },
            { item_id: 'ny-4-overflow', mission_id: 'm4', question: 'Must not render', default_action: 'defer', urgent: false },
          ],
          total_pending: 5,
          deferred_count: 2,
          quiet_active: true,
          end_marker: 'End of return digest.',
        }
      },
      v4NeedsYouResolve: async (payload) => {
        calls.push(['v4NeedsYouResolve', payload])
        return { ok: true, item_id: payload.item_id, state: 'resolved', decision: payload.decision }
      },
      v4QuietHoursSet: async (payload) => {
        calls.push(['v4QuietHoursSet', payload])
        return { ok: true, start_hour: payload.start_hour, end_hour: payload.end_hour }
      },
    },
  }

  createNeedsYouSensorsPanel(api).panel()

  // 1. Refresh digest: strictly capped at 3 items even if 4 returned
  await document.getElementById('hgDigestRefreshBtn').click()
  assert.equal(calls[0][0], 'v4NeedsYouDigest')
  const digestEl = document.getElementById('hgDigestList')
  const resolveBtns = findButtons(digestEl).filter((b) => b.getAttribute('data-action') === 'resolve')
  assert.equal(resolveBtns.length, 3, 'strictly caps rendered items at 3 (B4)')
  const digestTxt = collectText(digestEl)
  assert.ok(digestTxt.includes('ny-1'))
  assert.ok(digestTxt.includes('ny-2'))
  assert.ok(digestTxt.includes('ny-3'))
  assert.ok(!digestTxt.includes('ny-4-overflow'), '4th item is not rendered')
  assert.ok(digestTxt.includes('Deferred items: 2'))
  assert.ok(digestTxt.includes('Quiet window: active'))
  assert.ok(digestTxt.trimEnd().endsWith('End of return digest.'))

  // 2. Resolve item ny-1
  const btn1 = resolveBtns.find((b) => b.getAttribute('data-item-id') === 'ny-1')
  assert.ok(btn1)
  await btn1.click()
  assert.deepEqual(calls[1], ['v4NeedsYouResolve', { item_id: 'ny-1', decision: 'ack' }])
  assert.ok(!collectText(digestEl).includes('ny-1'), 'resolved item removed from pending list')

  // 3. Quiet hours rejects invalid values without calling coordinator
  document.getElementById('hgQuietStartInput').value = '25'
  document.getElementById('hgQuietEndInput').value = '6'
  await document.getElementById('hgQuietSaveBtn').click()
  assert.equal(calls.length, 2, 'invalid hour >23 refused without calling coordinator')
  assert.ok(collectText(document.getElementById('hgQuietStatus')).includes('0 and 23'))

  document.getElementById('hgQuietStartInput').value = '-1'
  await document.getElementById('hgQuietSaveBtn').click()
  assert.equal(calls.length, 2, 'negative hour refused without calling coordinator')

  // 4. Valid quiet hours saved
  document.getElementById('hgQuietStartInput').value = '21'
  document.getElementById('hgQuietEndInput').value = '6'
  await document.getElementById('hgQuietSaveBtn').click()
  assert.deepEqual(calls[2], ['v4QuietHoursSet', { start_hour: 21, end_hour: 6 }])
  const qStatus = collectText(document.getElementById('hgQuietStatus'))
  assert.ok(qStatus.includes('21:00'))
  assert.ok(qStatus.includes('06:00'))
})

test('Sensor privacy contract (B15): toggle on -> Sensor active -> kill switch -> Sensors off & audit pass: true', async () => {
  const calls = []
  const sensors = {
    camera: { enabled: false, ram_only: true, retention_window_s: 0, hosted_egress_allowed: false, keep_non_locked_speaker: false },
    microphone: { enabled: false, ram_only: true, retention_window_s: 0, hosted_egress_allowed: false, keep_non_locked_speaker: false },
    hand_pose: { enabled: false, ram_only: true, retention_window_s: 0, hosted_egress_allowed: false, keep_non_locked_speaker: false },
    room_sensor: { enabled: false, ram_only: true, retention_window_s: 0, hosted_egress_allowed: false, keep_non_locked_speaker: false },
  }
  function makeSnapshot() {
    const anyOn = Object.values(sensors).some((s) => s.enabled)
    return {
      ok: true,
      sensors: structuredClone(sensors),
      indicator_visible: anyOn,
      active_processes: [],
      audit: {
        pass: true,
        any_enabled: anyOn,
        indicator_visible: anyOn,
        indicator_consistent: true,
        active_process_count: 0,
        disk_writes: 0,
        outbound_sockets: 0,
        hosted_egress_blocked: true,
        non_locked_speaker_dropped: true,
      },
    }
  }

  const api = {
    coordinator: {
      isLive: () => true,
      v4SensorToggle: async (payload) => {
        calls.push(['v4SensorToggle', payload])
        sensors[payload.kind].enabled = !!payload.enabled
        sensors[payload.kind].retention_window_s = payload.retention_window_s
        return makeSnapshot()
      },
      v4SensorsStatus: async () => {
        calls.push(['v4SensorsStatus'])
        return makeSnapshot()
      },
      v4SensorKill: async (payload) => {
        calls.push(['v4SensorKill', payload])
        for (const k of Object.keys(sensors)) sensors[k].enabled = false
        return { ...makeSnapshot(), killed: true }
      },
    },
  }

  createNeedsYouSensorsPanel(api).panel()

  const indicator = document.getElementById('hgSensorIndicator')
  assert.ok(collectText(indicator).includes('Sensors off'))

  // Toggle microphone on
  const micBtn = findButtons(document.getElementById('hgSensorList'))
    .find((b) => b.getAttribute('data-action') === 'toggle-sensor' && b.getAttribute('data-sensor') === 'microphone')
  assert.ok(micBtn)
  await micBtn.click()

  assert.deepEqual(calls[0], ['v4SensorToggle', { kind: 'microphone', enabled: true, retention_window_s: 0 }])
  assert.deepEqual(calls[1], ['v4SensorsStatus'])
  assert.ok(collectText(indicator).includes('Sensor active'))
  assert.ok(collectText(indicator).includes('microphone'))

  // Kill all sensors
  await document.getElementById('hgSensorKillBtn').click()
  assert.deepEqual(calls[2], ['v4SensorKill', { reason: 'user_kill_switch' }])
  assert.ok(collectText(indicator).includes('Sensors off'))

  const auditTxt = collectText(document.getElementById('hgSensorAuditOut'))
  assert.ok(auditTxt.includes('pass: true'))
  assert.ok(auditTxt.includes('indicator_consistent: true'))
  assert.ok(auditTxt.includes('disk_writes: 0'))
  assert.ok(auditTxt.includes('outbound_sockets: 0'))
})

test('Projection & Calibration panel (T54 / DEC-15): valid summary, empty calibration, populated verifiers & validation errors', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      v4Projection: async () => {
        calls.push('v4Projection')
        return {
          ok: true,
          projection: {
            schema: 'hive-public-projection-v1',
            registry: {
              positions: Array.from({ length: 21 }, (_, i) => ({ id: 'slot:position:S' + (i + 1) })),
              places: Array.from({ length: 14 }, (_, i) => ({ id: 'slot:place:P' + (i + 1) })),
              domains: Array.from({ length: 9 }, (_, i) => ({ id: 'slot:domain:D' + (i + 1) })),
              capabilities: Array.from({ length: 26 }, (_, i) => ({ id: 'hive:cap:C' + (i + 1) })),
              system_areas: Array.from({ length: 11 }, (_, i) => ({ id: 'hive:sys:SYS' + (i + 1) })),
              recipe_templates: Array.from({ length: 10 }, (_, i) => ({ id: 'hive:rcp:RCP' + (i + 1) })),
            },
          },
          validation: { ok: true, errors: [] },
        }
      },
      v4Calibration: async () => {
        calls.push('v4Calibration')
        return { ok: true, verifiers: [] }
      },
    },
  }

  createProjectionPanel(api).panel()
  await document.getElementById('hgProjRefreshBtn').click()
  assert.deepEqual(calls, ['v4Projection', 'v4Calibration'])

  const sumTxt = collectText(document.getElementById('hgProjSummary'))
  assert.ok(sumTxt.includes('hive-public-projection-v1'))
  assert.ok(sumTxt.includes('Positions: 21'))
  assert.ok(sumTxt.includes('Places: 14'))
  assert.ok(sumTxt.includes('Domains: 9'))
  assert.ok(sumTxt.includes('Capabilities: 26'))
  assert.ok(sumTxt.includes('System areas: 11'))
  assert.ok(sumTxt.includes('Recipe templates: 10'))
  assert.ok(sumTxt.trimEnd().endsWith('End of projection.'))

  const valTxt = collectText(document.getElementById('hgProjValidation'))
  assert.ok(valTxt.includes('Valid'))

  const emptyCalibTxt = collectText(document.getElementById('hgCalibSummary'))
  assert.ok(emptyCalibTxt.includes('none registered'))

  // Populated verifiers + invalid projection case
  const api2 = {
    coordinator: {
      isLive: () => true,
      v4Projection: async () => ({
        ok: true,
        projection: { schema: 'hive-public-projection-v1', registry: {} },
        validation: { ok: false, errors: ['private_path_leaked'] },
      }),
      v4Calibration: async () => ({
        ok: true,
        verifiers: [
          {
            verifier_id: 'ver-exact-1',
            n_accepts: 60,
            upper_error_bound: 0.0487,
            stage_5pct_passed: true,
            stage_1pct_passed: false,
          },
        ],
      }),
    },
  }
  createProjectionPanel(api2).panel()
  await document.getElementById('hgProjRefreshBtn').click()

  assert.ok(collectText(document.getElementById('hgProjValidation')).includes('private_path_leaked'))
  const calibTxt = collectText(document.getElementById('hgCalibSummary'))
  assert.ok(calibTxt.includes('ver-exact-1'))
  assert.ok(calibTxt.includes('n_accepts: 60'))
  assert.ok(calibTxt.includes('0.0487'))
  assert.ok(calibTxt.includes('Stage 5%: passed'))
  assert.ok(calibTxt.includes('Stage 1%: not met'))
})

test('offline file:// dormancy, missing optional methods, and rejected calls never throw', async () => {
  // 1. Offline mode (isLive() === false)
  const offlineApi = { coordinator: { isLive: () => false } }
  createOnboardingPanel(offlineApi).panel()
  createNeedsYouSensorsPanel(offlineApi).panel()
  createProjectionPanel(offlineApi).panel()

  assert.ok(/offline/i.test(collectText(document.getElementById('hgOnboardStatus'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgDigestList'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgProjSummary'))))

  const allBtns = [
    'hgOnboardRefreshBtn', 'hgOnboardCompleteBtn',
    'hgDigestRefreshBtn', 'hgQuietSaveBtn', 'hgSensorKillBtn',
    'hgProjRefreshBtn',
  ]
  for (const id of allBtns) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'offline notice for ' + id)
  }
  for (const selId of ['hgOnboardPackSelect', 'hgOnboardEditionSelect']) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(selId).onchange()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'offline notice for ' + selId)
  }
  // Sensor toggle button offline
  document.getElementById('notice').textContent = ''
  await findButtons(document.getElementById('hgSensorList'))[0].click()
  assert.ok(/offline/i.test(document.getElementById('notice').textContent))

  // 2. Live coordinator with missing Focus 10 methods
  const partialApi = { coordinator: { isLive: () => true } }
  createOnboardingPanel(partialApi).panel()
  createNeedsYouSensorsPanel(partialApi).panel()
  createProjectionPanel(partialApi).panel()
  for (const id of allBtns) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'missing-method offline notice for ' + id)
  }
  for (const selId of ['hgOnboardPackSelect', 'hgOnboardEditionSelect']) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(selId).onchange()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'missing-method offline notice for ' + selId)
  }

  // 3. Rejected coordinator promises are caught cleanly
  const fail = async () => { throw new Error('coordinator busy') }
  const failingApi = {
    coordinator: {
      isLive: () => true,
      v4OnboardingStatus: fail,
      v4OnboardingPack: fail,
      v4OnboardingEdition: fail,
      v4OnboardingComplete: fail,
      v4NeedsYouDigest: fail,
      v4NeedsYouResolve: fail,
      v4QuietHoursSet: fail,
      v4SensorsStatus: fail,
      v4SensorToggle: fail,
      v4SensorKill: fail,
      v4Projection: fail,
      v4Calibration: fail,
    },
  }
  createOnboardingPanel(failingApi).panel()
  createNeedsYouSensorsPanel(failingApi).panel()
  createProjectionPanel(failingApi).panel()
  for (const id of allBtns) {
    await document.getElementById(id).click()
  }
  await document.getElementById('hgOnboardPackSelect').onchange()
  await document.getElementById('hgOnboardEditionSelect').onchange()
  await findButtons(document.getElementById('hgSensorList'))[0].click()

  assert.ok(collectText(document.getElementById('hgOnboardStatus')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgDigestList')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgQuietStatus')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgSensorAuditOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgProjSummary')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgCalibSummary')).includes('coordinator busy'))
})

test('XSS safety: adversarial HTML/script strings render strictly as literal textContent', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f10Xss=1</script>'
  const api = {
    coordinator: {
      isLive: () => true,
      v4OnboardingStatus: async () => ({
        pack: 'plain',
        edition: 'edition.butler',
        completed_count: 0,
        total_acts: 12,
        next_act_id: evil,
        acts: [{ index: 1, act_id: evil, slot_ids: [evil], plain_title: evil, summary: evil, completed: false }],
      }),
      v4NeedsYouDigest: async () => ({
        items: [{ item_id: evil, mission_id: evil, question: evil, default_action: 'defer', urgent: false }],
        deferred_count: 0,
        quiet_active: false,
        end_marker: 'End of return digest.',
      }),
      v4Projection: async () => ({
        projection: { schema: evil, registry: {} },
        validation: { ok: false, errors: [evil] },
      }),
      v4Calibration: async () => ({
        verifiers: [{ verifier_id: evil, n_accepts: 1, upper_error_bound: 0.95, stage_5pct_passed: false, stage_1pct_passed: false }],
      }),
    },
  }

  createOnboardingPanel(api).panel()
  createNeedsYouSensorsPanel(api).panel()
  createProjectionPanel(api).panel()

  await document.getElementById('hgOnboardRefreshBtn').click()
  await document.getElementById('hgDigestRefreshBtn').click()
  await document.getElementById('hgProjRefreshBtn').click()

  assert.equal(globalThis.__f10Xss, undefined, 'no script executed')
  assert.ok(collectText(document.getElementById('hgOnboardActList')).includes(evil))
  assert.ok(collectText(document.getElementById('hgDigestList')).includes(evil))
  assert.ok(collectText(document.getElementById('hgProjSummary')).includes(evil))
  assert.ok(collectText(document.getElementById('hgProjValidation')).includes(evil))
  assert.ok(collectText(document.getElementById('hgCalibSummary')).includes(evil))

  const forbiddenTags = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const id of ['hgOnboardActList', 'hgDigestList', 'hgProjSummary', 'hgProjValidation', 'hgCalibSummary']) {
    for (const tag of collectTags(document.getElementById(id))) {
      assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in ' + id + ': ' + tag)
    }
  }
})

test('Static policy check (B21 / X51 / offline_integrity_gate): zero remote URLs, zero FOMO/streak/badge words, zero hg-coordinator meta', () => {
  const srcPath = resolve(import.meta.dirname, 'focus10-panels.mjs')
  const src = readFileSync(srcPath, 'utf8')

  // Header & single-module import invariant
  assert.ok(
    src.startsWith('// Charter: 1A-5B, M1-M7, B4, B15, B21, X51, T06, T54, T55 (HANDSFREE_LEVEL = H3).'),
    'exact Focus 10 charter header'
  )
  const imports = [...src.matchAll(/^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'], 'imports only from ./controls.mjs')

  // Zero XSS / dynamic code / direct network calls
  assert.ok(!/\.innerHTML\b/.test(src), 'no .innerHTML usage')
  assert.ok(!/\.outerHTML\b/.test(src), 'no .outerHTML usage')
  assert.ok(!/insertAdjacentHTML\b/.test(src), 'no insertAdjacentHTML usage')
  assert.ok(!/\beval\s*\(/.test(src), 'no eval()')
  assert.ok(!/\bnew\s+Function\b/.test(src), 'no new Function')
  assert.ok(!/\bfetch\s*\(/.test(src), 'no fetch()')
  assert.ok(!/\bXMLHttpRequest\b|\bWebSocket\b/.test(src), 'no XHR or WebSocket')

  // Zero remote URLs (http/https/ws/protocol-relative CDN)
  assert.ok(!/(?:https?|wss?):\/\//i.test(src), 'zero http/https/ws URLs')
  assert.ok(!/['"`]\/\/[a-z0-9.-]+\.[a-z]{2,}/i.test(src), 'zero protocol-relative URLs')

  // Zero hardcoded hg-coordinator meta tags
  assert.ok(!/hg-coordinator/i.test(src), 'zero hg-coordinator meta tags')

  // B21 / X51 / M7: zero numeric badges, streaks, countdowns, or FOMO words in source & rendered text
  const forbiddenUiRe = /\bstreak\b|\bcountdown\b|\bbadge\b|\bfomo\b|\bxp\b|\bleaderboard\b|\btrophy\b|\bachievement\b|daily bonus|limited time|act now|don't miss|last chance|hurry/i
  assert.ok(!forbiddenUiRe.test(src), 'zero B21/X51/M7 forbidden words in focus10-panels.mjs source')

  const api = { coordinator: { isLive: () => false } }
  const allRendered = [
    ...createOnboardingPanel(api).panel(),
    ...createNeedsYouSensorsPanel(api).panel(),
    ...createProjectionPanel(api).panel(),
  ].map(collectText).join(' ')
  assert.ok(!forbiddenUiRe.test(allRendered), 'zero B21/X51/M7 forbidden words in rendered panels')
})
