// Focus 16 — Game Forge & 3D/4D Asset Pipeline Studio UI tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus16-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import * as focus16 from './focus16-panels.mjs'
import {
  createGameForgePanel,
  createPipeline3DPanel,
} from './focus16-panels.mjs'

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

function optionValues(selectNode) {
  return (selectNode._children || [])
    .filter((ch) => ch.tagName === 'OPTION')
    .map((ch) => ch.value)
}

test('exact exports, data-f16-panel attrs, selectors, notices, and offline fallback', async () => {
  assert.deepEqual(
    Object.keys(focus16).sort(),
    ['createGameForgePanel', 'createPipeline3DPanel']
  )

  const gameNodes = createGameForgePanel({}).panel()
  const pipeNodes = createPipeline3DPanel({ coordinator: { isLive: () => false } }).panel()

  assert.equal(gameNodes[0].id, 'f16-gameforge')
  assert.equal(gameNodes[0].getAttribute('data-f16-panel'), 'gameforge')
  assert.equal(gameNodes[0].getAttribute('aria-label'), 'Game Forge Studio')

  assert.equal(pipeNodes[0].id, 'f16-pipeline3d')
  assert.equal(pipeNodes[0].getAttribute('data-f16-panel'), 'pipeline3d')
  assert.equal(pipeNodes[0].getAttribute('aria-label'), '3D and 4D Pipeline Studio')

  // Selector options match spec
  assert.deepEqual(optionValues(document.getElementById('hgF16GameGenreSelect')), ['platformer', 'topdown', 'puzzle', 'arcade'])
  assert.deepEqual(optionValues(document.getElementById('hgF16GameEngineSelect')), ['godot', 'unity'])
  assert.deepEqual(optionValues(document.getElementById('hgF163dRigPresetSelect')), ['biped', 'quadruped', 'prop_hinge', 'turntable'])

  // Accessible labels on controls
  for (const id of [
    'hgF16GameGenreSelect', 'hgF16GameTitleInput', 'hgF16GameOutDirInput', 'hgF16GameEngineSelect',
    'hgF163dMeshPathInput', 'hgF163dLodOutDirInput', 'hgF163dRigPresetSelect',
  ]) {
    assert.ok(document.getElementById(id).getAttribute('aria-label'), 'aria-label present on ' + id)
  }

  // Policy notices
  const gameText = collectText(gameNodes[0])
  const pipeText = collectText(pipeNodes[0])
  assert.ok(gameText.includes('zero Unity binaries shipped'))
  assert.ok(gameText.includes('binary_files_emitted: 0'))
  assert.ok(gameText.includes('CSP header'))
  assert.ok(pipeText.includes('auto_download: false'))
  assert.ok(pipeText.includes('weights_license_cleared'))

  // Offline notices on initial render
  for (const id of [
    'hgF16GameStatusOut', 'hgF16GameOut',
    'hgF163dStatusOut', 'hgF163dOut',
  ]) {
    assert.ok(/offline/i.test(collectText(document.getElementById(id))), 'offline notice in ' + id)
  }

  // Coordinator null also renders offline and every button click stays graceful
  createGameForgePanel({ coordinator: null }).panel()
  createPipeline3DPanel({ coordinator: { isLive: () => false } }).panel()
  for (const btnId of [
    'hgF16GameStatusBtn', 'hgF16GameValidateBtn', 'hgF16GamePlaytestBtn', 'hgF16GameExportHtmlBtn', 'hgF16GameExportEngineBtn',
    'hgF163dStatusBtn', 'hgF163dValidateBtn', 'hgF163dLodBtn', 'hgF163dRigPlanBtn', 'hgF163d4dAnyoneBtn',
  ]) {
    await document.getElementById(btnId).click()
  }
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF16GameStatusOut'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF16GameOut'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF163dStatusOut'))))
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF163dOut'))))
})

test('Game Forge panel: status, validate, playtest, HTML/PWA export, Godot & Unity text-only exports', async () => {
  const calls = []
  const replaySha = 'a1b2c3d4e5f60718293a4b5c6d7e8f9011223344556677889900aabbccddeeff'
  const cspHeader = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;"
  const api = {
    coordinator: {
      isLive: () => true,
      f16GameStatus: async () => {
        calls.push(['status'])
        return {
          ok: true,
          tool: 'f16_game',
          genres: ['platformer', 'topdown', 'puzzle', 'arcade'],
          exporters: ['html', 'godot', 'unity'],
          playtest_ready: true,
          opengame: { available: false, license: 'Apache-2.0', pinned_commit: '7fb78d3', package_count: 0 },
          paid_usd: 0.0,
        }
      },
      f16GameValidate: async (p) => {
        calls.push(['validate', p])
        return {
          ok: true,
          project: { title: p.title, genre: p.genre, levels: [{ id: 'level-0' }, { id: 'level-1' }] },
        }
      },
      f16GamePlaytest: async (p) => {
        calls.push(['playtest', p])
        return {
          ok: true,
          capability: 'HIVE-398',
          genre: p.genre,
          level_id: 'level-0',
          seeds_run: [42, 43],
          reachable: true,
          softlock_detected: false,
          collision_invariants_ok: true,
          completion_rate: 1.0,
          avg_ticks: 18,
          min_moves_to_goal: 12,
          par_ratio: 0.9,
          difficulty_band: 'easy',
          replay_sha256: replaySha,
          replay: [{ tick: 1, pos: [1, 0], action: 'right', collected: 0 }, { tick: 2, pos: [2, 0], action: 'right', collected: 1 }],
          runs: [{ seed: 42, completed: true, ticks: 18 }, { seed: 43, completed: true, ticks: 18 }],
        }
      },
      f16GameExportHtml: async (p) => {
        calls.push(['exportHtml', p])
        return {
          ok: true,
          exporter: 'html',
          html_path: p.output_dir + '/index.html',
          manifest_path: p.output_dir + '/manifest.json',
          csp: cspHeader,
          files: [
            { path: p.output_dir + '/index.html', bytes: 4200, sha256: 'abc' },
            { path: p.output_dir + '/manifest.json', bytes: 180, sha256: 'def' },
          ],
          paid_usd: 0.0,
        }
      },
      f16GameExportEngine: async (p) => {
        calls.push(['exportEngine', p])
        const files = p.engine === 'godot'
          ? [{ rel_path: 'project.godot', bytes: 200, sha256: 'aaa' }, { rel_path: 'scenes/main.tscn', bytes: 180, sha256: 'bbb' }]
          : [{ rel_path: 'Packages/manifest.json', bytes: 28, sha256: 'ccc' }, { rel_path: 'Assets/Scripts/PlayerController.cs', bytes: 512, sha256: 'ddd' }]
        return {
          ok: true,
          exporter: p.engine,
          output_dir: p.output_dir,
          binary_files_emitted: 0,
          files,
          paid_usd: 0.0,
        }
      },
    },
  }

  createGameForgePanel(api).panel()
  document.getElementById('hgF16GameGenreSelect').value = 'puzzle'
  document.getElementById('hgF16GameTitleInput').value = 'Lantern Logic'
  document.getElementById('hgF16GameOutDirInput').value = 'build_game'

  await document.getElementById('hgF16GameStatusBtn').click()
  const statusText = collectText(document.getElementById('hgF16GameStatusOut'))
  assert.ok(statusText.includes('f16_game'))
  assert.ok(statusText.includes('Exporters: html, godot, unity'))
  assert.ok(statusText.includes('Playtest ready: true'))
  assert.ok(statusText.includes('available=false, license=Apache-2.0, commit=7fb78d3, packages=0'))
  assert.ok(!statusText.includes('binary_files_emitted'))

  await document.getElementById('hgF16GameValidateBtn').click()
  const valCall = calls.find((c) => c[0] === 'validate')
  assert.deepEqual(valCall[1], { sample: true, genre: 'puzzle', title: 'Lantern Logic' })
  const valText = collectText(document.getElementById('hgF16GameOut'))
  assert.ok(valText.includes('Sample Validation · valid'))
  assert.ok(valText.includes('Project: Lantern Logic (puzzle, 2 levels)'))

  await document.getElementById('hgF16GamePlaytestBtn').click()
  const ptText = collectText(document.getElementById('hgF16GameOut'))
  assert.ok(ptText.includes('Playtest (HIVE-398) · passed'))
  assert.ok(ptText.includes('Seeds run: 42, 43'))
  assert.ok(ptText.includes('Reachable: true'))
  assert.ok(ptText.includes('Completion rate: 1'))
  assert.ok(ptText.includes('Replay: 2 steps'))
  assert.ok(ptText.includes('Runs: 2 runs'))
  assert.ok(ptText.includes(replaySha))

  await document.getElementById('hgF16GameExportHtmlBtn').click()
  const htmlCall = calls.find((c) => c[0] === 'exportHtml')
  assert.deepEqual(htmlCall[1], { genre: 'puzzle', title: 'Lantern Logic', output_dir: 'build_game' })
  const htmlText = collectText(document.getElementById('hgF16GameOut'))
  assert.ok(htmlText.includes('HTML/PWA Export · build_game/index.html'))
  assert.ok(htmlText.includes('Manifest path: build_game/manifest.json'))
  assert.ok(htmlText.includes(cspHeader))
  assert.ok(htmlText.includes('build_game/index.html, build_game/manifest.json'))
  assert.ok(!htmlText.includes('binary_files_emitted'), 'must not fabricate binary_files_emitted on HTML export')

  // Godot export
  document.getElementById('hgF16GameEngineSelect').value = 'godot'
  await document.getElementById('hgF16GameExportEngineBtn').click()
  const godotCall = calls.filter((c) => c[0] === 'exportEngine')[0]
  assert.equal(godotCall[1].engine, 'godot')
  const godotText = collectText(document.getElementById('hgF16GameOut'))
  assert.ok(godotText.includes('Engine Project Export · godot'))
  assert.ok(godotText.includes('binary_files_emitted: 0'))
  assert.ok(godotText.includes('project.godot, scenes/main.tscn'))

  // Unity text-only export
  document.getElementById('hgF16GameEngineSelect').value = 'unity'
  await document.getElementById('hgF16GameExportEngineBtn').click()
  const unityCall = calls.filter((c) => c[0] === 'exportEngine')[1]
  assert.equal(unityCall[1].engine, 'unity')
  const unityText = collectText(document.getElementById('hgF16GameOut'))
  assert.ok(unityText.includes('Engine Project Export · unity'))
  assert.ok(unityText.includes('binary_files_emitted: 0'))
  assert.ok(unityText.includes('Packages/manifest.json, Assets/Scripts/PlayerController.cs'))
  const frame = document.getElementById('hgF16GameOut').querySelector('[data-binary-files-emitted="0"]')
  assert.ok(frame, 'data-binary-files-emitted="0" set on engine export frame')
})

test('Playtest verdict: unreachable/softlocked run renders failed instead of passed', async () => {
  const api = {
    coordinator: {
      isLive: () => true,
      f16GamePlaytest: async () => ({
        ok: true,
        capability: 'HIVE-398',
        reachable: false,
        softlock_detected: true,
        collision_invariants_ok: true,
        completion_rate: 0,
        difficulty_band: 'unwinnable',
      }),
    },
  }
  createGameForgePanel(api).panel()
  await document.getElementById('hgF16GamePlaytestBtn').click()
  const ptText = collectText(document.getElementById('hgF16GameOut'))
  assert.ok(ptText.includes('Playtest (HIVE-398) · failed'), 'expected failed verdict, got: ' + ptText)
  assert.ok(!ptText.includes('Playtest (HIVE-398) · passed'), 'must not report passed')
  assert.ok(ptText.includes('Difficulty band: unwinnable'))
})

test('Zero fabrication: omitted binary_files_emitted and auto_download are not synthesized', async () => {
  const api = {
    coordinator: {
      isLive: () => true,
      f16GameExportEngine: async (p) => ({
        ok: true,
        exporter: p.engine,
        output_dir: p.output_dir,
        files: [{ rel_path: 'project.godot', bytes: 100, sha256: 'abc' }],
      }),
      f163dStatus: async () => ({
        ok: true,
        tool: 'f16_3d',
        trimesh_available: true,
        manifold3d_available: true,
        blender_available: false,
        triposr: { available: false },
        simfoundry: { available: false },
        four_d_anyone: { available: false, weights_license_cleared: false, license_block_reasons: ['gate active'] },
      }),
    },
  }
  createGameForgePanel(api).panel()
  createPipeline3DPanel(api).panel()

  await document.getElementById('hgF16GameExportEngineBtn').click()
  const engineOut = document.getElementById('hgF16GameOut')
  assert.ok(!collectText(engineOut).includes('binary_files_emitted'), 'must not synthesize binary_files_emitted')
  assert.equal(engineOut.querySelector('[data-binary-files-emitted="0"]'), null, 'must not synthesize data-binary-files-emitted')

  await document.getElementById('hgF163dStatusBtn').click()
  assert.ok(!collectText(document.getElementById('hgF163dStatusOut')).includes('auto_download'), 'must not synthesize auto_download')
})

test('Pipeline 3D panel: status, validate-mesh, LOD, rig-plan, and 4DAnyone license gate', async () => {
  const calls = []
  let mode = 'resolved_blocked'
  const api = {
    coordinator: {
      isLive: () => true,
      f163dStatus: async () => {
        calls.push(['status'])
        return {
          ok: true,
          tool: 'f16_3d',
          trimesh_available: true,
          manifold3d_available: true,
          blender_available: false,
          triposr: { available: false, auto_download: false },
          simfoundry: { available: true },
          four_d_anyone: {
            available: false,
            weights_license_cleared: false,
            server_execution_allowed: false,
            license_block_reasons: ['GVHMR non-commercial', 'Sapiens2 MHR70 prohibited uses'],
          },
        }
      },
      f163dValidateMesh: async (p) => {
        calls.push(['validateMesh', p])
        return {
          ok: true,
          path: p.path,
          is_watertight: true,
          manifold_valid: true,
          is_winding_consistent: true,
          vertices: 8,
          faces: 12,
          euler_number: 2,
          degenerate_faces: 0,
          volume: 8.0,
          sha256: 'deadbeef',
        }
      },
      f163dLod: async (p) => {
        calls.push(['lod', p])
        return {
          ok: true,
          source_path: p.src_path,
          source_unchanged: true,
          levels: [
            { level: 0, target_ratio: 1.0, path: 'crate_lods/crate_lod0.stl', faces: 12, vertices: 8 },
            { level: 1, target_ratio: 0.5, path: 'crate_lods/crate_lod1.stl', faces: 6, vertices: 6 },
          ],
        }
      },
      f163dRigPlan: async (p) => {
        calls.push(['rigPlan', p])
        return {
          ok: true,
          mesh_path: p.mesh_path,
          rig_preset: p.rig_preset,
          bones: [
            { name: 'base', parent: null, head: [0, 0, 0], tail: [0, 0, 1] },
            { name: 'hinge_pivot', parent: 'base', head: [0, 0, 1], tail: [1, 0, 1] },
            { name: 'leaf', parent: 'hinge_pivot', head: [0.5, 0, 1], tail: [0.5, 0, 2] },
          ],
          blender_command_preview: ['blender', '--background', '--python', '<rig_apply_script.py>'],
        }
      },
      f163d4dAnyoneRun: async (p) => {
        calls.push(['4danyone', p])
        if (mode === 'error_403') {
          const err = new Error('4DAnyone execution refused')
          err.status = 403
          err.body = {
            weights_license_cleared: false,
            license_block_reasons: ['owner_license_clearance_missing'],
            detail: '4DAnyone execution refused',
          }
          throw err
        }
        if (mode === 'generic_license_error') {
          throw new Error('Could not read license file from workspace')
        }
        return {
          weights_license_cleared: false,
          license_block_reasons: ['GVHMR non-commercial', 'SMPL-X separate license'],
          detail: '4DAnyone execution blocked',
          reason: 'license_gate_active',
        }
      },
    },
  }

  createPipeline3DPanel(api).panel()
  document.getElementById('hgF163dMeshPathInput').value = 'crate.obj'
  document.getElementById('hgF163dLodOutDirInput').value = 'crate_lods'
  document.getElementById('hgF163dRigPresetSelect').value = 'prop_hinge'

  await document.getElementById('hgF163dStatusBtn').click()
  const statusText = collectText(document.getElementById('hgF163dStatusOut'))
  assert.ok(statusText.includes('f16_3d'))
  assert.ok(statusText.includes('Trimesh available: true'))
  assert.ok(statusText.includes('TripoSR'))
  assert.ok(statusText.includes('auto_download=false'))
  assert.ok(statusText.includes('SimFoundry'))
  assert.ok(statusText.includes('4DAnyone'))
  assert.ok(statusText.includes('weights_license_cleared=false'))
  assert.ok(statusText.includes('GVHMR non-commercial; Sapiens2 MHR70 prohibited uses'))

  await document.getElementById('hgF163dValidateBtn').click()
  assert.deepEqual(calls.find((c) => c[0] === 'validateMesh')[1], { path: 'crate.obj' })
  const valOut = collectText(document.getElementById('hgF163dOut'))
  assert.ok(valOut.includes('Watertight Check · passed'))
  assert.ok(valOut.includes('Watertight: true'))
  assert.ok(valOut.includes('Vertices: 8'))
  assert.ok(valOut.includes('Faces: 12'))

  await document.getElementById('hgF163dLodBtn').click()
  assert.deepEqual(calls.find((c) => c[0] === 'lod')[1], { src_path: 'crate.obj', dst_dir: 'crate_lods' })
  const lodOut = collectText(document.getElementById('hgF163dOut'))
  assert.ok(lodOut.includes('lod0 ratio=1 faces=12, lod1 ratio=0.5 faces=6'))

  await document.getElementById('hgF163dRigPlanBtn').click()
  assert.deepEqual(calls.find((c) => c[0] === 'rigPlan')[1], { mesh_path: 'crate.obj', rig_preset: 'prop_hinge' })
  const rigOut = collectText(document.getElementById('hgF163dOut'))
  assert.ok(rigOut.includes('prop_hinge'))
  assert.ok(rigOut.includes('3 bones (base, hinge_pivot, leaf)'))
  assert.ok(rigOut.includes('blender --background --python <rig_apply_script.py>'))

  // Resolved blocked response
  await document.getElementById('hgF163d4dAnyoneBtn').click()
  let outText = collectText(document.getElementById('hgF163dOut'))
  assert.ok(outText.includes('BLOCKED'))
  assert.ok(outText.includes('weights_license_cleared: false'))
  assert.ok(outText.includes('GVHMR non-commercial; SMPL-X separate license'))
  assert.ok(document.getElementById('hgF163dOut').querySelector('[data-license-blocked="true"]'))

  // Rejected 403 error response
  mode = 'error_403'
  await document.getElementById('hgF163d4dAnyoneBtn').click()
  outText = collectText(document.getElementById('hgF163dOut'))
  assert.ok(outText.includes('BLOCKED'))
  assert.ok(outText.includes('HTTP status: 403'))
  assert.ok(outText.includes('weights_license_cleared: false'))
  assert.ok(outText.includes('owner_license_clearance_missing'))
  assert.ok(document.getElementById('hgF163dOut').querySelector('[data-license-blocked="true"]'))

  // Non-403 error mentioning "license" must NOT trigger license-gate UI
  mode = 'generic_license_error'
  await document.getElementById('hgF163d4dAnyoneBtn').click()
  outText = collectText(document.getElementById('hgF163dOut'))
  assert.ok(outText.includes('Could not read license file from workspace'))
  assert.equal(document.getElementById('hgF163dOut').querySelector('[data-license-blocked="true"]'), null)
})

test('Optional coordinator methods missing degrade gracefully offline', async () => {
  const api = { coordinator: { isLive: () => true } }
  createGameForgePanel(api).panel()
  createPipeline3DPanel(api).panel()

  await document.getElementById('hgF16GamePlaytestBtn').click()
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF16GameOut'))))

  await document.getElementById('hgF163d4dAnyoneBtn').click()
  assert.ok(/offline/i.test(collectText(document.getElementById('hgF163dOut'))))
})

test('XSS safety: markup strings render literally via textContent with zero HTML sink calls', async () => {
  const evil = '<img src=x onerror=alert(1)><script>globalThis.__f16Xss=1</script>'
  const api = {
    coordinator: {
      isLive: () => true,
      f16GamePlaytest: async () => ({
        ok: true,
        capability: 'HIVE-398',
        genre: evil,
        level_id: evil,
        reachable: true,
        softlock_detected: false,
        collision_invariants_ok: true,
        completion_rate: 1.0,
        replay_sha256: evil,
      }),
      f163dStatus: async () => ({ ok: true, tool: evil, triposr: { available: false, auto_download: false, reason: evil } }),
      f163d4dAnyoneRun: async () => ({ weights_license_cleared: false, license_block_reasons: [evil], reason: evil }),
    },
  }

  createGameForgePanel(api).panel()
  createPipeline3DPanel(api).panel()

  await document.getElementById('hgF16GamePlaytestBtn').click()
  await document.getElementById('hgF163dStatusBtn').click()
  await document.getElementById('hgF163d4dAnyoneBtn').click()

  assert.equal(globalThis.__f16Xss, undefined, 'no script executed')
  const checkIds = ['hgF16GameOut', 'hgF163dStatusOut', 'hgF163dOut']
  const forbiddenTags = new Set(['SCRIPT', 'IMG', 'SVG', 'IFRAME', 'A', 'OBJECT', 'EMBED'])
  for (const id of checkIds) {
    assert.ok(collectText(document.getElementById(id)).includes(evil), 'renders literal text in ' + id)
    for (const tag of collectTags(document.getElementById(id))) {
      assert.ok(!forbiddenTags.has(tag), 'no dangerous tag created in ' + id + ': ' + tag)
    }
  }
})

test('Static policy check: pure controls import, zero HTML sinks, zero fetch/URLs, zero timers, zero forbidden words', () => {
  const srcPath = resolve(import.meta.dirname, 'focus16-panels.mjs')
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

  // Calm copy / zero FOMO or gamification words
  const forbiddenUiRe = /\bstreak\b|\bcountdown\b|\bbadge\b|\blootbox\b|\bfomo\b|\bxp\b|\bleaderboard\b|\btrophy\b|\bachievement\b|daily bonus|limited time|act now|don't miss|last chance|hurry/i
  assert.ok(!forbiddenUiRe.test(src), 'zero forbidden non-calm copy words')
})
