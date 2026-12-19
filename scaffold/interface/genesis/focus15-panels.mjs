// Charter: 1A-5B, M1-M7, A6.7, B21, X51, HV4-09 (HANDSFREE_LEVEL = H3).
// Focus 15 — Creative Media Studio (Photo v2, Video NLE, Local MediaGen).
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, zero idle timers.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const PHOTO_NOTICE = 'Allowlisted models only (u2net, isnet, birefnet); CC BY-NC models refused; auto-download disabled.'
const VIDEO_NOTICE = 'External FFmpeg subprocess (source SHA-256 immutable); live broadcasting is BLOCKED pending owner grant.'
const GEN_NOTICE = 'A6.7 consent hash required for person/voice likeness; Wan2GP is host-only; separate-process bridge keeps Coordinator sockets at 0.'

const DEFAULT_PHOTO_OPS = '[{"op":"exposure","factor":1.1}]'
const DEFAULT_VIDEO_EDL = '{"clips":[{"src":"clip.mp4","in_sec":0,"out_sec":5}]}'

function textNode(tag, text, attr = {}) {
  const node = el(tag, attr)
  node.textContent = String(text ?? '')
  return node
}

function attachFieldId(labelNode, id, opts = {}) {
  const kids = labelNode?._children ?? labelNode?.children ?? []
  let field = null
  for (let i = 0; i < kids.length; i++) {
    if (kids[i]?.tagName === 'INPUT') { field = kids[i]; break }
  }
  if (!field && typeof labelNode?.querySelector === 'function') {
    field = labelNode.querySelector('input')
  }
  if (field) {
    field.id = id
    if (opts.placeholder) field.placeholder = opts.placeholder
    if (opts.type) field.type = opts.type
  }
  return field
}

function makeTextareaField(labelText, id, initialValue, onDraft, opts = {}) {
  const field = el('textarea', {
    id,
    rows: opts.rows ?? 3,
    value: initialValue,
    placeholder: opts.placeholder ?? '',
    'aria-label': labelText,
  })
  field.value = initialValue
  const sync = () => { onDraft(field.value) }
  field.oninput = sync
  field.onchange = sync
  const wrapper = el('label', { className: 'line' }, textNode('span', labelText), field)
  return { wrapper, field }
}

function getClient(opts) {
  return opts?.coordinator ?? opts?.client ?? null
}

function isClientLive(opts) {
  const c = getClient(opts)
  if (!c) return false
  return typeof c.isLive === 'function' ? !!c.isLive() : true
}

function resolveMethod(client, ...names) {
  if (!client || typeof client !== 'object') return null
  for (const name of names) {
    if (typeof client[name] === 'function') return client[name].bind(client)
  }
  return null
}

function notify(opts, msg) {
  const text = String(msg ?? '')
  if (typeof opts?.onStatus === 'function') opts.onStatus(text)
  say(text)
}

function unwrapResult(rawRes) {
  if (rawRes && typeof rawRes === 'object' && rawRes.result && typeof rawRes.result === 'object') {
    return { ...rawRes.result, ...rawRes }
  }
  return rawRes
}

function shortHash(sha) {
  const s = String(sha ?? '').trim()
  if (!s) return 'none'
  return s.length > 12 ? s.slice(0, 12) : s
}

function formatScalar(val) {
  if (val == null) return ''
  if (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean') return String(val)
  try {
    return JSON.stringify(val)
  } catch {
    return String(val)
  }
}

function parseJsonStrict(rawText, label, opts = {}) {
  const text = String(rawText ?? '').trim()
  if (!text) {
    return { ok: false, error: label + ' JSON cannot be empty.' }
  }
  let parsed
  try {
    parsed = JSON.parse(text)
  } catch (e) {
    return { ok: false, error: 'Invalid ' + label + ' JSON: ' + String(e?.message ?? e) }
  }
  if (opts.requireArray && !Array.isArray(parsed)) {
    return { ok: false, error: label + ' JSON must be an array.' }
  }
  if (opts.requireObject && (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed))) {
    return { ok: false, error: label + ' JSON must be an object.' }
  }
  return { ok: true, value: parsed }
}

function renderOutput(targetEl, title, lines, endLabel, note = '', attrs = {}) {
  if (note) {
    targetEl.replaceChildren(
      textNode('p', note, { className: 'quiet' }),
      textNode('p', endLabel, { className: 'quiet' })
    )
    return
  }
  const bodyLines = Array.isArray(lines) && lines.length ? lines : ['No details returned.']
  targetEl.replaceChildren(
    el('div', { className: 'hold-frame', ...attrs },
      textNode('strong', title),
      ...bodyLines.map((ln) => textNode('p', ln, { className: 'quiet' }))),
    textNode('p', endLabel, { className: 'quiet' })
  )
}

function summarizeObjectLines(obj, preferred = []) {
  if (obj == null) return ['No details returned.']
  if (typeof obj !== 'object') return [String(obj)]
  const lines = []
  const seen = new Set()
  for (const [key, label] of preferred) {
    if (Object.prototype.hasOwnProperty.call(obj, key) && obj[key] !== undefined && obj[key] !== null && obj[key] !== '') {
      seen.add(key)
      const val = (key.includes('sha256') || key === 'digest') ? shortHash(obj[key]) : formatScalar(obj[key])
      lines.push(label + ': ' + val)
    }
  }
  for (const [key, val] of Object.entries(obj)) {
    if (seen.has(key) || val === undefined || val === null || val === '') continue
    lines.push(key + ': ' + formatScalar(val))
  }
  return lines.length ? lines : ['No details returned.']
}

// ---- Panel 1: Photo v2 Studio ---------------------------------------------------------------------------

export function createPhotoV2Panel(opts = {}) {
  const section = el('section', {
    id: 'f15-photo2',
    'aria-label': 'Photo v2 Studio',
  })

  const policyNotice = el('div', { id: 'hgF15PhotoNotice', className: 'hold-frame' },
    textNode('strong', 'Photo v2 Model & Metadata Policy'),
    textNode('p', PHOTO_NOTICE, { className: 'quiet' }))

  const statusOut = el('div', { id: 'hgF15PhotoStatusOut', 'aria-live': 'polite' })
  const outEl = el('div', { id: 'hgF15PhotoOut', 'aria-live': 'polite' })

  let srcDraft = ''
  const srcRow = input('Source image path', '', (v) => { srcDraft = v }, 260)
  const srcInput = attachFieldId(srcRow, 'hgF15PhotoSrcInput', { placeholder: 'e.g. input.png' })

  let dstDraft = 'output.png'
  const dstRow = input('Destination image path', 'output.png', (v) => { dstDraft = v }, 260)
  const dstInput = attachFieldId(dstRow, 'hgF15PhotoDstInput', { placeholder: 'e.g. output.png' })

  let opsDraft = DEFAULT_PHOTO_OPS
  const { wrapper: opsRow, field: opsInput } = makeTextareaField(
    'Pipeline operations (JSON array)',
    'hgF15PhotoOpsInput',
    DEFAULT_PHOTO_OPS,
    (v) => { opsDraft = v },
    { rows: 3, placeholder: DEFAULT_PHOTO_OPS }
  )

  let modelDraft = 'u2net'
  const modelRow = input('Background model (allowlisted)', 'u2net', (v) => { modelDraft = v }, 64)
  const modelInput = attachFieldId(modelRow, 'hgF15PhotoModelInput', { placeholder: 'u2net, isnet, or birefnet' })

  let stripExif = true
  const stripExifBtn = button('EXIF strip: ON (default)', () => {
    stripExif = !stripExif
    stripExifBtn.textContent = stripExif ? 'EXIF strip: ON (default)' : 'EXIF strip: OFF'
    stripExifBtn.setAttribute('aria-pressed', String(stripExif))
    stripExifBtn.setAttribute('data-strip-exif', String(stripExif))
    const msg = stripExif
      ? 'EXIF stripping enabled by default for Photo v2 exports.'
      : 'EXIF stripping disabled for this session.'
    notify(opts, msg)
  })
  stripExifBtn.id = 'hgF15PhotoStripExif'
  stripExifBtn.setAttribute('aria-pressed', 'true')
  stripExifBtn.setAttribute('data-strip-exif', 'true')

  function currentSrc() {
    return String(srcInput?.value ?? srcDraft ?? '').trim()
  }
  function currentDst() {
    return String(dstInput?.value ?? dstDraft ?? '').trim() || 'output.png'
  }
  function currentModel() {
    return String(modelInput?.value ?? modelDraft ?? '').trim() || 'u2net'
  }

  async function runPhotoAction(methodNames, payloadFn, formatter, doneMsg, targetEl = outEl, endLabel = 'End of Photo v2 output.') {
    const client = getClient(opts)
    const fn = resolveMethod(client, ...methodNames)
    if (!(isClientLive(opts) && fn)) {
      renderOutput(targetEl, '', [], endLabel, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    const payload = payloadFn()
    if (payload === null) return
    try {
      const res = unwrapResult(await fn(payload))
      const fmt = formatter(res)
      renderOutput(targetEl, fmt.title, fmt.lines, endLabel, '', fmt.attrs || {})
      notify(opts, doneMsg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderOutput(targetEl, '', [], endLabel, msg)
      notify(opts, msg)
    }
  }

  const statusBtn = button('Check Photo v2 status', () => runPhotoAction(
    ['f15PhotoStatus', 'photoV2Status', 'getPhotoStatus'],
    () => undefined,
    (res) => ({
      title: 'Photo v2 Status · ' + String(res?.status ?? (res?.available === false ? 'unavailable' : 'ready')),
      lines: summarizeObjectLines(res, [
        ['status', 'Status'],
        ['tool', 'Tool'],
        ['pillow_available', 'Pillow available'],
        ['rembg_cli_present', 'Rembg CLI present'],
        ['allowed_models', 'Allowed models'],
        ['banned_models', 'Banned models'],
        ['auto_download', 'Auto-download'],
        ['rembg_offline_required', 'Offline required'],
      ]),
    }),
    'Photo v2 status refreshed.',
    statusOut,
    'End of Photo v2 status.'
  ))
  statusBtn.id = 'hgF15PhotoStatusBtn'

  const inspectBtn = button('Inspect photo', () => runPhotoAction(
    ['f15PhotoInspect', 'photoInspect', 'inspectPhoto'],
    () => ({ path: currentSrc() }),
    (res) => ({
      title: 'Photo Inspect · ' + String(res?.path ?? currentSrc()),
      lines: summarizeObjectLines(res, [
        ['path', 'Path'],
        ['format', 'Format'],
        ['width', 'Width'],
        ['height', 'Height'],
        ['mode', 'Mode'],
        ['has_exif', 'Has EXIF'],
        ['exif_stripped', 'EXIF stripped'],
        ['sha256', 'Digest'],
      ]),
    }),
    'Photo inspection completed.'
  ))
  inspectBtn.id = 'hgF15PhotoInspectBtn'

  const runBtn = button('Run pipeline', () => runPhotoAction(
    ['f15PhotoPipeline', 'photoPipeline', 'runPhotoPipeline'],
    () => {
      const parsed = parseJsonStrict(opsInput?.value ?? opsDraft, 'Pipeline operations', { requireArray: true })
      if (!parsed.ok) {
        renderOutput(outEl, '', [], 'End of Photo v2 output.', parsed.error)
        notify(opts, parsed.error)
        return null
      }
      return {
        src_path: currentSrc(),
        dst_path: currentDst(),
        ops: parsed.value,
        strip_exif: stripExif,
      }
    },
    (res) => ({
      title: 'Pipeline Output · ' + String(res?.output_path ?? res?.dst_path ?? currentDst()),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['output_path', 'Output'],
        ['source_unchanged', 'Source unchanged'],
        ['ops_applied', 'Ops applied'],
        ['exif_stripped', 'EXIF stripped'],
        ['output_sha256', 'Output SHA-256'],
        ['source_sha256', 'Source SHA-256'],
      ]),
    }),
    'Photo v2 pipeline finished.'
  ))
  runBtn.id = 'hgF15PhotoRunBtn'

  const removeBgBtn = button('Remove background', () => runPhotoAction(
    ['f15PhotoRemoveBg', 'photoRemoveBg', 'removeBackground'],
    () => ({
      src_path: currentSrc(),
      dst_path: currentDst(),
      model: currentModel(),
    }),
    (res) => ({
      title: 'Background Removal · ' + String(res?.model ?? currentModel()) + (res?.blocked || res?.license_allowed === false || res?.allowed === false ? ' (refused)' : ''),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['available', 'Available'],
        ['license_allowed', 'License allowed'],
        ['allowed', 'Allowed'],
        ['blocked', 'Blocked'],
        ['model', 'Model'],
        ['reason', 'Reason'],
        ['output_path', 'Output'],
        ['auto_download', 'Auto-download'],
        ['source_unchanged', 'Source unchanged'],
        ['output_sha256', 'Output SHA-256'],
      ]),
      attrs: { 'data-model': String(res?.model ?? currentModel()) },
    }),
    'Background removal request completed.'
  ))
  removeBgBtn.id = 'hgF15PhotoRemoveBgBtn'

  const live = isClientLive(opts)
  statusOut.replaceChildren(textNode('p', live ? 'Ready to check Photo v2 status.' : OFFLINE, { className: 'quiet' }))
  renderOutput(outEl, '', [], 'End of Photo v2 output.', live ? 'Ready for local Photo v2 operations.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Photo v2 Studio'),
      p('Inspect local images, apply JSON adjustment pipelines with EXIF stripping, and run allowlisted background removal.', 'quiet'),
      policyNotice,
      row(statusBtn, stripExifBtn),
      statusOut,
      srcRow,
      dstRow,
      opsRow,
      modelRow,
      row(inspectBtn, runBtn, removeBgBtn),
      h('Photo v2 Output'),
      outEl
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 2: Video NLE Studio --------------------------------------------------------------------------

export function createVideoNlePanel(opts = {}) {
  const section = el('section', {
    id: 'f15-nle',
    'aria-label': 'Video NLE Studio',
  })

  const policyNotice = el('div', { id: 'hgF15VideoNotice', className: 'hold-frame' },
    textNode('strong', 'Video NLE Subprocess & Broadcast Policy'),
    textNode('p', VIDEO_NOTICE, { className: 'quiet' }))

  const statusOut = el('div', { id: 'hgF15VideoStatusOut', 'aria-live': 'polite' })
  const outEl = el('div', { id: 'hgF15VideoOut', 'aria-live': 'polite' })

  let edlDraft = DEFAULT_VIDEO_EDL
  const { wrapper: edlRow, field: edlInput } = makeTextareaField(
    'EDL timeline (JSON object)',
    'hgF15VideoEdlInput',
    DEFAULT_VIDEO_EDL,
    (v) => { edlDraft = v },
    { rows: 4, placeholder: DEFAULT_VIDEO_EDL }
  )

  let dstDraft = 'rendered.mp4'
  const dstRow = input('Render destination path', 'rendered.mp4', (v) => { dstDraft = v }, 260)
  const dstInput = attachFieldId(dstRow, 'hgF15VideoDstInput', { placeholder: 'e.g. rendered.mp4' })

  let proxySrcDraft = ''
  const proxySrcRow = input('Proxy source video path', '', (v) => { proxySrcDraft = v }, 260)
  const proxySrcInput = attachFieldId(proxySrcRow, 'hgF15VideoProxySrcInput', { placeholder: 'e.g. source.mp4' })

  let proxyDstDraft = 'proxy.mp4'
  const proxyDstRow = input('Proxy destination path', 'proxy.mp4', (v) => { proxyDstDraft = v }, 260)
  const proxyDstInput = attachFieldId(proxyDstRow, 'hgF15VideoProxyDstInput', { placeholder: 'e.g. proxy.mp4' })

  function currentDst() {
    return String(dstInput?.value ?? dstDraft ?? '').trim() || 'rendered.mp4'
  }
  function currentProxySrc() {
    return String(proxySrcInput?.value ?? proxySrcDraft ?? '').trim()
  }
  function currentProxyDst() {
    return String(proxyDstInput?.value ?? proxyDstDraft ?? '').trim() || 'proxy.mp4'
  }

  function parseEdl() {
    const parsed = parseJsonStrict(edlInput?.value ?? edlDraft, 'EDL', { requireObject: true })
    if (!parsed.ok) {
      renderOutput(outEl, '', [], 'End of Video NLE output.', parsed.error)
      notify(opts, parsed.error)
      return null
    }
    return parsed.value
  }

  async function runVideoAction(methodNames, payloadFn, formatter, doneMsg, targetEl = outEl, endLabel = 'End of Video NLE output.') {
    const client = getClient(opts)
    const fn = resolveMethod(client, ...methodNames)
    if (!(isClientLive(opts) && fn)) {
      renderOutput(targetEl, '', [], endLabel, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    const payload = payloadFn()
    if (payload === null) return
    try {
      const res = unwrapResult(await fn(payload))
      const fmt = formatter(res)
      renderOutput(targetEl, fmt.title, fmt.lines, endLabel, '', fmt.attrs || {})
      notify(opts, doneMsg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderOutput(targetEl, '', [], endLabel, msg)
      notify(opts, msg)
    }
  }

  const statusBtn = button('Check Video NLE status', () => runVideoAction(
    ['f15VideoStatus', 'videoNleStatus', 'getVideoStatus'],
    () => undefined,
    (res) => ({
      title: 'Video NLE Status · ' + String(res?.status ?? (res?.ffmpeg_available === false ? 'ffmpeg-missing' : 'ready')),
      lines: summarizeObjectLines(res, [
        ['tool', 'Tool'],
        ['ffmpeg_available', 'FFmpeg available'],
        ['ffmpeg_path', 'FFmpeg path'],
        ['broadcast_status', 'Broadcast status'],
      ]),
    }),
    'Video NLE status refreshed.',
    statusOut,
    'End of Video NLE status.'
  ))
  statusBtn.id = 'hgF15VideoStatusBtn'

  const validateBtn = button('Validate EDL', () => runVideoAction(
    ['f15VideoValidateEdl', 'videoValidateEdl', 'validateEdl'],
    () => {
      const edl = parseEdl()
      return edl ? { edl } : null
    },
    (res) => ({
      title: 'EDL Validation · ' + (res?.valid === false ? 'invalid' : 'valid'),
      lines: summarizeObjectLines(res, [
        ['valid', 'Valid'],
        ['clip_count', 'Clips'],
        ['total_duration_sec', 'Total duration (s)'],
        ['errors', 'Errors'],
        ['warnings', 'Warnings'],
      ]),
    }),
    'EDL validation completed.'
  ))
  validateBtn.id = 'hgF15VideoValidateBtn'

  const renderBtn = button('Render EDL', () => runVideoAction(
    ['f15VideoRenderEdl', 'videoRenderEdl', 'renderEdl'],
    () => {
      const edl = parseEdl()
      return edl ? { edl, dst_path: currentDst() } : null
    },
    (res) => ({
      title: 'EDL Render · ' + String(res?.output_path ?? res?.dst_path ?? currentDst()),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['output_path', 'Output'],
        ['sources_unchanged', 'Sources unchanged'],
        ['clip_count', 'Clips'],
        ['edl_sha256', 'EDL SHA-256'],
        ['output_sha256', 'Output SHA-256'],
      ]),
    }),
    'EDL render completed.'
  ))
  renderBtn.id = 'hgF15VideoRenderBtn'

  const proxyBtn = button('Create proxy', () => runVideoAction(
    ['f15VideoProxy', 'videoProxy', 'createVideoProxy'],
    () => ({
      src_path: currentProxySrc(),
      dst_path: currentProxyDst(),
    }),
    (res) => ({
      title: 'Video Proxy · ' + String(res?.output_path ?? res?.dst_path ?? currentProxyDst()),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['output_path', 'Output'],
        ['sources_unchanged', 'Sources unchanged'],
        ['output_sha256', 'Output SHA-256'],
      ]),
    }),
    'Video proxy created.'
  ))
  proxyBtn.id = 'hgF15VideoProxyBtn'

  const broadcastBtn = button('Live broadcast (blocked)', () => runVideoAction(
    ['f15VideoBroadcast', 'videoBroadcast', 'startBroadcast'],
    () => ({ action: 'broadcast', target: currentDst() }),
    (res) => {
      const isBlocked = res?.blocked === true || res?.allowed === false || res?.status === 'blocked'
      return {
        title: 'Live Broadcast · ' + (isBlocked ? 'BLOCKED' : String(res?.status ?? 'checked')),
        lines: summarizeObjectLines(res, [
          ['status', 'Status'],
          ['blocked', 'Blocked'],
          ['allowed', 'Allowed'],
          ['reason', 'Reason'],
          ['owner_grant_required', 'Owner grant required'],
        ]),
        attrs: { 'data-broadcast-blocked': String(isBlocked) },
      }
    },
    'Broadcast gate checked.'
  ))
  broadcastBtn.id = 'hgF15VideoBroadcastBtn'

  const live = isClientLive(opts)
  statusOut.replaceChildren(textNode('p', live ? 'Ready to check Video NLE status.' : OFFLINE, { className: 'quiet' }))
  renderOutput(outEl, '', [], 'End of Video NLE output.', live ? 'Ready for local EDL validation and proxy workflows.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Video NLE Studio'),
      p('Validate and render JSON EDLs via external FFmpeg subprocess, generate editing proxies, and inspect broadcast gating.', 'quiet'),
      policyNotice,
      row(statusBtn, broadcastBtn),
      statusOut,
      edlRow,
      dstRow,
      row(validateBtn, renderBtn),
      proxySrcRow,
      proxyDstRow,
      row(proxyBtn),
      h('Video NLE Output'),
      outEl
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 3: Local MediaGen Studio ---------------------------------------------------------------------

export function createMediaGenPanel(opts = {}) {
  const section = el('section', {
    id: 'f15-mediagen',
    'aria-label': 'Local Media Generation Studio',
  })

  const policyNotice = el('div', { id: 'hgF15GenNotice', className: 'hold-frame' },
    textNode('strong', 'A6.7 Consent & Process Isolation Policy'),
    textNode('p', GEN_NOTICE, { className: 'quiet' }))

  const statusOut = el('div', { id: 'hgF15GenStatusOut', 'aria-live': 'polite' })
  const outEl = el('div', { id: 'hgF15GenOut', 'aria-live': 'polite' })

  let subjectDraft = ''
  const subjectRow = input('Likeness subject ID', '', (v) => { subjectDraft = v }, 128)
  const subjectInput = attachFieldId(subjectRow, 'hgF15GenSubjectInput', { placeholder: 'e.g. subject-01' })

  let consentHashDraft = ''
  const consentHashRow = input('A6.7 consent hash', '', (v) => { consentHashDraft = v }, 128)
  const consentHashInput = attachFieldId(consentHashRow, 'hgF15GenConsentHashInput', { placeholder: 'SHA-256 consent hash' })

  let signerDraft = ''
  const signerRow = input('Consent signer', '', (v) => { signerDraft = v }, 128)
  const signerInput = attachFieldId(signerRow, 'hgF15GenSignerInput', { placeholder: 'e.g. owner-local' })

  let scopeDraft = 'image_likeness'
  const scopeRow = input('Consent scope', 'image_likeness', (v) => { scopeDraft = v }, 128)
  const scopeInput = attachFieldId(scopeRow, 'hgF15GenScopeInput', { placeholder: 'image_likeness | video_likeness | voice_likeness | all_likeness' })

  let promptDraft = ''
  const { wrapper: promptRow, field: promptInput } = makeTextareaField(
    'Generation prompt',
    'hgF15GenPromptInput',
    '',
    (v) => { promptDraft = v },
    { rows: 3, placeholder: 'Describe the local media asset to generate' }
  )

  let backendDraft = 'auto'
  const backendRow = input('MediaGen backend', 'auto', (v) => { backendDraft = v }, 64)
  const backendInput = attachFieldId(backendRow, 'hgF15GenBackendInput', { placeholder: 'auto' })

  let outDirDraft = 'mediagen_out'
  const outDirRow = input('Output directory', 'mediagen_out', (v) => { outDirDraft = v }, 260)
  const outDirInput = attachFieldId(outDirRow, 'hgF15GenOutDirInput', { placeholder: 'e.g. mediagen_out' })

  function currentSubject() { return String(subjectInput?.value ?? subjectDraft ?? '').trim() }
  function currentConsentHash() { return String(consentHashInput?.value ?? consentHashDraft ?? '').trim() }
  function currentSigner() { return String(signerInput?.value ?? signerDraft ?? '').trim() }
  function currentScope() { return String(scopeInput?.value ?? scopeDraft ?? '').trim() || 'image_likeness' }
  function currentPrompt() { return String(promptInput?.value ?? promptDraft ?? '').trim() }
  function currentBackend() { return String(backendInput?.value ?? backendDraft ?? '').trim() || 'auto' }
  function currentOutDir() { return String(outDirInput?.value ?? outDirDraft ?? '').trim() || 'mediagen_out' }

  async function runGenAction(methodNames, payloadFn, formatter, doneMsg, targetEl = outEl, endLabel = 'End of MediaGen output.') {
    const client = getClient(opts)
    const fn = resolveMethod(client, ...methodNames)
    if (!(isClientLive(opts) && fn)) {
      renderOutput(targetEl, '', [], endLabel, OFFLINE)
      notify(opts, OFFLINE)
      return
    }
    const payload = payloadFn()
    if (payload === null) return
    try {
      const res = unwrapResult(await fn(payload))
      const fmt = formatter(res)
      renderOutput(targetEl, fmt.title, fmt.lines, endLabel, '', fmt.attrs || {})
      notify(opts, doneMsg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderOutput(targetEl, '', [], endLabel, msg)
      notify(opts, msg)
    }
  }

  const statusBtn = button('Check MediaGen status', () => runGenAction(
    ['f15MediaGenStatus', 'mediaGenStatus', 'getMediaGenStatus'],
    () => undefined,
    (res) => ({
      title: 'MediaGen Status · ' + String(res?.tool ?? res?.status ?? 'ready'),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['tool', 'Tool'],
        ['offline_switch', 'Offline switch'],
        ['comfyui', 'ComfyUI'],
        ['wan2gp', 'Wan2GP'],
        ['bridge_service', 'Bridge service'],
      ]),
    }),
    'MediaGen status refreshed.',
    statusOut,
    'End of MediaGen status.'
  ))
  statusBtn.id = 'hgF15GenStatusBtn'

  const bridgeBtn = button('Inspect bridge spec', () => runGenAction(
    ['f15MediaGenBridgeSpec', 'mediaGenBridgeSpec', 'getBridgeSpec'],
    () => undefined,
    (res) => ({
      title: 'Separate-Process Bridge Spec · ' + String(res?.service_name ?? 'hexgenie-mediagen-bridge'),
      lines: summarizeObjectLines(res, [
        ['service_name', 'Service'],
        ['coordinator_sockets_required', 'Coordinator sockets'],
        ['listen', 'Listen'],
        ['apparmor_transition', 'AppArmor transition'],
        ['nftables_egress_default', 'NFTables default'],
        ['upstream_allowlist', 'Upstream allowlist'],
        ['offline_switch_kills', 'Offline switch kills'],
      ]),
    }),
    'MediaGen bridge specification loaded.'
  ))
  bridgeBtn.id = 'hgF15GenBridgeBtn'

  const consentRegBtn = button('Register A6.7 consent', () => runGenAction(
    ['f15MediaGenRegisterConsent', 'mediaGenRegisterConsent', 'registerConsent'],
    () => ({
      subject_id: currentSubject(),
      consent_sha256: currentConsentHash(),
      signer_label: currentSigner(),
      scope: currentScope(),
    }),
    (res) => {
      const rec = (res && typeof res.consent === 'object' && res.consent) ? res.consent : res
      return {
        title: 'Consent Registered · ' + String(rec?.subject_id ?? currentSubject()),
        lines: summarizeObjectLines(rec, [
          ['subject_id', 'Subject ID'],
          ['consent_sha256', 'Consent SHA-256'],
          ['signer_label', 'Signer'],
          ['scope', 'Scope'],
          ['revoked', 'Revoked'],
        ]),
      }
    },
    'A6.7 consent recorded.'
  ))
  consentRegBtn.id = 'hgF15GenConsentRegBtn'

  const consentListBtn = button('List consents', () => runGenAction(
    ['f15MediaGenListConsents', 'mediaGenListConsents', 'listConsents'],
    () => {
      const subject = currentSubject()
      return subject ? { subject_id: subject } : undefined
    },
    (res) => {
      const list = Array.isArray(res?.consents)
        ? res.consents
        : (Array.isArray(res) ? res : [])
      const lines = list.length
        ? list.map((item) => formatScalar(item?.subject_id ?? '') + ' · ' + shortHash(item?.consent_sha256 ?? item?.consent_hash ?? '') + ' · ' + String(item?.scope ?? '') + (item?.revoked ? ' [revoked]' : ' [active]'))
        : ['No consents registered.']
      return {
        title: 'Registered Consents (' + String(list.length) + ')',
        lines,
      }
    },
    'Consent list refreshed.'
  ))
  consentListBtn.id = 'hgF15GenConsentListBtn'

  const consentRevokeBtn = button('Revoke consent', () => runGenAction(
    ['f15MediaGenRevokeConsent', 'mediaGenRevokeConsent', 'revokeConsent'],
    () => ({
      subject_id: currentSubject(),
      consent_sha256: currentConsentHash(),
    }),
    (res) => {
      const rec = (res && typeof res.consent === 'object' && res.consent) ? res.consent : res
      return {
        title: 'Consent Revoked · ' + String(rec?.subject_id ?? currentSubject()),
        lines: summarizeObjectLines(rec, [
          ['subject_id', 'Subject ID'],
          ['consent_sha256', 'Consent SHA-256'],
          ['revoked', 'Revoked'],
        ]),
      }
    },
    'A6.7 consent revoked.'
  ))
  consentRevokeBtn.id = 'hgF15GenConsentRevokeBtn'

  const runBtn = button('Generate media', () => runGenAction(
    ['f15MediaGenGenerate', 'mediaGenGenerate', 'generateMedia'],
    () => {
      const payload = {
        prompt: currentPrompt(),
        backend: currentBackend(),
        output_dir: currentOutDir(),
      }
      const subject = currentSubject()
      const consentHash = currentConsentHash()
      const scope = currentScope()
      if (subject) payload.subject_id = subject
      if (consentHash) {
        payload.consent_sha256 = consentHash
        payload.consent_scope = scope
      }
      return payload
    },
    (res) => {
      const blocked = res?.blocked === true || res?.allowed === false
      return {
        title: 'MediaGen Run · ' + (blocked ? 'BLOCKED' : String(res?.backend_used ?? res?.status ?? 'done')),
        lines: summarizeObjectLines(res, [
          ['ok', 'OK'],
          ['backend_used', 'Backend used'],
          ['fallback_reason', 'Fallback reason'],
          ['gpu_used', 'GPU used'],
          ['paid_usd', 'Paid USD'],
          ['output_dir', 'Output directory'],
          ['output_path', 'Output path'],
          ['reason', 'Reason'],
        ]),
      }
    },
    'MediaGen request completed.'
  ))
  runBtn.id = 'hgF15GenRunBtn'

  const live = isClientLive(opts)
  statusOut.replaceChildren(textNode('p', live ? 'Ready to check MediaGen status.' : OFFLINE, { className: 'quiet' }))
  renderOutput(outEl, '', [], 'End of MediaGen output.', live ? 'Ready for local MediaGen workflows.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Local MediaGen Studio'),
      p('Inspect local generation backends and bridge isolation, manage A6.7 likeness consents, and submit isolated generation jobs.', 'quiet'),
      policyNotice,
      row(statusBtn, bridgeBtn),
      statusOut,
      subjectRow,
      consentHashRow,
      signerRow,
      scopeRow,
      row(consentRegBtn, consentListBtn, consentRevokeBtn),
      promptRow,
      backendRow,
      outDirRow,
      row(runBtn),
      h('MediaGen Output'),
      outEl
    )
    return [section]
  }

  return { panel }
}
