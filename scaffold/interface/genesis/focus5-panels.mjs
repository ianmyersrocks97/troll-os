// Charter: 1A-5B, M1-M7, HV4-05, HV4-09 (HANDSFREE_LEVEL = H3).
// Focus 5 — Genesis UI Storyboard, Learning/Sandbox/Skills & 3D Studio/Channels Panels.
// Pure browser ES module importing ONLY from './controls.mjs'.
// Zero external network/CDN calls, zero innerHTML, zero eval, zero streaks/XP/countdowns (M7).
// Clean offline dormancy on file://.
import { el, p, h, row, button, say } from './controls.mjs'

const OFFLINE = 'Offline on this device: coordinator unavailable.'

export function createStoryPanel(api){
  const isLive = () => !!api.coordinator?.isLive?.()
  let loadedScenes = []

  const scrub = el('input', { id: 'hgStoryScrub', type: 'range', min: '0', max: '99', value: '0' })
  const sceneOut = el('div', { id: 'hgStorySceneOut', 'aria-live': 'polite' })

  function renderScenes(scenes){
    if (!scenes.length) {
      sceneOut.replaceChildren(p('No storyboard scenes recorded yet.', 'quiet'), p('End of timeline.', 'quiet'))
      return
    }
    sceneOut.replaceChildren(
      ...scenes.map((s, i) =>
        el('div', { className: 'hold-frame' },
          el('strong', {}, 'Scene ' + (i + 1) + ' · ' + String(s.title ?? 'untitled')),
          p(String(s.details ?? s.summary ?? s.rule_id ?? ''), 'quiet'),
          p('provenance: ' + String(s.why_plain ?? 'scene ' + (i + 1)), 'quiet'))),
      p('End of timeline.', 'quiet'))
  }

  const refreshBtn = button('Refresh timeline', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.storyTimeline === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.storyTimeline()
      loadedScenes = Array.isArray(res?.scenes) ? res.scenes : []
      scrub.max = String(Math.max(0, loadedScenes.length - 1))
      scrub.value = '0'
      renderScenes(loadedScenes)
    } catch (e) {
      sceneOut.replaceChildren(p(e.message))
    }
  }); refreshBtn.id = 'hgStoryRefreshBtn'

  scrub.onchange = () => {
    if (loadedScenes.length) {
      const idx = Math.min(loadedScenes.length - 1, Math.max(0, Number(scrub.value) || 0))
      const s = loadedScenes[idx]
      sceneOut.replaceChildren(
        el('div', { className: 'hold-frame' },
          el('strong', {}, 'Scene ' + (idx + 1) + ' · ' + String(s.title ?? 'untitled')),
          p(String(s.details ?? s.summary ?? s.rule_id ?? ''), 'quiet'),
          p('provenance: ' + String(s.why_plain ?? 'scene ' + (idx + 1)), 'quiet')),
        p('End of timeline.', 'quiet'))
      return
    }
    sceneOut.replaceChildren(p('Scene at position ' + scrub.value))
  }

  function panel(){
    return [
      h('Story Timeline (Rank 4)'),
      p('Scrubbable scene range with details and provenance. Range stays local when offline.', 'quiet'),
      el('label', { className: 'line' }, 'Scene', scrub),
      row(refreshBtn),
      sceneOut,
    ]
  }

  return { panel }
}

export function createLearningPanel(api){
  const isLive = () => !!api.coordinator?.isLive?.()

  const learnOut = el('div', { id: 'hgLearnOut', 'aria-live': 'polite' })
  const sandboxOut = el('div', { id: 'hgSandboxOut', 'aria-live': 'polite' })
  const skillsOut = el('div', { id: 'hgSkillsOut', 'aria-live': 'polite' })
  const tutorOut = el('div', { id: 'hgTutorOut', 'aria-live': 'polite' })

  const optimizeBtn = button('Optimize learning', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.learningOptimize === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.learningOptimize({})
      learnOut.replaceChildren(
        p(res?.message ? String(res.message) : 'Optimize: ' + (res && res.ok ? 'ok' : 'done')
          + (res?.domain ? ' · ' + String(res.domain) : '')
          + ' · rank ' + String((res && res.rank) ?? '-')))
    } catch (e) { learnOut.replaceChildren(p(e.message)) }
  }); optimizeBtn.id = 'hgLearnOptimizeBtn'

  const rollbackBtn = button('Rollback learning', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.learningRollback === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.learningRollback({})
      learnOut.replaceChildren(
        p(res?.message ? String(res.message) : 'Rollback: ' + (res && res.ok ? 'ok' : 'done')
          + (res?.rolled_back != null ? ' · rolled_back=' + String(res.rolled_back) : '')))
    } catch (e) { learnOut.replaceChildren(p(e.message)) }
  }); rollbackBtn.id = 'hgLearnRollbackBtn'

  const sandboxTarget = el('input', { id: 'hgSandboxTargetInput', value: '', maxLength: 260 })
  const sandboxCheckBtn = button('Check sandbox target', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.sandboxCheck === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.sandboxCheck({ target: sandboxTarget.value })
      const allowed = !!(res?.allowed ?? res?.ok)
      sandboxOut.replaceChildren(
        p('Sandbox: ' + (allowed ? 'allowed' : 'refused')
          + (res?.why_plain ? ' · ' + String(res.why_plain) : '')
          + ' · target ' + sandboxTarget.value))
    } catch (e) { sandboxOut.replaceChildren(p(e.message)) }
  }); sandboxCheckBtn.id = 'hgSandboxCheckBtn'

  const skillsLoadBtn = button('Load skills', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.skillsList === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.skillsList()
      const skills = Array.isArray(res?.skills) ? res.skills : []
      skillsOut.replaceChildren(
        ...skills.map((s) =>
          el('div', { className: 'hold-frame' },
            el('strong', {}, String(s.name ?? 'skill')),
            p(String(s.label ?? s.rank ?? 'scaffold'), 'quiet'))),
        p('End of skills.', 'quiet'))
    } catch (e) { skillsOut.replaceChildren(p(e.message)) }
  }); skillsLoadBtn.id = 'hgSkillsLoadBtn'

  async function loadCatalog(){
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.factoryCatalog === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.factoryCatalog()
      if (typeof res?.count === 'number' && typeof res?.total === 'number') {
        const status = typeof res.blocked_count === 'number' && typeof res.operation_count === 'number'
          ? ' · ' + (res.operation_count - res.blocked_count) + ' checked at run time · ' + res.blocked_count + ' unavailable here'
          : ''
        catalogBadge.textContent = 'Catalog · ' + res.count + '/' + res.total + ' tools linked' + status
      } else {
        const n = Array.isArray(res?.items) ? res.items.length : ((res && res.count) ?? 0)
        catalogBadge.textContent = 'Catalog: ' + n + ' item(s)'
      }
    } catch (e) { catalogBadge.textContent = e.message }
  }
  const catalogBadge = button('Catalog: offline', loadCatalog)
  catalogBadge.id = 'hgCatalogBadge'

  const tutorTopic = el('input', { id: 'hgTutorTopicInput', value: '', maxLength: 260 })
  const tutorBtn = button('Tutor lesson', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.tutorLesson === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.tutorLesson({ topic: tutorTopic.value })
      const scaf = res?.scaffolding && typeof res.scaffolding === 'object'
        ? String(res.scaffolding.label ?? 'guide')
        : String(res?.scaffolding ?? 'scaffold')
      tutorOut.replaceChildren(
        p('Rank: ' + String((res && res.rank) ?? '-') + ' · ' + scaf
          + (res?.problem?.prompt ? ' · ' + String(res.problem.prompt) : '')))
    } catch (e) { tutorOut.replaceChildren(p(e.message)) }
  }); tutorBtn.id = 'hgTutorBtn'

  function panel(){
    return [
      h('Learning, Sandbox & Skills (Ranks 6, 17–18)'),
      p('Optimize/rollback, sandbox target check, skills list and tutor. Rank and scaffolding labels only: no XP, streaks or countdowns.', 'quiet'),
      row(optimizeBtn, rollbackBtn),
      learnOut,
      el('label', { className: 'line' }, 'Sandbox target', sandboxTarget),
      row(sandboxCheckBtn),
      sandboxOut,
      row(skillsLoadBtn, catalogBadge),
      skillsOut,
      el('label', { className: 'line' }, 'Tutor topic', tutorTopic),
      row(tutorBtn),
      tutorOut,
    ]
  }

  return { panel }
}

export function createStudio3DPanel(api){
  const isLive = () => !!api.coordinator?.isLive?.()

  const meshOut = el('div', { id: 'hgMeshOut', 'aria-live': 'polite' })
  const coachOut = el('div', { id: 'hgCoachOut', 'aria-live': 'polite' })
  const ambientOut = el('div', { id: 'hgAmbientOut', 'aria-live': 'polite' })
  const auditOut = el('div', { id: 'hgAuditOut', 'aria-live': 'polite' })

  const meshKind = el('select', { id: 'hgMeshKindSelect' })
  for (const kind of ['box', 'cylinder', 'sphere', 'cone']) {
    meshKind.append(el('option', { value: kind }, kind))
  }
  const meshBuildBtn = button('Build mesh', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.factoryMesh === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.factoryMesh({ kind: meshKind.value })
      const meshMeta = res?.mesh
        ? ' · watertight=' + String(res.mesh.is_watertight) + ' · volume=' + String(res.mesh.volume)
        : ''
      meshOut.replaceChildren(p('Mesh: ' + meshKind.value + ' · ' + (res && res.ok ? 'built' : 'done') + meshMeta))
    } catch (e) { meshOut.replaceChildren(p(e.message)) }
  }); meshBuildBtn.id = 'hgMeshBuildBtn'

  const coachLane = el('select', { id: 'hgCoachLaneSelect' })
  for (const lane of ['fitness', 'nutrition', 'learning', 'finance', 'art', 'vocational_ops']) {
    coachLane.append(el('option', { value: lane }, lane))
  }
  const coachPrompt = el('input', { id: 'hgCoachPromptInput', value: '', maxLength: 260 })
  const coachCheckBtn = button('Space Troll check', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.coachCheck === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.coachCheck({ lane: coachLane.value, prompt: coachPrompt.value })
      const allowed = !!(res?.allowed ?? res?.ok)
      const detail = res?.result?.refusal || res?.result?.rule_id || ''
      coachOut.replaceChildren(
        p('Space Troll: ' + (allowed ? 'allowed' : 'refused') + ' · lane ' + coachLane.value
          + (detail ? ' · ' + String(detail) : '')
          + (coachPrompt.value ? ' · ' + coachPrompt.value : '')))
    } catch (e) { coachOut.replaceChildren(p(e.message)) }
  }); coachCheckBtn.id = 'hgCoachCheckBtn'

  const ambientDimBtn = button('Ambient dim', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.ambientAction === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.ambientAction({ action: 'dim' })
      const st = res?.state ? ' · brightness ' + String(res.state.brightness_pct) + '% · ' + String(res.state.night_light_k) + 'K' : ''
      ambientOut.replaceChildren(p('Ambient: dimmed · ' + (res && res.ok ? 'ok' : 'done') + st))
    } catch (e) { ambientOut.replaceChildren(p(e.message)) }
  }); ambientDimBtn.id = 'hgAmbientDimBtn'

  const ambientUndoBtn = button('Ambient undo', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.ambientAction === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.ambientAction({ action: 'undo' })
      const st = res?.state ? ' · brightness ' + String(res.state.brightness_pct) + '% · ' + String(res.state.night_light_k) + 'K' : ''
      ambientOut.replaceChildren(p('Ambient: undone · ' + (res && res.ok ? 'ok' : 'done') + st))
    } catch (e) { ambientOut.replaceChildren(p(e.message)) }
  }); ambientUndoBtn.id = 'hgAmbientUndoBtn'

  const audit14Btn = button('Audit 14', async () => {
    const coord = api.coordinator
    if (!(isLive() && typeof coord?.harmoniaAudit === 'function')) { say(OFFLINE); return }
    try {
      const res = await coord.harmoniaAudit()
      const score = (res && typeof res.passed === 'number' && typeof res.total === 'number')
        ? String(res.passed) + '/' + String(res.total) + ' · ' + String(res.handsfree_level ?? 'H3')
        : (res && res.ok ? 'ok' : 'done')
      auditOut.replaceChildren(p('Audit 14: ' + score + ' · severity ' + String((res && res.severity) ?? '-')))
    } catch (e) { auditOut.replaceChildren(p(e.message)) }
  }); audit14Btn.id = 'hgAudit14Btn'

  function panel(){
    return [
      h('3D Studio, Space Troll & Harmonia Channels (Ranks 11–15, 35–37 · H6–H10)'),
      p('Mesh build, Space Troll lane check, ambient dim/undo and Harmonia audit 14. Local dormancy when the coordinator is offline.', 'quiet'),
      el('label', { className: 'line' }, 'Mesh kind', meshKind),
      row(meshBuildBtn),
      meshOut,
      el('label', { className: 'line' }, 'Space Troll lane', coachLane),
      el('label', { className: 'line' }, 'Space Troll prompt', coachPrompt),
      row(coachCheckBtn),
      coachOut,
      row(ambientDimBtn, ambientUndoBtn),
      ambientOut,
      row(audit14Btn),
      auditOut,
    ]
  }

  return { panel }
}
