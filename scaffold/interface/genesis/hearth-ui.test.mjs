// Wave 1 — Hearth Ledger UI unit tests (XSS safety, Calm toggle, encrypted notes, modules, reset/stale drop).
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

test('hearth panel XSS safety, calm toggle, encrypted notes save, modules, and reset()', async () => {
  assert.equal(createHearthPanel, buildHearthPanel)
  const evil = '<script>globalThis.__hearthXss=1</script><img src=x onerror=alert(1)>'
  const saved = []
  const state = { calm: false, motion: 'auto', contrast: false, size: 1, devMode: false }
  const api = {
    state,
    refresh: () => {},
    coordinator: {
      isLive: () => true,
      getHearthLedger: async () => ({
        spend_ledger: { verified: true, total_usd: 0 },
        provenance_latest: { why_plain: evil },
        digest_pending_count: 2,
        ops_summary: { month: '2026-12', envelope_count: 1, contacts: 3, workouts: 4 },
      }),
      getHearthNotes: async () => ({ encrypted: true, notes: [{ name: 'daily.md', content: evil }] }),
      saveHearthNote: async (n, c) => { saved.push([n, c]); return { name: n, encrypted: true } },
      deleteHearthNote: async () => ({ deleted: true }),
      getHearthModules: async () => ({
        c_free_gb: 38.64,
        c_floor_gb: 25,
        c_floor_ok: true,
        modules: [{ id: 'localai', label: 'LocalAI', port: '127.0.0.1:18710', status: 'PINNED_NOT_PULLED', license_policy: 'MIT' }],
      }),
    },
  }
  const inst = buildHearthPanel(api)
  inst.panel()
  await document.getElementById('hgHearthRefreshBtn').click()
  assert.equal(globalThis.__hearthXss, undefined)
  assert.ok(collectText(document.getElementById('hgHearthLedgerOut')).includes('Chain verified: Yes'))
  assert.ok(collectText(document.getElementById('hgHearthLedgerOut')).includes(evil))
  assert.ok(collectText(document.getElementById('hgHearthNotesListOut')).includes('Encrypted at rest'))
  assert.ok(collectText(document.getElementById('hgHearthModulesOut')).includes('Owner floor: 25 GB'))

  document.getElementById('hgHearthCalmBtn').click()
  assert.equal(state.calm, true)

  document.getElementById('hgHearthNoteName').value = 'new.md'
  document.getElementById('hgHearthNoteBody').value = 'private'
  await document.getElementById('hgHearthSaveNoteBtn').click()
  assert.deepEqual(saved, [['new.md', 'private']])

  inst.reset('guest')
  assert.equal(document.getElementById('hgHearthNoteBody').value, '')
  assert.ok(!collectText(document.getElementById('hgHearthLedgerOut')).includes('Chain verified: Yes'))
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
