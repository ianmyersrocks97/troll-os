// Charter: 1A, 3A, 3B, 5A, 5B, M1-M6 (HANDSFREE_LEVEL = H3).
// Loopback HIVE Coordinator client with strict file:// offline dormancy.
// Sends per-session X-HG-Token in headers only (never in query strings; never uses EventSource).
// Kiosk (file:// + native bridge): feature-tested transport; token stays native.

import {createKioskTransport, hasKioskBridge, kioskReq, pollKiosk} from './kiosk-bridge.mjs'

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]', '::1'])

// Match Python casefold equality for filenames. Expand letters per code point
// so a final sigma does not depend on its neighbours. Dotless i stays distinct.
function selectionKey(name) {
  return Array.from(name, c => c === 'ı' ? c : c.toLowerCase().toUpperCase().toLowerCase()).join('')
}

// Display the real selection in the desk. Only the private copy is renamed
// when its punctuation or length exceeds the coordinator's filename grammar.
function inputNames(files) {
  const originals = new Set()
  for (const {name} of files) {
    if (typeof name !== 'string' || !/^[\p{L}\p{N}_\- ()@+,.'\[\]&#%!=;’–—]{1,220}$/u.test(name) ||
        /^[ .]|[ .]$/.test(name) || /^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]) *(?:\.|$)/i.test(name) ||
        new TextEncoder().encode(name).length > 255)
      throw Error('Choose files with distinct, plain names and no folder paths.')
    const key = selectionKey(name)
    if (originals.has(key)) throw Error('Choose files with distinct, plain names and no folder paths.')
    originals.add(key)
  }
  let serial = 0
  return files.map(({name}) => {
    if (/^[\p{L}\p{N}_\- ()@+,.'\[\]]{1,114}$/u.test(name) && new TextEncoder().encode(name).length <= 220)
      return name
    const ext = name.match(/\.[a-z0-9]{1,16}$/i)?.[0]
    if (!ext) throw Error('Choose a file with a standard extension.')
    let alias
    // Mirror Python re.I, including long s and dotted/dotless i, before aliasing.
    const prefix=/(?:screen[ _.-]*(?:shot|capture|grab)|w[iİı]ndow[ _.-]*capture)/iu.test(name)?'screenshot-':'selection-'
    do { alias = prefix + (++serial) + ext } while (originals.has(selectionKey(alias)))
    originals.add(selectionKey(alias))
    return alias
  })
}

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

export function extractStopLatched(obj) {
  if (!obj || typeof obj !== 'object') return null
  if (typeof obj.control_state?.stop_latched === 'boolean') return obj.control_state.stop_latched
  if (typeof obj.stop_latched === 'boolean') return obj.stop_latched
  return null
}

export function extractStopGen(obj) {
  if (!obj || typeof obj !== 'object') return null
  for (const v of [obj.stop_generation, obj.control_state?.stop_generation, obj.result?.stop_generation]) {
    if (typeof v === 'number' && Number.isFinite(v)) return v
  }
  return null
}

export function extractCoreId(obj) {
  if (!obj || typeof obj !== 'object') return null
  for (const v of [obj.core_id, obj.control_state?.core_id, obj.result?.core_id]) {
    if (typeof v === 'string' && v.length > 0 && v.length <= 64) return v
  }
  return null
}

export function createStopStateGuard(onStopState) {
  let stopEventEpoch = 0
  let clearEpoch = 0
  let snapshotSeq = 0
  let appliedSnapshotSeq = 0
  let knownCoreId = null
  const retiredCoreIds = new Set()
  let knownStopGen = -1
  let localStopGenFloor = -1
  let pendingLocalStops = 0
  let awaitingLocalStop = false
  let localStopFailed = false

  function retireCore(id) {
    if (!id || retiredCoreIds.has(id)) return
    if (retiredCoreIds.size >= 32) {
      const oldest = retiredCoreIds.values().next().value
      retiredCoreIds.delete(oldest)
    }
    retiredCoreIds.add(id)
  }

  function syncCoreId(coreId) {
    if (!coreId) return true
    if (retiredCoreIds.has(coreId)) return false
    if (knownCoreId !== null && coreId !== knownCoreId) {
      retireCore(knownCoreId)
      knownCoreId = coreId
      knownStopGen = -1
      localStopGenFloor = pendingLocalStops > 0 ? 1 : -1
      if (pendingLocalStops === 0) awaitingLocalStop = false
      return true
    }
    if (knownCoreId === null) knownCoreId = coreId
    return true
  }

  function apply(latched, req = null) {
    if (typeof latched !== 'boolean') return false
    const gen = req && typeof req.gen === 'number' && Number.isFinite(req.gen) ? req.gen : null
    const coreId = req && typeof req.coreId === 'string' && req.coreId.length > 0 ? req.coreId : null

    if (req?.kind === 'local_stop') {
      stopEventEpoch++
      clearEpoch++
      if (req.expectAck) {
        pendingLocalStops++
        localStopFailed = false
      } else if (pendingLocalStops === 0 && req.offline) {
        localStopFailed = true
      }
      awaitingLocalStop = true
      localStopGenFloor = Math.max(localStopGenFloor, knownStopGen + 1, 1)
      if (req.notify !== false) onStopState?.(true)
      return true
    }
    if (req?.kind === 'local_stop_ack') {
      if (pendingLocalStops > 0) pendingLocalStops--
      if (coreId && !syncCoreId(coreId)) {
        stopEventEpoch++
        clearEpoch++
        if (pendingLocalStops === 0) {
          awaitingLocalStop = false
          localStopFailed = true
        }
        if (req.notify !== false) onStopState?.(true)
        return false
      }
      stopEventEpoch++
      clearEpoch++
      localStopFailed = false
      if (gen !== null) {
        knownStopGen = Math.max(knownStopGen, gen)
        if (pendingLocalStops === 0) localStopGenFloor = knownStopGen
      }
      if (pendingLocalStops === 0) awaitingLocalStop = false
      if (req.notify !== false) onStopState?.(true)
      return true
    }
    if (req?.kind === 'local_stop_failed') {
      if (pendingLocalStops > 0) pendingLocalStops--
      stopEventEpoch++
      clearEpoch++
      if (pendingLocalStops === 0) {
        awaitingLocalStop = false
        localStopFailed = true
      }
      if (req.notify !== false) onStopState?.(true)
      return true
    }
    if (req?.kind === 'server_stop') {
      if (coreId && !syncCoreId(coreId)) return false
      stopEventEpoch++
      clearEpoch++
      localStopFailed = false
      if (gen !== null) {
        knownStopGen = Math.max(knownStopGen, gen)
        if (pendingLocalStops === 0) {
          if (gen >= localStopGenFloor) awaitingLocalStop = false
          localStopGenFloor = Math.max(localStopGenFloor, gen)
        }
      }
      onStopState?.(true)
      return true
    }
    if (req?.kind === 'clear') {
      if (req.ev !== stopEventEpoch || req.clear !== clearEpoch || pendingLocalStops > 0) return false
      if (coreId && !syncCoreId(coreId)) return false
      if (latched === false && !localStopFailed && gen !== null && gen < localStopGenFloor) return false
      stopEventEpoch++
      clearEpoch++
      awaitingLocalStop = false
      localStopFailed = false
      if (gen !== null) {
        knownStopGen = Math.max(knownStopGen, gen)
        localStopGenFloor = gen
      }
      onStopState?.(latched)
      return true
    }
    if (req?.kind === 'sse_clear') {
      if (latched === false && pendingLocalStops > 0) return false
      if (coreId && !syncCoreId(coreId)) return false
      if (latched === false) {
        if (localStopFailed) return false
        if (gen !== null && (gen < localStopGenFloor || gen < knownStopGen)) return false
        if (gen === null && (awaitingLocalStop || knownStopGen >= 1 || localStopGenFloor >= 1)) return false
      }
      stopEventEpoch++
      clearEpoch++
      awaitingLocalStop = false
      if (gen !== null) {
        knownStopGen = Math.max(knownStopGen, gen)
        localStopGenFloor = Math.max(localStopGenFloor, gen)
      }
      onStopState?.(latched)
      return true
    }
    if (req !== null) {
      if (req.ev !== stopEventEpoch) return false
      if (req.seq != null && req.seq <= appliedSnapshotSeq) return false
      if (latched === false && pendingLocalStops > 0) return false
      if (coreId && !syncCoreId(coreId)) return false
      if (latched === false) {
        if (localStopFailed) return false
        if (gen !== null && gen < localStopGenFloor) return false
        if (gen === null && awaitingLocalStop) return false
      }
      if (req.seq != null) appliedSnapshotSeq = req.seq
      if (gen !== null) {
        knownStopGen = Math.max(knownStopGen, gen)
        if (latched === true) {
          localStopGenFloor = Math.max(localStopGenFloor, gen)
          localStopFailed = false
          clearEpoch++
        }
        if (pendingLocalStops === 0 && gen >= localStopGenFloor) awaitingLocalStop = false
      } else if (latched === true) {
        localStopFailed = false
        clearEpoch++
      }
      onStopState?.(latched)
      return true
    }
    if (latched === true) return apply(true, {kind: 'local_stop'})
    stopEventEpoch++
    clearEpoch++
    onStopState?.(latched)
    return true
  }

  return {
    apply,
    nextSnapshotToken: () => ({seq: ++snapshotSeq, ev: stopEventEpoch}),
    clearToken: () => ({kind: 'clear', ev: stopEventEpoch, clear: clearEpoch}),
    observeCore: coreId => syncCoreId(coreId),
    syncSnapshot: (snap, req = null) => apply(
      extractStopLatched(snap),
      req
        ? {...req, gen: extractStopGen(snap), coreId: extractCoreId(snap)}
        : {kind: 'snapshot', ev: stopEventEpoch, gen: extractStopGen(snap), coreId: extractCoreId(snap)},
    ),
  }
}

export function createCoordinatorClient({doc = globalThis.document, loc = globalThis.location, fetchImpl, kioskTransport} = {}) {
  const meta = readCoordinatorMeta(doc, loc)
  // The isolated adapter is initially inert and may be armed after the page starts.
  const marked = !meta && ['0', '1'].includes(doc?.documentElement?.getAttribute?.('data-hg-kiosk'))
  const kiosk = kioskTransport ?? (marked ? createKioskTransport({doc}) : null)
  const offlineErr = () => Error('Offline mode: no local HIVE Coordinator')

  async function req(path, {method = 'GET', body, rawResponse = false} = {}) {
    if (kiosk) return kioskReq(kiosk, path, {method, body, rawResponse})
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
      let payload = null
      try {
        const j = await res.json()
        if (j && typeof j === 'object') payload = j
        if (j?.detail) detail = String(j.detail)
      } catch {}
      const err = Error(detail)
      err.status = res.status
      if (payload) err.payload = payload
      throw err
    }
    return rawResponse ? res : res.json()
  }

  async function selectedInputs(files,current,allowEmpty=false) {
    if(kiosk || !meta)throw offlineErr()
    if(!Array.isArray(files)||(!files.length&&!allowEmpty)||files.length>16||
       files.some(f=>!Number.isSafeInteger(f?.size)||f.size<=0)||
       files.reduce((n,f)=>n+f.size,0)>8*1024*1024)
      throw Error('Select up to 16 nonempty files totaling 8 MiB or less.')
    const inputs=[], names=inputNames(files)
    for(const [index,file] of files.entries()){
      if(!current())throw Error('Request changed. Select the files again.')
      const data=await file.arrayBuffer()
      if(file.size!==data.byteLength)throw Error('The file changed. Select it again.')
      if(!current())throw Error('Request changed. Select the files again.')
      inputs.push({name:names[index],b64:bytesToBase64(data)})
    }
    if(!current())throw Error('Request changed. Try again.')
    return inputs
  }

  // Focus 17 (plan §3.3): listeners hear 'profile' or 'guest' after a successful switch, guest enter or guest exit.
  const profileListeners = []
  const announce = reason => out => {
    for (const fn of profileListeners.slice()) {
      try { fn(reason) } catch {}
    }
    return out
  }

  return {
    isLive: () => meta !== null || !!kiosk?.isLive?.(),
    isKiosk: () => !!kiosk,
    // Install a consumer once, even if WebKit arms the document after startup.
    whenReady(fn) {
      if (kiosk?.whenReady) return kiosk.whenReady(fn)
      if (meta || kiosk?.isLive?.()) fn()
      return () => {}
    },
    // A slow read cannot remove the native draft dialog. Only the installed
    // adapter can forward a fresh gesture, and GTK checks its own connection.
    get baseUrl() { return meta?.baseUrl ?? (kiosk && (hasKioskBridge(doc) || kiosk.isLive?.()) ? 'kiosk://native' : null) },
    kioskResync: () => (kiosk ? kiosk.resync() : Promise.reject(offlineErr())),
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
    cancelIntent: id => req(`/api/tasks/${encodeURIComponent(id)}/revoke`, {method: 'POST'}),
    async downloadOutput(id, itemId) {
      const res = await req(`/api/tasks/${encodeURIComponent(id)}/outputs/${encodeURIComponent(itemId)}`, {rawResponse: true})
      const buf = new Uint8Array(await res.arrayBuffer())
      const type = res.headers?.get?.('content-type') || 'application/octet-stream'
      return {bytes: buf, type, blob: typeof Blob === 'function' ? new Blob([buf], {type}) : null}
    },
    saveTile: (id, name, editable, expectedParams) => req(`/api/tasks/${encodeURIComponent(id)}/tile`, {method: 'POST', body: {name, editable, expected_params: expectedParams}}),
    listTiles: () => req('/api/tiles'),
    async runTile(tileId, files, goal, params) {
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
      return req(`/api/tiles/${encodeURIComponent(tileId)}/run`, {method: 'POST', body: {goal, files: payloadFiles, params}})
    },
    listRoles: () => req('/api/roles'),
    registerRole: role => req('/api/roles', {method: 'POST', body: role}),
    setPresenter: presenter => req('/api/presenter', {method: 'PUT', body: {presenter}}),
    submitProposal: proposal => req('/api/harmonia/proposals', {method: 'POST', body: proposal}),
    // COMP-09 / COMP-10 Intent Bar, Resource Profiles, App Bridge, Model Packs & BYOK dry preview
    circles: () => req('/api/circles'),
    circleAction: body => req('/api/circles', {method:'POST',body}),
    composeIntent: async (text, files=[], current=()=>true, settings, clarificationContext=null) => {
      const inputs=await selectedInputs(files,current,Boolean(settings))
      if(!current())throw Error('Request changed. Try again.')
      return req('/api/comp/intent/compose',{method:'POST',body:{
        text,data_class:'P0',...(inputs.length?{input_files:inputs}:{}),...(settings?{arguments:settings}:{}),...(clarificationContext?{clarification_context:clarificationContext}:{})
      }})
    },
    planIntent: (text, dataClass = 'P0', parent, clarificationContext = null) => req('/api/comp/intent/plan', {method: 'POST', body: {text, data_class: dataClass, ...(parent?{parent_task_id:parent}:{}), ...(clarificationContext?{clarification_context:clarificationContext}:{})}}),
    async planRecipe(recipe, options={}, current=()=>true) {
      const {circle_use_id,input_files,parent_task_id}=options
    if(parent_task_id&&(circle_use_id||recipe?.action==='circle_slot'))throw Error('Reopen this tool in Circles.')
      if(recipe?.action==='circle_slot'){
        if(!circle_use_id)throw Error('Reopen this tool in Circles.')
        const inputs=await selectedInputs(input_files,current)
        if(!current())throw Error('Request changed. Try again.')
        return req('/api/comp/intent/compose',{method:'POST',body:{recipe,circle_use_id,input_files:inputs}})
      }
      if(input_files!==undefined)throw Error('The selected tool does not take files.')
      return req('/api/comp/intent/plan',{method:'POST',body:{recipe,...(circle_use_id?{circle_use_id}:{}),...(parent_task_id?{parent_task_id}:{})}})
    },
    intentJob: id => req('/api/comp/intent/jobs/'+encodeURIComponent(id)),
    async intentOutput(id){
      const res=await req('/api/comp/intent/jobs/'+encodeURIComponent(id)+'/output',{rawResponse:true})
      const type=(res.headers.get('content-type')||'application/octet-stream').split(';')[0]
      return {bytes:new Uint8Array(await res.arrayBuffer()),type}
    },
    confirmIntent: (proposalId, inputModality, planSha256) => req('/api/comp/intent/confirm', {method: 'POST', body: {proposal_id: proposalId, input_modality: inputModality, plan_sha256: planSha256}}),
    desksInventory: () => req('/api/comp/desks'),
    desksLive: () => req('/api/comp/desks/live'),
    watchDesk: (archetypeId, watching) => req('/api/comp/desks/' + encodeURIComponent(archetypeId) + '/watch', {method: 'POST', body: {watching: Boolean(watching)}}),
    compProfileStatus: () => req('/api/comp/profiles/status'),
    switchCompProfile: profile => req('/api/comp/profiles/switch', {method: 'POST', body: {profile}}),
    listCompApps: () => req('/api/comp/apps'),
    compModelPacks: () => req('/api/comp/models/packs'),
    byokPreview: body => req('/api/comp/byok/preview', {method: 'POST', body}),
    harmoniaWhy: provenanceId => req(provenanceId != null ? `/api/harmonia/why?provenance_id=${encodeURIComponent(String(provenanceId))}` : '/api/harmonia/why'),
    harmoniaOverride: (kind, provenanceId = null, ruleId = null) => req('/api/harmonia/override', {method: 'POST', body: {kind, provenance_id: provenanceId, rule_id: ruleId}}),
    harmoniaState: patch => req('/api/harmonia/state', {method: 'POST', body: patch}),
    harmoniaFlush: () => req('/api/harmonia/flush', {method: 'POST'}),
    harmoniaIntent: (intent, doneWhen = '', {profile_generation, stop_generation} = {}) =>
      req('/api/harmonia/intent', {method: 'POST', body: {intent, done_when: doneWhen, profile_generation, stop_generation}}),
    harmoniaCloseIntent: (id, outcome = 'done', {profile_generation, stop_generation} = {}) =>
      req('/api/harmonia/intent/close', {method: 'POST', body: {id, outcome, profile_generation, stop_generation}}),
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
    voiceDraft: (bytes,generation) => req('/api/voice/utterance', {method:'POST',body:{mode:'draft',audio_b64:bytesToBase64(bytes),sample_rate:16000,generation}}),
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
    audioStatus: () => req('/api/audio/status'),
    async audioOutput(id) {
      if (typeof id !== 'string' || !/^[a-zA-Z0-9_-]{1,96}$/.test(id)) throw Error('Invalid audio result.')
      const res = await req('/api/audio/results/'+id, {rawResponse:true})
      const mime = res.headers.get('content-type')?.split(';')[0]
      if (!['audio/wav','audio/x-wav','audio/mpeg','audio/ogg','audio/flac'].includes(mime)) throw Error('Unexpected audio format.')
      const length = Number(res.headers.get('content-length'))
      const expected = res.headers.get('x-content-sha256')
      if (!Number.isSafeInteger(length) || length <= 0 || length > 32*1024*1024 || !/^[a-f0-9]{64}$/.test(expected)) {
        throw Error('Unverified audio output.')
      }
      const blob = await res.blob()
      if (blob.size !== length) throw Error('Unexpected audio size.')
      const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())
      const hex = [...new Uint8Array(digest)].map(n=>n.toString(16).padStart(2,'0')).join('')
      if (hex !== expected) throw Error('Audio checksum mismatch.')
      return blob
    },
    async uploadAudio(name, bytesOrB64, ticket={}) {
      let b64
      if (typeof bytesOrB64 === 'string') b64 = bytesOrB64
      else if (bytesOrB64 && typeof bytesOrB64.arrayBuffer === 'function') b64 = bytesToBase64(await bytesOrB64.arrayBuffer())
      else b64 = bytesToBase64(bytesOrB64)
      return req('/api/audio/upload', {method: 'POST', body: {...ticket, name, data_b64: b64}})
    },
    audioEdl: body => req('/api/audio/edl', {method: 'POST', body}),
    audioHum: (body = {}) => req('/api/audio/hum', {method: 'POST', body}),
    audioNarration: (body = {}) => req('/api/audio/narration', {method: 'POST', body}),

    // Focus 5 Storyboard, Learning/Tutor, Sandbox, Skills, Catalog, 3D Studio & Channels endpoints.
    storyTimeline: () => req('/api/story/timeline'),
    learningOptimize: (body = {}) => req('/api/learning/optimize', {method: 'POST', body}),
    showScout: () => req('/api/show/scout'),
    showStages: () => req('/api/show/stages'),
    showWorkMap: (project, changed) => {
      const q = new URLSearchParams({...(project ? {project} : {}), ...(changed ? {changed} : {})}).toString()
      return req('/api/show/work-map' + (q ? '?' + q : ''))
    },
    selfTuneStatus: () => req('/api/self-tune/status'),
    selfTuneUndo: entry => req('/api/self-tune/undo', {method: 'POST', body: {entry}}),
    learningRollback: (body = {}) => req('/api/learning/rollback', {method: 'POST', body}),
    sandboxCheck: (body = {}) => req('/api/sandbox/check', {method: 'POST', body}),
    skillsList: () => req('/api/skills/list'),
    listLocalTools: async ({withEngines=false}={}) => {
      const get=offset=>req('/api/factory/catalog?offset='+offset+'&limit=200')
      const first=await get(0)
      const items=[...first.items]
      for(let i=200;i<(first.matching||0);i+=200)items.push(...(await get(i)).items)
      const tools=items.filter(item=>item.operation)
      return withEngines&&Array.isArray(first.creator_engines) ? [...tools,...first.creator_engines] : tools
    },
    factoryCatalog: (q = '') => req(q ? `/api/factory/catalog?q=${encodeURIComponent(q)}` : '/api/factory/catalog'),
    tutorLesson: (body = {}) => req('/api/tutor/lesson', {method: 'POST', body}),
    factoryMesh: (body = {}) => req('/api/factory/mesh', {method: 'POST', body}),
    coachCheck: (body = {}) => req('/api/harmonia/coach/check', {method: 'POST', body}),
    ambientAction: (body = {}) => req('/api/harmonia/ambient', {method: 'POST', body}),
    harmoniaAudit: () => req('/api/harmonia/audit', {method: 'POST', body: {}}),

    // Stage 6 Multi-Profile, Declarative Covers (M61), Planning & V4 App Forge / AG-UI endpoints.
    profilesList: () => req('/api/profiles'),
    profileUpdate: (body = {}) => req('/api/profiles/preferences', {method: 'POST', body}),
    profileSwitch: (body = {}) => req('/api/profiles/switch', {method: 'POST', body}).then(announce('profile')),
    guestEnter: (body = {}) => req('/api/profiles/guest/enter', {method: 'POST', body}).then(announce('guest')),
    guestExit: (body = {}) => req('/api/profiles/guest/exit', {method: 'POST', body}).then(announce('guest')),
    onProfileChange(fn) {
      if (typeof fn !== 'function') return () => {}
      profileListeners.push(fn)
      return () => {
        const i = profileListeners.indexOf(fn)
        if (i >= 0) profileListeners.splice(i, 1)
      }
    },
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
    getMeshLanPolicy: () => req('/api/v4/mesh/lan-policy'),
    createPairingChallenge: (body = {}) => req('/api/v4/mesh/pair/challenge', {method: 'POST', body}),
    revokeMeshDevice: (deviceId) => req('/api/v4/mesh/pair/revoke', {method: 'POST', body: typeof deviceId === 'object' ? deviceId : {device_id: deviceId}}),
    registerMeshWorker: (body = {}) => req('/api/v4/mesh/workers/register', {method: 'POST', body}),
    dispatchMeshJob: (body = {}) => req('/api/v4/mesh/jobs/dispatch', {method: 'POST', body}),
    failoverMeshJobs: (body = {}) => req('/api/v4/mesh/jobs/failover', {method: 'POST', body}),
    adviseMeshOffload: (body = {}) => req('/api/v4/mesh/offload/advise', {method: 'POST', body}),
    getMeshCompanionPreview: (params = {}) => {
      const qp = new URLSearchParams()
      if (params?.form != null) qp.set('form', String(params.form))
      if (params?.battery_pct != null) qp.set('battery_pct', String(params.battery_pct))
      const q = qp.toString()
      return req('/api/v4/mesh/companion-preview' + (q ? '?' + q : ''))
    },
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
    // Focus 13 Everyday Suite (Files, Office/PDF, Encrypted Comms, Utils)
    f13FilesStatus: () => req('/api/f13/files/status'),
    f13FilesBackupStatus: () => req('/api/f13/files/status'),
    f13FilesBrowse: (body = {}) => req('/api/f13/files/browse', {method: 'POST', body: {
      rel_dir: body.rel_dir ?? body.path ?? '.',
      ...(body.query ? {query: String(body.query)} : {}),
    }}),
    f13FilesChecksum: (body = {}) => req('/api/f13/files/checksum', {method: 'POST', body: {
      path: body.path,
      algorithm: body.algorithm ?? 'sha256',
    }}),
    f13FilesDuplicates: (body = {}) => req('/api/f13/files/duplicates', {method: 'POST', body: {
      target_dir: body.target_dir ?? body.path ?? '.',
    }}),
    f13FilesPerceptualDedupe: (body = {}) => req('/api/f13/files/perceptual-duplicates', {method: 'POST', body: {
      folder: body.folder ?? body.path ?? '.',
      ...(body.max_hamming !== undefined ? {max_hamming: body.max_hamming} : {}),
    }}),
    f13FilesArchive: (body = {}) => {
      const target = String(body?.archive_path || 'bundle.zip')
      const low = target.toLowerCase()
      const ep = (low.endsWith('.tar') || low.endsWith('.tar.gz') || low.endsWith('.tgz'))
        ? '/api/f13/files/tar/create'
        : '/api/f13/files/zip/create'
      const rawSources = Array.isArray(body?.source_paths)
        ? body.source_paths
        : (body?.source_path ? [String(body.source_path)] : ['.'])
      return req(ep, {method: 'POST', body: {
        source_paths: rawSources,
        archive_path: target,
      }})
    },
    f13FilesRenameDryRun: (body = {}) => req('/api/f13/files/rename/plan', {method: 'POST', body: {
      target_dir: body.target_dir ?? body.path ?? '.',
      prefix: body.prefix ?? '',
      suffix: body.suffix ?? '',
      replace_from: body.replace_from ?? body.pattern ?? '',
      replace_to: body.replace_to ?? body.replacement ?? '',
      apply: false,
    }}),
    f13FilesSyncDryRun: (body = {}) => req('/api/f13/files/sync/plan', {method: 'POST', body: {
      src_dir: body.src_dir ?? body.source ?? '.',
      dst_dir: body.dst_dir ?? body.destination ?? '.',
      delete_extraneous: false,
    }}),
    f13OfficeStatus: () => req('/api/f13/office/status'),
    f13OfficeCreateDocx: (body = {}) => req('/api/f13/office/docx/create', {method: 'POST', body: {
      title: body.title ?? 'Document',
      output_path: body.output_path ?? body.path ?? 'document.docx',
      paragraphs: Array.isArray(body.paragraphs) ? body.paragraphs : (String(body.text ?? 'Local document').split(/\r?\n/).filter(Boolean)),
    }}),
    f13OfficeReadDocx: (body = {}) => req('/api/f13/office/docx/read', {method: 'POST', body: {docx_path: body.docx_path ?? body.path}}),
    f13OfficeMarkdownToDocx: (body = {}) => req('/api/f13/office/docx/from-markdown', {method: 'POST', body: {
      output_path: body.output_path ?? body.path ?? 'from-markdown.docx',
      md_text: body.md_text ?? body.markdown ?? body.text ?? '',
    }}),
    f13OfficeMailMerge: (body = {}) => req('/api/f13/office/mail-merge', {method: 'POST', body: {
      template_text_or_docx: body.template_text_or_docx ?? body.template_path ?? 'Hello {{name}}',
      records: Array.isArray(body.records) && body.records.length ? body.records : [{name: 'Local Recipient', date: '2026-12-19'}],
      output_dir: body.output_dir ?? 'mail_merge_out',
      output_format: body.output_format ?? 'docx',
    }}),
    f13OfficeCreatePdf: (body = {}) => req('/api/f13/office/pdf/create', {method: 'POST', body: {
      title: body.title ?? 'Document',
      output_path: body.output_path ?? body.path ?? 'document.pdf',
      lines: Array.isArray(body.lines) ? body.lines : (String(body.text ?? 'Local PDF').split(/\r?\n/).filter(Boolean)),
    }}),
    f13OfficeInspectPdf: (body = {}) => req('/api/f13/office/pdf/inspect', {method: 'POST', body: {pdf_path: body.pdf_path ?? body.path}}),
    f13OfficeMergePdf: (body = {}) => req('/api/f13/office/pdf/merge', {method: 'POST', body: {
      pdf_paths: Array.isArray(body.pdf_paths)
        ? body.pdf_paths
        : (Array.isArray(body.inputs) ? body.inputs : String(body.inputs ?? '').split(',').map((s) => s.trim()).filter(Boolean)),
      output_path: body.output_path ?? 'merged.pdf',
    }}),
    f13OfficeSplitPdf: (body = {}) => req('/api/f13/office/pdf/split', {method: 'POST', body: {
      pdf_path: body.pdf_path ?? body.path,
      page_range: body.page_range ?? '1',
      output_path: body.output_path ?? 'split-p1.pdf',
    }}),
    f13OfficeOcrSidecar: (body = {}) => {
      const img = String(body.image_path ?? body.path ?? 'scan.png')
      return req('/api/f13/office/ocr/sidecar', {method: 'POST', body: {
        image_path: img,
        output_txt: body.output_txt ?? (img + '.txt'),
      }})
    },
    f13OfficeSignEd25519: (body = {}) => req('/api/f13/office/sign', {method: 'POST', body: {
      file_path: body.file_path ?? body.path,
      proposal_id: body.proposal_id ?? '',
      signer_label: body.signer_label ?? 'local-user',
      user_private_key_pem: body.user_private_key_pem ?? '',
    }}),
    f13CommsVaultStatus: () => req('/api/f13/comms/status'),
    f13CommsVaultUnlock: (body = {}) => req('/api/f13/comms/vault/unlock', {method: 'POST', body: {
      ...(body.profile_id ? {profile_id: String(body.profile_id)} : {}),
      ...(body.passphrase ? {passphrase: String(body.passphrase)} : {}),
      ...(body.recovery_code ? {recovery_code: String(body.recovery_code)} : {}),
    }}),
    f13CommsVaultLock: (body = {}) => req('/api/f13/comms/vault/lock', {method: 'POST', body}),
    f13CommsMailThreads: (body = {}) => req('/api/f13/comms/mail/search', {method: 'POST', body: {
      query: body?.query ?? '',
      ...(body?.profile_id ? {profile_id: String(body.profile_id)} : {}),
    }}),
    f13CommsContacts: (opts = {}) => {
      const q = String(opts?.query ?? opts?.q ?? '').trim()
      return req('/api/f13/comms/contacts' + (q ? '?q=' + encodeURIComponent(q) : ''))
    },
    f13CommsCalendar: () => req('/api/f13/comms/calendar/events'),
    f13CommsImportIcs: (body = {}) => req('/api/f13/comms/calendar/import-ics', {method: 'POST', body: {
      ics: String(body?.ics ?? body?.text ?? ''),
      ...(body?.profile_id ? {profile_id: String(body.profile_id)} : {}),
    }}),
    f13CommsExportIcs: () => req('/api/f13/comms/calendar/export-ics'),
    f13CommsMeetingMinutes: (body = {}) => req('/api/f13/comms/meetings/minutes', {method: 'POST', body: {
      title: String(body?.title ?? body?.topic ?? ''),
      transcript_or_notes: String(body?.transcript_or_notes ?? body?.notes ?? ('Consented local notes for ' + String(body?.title ?? body?.topic ?? 'meeting'))),
      consent_recorded: Boolean(body?.consent_recorded ?? body?.consented),
      ...(body?.profile_id ? {profile_id: String(body.profile_id)} : {}),
    }}),
    f13UtilsStatus: () => req('/api/f13/utils/status'),
    f13UtilsCalc: (body = {}) => req('/api/f13/utils/calc', {method: 'POST', body}),
    f13UtilsUnits: (body = {}) => req('/api/f13/utils/units', {method: 'POST', body}),
    f13UtilsTimezone: (body = {}) => req('/api/f13/utils/timezone', {method: 'POST', body}),
    f13UtilsDateDiff: (body = {}) => req('/api/f13/utils/date-diff', {method: 'POST', body}),
    f13UtilsCurrency: (body = {}) => req('/api/f13/utils/currency', {method: 'POST', body}),
    f13UtilsQr: (body = {}) => req('/api/f13/utils/qr', {method: 'POST', body}),
    f13UtilsChronometerAction: (action, body = {}) => req('/api/f13/utils/chronometer/' + encodeURIComponent(String(action || 'snapshot')), {method: 'POST', body}),
    f13UtilsClipboardToggle: (body = {}) => req('/api/f13/utils/clipboard/toggle', {method: 'POST', body}),
    f13UtilsClipboardPush: (body = {}) => req('/api/f13/utils/clipboard/push', {method: 'POST', body}),
    f13UtilsClipboardClear: (body = {}) => req('/api/f13/utils/clipboard/clear', {method: 'POST', body}),
    f15PhotoStatus: () => req('/api/f15/photo/status'),
    f15PhotoInspect: (body = {}) => req('/api/f15/photo/inspect', {method: 'POST', body}),
    f15PhotoPipeline: (body = {}) => req('/api/f15/photo/pipeline', {method: 'POST', body}),
    f15PhotoRemoveBg: (body = {}) => req('/api/f15/photo/remove-bg', {method: 'POST', body}),
    f15VideoStatus: () => req('/api/f15/video/status'),
    f15VideoValidateEdl: (body = {}) => req('/api/f15/video/edl/validate', {method: 'POST', body}),
    f15VideoRenderEdl: (body = {}) => req('/api/f15/video/edl/render', {method: 'POST', body}),
    f15VideoProxy: (body = {}) => req('/api/f15/video/proxy', {method: 'POST', body}),
    f15VideoBroadcast: (body = {}) => req('/api/f15/video/broadcast', {method: 'POST', body}),
    f15MediaGenStatus: () => req('/api/f15/mediagen/status'),
    f15MediaGenBridgeSpec: () => req('/api/f15/mediagen/bridge-spec'),
    f15MediaGenRegisterConsent: (body = {}) => req('/api/f15/mediagen/consent/register', {method: 'POST', body}),
    f15MediaGenRevokeConsent: (body = {}) => req('/api/f15/mediagen/consent/revoke', {method: 'POST', body}),
    f15MediaGenListConsents: () => req('/api/f15/mediagen/consents'),
    f15MediaGenGenerate: (body = {}) => req('/api/f15/mediagen/generate', {method: 'POST', body}),
    f16GameStatus: () => req('/api/f16/game/status'),
    f16GameValidate: (body = {}) => req('/api/f16/game/validate', {method: 'POST', body}),
    f16GamePlaytest: (body = {}) => req('/api/f16/game/playtest', {method: 'POST', body}),
    f16GameExportHtml: (body = {}) => req('/api/f16/game/export/html', {method: 'POST', body}),
    f16GameExportEngine: (body = {}) => req('/api/f16/game/export/engine', {method: 'POST', body}),
    f163dStatus: () => req('/api/f16/3d/status'),
    f163dValidateMesh: (body = {}) => req('/api/f16/3d/validate-mesh', {method: 'POST', body}),
    f163dLod: (body = {}) => req('/api/f16/3d/lod', {method: 'POST', body}),
    f163dRigPlan: (body = {}) => req('/api/f16/3d/rig-plan', {method: 'POST', body}),
    f163d4dAnyoneRun: (body = {}) => req('/api/f16/3d/4danyone/run', {method: 'POST', body}),
    // Focus 17 (contract focus17-contract.json `client` names).
    f18Professions: () => req('/api/f18/professions'),
    f18Draft: body => req('/api/f18/professions/run', {method: 'POST', body}),
    f18LoadRoles: () => req('/api/roles/pack', {method: 'POST', body: {pack: 'professions'}}),
    f17MotionStatus: () => req('/api/f17/motion/status'),
    f17MotionDetect: (body = {}) => req('/api/f17/motion/gestures/detect', {method: 'POST', body}),
    f17MotionRepsCount: (body = {}) => req('/api/f17/motion/reps/count', {method: 'POST', body}),
    f17AvatarStatus: () => req('/api/f17/avatar/status'),
    f17AvatarLipsync: (body = {}) => req('/api/f17/avatar/lipsync', {method: 'POST', body}),
    f17TeachStatus: () => req('/api/f17/teach/status'),
    f17TeachCourse: courseId => req(`/api/f17/teach/courses/${encodeURIComponent(String(courseId))}`),
    f17TeachCourseValidate: (body = {}) => req('/api/f17/teach/courses/validate', {method: 'POST', body}),
    f17TeachExercises: () => req('/api/f17/teach/exercises'),
    f17TeachPlot: (body = {}) => req('/api/f17/teach/plot', {method: 'POST', body}),
    f17TeachCardAdd: (body = {}) => req('/api/f17/teach/cards/add', {method: 'POST', body}),
    f17TeachCardReview: (body = {}) => req('/api/f17/teach/cards/review', {method: 'POST', body}),
    f17TeachCardsDue: deck => req(`/api/f17/teach/cards/due?deck=${encodeURIComponent(String(deck))}`),
    f17TeachCardsExport: (body = {}) => req('/api/f17/teach/cards/export', {method: 'POST', body}),
    f17TeachLessonPackage: (body = {}) => req('/api/f17/teach/lesson/package', {method: 'POST', body}),
    sovereignHarnessStatus: () => req('/api/sovereign-harness/status'),
    appsList: () => req('/api/apps'),
    playProgress: () => req('/api/play'),
    playRun: body => req('/api/play/run', {method: 'POST', body}),
    playAvoid: body => req('/api/play/avoid', {method: 'PUT', body}),
    playWorkPiece: body => req('/api/play/work-piece', {method: 'POST', body}),
    playFocusSession: body => req('/api/play/focus-session', {method: 'POST', body}),
    getOpsStatus: (month) => req('/api/ops/status' + (month ? '?month=' + encodeURIComponent(month) : '')),
    getHearthLedger: (month) => req('/api/hearth/ledger' + (month ? '?month=' + encodeURIComponent(month) : '')),
    verifyHearthAnswer: (body) => req('/api/hearth/verify-answer', {method: 'POST', body}),
    getHearthNotes: () => req('/api/hearth/notes'),
    saveHearthNote: (name, content) => req('/api/hearth/notes', {method: 'POST', body: {name, content}}),
    deleteHearthNote: (name) => req(`/api/hearth/notes/${encodeURIComponent(String(name))}`, {method: 'DELETE'}),
    getHearthModules: () => req('/api/hearth/modules'),
    aguiSnapshot: () => req('/api/agui/snapshot'),

    connectAgUiEvents(onEvent, {lastSeq, onError, reconnectMs = 0} = {}) {
      if (kiosk) {
        return pollKiosk(kiosk, async () => {
          const snap = await kiosk.resync()
          return snap?.agui_snapshot ?? snap
        }, onEvent, {onError, reconnectMs})
      }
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

    connectEvents(onEvent, {onError, reconnectMs = 0, getRequestToken = null} = {}) {
      if (kiosk) {
        return pollKiosk(kiosk, async () => {
          const requestToken = getRequestToken?.()
          const snapshot = await kiosk.req('/api/snapshot')
          return requestToken !== undefined ? {type: 'snapshot', snapshot, requestToken} : {type: 'snapshot', snapshot}
        }, onEvent, {onError, reconnectMs})
      }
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
                  try {
                    const event = JSON.parse(jsonStr)
                    if (event.type === 'profile_changed') announce('profile')()
                    onEvent(event)
                  } catch {}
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
