// Wave 1 — Hearth Ledger UI unit tests (XSS safety, locked vault, partial failure, confirm, precision, reset).
// Run: node --test scaffold/interface/genesis/hearth-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildHearthPanel, createHearthPanel } from './hearth-panels.mjs'

const elements = {}
function makeElement(tag = 'div') {
  const node = {
    nodeType: 1,
    tagName: String(tag).toUpperCase(),
    className: '',
    textContent: '',
    value: '',
    disabled: false,
    _children: [],
    attributes: {},
    onclick: null,
    setAttribute(k, v) { this.attributes[k] = String(v) },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null },
    append(...kids) {
      for (const k of kids) {
        if (k && typeof k === 'object' && typeof k.nodeType === 'number') {
          node._children.push(k)
          node.textContent = node.textContent ? node.textContent + ' ' + k.textContent : k.textContent
        } else {
          const t = String(k ?? '')
          node.textContent = node.textContent ? node.textContent + ' ' + t : t
        }
      }
    },
    replaceChildren(...kids) {
      node._children = []
      node.textContent = ''
      node.append(...kids)
    },
    click() { return node.onclick?.() },
  }
  Object.defineProperty(node, 'innerHTML', {
    get() { return '' },
    set() { throw new Error('XSS violation: innerHTML forbidden') },
    configurable: true,
  })
  Object.defineProperty(node, 'id', {
    set(v) { elements[v] = node; node._id = v },
    get() { return node._id },
    configurable: true,
  })
  return node
}
globalThis.document = {
  createElement: (tag) => makeElement(tag),
  getElementById: (id) => (elements[id] ??= makeElement('div')),
}

function collectText(node) {
  if (!node || typeof node !== 'object') return ''
  if (!node._children?.length) return String(node.textContent || '')
  return node._children.map(collectText).join(' ')
}

function findButtonsByText(node, label, out = []) {
  if (!node || typeof node !== 'object') return out
  if (node.tagName === 'BUTTON' && node.textContent === label) out.push(node)
  for (const child of node._children || []) findButtonsByText(child, label, out)
  return out
}

test('hearth panel XSS safety, calm toggle, encrypted notes save, delete confirm, and reset()', async () => {
  assert.equal(createHearthPanel, buildHearthPanel)
  const evil = '<script>globalThis.__hearthXss=1</script><img src=x onerror=alert(1)>'
  const saved = []
  const deleted = []
  const state = { calm: false, motion: 'auto', contrast: false, size: 1, devMode: false }
  const api = {
    state,
    refresh: () => {},
    coordinator: {
      isLive: () => true,
      getHearthLedger: async () => ({
        spend_ledger: { verified: true, total_usd: 0.0015 },
        provenance_latest: { why_plain: evil },
        digest_pending_count: 2,
        ops_summary: { month: '2026-12', envelope_count: 1, contacts: 3, workouts: 4 },
      }),
      getHearthNotes: async () => ({ encrypted: true, notes: [{ name: 'daily.md', content: evil }] }),
      saveHearthNote: async (n, c) => { saved.push([n, c]); return { name: n, encrypted: true } },
      deleteHearthNote: async (n) => { deleted.push(n); return { deleted: true } },
      getHearthModules: async () => ({
        c_free_gb: null,
        c_floor_gb: 25,
        c_floor_ok: null,
        modules: [{ id: 'localai', label: 'LocalAI', port: '127.0.0.1:18710', status: 'PINNED_NOT_PULLED', license_policy: 'MIT' }],
      }),
    },
  }
  const inst = buildHearthPanel(api)
  inst.panel()
  assert.equal(document.getElementById('hgHearthSaveNoteBtn').disabled, true)
  await document.getElementById('hgHearthRefreshBtn').click()
  assert.equal(globalThis.__hearthXss, undefined)
  assert.equal(document.getElementById('hgHearthSaveNoteBtn').disabled, false)
  const ledText = collectText(document.getElementById('hgHearthLedgerOut'))
  assert.ok(ledText.includes('Chain verified: Yes'))
  assert.ok(ledText.includes('$0.0015'))
  assert.ok(ledText.includes(evil))
  assert.ok(collectText(document.getElementById('hgHearthNotesListOut')).includes('Encrypted at rest'))
  assert.ok(collectText(document.getElementById('hgHearthModulesOut')).includes('N/A (non-Windows)'))

  // M4: Delete respects confirm().
  const origConfirm = globalThis.confirm
  try {
    globalThis.confirm = () => false
    await findButtonsByText(document.getElementById('hgHearthNotesListOut'), 'Delete')[0].click()
    assert.deepEqual(deleted, [])
    globalThis.confirm = () => true
    await findButtonsByText(document.getElementById('hgHearthNotesListOut'), 'Delete')[0].click()
    assert.deepEqual(deleted, ['daily.md'])
  } finally {
    globalThis.confirm = origConfirm
  }

  document.getElementById('hgHearthCalmBtn').click()
  assert.equal(state.calm, true)

  document.getElementById('hgHearthNoteName').value = 'new.md'
  document.getElementById('hgHearthNoteBody').value = 'private'
  await document.getElementById('hgHearthSaveNoteBtn').click()
  assert.deepEqual(saved, [['new.md', 'private']])

  inst.reset('guest')
  assert.equal(document.getElementById('hgHearthNoteName').value, 'hearth-note.md')
  assert.equal(document.getElementById('hgHearthNoteBody').value, '')
  assert.equal(document.getElementById('hgHearthSaveNoteBtn').disabled, true)
  assert.ok(!collectText(document.getElementById('hgHearthLedgerOut')).includes('Chain verified: Yes'))
})

test('hearth panel handles locked vault, null spend, and partial refresh failure', async () => {
  const api = {
    coordinator: {
      isLive: () => true,
      getHearthLedger: async () => ({
        spend_ledger: { verified: false, total_usd: null },
        provenance_latest: null,
        digest_pending_count: 0,
        ops_summary: { month: '2026-12', envelope_count: 0, contacts: 0, workouts: 0 },
      }),
      getHearthNotes: async () => ({ encrypted: false, notes: [] }),
      getHearthModules: async () => { throw new Error('disk probe failed') },
    },
  }
  const inst = buildHearthPanel(api)
  inst.panel()
  await document.getElementById('hgHearthRefreshBtn').click()
  assert.ok(collectText(document.getElementById('hgHearthLedgerOut')).includes('Total USD: Unknown'))
  assert.equal(document.getElementById('hgHearthSaveNoteBtn').disabled, true)
  assert.ok(collectText(document.getElementById('hgHearthNotesListOut')).includes('Vault locked'))
  assert.ok(collectText(document.getElementById('hgHearthModulesOut')).includes('disk probe failed'))
})

test('hearth panel formats small and exact dollar totals without dropping digits', async () => {
  const cases = [
    [0, '$0.00'],
    [0.0015, '$0.0015'],
    [0.00001, '$0.00001'],
    [0.1234, '$0.1234'],
    [1.2345, '$1.2345'],
    [0.000125, '$0.000125'],
  ]
  for (const [val, want] of cases) {
    const api = {
      coordinator: {
        isLive: () => true,
        getHearthLedger: async () => ({
          spend_ledger: { verified: true, total_usd: val },
          provenance_latest: null,
          digest_pending_count: 0,
          ops_summary: { month: '2026-12', envelope_count: 0, contacts: 0, workouts: 0 },
        }),
        getHearthNotes: async () => ({ encrypted: false, notes: [] }),
        getHearthModules: async () => ({ c_free_gb: 37, c_floor_gb: 25, c_floor_ok: true, modules: [] }),
      },
    }
    const inst = buildHearthPanel(api)
    inst.panel()
    await document.getElementById('hgHearthRefreshBtn').click()
    assert.ok(
      collectText(document.getElementById('hgHearthLedgerOut')).includes('Total USD: ' + want),
      `expected ${want} for ${val}`,
    )
  }
})

test('hearth panel drops stale async replies after reset()', async () => {
  let resolveLate = null
  const api = {
    coordinator: {
      isLive: () => true,
      getHearthLedger: () => new Promise((res) => { resolveLate = res }),
      getHearthNotes: async () => ({ encrypted: true, notes: [] }),
      getHearthModules: async () => ({ c_free_gb: 38.64, c_floor_gb: 25, c_floor_ok: true, modules: [] }),
    },
  }
  const inst = buildHearthPanel(api)
  inst.panel()
  const p = document.getElementById('hgHearthRefreshBtn').click()
  inst.reset('profile switched')
  resolveLate({ spend_ledger: { verified: true, total_usd: 0 }, provenance_latest: { why_plain: 'LEAK' } })
  await p
  assert.ok(!collectText(document.getElementById('hgHearthLedgerOut')).includes('LEAK'))
})
