// Focus 11 — Capability Coverage, Schedule Dependency Gate & Recipe Graph (W09c, U07, U04),
// Bounded Reforge Proposals, R3 Grants & 1-Step Rollback (W15), and
// Device Mesh RT-X02/RT-X04 & Cosmetic Slot Label Editor (W14, W07a, D-PHONE) UI unit tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus11-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  buildCoveragePanel,
  buildReforgePanel,
  buildMeshPanel,
  createCoveragePanel,
  createReforgePanel,
  createMeshPanel,
} from './focus11-panels.mjs'

// ---- Minimal DOM stub (matching focus10-ui.test.mjs with innerHTML/outerHTML/insertAdjacentHTML XSS traps) ----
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

test('all required Focus 11 exports, section IDs, control IDs, and invariant notices exist', () => {
  assert.equal(createCoveragePanel, buildCoveragePanel)
  assert.equal(createReforgePanel, buildReforgePanel)
  assert.equal(createMeshPanel, buildMeshPanel)

  const api = { coordinator: { isLive: () => false } }
  const cNodes = buildCoveragePanel(api).panel()
  const rNodes = buildReforgePanel(api).panel()
  const mNodes = buildMeshPanel(api).panel()

  assert.equal(cNodes.length, 1)
  assert.equal(cNodes[0].id, 'f11-coverage')
  assert.equal(rNodes.length, 1)
  assert.equal(rNodes[0].id, 'f11-reforge')
  assert.equal(mNodes.length, 1)
  assert.equal(mNodes[0].id, 'f11-mesh')

  const ids = [
    'f11-coverage',
    'hgCovRefreshBtn', 'hgCovRunSmokeBtn', 'hgCovStatus',
    'hgCovSmokeOut', 'hgCovScheduleOut', 'hgCovRecipesOut',
    'f11-reforge',
    'hgReforgeGrantNotice', 'hgReforgeRefreshBtn', 'hgReforgeStatus',
    'hgReforgeZonesOut', 'hgReforgeProposalsOut',
    'f11-mesh',
    'hgMeshHardwareStatus', 'hgMeshRefreshBtn', 'hgMeshStatus',
    'hgMeshDeviceNameInput', 'hgMeshChallengeBtn', 'hgMeshChallengeOut',
    'hgMeshDevicesOut', 'hgMeshLeasesOut',
    'hgSlotIdInput', 'hgSlotLabelInput', 'hgSlotSaveBtn',
    'hgSlotStatus', 'hgSlotsWorldOut',
  ]
  for (const id of ids) {
    assert.ok(Object.prototype.hasOwnProperty.call(elements, id), 'has element ' + id)
  }

  // Required invariant notices visible on initial render
  assert.ok(
    collectText(document.getElementById('hgReforgeGrantNotice'))
      .includes('R3 Reforge code changes require an explicit user-signed Ed25519 grant — HIVE never auto-grants'),
    'displays explicit R3 Ed25519 grant notice'
  )
  assert.ok(
    collectText(document.getElementById('hgMeshHardwareStatus'))
      .includes('Hardware status: software-verified (physical Pixel 10 deferred per D-PHONE)'),
    'displays software-verified D-PHONE hardware status'
  )
  assert.ok(
    collectText(mNodes[0])
      .includes('Cosmetic display label only — never changes lock, level, or permissions'),
    'displays cosmetic slot invariant note'
  )
})

test('Coverage panel (W09c / U07 / U04): refresh smoke, schedule gate, recipe graph, and run 6-capability smoke', async () => {
  const calls = []
  const statusLog = []
  const caps = [
    { id: 'C02', name: 'Mathematical reasoning', readiness: 'ready', passed: true, model_calls: 0 },
    { id: 'C03', name: 'Programming', readiness: 'ready', passed: true, model_calls: 0 },
    { id: 'C07', name: 'Document synthesis', readiness: 'ready', passed: true, model_calls: 0 },
    { id: 'C08', name: 'Structured planning', readiness: 'ready', passed: true, model_calls: 0 },
    { id: 'C09', name: 'Local retrieval', readiness: 'ready', passed: true, model_calls: 0 },
    { id: 'C20', name: 'Voice closed grammar', readiness: 'ready', passed: true, model_calls: 0 },
  ]
  const client = {
    isLive: () => true,
    getCoverageSmoke: async () => {
      calls.push(['getCoverageSmoke'])
      return { ok: true, capabilities: caps, summary: { total: 6, passed: 6, model_calls: 0 } }
    },
    runCoverageSmoke: async () => {
      calls.push(['runCoverageSmoke'])
      return { ok: true, capabilities: caps, summary: { total: 6, passed: 6, model_calls: 0 } }
    },
    getScheduleGate: async () => {
      calls.push(['getScheduleGate'])
      return {
        ok: true,
        dependency_order_ok: true,
        invariants: { X01: true, X02: true, X03: true },
        work_orders: [
          { work_order_id: 'W09c', status: 'done', depends_on: [] },
          { work_order_id: 'W15', status: 'ready', depends_on: ['W09c'] },
        ],
      }
    },
    getRecipeGraph: async () => {
      calls.push(['getRecipeGraph'])
      return {
        ok: true,
        stale_count: 1,
        recipes: [
          { recipe_id: 'rcp-photo-resize', state: 'qualified', stale: false, depends_on: ['C03'] },
          { recipe_id: 'rcp-doc-brief', state: 'stale', stale: true, depends_on: ['C07'] },
        ],
      }
    },
  }

  buildCoveragePanel({ client, onStatus: (m) => statusLog.push(m) }).panel()

  // 1. Refresh all three views
  await document.getElementById('hgCovRefreshBtn').click()
  assert.deepEqual(calls, [['getCoverageSmoke'], ['getScheduleGate'], ['getRecipeGraph']])

  const smokeTxt = collectText(document.getElementById('hgCovSmokeOut'))
  for (const code of ['C02', 'C03', 'C07', 'C08', 'C09', 'C20']) {
    assert.ok(smokeTxt.includes(code), 'renders capability ' + code)
    assert.equal(
      document.getElementById('hgCovSmokeOut').querySelectorAll(`[data-capability-id="${code}"]`).length,
      1,
      'renders card attribute for ' + code
    )
  }
  assert.ok(smokeTxt.includes('model_calls: 0'))
  assert.ok(smokeTxt.includes('6 of 6 ready'))
  assert.ok(smokeTxt.trimEnd().endsWith('End of capability coverage.'))

  const schedTxt = collectText(document.getElementById('hgCovScheduleOut'))
  assert.ok(schedTxt.includes('Valid'))
  assert.ok(schedTxt.includes('X01: ok'))
  assert.ok(schedTxt.includes('X02: ok'))
  assert.ok(schedTxt.includes('X03: ok'))
  assert.ok(schedTxt.includes('W09c'))
  assert.ok(schedTxt.includes('W15'))
  assert.ok(schedTxt.trimEnd().endsWith('End of schedule gate.'))

  const rcpTxt = collectText(document.getElementById('hgCovRecipesOut'))
  assert.ok(rcpTxt.includes('stale_count: 1'))
  assert.ok(rcpTxt.includes('rcp-photo-resize'))
  assert.ok(rcpTxt.includes('rcp-doc-brief'))
  assert.ok(rcpTxt.trimEnd().endsWith('End of recipe graph.'))

  // 2. Trigger runCoverageSmoke()
  await document.getElementById('hgCovRunSmokeBtn').click()
  assert.deepEqual(calls[3], ['runCoverageSmoke'])
  assert.ok(collectText(document.getElementById('hgCovStatus')).includes('model_calls: 0'))
  assert.ok(statusLog.length >= 2, 'onStatus invoked on actions')
})

test('Reforge panel (W15): forbidden zones, proposals list, R3 grant notice, and 1-step rollback on applied proposals only', async () => {
  const calls = []
  let proposals = [
    {
      proposal_id: 'rf-001',
      adaptation_class: 'R3',
      status: 'applied',
      proposal_sha256: 'a1b2c3d4e5f67890deadbeef',
      grant_status: 'signed (ed25519-user-1)',
      target_path: 'scaffold/interface/genesis/theme.mjs',
    },
    {
      proposal_id: 'rf-002',
      adaptation_class: 'R3',
      status: 'proposed',
      proposal_sha256: 'ffeeddccbbaa998877665544',
      grant_status: 'awaiting user Ed25519 grant',
    },
  ]
  const zones = [
    'scaffold/security/membrane.py',
    'scaffold/security/ed25519_grants.py',
    'os-image/debian13_desktop/rootfs_overlay/etc/apparmor.d/',
  ]

  const api = {
    coordinator: {
      isLive: () => true,
      getReforgeProposals: async () => {
        calls.push(['getReforgeProposals'])
        return { ok: true, proposals: structuredClone(proposals), forbidden_zones: zones }
      },
      rollbackReforge: async (proposalId) => {
        calls.push(['rollbackReforge', proposalId])
        proposals = proposals.map((pr) => (pr.proposal_id === proposalId ? { ...pr, status: 'rolled_back' } : pr))
        return { ok: true, proposal_id: proposalId, status: 'rolled_back' }
      },
    },
  }

  buildReforgePanel(api).panel()
  await document.getElementById('hgReforgeRefreshBtn').click()
  assert.deepEqual(calls[0], ['getReforgeProposals'])

  const zonesTxt = collectText(document.getElementById('hgReforgeZonesOut'))
  for (const z of zones) assert.ok(zonesTxt.includes(z), 'renders forbidden zone ' + z)

  const propEl = document.getElementById('hgReforgeProposalsOut')
  const propTxt = collectText(propEl)
  assert.ok(propTxt.includes('rf-001'))
  assert.ok(propTxt.includes('adaptation_class: R3'))
  assert.ok(propTxt.includes('a1b2c3d4e5f6'))
  assert.ok(!propTxt.includes('a1b2c3d4e5f67890deadbeef'), 'displays sha256 prefix rather than raw full digest')
  assert.ok(propTxt.trimEnd().endsWith('End of reforge proposals.'))

  // Rollback button only appears on applied proposal rf-001, not proposed rf-002
  const rbBtns = findButtons(propEl).filter((b) => b.getAttribute('data-action') === 'rollback-reforge')
  assert.equal(rbBtns.length, 1, 'rollback button rendered only on applied proposal')
  assert.equal(rbBtns[0].getAttribute('data-proposal-id'), 'rf-001')

  // Click rollback
  await rbBtns[0].click()
  assert.deepEqual(calls[1], ['rollbackReforge', 'rf-001'])
  assert.deepEqual(calls[2], ['getReforgeProposals'])
  const rbBtnsAfter = findButtons(propEl).filter((b) => b.getAttribute('data-action') === 'rollback-reforge')
  assert.equal(rbBtnsAfter.length, 0, 'rollback button removed once rolled_back')
  assert.ok(collectText(propEl).includes('rolled_back'))
  assert.ok(collectText(document.getElementById('hgReforgeStatus')).includes('Rolled back proposal rf-001'))
})

test('Mesh & Slot Editor panel (W14 / W07a): refresh mesh & slots, pairing challenge, revoke device, and cosmetic slot label save', async () => {
  const calls = []
  let devices = [
    { device_id: 'dev-tablet-1', device_name: 'Studio Tablet', role: 'companion', status: 'paired', revoked: false },
    { device_id: 'dev-old-2', device_name: 'Retired Phone', role: 'companion', status: 'revoked', revoked: true },
  ]
  const customLabels = {}

  const api = {
    coordinator: {
      isLive: () => true,
      getMeshStatus: async () => {
        calls.push(['getMeshStatus'])
        return {
          ok: true,
          devices: structuredClone(devices),
          workers: [{ worker_id: 'wrk-local-1', status: 'online', capabilities: ['C02', 'C03'] }],
          leases: [{ lease_id: 'lease-42', worker_id: 'wrk-local-1', task_id: 'task-7', state: 'active' }],
        }
      },
      createPairingChallenge: async (payload) => {
        calls.push(['createPairingChallenge', payload])
        return { ok: true, challenge_id: 'ch-9001', code: '842-193', expires_at: '2026-12-19T06:00:00Z' }
      },
      revokeMeshDevice: async (deviceId) => {
        calls.push(['revokeMeshDevice', deviceId])
        devices = devices.map((d) => (d.device_id === deviceId ? { ...d, status: 'revoked', revoked: true } : d))
        return { ok: true, device_id: deviceId, status: 'revoked' }
      },
      getSlotsWorld: async () => {
        calls.push(['getSlotsWorld'])
        return {
          ok: true,
          pack: 'plain',
          menus: { main: ['P01', 'P02'] },
          world_map: { above: ['P01'], center: ['P02'] },
          custom_labels: { ...customLabels },
        }
      },
      setSlotLabel: async (slotId, label) => {
        calls.push(['setSlotLabel', slotId, label])
        customLabels[slotId] = label
        return { ok: true, slot_id: slotId, label }
      },
    },
  }

  buildMeshPanel(api).panel()

  // 1. Refresh mesh & slots
  await document.getElementById('hgMeshRefreshBtn').click()
  assert.deepEqual(calls.slice(0, 2), [['getMeshStatus'], ['getSlotsWorld']])

  const devEl = document.getElementById('hgMeshDevicesOut')
  const revBtns = findButtons(devEl).filter((b) => b.getAttribute('data-action') === 'revoke-device')
  assert.equal(revBtns.length, 1, 'revoke button shown only on active paired device')
  assert.equal(revBtns[0].getAttribute('data-device-id'), 'dev-tablet-1')

  const leasesTxt = collectText(document.getElementById('hgMeshLeasesOut'))
  assert.ok(leasesTxt.includes('wrk-local-1'))
  assert.ok(leasesTxt.includes('lease-42'))
  assert.ok(leasesTxt.trimEnd().endsWith('End of device mesh.'))

  const worldTxt = collectText(document.getElementById('hgSlotsWorldOut'))
  assert.ok(worldTxt.includes('Pack: plain'))
  assert.ok(worldTxt.trimEnd().endsWith('End of slot catalog.'))

  // 2. Create pairing challenge
  document.getElementById('hgMeshDeviceNameInput').value = 'Kitchen Tablet'
  await document.getElementById('hgMeshChallengeBtn').click()
  assert.deepEqual(calls[2], ['createPairingChallenge', { device_name: 'Kitchen Tablet' }])
  const chTxt = collectText(document.getElementById('hgMeshChallengeOut'))
  assert.ok(chTxt.includes('ch-9001'))
  assert.ok(chTxt.includes('842-193'))

  // 3. Revoke device
  await revBtns[0].click()
  assert.deepEqual(calls[3], ['revokeMeshDevice', 'dev-tablet-1'])
  assert.deepEqual(calls[4], ['getMeshStatus'])
  assert.equal(
    findButtons(devEl).filter((b) => b.getAttribute('data-action') === 'revoke-device').length,
    0,
    'revoke button removed after device revoked'
  )

  // 4. Slot label editor rejects blank label without calling client
  document.getElementById('hgSlotIdInput').value = 'slot:position:S01'
  document.getElementById('hgSlotLabelInput').value = '   '
  await document.getElementById('hgSlotSaveBtn').click()
  assert.equal(calls.length, 5, 'blank label refused without calling client')
  assert.ok(collectText(document.getElementById('hgSlotStatus')).includes('Enter both'))

  // 5. Valid cosmetic slot label saved
  document.getElementById('hgSlotIdInput').value = 'slot:position:S01'
  document.getElementById('hgSlotLabelInput').value = 'Navigator'
  await document.getElementById('hgSlotSaveBtn').click()
  assert.deepEqual(calls[5], ['setSlotLabel', 'slot:position:S01', 'Navigator'])
  assert.deepEqual(calls[6], ['getSlotsWorld'])
  assert.ok(collectText(document.getElementById('hgSlotStatus')).includes('Navigator'))
  assert.ok(collectText(document.getElementById('hgSlotsWorldOut')).includes('Navigator'))
})

test('offline file:// dormancy, missing optional methods, and rejected calls never throw', async () => {
  // 1. Offline mode (isLive() === false)
  const offlineApi = { coordinator: { isLive: () => false } }
  buildCoveragePanel(offlineApi).panel()
  buildReforgePanel(offlineApi).panel()
  buildMeshPanel(offlineApi).panel()

  assert.ok(/offline/i.test(collectText(document.getElementById('hgCovStatus'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgReforgeStatus'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgMeshStatus'))))

  const allBtns = [
    'hgCovRefreshBtn', 'hgCovRunSmokeBtn',
    'hgReforgeRefreshBtn',
    'hgMeshRefreshBtn', 'hgMeshChallengeBtn', 'hgSlotSaveBtn',
  ]
  for (const id of allBtns) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(
      document.getElementById('notice').textContent.includes('Offline on this device — coordinator unavailable.'),
      'offline notice for ' + id
    )
  }

  // 2. Live coordinator with missing Focus 11 methods
  const partialApi = { coordinator: { isLive: () => true } }
  buildCoveragePanel(partialApi).panel()
  buildReforgePanel(partialApi).panel()
  buildMeshPanel(partialApi).panel()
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
      getCoverageSmoke: fail,
      runCoverageSmoke: fail,
      getScheduleGate: fail,
      getRecipeGraph: fail,
      getReforgeProposals: fail,
      rollbackReforge: fail,
      getMeshStatus: fail,
      createPairingChallenge: fail,
      revokeMeshDevice: fail,
      getSlotsWorld: fail,
      setSlotLabel: fail,
    },
  }
  buildCoveragePanel(failingApi).panel()
  buildReforgePanel(failingApi).panel()
  buildMeshPanel(failingApi).panel()
  document.getElementById('hgSlotIdInput').value = 'slot:position:S01'
  document.getElementById('hgSlotLabelInput').value = 'Custom'
  for (const id of allBtns) {
    await document.getElementById(id).click()
  }

  assert.ok(collectText(document.getElementById('hgCovSmokeOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgCovScheduleOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgCovRecipesOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgReforgeProposalsOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgMeshDutiesOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgMeshChallengeOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgSlotStatus')).includes('coordinator busy'))
})

test('Device mesh renders advisory duties, presence freshness/age, and provenance labels safely (K6)', async () => {
  const evil = '<img src=x onerror=alert(1)>'
  const api = {
    coordinator: {
      isLive: () => true,
      getMeshStatus: async () => ({
        ok: true,
        hardware_tested: false,
        duties: {
          authority: 'coordinator_advisory',
          advisory_note: 'local_report absent; ' + evil,
          assignments: {
            'dev-fresh': { device_id: 'dev-fresh', duties: ['BRAIN', 'FACE'], visual_mode: 'full', provenance: 'paired-device' },
            'dev-xss': { device_id: 'dev-xss', duties: [evil], visual_mode: evil, provenance: evil },
          },
        },
        devices: [
          {
            device_id: 'dev-fresh',
            device_name: 'Workstation',
            device_role: 'worker_node',
            status: 'paired',
            report_fresh: true,
            report_age_s: 12,
            advised_duties: ['BRAIN', 'FACE'],
            advised_visual_mode: 'full',
            provenance: 'paired-device',
          },
          {
            device_id: 'dev-stale',
            device_name: 'Old Laptop',
            device_role: 'worker_node',
            status: 'paired',
            report_fresh: false,
            report_age_s: 185,
            advised_duties: [],
            advised_visual_mode: 'poses',
            provenance: 'paired-device',
          },
          {
            device_id: 'dev-revoked',
            device_name: 'Lost Phone',
            device_role: 'phone_companion',
            status: 'revoked',
            revoked: true,
            report_fresh: false,
            report_age_s: null,
            advised_duties: [],
            advised_visual_mode: null,
            provenance: 'revoked-device',
          },
        ],
        workers: [],
        leases: [],
      }),
    },
  }

  buildMeshPanel(api).panel()
  await document.getElementById('hgMeshRefreshBtn').click()

  const dutiesTxt = collectText(document.getElementById('hgMeshDutiesOut'))
  assert.ok(dutiesTxt.includes('coordinator_advisory'))
  assert.ok(dutiesTxt.includes('local_report absent'))
  assert.ok(dutiesTxt.includes('BRAIN, FACE'))
  assert.ok(dutiesTxt.includes(evil))

  const cards = document.getElementById('hgMeshDevicesOut')._children
  assert.equal(cards[0].getAttribute('data-freshness'), 'fresh')
  assert.equal(cards[0].getAttribute('data-provenance'), 'paired-device')
  assert.ok(collectText(cards[0]).includes('12s ago'))
  assert.equal(cards[1].getAttribute('data-freshness'), 'stale')
  assert.ok(collectText(cards[1]).includes('3m ago'))
  assert.ok(collectText(cards[1]).includes('poses'))
  assert.equal(cards[2].getAttribute('data-freshness'), 'revoked')
  assert.equal(cards[2].getAttribute('data-provenance'), 'revoked-device')
  assert.equal(findButtons(cards[2]).length, 0, 'revoked card has no revoke button')
  assert.equal(findButtons(cards[0]).length, 1, 'fresh paired card keeps revoke button')
  assert.equal(findButtons(cards[1]).length, 1, 'stale paired card keeps revoke button')
})

test('Wave 3 mesh controls: LAN policy, worker registration, failover, offload advisor, companion preview, XSS safe', async () => {
  const evil = '<script>globalThis.__w3Xss=1</script><img src=x onerror=alert(1)>'
  let registered = null
  let failovered = false
  let advisedBody = null
  const api = {
    coordinator: {
      isLive: () => true,
      getMeshStatus: async () => ({
        ok: true,
        lan_policy: {
          lan_enabled: false,
          mdns_enabled: false,
          bind_host: '127.0.0.1',
          port: 8765,
          blocked_model_ports: [4000, 8080, 8081, 11434, 1234],
        },
        devices: [],
        workers: registered ? [{ worker_id: registered.worker_id, status: 'healthy', capabilities: registered.capabilities }] : [],
        leases: [{ job_id: 'job-real-1', required_capability: 'render', worker_id: 'wrk-1', state: 'active' }],
      }),
      registerMeshWorker: async (body) => { registered = body; return { ok: true, ...body } },
      failoverMeshJobs: async () => { failovered = true; return { ok: true, reassigned_count: 1, orphaned_count: 0 } },
      adviseMeshOffload: async (body) => { advisedBody = body; return { ok: true, preferred_worker_id: evil, reason: evil } },
      getMeshCompanionPreview: async () => ({
        ok: true,
        title: evil,
        subtitle: evil,
        visual_mode: 'still',
        still_profile: 'code_driven_ui',
        actions: [{ id: 'open_on_pc', label: 'Open on PC' }],
      }),
    },
  }
  buildMeshPanel(api).panel()
  await document.getElementById('hgMeshRefreshBtn').click()
  assert.ok(collectText(document.getElementById('hgMeshLanPolicyOut')).includes('loopback-only'))
  assert.ok(collectText(document.getElementById('hgMeshLeasesOut')).includes('job-real-1'))

  document.getElementById('hgMeshWorkerIdInput').value = 'wrk-1'
  document.getElementById('hgMeshWorkerCapsInput').value = 'render, gpu'
  document.getElementById('hgMeshWorkerDeviceIdInput').value = 'dev-office-1'
  await document.getElementById('hgMeshWorkerRegisterBtn').click()
  assert.deepEqual(registered, { worker_id: 'wrk-1', capabilities: ['render', 'gpu'], device_id: 'dev-office-1' })

  await document.getElementById('hgMeshFailoverBtn').click()
  assert.equal(failovered, true)
  assert.ok(collectText(document.getElementById('hgMeshStatus')).includes('1 reassigned'))

  await document.getElementById('hgMeshOffloadBtn').click()
  assert.equal(advisedBody?.data_class, 'P2', 'offload advisor sends public P2 class per Charter §5.1')
  assert.ok(collectText(document.getElementById('hgMeshOffloadOut')).includes('Private, P0, and speech'))
  assert.ok(!collectText(document.getElementById('hgMeshOffloadOut')).includes('Private, P2,'))
  await document.getElementById('hgMeshCompanionBtn').click()
  assert.equal(globalThis.__w3Xss, undefined)
  for (const id of ['hgMeshOffloadOut', 'hgMeshCompanionOut']) {
    const node = document.getElementById(id)
    assert.ok(collectText(node).includes(evil))
    for (const tag of collectTags(node)) {
      assert.ok(!new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A']).has(tag), 'unexpected tag ' + tag)
    }
  }
})

test('Wave 3 R2 fixes: lan_policy_error visible and missing remote runtime measurements reported honestly', async () => {
  const api = {
    coordinator: {
      isLive: () => true,
      getMeshStatus: async () => ({
        ok: true,
        lan_policy: {
          lan_enabled: false,
          mdns_enabled: false,
          bind_host: '127.0.0.1',
          port: 8765,
          blocked_model_ports: [4000, 8080, 8081, 11434, 1234],
        },
        lan_policy_error: 'bad HEXGENIE_MESH_LAN_BIND value',
        devices: [],
        workers: [],
        leases: [],
      }),
      adviseMeshOffload: async () => ({
        ok: true,
        preferred_worker_id: null,
        reason: 'stay_local',
        evaluated: [{ worker_id: 'wrk-render-1', offload: false, reason: 'unknown_or_invalid_term' }],
      }),
    },
  }
  buildMeshPanel(api).panel()
  await document.getElementById('hgMeshRefreshBtn').click()
  const lanTxt = collectText(document.getElementById('hgMeshLanPolicyOut'))
  assert.ok(lanTxt.includes('Config error'))
  assert.ok(lanTxt.includes('bad HEXGENIE_MESH_LAN_BIND value'))

  await document.getElementById('hgMeshOffloadBtn').click()
  const offTxt = collectText(document.getElementById('hgMeshOffloadOut'))
  assert.ok(offTxt.includes('not enough measurements'))
  assert.ok(offTxt.includes('unknown_or_invalid_term'))
})

test('XSS safety: adversarial HTML/script strings render strictly as literal textContent', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f11Xss=1</script>'
  const api = {
    coordinator: {
      isLive: () => true,
      getCoverageSmoke: async () => ({
        ok: true,
        capabilities: [{ id: evil, name: evil, readiness: evil, model_calls: 0, detail: evil }],
        summary: { total: 1, passed: 1, model_calls: 0 },
      }),
      getScheduleGate: async () => ({
        ok: true,
        dependency_order_ok: false,
        invariants: { X01: evil },
        work_orders: [{ work_order_id: evil, status: evil, depends_on: [evil] }],
      }),
      getRecipeGraph: async () => ({
        ok: true,
        stale_count: 1,
        recipes: [{ recipe_id: evil, state: evil, stale: true, depends_on: [evil] }],
      }),
      getReforgeProposals: async () => ({
        ok: true,
        forbidden_zones: [evil],
        proposals: [{ proposal_id: evil, adaptation_class: evil, status: 'applied', proposal_sha256: evil, summary: evil }],
      }),
      getMeshStatus: async () => ({
        ok: true,
        devices: [{ device_id: evil, device_name: evil, role: evil, status: 'paired' }],
        workers: [{ worker_id: evil, status: evil, capabilities: [evil] }],
        leases: [{ lease_id: evil, worker_id: evil, task_id: evil, state: evil }],
      }),
      getSlotsWorld: async () => ({
        ok: true,
        pack: evil,
        menus: {},
        world_map: {},
        custom_labels: { [evil]: evil },
      }),
    },
  }

  buildCoveragePanel(api).panel()
  buildReforgePanel(api).panel()
  buildMeshPanel(api).panel()

  await document.getElementById('hgCovRefreshBtn').click()
  await document.getElementById('hgReforgeRefreshBtn').click()
  await document.getElementById('hgMeshRefreshBtn').click()

  assert.equal(globalThis.__f11Xss, undefined, 'no script executed')
  const checkIds = [
    'hgCovSmokeOut', 'hgCovScheduleOut', 'hgCovRecipesOut',
    'hgReforgeZonesOut', 'hgReforgeProposalsOut',
    'hgMeshDevicesOut', 'hgMeshLeasesOut', 'hgSlotsWorldOut',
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
  const srcPath = resolve(import.meta.dirname, 'focus11-panels.mjs')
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

  // B21 / X51 / M7: zero numeric badges, streaks, countdowns, multipliers, credits, coins, kiln timer, lost bonuses, or currency tokens
  const forbiddenUiRe = /\bstreaks?\b|streakCount|\bcountdowns?\b|\bbadges?\b|\bfomo\b|\bxp\b|\bleaderboards?\b|\btroph(?:y|ies)\b|\bachievements?\b|daily bonus|limited time|act now|don't miss|last chance|hurry|\bmultipliers?\b|patience[_ ]?multiplier|patienceMultiplier|\b(?:patience\s+)?credits?\b|patienceCredits|\bcoins?\b|\bkiln[_ -]?timers?\b|kilnTimer|\blost[_ ]?bonus\b|lostBonus|\bbonus[_ ]?lost\b|\bforfeit(?:ed)?\s+(?:bonus|reward|progress)\b|\binterruption[_ ]?penalt(?:y|ies)\b|interruptionPenalty|(?:reward|bonus|earn(?:ed)?|spend|spent|balance|collect(?:ed)?|award(?:ed)?|patience|game|play|virtual)(?:\s+[\d,]+)?\s+tokens?\b|\btokens?\s+(?:earned|spent|balance|reward|shop|store|wallet|price|cost)\b/i

  // Self-test: W4-5 hardened regex catches §3 plan terms (including plurals/camelCase/snake_case/hyphens/comma-numbers) and allows legitimate auth/model tokens.
  for (const bad of ['Patience multiplier 2.5x', 'multipliers', 'patience_multiplier', 'patienceMultiplier', 'Patience credits', 'patienceCredits', 'Kiln Timer', 'kilnTimer', 'kiln-timer', 'earn tokens', 'earned 5 tokens', 'earn 1,000 tokens', '100 coins', 'lost bonus', 'lostBonus', 'bonus lost', 'bonus_lost', 'interruption penalty', 'interruptionPenalty', 'streaks', 'streakCount', 'badges']) {
    assert.ok(forbiddenUiRe.test(bad), 'forbidden X51/B21 regex must catch: ' + bad)
  }
  for (const ok of ['X-HG-Token', 'session token', 'lease_token', 'model token budget', 'prompt tokens', 'max_tokens']) {
    assert.ok(!forbiddenUiRe.test(ok), 'forbidden X51/B21 regex must allow: ' + ok)
  }

  assert.ok(!forbiddenUiRe.test(src), 'zero B21/X51/M7 forbidden words in focus11-panels.mjs source')

  const api = { coordinator: { isLive: () => false } }
  const allRendered = [
    ...buildCoveragePanel(api).panel(),
    ...buildReforgePanel(api).panel(),
    ...buildMeshPanel(api).panel(),
  ].map(collectText).join(' ')
  assert.ok(!forbiddenUiRe.test(allRendered), 'zero B21/X51/M7 forbidden words in rendered panels')
})
