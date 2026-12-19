// Charter: 1A, 3A, 3B, 5A, 5B, M1-M6 (HANDSFREE_LEVEL = H3).
// Loopback HIVE Coordinator client with strict file:// offline dormancy.
// Sends per-session X-HG-Token in headers only (never in query strings; never uses EventSource).

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]', '::1'])

function bytesToBase64(input) {
  const bytes = input instanceof Uint8Array ? input : new Uint8Array(input)
  if (typeof Buffer === 'function') return Buffer.from(bytes).toString('base64')
  let bin = ''
  const chunk = 0x8000
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk))
  }
  return btoa(bin)
}

export function readCoordinatorMeta(doc = globalThis.document, loc = globalThis.location) {
  if (!loc || loc.protocol !== 'http:' || !LOOPBACK_HOSTS.has(loc.hostname)) return null
  const content = doc?.querySelector?.('meta[name="hg-coordinator"]')?.getAttribute?.('content')
  if (!content) return null
  let parsed
  try { parsed = JSON.parse(content) } catch { return null }
  if (!parsed || typeof parsed !== 'object' || typeof parsed.baseUrl !== 'string' || typeof parsed.token !== 'string') return null
  const token = parsed.token.trim()
  if (!token) return null
  let url
  try { url = new URL(parsed.baseUrl) } catch { return null }
  if (url.protocol !== 'http:' || !LOOPBACK_HOSTS.has(url.hostname) || url.username || url.password) return null
  return Object.freeze({baseUrl: url.origin, token})
}

export function createCoordinatorClient({doc = globalThis.document, loc = globalThis.location, fetchImpl} = {}) {
  const meta = readCoordinatorMeta(doc, loc)
  const offlineErr = () => Error('Offline mode: no local HIVE Coordinator')

  async function req(path, {method = 'GET', body, rawResponse = false} = {}) {
    if (!meta) throw offlineErr()
    const fn = fetchImpl ?? globalThis.fetch
    const headers = {'X-HG-Token': meta.token}
    const init = {method, headers, cache: 'no-store'}
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json'
      init.body = JSON.stringify(body)
    }
    const res = await fn(meta.baseUrl + path, init)
    if (!res.ok) {
      let detail = `HTTP ${res.status}`
      try {
        const j = await res.json()
        if (j?.detail) detail = String(j.detail)
      } catch {}
      const err = Error(detail)
      err.status = res.status
      throw err
    }
    return rawResponse ? res : res.json()
  }

  return {
    isLive: () => meta !== null,
    get baseUrl() { return meta?.baseUrl ?? null },
    health: () => req('/api/health'),
    snapshot: () => req('/api/snapshot'),
    forgeSnapshot: () => req('/api/forge/snapshot'),
    listTasks: () => req('/api/tasks'),
    createTask: body => req('/api/tasks', {method: 'POST', body}),
    getTask: id => req(`/api/tasks/${encodeURIComponent(id)}`),
    patchTask: (id, body) => req(`/api/tasks/${encodeURIComponent(id)}`, {method: 'PATCH', body}),
    async uploadFile(id, name, bytesOrB64) {
      let b64
      if (typeof bytesOrB64 === 'string') b64 = bytesOrB64
      else if (bytesOrB64 && typeof bytesOrB64.arrayBuffer === 'function') b64 = bytesToBase64(await bytesOrB64.arrayBuffer())
      else b64 = bytesToBase64(bytesOrB64)
      return req(`/api/tasks/${encodeURIComponent(id)}/files`, {method: 'POST', body: {name, data_b64: b64}})
    },
    startBatch: id => req(`/api/tasks/${encodeURIComponent(id)}/batch/start`, {method: 'POST'}),
    pauseBatch: id => req(`/api/tasks/${encodeURIComponent(id)}/batch/pause`, {method: 'POST'}),
    resumeBatch: id => req(`/api/tasks/${encodeURIComponent(id)}/batch/resume`, {method: 'POST'}),
    revokeTask: id => req(`/api/tasks/${encodeURIComponent(id)}/revoke`, {method: 'POST'}),
    async downloadOutput(id, itemId) {
      const res = await req(`/api/tasks/${encodeURIComponent(id)}/outputs/${encodeURIComponent(itemId)}`, {rawResponse: true})
      const buf = new Uint8Array(await res.arrayBuffer())
      const type = res.headers?.get?.('content-type') || 'application/octet-stream'
      return {bytes: buf, type, blob: typeof Blob === 'function' ? new Blob([buf], {type}) : null}
    },
    saveTile: (id, name, editable = []) => req(`/api/tasks/${encodeURIComponent(id)}/tile`, {method: 'POST', body: {name, editable}}),
    listTiles: () => req('/api/tiles'),
    async runTile(tileId, files, goal) {
      const payloadFiles = []
      for (const f of files) {
        let b64
        if (typeof f.data_b64 === 'string') b64 = f.data_b64
        else if (f.bytes instanceof Uint8Array || f.bytes instanceof ArrayBuffer || ArrayBuffer.isView(f.bytes)) b64 = bytesToBase64(f.bytes)
        else if (f.blob && typeof f.blob.arrayBuffer === 'function') b64 = bytesToBase64(await f.blob.arrayBuffer())
        else if (typeof f.arrayBuffer === 'function') b64 = bytesToBase64(await f.arrayBuffer())
        else throw Error('Missing file bytes')
        payloadFiles.push({name: f.name || 'photo.png', data_b64: b64})
      }
      return req(`/api/tiles/${encodeURIComponent(tileId)}/run`, {method: 'POST', body: {goal, files: payloadFiles}})
    },
    listRoles: () => req('/api/roles'),
    registerRole: role => req('/api/roles', {method: 'POST', body: role}),
    setPresenter: presenter => req('/api/presenter', {method: 'PUT', body: {presenter}}),
    submitProposal: proposal => req('/api/harmonia/proposals', {method: 'POST', body: proposal}),
    harmoniaWhy: provenanceId => req(provenanceId != null ? `/api/harmonia/why?provenance_id=${encodeURIComponent(String(provenanceId))}` : '/api/harmonia/why'),
    harmoniaOverride: (kind, provenanceId = null, ruleId = null) => req('/api/harmonia/override', {method: 'POST', body: {kind, provenance_id: provenanceId, rule_id: ruleId}}),
    harmoniaState: patch => req('/api/harmonia/state', {method: 'POST', body: patch}),
    harmoniaFlush: () => req('/api/harmonia/flush', {method: 'POST'}),
    harmoniaIntent: (intent, doneWhen = '') => req('/api/harmonia/intent', {method: 'POST', body: {intent, done_when: doneWhen}}),
    harmoniaCloseIntent: (id, outcome = 'done') => req('/api/harmonia/intent/close', {method: 'POST', body: {id, outcome}}),
    stopNow: () => req('/api/stop', {method: 'POST'}),

    // HV4 / Focus 3 endpoints. All go through `req`, so they stay dormant on
    // file:// and send X-HG-Token only when a loopback Coordinator is live.
    rememberMemory: body => req('/api/memory/remember', {method: 'POST', body}),
    searchMemory: (q, projectId = 'default', limit = 10) => req(`/api/memory/search?q=${encodeURIComponent(q)}&project_id=${encodeURIComponent(projectId)}&limit=${Number(limit)}`),
    forgetMemory: (key, projectId = 'default', reason = 'user_forget') => req('/api/memory/forget', {method: 'POST', body: {key, project_id: projectId, reason}}),
    rollbackMemory: (commitId, reason = 'rollback') => req('/api/memory/rollback', {method: 'POST', body: {commit_id: commitId, reason}}),
    ingestDocs: body => req('/api/docs/ingest', {method: 'POST', body}),
    compareDocs: body => req('/api/docs/compare', {method: 'POST', body}),
    editDocClaim: body => req('/api/docs/edit', {method: 'POST', body}),
    deriveChecklist: body => req('/api/docs/checklist', {method: 'POST', body}),
    buildDeck: body => req('/api/docs/deck', {method: 'POST', body}),
    analyzeTable: body => req('/api/docs/analyze', {method: 'POST', body}),
    setOfflineSwitch: enabled => req('/api/system/offline-switch', {method: 'POST', body: {enabled: !!enabled}}),
    clearStop: () => req('/api/system/clear-stop', {method: 'POST'}),
    gracefulExitExport: body => req('/api/system/graceful-exit', {method: 'POST', body}),
    getRank: () => req('/api/rank'),

    // Focus 4 / Charter H2-H5 / HV4-05 Voice, State Engine, Wind-Down & Audio Studio endpoints.
    voiceStatus: () => req('/api/voice/status'),
    sendVoiceCommand: (text, activeSelection = null) => req('/api/voice/command', {method: 'POST', body: {text, active_selection: activeSelection}}),
    sendVoiceUtterance: (audioB64, activeSelection = null, sampleRate = 16000) => req('/api/voice/utterance', {method: 'POST', body: {audio_b64: audioB64, active_selection: activeSelection, sample_rate: sampleRate}}),
    speakVoice: (text, maxSentences = 2) => req('/api/voice/speak', {method: 'POST', body: {text, max_sentences: maxSentences}}),
    voiceBargeIn: (activeSelection = null) => req('/api/voice/barge-in', {method: 'POST', body: {active_selection: activeSelection}}),
    setVoiceMic: enabled => req('/api/voice/mic', {method: 'POST', body: {enabled: !!enabled}}),
    setVoiceQuiet: enabled => req('/api/voice/quiet', {method: 'POST', body: {enabled: !!enabled}}),
    harmoniaRotation: () => req('/api/harmonia/rotation'),
    harmoniaEvaluateState: body => req('/api/harmonia/state/evaluate', {method: 'POST', body}),
    harmoniaDigest: () => req('/api/harmonia/digest'),
    harmoniaWindDown: (body = {}) => req('/api/harmonia/wind-down', {method: 'POST', body}),
    harmoniaIntentReadback: () => req('/api/harmonia/intent/readback'),
    async uploadAudio(name, bytesOrB64) {
      let b64
      if (typeof bytesOrB64 === 'string') b64 = bytesOrB64
      else if (bytesOrB64 && typeof bytesOrB64.arrayBuffer === 'function') b64 = bytesToBase64(await bytesOrB64.arrayBuffer())
      else b64 = bytesToBase64(bytesOrB64)
      return req('/api/audio/upload', {method: 'POST', body: {name, data_b64: b64}})
    },
    audioEdl: body => req('/api/audio/edl', {method: 'POST', body}),
    audioHum: (body = {}) => req('/api/audio/hum', {method: 'POST', body}),
    audioNarration: (body = {}) => req('/api/audio/narration', {method: 'POST', body}),

    // Focus 5 Storyboard, Learning/Tutor, Sandbox, Skills, Catalog, 3D Studio & Channels endpoints.
    storyTimeline: () => req('/api/story/timeline'),
    learningOptimize: (body = {}) => req('/api/learning/optimize', {method: 'POST', body}),
    learningRollback: (body = {}) => req('/api/learning/rollback', {method: 'POST', body}),
    sandboxCheck: (body = {}) => req('/api/sandbox/check', {method: 'POST', body}),
    skillsList: () => req('/api/skills/list'),
    factoryCatalog: (q = '') => req(q ? `/api/factory/catalog?q=${encodeURIComponent(q)}` : '/api/factory/catalog'),
    tutorLesson: (body = {}) => req('/api/tutor/lesson', {method: 'POST', body}),
    factoryMesh: (body = {}) => req('/api/factory/mesh', {method: 'POST', body}),
    coachCheck: (body = {}) => req('/api/harmonia/coach/check', {method: 'POST', body}),
    ambientAction: (body = {}) => req('/api/harmonia/ambient', {method: 'POST', body}),
    harmoniaAudit: () => req('/api/harmonia/audit', {method: 'POST', body: {}}),

    // Stage 6 Multi-Profile, Declarative Covers (M61), Planning & V4 App Forge / AG-UI endpoints.
    profilesList: () => req('/api/profiles'),
    profileUpdate: (body = {}) => req('/api/profiles/preferences', {method: 'POST', body}),
    profileSwitch: (body = {}) => req('/api/profiles/switch', {method: 'POST', body}),
    guestEnter: (body = {}) => req('/api/profiles/guest/enter', {method: 'POST', body}),
    guestExit: (body = {}) => req('/api/profiles/guest/exit', {method: 'POST', body}),
    coversList: () => req('/api/covers'),
    coverApply: (body = {}) => req('/api/covers/apply', {method: 'POST', body}),
    coverRemix: (body = {}) => req('/api/covers/remix', {method: 'POST', body}),
    coverExport: (body = {}) => req('/api/covers/export', {method: 'POST', body}),
    mealPlan: (body = {}) => req('/api/planning/meals', {method: 'POST', body}),
    mealSwap: (body = {}) => req('/api/planning/meals/swap', {method: 'POST', body}),
    momCatalogStatus: (body = {}) => req(`/api/planning/mom-catalog${body?.query ? `?query=${encodeURIComponent(body.query)}` : ''}`),
    dailyPlan: (body = {}) => req('/api/planning/daily', {method: 'POST', body}),
    projectPlan: (body = {}) => req('/api/planning/project', {method: 'POST', body}),
    projectAddMilestone: (projectId, body = {}) => req(`/api/planning/project/${encodeURIComponent(projectId)}/milestone`, {method: 'POST', body}),
    projectAddTask: (projectId, body = {}) => req(`/api/planning/project/${encodeURIComponent(projectId)}/task`, {method: 'POST', body}),
    projectTaskStatus: (projectId, taskId, status) => req(`/api/planning/project/${encodeURIComponent(projectId)}/task/${encodeURIComponent(taskId)}/status`, {method: 'POST', body: {status}}),
    projectZoomDeliverable: (projectId, taskId) => req(`/api/planning/project/${encodeURIComponent(projectId)}/zoom/${encodeURIComponent(taskId)}`),
    v4RouteWhy: () => req('/api/v4/route/why'),
    v4RouterShadow: () => req('/api/v4/router/shadow'),
    v4RouterOverride: (body = {}) => req('/api/v4/router/override', {method: 'POST', body}),
    v4RouterOverrideUndo: () => req('/api/v4/router/override/undo', {method: 'POST', body: {}}),
    v4EpisodesReport: () => req('/api/v4/episodes/report'),
    voiceSpeak: (body = {}) => req('/api/voice/speak', {method: 'POST', body}),
    v4RetentionList: (state) => req('/api/v4/retention' + (state ? '?state=' + encodeURIComponent(state) : '')),
    v4RetentionHold: (body = {}) => req('/api/v4/retention/hold', {method: 'POST', body}),
    v4RetentionRestore: (body = {}) => req('/api/v4/retention/restore', {method: 'POST', body}),
    v4RetentionOblivion: (body = {}) => req('/api/v4/retention/oblivion', {method: 'POST', body}),
    v4ModelSeats: () => req('/api/v4/models/seats'),
    v4OnboardingStatus: () => req('/api/v4/onboarding'),
    v4OnboardingComplete: (body = {}) => req('/api/v4/onboarding/complete', {method: 'POST', body}),
    v4OnboardingPack: (body = {}) => req('/api/v4/onboarding/pack', {method: 'POST', body}),
    v4OnboardingEdition: (body = {}) => req('/api/v4/onboarding/edition', {method: 'POST', body}),
    v4NeedsYouDigest: () => req('/api/v4/needs-you/digest'),
    v4NeedsYouResolve: (body = {}) => req('/api/v4/needs-you/resolve', {method: 'POST', body}),
    v4QuietHoursSet: (body = {}) => req('/api/v4/needs-you/quiet-hours', {method: 'POST', body}),
    v4SensorsStatus: () => req('/api/v4/sensors'),
    v4SensorToggle: (body = {}) => req('/api/v4/sensors/toggle', {method: 'POST', body}),
    v4SensorKill: (body = {}) => req('/api/v4/sensors/kill', {method: 'POST', body}),
    v4Projection: () => req('/api/v4/projection'),
    v4Calibration: () => req('/api/v4/calibration'),
    getCoverageSmoke: () => req('/api/v4/coverage/smoke'),
    runCoverageSmoke: (body = {}) => req('/api/v4/coverage/smoke/run', {method: 'POST', body}),
    getScheduleGate: () => req('/api/v4/schedule/gate'),
    getRecipeGraph: () => req('/api/v4/recipes/graph'),
    getReforgeProposals: () => req('/api/v4/reforge/proposals'),
    rollbackReforge: (proposalId) => req('/api/v4/reforge/rollback', {method: 'POST', body: typeof proposalId === 'object' ? proposalId : {proposal_id: proposalId}}),
    getMeshStatus: () => req('/api/v4/mesh/status'),
    createPairingChallenge: (body = {}) => req('/api/v4/mesh/pair/challenge', {method: 'POST', body}),
    revokeMeshDevice: (deviceId) => req('/api/v4/mesh/pair/revoke', {method: 'POST', body: typeof deviceId === 'object' ? deviceId : {device_id: deviceId}}),
    getSlotsWorld: (pack) => req('/api/v4/slots/world' + (pack ? '?pack=' + encodeURIComponent(pack) : '')),
    setSlotLabel: (slotId, label) => req('/api/v4/slots/label', {method: 'POST', body: typeof slotId === 'object' ? slotId : {slot_id: slotId, label}}),
    getOpsInstallStatus: () => req('/api/v4/ops/install-status'),
    getCoverageW12: () => req('/api/v4/coverage/w12'),
    runCoverageW12: (body = {}) => req('/api/v4/coverage/w12/run', {method: 'POST', body}),
    getPublishPreview: () => req('/api/v4/publish/preview'),
    stagePublishBundle: (body = {}) => req('/api/v4/publish/stage', {method: 'POST', body}),
    getFoundryAdapters: () => req('/api/v4/foundry/adapters'),
    getCompoundingStatus: () => req('/api/v4/compounding/status'),
    runCompoundingCycle: (body = {}) => req('/api/v4/compounding/run', {method: 'POST', body}),
    getSideTasksStatus: () => req('/api/v4/sidetasks/status'),
    runSideTask: (body = {}) => req('/api/v4/sidetasks/run', {method: 'POST', body}),
    groupOfflineMail: (body = {}) => req('/api/v4/mail/group', {method: 'POST', body}),
    recordMilestone: (body = {}) => req('/api/v4/milestones/record', {method: 'POST', body}),
    appsList: () => req('/api/apps'),
    aguiSnapshot: () => req('/api/agui/snapshot'),

    connectAgUiEvents(onEvent, {lastSeq, onError, reconnectMs = 0} = {}) {
      if (!meta) return () => {}
      const fn = fetchImpl ?? globalThis.fetch
      let closed = false
      let controller = null
      let retryTimer = 0

      async function pump() {
        while (!closed) {
          controller = new AbortController()
          try {
            const seq = typeof lastSeq === 'function' ? lastSeq() : lastSeq
            const qs = Number.isInteger(seq) && seq >= 0 ? `?last_seq=${encodeURIComponent(String(seq))}` : ''
            const res = await fn(`${meta.baseUrl}/api/agui/events${qs}`, {
              headers: {'X-HG-Token': meta.token, Accept: 'text/event-stream'},
              signal: controller.signal,
              cache: 'no-store',
            })
            if (!res.ok || !res.body) throw Error('AG-UI SSE failed: HTTP ' + res.status)
            const reader = res.body.getReader()
            const dec = new TextDecoder()
            let buf = ''
            while (!closed) {
              const {done, value} = await reader.read()
              if (done) break
              buf += dec.decode(value, {stream: true}).replaceAll('\r\n', '\n')
              let idx
              while ((idx = buf.indexOf('\n\n')) !== -1) {
                const rawEvent = buf.slice(0, idx)
                buf = buf.slice(idx + 2)
                for (const line of rawEvent.split('\n')) {
                  if (!line.startsWith('data:')) continue
                  const jsonStr = line.slice(5).trim()
                  if (!jsonStr) continue
                  try { onEvent(JSON.parse(jsonStr)) } catch {}
                }
              }
            }
          } catch (err) {
            if (closed || err?.name === 'AbortError') break
            onError?.(err)
          }
          if (closed || !(reconnectMs > 0)) break
          await new Promise(r => { retryTimer = setTimeout(r, reconnectMs) })
        }
      }

      pump()
      return () => {
        closed = true
        if (retryTimer) { clearTimeout(retryTimer); retryTimer = 0 }
        try { controller?.abort() } catch {}
      }
    },

    connectEvents(onEvent, {onError, reconnectMs = 0} = {}) {
      if (!meta) return () => {}
      const fn = fetchImpl ?? globalThis.fetch
      let closed = false
      let controller = null
      let retryTimer = 0

      async function pump() {
        while (!closed) {
          controller = new AbortController()
          try {
            const res = await fn(meta.baseUrl + '/api/events', {
              headers: {'X-HG-Token': meta.token, Accept: 'text/event-stream'},
              signal: controller.signal,
              cache: 'no-store',
            })
            if (!res.ok || !res.body) throw Error('SSE failed: HTTP ' + res.status)
            const reader = res.body.getReader()
            const dec = new TextDecoder()
            let buf = ''
            while (!closed) {
              const {done, value} = await reader.read()
              if (done) break
              buf += dec.decode(value, {stream: true}).replaceAll('\r\n', '\n')
              let idx
              while ((idx = buf.indexOf('\n\n')) !== -1) {
                const rawEvent = buf.slice(0, idx)
                buf = buf.slice(idx + 2)
                for (const line of rawEvent.split('\n')) {
                  if (!line.startsWith('data:')) continue
                  const jsonStr = line.slice(5).trim()
                  if (!jsonStr) continue
                  try { onEvent(JSON.parse(jsonStr)) } catch {}
                }
              }
            }
          } catch (err) {
            if (closed || err?.name === 'AbortError') break
            onError?.(err)
          }
          if (closed || !(reconnectMs > 0)) break
          await new Promise(r => { retryTimer = setTimeout(r, reconnectMs) })
        }
      }

      pump()
      return () => {
        closed = true
        if (retryTimer) { clearTimeout(retryTimer); retryTimer = 0 }
        try { controller?.abort() } catch {}
      }
    },
  }
}
