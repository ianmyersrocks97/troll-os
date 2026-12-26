// Sovereign Harness panel UI tests. Node-only: minimal DOM stub, no network, no coordinator.
// Run: node --test scaffold/interface/genesis/harness-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {names} from './genie/pages.mjs'

const elements = {}
function textOf(k) {
  if (k == null) return ''
  if (typeof k === 'string') return k
  if (typeof k.textContent === 'string') return k.textContent
  return String(k)
}
function makeElement(tag = 'div') {
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), style: {}, className: '', textContent: '',
    children: [], _children: [], onclick: null, value: '', disabled: false, isConnected: true, attributes: {},
    setAttribute(k, v) { this.attributes[k] = String(v) },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null },
    insertAdjacentHTML() { throw new Error('XSS violation: insertAdjacentHTML is forbidden') },
    querySelector(sel) {
      const m = /^\[([a-z0-9_-]+)=["']?([^"'\]]+)["']?\]$/i.exec(sel)
      let found = null
      const walk = (n) => { for (const ch of n._children || []) { if (!found && m && ch.getAttribute(m[1]) === m[2]) found = ch; walk(ch) } }
      walk(this)
      return found
    },
    addEventListener() {}, focus() {},
  }
  for (const sink of ['innerHTML', 'outerHTML']) {
    Object.defineProperty(node, sink, {
      get() { return '' },
      set() { throw new Error('XSS violation: ' + sink + ' assignment is forbidden') },
      configurable: true,
    })
  }
  node.append = (...kids) => kids.forEach((k) => {
    if (k && typeof k === 'object' && typeof k.nodeType === 'number') { node._children.push(k); node.children.push(k) }
    const t = textOf(k)
    node.textContent = node.textContent ? node.textContent + ' ' + t : t
  })
  node.replaceChildren = (...kids) => { node._children = []; node.children = []; node.textContent = ''; node.append(...kids) }
  node.click = () => (node.onclick ? node.onclick() : undefined)
  Object.defineProperty(node, 'id', { set(v) { elements[v] = node; node._id = v }, get() { return node._id }, configurable: true })
  return node
}
globalThis.document = {
  createElement: (tag) => makeElement(tag),
  getElementById(id) { if (!(id in elements)) elements[id] = makeElement('div'); return elements[id] },
}

const mod = await import('./harness-panel.mjs')
const { createHarnessPanel, HARNESS_DEMO, verifierVerdict, gatewayVerdict } = mod
const byId = (id) => document.getElementById(id)
function collectText(node) {
  if (!node || typeof node !== 'object') return ''
  if (!node._children || !node._children.length) return String(node.textContent || '')
  return node._children.map(collectText).join(' ')
}
function collectTags(node, acc = []) {
  if (node?.tagName) acc.push(node.tagName)
  for (const ch of node?._children || []) collectTags(ch, acc)
  return acc
}

const LIVE = {
  schema: 'hive.sovereign_harness.status/v1', source: 'live', paid_usd: 0,
  profile: { listen: '127.0.0.1:8787', local_fallback: 'http://127.0.0.1:8080', local_fallback_model: 'local-second', remote_egress: false },
  gateway: { status: 'unreachable', url: 'http://127.0.0.1:8787', detail: 'URLError' },
  audit: { status: 'ALERT', records: 40, counts: { refusal: 3, sticky_fallback: 0, model_mismatch: 2 },
    recent: [{ route: 'hive-router', findings: ['model_mismatch'], request_model: 'local-second', response_model: 'other-model', local_fallback: null }] },
  verifier: { status: 'FAIL', failed_checks: ['hidden_index_flags', 'junit_report'], checks: 6, junit_executed: 0, head: 'abcdef0123456789' },
}

test('exports, offline demo render with honest labels and data attributes', () => {
  assert.deepEqual(Object.keys(mod).sort(), ['HARNESS_DEMO', 'createHarnessPanel', 'gatewayVerdict', 'verifierVerdict'])
  assert.ok(Object.isFrozen(HARNESS_DEMO))
  const [section] = createHarnessPanel({}).panel()
  assert.equal(section.id, 'hg-harness')
  assert.equal(section.getAttribute('aria-label'), 'Sovereign Harness status')
  const text = collectText(section)
  assert.ok(text.includes('127.0.0.1:8787') && text.includes('127.0.0.1:8080') && text.includes('$0'))
  assert.equal(byId('hgHarnessSource').getAttribute('data-source'), 'demo')
  assert.ok(byId('hgHarnessSource').textContent.includes('nothing below is a real result'))
  assert.equal(byId('hgHarnessGateway').getAttribute('data-gateway-status'), 'ok')
  assert.equal(byId('hgHarnessAudit').getAttribute('data-audit-status'), 'findings')
  assert.equal(byId('hgHarnessVerifier').getAttribute('data-verifier-status'), 'NOT_RUN')
  const out = collectText(byId('hgHarnessOut'))
  for (const s of ['Gateway health · ok (demo)', 'Refusal: 1', 'Sticky fallback: 1', 'Model mismatch: 1', 'Frozen-snapshot verifier · NOT_RUN (demo)', 'offline']) {
    assert.ok(out.includes(s), 'missing ' + s + ' in ' + out)
  }
})

test('live refresh shows gateway health, audit counts and a FAIL verdict with failed checks', async () => {
  let calls = 0
  const api = { coordinator: { isLive: () => true, sovereignHarnessStatus: async () => { calls++; return LIVE } } }
  createHarnessPanel(api).panel()
  assert.equal(calls, 0, 'no call before the user presses Refresh (zero idle work)')
  assert.ok(collectText(byId('hgHarnessOut')).includes('Not loaded yet'))
  await byId('hgHarnessRefresh').click()
  assert.equal(calls, 1)
  assert.equal(byId('hgHarnessSource').getAttribute('data-source'), 'live')
  const out = collectText(byId('hgHarnessOut'))
  assert.ok(out.includes('Gateway health · unreachable') && !out.includes('(demo)'))
  assert.ok(out.includes('llama-swap and Strata keep serving without it'))
  assert.ok(out.includes('Refusal: 3') && out.includes('Sticky fallback: 0') && out.includes('Model mismatch: 2'))
  assert.ok(out.includes('hive-router: model_mismatch · local-second → other-model'))
  assert.ok(out.includes('Frozen-snapshot verifier · FAIL') && out.includes('Failed checks: hidden_index_flags, junit_report'))
  assert.ok(out.includes('HEAD: abcdef012345') && out.includes('parked'))
  assert.equal(byId('hgHarnessVerifier').getAttribute('data-verifier-status'), 'FAIL')
  assert.equal(byId('hgHarnessGateway').getAttribute('data-gateway-status'), 'unreachable')
})

test('verdicts are never fabricated: only exact PASS / FAIL render, else NOT_RUN', async () => {
  for (const s of ['passed', 'ok', 'Pass', '', null, undefined, 1]) assert.equal(verifierVerdict({ status: s }), 'NOT_RUN')
  assert.equal(verifierVerdict(null), 'NOT_RUN')
  assert.equal(verifierVerdict({ status: 'PASS' }), 'PASS')
  assert.equal(gatewayVerdict({ status: 'healthy' }), 'unknown')
  const api = { coordinator: { isLive: () => true, sovereignHarnessStatus: async () => ({ verifier: { status: 'passed' }, audit: { status: 'NOT_RUN' }, gateway: {} }) } }
  createHarnessPanel(api).panel()
  await byId('hgHarnessRefresh').click()
  assert.equal(byId('hgHarnessVerifier').getAttribute('data-verifier-status'), 'NOT_RUN')
  assert.equal(byId('hgHarnessAudit').getAttribute('data-audit-status'), 'NOT_RUN')
  assert.ok(collectText(byId('hgHarnessOut')).includes('No verifier receipt yet.'))
})

test('coordinator failure or missing method falls back to labelled demo data', async () => {
  const failing = { coordinator: { isLive: () => true, sovereignHarnessStatus: async () => { throw new Error('HTTP 502') } } }
  createHarnessPanel(failing).panel()
  await byId('hgHarnessRefresh').click()
  assert.equal(byId('hgHarnessSource').getAttribute('data-source'), 'demo')
  assert.ok(byId('hgHarnessSource').textContent.includes('Coordinator call failed: HTTP 502'))
  createHarnessPanel({ coordinator: { isLive: () => true } }).panel()
  await byId('hgHarnessRefresh').click()
  assert.equal(byId('hgHarnessSource').getAttribute('data-source'), 'demo')
  createHarnessPanel({ coordinator: { isLive: () => false, sovereignHarnessStatus: async () => LIVE } }).panel()
  await byId('hgHarnessRefresh').click()
  assert.equal(byId('hgHarnessSource').getAttribute('data-source'), 'demo')
})

test('XSS safety: markup in live data renders as literal text', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__hx=1</script>'
  const api = { coordinator: { isLive: () => true, sovereignHarnessStatus: async () => ({
    gateway: { status: 'error', url: evil, detail: evil, routes: [evil] },
    audit: { status: 'ALERT', counts: { refusal: 1 }, recent: [{ route: evil, findings: [evil] }] },
    verifier: { status: 'FAIL', failed_checks: [evil], reason: evil } }) } }
  createHarnessPanel(api).panel()
  await byId('hgHarnessRefresh').click()
  assert.equal(globalThis.__hx, undefined)
  assert.ok(collectText(byId('hgHarnessOut')).includes(evil))
  const bad = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const tag of collectTags(byId('hgHarnessOut'))) assert.ok(!bad.has(tag), tag)
})

test('static policy and wiring: controls-only import, no sinks/fetch/URLs/timers, places + client wired', () => {
  const here = import.meta.dirname
  const src = readFileSync(resolve(here, 'harness-panel.mjs'), 'utf8')
  const imports = [...src.matchAll(/^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'])
  assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\s*\(|new\s+Function/.test(src))
  assert.ok(!/\bfetch\s*\(|XMLHttpRequest|WebSocket/.test(src))
  assert.ok(!/(?:https?|wss?):\/\//i.test(src), 'no raw URLs')
  assert.ok(!/\bsetTimeout\s*\(|\bsetInterval\s*\(|requestAnimationFrame\s*\(|\.animate\s*\(/.test(src))
  assert.ok(!/\bstreak\b|\bbadge\b|\bcountdown\b|\bleaderboard\b|\btrophy\b|agpl|affero/i.test(src))
  assert.ok(src.split('\n').length < 500)
  const places = readFileSync(resolve(here, 'places.mjs'), 'utf8')
  assert.ok(places.includes("import {createHarnessPanel} from './harness-panel.mjs'"))
  assert.equal(names.harness, 'Sovereign Harness')
  assert.ok(places.includes("if(key==='harness')return harnessPanel.panel()"))
  assert.ok(places.includes("link('harness')"))
  const client = readFileSync(resolve(here, 'coordinator-client.mjs'), 'utf8')
  assert.ok(client.includes("sovereignHarnessStatus: () => req('/api/sovereign-harness/status')"))
})

test('offline never renders a verifier PASS, even if demo data or a stale payload says PASS', async () => {
  assert.equal(HARNESS_DEMO.verifier.status, 'NOT_RUN')
  createHarnessPanel({}).panel()
  assert.ok(!collectText(byId('hgHarnessOut')).includes('verifier · PASS'))
  const api = { coordinator: { isLive: () => true, sovereignHarnessStatus: async () => { throw new Error('down') } } }
  createHarnessPanel(api).panel()
  await byId('hgHarnessRefresh').click()
  assert.equal(byId('hgHarnessSource').getAttribute('data-source'), 'demo')
  assert.equal(byId('hgHarnessVerifier').getAttribute('data-verifier-status'), 'NOT_RUN')
  assert.ok(!collectText(byId('hgHarnessOut')).includes('verifier · PASS'))
  const offline = { coordinator: { isLive: () => false, sovereignHarnessStatus: async () => ({ verifier: { status: 'PASS' } }) } }
  createHarnessPanel(offline).panel()
  assert.equal(byId('hgHarnessVerifier').getAttribute('data-verifier-status'), 'NOT_RUN')
})
