// The queue everything hangs on. Two sources, both real: the workshop (this processor builds the thing, in a worker) and HIVE's own tasks.
// Nothing here waits on a clock: a job is as far as its work is.
import {createBuildQueue} from '../../../scaffold/interface/genesis/arena/forge/queue.mjs'
import {estimateSec, speedFrom} from '../../../scaffold/interface/genesis/arena/forge/bake.mjs'
import {CATALOG, catalogItem} from '../../../scaffold/interface/genesis/arena/forge/catalog.mjs'
import {castIssue} from '../../../scaffold/interface/genesis/arena/clips.mjs'
import {createCoordinatorClient} from '../../../scaffold/interface/genesis/coordinator-client.mjs'
import {DESK} from './plans.js'
import {GODS} from '../../../scaffold/interface/genesis/arena/roster.mjs'

export const FORGE = {QUEUED: 'queued', BUILDING: 'running', COMPLETED: 'done', FAILED: 'failed', CANCELLED: 'cancelled'}
const WORDS = {done: 'done completed complete ready finished', failed: 'failed error', cancelled: 'revoked cancelled canceled stopped', running: 'running working', queued: 'queued draft pending paused waiting proposed new'}
export const hiveState = word => Object.keys(WORDS).find(k => WORDS[k].split(' ').includes(String(word).toLowerCase())) ?? 'queued'
/** A task record of the Coordinator (task_store.py) as this page needs it. A draft has no run yet: nothing works on it. */
export function readTask(t) {
  const items = t.run?.items ?? t.items ?? [], steps = (Array.isArray(items) ? items : []).map((i, k) => ({name: String(i?.name ?? 'step ' + (k + 1)).slice(0, 60), state: hiveState(i?.status ?? i?.state)}))
  const recorded = !t.run && t.recovery?.step === 'recorded' && ['stage6', 'v4_route', 'learning', 'retention', 'audio'].includes(t.kind)
  const word = t.run?.state ?? t.state ?? (recorded ? 'done' : undefined)
  const revoked = Array.isArray(t.authorized) && t.authorized.length > 0 && t.authorized.every(a => a?.revoked), state = hiveState(word)
  return {steps, state: revoked && state !== 'done' ? 'cancelled' : state, paused: String(word).toLowerCase() === 'paused', draft: !word, reason: t.run?.error ? String(t.run.error).slice(0, 200) : null}
}
export const privateTask = j => j?.kind === 'intent' || j?.kind === 'audio'
export const isOpen = j => j.state === 'queued' || j.state === 'running'
const EVENTS = 200, KEEP = 60

/** An order as data: the same form for a click, a button on the wall and a typed command. */
export function checkOrder(o) {
  const {cmd, ...a} = o ?? {}, only = (...k) => { for (const n of Object.keys(a)) if (!k.includes(n)) throw Error(`${cmd} takes no ${n}`) }
  if (cmd === 'order.furniture') { only('item', 'detail'); if (typeof a.item !== 'string' || !['FURNITURE_PROP', 'MOLDED_SCULPTURE'].includes(catalogItem(a.item)?.category)) throw Error('order.furniture: item is one of ' + CATALOG.filter(c => ['FURNITURE_PROP', 'MOLDED_SCULPTURE'].includes(c.category)).map(c => c.id).join(', ')) }
  else if (cmd === 'order.temple') { only('god', 'detail'); if (!GODS.includes(a.god)) throw Error('order.temple: god is one of ' + GODS.join(', ')) }
  else if (cmd === 'order.room') only('detail')
  else throw Error('There is no order ' + String(cmd).slice(0, 40))
  if (a.detail !== undefined && !['draft', 'fine', 'museum'].includes(a.detail)) throw Error(cmd + ': detail is draft, fine or museum')
  return {cmd, detail: 'draft', ...a}
}

export async function createJobs({store, workerSource, onEvent, onLive, onStopState = null, mayStart = () => {}}) {
  const jobs = [], byForge = new Map(), url = URL.createObjectURL(new Blob([workerSource], {type: 'text/javascript'})), client = createCoordinatorClient(), seen = new Map()
  let worker = null, speed = await store.get('speed', 'here').catch(() => null), task = null, live = false, count = 0, saved = ''
  const log = (job, text) => { job.lines.push(`${new Date().toISOString().slice(11, 23)}  ${text}`); if (job.lines.length > EVENTS) job.lines.shift() }
  function tell(job, what, more) { log(job, what + (more ? '  ' + more : '')); onEvent(job, what); keep() }
  // Open orders survive a reload. The work in flight does not: it starts over.
  function keep() { const now = jobs.filter(j => j.source === 'forge' && !j.extra.again && (isOpen(j) || j.state === 'failed')).map(({order, title, god, site, extra, seed, state, reason}) => ({order, title, god, site, extra, seed, failed: state === 'failed' ? reason : null})); const s = JSON.stringify(now); if (s !== saved) { saved = s; store.put('queue', 'orders', now).catch(() => {}) } }
  function trim() { const old = jobs.filter(j => !isOpen(j) && (j.told || j.state === 'cancelled')); while (jobs.length > KEEP && old.length) { const j = old.shift(); jobs.splice(jobs.indexOf(j), 1); byForge.delete(j.forgeId); seen.delete(j.id) } }
  // The workshop's own list needs no history: the jobs here keep it. Not inside its own callback.
  const done = j => { const id = j.forgeId; queueMicrotask(() => { queue.remove(id); trim() }) }

  function open() {
    if (worker) return worker
    worker = new Worker(url)
    worker.onmessage = ({data}) => {
      if (data.type === 'speed') { speed = data.samplesPerSec; store.put('speed', 'here', speed).catch(() => {}); queue.tick(); return }
      if (!task || data.jobId !== task.id) return
      if (data.type === 'progress') { const j = byForge.get(task.id); if (j) j.samples = data.samples; task.onProgress(data.progress); return }
      const t = task; task = null
      if (data.type !== 'done') return t.fail(Error(data.reason ?? 'Stopped'))
      if (data.result.ms > 0) { speed = speedFrom({id: t.item}, data.result); store.put('speed', 'here', speed).catch(() => {}) }
      t.done({result: data.result})
    }
    worker.onerror = e => { e.preventDefault(); worker.terminate(); worker = null; const t = task; task = null; t?.fail(Error('The workshop stopped: ' + e.message)) }
    return worker
  }
  const run = (item, {onProgress, signal}) => new Promise((done, fail) => {
    task = {id: item.id, item: item.catalogId, onProgress, done, fail}
    signal.addEventListener('abort', () => { worker?.postMessage({type: 'cancel', jobId: item.id}); if (task?.id === item.id) task = null; fail(Error('Stopped')) })
    open().postMessage({type: 'bake', jobId: item.id, spec: {id: item.catalogId, seed: item.seed, detail: item.detail}})
  })
  const queue = createBuildQueue({run, estimate: spec => speed ? estimateSec(spec, speed) : null,
    onUpdate(items) {
      for (const i of items) {
        const j = byForge.get(i.id)
        if (!j || j.state === 'done') continue
        const next = FORGE[i.status], was = j.state
        j.progress = i.progress; j.eta = i.cumulativeEtaSec; j.reason = i.reason ?? null
        for (let k = 0; k < 4; k++) j.steps[k].state = next === 'done' || i.progress >= (k + 1) / 4 ? 'done' : next === 'running' && i.progress >= k / 4 ? 'running' : next === 'failed' ? 'failed' : 'queued'
        if (next === was || next === 'done') continue          // done is told by onCompleted, with the finished thing in hand
        j.state = next
        if (next === 'running') j.started = Date.now(); else if (next !== 'queued') done(j)
        tell(j, next, next === 'failed' ? j.reason : next === 'running' ? `worker bake ${i.catalogId} --seed ${i.seed} --detail ${i.detail}` : '')
      }
    },
    onProgress(i) { const j = byForge.get(i.id), p = Math.floor(i.progress * 10); if (j && p !== j.tenth) { j.tenth = p; log(j, `progress ${Math.round(i.progress * 100)} %  ${j.samples ? j.samples.toLocaleString('en') + ' samples' : ''}`) } },
    onCompleted(i, {result}) {
      const j = byForge.get(i.id); if (!j) return
      Object.assign(j, {state: 'done', progress: 1, ended: Date.now(), ms: result.ms, samples: result.samples, triangles: result.indices.length / 3, result}); j.steps.forEach(s => { s.state = 'done' })
      tell(j, 'done', `${(result.ms / 1000).toFixed(1)} s of processor work, ${result.samples.toLocaleString('en')} samples, ${j.triangles.toLocaleString('en')} triangles`)
      j.result = null; done(j); trim()
    }})
  if (!speed) open().postMessage({type: 'measure'})
  const beat = setInterval(() => queue.tick(), 30_000)

  function send(j) { const item = queue.enqueue({catalogId: j.item, detail: j.order.detail, placement: {x: j.site.x, y: 0, z: j.site.z}, seed: j.seed, name: j.title}); return item.id }
  // The queue speaks before it returns the id, so the job is bound first and brought up to date after.
  function bind(j) { byForge.delete(j.forgeId); j.forgeId = send(j); byForge.set(j.forgeId, j); queue.tick() }
  function order({order, item, title, god, site, extra = {}, seed = Math.floor(Math.random() * 2 ** 31), failed = null}) {
    const j = {id: 'w' + Date.now().toString(36) + (count++).toString(36), source: 'forge', order, item, title, god, site, extra, seed, state: failed ? 'failed' : 'queued', reason: failed, progress: 0, eta: null, lines: [], steps: ['rough shape', 'surface', 'light and shade', 'last quarter'].map(name => ({name, state: 'queued'})), told: false, created: Date.now()}
    jobs.push(j); tell(j, 'ordered', JSON.stringify(order))
    if (!failed) bind(j)
    return j
  }

  // ---- HIVE
  function hear(t) {
    const id = t?.id ?? t?.task_id
    if (id === undefined) return
    const key = 'hive:' + id, text = String(t.goal ?? t.title ?? t.kind ?? 'A task').slice(0, 60), {steps, state: now, paused, draft, reason} = readTask(t)
    let j = seen.get(key)
    if (j?.let && now !== 'failed') j.let = false
    const state = j?.let ? 'cancelled' : now                // let go by him: the same failure is no news
    if (!j) {
      j = {id: key, hiveId: String(id), source: 'hive', kind: t.kind, title: text, god: castIssue({text, kind: String(t.kind ?? '')}).god, site: {x: DESK.x, z: DESK.z}, extra: {}, state: null, progress: 0, eta: null, lines: [], steps, told: false, created: t.created ?? Date.now(), order: null, reason, paused, draft}
      seen.set(key, j); jobs.push(j); trim()
      // What had ended before this page opened is history, not news.
      if (!['queued', 'running'].includes(state)) { j.state = state; j.progress = state === 'done' ? 1 : 0; j.told = true; j.raw = t; log(j, state + '  (before this page was opened)'); trim(); return }
    }
    const was = j.state, n = steps.filter(s => s.state === 'done').length
    j.steps = steps; j.raw = t; j.progress = state === 'done' ? 1 : steps.length ? n / steps.length : 0; Object.assign(j, {reason, paused, draft})
    if (state !== was) { j.state = state; if (state !== 'done' && state !== 'failed') j.told = false; if (state === 'running') j.started ??= Date.now(); if (state === 'done') j.ended = Date.now(); tell(j, was ? state : 'ordered', state === 'failed' ? j.reason ?? '' : `${n}/${steps.length} steps`); if (state === 'cancelled') trim() } else log(j, `event  ${n}/${steps.length} steps`)
  }
  const link = v => { if (v !== live) onLive(live = v) }
  let epoch = 0, latest = 0
  function clearPrivate(keep = new Set()) {
    for (const j of jobs.slice()) if (privateTask(j) && !keep.has(j.hiveId)) {
      seen.delete(j.id)
      jobs.splice(jobs.indexOf(j), 1)
      Object.assign(j, {title: 'Private job', raw: null, lines: [], reason: null, told: true, state: 'cancelled'})
    }
  }
  async function list() {
    const seq = ++latest
    try {
      const r = await client.listTasks()
      if (seq !== latest) return
      const tasks = Array.isArray(r) ? r : r?.tasks ?? []
      clearPrivate(new Set(tasks.filter(privateTask).map(t => t.id)))
      for (const t of tasks.filter((t, i) => i < KEEP || seen.has('hive:' + (t?.id ?? t?.task_id))).reverse()) hear(t)
      link(true)
    } catch { if (seq === latest) { clearPrivate(); link(false) } }
  }
  let stopEventEpoch = 0, snapshotSeq = 0, appliedSnapshotSeq = 0, knownStopGen = -1, localStopGenFloor = -1, awaitingLocalStopGen = false
  const extractStopLatched = snap => {
    if (!snap || typeof snap !== 'object') return null
    if (typeof snap.control_state?.stop_latched === 'boolean') return snap.control_state.stop_latched
    if (typeof snap.stop_latched === 'boolean') return snap.stop_latched
    return null
  }
  const extractStopGen = obj => {
    if (!obj || typeof obj !== 'object') return null
    for (const v of [obj.stop_generation, obj.control_state?.stop_generation, obj.result?.stop_generation]) {
      if (typeof v === 'number' && Number.isFinite(v)) return v
    }
    return null
  }
  const applyStop = (latched, req = null) => {
    if (typeof latched !== 'boolean') return false
    const gen = req && typeof req.gen === 'number' && Number.isFinite(req.gen) ? req.gen : null
    if (req?.kind === 'local_stop') {
      stopEventEpoch++
      awaitingLocalStopGen = true
      localStopGenFloor = Math.max(localStopGenFloor, knownStopGen + 1, 1)
      onStopState?.(true)
      return true
    }
    if (req?.kind === 'server_stop') {
      stopEventEpoch++
      if (gen !== null) {
        if (gen >= localStopGenFloor) awaitingLocalStopGen = false
        knownStopGen = Math.max(knownStopGen, gen)
        localStopGenFloor = Math.max(localStopGenFloor, gen)
      }
      onStopState?.(true)
      return true
    }
    if (req?.kind === 'sse_clear') {
      if (latched === false) {
        if (gen !== null && (gen < localStopGenFloor || gen < knownStopGen)) return false
        if (gen === null && (awaitingLocalStopGen || knownStopGen >= 1 || localStopGenFloor >= 1)) return false
      }
      stopEventEpoch++
      awaitingLocalStopGen = false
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
      if (latched === false) {
        if (gen !== null && gen < localStopGenFloor) return false
        if (gen === null && awaitingLocalStopGen) return false
      }
      if (req.seq != null) appliedSnapshotSeq = req.seq
      if (gen !== null) {
        knownStopGen = Math.max(knownStopGen, gen)
        if (latched === true) localStopGenFloor = Math.max(localStopGenFloor, gen)
        if (gen >= localStopGenFloor) awaitingLocalStopGen = false
      }
      onStopState?.(latched)
      return true
    }
    if (latched === true) {
      return applyStop(true, {kind: 'local_stop'})
    }
    stopEventEpoch++
    onStopState?.(latched)
    return true
  }
  const syncStop = (snap, req = null) => applyStop(extractStopLatched(snap), req ? {...req, gen: extractStopGen(snap)} : {kind: 'snapshot', ev: stopEventEpoch, gen: extractStopGen(snap)})
  const fetchStop = () => {
    const req = {seq: ++snapshotSeq, ev: stopEventEpoch}
    return client.snapshot?.().then(s => syncStop(s, req)).catch(() => {})
  }
  let close = () => {}, retryHive = 0, started = false, disposed = false
  const startLive = () => {
    if (started || disposed) return
    started = true
    list(); fetchStop(); retryHive = setInterval(() => { if (!live) list() }, 5000)
    close = client.connectEvents(e => {
      if (e?.type === 'profile_changed') {
        epoch++; clearPrivate(); api.stream.length = 0; onLive(live)
      }
      api.stream.push(JSON.stringify(e).slice(0, 600)); if (api.stream.length > EVENTS) api.stream.shift()
      if (e?.type === 'snapshot') syncStop(e.snapshot, e.requestToken ?? null)
      if (['ready', 'intent_tasks_changed', 'profile_changed', 'stop'].includes(e?.type)) list()
      if (e?.type === 'ready') fetchStop()
      if (e?.type === 'task' && e.task && !privateTask(e.task)) hear(e.task)
      if (e?.type === 'stop' || (e?.type === 'voice' && e.payload?.command === 'stop') || (e?.type === 'override' && e.result?.override === 'stop')) {
        applyStop(true, {kind: 'server_stop', gen: extractStopGen(e)})
        if (e?.type === 'stop') queue.stopAll()
      }
      if (e?.type === 'override' && e.kind === 'clear_stop') applyStop(extractStopLatched(e), {kind: 'sse_clear', gen: extractStopGen(e)})
    }, {reconnectMs: 3000, getRequestToken: () => ({seq: ++snapshotSeq, ev: stopEventEpoch}), onError: () => link(false)})
  }
  const cancelReady = client.whenReady
    ? client.whenReady(startLive)
    : (client.isLive() ? (startLive(), () => {}) : () => {})
  const mustHive = j => { if (!client.isLive()) throw Error('HIVE is not connected'); return j.hiveId }
  const api = {
    list: jobs, stream: [], order, get live() { return live }, get hive() { return client.isLive() }, get speed() { return speed },
    of: god => jobs.filter(j => j.god === god).sort((a, b) => isOpen(b) - isOpen(a) || b.created - a.created),
    get: id => jobs.find(j => j.id === id) ?? null,
    async cancel(j) {
      if (j.source !== 'hive') return queue.cancel(j.forgeId)
      const token = epoch
      const {task} = await client.revokeTask(mustHive(j))
      if (token === epoch && jobs.includes(j)) hear(task)
    },
    async save(j) {
      const token = epoch, file = j.raw?.outputs?.[0]
      if (!file || !jobs.includes(j) || j.kind !== 'intent' || j.state !== 'done') return
      const {bytes, type} = await client.intentOutput(mustHive(j))
      if (token !== epoch || !jobs.includes(j)) return
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([bytes], {type}))
      a.download = file.name
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 1000)
    },
    async pause(j) { hear((await client.pauseBatch(mustHive(j))).task) },
    async resume(j) { hear((await client.resumeBatch(mustHive(j))).task) },
    /** The same order again, in the same job: whoever stands blocked in front of it goes on. */
    async retry(j) {
      if (j.source === 'hive') return api.resume(j)
      if (j.state !== 'failed' && j.state !== 'cancelled') return
      mayStart(j)
      if (!jobs.includes(j)) jobs.push(j)          // long cancelled and dropped from the list, but still open in a panel
      Object.assign(j, {state: 'queued', reason: null, progress: 0, tenth: null, laid: 0, told: false}); j.steps.forEach(s => { s.state = 'queued' })
      tell(j, 'again'); bind(j)
    },
    forget(j) { if (isOpen(j)) return; j.told = true; j.let = j.source === 'hive'; j.state = 'cancelled'; keep(); trim() },
    stopAll: () => { stopEventEpoch++; awaitingLocalStopGen = true; localStopGenFloor = Math.max(localStopGenFloor, knownStopGen + 1, 1); return queue.stopAll() },
    async stopHive() {
      if (!client.isLive()) return
      const res = await client.stopNow()
      const gen = extractStopGen(res)
      if (gen !== null) {
        if (gen >= localStopGenFloor) awaitingLocalStopGen = false
        knownStopGen = Math.max(knownStopGen, gen)
        localStopGenFloor = Math.max(localStopGenFloor, gen)
      }
    },
    async restore() { for (const o of await store.get('queue', 'orders').catch(() => null) ?? []) { try { checkOrder(o.order); if (catalogItem(o.extra?.item ?? 'chair')) order({...o, item: o.extra.item}) } catch { /* an old order of another shape */ } } },
    /** Tests only: the workshop fails as if the disk or the worker had. */
    fail(j, reason) { queue.markFailed(j.forgeId, reason) },
    dispose() { disposed = true; cancelReady?.(); clearInterval(beat); clearInterval(retryHive); close(); worker?.terminate(); URL.revokeObjectURL(url) },
  }
  return api
}
