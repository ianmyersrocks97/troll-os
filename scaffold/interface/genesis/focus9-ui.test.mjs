// Focus 9 — Inspect Layer (B22), Weekly Report (B18), User Routing Override (B11),
// 30-Day Holding/Oblivion Drawer (DEC-28) & 16 GB VRAM Fit-Trial Model Seats (§5.1) UI unit tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus9-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  createInspectPanel,
  createHoldingPanel,
  createModelSeatsPanel,
} from './focus9-panels.mjs'

// ---- Minimal DOM stub (matching stage6-ui.test.mjs with innerHTML XSS trap) ----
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

test('all required Focus 9 section and control element IDs exist', () => {
  const api = { coordinator: { isLive: () => false } }
  const iNodes = createInspectPanel(api).panel()
  const hNodes = createHoldingPanel(api).panel()
  const mNodes = createModelSeatsPanel(api).panel()

  assert.equal(iNodes.length, 1)
  assert.equal(iNodes[0].id, 'f9-inspect')
  assert.equal(hNodes.length, 1)
  assert.equal(hNodes[0].id, 'f9-holding')
  assert.equal(mNodes.length, 1)
  assert.equal(mNodes[0].id, 'f9-models')

  const ids = [
    'f9-inspect',
    'hgInspectToggleBtn', 'hgInspectDetail',
    'hgWeeklyReportBtn', 'hgWeeklyReportOut', 'hgWeeklySpeakBtn',
    'hgOverrideKeyInput', 'hgOverrideModeSelect',
    'hgOverrideApplyBtn', 'hgOverrideUndoBtn', 'hgOverrideStatus', 'hgShadowSummary',
    'f9-holding',
    'hgHoldingRefreshBtn', 'hgHoldingList', 'hgHoldingStatus',
    'hgHoldItemInput', 'hgHoldReasonInput', 'hgHoldBtn',
    'hgOblivionItemSelect', 'hgOblivionConfirmInput', 'hgOblivionConfirmBtn',
    'f9-models',
    'hgModelSeatsRefreshBtn', 'hgModelSeatsTable', 'hgModelSeatsVram',
  ]
  for (const id of ids) {
    assert.ok(Object.prototype.hasOwnProperty.call(elements, id), 'has element ' + id)
  }

  // Override mode select options match spec exactly
  const modeOpts = document.getElementById('hgOverrideModeSelect')._children.map((o) => o.value)
  assert.deepEqual(modeOpts, ['zero-model', 'local-model', 'decline'])
})

test('B22 one-gesture inspect reveal: action_id, target, mode, cost_usd, why_spoken, shadow_prediction & D10 note', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      v4RouteWhy: async () => {
        calls.push('v4RouteWhy')
        return {
          ok: true,
          why_spoken: 'I answered with the built-in clock skill, so no model ran and it cost nothing.',
          last_entry: {
            action_id: 'act-9001',
            target: 'clock_skill',
            mode: 'zero-model',
            cost_usd: 0.0,
            why_line: 'I answered with the built-in clock skill, so no model ran and it cost nothing.',
          },
        }
      },
      v4RouterShadow: async () => {
        calls.push('v4RouterShadow')
        return {
          ok: true,
          version: 'v1',
          provenance: 'synthetic_calibration_fixture',
          shadow_log: [
            {
              action_id: 'act-9001',
              shadow_label: 'zero_model',
              shadow_confidence: 0.94,
              deterministic_mode: 'zero-model',
              disagreed: false,
            },
          ],
        }
      },
    },
  }

  createInspectPanel(api).panel()

  const toggleBtn = document.getElementById('hgInspectToggleBtn')
  const detail = document.getElementById('hgInspectDetail')
  assert.equal(detail.hidden, true, 'inspect layer starts collapsed')
  assert.equal(toggleBtn.getAttribute('aria-expanded'), 'false')

  // One gesture opens and populates details
  await toggleBtn.click()
  assert.deepEqual(calls, ['v4RouteWhy', 'v4RouterShadow'])
  assert.equal(detail.hidden, false, 'inspect layer revealed on single click')
  assert.equal(toggleBtn.getAttribute('aria-expanded'), 'true')

  const txt = collectText(detail)
  assert.ok(txt.includes('act-9001'), 'shows action_id')
  assert.ok(txt.includes('clock_skill'), 'shows target')
  assert.ok(txt.includes('zero-model'), 'shows mode')
  assert.ok(txt.includes('$0.00'), 'shows cost_usd')
  assert.ok(txt.includes('built-in clock skill'), 'shows why_spoken')
  assert.ok(txt.includes('zero_model'), 'shows shadow prediction label')
  assert.ok(txt.includes('0.94'), 'shows shadow confidence')
  assert.ok(txt.trimEnd().endsWith('End of inspect.'))

  const shadowTxt = collectText(document.getElementById('hgShadowSummary'))
  assert.ok(shadowTxt.includes('D10'), 'explicitly notes D10')
  assert.ok(/user-signed grant/i.test(shadowTxt), 'explicitly notes user-signed grant required')
  assert.ok(shadowTxt.includes('v1'), 'shows shadow artifact version')

  // Second gesture collapses cleanly without network call
  await toggleBtn.click()
  assert.equal(detail.hidden, true, 'inspect layer collapses on second click')
  assert.equal(toggleBtn.getAttribute('aria-expanded'), 'false')
  assert.equal(calls.length, 2, 'collapsing makes no extra coordinator call')
})

test('B18 weekly report render (<60s) and voiceSpeak / speakVoice invocation', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      v4EpisodesReport: async () => {
        calls.push(['v4EpisodesReport'])
        return {
          ok: true,
          b18_weekly: {
            learned: ['photo_batch_crop', 'invoice_summary'],
            now_zero_model: ['photo_batch_crop'],
            retired: ['legacy_weather_skill'],
            speech_text: 'Weekly capability report. Learned: photo_batch_crop, invoice_summary. Now running with no model: photo_batch_crop. Retired: legacy_weather_skill.',
            estimated_seconds: 12.5,
            word_count: 27,
          },
        }
      },
      voiceSpeak: async (payload) => {
        calls.push(['voiceSpeak', payload])
        return { ok: true, spoken_audio: true }
      },
    },
  }

  createInspectPanel(api).panel()

  await document.getElementById('hgWeeklyReportBtn').click()
  assert.equal(calls[0][0], 'v4EpisodesReport')
  const out = collectText(document.getElementById('hgWeeklyReportOut'))
  assert.ok(out.includes('photo_batch_crop'), 'renders learned')
  assert.ok(out.includes('invoice_summary'), 'renders learned item 2')
  assert.ok(out.includes('Now zero-model: photo_batch_crop'), 'renders now_zero_model')
  assert.ok(out.includes('Retired: legacy_weather_skill'), 'renders retired')
  assert.ok(out.includes('12.5s'), 'renders estimated_seconds')
  assert.ok(out.includes('under 60s'), 'confirms under 60s budget')

  await document.getElementById('hgWeeklySpeakBtn').click()
  assert.equal(calls[1][0], 'voiceSpeak')
  assert.ok(calls[1][1].text.includes('Weekly capability report.'))

  // Also test fallback to speakVoice when voiceSpeak is not provided
  const fallbackCalls = []
  const fallbackApi = {
    coordinator: {
      isLive: () => true,
      v4EpisodesReport: async () => ({
        learned: ['tidy_notes'],
        now_zero_model: [],
        retired: [],
        estimated_seconds: 6.0,
        speech_text: 'Weekly capability report. Learned: tidy_notes.',
      }),
      speakVoice: async (text, maxSentences) => {
        fallbackCalls.push({ text, maxSentences })
        return { ok: true }
      },
    },
  }
  createInspectPanel(fallbackApi).panel()
  await document.getElementById('hgWeeklySpeakBtn').click()
  assert.equal(fallbackCalls.length, 1, 'auto-loads and speaks via speakVoice fallback')
  assert.ok(fallbackCalls[0].text.includes('tidy_notes'))
})

test('B11 user routing override apply and undo forwarding', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      v4RouterOverride: async (payload) => {
        calls.push(['v4RouterOverride', payload])
        return { ok: true, key: payload.key, mode: payload.mode }
      },
      v4RouterOverrideUndo: async () => {
        calls.push(['v4RouterOverrideUndo'])
        return { ok: true, undone: { key: 'summarize_receipt', mode: 'decline' } }
      },
    },
  }

  createInspectPanel(api).panel()

  // Empty key refuses without calling coordinator
  document.getElementById('hgOverrideKeyInput').value = '   '
  await document.getElementById('hgOverrideApplyBtn').click()
  assert.equal(calls.length, 0, 'empty key does not call coordinator')

  // Apply override
  document.getElementById('hgOverrideKeyInput').value = 'summarize_receipt'
  document.getElementById('hgOverrideModeSelect').value = 'decline'
  await document.getElementById('hgOverrideApplyBtn').click()
  assert.equal(calls[0][0], 'v4RouterOverride')
  assert.deepEqual(calls[0][1], { key: 'summarize_receipt', mode: 'decline' })
  const statusAfterApply = collectText(document.getElementById('hgOverrideStatus'))
  assert.ok(statusAfterApply.includes('summarize_receipt'))
  assert.ok(statusAfterApply.includes('decline'))

  // Undo override
  await document.getElementById('hgOverrideUndoBtn').click()
  assert.equal(calls[1][0], 'v4RouterOverrideUndo')
  const statusAfterUndo = collectText(document.getElementById('hgOverrideStatus'))
  assert.ok(statusAfterUndo.includes('Undid routing override'))
  assert.ok(statusAfterUndo.includes('summarize_receipt'))
})

test('DEC-28 holding drawer: list, hold, restore (P07/P08) and explicit CONFIRM OBLIVION guard', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      v4RetentionList: async () => {
        calls.push(['v4RetentionList'])
        return {
          ok: true,
          items: [
            {
              item_id: 'note-p07-1',
              kind: 'note',
              state: 'P07_HOLDING',
              reason: 'old meeting draft',
              hold_until_utc: 1800000000,
            },
            {
              item_id: 'note-p08-2',
              kind: 'note',
              state: 'P08_OBLIVION_QUEUE',
              reason: 'expired 30d hold',
              hold_until_utc: 1790000000,
            },
          ],
        }
      },
      v4RetentionHold: async (payload) => {
        calls.push(['v4RetentionHold', payload])
        return {
          ok: true,
          item_id: payload.item_id,
          kind: payload.kind,
          state: 'P07_HOLDING',
          reason: payload.reason,
          hold_until_utc: 1802592000,
        }
      },
      v4RetentionRestore: async (payload) => {
        calls.push(['v4RetentionRestore', payload])
        return { ok: true, item_id: payload.item_id, state: 'RESTORED' }
      },
      v4RetentionOblivion: async (payload) => {
        calls.push(['v4RetentionOblivion', payload])
        return { ok: true, item_id: payload.item_id, state: 'CONFIRMED_ERASED' }
      },
    },
  }

  createHoldingPanel(api).panel()

  // 1. Refresh list
  await document.getElementById('hgHoldingRefreshBtn').click()
  assert.equal(calls[0][0], 'v4RetentionList')
  const listEl = document.getElementById('hgHoldingList')
  const listTxt = collectText(listEl)
  assert.ok(listTxt.includes('note-p07-1'))
  assert.ok(listTxt.includes('P07_HOLDING'))
  assert.ok(listTxt.includes('old meeting draft'))
  assert.ok(listTxt.includes('note-p08-2'))
  assert.ok(listTxt.includes('P08_OBLIVION_QUEUE'))
  assert.ok(listTxt.includes('UTC'), 'displays UTC hold_until date without ticking timer')
  assert.ok(listTxt.trimEnd().endsWith('End of holding list.'))

  // P08 item auto-selected in oblivion dropdown
  assert.equal(document.getElementById('hgOblivionItemSelect').value, 'note-p08-2')

  // 2. Restore P07 item
  const restoreBtns = findButtons(listEl).filter((b) => b.getAttribute('data-action') === 'restore')
  assert.equal(restoreBtns.length, 2, 'restore button rendered for both P07 and P08 items')
  const p07Restore = restoreBtns.find((b) => b.getAttribute('data-item-id') === 'note-p07-1')
  assert.ok(p07Restore)
  await p07Restore.click()
  assert.equal(calls[1][0], 'v4RetentionRestore')
  assert.deepEqual(calls[1][1], { item_id: 'note-p07-1' })
  assert.ok(collectText(listEl).includes('RESTORED'))

  // 3. Place new item in 30-day holding
  document.getElementById('hgHoldItemInput').value = 'note-new-3'
  document.getElementById('hgHoldReasonInput').value = 'superseded'
  await document.getElementById('hgHoldBtn').click()
  assert.equal(calls[2][0], 'v4RetentionHold')
  assert.deepEqual(calls[2][1], {
    item_id: 'note-new-3',
    kind: 'note',
    payload_ref: 'note-new-3',
    reason: 'superseded',
  })
  assert.ok(collectText(listEl).includes('note-new-3'))

  // 4. Oblivion MUST refuse wrong or missing confirm phrase (never silently deletes)
  document.getElementById('hgOblivionConfirmInput').value = 'confirm oblivion'
  await document.getElementById('hgOblivionConfirmBtn').click()
  assert.equal(calls.length, 3, 'wrong-case phrase refused without calling v4RetentionOblivion')
  assert.ok(collectText(document.getElementById('hgHoldingStatus')).includes('CONFIRM OBLIVION'))

  // 5. Exact CONFIRM OBLIVION calls v4RetentionOblivion
  document.getElementById('hgOblivionConfirmInput').value = 'CONFIRM OBLIVION'
  await document.getElementById('hgOblivionConfirmBtn').click()
  assert.equal(calls[3][0], 'v4RetentionOblivion')
  assert.deepEqual(calls[3][1], { item_id: 'note-p08-2', confirm_phrase: 'CONFIRM OBLIVION' })
  assert.equal(document.getElementById('hgOblivionConfirmInput').value, '', 'confirm input cleared after erasure')
  assert.ok(collectText(listEl).includes('CONFIRMED_ERASED'))
})

test('Spec v4 §5.1 model seats table: honest NOT_RUN, blocked_unlicensed_drafter & live VRAM watermark', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      v4ModelSeats: async () => {
        calls.push('v4ModelSeats')
        return {
          ok: true,
          vram: {
            free_vram_mib: 12400,
            total_vram_mib: 16303,
            min_free_vram_mib: 2048,
            watermark_ok: true,
          },
          seats: {
            evicted_on_demand: {
              model: 'gpt-oss-20b',
              license_gate_status: 'cleared',
              policy: 'on_demand_only',
              status: 'NOT_RUN',
              reason: 'server_not_running',
            },
            overnight_dreaming: {
              model: 'Qwen3.5-4B-Q4_K_M',
              license_gate_status: 'cleared',
              night_or_idle_only: true,
              measurements: { '32k': { status: 'NOT_RUN' } },
            },
            long_context_video: {
              model: 'Qwen4-35B-A3B',
              license_gate_status: 'blocked_unlicensed_drafter',
              policy: 'blocked',
              status: 'NOT_RUN',
              reason: 'drafter_license_not_cleared',
            },
          },
        }
      },
    },
  }

  createModelSeatsPanel(api).panel()

  await document.getElementById('hgModelSeatsRefreshBtn').click()
  assert.deepEqual(calls, ['v4ModelSeats'])

  const vramTxt = collectText(document.getElementById('hgModelSeatsVram'))
  assert.ok(vramTxt.includes('VRAM watermark: OK'))
  assert.ok(vramTxt.includes('12400 MiB'))
  assert.ok(vramTxt.includes('16303 MiB'))
  assert.ok(vramTxt.includes('2048 MiB'))

  const tableEl = document.getElementById('hgModelSeatsTable')
  const tableTxt = collectText(tableEl)
  assert.ok(collectTags(tableEl).includes('TABLE'), 'renders semantic table element')
  assert.ok(tableTxt.includes('evicted_on_demand'))
  assert.ok(tableTxt.includes('gpt-oss-20b'))
  assert.ok(tableTxt.includes('on_demand_only'))
  assert.ok(tableTxt.includes('NOT_RUN'))
  assert.ok(tableTxt.includes('long_context_video'))
  assert.ok(tableTxt.includes('Qwen4-35B-A3B'))
  assert.ok(tableTxt.includes('blocked_unlicensed_drafter'))
  assert.ok(tableTxt.trimEnd().endsWith('End of model seats.'))
})

test('short timing stays separate from long contexts and does not claim missing telemetry', async () => {
  const probe = { status: 'MEASURED', completion_tokens: 16, tok_per_s: 49.09, ttft_ms: 203.3, max_tokens: 16, elapsed_ms: 325.9 }
  const record = { status: 'MEASURED', model: 'Local model', obs_off_only: true,
    measurements: { short_probe: probe, '32k': { status: 'NOT_RUN' } } }
  const coordinator = { isLive: () => true, v4ModelSeats: async () => ({
    ok: true, seats: { daily_coexistence: record }, vram: { free_mib: 2400 }, watermark_mib: 2500,
  }) }
  createModelSeatsPanel({ coordinator }).panel()
  const refresh = async () => {
    await document.getElementById('hgModelSeatsRefreshBtn').click()
    return collectText(document.getElementById('hgModelSeatsTable'))
  }
  const text = await refresh()
  assert.match(text, /Short run · 16 tokens · 49\.09 tok\/s · 203 ms to first token/)
  assert.match(text, /32k \/ 128k \/ 512k NOT_RUN/)
  assert.doesNotMatch(text, /obs_off_only/)
  assert.match(collectText(document.getElementById('hgModelSeatsVram')), /BELOW FLOOR/)
  for (const bad of [null, { ...probe, completion_tokens: 0 }, { ...probe, tok_per_s: NaN },
                     { ...probe, ttft_ms: null }, { ...probe, status: 'NOT_RUN' },
                     { ...probe, elapsed_ms: 30001 }, { ...probe, elapsed_ms: undefined },
                     { ...probe, ttft_ms: 350 }, { ...probe, tok_per_s: 500 },
                     { ...probe, max_tokens: 12 }]) {
    record.measurements.short_probe = bad
    const missing = await refresh()
    assert.match(missing, /Short run · NOT_RUN/)
    assert.doesNotMatch(missing, /tok\/s|NaN|MEASURED/)
  }
  const full = { ...probe, prompt_tokens: 32752, context_tokens: 32768, max_tokens: 16,
    ttft_ms: 1840.5, elapsed_ms: 2000, tok_per_s: 8 }
  for (const bad of [{ status: 'MEASURED', tok_per_s: 17 }, { ...full, prompt_tokens: 16 },
                     { ...full, ttft_ms: 2001 }, { ...full, elapsed_ms: 0 }, { ...full, tok_per_s: 800 }]) {
    record.measurements['32k'] = bad
    assert.match(await refresh(), /32k \/ 128k \/ 512k NOT_RUN/)
  }
  record.measurements['32k'] = full
  record.measurements['128k'] = full
  assert.match(await refresh(), /32k 8\.00 tok\/s · 1841 ms to first token · 128k NOT_RUN · 512k NOT_RUN/)
  delete record.status
  record.reason = 'C:/private/failure'
  assert.doesNotMatch(await refresh(), /tok\/s|C:\/private|cleared/)
  record.status = 'C:/private/diagnostics'
  record.license_gate_status = 'C:/private/extra'
  assert.doesNotMatch(await refresh(), /tok\/s|C:\/private|cleared/)
  assert.match(await refresh(), /unavailable/)
})

test('offline file:// dormancy, missing optional methods, and rejected calls never throw', async () => {
  // 1. Offline mode (isLive() === false)
  const offlineApi = { coordinator: { isLive: () => false } }
  createInspectPanel(offlineApi).panel()
  createHoldingPanel(offlineApi).panel()
  createModelSeatsPanel(offlineApi).panel()

  assert.ok(/offline/i.test(collectText(document.getElementById('hgWeeklyReportOut'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgHoldingList'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgModelSeatsVram'))))

  const allBtns = [
    'hgInspectToggleBtn', 'hgWeeklyReportBtn', 'hgWeeklySpeakBtn',
    'hgOverrideApplyBtn', 'hgOverrideUndoBtn',
    'hgHoldingRefreshBtn', 'hgHoldBtn', 'hgOblivionConfirmBtn',
    'hgModelSeatsRefreshBtn',
  ]
  for (const id of allBtns) {
    document.getElementById('notice').textContent = ''
    await document.getElementById(id).click()
    assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'offline notice for ' + id)
  }

  // 2. Live coordinator with missing Focus 9 methods
  const partialApi = { coordinator: { isLive: () => true } }
  createInspectPanel(partialApi).panel()
  createHoldingPanel(partialApi).panel()
  createModelSeatsPanel(partialApi).panel()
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
      v4RouteWhy: fail,
      v4RouterShadow: fail,
      v4EpisodesReport: fail,
      voiceSpeak: fail,
      v4RouterOverride: fail,
      v4RouterOverrideUndo: fail,
      v4RetentionList: fail,
      v4RetentionHold: fail,
      v4RetentionRestore: fail,
      v4RetentionOblivion: fail,
      v4ModelSeats: fail,
    },
  }
  createInspectPanel(failingApi).panel()
  createHoldingPanel(failingApi).panel()
  createModelSeatsPanel(failingApi).panel()
  document.getElementById('hgOverrideKeyInput').value = 'some_key'
  document.getElementById('hgHoldItemInput').value = 'item-1'
  for (const id of allBtns) {
    await document.getElementById(id).click()
  }
  assert.ok(collectText(document.getElementById('hgInspectDetail')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgWeeklyReportOut')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgHoldingList')).includes('coordinator busy'))
  assert.ok(collectText(document.getElementById('hgModelSeatsTable')).includes('coordinator busy'))
})

test('XSS safety: adversarial HTML/script strings render strictly as literal textContent', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f9Xss=1</script>'
  const api = {
    coordinator: {
      isLive: () => true,
      v4RouteWhy: async () => ({
        ok: true,
        why_spoken: evil,
        last_entry: { action_id: evil, target: evil, mode: 'zero-model', cost_usd: 0 },
      }),
      v4RetentionList: async () => ({
        items: [{ item_id: evil, kind: 'note', state: 'P07_HOLDING', reason: evil, hold_until_utc: 1800000000 }],
      }),
      v4ModelSeats: async () => ({
        seats: [{ seat_id: 's1', model: evil, license_gate_status: 'cleared', policy: evil, status: 'NOT_RUN' }],
      }),
    },
  }

  createInspectPanel(api).panel()
  createHoldingPanel(api).panel()
  createModelSeatsPanel(api).panel()

  await document.getElementById('hgInspectToggleBtn').click()
  await document.getElementById('hgHoldingRefreshBtn').click()
  await document.getElementById('hgModelSeatsRefreshBtn').click()

  assert.equal(globalThis.__f9Xss, undefined, 'no script executed')
  assert.ok(collectText(document.getElementById('hgInspectDetail')).includes(evil))
  assert.ok(collectText(document.getElementById('hgHoldingList')).includes(evil))
  assert.ok(collectText(document.getElementById('hgModelSeatsTable')).includes(evil))

  const forbiddenTags = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const id of ['hgInspectDetail', 'hgHoldingList', 'hgModelSeatsTable']) {
    for (const tag of collectTags(document.getElementById(id))) {
      assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in ' + id + ': ' + tag)
    }
  }
})

test('Static policy check (B21 / X51 / offline_integrity_gate): zero remote URLs, zero FOMO/streak/badge words, zero hg-coordinator meta', () => {
  const srcPath = resolve(import.meta.dirname, 'focus9-panels.mjs')
  const src = readFileSync(srcPath, 'utf8')

  // Header & single-module import invariant
  assert.ok(
    src.startsWith('// Charter: 1A-5B, M1-M7, B11, B18, B21, B22, DEC-28 (HANDSFREE_LEVEL = H3).'),
    'exact Focus 9 charter header'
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
  assert.ok(!forbiddenUiRe.test(src), 'zero B21/X51/M7 forbidden words in focus9-panels.mjs source')

  const api = { coordinator: { isLive: () => false } }
  const allRendered = [
    ...createInspectPanel(api).panel(),
    ...createHoldingPanel(api).panel(),
    ...createModelSeatsPanel(api).panel(),
  ].map(collectText).join(' ')
  assert.ok(!forbiddenUiRe.test(allRendered), 'zero B21/X51/M7 forbidden words in rendered panels')
})
