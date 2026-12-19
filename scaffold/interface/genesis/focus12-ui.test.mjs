// Focus 12 — Adapter Foundry & Compounding Harness (W13, W08a MS3, D10),
// Full 26-Cap / 11-Sys Coverage & Sanitized Projection Publisher (W12, W07c),
// Isolated Side-Tasks, Offline Local Mail Drafts & Calm Milestones (W10, R2) UI unit tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus12-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  buildFoundryPanel,
  buildPublishPanel,
  buildSideTaskPanel,
  createFoundryPanel,
  createPublishPanel,
  createSideTaskPanel,
} from './focus12-panels.mjs'

// ---- Minimal DOM stub (matching focus11-ui.test.mjs with innerHTML/outerHTML/insertAdjacentHTML XSS traps) ----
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

test('all required Focus 12 exports, section IDs, control IDs, and invariant notices exist', () => {
  assert.equal(createFoundryPanel, buildFoundryPanel)
  assert.equal(createPublishPanel, buildPublishPanel)
  assert.equal(createSideTaskPanel, buildSideTaskPanel)

  const api = { coordinator: { isLive: () => false } }
  const fNodes = buildFoundryPanel(api).panel()
  const pNodes = buildPublishPanel(api).panel()
  const sNodes = buildSideTaskPanel(api).panel()

  assert.equal(fNodes.length, 1)
  assert.equal(fNodes[0].id, 'f12-foundry')
  assert.equal(pNodes.length, 1)
  assert.equal(pNodes[0].id, 'f12-publish')
  assert.equal(sNodes.length, 1)
  assert.equal(sNodes[0].id, 'f12-sidetask')

  const ids = [
    'f12-foundry',
    'hgFoundryHwNotice', 'hgFoundryGrantNotice', 'hgFoundryRefreshBtn',
    'hgCompoundingRunBtn', 'hgFoundryStatus', 'hgFoundryAdaptersOut', 'hgCompoundingOut',
    'f12-publish',
    'hgPublishNoDeployNotice', 'hgPublishRefreshBtn', 'hgW12RunBtn',
    'hgPublishStageBtn', 'hgPublishStatus', 'hgW12Out', 'hgPublishOut',
    'f12-sidetask',
    'hgMailOfflineNotice', 'hgSideTaskQueryInput', 'hgMilestoneTitleInput',
    'hgMilestoneDomainInput', 'hgSideTaskRefreshBtn', 'hgSideTaskRunBtn',
    'hgMilestoneSaveBtn', 'hgSideTaskStatus', 'hgSideTaskOut', 'hgMilestonesOut',
  ]
  for (const id of ids) {
    assert.ok(Object.prototype.hasOwnProperty.call(elements, id), 'has element ' + id)
  }

  // Required invariant notices visible on initial render
  assert.ok(
    collectText(document.getElementById('hgFoundryHwNotice'))
      .includes('Hardware status: W13 contract & Ed25519 gated-serving verified (live LoRA weight training deferred)'),
    'displays W13 hardware status notice'
  )
  assert.ok(
    collectText(document.getElementById('hgFoundryGrantNotice'))
      .includes('Adapter & compounding promotions require an explicit user-signed Ed25519 grant — HIVE never auto-promotes.'),
    'displays D10 Ed25519 grant notice'
  )
  assert.ok(
    collectText(document.getElementById('hgPublishNoDeployNotice'))
      .includes('Local staging preview only — HIVE never pushes or deploys to public websites automatically.'),
    'displays local staging only notice'
  )
  assert.ok(
    collectText(document.getElementById('hgMailOfflineNotice'))
      .includes('Email accounts are off by default (R2) — local draft grouping only; nothing is sent.'),
    'displays R2 offline mail notice'
  )
})

test('Foundry panel (W13 / W08a MS3): refresh adapters & compounding status and run compounding cycle', async () => {
  const calls = []
  const statusLog = []
  const client = {
    isLive: () => true,
    getFoundryAdapters: async () => {
      calls.push(['getFoundryAdapters'])
      return {
        ok: true,
        hardware_live_trained: false,
        adapters: [
          {
            adapter_id: 'adp-writing-v1',
            domain: 'writing',
            status: 'verified_contract',
            grant_status: 'awaiting user Ed25519 grant',
            sha256: 'deadbeef1234567890abcdef',
          },
        ],
      }
    },
    getCompoundingStatus: async () => {
      calls.push(['getCompoundingStatus'])
      return {
        ok: true,
        trials: [
          { trial_id: 'tr-001', status: 'eligible', score: 0.91, delta: '+0.04' },
        ],
        summary: { total: 1, passed: 1, auto_promoted: false },
      }
    },
    runCompoundingCycle: async () => {
      calls.push(['runCompoundingCycle'])
      return {
        ok: true,
        trials: [
          { trial_id: 'tr-001', status: 'eligible', score: 0.91, delta: '+0.04' },
          { trial_id: 'tr-002', status: 'eligible', score: 0.93, delta: '+0.02' },
        ],
        summary: { total: 2, passed: 2, auto_promoted: false },
      }
    },
  }

  buildFoundryPanel({ client, onStatus: (m) => statusLog.push(m) }).panel()

  // 1. Refresh
  await document.getElementById('hgFoundryRefreshBtn').click()
  assert.deepEqual(calls, [['getFoundryAdapters'], ['getCompoundingStatus']])

  const adTxt = collectText(document.getElementById('hgFoundryAdaptersOut'))
  assert.ok(adTxt.includes('hardware_live_trained: false'))
  assert.ok(adTxt.includes('adp-writing-v1'))
  assert.ok(adTxt.includes('deadbeef1234'))
  assert.ok(!adTxt.includes('deadbeef1234567890abcdef'), 'renders sha256 prefix rather than full digest')
  assert.ok(adTxt.trimEnd().endsWith('End of adapter foundry.'))

  const compTxt = collectText(document.getElementById('hgCompoundingOut'))
  assert.ok(compTxt.includes('tr-001'))
  assert.ok(compTxt.includes('auto_promoted: false'))
  assert.ok(compTxt.trimEnd().endsWith('End of compounding trials.'))

  // 2. Run compounding cycle
  await document.getElementById('hgCompoundingRunBtn').click()
  assert.deepEqual(calls[2], ['runCompoundingCycle'])
  const compAfter = collectText(document.getElementById('hgCompoundingOut'))
  assert.ok(compAfter.includes('tr-002'))
  assert.ok(compAfter.trimEnd().endsWith('End of compounding trials.'))
  assert.ok(statusLog.length >= 2)

  // 3. Also verify v4* method aliases work via { coordinator }
  const aliasCalls = []
  const aliasApi = {
    coordinator: {
      isLive: () => true,
      v4FoundryAdapters: async () => { aliasCalls.push('v4FoundryAdapters'); return { ok: true, adapters: [], hardware_live_trained: false } },
      v4CompoundingStatus: async () => { aliasCalls.push('v4CompoundingStatus'); return { ok: true, trials: [], summary: { total: 0, passed: 0 } } },
      v4CompoundingRun: async () => { aliasCalls.push('v4CompoundingRun'); return { ok: true, trial: { trial_id: 'tr-alias', status: 'held' } } },
    },
  }
  buildFoundryPanel(aliasApi).panel()
  await document.getElementById('hgFoundryRefreshBtn').click()
  await document.getElementById('hgCompoundingRunBtn').click()
  assert.deepEqual(aliasCalls, ['v4FoundryAdapters', 'v4CompoundingStatus', 'v4CompoundingRun', 'v4CompoundingStatus'])
})

test('Publish panel (W12 / W07c): refresh coverage & preview, run W12 coverage, and stage local bundle', async () => {
  const calls = []
  const caps = Array.from({ length: 26 }, (_, i) => ({
    id: 'C' + String(i + 1).padStart(2, '0'),
    name: 'Capability ' + String(i + 1),
    readiness: 'ready',
    passed: true,
  }))
  const areas = Array.from({ length: 11 }, (_, i) => ({
    id: 'SYS-' + String(i + 1).padStart(2, '0'),
    name: 'System Area ' + String(i + 1),
    status: 'ready',
    passed: true,
  }))

  const api = {
    coordinator: {
      isLive: () => true,
      getCoverageW12: async () => {
        calls.push(['getCoverageW12'])
        return {
          ok: true,
          capabilities: caps,
          system_areas: areas,
          summary: { total_capabilities: 26, passed_capabilities: 26, total_system_areas: 11, passed_system_areas: 11, model_calls: 0 },
        }
      },
      runCoverageW12: async () => {
        calls.push(['runCoverageW12'])
        return {
          ok: true,
          capabilities: caps,
          system_areas: areas,
          summary: { total_capabilities: 26, passed_capabilities: 26, total_system_areas: 11, passed_system_areas: 11, model_calls: 0 },
        }
      },
      getPublishPreview: async () => {
        calls.push(['getPublishPreview'])
        return {
          ok: true,
          projection: { persona: 'sanitized-public', capabilities_ready: 26 },
          validation: { ok: true, issues: [] },
          export_rules_ok: true,
        }
      },
      stagePublishBundle: async () => {
        calls.push(['stagePublishBundle'])
        return {
          ok: true,
          staged: true,
          bundle_id: 'stage-2026-12-19',
          bundle_path: 'state/staging/pub-001',
          manifest_sha256: '0123456789abcdef9999',
          export_rules_ok: true,
        }
      },
    },
  }

  buildPublishPanel(api).panel()

  // 1. Refresh both
  await document.getElementById('hgPublishRefreshBtn').click()
  assert.deepEqual(calls.slice(0, 2), [['getCoverageW12'], ['getPublishPreview']])

  const w12Txt = collectText(document.getElementById('hgW12Out'))
  assert.ok(w12Txt.includes('26 of 26 capabilities'))
  assert.ok(w12Txt.includes('11 of 11 system areas'))
  assert.ok(w12Txt.includes('model_calls: 0'))
  assert.ok(w12Txt.includes('C01') && w12Txt.includes('C26'))
  assert.ok(w12Txt.includes('SYS-01') && w12Txt.includes('SYS-11'))
  assert.ok(w12Txt.trimEnd().endsWith('End of W12 coverage.'))

  const pubTxt = collectText(document.getElementById('hgPublishOut'))
  assert.ok(pubTxt.includes('export_rules_ok: true'))
  assert.ok(pubTxt.includes('sanitized-public'))
  assert.ok(pubTxt.trimEnd().endsWith('End of publication preview.'))

  // 2. Run W12 coverage
  await document.getElementById('hgW12RunBtn').click()
  assert.deepEqual(calls[2], ['runCoverageW12'])
  assert.ok(collectText(document.getElementById('hgPublishStatus')).includes('model_calls: 0'))

  // 3. Stage local bundle
  await document.getElementById('hgPublishStageBtn').click()
  assert.deepEqual(calls[3], ['stagePublishBundle'])
  const pubAfter = collectText(document.getElementById('hgPublishOut'))
  assert.ok(pubAfter.includes('stage-2026-12-19'))
  assert.ok(pubAfter.includes('export_rules_ok: true'))
  assert.ok(pubAfter.trimEnd().endsWith('End of publication preview.'))
})

test('SideTask panel (W10 / Rank 24 / Rank 16): refresh, validation, isolated side task run, and calm milestone recording', async () => {
  const calls = []
  let sideTasks = [
    { task_id: 'st-001', query: 'summarize notes', status: 'completed', isolated: true, result: '3 topics grouped' },
  ]
  let milestones = [
    { milestone_id: 'ms-001', title: 'Drafted project brief', domain: 'writing', recorded_at: '2026-12-19T05:00:00Z' },
  ]

  const api = {
    coordinator: {
      isLive: () => true,
      getSideTasksStatus: async () => {
        calls.push(['getSideTasksStatus'])
        return {
          ok: true,
          side_tasks: structuredClone(sideTasks),
          milestones: structuredClone(milestones),
          mail_offline_default: true,
          mail_drafts: [{ draft_id: 'dr-1', subject: 'Weekly notes', group: 'local-archive' }],
        }
      },
      runSideTask: async (payload) => {
        calls.push(['runSideTask', payload])
        const next = { task_id: 'st-002', query: payload.query, status: 'completed', isolated: true, result: 'done' }
        sideTasks = [...sideTasks, next]
        return { ok: true, side_task: next }
      },
      recordMilestone: async (payload) => {
        calls.push(['recordMilestone', payload])
        const next = { milestone_id: 'ms-002', title: payload.title, domain: payload.domain }
        milestones = [...milestones, next]
        return { ok: true, milestone: next }
      },
    },
  }

  buildSideTaskPanel(api).panel()

  // 1. Refresh
  await document.getElementById('hgSideTaskRefreshBtn').click()
  assert.deepEqual(calls[0], ['getSideTasksStatus'])

  const stTxt = collectText(document.getElementById('hgSideTaskOut'))
  assert.ok(stTxt.includes('mail_offline_default: true'))
  assert.ok(stTxt.includes('st-001'))
  assert.ok(stTxt.includes('Weekly notes'))
  assert.ok(stTxt.trimEnd().endsWith('End of side tasks.'))

  const msTxt = collectText(document.getElementById('hgMilestonesOut'))
  assert.ok(msTxt.includes('Drafted project brief'))
  assert.ok(msTxt.includes('writing'))
  assert.ok(msTxt.trimEnd().endsWith('End of milestones.'))

  // 2. Blank inputs refused calmly without calling client
  document.getElementById('hgSideTaskQueryInput').value = '   '
  await document.getElementById('hgSideTaskRunBtn').click()
  document.getElementById('hgMilestoneTitleInput').value = '   '
  await document.getElementById('hgMilestoneSaveBtn').click()
  assert.equal(calls.length, 1, 'blank side-task query and milestone title refused without calling client')

  // 3. Valid side task run
  document.getElementById('hgSideTaskQueryInput').value = 'sort local drafts'
  await document.getElementById('hgSideTaskRunBtn').click()
  assert.deepEqual(calls[1], ['runSideTask', { query: 'sort local drafts' }])
  assert.deepEqual(calls[2], ['getSideTasksStatus'])
  assert.ok(collectText(document.getElementById('hgSideTaskOut')).includes('sort local drafts'))

  // 4. Valid calm milestone
  document.getElementById('hgMilestoneTitleInput').value = 'Completed garden sketch'
  document.getElementById('hgMilestoneDomainInput').value = 'home'
  await document.getElementById('hgMilestoneSaveBtn').click()
  assert.deepEqual(calls[3], ['recordMilestone', { title: 'Completed garden sketch', domain: 'home' }])
  assert.deepEqual(calls[4], ['getSideTasksStatus'])
  const msAfter = collectText(document.getElementById('hgMilestonesOut'))
  assert.ok(msAfter.includes('Completed garden sketch'))
  assert.ok(msAfter.includes('home'))
  assert.ok(msAfter.trimEnd().endsWith('End of milestones.'))
})

test('offline file:// dormancy, missing optional methods, and rejected calls never throw', async () => {
  // 1. Offline mode (isLive() === false)
  const offlineApi = { coordinator: { isLive: () => false } }
  buildFoundryPanel(offlineApi).panel()
  buildPublishPanel(offlineApi).panel()
  buildSideTaskPanel(offlineApi).panel()

  assert.ok(/offline/i.test(collectText(document.getElementById('hgFoundryStatus'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgPublishStatus'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgSideTaskStatus'))))

  const allBtns = [
    'hgFoundryRefreshBtn', 'hgCompoundingRunBtn',
    'hgPublishRefreshBtn', 'hgW12RunBtn', 'hgPublishStageBtn',
    'hgSideTaskRefreshBtn', 'hgSideTaskRunBtn', 'hgMilestoneSaveBtn',
  ]
  for (const id of allBtns) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(
      document.getElementById('notice').textContent.includes('Offline on this device — coordinator unavailable.'),
      'offline notice for ' + id
    )
  }

  // 2. Live coordinator with missing Focus 12 methods
  const partialApi = { coordinator: { isLive: () => true } }
  buildFoundryPanel(partialApi).panel()
  buildPublishPanel(partialApi).panel()
  buildSideTaskPanel(partialApi).panel()
  for (const id of allBtns) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'missing-method offline notice for ' + id)
  }

  // 3. Rejected coordinator promises are caught cleanly
  const fail = async () => { throw new Error('coordinator busy') }
  const failingApi = {
    coordinator: {
      isLive: () => true,
      getFoundryAdapters: fail,
      getCompoundingStatus: fail,
      runCompoundingCycle: fail,
      getCoverageW12: fail,
      runCoverageW12: fail,
      getPublishPreview: fail,
      stagePublishBundle: fail,
      getSideTasksStatus: fail,
      runSideTask: fail,
      recordMilestone: fail,
    },
  }
  buildFoundryPanel(failingApi).panel()
  buildPublishPanel(failingApi).panel()
  buildSideTaskPanel(failingApi).panel()
  document.getElementById('hgSideTaskQueryInput').value = 'test query'
  document.getElementById('hgMilestoneTitleInput').value = 'test milestone'
  document.getElementById('hgMilestoneDomainInput').value = 'notes'
  for (const id of allBtns) {
    await document.getElementById(id).click()
  }

  assert.ok(collectText(document.getElementById('hgFoundryAdaptersOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgCompoundingOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgW12Out')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgPublishOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgSideTaskOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgMilestonesOut')).includes('coordinator busy'))
})

test('XSS safety: adversarial HTML/script strings render strictly as literal textContent', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f12Xss=1</script>'
  const api = {
    coordinator: {
      isLive: () => true,
      getFoundryAdapters: async () => ({
        ok: true,
        hardware_live_trained: false,
        adapters: [{ adapter_id: evil, domain: evil, status: evil, grant_status: evil, note: evil }],
      }),
      getCompoundingStatus: async () => ({
        ok: true,
        trials: [{ trial_id: evil, status: evil, note: evil }],
        summary: { total: 1, passed: 0, auto_promoted: false },
      }),
      getCoverageW12: async () => ({
        ok: true,
        capabilities: [{ id: evil, name: evil, readiness: evil, detail: evil }],
        system_areas: [{ id: evil, name: evil, status: evil, detail: evil }],
        summary: { total_capabilities: 1, passed_capabilities: 1, total_system_areas: 1, passed_system_areas: 1, model_calls: 0 },
      }),
      getPublishPreview: async () => ({
        ok: true,
        projection: { [evil]: evil },
        validation: { ok: false, issues: [evil] },
        export_rules_ok: false,
      }),
      getSideTasksStatus: async () => ({
        ok: true,
        mail_offline_default: true,
        side_tasks: [{ task_id: evil, query: evil, status: evil, result: evil }],
        mail_drafts: [{ draft_id: evil, subject: evil, group: evil }],
        milestones: [{ milestone_id: evil, title: evil, domain: evil }],
      }),
    },
  }

  buildFoundryPanel(api).panel()
  buildPublishPanel(api).panel()
  buildSideTaskPanel(api).panel()

  await document.getElementById('hgFoundryRefreshBtn').click()
  await document.getElementById('hgPublishRefreshBtn').click()
  await document.getElementById('hgSideTaskRefreshBtn').click()

  assert.equal(globalThis.__f12Xss, undefined, 'no script executed')
  const checkIds = [
    'hgFoundryAdaptersOut', 'hgCompoundingOut',
    'hgW12Out', 'hgPublishOut',
    'hgSideTaskOut', 'hgMilestonesOut',
  ]
  const forbiddenTags = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const id of checkIds) {
    assert.ok(collectText(document.getElementById(id)).includes(evil), 'renders literal text in ' + id)
    for (const tag of collectTags(document.getElementById(id))) {
      assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in ' + id + ': ' + tag)
    }
  }
})

test('Static policy check (B21 / X51 / offline_integrity_gate): zero innerHTML, zero remote URLs, zero FOMO/streak/badge words, single controls.mjs import', () => {
  const srcPath = resolve(import.meta.dirname, 'focus12-panels.mjs')
  const src = readFileSync(srcPath, 'utf8')

  // Header & single-module import invariant
  assert.ok(src.startsWith('// Charter:') && src.includes('HANDSFREE_LEVEL = H3'), 'charter header with HANDSFREE_LEVEL = H3')
  const imports = [...src.matchAll(/^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'], 'imports only from ./controls.mjs')

  // Zero XSS / dynamic code / direct network calls
  assert.ok(!/\.innerHTML\b/.test(src), 'no .innerHTML usage')
  assert.ok(!/\.outerHTML\b/.test(src), 'no .outerHTML usage')
  assert.ok(!/insertAdjacentHTML\b/.test(src), 'no insertAdjacentHTML usage')
  assert.ok(!/document\.write\b/.test(src), 'no document.write usage')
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
  assert.ok(!forbiddenUiRe.test(src), 'zero B21/X51/M7 forbidden words in focus12-panels.mjs source')

  const api = { coordinator: { isLive: () => false } }
  const allRendered = [
    ...buildFoundryPanel(api).panel(),
    ...buildPublishPanel(api).panel(),
    ...buildSideTaskPanel(api).panel(),
  ].map(collectText).join(' ')
  assert.ok(!forbiddenUiRe.test(allRendered), 'zero B21/X51/M7 forbidden words in rendered panels')
})
