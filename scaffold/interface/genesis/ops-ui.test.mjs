// Wave 4 — Local P0 Ops Panel UI unit tests (XSS safety, offline integrity, X51/B21 policy).
// Run: node --test scaffold/interface/genesis/ops-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { buildOpsPanel, createOpsPanel } from './ops-panels.mjs'
import {names} from './genie/pages.mjs'

const elements = {}
function makeElement(tag = 'div') {
  const node = {
    nodeType: 1,
    tagName: String(tag).toUpperCase(),
    className: '',
    textContent: '',
    _children: [],
    attributes: {},
    onclick: null,
    get children() {
      // Array-like HTMLCollection stub (intentionally lacks Array.prototype.find).
      const col = { length: node._children.length }
      for (let i = 0; i < node._children.length; i++) col[i] = node._children[i]
      return col
    },
    querySelector(sel) {
      const want = String(sel ?? '').toUpperCase()
      for (const ch of node._children) {
        if (ch?.tagName === want) return ch
        const nested = typeof ch?.querySelector === 'function' ? ch.querySelector(sel) : null
        if (nested) return nested
      }
      return null
    },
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

function collectTags(node, acc = []) {
  if (!node || typeof node !== 'object') return acc
  if (node.tagName) acc.push(node.tagName)
  for (const ch of (node._children || [])) collectTags(ch, acc)
  return acc
}

test('ops panel exports, offline behavior, XSS safety, month display, reset(), and HOLD visibility', async () => {
  assert.equal(createOpsPanel, buildOpsPanel)
  const evil = '<script>globalThis.__opsXss=1</script><img src=x onerror=alert(1)>'
  const api = {
    coordinator: {
      isLive: () => true,
      getOpsStatus: async () => ({
        ok: true,
        data_class: 'P0',
        month: '2026-12',
        envelopes: [{ envelope_id: evil, name: evil, month: '2026-12', monthly_cap_cents: 50000, net_cents: -12345, remaining_cents: 37655 }],
        counts: { contacts: 3, workouts: 2 },
        external_apps: [{ app: evil, licence: evil, pin: 'PINNED_NOT_PULLED', port: '127.0.0.1:18610', legal: 'HOLD (D13)' }],
      }),
    },
  }
  const inst = buildOpsPanel(api)
  inst.panel()
  const initialHold = collectText(document.getElementById('hgOpsHoldOut'))
  assert.ok(initialHold.includes('PINNED_NOT_PULLED') && initialHold.includes('REJECTED_DUPLICATE') && initialHold.includes('HOLD (D13 counsel)'))
  await document.getElementById('hgOpsRefreshBtn').click()
  assert.equal(globalThis.__opsXss, undefined)
  const finTxt = collectText(document.getElementById('hgOpsFinanceOut'))
  assert.ok(finTxt.includes('$500.00') && finTxt.includes('$376.55') && finTxt.includes('2026-12') && finTxt.includes(evil))
  assert.ok(collectText(document.getElementById('hgOpsPersonalOut')).includes('Contacts: 3'))
  const refreshedHold = collectText(document.getElementById('hgOpsHoldOut'))
  assert.ok(refreshedHold.includes('127.0.0.1:18610') && refreshedHold.includes('PINNED_NOT_PULLED') && refreshedHold.includes(evil))
  for (const id of ['hgOpsFinanceOut', 'hgOpsPersonalOut', 'hgOpsHoldOut']) {
    for (const tag of collectTags(document.getElementById(id))) {
      assert.ok(!new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A']).has(tag), 'unsafe tag: ' + tag)
    }
  }
  // Profile/guest switch reset() clears rendered P0 values.
  inst.reset('profile switched')
  assert.ok(!collectText(document.getElementById('hgOpsFinanceOut')).includes('$376.55'))
  assert.ok(!collectText(document.getElementById('hgOpsPersonalOut')).includes('Contacts: 3'))
})

test('R2-I2 & Minor 6: stale async reply/error dropped after reset(), and local YYYY-MM month passed', async () => {
  const seenMonths = []
  let resolveLate = null
  let rejectLate = null
  let callNum = 0
  const api = {
    coordinator: {
      isLive: () => true,
      getOpsStatus: (month) => {
        seenMonths.push(month)
        callNum++
        if (callNum === 1) return new Promise((res) => { resolveLate = res })
        return new Promise((_res, rej) => { rejectLate = rej })
      },
    },
  }
  const inst = buildOpsPanel(api)
  inst.panel()
  assert.match(document.getElementById('hgOpsMonthInput').value, /^\d{4}-\d{2}$/)
  document.getElementById('hgOpsMonthInput').value = '2026-11'

  const p1 = document.getElementById('hgOpsRefreshBtn').click()
  inst.reset('guest')
  resolveLate({
    ok: true,
    month: '2026-11',
    envelopes: [{ envelope_id: 'rent', name: 'PROFILE-A-RENT', month: '2026-11', monthly_cap_cents: 100000, net_cents: -100000, remaining_cents: 0 }],
    counts: { contacts: 7, workouts: 3 },
  })
  await p1
  assert.equal(seenMonths[0], '2026-11')
  assert.ok(!collectText(document.getElementById('hgOpsFinanceOut')).includes('PROFILE-A-RENT'))
  assert.ok(!collectText(document.getElementById('hgOpsPersonalOut')).includes('Contacts: 7'))

  // Late rejection after reset() must not render a stale error message either.
  const p2 = document.getElementById('hgOpsRefreshBtn').click()
  inst.dispose()
  rejectLate(new Error('STALE-ERROR-TEXT'))
  await p2
  assert.ok(!collectText(document.getElementById('hgOpsStatus')).includes('STALE-ERROR-TEXT'))
})

test('ops-panels.mjs wired & reachable in places.mjs/main.mjs/coordinator-client.mjs, offline-clean, zero X51/B21 forbidden words', () => {
  const src = readFileSync(resolve(import.meta.dirname, 'ops-panels.mjs'), 'utf8')
  const places = readFileSync(resolve(import.meta.dirname, 'places.mjs'), 'utf8')
  const main = readFileSync(resolve(import.meta.dirname, 'main.mjs'), 'utf8')
  const client = readFileSync(resolve(import.meta.dirname, 'coordinator-client.mjs'), 'utf8')
  assert.ok(places.includes("import {createOpsPanel} from './ops-panels.mjs'"))
  assert.equal(names.ops, 'Local P0 Ops')
  assert.ok(places.includes('ops:createOpsPanel(api)'))
  assert.ok(places.includes("link('ops')"), 'R2-I1: Settings row links to ops panel')
  assert.ok(main.includes('ops:1'), 'R2-I1: typed command allowlist includes ops')
  assert.ok(client.includes("getOpsStatus:") && client.includes('/api/ops/status'))
  assert.ok(client.includes("playWorkPiece:") && client.includes('/api/play/work-piece'))

  assert.ok(!src.includes('_children'), 'R3-B1: production code must use standard DOM APIs, not _children')
  assert.ok(src.startsWith('// Charter:') && src.includes('DATA_CLASS_MAX = P0'))
  const imports = [...src.matchAll(/^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'])
  assert.ok(!/\.innerHTML\b|\.outerHTML\b|insertAdjacentHTML\b|document\.write\b|\beval\s*\(|\bnew\s+Function\b|\bfetch\s*\(|XMLHttpRequest|WebSocket/i.test(src))
  assert.ok(!/(?:https?|wss?):\/\//i.test(src))
  const forbiddenUiRe = /\bstreaks?\b|streakCount|\bcountdowns?\b|\bbadges?\b|\bfomo\b|\bxp\b|\bleaderboards?\b|\btroph(?:y|ies)\b|\bachievements?\b|daily bonus|limited time|act now|don't miss|last chance|hurry|\bmultipliers?\b|patience[_ ]?multiplier|patienceMultiplier|\b(?:patience\s+)?credits?\b|patienceCredits|\bcoins?\b|\bkiln[_ -]?timers?\b|kilnTimer|\blost[_ ]?bonus\b|lostBonus|\bbonus[_ ]?lost\b|\bforfeit(?:ed)?\s+(?:bonus|reward|progress)\b|\binterruption[_ ]?penalt(?:y|ies)\b|interruptionPenalty|(?:reward|bonus|earn(?:ed)?|spend|spent|balance|collect(?:ed)?|award(?:ed)?|patience|game|play|virtual)(?:\s+[\d,]+)?\s+tokens?\b|\btokens?\s+(?:earned|spent|balance|reward|shop|store|wallet|price|cost)\b/i
  for (const bad of ['multipliers', 'patience_multiplier', 'patienceMultiplier', 'patienceCredits', 'lostBonus', 'bonus_lost', 'interruptionPenalty', 'streakCount', 'kiln-timer', 'earn 1,000 tokens', 'streaks', 'badges', 'earned 5 tokens', 'kilnTimer', 'bonus lost']) {
    assert.ok(forbiddenUiRe.test(bad), 'must catch: ' + bad)
  }
  assert.ok(!forbiddenUiRe.test(src), 'zero X51/B21 forbidden words in ops-panels.mjs')
})
