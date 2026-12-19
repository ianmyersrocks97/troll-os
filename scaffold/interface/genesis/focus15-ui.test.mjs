// Focus 15 — Creative Media Studio (Photo v2, Video NLE, Local MediaGen) UI tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus15-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import * as focus15 from './focus15-panels.mjs'
import {
  createPhotoV2Panel,
  createVideoNlePanel,
  createMediaGenPanel,
} from './focus15-panels.mjs'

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
    oninput: null,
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

test('exact exports, section IDs, required notices, defaults, and offline fallback', async () => {
  assert.deepEqual(
    Object.keys(focus15).sort(),
    ['createMediaGenPanel', 'createPhotoV2Panel', 'createVideoNlePanel']
  )

  const photoNodes = createPhotoV2Panel({}).panel()
  const videoNodes = createVideoNlePanel({ coordinator: null }).panel()
  const genNodes = createMediaGenPanel({ coordinator: { isLive: () => false } }).panel()

  assert.equal(photoNodes[0].id, 'f15-photo2')
  assert.equal(videoNodes[0].id, 'f15-nle')
  assert.equal(genNodes[0].id, 'f15-mediagen')

  const photoText = collectText(photoNodes[0])
  const videoText = collectText(videoNodes[0])
  const genText = collectText(genNodes[0])

  assert.ok(photoText.includes('Allowlisted models only (u2net, isnet, birefnet); CC BY-NC models refused; auto-download disabled.'))
  assert.ok(videoText.includes('External FFmpeg subprocess (source SHA-256 immutable); live broadcasting is BLOCKED pending owner grant.'))
  assert.ok(genText.includes('A6.7 consent hash required for person/voice likeness; Wan2GP is host-only; separate-process bridge keeps Coordinator sockets at 0.'))

  // Defaults
  assert.equal(document.getElementById('hgF15PhotoOpsInput').value, '[{"op":"exposure","factor":1.1}]')
  assert.equal(document.getElementById('hgF15PhotoModelInput').value, 'u2net')
  assert.equal(document.getElementById('hgF15PhotoStripExif').getAttribute('data-strip-exif'), 'true')
  assert.equal(document.getElementById('hgF15PhotoStripExif').getAttribute('aria-pressed'), 'true')
  assert.equal(document.getElementById('hgF15GenBackendInput').value, 'auto')

  // Offline notices on initial render
  for (const id of [
    'hgF15PhotoStatusOut', 'hgF15PhotoOut',
    'hgF15VideoStatusOut', 'hgF15VideoOut',
    'hgF15GenStatusOut', 'hgF15GenOut',
  ]) {
    assert.ok(/offline/i.test(collectText(document.getElementById(id))), 'offline notice in ' + id)
  }

  // Clicking every button offline produces crisp offline text and zero uncaught errors
  for (const btnId of [
    'hgF15PhotoStatusBtn', 'hgF15PhotoInspectBtn', 'hgF15PhotoRunBtn', 'hgF15PhotoRemoveBgBtn',
    'hgF15VideoStatusBtn', 'hgF15VideoValidateBtn', 'hgF15VideoRenderBtn', 'hgF15VideoProxyBtn', 'hgF15VideoBroadcastBtn',
    'hgF15GenStatusBtn', 'hgF15GenBridgeBtn', 'hgF15GenConsentRegBtn', 'hgF15GenConsentListBtn', 'hgF15GenConsentRevokeBtn', 'hgF15GenRunBtn',
  ]) {
    await document.getElementById(btnId).click()
  }
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF15PhotoOut'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF15VideoOut'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF15GenOut'))))
})

test('Photo v2 panel: live actions, EXIF toggle, and invalid JSON handling', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      f15PhotoStatus: async () => { calls.push(['status']); return { ok: true, tool: 'f15_photo_v2', allowed_models: ['u2net', 'isnet', 'birefnet'], auto_download: false } },
      f15PhotoInspect: async (p) => { calls.push(['inspect', p]); return { path: p.path, format: 'PNG', width: 640, height: 480, sha256: '1122334455667788' } },
      f15PhotoPipeline: async (p) => { calls.push(['pipeline', p]); return { ok: true, output_path: p.dst_path, ops_applied: p.ops.length, exif_stripped: p.strip_exif, source_unchanged: true, output_sha256: 'aaaabbbbccccdddd' } },
      f15PhotoRemoveBg: async (p) => { calls.push(['removeBg', p]); return { ok: true, model: p.model, license_allowed: true, output_path: p.dst_path, auto_download: false } },
    },
  }

  createPhotoV2Panel(api).panel()
  document.getElementById('hgF15PhotoSrcInput').value = 'raw.png'
  document.getElementById('hgF15PhotoDstInput').value = 'out.png'

  await document.getElementById('hgF15PhotoStatusBtn').click()
  assert.ok(collectText(document.getElementById('hgF15PhotoStatusOut')).includes('birefnet'))

  await document.getElementById('hgF15PhotoInspectBtn').click()
  assert.ok(collectText(document.getElementById('hgF15PhotoOut')).includes('640'))

  // Invalid JSON fails gracefully without invoking coordinator
  document.getElementById('hgF15PhotoOpsInput').value = '{not-json'
  await document.getElementById('hgF15PhotoRunBtn').click()
  assert.ok(/invalid/i.test(collectText(document.getElementById('hgF15PhotoOut'))))
  assert.equal(calls.filter((c) => c[0] === 'pipeline').length, 0)

  // Non-array JSON also fails gracefully
  document.getElementById('hgF15PhotoOpsInput').value = '{"op":"exposure"}'
  await document.getElementById('hgF15PhotoRunBtn').click()
  assert.ok(/array/i.test(collectText(document.getElementById('hgF15PhotoOut'))))
  assert.equal(calls.filter((c) => c[0] === 'pipeline').length, 0)

  // Valid JSON pipeline runs with EXIF stripped by default
  document.getElementById('hgF15PhotoOpsInput').value = '[{"op":"exposure","factor":1.2}]'
  await document.getElementById('hgF15PhotoRunBtn').click()
  const pipeCall = calls.find((c) => c[0] === 'pipeline')
  assert.equal(pipeCall[1].strip_exif, true)
  assert.equal(pipeCall[1].ops[0].factor, 1.2)
  assert.ok(collectText(document.getElementById('hgF15PhotoOut')).includes('aaaabbbbcccc'))

  // Toggle EXIF strip off and verify remove-bg sees exact src_path/dst_path/model
  await document.getElementById('hgF15PhotoStripExif').click()
  assert.equal(document.getElementById('hgF15PhotoStripExif').getAttribute('data-strip-exif'), 'false')
  assert.equal(document.getElementById('hgF15PhotoStripExif').getAttribute('aria-pressed'), 'false')
  document.getElementById('hgF15PhotoModelInput').value = 'isnet'
  await document.getElementById('hgF15PhotoRemoveBgBtn').click()
  const bgCall = calls.find((c) => c[0] === 'removeBg')
  assert.equal(bgCall[1].src_path, 'raw.png')
  assert.equal(bgCall[1].dst_path, 'out.png')
  assert.equal(bgCall[1].model, 'isnet')
  assert.ok(collectText(document.getElementById('hgF15PhotoOut')).includes('isnet'))
})

test('Video NLE panel: live actions, broadcast blocked gate, and invalid EDL JSON handling', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      f15VideoStatus: async () => { calls.push(['status']); return { ok: true, tool: 'f15_video_nle', ffmpeg_available: true, broadcast_status: 'BLOCKED: needs grant' } },
      f15VideoValidateEdl: async (p) => { calls.push(['validate', p]); return { valid: true, clip_count: p.edl.clips.length, total_duration_sec: 5 } },
      f15VideoRenderEdl: async (p) => { calls.push(['render', p]); return { ok: true, output_path: p.dst_path, sources_unchanged: true, output_sha256: 'fedcba0987654321' } },
      f15VideoProxy: async (p) => { calls.push(['proxy', p]); return { ok: true, output_path: p.dst_path, sources_unchanged: true } },
      f15VideoBroadcast: async (p) => { calls.push(['broadcast', p]); return { blocked: true, allowed: false, status: 'blocked', reason: 'owner_grant_required' } },
    },
  }

  createVideoNlePanel(api).panel()
  document.getElementById('hgF15VideoDstInput').value = 'master.mp4'
  document.getElementById('hgF15VideoProxySrcInput').value = 'source.mp4'
  document.getElementById('hgF15VideoProxyDstInput').value = 'proxy720.mp4'

  await document.getElementById('hgF15VideoStatusBtn').click()
  assert.ok(collectText(document.getElementById('hgF15VideoStatusOut')).includes('ready'))

  // Invalid EDL JSON refused gracefully
  document.getElementById('hgF15VideoEdlInput').value = '[bad json'
  await document.getElementById('hgF15VideoValidateBtn').click()
  assert.ok(/invalid/i.test(collectText(document.getElementById('hgF15VideoOut'))))
  await document.getElementById('hgF15VideoRenderBtn').click()
  assert.equal(calls.filter((c) => c[0] === 'validate').length, 0)
  assert.equal(calls.filter((c) => c[0] === 'render').length, 0)

  // Valid EDL validate + render + proxy + broadcast
  document.getElementById('hgF15VideoEdlInput').value = '{"clips":[{"src":"a.mp4","in_sec":0,"out_sec":5}]}'
  await document.getElementById('hgF15VideoValidateBtn').click()
  assert.ok(collectText(document.getElementById('hgF15VideoOut')).includes('valid'))

  await document.getElementById('hgF15VideoRenderBtn').click()
  assert.ok(collectText(document.getElementById('hgF15VideoOut')).includes('master.mp4'))

  await document.getElementById('hgF15VideoProxyBtn').click()
  assert.ok(collectText(document.getElementById('hgF15VideoOut')).includes('proxy720.mp4'))

  await document.getElementById('hgF15VideoBroadcastBtn').click()
  const outText = collectText(document.getElementById('hgF15VideoOut'))
  assert.ok(outText.includes('BLOCKED') && outText.includes('owner_grant_required'))
})

test('MediaGen panel: status, bridge spec, A6.7 consent lifecycle, and generate', async () => {
  const calls = []
  const api = {
    coordinator: {
      isLive: () => true,
      f15MediaGenStatus: async () => { calls.push(['status']); return { ok: true, tool: 'f15_mediagen', bridge_service: 'hexgenie-mediagen-bridge' } },
      f15MediaGenBridgeSpec: async () => { calls.push(['bridge']); return { service_name: 'hexgenie-mediagen-bridge', coordinator_sockets_required: 0, nftables_egress_default: 'drop' } },
      f15MediaGenRegisterConsent: async (p) => { calls.push(['register', p]); return { ok: true, consent: { subject_id: p.subject_id, consent_sha256: p.consent_sha256, signer_label: p.signer_label, scope: p.scope, revoked: false } } },
      f15MediaGenListConsents: async (p) => { calls.push(['list', p]); return { consents: [{ subject_id: 'subj-1', consent_sha256: 'abcd1234efgh5678', scope: 'voice_likeness', revoked: false }] } },
      f15MediaGenRevokeConsent: async (p) => { calls.push(['revoke', p]); return { ok: true, consent: { subject_id: p.subject_id, consent_sha256: p.consent_sha256, revoked: true } } },
      f15MediaGenGenerate: async (p) => { calls.push(['generate', p]); return { ok: true, backend_used: 'offline_svg_fallback', paid_usd: 0, output_dir: p.output_dir, output_path: p.output_dir + '/asset.svg' } },
    },
  }

  createMediaGenPanel(api).panel()
  document.getElementById('hgF15GenSubjectInput').value = 'subj-1'
  document.getElementById('hgF15GenConsentHashInput').value = 'abcd1234efgh5678'
  document.getElementById('hgF15GenSignerInput').value = 'owner-1'
  document.getElementById('hgF15GenScopeInput').value = 'voice'
  document.getElementById('hgF15GenPromptInput').value = 'calm studio tone'
  document.getElementById('hgF15GenBackendInput').value = 'auto'
  document.getElementById('hgF15GenOutDirInput').value = 'gen_out'

  await document.getElementById('hgF15GenStatusBtn').click()
  assert.ok(collectText(document.getElementById('hgF15GenStatusOut')).includes('f15_mediagen'))

  await document.getElementById('hgF15GenBridgeBtn').click()
  assert.ok(collectText(document.getElementById('hgF15GenOut')).includes('hexgenie-mediagen-bridge'))

  await document.getElementById('hgF15GenConsentRegBtn').click()
  assert.ok(collectText(document.getElementById('hgF15GenOut')).includes('subj-1'))

  await document.getElementById('hgF15GenConsentListBtn').click()
  assert.ok(collectText(document.getElementById('hgF15GenOut')).includes('abcd1234efgh'))

  await document.getElementById('hgF15GenConsentRevokeBtn').click()
  assert.ok(/revoked/i.test(collectText(document.getElementById('hgF15GenOut'))))

  await document.getElementById('hgF15GenRunBtn').click()
  const genCall = calls.find((c) => c[0] === 'generate')
  assert.equal(genCall[1].subject_id, 'subj-1')
  assert.equal(genCall[1].consent_sha256, 'abcd1234efgh5678')
  assert.equal(genCall[1].output_dir, 'gen_out')
  assert.ok(collectText(document.getElementById('hgF15GenOut')).includes('gen_out/asset.svg'))
})

test('XSS safety: markup strings render literally via textContent with zero HTML sink calls', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f15Xss=1</script>'
  const api = {
    coordinator: {
      isLive: () => true,
      f15PhotoInspect: async () => ({ path: evil, format: evil }),
      f15VideoStatus: async () => ({ tool: evil, broadcast_status: evil }),
      f15VideoBroadcast: async () => ({ blocked: true, reason: evil }),
      f15MediaGenBridgeSpec: async () => ({ service_name: evil, listen: evil }),
    },
  }

  createPhotoV2Panel(api).panel()
  createVideoNlePanel(api).panel()
  createMediaGenPanel(api).panel()

  await document.getElementById('hgF15PhotoInspectBtn').click()
  await document.getElementById('hgF15VideoStatusBtn').click()
  await document.getElementById('hgF15VideoBroadcastBtn').click()
  await document.getElementById('hgF15GenBridgeBtn').click()

  assert.equal(globalThis.__f15Xss, undefined, 'no script executed')
  const checkIds = ['hgF15PhotoOut', 'hgF15VideoStatusOut', 'hgF15VideoOut', 'hgF15GenOut']
  const forbiddenTags = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const id of checkIds) {
    assert.ok(collectText(document.getElementById(id)).includes(evil), 'renders literal text in ' + id)
    for (const tag of collectTags(document.getElementById(id))) {
      assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in ' + id + ': ' + tag)
    }
  }
})

test('Static policy check: pure controls import, zero HTML sinks, zero fetch/URLs, zero timers, zero forbidden words', () => {
  const srcPath = resolve(import.meta.dirname, 'focus15-panels.mjs')
  const src = readFileSync(srcPath, 'utf8')

  const imports = [...src.matchAll(/^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]/gm)].map((m) => m[1])
  assert.deepEqual(imports, ['./controls.mjs'], 'imports only from ./controls.mjs')

  assert.ok(!/innerHTML\b/i.test(src), 'no innerHTML usage')
  assert.ok(!/outerHTML\b/i.test(src), 'no outerHTML usage')
  assert.ok(!/insertAdjacentHTML\b/i.test(src), 'no insertAdjacentHTML usage')
  assert.ok(!/document\.write\b/i.test(src), 'no document.write usage')
  assert.ok(!/\beval\s*\(/.test(src), 'no eval()')
  assert.ok(!/\bnew\s+Function\b/.test(src), 'no new Function')
  assert.ok(!/\bfetch\s*\(/.test(src), 'no fetch()')
  assert.ok(!/\bXMLHttpRequest\b|\bWebSocket\b/.test(src), 'no XHR or WebSocket')
  assert.ok(!/(?:https?|wss?):\/\//i.test(src), 'zero raw http/https/ws URLs')
  assert.ok(!/hg-coordinator/i.test(src), 'zero hg-coordinator references')

  // Calm Mode HV4-09: zero idle timers, rAF, or animations
  assert.ok(!/\bsetTimeout\s*\(|\bsetInterval\s*\(|\brequestAnimationFrame\s*\(|\.animate\s*\(/.test(src), 'zero timers/rAF/animations')

  // Forbidden license words and PEM private-key headers
  assert.ok(!/agpl|affero|gnu\s+affero|mellow/i.test(src), 'zero forbidden license or brand terms')
  assert.ok(!/-----BEGIN\s+[A-Z0-9\s]*PRIVATE\s+KEY-----/i.test(src), 'zero PEM private-key headers')

  // Calm copy check
  const forbiddenUiRe = /\bstreak\b|\bcountdown\b|\bbadge\b|\bfomo\b|\bxp\b|\bleaderboard\b|\btrophy\b|\bachievement\b|daily bonus|limited time|act now|don't miss|last chance|hurry/i
  assert.ok(!forbiddenUiRe.test(src), 'zero forbidden non-calm copy words')
})
