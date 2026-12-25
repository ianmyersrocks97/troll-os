// Port of Ian's BuildQueueManager.ts: one real build at a time, and every number shown is either
// measured or an estimate that real progress keeps correcting. No artificial timers.
//
//   run(item, {onProgress(0..1), signal}) -> Promise<{artifactPath?}>   the real bake (usually the worker)
//   estimate({id, seed, detail})          -> seconds on this PC, or null when the speed is not measured yet
import { catalogItem } from './catalog.mjs'

const NIGHT_FROM = 23, NIGHT_TO = 7, KEEP_FINISHED = 40
const STATUSES = ['QUEUED', 'BUILDING', 'COMPLETED', 'FAILED', 'CANCELLED']
const DETAILS = ['draft', 'fine', 'museum']
const open = item => item.status === 'QUEUED' || item.status === 'BUILDING'
const isNight = hour => hour >= NIGHT_FROM || hour < NIGHT_TO

export function createBuildQueue({
  run, estimate, onUpdate = () => {}, onProgress = () => {}, onCompleted = () => {},
  now = Date.now, random = Math.random, hour = () => new Date(now()).getHours(), saved = null,
}) {
  let queue = [], active = null // {item, abort}

  const waiting = item => item.status === 'QUEUED' && item.overnightBatch && !item.forced && !isNight(hour())
  const nextNight = () => { const at = new Date(now()); at.setHours(NIGHT_FROM, 0, 0, 0); return at.getTime() }
  const find = id => queue.find(item => item.id === id)

  function estimateFor(item) {
    const seconds = estimate({ id: item.catalogId, seed: item.seed, detail: item.detail })
    return Number.isFinite(seconds) && seconds >= 0 ? seconds : null
  }

  // Seconds this item still needs. Early on the estimate carries it; measured pace takes over by 20 %.
  function remaining(item) {
    const planned = item.estimatedComputeSec, done = item.progress
    if (item.status !== 'BUILDING' || !(done > 0.01)) return planned == null ? null : planned * (1 - done)
    const measured = (now() - item.startedAtMs) / 1000 * (1 - done) / done
    if (planned == null) return measured
    const trust = Math.min(1, done * 5)
    return measured * trust + planned * (1 - done) * (1 - trust)
  }

  // Cumulative ETA counts only what will actually run first: the running job, then eligible ones.
  function recalculate() {
    let ahead = 0
    const running = queue.filter(item => item.status === 'BUILDING')
    for (const item of [...running, ...queue.filter(item => item.status !== 'BUILDING')]) {
      delete item.startsAt
      if (!open(item)) { item.cumulativeEtaSec = 0; continue }
      if (waiting(item)) { item.cumulativeEtaSec = null; item.startsAt = nextNight(); continue }
      const own = remaining(item)
      ahead = ahead == null || own == null ? null : ahead + own // one unknown makes the rest unknown
      item.cumulativeEtaSec = ahead == null ? null : Math.ceil(ahead)
    }
  }

  const getSnapshot = () => queue.map(item => ({ ...item, placement: { ...item.placement } }))
  function changed() {
    recalculate()
    onUpdate(getSnapshot())
  }

  function pump() {
    if (active) return
    const next = queue.find(item => item.status === 'QUEUED' && !waiting(item))
    if (!next) return
    next.status = 'BUILDING'
    next.startedAtMs = now()
    next.progress = 0
    next.estimatedComputeSec = estimateFor(next)
    const job = { item: next, abort: new AbortController() }
    active = job
    const current = () => active === job
    // A deferred start: a run that throws or reports synchronously behaves like any other.
    Promise.resolve()
      .then(() => current() ? run({ ...next }, { signal: job.abort.signal, onProgress: value => { if (current()) reportComputeProgress(next.id, value) } }) : null)
      .then(result => { if (current()) markCompleted(next.id, result?.artifactPath, result) },
        error => { if (current()) markFailed(next.id, error?.message || error) })
  }

  function settle(id, status, extra) {
    const item = find(id)
    if (!item || !open(item)) return null
    Object.assign(item, extra, { status })
    if (active?.item === item) { if (status !== 'COMPLETED') active.abort.abort(); active = null }
    return item
  }

  function reportComputeProgress(id, progress) {
    const item = find(id)
    if (!item || item.status !== 'BUILDING' || !Number.isFinite(progress)) return
    item.progress = Math.min(1, Math.max(item.progress, progress))
    recalculate()
    onProgress({ ...item })
    onUpdate(getSnapshot())
  }

  function markCompleted(id, artifactPath, result) {
    const item = settle(id, 'COMPLETED', { progress: 1, completedAtMs: now(), ...(artifactPath ? { artifactPath } : {}) })
    if (!item) return false
    recalculate()
    // A broken listener must not stall the queue behind it.
    try { onCompleted({ ...item }, result) } finally { pump(); changed() }
    return true
  }

  function markFailed(id, reason) {
    if (!settle(id, 'FAILED', { reason: String(reason || 'the build failed').slice(0, 200), completedAtMs: now() })) return false
    pump()
    changed()
    return true
  }

  function cancel(id) {
    if (!settle(id, 'CANCELLED', {})) return false
    pump()
    changed()
    return true
  }

  /** Stop: nothing that is running or would run now goes on. What is planned for tonight stays planned. */
  function stopAll() {
    const now = queue.filter(item => open(item) && !waiting(item))
    for (const item of now) settle(item.id, 'CANCELLED', {})
    if (now.length) changed()
    return now.length
  }

  function enqueue({ catalogId, placement = { x: 0, y: 0, z: 0 }, overnightBatch = false, detail = 'fine', seed, name } = {}) {
    const entry = catalogItem(catalogId)
    if (!entry) throw new Error(`unknown forge item: ${catalogId}`)
    if (!DETAILS.includes(detail)) throw new Error(`unknown detail: ${detail}`)
    if (![placement?.x, placement?.y, placement?.z].every(Number.isFinite)) throw new Error('placement needs finite x, y, z')
    const item = {
      id: `build_${now()}_${random().toString(36).slice(2, 7)}`,
      catalogId, name: name || entry.name, category: entry.category, assignedGodId: entry.god,
      status: 'QUEUED', detail, seed: Number.isInteger(seed) ? seed >>> 0 : Math.floor(random() * 2 ** 31),
      estimatedComputeSec: null, cumulativeEtaSec: null, progress: 0,
      placement: { x: placement.x, y: placement.y, z: placement.z },
      overnightBatch: Boolean(overnightBatch), createdAtMs: now(),
    }
    item.estimatedComputeSec = estimateFor(item)
    queue.push(item)
    pump()
    changed()
    return { ...item }
  }

  /** "Build now": release one waiting overnight item, or all of them. */
  function buildNow(id) {
    let released = 0
    for (const item of queue) if (item.status === 'QUEUED' && item.overnightBatch && (id == null || item.id === id)) { item.forced = true; released++ }
    if (released) { pump(); changed() }
    return released > 0
  }

  /** Call every half minute or so (and after the speed is measured): night may have begun. */
  function tick() {
    for (const item of queue) if (item.status === 'QUEUED') item.estimatedComputeSec = estimateFor(item)
    pump()
    changed()
  }

  const snapshot = () => ({
    version: 1,
    items: getSnapshot().filter((item, i) => open(item) || queue.slice(i + 1).filter(later => !open(later)).length < KEEP_FINISHED),
  })

  // Saved data comes from storage, so only well-formed entries are believed.
  function restore(data) {
    active?.abort.abort()
    active = null
    const items = Array.isArray(data?.items) ? data.items : []
    queue = items.filter(item => item && typeof item.id === 'string' && catalogItem(item.catalogId) && STATUSES.includes(item.status) &&
      DETAILS.includes(item.detail) && [item.placement?.x, item.placement?.y, item.placement?.z].every(Number.isFinite))
      .map(item => {
        const copy = { ...item, placement: { ...item.placement } }
        // Closing the page lost the work in flight, so it starts over.
        if (copy.status === 'BUILDING') { copy.status = 'QUEUED'; copy.progress = 0; delete copy.startedAtMs }
        if (!Number.isFinite(copy.progress)) copy.progress = 0
        if (copy.status === 'QUEUED') copy.estimatedComputeSec = estimateFor(copy)
        return copy
      })
    pump()
    changed()
  }

  const remove = id => {
    const item = find(id)
    if (!item || open(item)) return false
    queue.splice(queue.indexOf(item), 1)
    changed()
    return true
  }

  if (saved) restore(saved)

  return {
    enqueue, cancel, stopAll, buildNow, tick, remove, snapshot, restore, getSnapshot,
    reportComputeProgress, markCompleted, markFailed,
    getOvernightBatch: () => getSnapshot().filter(item => item.overnightBatch && open(item)),
  }
}
