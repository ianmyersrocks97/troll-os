// Charter: 1A-5B, M1-M7, B21, X51, HV4-09 (HANDSFREE_LEVEL = H3).
// Focus 16 — Game Forge & 3D/4D Asset Pipeline Studio.
// Pure browser ES module importing ONLY from './controls.mjs'.
// Offline-first on file://; zero remote assets, zero raw HTML injection, zero idle timers.
import { el, p, h, row, button, input, say } from './controls.mjs'

const OFFLINE = 'Offline on this device — coordinator unavailable.'
const GAME_POLICY_NOTICE = 'Offline-first deterministic game builds. HTML/PWA exports emit a strict CSP header. Engine project exports are text-only: zero Unity binaries shipped (binary_files_emitted: 0).'
const ENGINE_TEXT_ONLY_NOTE = 'Text-only engine export: zero Unity binaries shipped (binary_files_emitted: 0).'
const PIPELINE_POLICY_NOTICE = 'TripoSR stays offline with auto_download: false. SimFoundry and Blender availability are probed without side effects. 4DAnyone stays BLOCKED until weights_license_cleared is true.'

const GAME_GENRES = [
  ['platformer', 'Platformer'],
  ['topdown', 'Top-down'],
  ['puzzle', 'Puzzle'],
  ['arcade', 'Arcade'],
]

const GAME_ENGINES = [
  ['godot', 'Godot (text-only)'],
  ['unity', 'Unity (text-only, zero binaries)'],
]

const RIG_PRESETS = [
  ['biped', 'Biped'],
  ['quadruped', 'Quadruped'],
  ['prop_hinge', 'Prop hinge'],
  ['turntable', 'Turntable'],
]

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

function makeSelectField(labelText, id, options, initialValue, onDraft) {
  const select = el('select', {
    id,
    'aria-label': labelText,
  })
  for (const [val, label] of options) {
    select.append(textNode('option', label, { value: val }))
  }
  select.value = initialValue
  select.onchange = () => { onDraft(select.value) }
  const wrapper = el('label', { className: 'line' }, textNode('span', labelText), select)
  return { wrapper, field: select }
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

function formatScalar(val) {
  if (val == null) return ''
  if (typeof val === 'string' || typeof val === 'number' || typeof val === 'boolean') return String(val)
  try {
    return JSON.stringify(val)
  } catch {
    return String(val)
  }
}

function formatCompactValue(key, val) {
  if (val == null) return ''
  if (key === 'project' && typeof val === 'object' && !Array.isArray(val)) {
    const title = val.title != null && val.title !== '' ? String(val.title) : 'Untitled'
    const meta = []
    if (val.genre != null && val.genre !== '') meta.push(String(val.genre))
    if (Array.isArray(val.levels)) {
      const n = val.levels.length
      meta.push(n + (n === 1 ? ' level' : ' levels'))
    }
    return meta.length ? title + ' (' + meta.join(', ') + ')' : title
  }
  if (key === 'replay' && Array.isArray(val)) {
    return val.length + (val.length === 1 ? ' step' : ' steps')
  }
  if (key === 'runs' && Array.isArray(val)) {
    return val.length + (val.length === 1 ? ' run' : ' runs')
  }
  if (key === 'levels' && Array.isArray(val)) {
    if (!val.length) return '0 levels'
    if (val.every((x) => typeof x === 'string')) return val.join(', ')
    const items = val.map((item, idx) => {
      if (!item || typeof item !== 'object') return null
      const ratio = item.target_ratio ?? item.ratio
      const faces = item.faces
      if (ratio === undefined && faces === undefined) return null
      const parts = ['lod' + String(item.level ?? idx)]
      if (ratio !== undefined) parts.push('ratio=' + String(ratio))
      if (faces !== undefined) parts.push('faces=' + String(faces))
      return parts.join(' ')
    })
    if (items.every((s) => s !== null)) return items.join(', ')
    return val.length + (val.length === 1 ? ' level' : ' levels')
  }
  if (key === 'files' && Array.isArray(val)) {
    if (val.length > 8) return val.length + ' files'
    const names = val.map((item) => {
      if (typeof item === 'string') return item
      if (item && typeof item === 'object') {
        if (item.rel_path) return String(item.rel_path)
        if (item.path) return String(item.path)
      }
      return null
    })
    if (names.length && names.every((s) => s !== null)) return names.join(', ')
    return val.length + (val.length === 1 ? ' file' : ' files')
  }
  if (key === 'bones' && Array.isArray(val)) {
    const count = val.length + (val.length === 1 ? ' bone' : ' bones')
    if (!val.length) return count
    const names = val
      .map((b) => (typeof b === 'string' ? b : (b && typeof b === 'object' && b.name ? String(b.name) : null)))
      .filter((s) => s !== null)
    if (!names.length) return count
    if (names.length <= 4) return count + ' (' + names.join(', ') + ')'
    return count + ' (' + names.slice(0, 4).join(', ') + ', ...)'
  }
  if (key === 'license_block_reasons' && Array.isArray(val)) {
    return val.map((x) => formatScalar(x)).join('; ')
  }
  if (key === 'blender_command_preview' && Array.isArray(val)) {
    return val.map((x) => String(x)).join(' ')
  }
  if (key === 'opengame' && typeof val === 'object' && !Array.isArray(val)) {
    const parts = []
    if (Object.prototype.hasOwnProperty.call(val, 'available')) parts.push('available=' + String(val.available))
    if (val.license) parts.push('license=' + String(val.license))
    if (val.pinned_commit) parts.push('commit=' + String(val.pinned_commit))
    if (Object.prototype.hasOwnProperty.call(val, 'package_count')) parts.push('packages=' + String(val.package_count))
    if (parts.length) return parts.join(', ')
  }
  if (Array.isArray(val) && val.every((x) => x == null || typeof x === 'string' || typeof x === 'number' || typeof x === 'boolean')) {
    return val.map((x) => String(x)).join(', ')
  }
  return formatScalar(val)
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
      const formatted = formatCompactValue(key, obj[key])
      if (formatted !== '') lines.push(label + ': ' + formatted)
    }
  }
  for (const [key, val] of Object.entries(obj)) {
    if (seen.has(key) || val === undefined || val === null || val === '') continue
    const formatted = formatCompactValue(key, val)
    if (formatted !== '') lines.push(key + ': ' + formatted)
  }
  return lines.length ? lines : ['No details returned.']
}

function appendSectionLines(lines, label, info) {
  if (info === undefined || info === null || info === '') return
  if (typeof info !== 'object') {
    lines.push(label + ': ' + String(info))
    return
  }
  const parts = []
  if (Object.prototype.hasOwnProperty.call(info, 'available')) parts.push('available=' + String(info.available))
  if (Object.prototype.hasOwnProperty.call(info, 'status')) parts.push('status=' + String(info.status))
  if (Object.prototype.hasOwnProperty.call(info, 'auto_download')) parts.push('auto_download=' + String(info.auto_download))
  if (Object.prototype.hasOwnProperty.call(info, 'weights_license_cleared')) parts.push('weights_license_cleared=' + String(info.weights_license_cleared))
  if (Object.prototype.hasOwnProperty.call(info, 'server_execution_allowed')) parts.push('server_execution_allowed=' + String(info.server_execution_allowed))
  if (info.reason) parts.push('reason=' + formatScalar(info.reason))
  if (Array.isArray(info.license_block_reasons) && info.license_block_reasons.length) {
    parts.push('license_block_reasons=' + formatCompactValue('license_block_reasons', info.license_block_reasons))
  }
  lines.push(label + ': ' + (parts.length ? parts.join(', ') : formatScalar(info)))
}

// ---- Panel 1: Game Forge Studio ---------------------------------------------------------------------------

export function createGameForgePanel(api = {}) {
  const section = el('section', {
    id: 'f16-gameforge',
    'data-f16-panel': 'gameforge',
    'aria-label': 'Game Forge Studio',
  })

  const policyNotice = el('div', { id: 'hgF16GameNotice', className: 'hold-frame' },
    textNode('strong', 'Game Forge Policy'),
    textNode('p', GAME_POLICY_NOTICE, { className: 'quiet' }))

  const statusOut = el('div', { id: 'hgF16GameStatusOut', 'aria-live': 'polite' })
  const outEl = el('div', { id: 'hgF16GameOut', 'aria-live': 'polite' })

  let genreDraft = 'platformer'
  const { wrapper: genreRow, field: genreSelect } = makeSelectField(
    'Game genre',
    'hgF16GameGenreSelect',
    GAME_GENRES,
    'platformer',
    (v) => { genreDraft = v }
  )

  let titleDraft = 'Sample Game'
  const titleRow = input('Game title', 'Sample Game', (v) => { titleDraft = v }, 120)
  const titleInput = attachFieldId(titleRow, 'hgF16GameTitleInput', { placeholder: 'e.g. Harbor Run' })

  let outDirDraft = 'game_out'
  const outDirRow = input('Output directory', 'game_out', (v) => { outDirDraft = v }, 260)
  const outDirInput = attachFieldId(outDirRow, 'hgF16GameOutDirInput', { placeholder: 'e.g. game_out' })

  let engineDraft = 'godot'
  const { wrapper: engineRow, field: engineSelect } = makeSelectField(
    'Export engine',
    'hgF16GameEngineSelect',
    GAME_ENGINES,
    'godot',
    (v) => { engineDraft = v }
  )
  const engineNote = textNode('p', ENGINE_TEXT_ONLY_NOTE, { className: 'quiet' })

  function currentGenre() {
    return String(genreSelect?.value ?? genreDraft ?? '').trim() || 'platformer'
  }
  function currentTitle() {
    return String(titleInput?.value ?? titleDraft ?? '').trim() || 'Sample Game'
  }
  function currentOutDir() {
    return String(outDirInput?.value ?? outDirDraft ?? '').trim() || 'game_out'
  }
  function currentEngine() {
    return String(engineSelect?.value ?? engineDraft ?? '').trim() || 'godot'
  }

  async function runGameAction(methodNames, payloadFn, formatter, doneMsg, targetEl = outEl, endLabel = 'End of Game Forge output.') {
    const client = getClient(api)
    const fn = resolveMethod(client, ...methodNames)
    if (!(isClientLive(api) && fn)) {
      renderOutput(targetEl, '', [], endLabel, OFFLINE)
      notify(api, OFFLINE)
      return
    }
    const payload = payloadFn()
    if (payload === null) return
    try {
      const res = unwrapResult(await fn(payload))
      const fmt = formatter(res)
      renderOutput(targetEl, fmt.title, fmt.lines, endLabel, '', fmt.attrs || {})
      notify(api, doneMsg)
    } catch (e) {
      const msg = String(e?.message ?? e)
      renderOutput(targetEl, '', [], endLabel, msg)
      notify(api, msg)
    }
  }

  const statusBtn = button('Refresh Status', () => runGameAction(
    ['f16GameStatus'],
    () => undefined,
    (res) => ({
      title: 'Game Forge Status · ' + (res?.ok === false ? 'unavailable' : 'ready'),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['tool', 'Tool'],
        ['genres', 'Genres'],
        ['exporters', 'Exporters'],
        ['playtest_ready', 'Playtest ready'],
        ['opengame', 'OpenGame'],
        ['paid_usd', 'paid_usd'],
      ]),
    }),
    'Game Forge status refreshed.',
    statusOut,
    'End of Game Forge status.'
  ))
  statusBtn.id = 'hgF16GameStatusBtn'

  const validateBtn = button('Validate Sample', () => runGameAction(
    ['f16GameValidate'],
    () => ({ sample: true, genre: currentGenre(), title: currentTitle() }),
    (res) => ({
      title: 'Sample Validation · ' + (res?.ok === false ? 'invalid' : 'valid'),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['project', 'Project'],
      ]),
    }),
    'Sample validation completed.'
  ))
  validateBtn.id = 'hgF16GameValidateBtn'

  const playtestBtn = button('Run Playtest (HIVE-398)', () => runGameAction(
    ['f16GamePlaytest'],
    () => ({ genre: currentGenre(), title: currentTitle() }),
    (res) => {
      const failed = res?.ok === false
        || res?.reachable === false
        || res?.softlock_detected === true
        || res?.collision_invariants_ok === false
        || (typeof res?.completion_rate === 'number' && res.completion_rate <= 0)
      return {
        title: 'Playtest (HIVE-398) · ' + (failed ? 'failed' : 'passed'),
        lines: summarizeObjectLines(res, [
          ['ok', 'OK'],
          ['capability', 'Capability'],
          ['genre', 'Genre'],
          ['level_id', 'Level ID'],
          ['seeds_run', 'Seeds run'],
          ['reachable', 'Reachable'],
          ['softlock_detected', 'Softlock detected'],
          ['collision_invariants_ok', 'Collision invariants OK'],
          ['completion_rate', 'Completion rate'],
          ['avg_ticks', 'Avg ticks'],
          ['min_moves_to_goal', 'Min moves to goal'],
          ['par_ratio', 'Par ratio'],
          ['difficulty_band', 'Difficulty band'],
          ['replay_sha256', 'replay_sha256'],
          ['replay', 'Replay'],
          ['runs', 'Runs'],
        ]),
      }
    },
    'Playtest (HIVE-398) completed.'
  ))
  playtestBtn.id = 'hgF16GamePlaytestBtn'

  const exportHtmlBtn = button('Export HTML/PWA', () => runGameAction(
    ['f16GameExportHtml'],
    () => ({
      genre: currentGenre(),
      title: currentTitle(),
      output_dir: currentOutDir(),
    }),
    (res) => ({
      title: 'HTML/PWA Export · ' + String(res?.html_path ?? currentOutDir()),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['exporter', 'Exporter'],
        ['html_path', 'HTML path'],
        ['manifest_path', 'Manifest path'],
        ['csp', 'CSP'],
        ['files', 'Files'],
        ['paid_usd', 'paid_usd'],
      ]),
    }),
    'HTML/PWA export completed.'
  ))
  exportHtmlBtn.id = 'hgF16GameExportHtmlBtn'

  const exportEngineBtn = button('Export Engine Project', () => runGameAction(
    ['f16GameExportEngine'],
    () => ({
      genre: currentGenre(),
      title: currentTitle(),
      engine: currentEngine(),
      output_dir: currentOutDir(),
    }),
    (res) => {
      const attrs = {}
      if (res && typeof res === 'object' && Object.prototype.hasOwnProperty.call(res, 'binary_files_emitted') && res.binary_files_emitted !== undefined && res.binary_files_emitted !== null) {
        attrs['data-binary-files-emitted'] = String(res.binary_files_emitted)
      }
      return {
        title: 'Engine Project Export · ' + String(res?.exporter ?? currentEngine()),
        lines: summarizeObjectLines(res, [
          ['ok', 'OK'],
          ['exporter', 'Exporter'],
          ['output_dir', 'Output directory'],
          ['binary_files_emitted', 'binary_files_emitted'],
          ['files', 'Files'],
        ]),
        attrs,
      }
    },
    'Engine project export completed.'
  ))
  exportEngineBtn.id = 'hgF16GameExportEngineBtn'

  const live = isClientLive(api)
  statusOut.replaceChildren(textNode('p', live ? 'Ready to refresh Game Forge status.' : OFFLINE, { className: 'quiet' }))
  renderOutput(outEl, '', [], 'End of Game Forge output.', live ? 'Ready to validate, playtest, or export local games.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('Game Forge Studio'),
      p('Validate game samples, run the HIVE-398 deterministic playtest, and export CSP-hardened HTML/PWA or text-only engine projects.', 'quiet'),
      policyNotice,
      row(statusBtn),
      statusOut,
      genreRow,
      titleRow,
      outDirRow,
      engineRow,
      engineNote,
      row(validateBtn, playtestBtn),
      row(exportHtmlBtn, exportEngineBtn),
      h('Game Forge Output'),
      outEl
    )
    return [section]
  }

  return { panel }
}

// ---- Panel 2: 3D & 4D Pipeline Studio ---------------------------------------------------------------------

export function createPipeline3DPanel(api = {}) {
  const section = el('section', {
    id: 'f16-pipeline3d',
    'data-f16-panel': 'pipeline3d',
    'aria-label': '3D and 4D Pipeline Studio',
  })

  const policyNotice = el('div', { id: 'hgF163dNotice', className: 'hold-frame' },
    textNode('strong', '3D & 4D Pipeline License Policy'),
    textNode('p', PIPELINE_POLICY_NOTICE, { className: 'quiet' }))

  const statusOut = el('div', { id: 'hgF163dStatusOut', 'aria-live': 'polite' })
  const outEl = el('div', { id: 'hgF163dOut', 'aria-live': 'polite' })

  let meshPathDraft = 'mesh.obj'
  const meshPathRow = input('Mesh path', 'mesh.obj', (v) => { meshPathDraft = v }, 260)
  const meshPathInput = attachFieldId(meshPathRow, 'hgF163dMeshPathInput', { placeholder: 'e.g. mesh.obj' })

  let lodOutDirDraft = 'lod_out'
  const lodOutDirRow = input('LOD output directory', 'lod_out', (v) => { lodOutDirDraft = v }, 260)
  const lodOutDirInput = attachFieldId(lodOutDirRow, 'hgF163dLodOutDirInput', { placeholder: 'e.g. lod_out' })

  let rigPresetDraft = 'biped'
  const { wrapper: rigPresetRow, field: rigPresetSelect } = makeSelectField(
    'Rig preset',
    'hgF163dRigPresetSelect',
    RIG_PRESETS,
    'biped',
    (v) => { rigPresetDraft = v }
  )

  function currentMeshPath() {
    return String(meshPathInput?.value ?? meshPathDraft ?? '').trim() || 'mesh.obj'
  }
  function currentLodOutDir() {
    return String(lodOutDirInput?.value ?? lodOutDirDraft ?? '').trim() || 'lod_out'
  }
  function currentRigPreset() {
    return String(rigPresetSelect?.value ?? rigPresetDraft ?? '').trim() || 'biped'
  }

  async function run3dAction(methodNames, payloadFn, formatter, doneMsg, targetEl = outEl, endLabel = 'End of 3D/4D pipeline output.', onError = null) {
    const client = getClient(api)
    const fn = resolveMethod(client, ...methodNames)
    if (!(isClientLive(api) && fn)) {
      renderOutput(targetEl, '', [], endLabel, OFFLINE)
      notify(api, OFFLINE)
      return
    }
    const payload = payloadFn()
    if (payload === null) return
    try {
      const res = unwrapResult(await fn(payload))
      const fmt = formatter(res)
      renderOutput(targetEl, fmt.title, fmt.lines, endLabel, '', fmt.attrs || {})
      notify(api, doneMsg)
    } catch (e) {
      if (typeof onError === 'function') {
        const fmt = onError(e)
        if (fmt) {
          renderOutput(targetEl, fmt.title, fmt.lines, endLabel, '', fmt.attrs || {})
          notify(api, fmt.notice || fmt.title)
          return
        }
      }
      const msg = String(e?.message ?? e)
      renderOutput(targetEl, '', [], endLabel, msg)
      notify(api, msg)
    }
  }

  const statusBtn = button('Refresh Status', () => run3dAction(
    ['f163dStatus'],
    () => undefined,
    (res) => {
      const lines = []
      const seen = new Set(['triposr', 'simfoundry', 'blender', 'four_d_anyone'])
      if (res && typeof res === 'object') {
        const rest = {}
        for (const [k, v] of Object.entries(res)) {
          if (!seen.has(k)) rest[k] = v
        }
        const topLines = summarizeObjectLines(rest, [
          ['ok', 'OK'],
          ['tool', 'Tool'],
          ['trimesh_available', 'Trimesh available'],
          ['manifold3d_available', 'Manifold3D available'],
          ['blender_available', 'Blender available'],
        ])
        for (const ln of topLines) {
          if (ln !== 'No details returned.') lines.push(ln)
        }
      }
      appendSectionLines(lines, 'TripoSR', res?.triposr)
      appendSectionLines(lines, 'SimFoundry', res?.simfoundry)
      appendSectionLines(lines, 'Blender', res?.blender)
      appendSectionLines(lines, '4DAnyone', res?.four_d_anyone)
      return {
        title: '3D/4D Pipeline Status · ' + (res?.ok === false ? 'unavailable' : 'ready'),
        lines,
      }
    },
    '3D/4D pipeline status refreshed.',
    statusOut,
    'End of 3D/4D pipeline status.'
  ))
  statusBtn.id = 'hgF163dStatusBtn'

  const validateBtn = button('Validate Watertight', () => run3dAction(
    ['f163dValidateMesh'],
    () => ({ path: currentMeshPath() }),
    (res) => ({
      title: 'Watertight Check · ' + (res?.is_watertight === false || res?.ok === false ? 'failed' : 'passed'),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['path', 'Path'],
        ['is_watertight', 'Watertight'],
        ['manifold_valid', 'Manifold'],
        ['is_winding_consistent', 'Winding consistent'],
        ['vertices', 'Vertices'],
        ['faces', 'Faces'],
        ['euler_number', 'Euler number'],
        ['degenerate_faces', 'Degenerate faces'],
        ['volume', 'Volume'],
        ['sha256', 'SHA-256'],
      ]),
    }),
    'Watertight mesh validation completed.'
  ))
  validateBtn.id = 'hgF163dValidateBtn'

  const lodBtn = button('Generate LOD Chain', () => run3dAction(
    ['f163dLod'],
    () => ({
      src_path: currentMeshPath(),
      dst_dir: currentLodOutDir(),
    }),
    (res) => ({
      title: 'LOD Chain · ' + String(res?.output_dir ?? currentLodOutDir()),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['source_path', 'Source path'],
        ['source_unchanged', 'Source unchanged'],
        ['levels', 'LOD levels'],
      ]),
    }),
    'LOD chain generation completed.'
  ))
  lodBtn.id = 'hgF163dLodBtn'

  const rigPlanBtn = button('Build Rig Plan', () => run3dAction(
    ['f163dRigPlan'],
    () => ({
      mesh_path: currentMeshPath(),
      rig_preset: currentRigPreset(),
    }),
    (res) => ({
      title: 'Rig Plan · ' + String(res?.rig_preset ?? currentRigPreset()),
      lines: summarizeObjectLines(res, [
        ['ok', 'OK'],
        ['mesh_path', 'Mesh path'],
        ['rig_preset', 'Rig preset'],
        ['bones', 'Bones'],
        ['blender_command_preview', 'Blender command preview'],
      ]),
    }),
    'Rig plan built.'
  ))
  rigPlanBtn.id = 'hgF163dRigPlanBtn'

  const fourDAnyoneBtn = button('Run 4DAnyone', () => run3dAction(
    ['f163d4dAnyoneRun'],
    () => ({
      video_path: currentMeshPath(),
      output_dir: currentLodOutDir(),
    }),
    (res) => {
      const blocked = res?.weights_license_cleared === false
        || res?.blocked === true
        || res?.allowed === false
        || res?.status === 'blocked'
        || res?.status_code === 403
      const lines = summarizeObjectLines(res, [
        ['weights_license_cleared', 'weights_license_cleared'],
        ['license_block_reasons', 'License block reasons'],
        ['detail', 'Detail'],
        ['reason', 'Reason'],
      ])
      return {
        title: '4DAnyone · ' + (blocked ? 'BLOCKED (license gate)' : String(res?.status ?? 'done')),
        lines,
        attrs: { 'data-license-blocked': String(blocked) },
      }
    },
    '4DAnyone license gate checked.',
    outEl,
    'End of 3D/4D pipeline output.',
    (err) => {
      const msg = String(err?.message ?? err)
      const status = err?.status ?? err?.statusCode ?? null
      const body = (err?.body && typeof err.body === 'object') ? err.body : null
      const isGate = status === 403 || body?.weights_license_cleared === false
      if (!isGate) return null
      const lines = [
        'Status: blocked',
        ...(status != null ? ['HTTP status: ' + String(status)] : []),
      ]
      if (body && Object.prototype.hasOwnProperty.call(body, 'weights_license_cleared') && body.weights_license_cleared !== undefined && body.weights_license_cleared !== null) {
        lines.push('weights_license_cleared: ' + String(body.weights_license_cleared))
      }
      if (body?.detail != null && body.detail !== '') {
        lines.push('Detail: ' + formatCompactValue('detail', body.detail))
      }
      if (body?.reason != null && body.reason !== '') {
        lines.push('Reason: ' + formatCompactValue('reason', body.reason))
      }
      if ((body?.detail == null || body.detail === '') && (body?.reason == null || body.reason === '') && msg) {
        lines.push('Detail: ' + msg)
      }
      if (Array.isArray(body?.license_block_reasons) && body.license_block_reasons.length) {
        lines.push('License block reasons: ' + formatCompactValue('license_block_reasons', body.license_block_reasons))
      }
      return {
        title: '4DAnyone · BLOCKED (license gate)',
        lines,
        attrs: { 'data-license-blocked': 'true' },
        notice: '4DAnyone is BLOCKED pending license clearance.',
      }
    }
  ))
  fourDAnyoneBtn.id = 'hgF163d4dAnyoneBtn'

  const live = isClientLive(api)
  statusOut.replaceChildren(textNode('p', live ? 'Ready to refresh 3D/4D pipeline status.' : OFFLINE, { className: 'quiet' }))
  renderOutput(outEl, '', [], 'End of 3D/4D pipeline output.', live ? 'Ready for local mesh checks, LOD chains, and rig planning.' : OFFLINE)

  function panel() {
    section.replaceChildren(
      h('3D & 4D Pipeline Studio'),
      p('Check local 3D/4D tool availability, validate watertight meshes, generate LOD chains, build rig plans, and inspect the 4DAnyone license gate.', 'quiet'),
      policyNotice,
      row(statusBtn),
      statusOut,
      meshPathRow,
      lodOutDirRow,
      rigPresetRow,
      row(validateBtn, lodBtn),
      row(rigPlanBtn, fourDAnyoneBtn),
      h('3D & 4D Pipeline Output'),
      outEl
    )
    return [section]
  }

  return { panel }
}
