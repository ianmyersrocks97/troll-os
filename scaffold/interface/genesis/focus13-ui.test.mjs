// Focus 13 — Files & Archives, Offline Office & Signing Studio, Encrypted Local Comms (R2),
// Offline Utilities, QR SVG Preview, Focus Chronometer & RAM-Only Clipboard History UI tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus13-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  renderFilesPanel,
  renderOfficePanel,
  renderCommsPanel,
  renderUtilsPanel,
  buildFilesPanel,
  buildOfficePanel,
  buildCommsPanel,
  buildUtilsPanel,
  createFilesPanel,
  createOfficePanel,
  createCommsPanel,
  createUtilsPanel,
} from './focus13-panels.mjs'

// ---- Minimal DOM stub with innerHTML/outerHTML/insertAdjacentHTML XSS traps ----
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

test('all 4 Focus 13 panel exports, aliases, section IDs, R2 offline notice, and clipboard default-off exist', () => {
  assert.equal(buildFilesPanel, renderFilesPanel)
  assert.equal(createFilesPanel, renderFilesPanel)
  assert.equal(buildOfficePanel, renderOfficePanel)
  assert.equal(createOfficePanel, renderOfficePanel)
  assert.equal(buildCommsPanel, renderCommsPanel)
  assert.equal(createCommsPanel, renderCommsPanel)
  assert.equal(buildUtilsPanel, renderUtilsPanel)
  assert.equal(createUtilsPanel, renderUtilsPanel)

  const api = { coordinator: { isLive: () => false } }
  const filesNodes = renderFilesPanel(api).panel()
  const officeNodes = renderOfficePanel(api).panel()
  const commsNodes = renderCommsPanel(api).panel()
  const utilsNodes = renderUtilsPanel(api).panel()

  assert.equal(filesNodes[0].id, 'f13-files')
  assert.equal(officeNodes[0].id, 'f13-office')
  assert.equal(commsNodes[0].id, 'f13-comms')
  assert.equal(utilsNodes[0].id, 'f13-utils')

  // R2 explicit offline notice on Comms panel
  const commsNotice = collectText(document.getElementById('hgF13CommsOfflineNotice'))
  assert.ok(commsNotice.includes('R2') && /off by default/i.test(commsNotice) && /nothing is sent/i.test(commsNotice))

  // RAM clipboard default-OFF on initial render
  const clipOut = document.getElementById('hgF13UtilsClipOut')
  assert.equal(clipOut.getAttribute('data-clipboard-enabled'), 'false')
  assert.ok(/off by default/i.test(collectText(clipOut)))
  assert.ok(/off by default/i.test(collectText(document.getElementById('hgF13UtilsClipNotice'))))
})

test('Files panel: browse, checksum, exact & perceptual dedupe, archive, dry-run rename/sync, and backup status', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      f13FilesBrowse: async (p) => { calls.push(['browse', p]); return { path: p.path, entries: [{ name: 'a.txt', kind: 'file' }] } },
      f13FilesChecksum: async (p) => { calls.push(['checksum', p]); return { path: p.path, algorithm: 'sha256', digest: 'abcdef1234567890', bytes: 42 } },
      f13FilesDuplicates: async (p) => { calls.push(['dupes', p]); return { groups: [{ files: ['a.txt', 'copy.txt'] }] } },
      f13FilesPerceptualDedupe: async (p) => { calls.push(['pdedupe', p]); return { groups: [{ files: ['img1.png', 'img2.png'] }] } },
      f13FilesArchive: async (p) => { calls.push(['archive', p]); return { archive_path: p.archive_path, member_count: 2, archive_sha256: '1122334455667788' } },
      f13FilesRenameDryRun: async (p) => { calls.push(['rename', p]); return { dry_run: true, plan: [{ source: 'a.txt', target: 'arch_a.txt' }] } },
      f13FilesSyncDryRun: async (p) => { calls.push(['sync', p]); return { dry_run: true, actions: [{ op: 'copy', path: 'a.txt' }] } },
      f13FilesBackupStatus: async () => { calls.push(['backup']); return { status: 'healthy', snapshot_count: 3, last_backup_at: '2026-12-19T12:00:00Z' } },
    },
  }

  renderFilesPanel(api).panel()
  document.getElementById('hgF13FilesPathInput').value = 'docs'

  await document.getElementById('hgF13FilesBrowseBtn').click()
  assert.ok(collectText(document.getElementById('hgF13FilesOut')).includes('a.txt'))

  await document.getElementById('hgF13FilesChecksumBtn').click()
  assert.ok(collectText(document.getElementById('hgF13FilesOut')).includes('abcdef123456'))

  await document.getElementById('hgF13FilesDupesBtn').click()
  assert.ok(collectText(document.getElementById('hgF13FilesOut')).includes('copy.txt'))

  await document.getElementById('hgF13FilesPerceptualBtn').click()
  assert.ok(collectText(document.getElementById('hgF13FilesOut')).includes('img2.png'))

  await document.getElementById('hgF13FilesArchiveBtn').click()
  assert.ok(collectText(document.getElementById('hgF13FilesOut')).includes('bundle.zip'))

  await document.getElementById('hgF13FilesRenameBtn').click()
  assert.equal(calls.find((c) => c[0] === 'rename')[1].apply, false)
  assert.ok(collectText(document.getElementById('hgF13FilesOut')).includes('arch_a.txt'))

  await document.getElementById('hgF13FilesSyncBtn').click()
  assert.equal(calls.find((c) => c[0] === 'sync')[1].apply, false)
  assert.ok(collectText(document.getElementById('hgF13FilesOut')).includes('dry_run: true'))

  await document.getElementById('hgF13FilesBackupBtn').click()
  assert.ok(collectText(document.getElementById('hgF13FilesBackupOut')).includes('healthy'))
})

test('Office panel: DOCX create/read, Markdown->DOCX, mail-merge, PDF ops, OCR sidecar, and local Ed25519 sign', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      f13OfficeCreateDocx: async (p) => { calls.push(['createDocx', p]); return { path: p.path, sha256: 'aaaa111122223333', paragraphs: 2 } },
      f13OfficeReadDocx: async (p) => { calls.push(['readDocx', p]); return { path: p.path, text: 'Quarterly summary body' } },
      f13OfficeMarkdownToDocx: async (p) => { calls.push(['mdDocx', p]); return { path: p.path, sha256: 'bbbb111122223333' } },
      f13OfficeMailMerge: async (p) => { calls.push(['mailMerge', p]); return { generated_count: 4 } },
      f13OfficeCreatePdf: async (p) => { calls.push(['createPdf', p]); return { path: p.path, pages: 1, sha256: 'cccc111122223333' } },
      f13OfficeInspectPdf: async (p) => { calls.push(['inspectPdf', p]); return { path: p.path, pages: 5, sha256: 'dddd111122223333' } },
      f13OfficeMergePdf: async (p) => { calls.push(['mergePdf', p]); return { output_path: 'merged.pdf', pages: 6, sha256: 'eeee111122223333' } },
      f13OfficeSplitPdf: async (p) => { calls.push(['splitPdf', p]); return { path: p.path, parts: ['p1.pdf', 'p2.pdf'] } },
      f13OfficeOcrSidecar: async (p) => { calls.push(['ocr', p]); return { sidecar_path: 'scan.pdf.txt', text: 'Recognized invoice text' } },
      f13OfficeSignEd25519: async (p) => { calls.push(['sign', p]); return { path: p.path, algorithm: 'Ed25519', document_sha256: 'ffff111122223333', signature: '9999888877776666' } },
    },
  }

  renderOfficePanel(api).panel()
  document.getElementById('hgF13OfficePathInput').value = 'plan.docx'
  document.getElementById('hgF13OfficeContentInput').value = '# Plan'
  document.getElementById('hgF13OfficeTemplateInput').value = 'tpl.docx'

  const btnIds = [
    'hgF13OfficeDocxCreateBtn', 'hgF13OfficeDocxReadBtn', 'hgF13OfficeMdDocxBtn', 'hgF13OfficeMailMergeBtn',
    'hgF13OfficePdfCreateBtn', 'hgF13OfficePdfInspectBtn', 'hgF13OfficePdfMergeBtn', 'hgF13OfficePdfSplitBtn',
    'hgF13OfficeOcrBtn', 'hgF13OfficeSignBtn',
  ]
  for (const id of btnIds) {
    await document.getElementById(id).click()
  }
  assert.equal(calls.length, 10)
  assert.ok(collectText(document.getElementById('hgF13OfficeOut')).includes('Ed25519'))
})

test('Comms panel: R2 offline notice, vault status/lock, mail threads, contacts, .ics import/export, consented minutes', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      f13CommsVaultStatus: async () => { calls.push('vaultStatus'); return { unlocked: true, cipher: 'AES-256-GCM' } },
      f13CommsVaultLock: async () => { calls.push('vaultLock'); return { unlocked: false, cipher: 'AES-256-GCM' } },
      f13CommsMailThreads: async () => {
        calls.push('mailThreads')
        return { threads: [{ thread_id: 'th-1', subject: 'Local Notes', message_count: 2, sanitized_preview: 'Plain text only' }] }
      },
      f13CommsContacts: async (p) => { calls.push(['contacts', p]); return { contacts: [{ name: 'Alex', email: 'alex@local' }] } },
      f13CommsCalendar: async () => { calls.push('calendar'); return { events: [{ summary: 'Design Review', when: '2026-12-20T10:00Z' }] } },
      f13CommsImportIcs: async (p) => { calls.push(['importIcs', p]); return { imported_count: 2 } },
      f13CommsExportIcs: async (p) => { calls.push(['exportIcs', p]); return { path: p.path, event_count: 2 } },
      f13CommsMeetingMinutes: async (p) => { calls.push(['minutes', p]); return { topic: p.topic, summary: 'Agreed milestones locally.' } },
    },
  }

  renderCommsPanel(api).panel()

  await document.getElementById('hgF13CommsVaultStatusBtn').click()
  assert.ok(collectText(document.getElementById('hgF13CommsVaultOut')).includes('unlocked'))

  await document.getElementById('hgF13CommsVaultLockBtn').click()
  assert.ok(collectText(document.getElementById('hgF13CommsVaultOut')).includes('locked'))

  await document.getElementById('hgF13CommsMailGroupBtn').click()
  assert.ok(collectText(document.getElementById('hgF13CommsMailOut')).includes('Plain text only'))

  await document.getElementById('hgF13CommsContactsBtn').click()
  assert.ok(collectText(document.getElementById('hgF13CommsCalendarOut')).includes('Alex'))

  await document.getElementById('hgF13CommsCalendarBtn').click()
  assert.ok(collectText(document.getElementById('hgF13CommsCalendarOut')).includes('Design Review'))

  await document.getElementById('hgF13CommsIcsImportBtn').click()
  await document.getElementById('hgF13CommsIcsExportBtn').click()

  // Blank agenda refused calmly
  document.getElementById('hgF13CommsAgendaInput').value = '   '
  await document.getElementById('hgF13CommsMinutesBtn').click()
  assert.ok(!calls.some((c) => Array.isArray(c) && c[0] === 'minutes'))

  document.getElementById('hgF13CommsAgendaInput').value = 'Architecture sync'
  await document.getElementById('hgF13CommsMinutesBtn').click()
  assert.ok(collectText(document.getElementById('hgF13CommsCalendarOut')).includes('Agreed milestones locally.'))
})

test('Utils panel: calculator, converters, QR SVG preview, focus chronometer, and opt-in RAM clipboard lifecycle', async () => {
  const calls = []
  let clipOn = false
  let clipEntries = []

  const api = {
    coordinator: {
      isLive: () => true,
      f13UtilsCalc: async (p) => { calls.push(['calc', p]); return { result: { expression: p.expression, exact: '14', numeric_str: '14' } } },
      f13UtilsUnits: async (p) => { calls.push(['units', p]); return { result: { input_value: p.value, converted_value: 212 } } },
      f13UtilsTimezone: async (p) => { calls.push(['tz', p]); return { result: { target_tz: p.target_tz, converted_iso: '2026-12-19T14:00:00+02:00' } } },
      f13UtilsDateDiff: async (p) => { calls.push(['dateDiff', p]); return { result: { total_days: 18, total_hours: 432 } } },
      f13UtilsCurrency: async (p) => { calls.push(['currency', p]); return { result: { amount: p.amount, converted_amount: 92, provenance: 'user_supplied_rates_offline' } } },
      f13UtilsQr: async (p) => {
        calls.push(['qr', p])
        return {
          result: {
            version: 1,
            matrix_size: 21,
            ecc: 'M',
            strict_csp: true,
            sha256: '1234567890abcdef12345678',
            matrix: [[1, 0, 1], [0, 1, 0], [1, 0, 1]],
          },
        }
      },
      f13UtilsChronometerAction: async (action, payload) => {
        calls.push(['chron', action, payload])
        return {
          timer: { timer_id: 'chr-1', name: payload.name || 'Focus Session', status: action === 'pause' ? 'paused' : 'running', elapsed_seconds: 12, lap_count: action === 'lap' ? 1 : 0 },
          chronometer: {
            timers: [{ timer_id: 'chr-1', name: 'Focus Session', status: action === 'pause' ? 'paused' : 'running', elapsed_seconds: 12, lap_count: action === 'lap' ? 1 : 0 }],
          },
        }
      },
      f13UtilsClipboardToggle: async (p) => {
        calls.push(['clipToggle', p])
        clipOn = !!p.enabled
        if (!clipOn) clipEntries = []
        return { clipboard: { enabled: clipOn, ttl_seconds: 300, entries: clipEntries } }
      },
      f13UtilsClipboardPush: async (p) => {
        calls.push(['clipPush', p])
        if (!clipOn) return { result: { recorded: false, reason: 'clipboard_history_disabled' }, clipboard: { enabled: false, ttl_seconds: 300, entries: [] } }
        clipEntries = [{ entry_id: 'clip-1', text: p.text, remaining_seconds: 299 }]
        return { result: { recorded: true }, clipboard: { enabled: true, ttl_seconds: 300, entries: clipEntries } }
      },
      f13UtilsClipboardClear: async () => {
        calls.push(['clipClear'])
        clipEntries = []
        return { result: { cleared: 1 }, clipboard: { enabled: clipOn, ttl_seconds: 300, entries: [] } }
      },
    },
  }

  renderUtilsPanel(api).panel()

  // Clipboard starts OFF
  assert.equal(document.getElementById('hgF13UtilsClipOut').getAttribute('data-clipboard-enabled'), 'false')

  await document.getElementById('hgF13UtilsCalcBtn').click()
  assert.ok(collectText(document.getElementById('hgF13UtilsCalcOut')).includes('14'))

  await document.getElementById('hgF13UtilsUnitBtn').click()
  assert.ok(collectText(document.getElementById('hgF13UtilsCalcOut')).includes('212'))

  await document.getElementById('hgF13UtilsTzBtn').click()
  assert.ok(collectText(document.getElementById('hgF13UtilsCalcOut')).includes('2026-12-19T14:00:00+02:00'))

  await document.getElementById('hgF13UtilsDateBtn').click()
  assert.ok(collectText(document.getElementById('hgF13UtilsCalcOut')).includes('18'))

  await document.getElementById('hgF13UtilsCurrBtn').click()
  assert.ok(collectText(document.getElementById('hgF13UtilsCalcOut')).includes('user_supplied_rates_offline'))

  await document.getElementById('hgF13UtilsQrBtn').click()
  const qrTxt = collectText(document.getElementById('hgF13UtilsQrOut'))
  assert.ok(qrTxt.includes('strict_csp: true') && qrTxt.includes('1234567890ab'))

  // Focus Chronometer actions
  for (const id of [
    'hgF13UtilsChronCreateBtn', 'hgF13UtilsChronStartBtn', 'hgF13UtilsChronLapBtn',
    'hgF13UtilsChronPauseBtn', 'hgF13UtilsChronResumeBtn', 'hgF13UtilsChronResetBtn',
  ]) {
    await document.getElementById(id).click()
  }
  assert.ok(collectText(document.getElementById('hgF13UtilsChronOut')).includes('chr-1'))

  // RAM clipboard toggle ON -> push -> clear
  await document.getElementById('hgF13UtilsClipToggleBtn').click()
  assert.equal(document.getElementById('hgF13UtilsClipOut').getAttribute('data-clipboard-enabled'), 'true')

  document.getElementById('hgF13UtilsClipPushInput').value = 'ephemeral note'
  await document.getElementById('hgF13UtilsClipPushBtn').click()
  assert.ok(collectText(document.getElementById('hgF13UtilsClipOut')).includes('ephemeral note'))

  await document.getElementById('hgF13UtilsClipClearBtn').click()
  assert.ok(!collectText(document.getElementById('hgF13UtilsClipOut')).includes('ephemeral note'))
})

test('XSS safety: adversarial HTML/script strings render strictly as literal textContent across all 4 panels', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f13Xss=1</script>'
  const api = {
    coordinator: {
      isLive: () => true,
      f13FilesBrowse: async () => ({ path: evil, entries: [{ name: evil, kind: evil }] }),
      f13OfficeReadDocx: async () => ({ path: evil, text: evil }),
      f13CommsMailThreads: async () => ({ threads: [{ thread_id: evil, subject: evil, message_count: 1, sanitized_preview: evil }] }),
      f13UtilsCalc: async () => ({ result: { expression: evil, exact: evil, numeric_str: evil } }),
      f13UtilsClipboardToggle: async () => ({ clipboard: { enabled: true, ttl_seconds: 300, entries: [{ entry_id: evil, text: evil, remaining_seconds: 100 }] } }),
    },
  }

  renderFilesPanel(api).panel()
  renderOfficePanel(api).panel()
  renderCommsPanel(api).panel()
  renderUtilsPanel(api).panel()

  await document.getElementById('hgF13FilesBrowseBtn').click()
  await document.getElementById('hgF13OfficeDocxReadBtn').click()
  await document.getElementById('hgF13CommsMailGroupBtn').click()
  await document.getElementById('hgF13UtilsCalcBtn').click()
  await document.getElementById('hgF13UtilsClipToggleBtn').click()

  assert.equal(globalThis.__f13Xss, undefined, 'no script executed')
  const checkIds = ['hgF13FilesOut', 'hgF13OfficeOut', 'hgF13CommsMailOut', 'hgF13UtilsCalcOut', 'hgF13UtilsClipOut']
  const forbiddenTags = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const id of checkIds) {
    assert.ok(collectText(document.getElementById(id)).includes(evil), 'renders literal text in ' + id)
    for (const tag of collectTags(document.getElementById(id))) {
      assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in ' + id + ': ' + tag)
    }
  }
})

test('Static policy check (B7 / B21 / X51 / R2): zero innerHTML, zero remote URLs, zero FOMO/streak words, zero alarm references', () => {
  const srcPath = resolve(import.meta.dirname, 'focus13-panels.mjs')
  const src = readFileSync(srcPath, 'utf8')

  assert.ok(src.startsWith('// Charter:') && src.includes('HANDSFREE_LEVEL = H3'), 'charter header with HANDSFREE_LEVEL = H3')
  const imports = [...src.matchAll(/^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'], 'imports only from ./controls.mjs')

  // Zero XSS / dynamic code / network calls
  assert.ok(!/\.innerHTML\b/.test(src), 'no .innerHTML usage')
  assert.ok(!/\.outerHTML\b/.test(src), 'no .outerHTML usage')
  assert.ok(!/insertAdjacentHTML\b/.test(src), 'no insertAdjacentHTML usage')
  assert.ok(!/document\.write\b/.test(src), 'no document.write usage')
  assert.ok(!/\beval\s*\(/.test(src), 'no eval()')
  assert.ok(!/\bnew\s+Function\b/.test(src), 'no new Function')
  assert.ok(!/\bfetch\s*\(/.test(src), 'no fetch()')
  assert.ok(!/\bXMLHttpRequest\b|\bWebSocket\b/.test(src), 'no XHR or WebSocket')
  assert.ok(!/(?:https?|wss?):\/\//i.test(src), 'zero http/https/ws URLs')
  assert.ok(!/hg-coordinator/i.test(src), 'zero hg-coordinator meta tags')

  // B7 chronometer zero-alarm-reference
  assert.ok(!/apps[\\/]alarm|\balarm\b/i.test(src), 'zero alarm references in focus13-panels.mjs')

  // B21 / X51 / M7 calm copy check
  const forbiddenUiRe = /\bstreak\b|\bcountdown\b|\bbadge\b|\bfomo\b|\bxp\b|\bleaderboard\b|\btrophy\b|\bachievement\b|daily bonus|limited time|act now|don't miss|last chance|hurry/i
  assert.ok(!forbiddenUiRe.test(src), 'zero B21/X51/M7 forbidden words in source')

  const api = { coordinator: { isLive: () => false } }
  const allRendered = [
    ...renderFilesPanel(api).panel(),
    ...renderOfficePanel(api).panel(),
    ...renderCommsPanel(api).panel(),
    ...renderUtilsPanel(api).panel(),
  ].map(collectText).join(' ')
  assert.ok(!forbiddenUiRe.test(allRendered), 'zero B21/X51/M7 forbidden words in rendered panels')
  assert.ok(!/apps[\\/]alarm|\balarm\b/i.test(allRendered), 'zero alarm references in rendered panels')
})
