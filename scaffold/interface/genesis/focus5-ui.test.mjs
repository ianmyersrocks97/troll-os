// Focus 5 Lane 5 — Story, Learning and Studio 3D Genesis UI panels unit tests.
// Node-only: minimal globalThis.document DOM stub; no network, no coordinator.
// Run: node --test scaffold/interface/genesis/focus5-ui.test.mjs
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createStoryPanel } from './focus5-panels.mjs'
import { createLearningPanel } from './focus5-panels.mjs'
import { createStudio3DPanel } from './focus5-panels.mjs'

// ---- Minimal DOM stub ----
const elements = {}
function textOf(k){
  if (k == null) return ''
  if (typeof k === 'string') return k
  if (typeof k.textContent === 'string') return k.textContent
  return String(k)
}
function makeElement(){
  const node = {
    nodeType: 1, style: {}, className: '', textContent: '', children: [], _children: [],
    onclick: null, onchange: null, value: '', files: null, disabled: false, checked: false,
    options: [], currentTime: 0, duration: 0, playbackRate: 1, src: '', loop: false,
    play(){ return Promise.resolve() }, pause(){}, load(){},
    cloneNode(){ return makeElement() },
    querySelector(){ return null }, querySelectorAll(){ return [] }, getContext(){ return null },
    isConnected: true, parentElement: null, dataset: {}, scrollIntoView(){},
    setAttribute(){}, getAttribute(){ return null },
    addEventListener(){}, remove(){}, focus(){}, blur(){},
    add(){ this.options.push(Array.from(arguments)[0]) },
  }
  node.append = function(...kids){
    kids.forEach((k) => {
      if (k && typeof k === 'object' && typeof k.nodeType === 'number'){
        node._children.push(k); node.children.push(k)
        node.textContent = node.textContent ? node.textContent + ' ' + textOf(k) : textOf(k)
      } else {
        const t = textOf(k)
        node.textContent = node.textContent ? node.textContent + ' ' + t : t
      }
    })
  }
  node.replaceChildren = function(...kids){
    node._children = []; node.children = []; node.textContent = ''
    node.append(...kids)
  }
  node.click = function(){ if (node.onclick) return node.onclick() }
  Object.defineProperty(node, 'id', {
    set(v){ elements[v] = node; node._id = v },
    get(){ return node._id },
    configurable: true,
  })
  return node
}
const document = {
  createElement(){ return makeElement() },
  getElementById(id){
    if (Object.prototype.hasOwnProperty.call(elements, id)) return elements[id]
    const e = makeElement(); elements[id] = e; return e
  },
}
globalThis.document = document

test('all required element ids exist', () => {
  const api = { state: { activeSelection: null }, coordinator: { isLive: () => false } }
  createStoryPanel(api).panel()
  createLearningPanel(api).panel()
  createStudio3DPanel(api).panel()
  const ids = [
    'hgStoryScrub','hgStorySceneOut','hgStoryRefreshBtn',
    'hgLearnOptimizeBtn','hgLearnRollbackBtn','hgLearnOut','hgSandboxTargetInput','hgSandboxCheckBtn','hgSandboxOut',
    'hgSkillsLoadBtn','hgSkillsOut','hgCatalogBadge','hgTutorTopicInput','hgTutorBtn','hgTutorOut',
    'hgMeshKindSelect','hgMeshBuildBtn','hgMeshOut','hgCoachLaneSelect','hgCoachPromptInput','hgCoachCheckBtn','hgCoachOut',
    'hgAmbientDimBtn','hgAmbientUndoBtn','hgAmbientOut','hgAudit14Btn','hgAuditOut',
  ]
  for (const id of ids) {
    assert.ok(document.getElementById(id), 'has element ' + id)
  }
})

test('story scrub range sets scene position offline', () => {
  const api = { state: { activeSelection: null }, coordinator: { isLive: () => false } }
  const { panel } = createStoryPanel(api)
  panel()
  const scrub = document.getElementById('hgStoryScrub')
  scrub.value = '7'
  scrub.onchange()
  const out = document.getElementById('hgStorySceneOut')
  assert.ok(out.textContent.includes('Scene at position 7'), 'scrub position rendered')
})

test('story: live storyTimeline renders scenes, why_plain provenance, ends with End of timeline.', async () => {
  const calls = []
  const api = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      storyTimeline: async () => { calls.push(['storyTimeline']); return { scenes: [
        { title: 'Arrival', details: 'The protagonist arrives.', why_plain: 'Hook establishes the inciting incident.' },
        { title: 'Confrontation', details: 'A barrier appears.', why_plain: 'Midpoint raises the stakes.' },
      ] } },
    },
  }
  const { panel } = createStoryPanel(api)
  panel()
  await document.getElementById('hgStoryRefreshBtn').click()
  assert.equal(calls.length, 1)
  assert.equal(calls[0][0], 'storyTimeline')
  const out = document.getElementById('hgStorySceneOut')
  assert.ok(out.textContent.includes('Arrival'), 'scene rendered')
  assert.ok(out.textContent.includes('Hook establishes the inciting incident.'), 'why_plain provenance rendered')
  const markers = (out.textContent.match(/End of timeline\./g) || [])
  assert.equal(markers.length, 1, 'single end-of-timeline marker')
  assert.ok(out.textContent.trimEnd().endsWith('End of timeline.'), 'ends with end marker')
})

test('learning: optimize, rollback, sandbox, skills, tutor, catalog coordinator calls', async () => {
  const calls = []
  const api = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      learningOptimize: async (payload) => { calls.push(['learningOptimize', payload]); return { ok: true, rank: '3' } },
      learningRollback: async () => { calls.push(['learningRollback']); return { ok: true } },
      sandboxCheck: async (payload) => { calls.push(['sandboxCheck', payload]); return { ok: true } },
      skillsList: async () => { calls.push(['skillsList']); return { skills: [
        { name: 'breathing', label: 'scaffold · calm' },
        { name: 'posture', label: 'scaffold · align' },
      ] } },
      factoryCatalog: async () => { calls.push(['factoryCatalog']); return { items: [1, 2, 3] } },
      tutorLesson: async (payload) => { calls.push(['tutorLesson', payload]); return { rank: '2', scaffolding: 'Model → Demonstrate → Practice' } },
    },
  }
  const { panel } = createLearningPanel(api)
  panel()
  await document.getElementById('hgLearnOptimizeBtn').click()
  await document.getElementById('hgLearnRollbackBtn').click()
  document.getElementById('hgSandboxTargetInput').value = 'module-a'
  await document.getElementById('hgSandboxCheckBtn').click()
  await document.getElementById('hgSkillsLoadBtn').click()
  document.getElementById('hgTutorTopicInput').value = 'breathing'
  await document.getElementById('hgTutorBtn').click()
  await document.getElementById('hgCatalogBadge').click()

  assert.equal(calls[0][0], 'learningOptimize')
  assert.equal(calls[1][0], 'learningRollback')
  assert.equal(calls[2][0], 'sandboxCheck')
  assert.equal(calls[2][1].target, 'module-a', 'sandboxCheck received payload')
  assert.equal(calls[3][0], 'skillsList')
  assert.equal(calls[4][0], 'tutorLesson')
  assert.equal(calls[4][1].topic, 'breathing', 'tutorLesson received payload')
  assert.equal(calls[5][0], 'factoryCatalog')

  const skillsOut = document.getElementById('hgSkillsOut')
  assert.ok(skillsOut.textContent.includes('breathing'), 'skill rendered')
  const skillMarkers = (skillsOut.textContent.match(/End of skills\./g) || [])
  assert.equal(skillMarkers.length, 1, 'single end-of-skills marker')
  assert.ok(skillsOut.textContent.trimEnd().endsWith('End of skills.'), 'ends with end marker')

  const tutorOut = document.getElementById('hgTutorOut')
  assert.ok(tutorOut.textContent.includes('Rank: 2'), 'tutor rank label')
  assert.ok(tutorOut.textContent.includes('Model → Demonstrate → Practice'), 'tutor scaffolding label')
  assert.ok(!/xp|streak|countdown/i.test(tutorOut.textContent), 'no XP/streak/countdown in tutor output')

  const badge = document.getElementById('hgCatalogBadge')
  assert.ok(/Catalog: 3 item\(s\)/.test(badge.textContent), 'catalog badge rendered')
  api.coordinator.factoryCatalog = async () => ({count:620,total:620})
  await badge.click()
  assert.equal(badge.textContent,'Catalog · 620/620 tools linked')
  api.coordinator.factoryCatalog = async () => ({count:605,total:620,operation_count:604,blocked_count:4})
  await badge.click()
  assert.equal(badge.textContent,'Catalog · 605/620 tools linked · 600 checked at run time · 4 unavailable here')
  for (const blocked_count of [0, 15, 620]) {
    api.coordinator.factoryCatalog = async () => ({count:620,total:620,operation_count:620,blocked_count})
    await badge.click()
    assert.equal(badge.textContent,'Catalog · 620/620 tools linked · '+(620-blocked_count)+
      ' checked at run time · '+blocked_count+' unavailable here')
  }
})

test('studio 3D: mesh, coach, ambient, audit coordinator calls', async () => {
  const calls = []
  const api = {
    state: { activeSelection: null },
    coordinator: {
      isLive: () => true,
      factoryMesh: async (payload) => { calls.push(['factoryMesh', payload]); return { ok: true } },
      coachCheck: async (payload) => { calls.push(['coachCheck', payload]); return { ok: true } },
      ambientAction: async (payload) => { calls.push(['ambientAction', payload]); return { ok: true } },
      harmoniaAudit: async () => { calls.push(['harmoniaAudit']); return { ok: true, severity: 'low' } },
    },
  }
  const { panel } = createStudio3DPanel(api)
  panel()
  document.getElementById('hgMeshKindSelect').value = 'sphere'
  await document.getElementById('hgMeshBuildBtn').click()
  document.getElementById('hgCoachLaneSelect').value = 'fitness'
  document.getElementById('hgCoachPromptInput').value = 'steady hands'
  await document.getElementById('hgCoachCheckBtn').click()
  await document.getElementById('hgAmbientDimBtn').click()
  await document.getElementById('hgAmbientUndoBtn').click()
  await document.getElementById('hgAudit14Btn').click()

  assert.equal(calls[0][0], 'factoryMesh')
  assert.equal(calls[0][1].kind, 'sphere', 'factoryMesh received payload')
  assert.equal(calls[1][0], 'coachCheck')
  assert.equal(calls[1][1].lane, 'fitness', 'coachCheck lane')
  assert.equal(calls[1][1].prompt, 'steady hands', 'coachCheck prompt')
  assert.equal(calls[2][0], 'ambientAction')
  assert.equal(calls[2][1].action, 'dim', 'ambientAction dim')
  assert.equal(calls[3][0], 'ambientAction')
  assert.equal(calls[3][1].action, 'undo', 'ambientAction undo')
  assert.equal(calls[4][0], 'harmoniaAudit')
})

test('guard: live but missing coordinator method says offline, never throws', async () => {
  const api = {
    state: { activeSelection: null },
    coordinator: { isLive: () => true }, // no methods
  }
  const story = createStoryPanel(api); story.panel()
  const learn = createLearningPanel(api); learn.panel()
  const studio = createStudio3DPanel(api); studio.panel()
  await document.getElementById('hgStoryRefreshBtn').click()
  await document.getElementById('hgLearnOptimizeBtn').click()
  await document.getElementById('hgSandboxCheckBtn').click()
  await document.getElementById('hgSkillsLoadBtn').click()
  await document.getElementById('hgCatalogBadge').click()
  await document.getElementById('hgTutorBtn').click()
  await document.getElementById('hgMeshBuildBtn').click()
  await document.getElementById('hgCoachCheckBtn').click()
  await document.getElementById('hgAmbientDimBtn').click()
  await document.getElementById('hgAudit14Btn').click()
  assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'status says offline when method missing')
})

test('offline file:// graceful degradation never throws', async () => {
  const api = {
    state: { activeSelection: null },
    coordinator: { isLive: () => false },
  }
  const story = createStoryPanel(api); story.panel()
  const learn = createLearningPanel(api); learn.panel()
  const studio = createStudio3DPanel(api); studio.panel()

  const offlineBtns = [
    'hgStoryRefreshBtn','hgLearnOptimizeBtn','hgLearnRollbackBtn','hgSandboxCheckBtn',
    'hgSkillsLoadBtn','hgCatalogBadge','hgTutorBtn','hgMeshBuildBtn','hgCoachCheckBtn',
    'hgAmbientDimBtn','hgAmbientUndoBtn','hgAudit14Btn',
  ]
  for (const id of offlineBtns) {
    await document.getElementById(id).click() // must not throw
  }
  assert.ok(/offline/i.test(document.getElementById('notice').textContent), 'status says offline')
})
