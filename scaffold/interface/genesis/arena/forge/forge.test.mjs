import test from 'node:test'
import assert from 'node:assert/strict'
import { bake, DETAIL, samplesNeeded, estimateSec, measureSpeed, speedFrom, PACE } from './bake.mjs'
import { build } from './shapes.mjs'
import { CATALOG } from './catalog.mjs'
import { createBuildQueue } from './queue.mjs'
import { openStore } from './store.mjs'

const baked = new Map()
const draft = async id => {
  if (!baked.has(id)) baked.set(id, await bake({ id, seed: 1, detail: 'draft' }))
  return baked.get(id)
}

test('the catalogue is the thirteen items, frozen, pele owns the worlds', () => {
  assert.equal(CATALOG.map(c => c.id).join(), 'chair,table,lamp,bench,statue,arch,cottage,tower,well,bridge,hill,pond,meadow')
  assert.ok(Object.isFrozen(CATALOG) && CATALOG.every(Object.isFrozen))
  for (const c of CATALOG) assert.equal(c.god, c.category === 'SANDBOX_WORLD' ? 'pele' : 'golem')
})

for (const { id, category, size } of CATALOG) test(`draft ${id}: capped, closed, facing out, sized`, async () => {
  const r = await draft(id), count = r.positions.length / 3
  assert.ok(r.tris <= DETAIL.draft.cap && r.tris > 500, `${r.tris} triangles`)
  assert.equal(r.indices.length, r.tris * 3)
  assert.equal(r.normals.length, count * 3)
  assert.equal(r.colors.length, count * 4)
  assert.ok(r.samples > 0 && r.ms > 0)
  assert.ok(r.positions.every(Number.isFinite))

  // closed and consistently wound: every directed edge appears once and its reverse appears once
  const edges = new Map()
  for (let t = 0; t < r.indices.length; t += 3) for (let e = 0; e < 3; e++) {
    const a = r.indices[t + e], b = r.indices[t + (e + 1) % 3]
    assert.ok(a < count && a !== b)
    edges.set(a * count + b, (edges.get(a * count + b) || 0) + 1)
  }
  let open = 0
  for (const [key, uses] of edges) if (uses !== 1 || edges.get((key % count) * count + Math.floor(key / count)) !== 1) open++
  assert.equal(open, 0, `${open} edges are not shared by exactly two triangles`)

  // signed volume is positive and vertex normals agree with the faces
  let volume = 0, agree = 0
  for (let t = 0; t < r.indices.length; t += 3) {
    const [a, b, c] = [0, 1, 2].map(e => r.indices[t + e] * 3)
    const p = r.positions, ux = p[b] - p[a], uy = p[b + 1] - p[a + 1], uz = p[b + 2] - p[a + 2]
    const vx = p[c] - p[a], vy = p[c + 1] - p[a + 1], vz = p[c + 2] - p[a + 2]
    const fx = uy * vz - uz * vy, fy = uz * vx - ux * vz, fz = ux * vy - uy * vx
    volume += p[a] * fx + p[a + 1] * fy + p[a + 2] * fz
    if (fx * r.normals[a] + fy * r.normals[a + 1] + fz * r.normals[a + 2] > 0) agree++
  }
  assert.ok(volume > 0)
  assert.ok(agree / r.tris > 0.95, `${(agree / r.tris * 100).toFixed(1)} % of faces agree with their normals`)

  if (category === 'SANDBOX_WORLD') {
    assert.equal(r.heights.length, r.n * r.n)
    for (let i = 0; i < r.n; i++) for (const at of [i, (r.n - 1) * r.n + i, i * r.n, i * r.n + r.n - 1]) assert.equal(r.heights[at], 0)
    // flat at the rim, not only zero on it
    for (let i = 0; i < r.n; i++) assert.equal(r.heights[r.n + i], 0)
    assert.ok(r.heights.some(v => Math.abs(v) > 0.15), 'the ground is not flat')
  } else {
    assert.equal(r.heights, undefined)
    let floor = Infinity
    for (let v = 1; v < r.positions.length; v += 3) floor = Math.min(floor, r.positions[v])
    assert.ok(Math.abs(floor) < 1e-4, `stands at y=${floor}`)
    r.size.forEach((v, i) => assert.ok(v <= size[i] * 1.12 && v >= size[i] * 0.6, `axis ${i}: ${v.toFixed(2)} vs catalogue ${size[i]}`))
  }
})

test('same seed gives the same bytes, another seed does not', async () => {
  for (const id of ['well', 'pond']) {
    const a = await draft(id), b = await bake({ id, seed: 1 }), c = await bake({ id, seed: 2 })
    for (const key of ['positions', 'normals', 'colors', 'indices', ...(a.heights ? ['heights'] : [])])
      assert.ok(Buffer.from(a[key].buffer).equals(Buffer.from(b[key].buffer)), `${id} ${key}`)
    assert.ok(!Buffer.from(a.positions.buffer).equals(Buffer.from(c.positions.buffer)))
  }
})

test('progress only rises, ends at 1, and samples grow with it', async () => {
  const seen = []
  await bake({ id: 'hill', seed: 3 }, { onProgress: (p, samples) => seen.push([p, samples]) })
  assert.ok(seen.length > 5)
  seen.reduce((last, [p, s]) => { assert.ok(p >= last[0] && s >= last[1] && p <= 1); return [p, s] }, [0, 0])
  assert.equal(seen.at(-1)[0], 1)
})

test('cancel stops a fine bake within 100 ms', async () => {
  for (const after of [0, 150, 900]) {
    let stop = false, asked = 0
    setTimeout(() => { stop = true; asked = performance.now() }, after)
    await assert.rejects(bake({ id: 'cottage', detail: 'fine' }, { cancelled: () => stop }), { name: 'BakeCancelled' })
    assert.ok(performance.now() - asked < 100, `took ${(performance.now() - asked).toFixed(0)} ms after ${after}`)
  }
})

test('unknown items and details are refused', async () => {
  await assert.rejects(bake({ id: 'dragon' }), /unknown forge item/)
  await assert.rejects(bake({ id: 'chair', detail: 'ultra' }), /unknown detail/)
  assert.throws(() => build('toString'), /unknown forge item/)
  assert.throws(() => samplesNeeded({ id: 'dragon' }), /unknown forge item/)
})

test('estimates: the sample table matches real work, and no speed means no number', async () => {
  for (const { id } of CATALOG) {
    for (const detail of ['draft', 'fine', 'museum']) assert.ok(samplesNeeded({ id, detail }) > 0)
    const ratio = (await draft(id)).samples * PACE[id] / samplesNeeded({ id })
    assert.ok(ratio > 0.85 && ratio < 1.15, `${id} table is off by ${ratio.toFixed(2)}`)
  }
  assert.equal(estimateSec({ id: 'chair' }, null), null)
  assert.equal(estimateSec({ id: 'chair' }, samplesNeeded({ id: 'chair' }) / 2), 2)
  assert.equal(speedFrom({ id: 'cottage' }, { samples: 500, ms: 250 }), 2000)
  assert.throws(() => samplesNeeded({ id: 'chair', detail: 'x' }), /unknown forge item or detail/)
  assert.ok(await measureSpeed() > 1e5)
})

// ---- queue ----
function rig({ startHour = 12, saved, speed = 1 } = {}) {
  let clock = new Date(2026, 11, 24, startHour).getTime()
  const jobs = [], completed = []
  const queue = createBuildQueue({
    now: () => clock, saved,
    random: (() => { let i = 0; return () => (++i * 0.137) % 1 })(),
    estimate: spec => speed ? ({ draft: 2, fine: 30, museum: 300 })[spec.detail] : null,
    onCompleted: item => completed.push(item),
    run: (item, hooks) => new Promise((resolve, reject) => jobs.push({ item, ...hooks, resolve, reject })),
  })
  const pass = seconds => { clock += seconds * 1000 }
  return { queue, jobs, completed, pass, flush: () => new Promise(resolve => setImmediate(resolve)) }
}
const statuses = queue => queue.getSnapshot().map(i => i.status).join()
const at = { x: 1, y: 0, z: 2 }

test('queue: one at a time, in order, cumulative ETA stacks and measured progress corrects it', async () => {
  const { queue, jobs, completed, pass, flush } = rig()
  queue.enqueue({ catalogId: 'chair', placement: at, detail: 'fine' })
  queue.enqueue({ catalogId: 'hill', placement: at, detail: 'draft' })
  await flush()
  assert.equal(statuses(queue), 'BUILDING,QUEUED')
  assert.equal(jobs.length, 1)
  assert.deepEqual(queue.getSnapshot().map(i => [i.assignedGodId, i.cumulativeEtaSec]), [['golem', 30], ['pele', 32]])
  pass(60)
  jobs[0].onProgress(0.5) // half done after a minute: a minute left, not the 15 s planned
  assert.deepEqual(queue.getSnapshot().map(i => i.cumulativeEtaSec), [60, 62])
  jobs[0].onProgress(0.2) // progress never goes backwards
  assert.equal(queue.getSnapshot()[0].progress, 0.5)
  jobs[0].resolve({ artifactPath: 'builds/a' })
  await flush()
  assert.equal(statuses(queue), 'COMPLETED,BUILDING')
  assert.equal(completed[0].artifactPath, 'builds/a')
  assert.equal(queue.getSnapshot()[1].cumulativeEtaSec, 2)
})

test('queue: a failure has a reason and does not block; cancel aborts and late results are ignored', async () => {
  const { queue, jobs, flush } = rig()
  const [a, b, c] = ['chair', 'table', 'lamp'].map(catalogId => queue.enqueue({ catalogId }))
  await flush()
  jobs[0].reject(new Error('worker crashed'))
  await flush()
  assert.equal(queue.getSnapshot()[0].reason, 'worker crashed')
  assert.equal(statuses(queue), 'FAILED,BUILDING,QUEUED')
  assert.equal(queue.cancel(b.id), true)
  assert.equal(jobs[1].signal.aborted, true)
  await flush()
  jobs[1].resolve({})
  await flush()
  assert.equal(statuses(queue), 'FAILED,CANCELLED,BUILDING')
  assert.equal(queue.cancel(a.id), false)
  assert.equal(queue.getSnapshot()[2].id, c.id)
})

test('queue: stopAll starts nothing else and leaves tonight alone', async () => {
  const { queue, jobs, flush } = rig()
  for (const catalogId of ['chair', 'table', 'lamp']) queue.enqueue({ catalogId })
  queue.enqueue({ catalogId: 'tower', overnightBatch: true })
  await flush()
  assert.equal(queue.stopAll(), 3)
  await flush()
  assert.equal(statuses(queue), 'CANCELLED,CANCELLED,CANCELLED,QUEUED')
  assert.equal(jobs.length, 1)
  assert.equal(jobs[0].signal.aborted, true)
})

test('queue: overnight waits with startsAt, is not counted ahead, and starts at night or on build now', async () => {
  const day = rig()
  const night = day.queue.enqueue({ catalogId: 'tower', overnightBatch: true, detail: 'museum' })
  day.queue.enqueue({ catalogId: 'chair', detail: 'draft' })
  await day.flush()
  const [waiting, running] = day.queue.getSnapshot()
  assert.equal(waiting.status, 'QUEUED')
  assert.equal(waiting.cumulativeEtaSec, null)
  assert.equal(new Date(waiting.startsAt).getHours(), 23)
  assert.equal(running.cumulativeEtaSec, 2)
  assert.equal(day.queue.getOvernightBatch().length, 1)
  day.jobs[0].resolve({})
  await day.flush()
  day.pass(11 * 3600) // 23:00
  day.queue.tick()
  assert.equal(statuses(day.queue), 'BUILDING,COMPLETED')
  assert.equal(day.queue.getSnapshot()[0].startsAt, undefined)

  const early = rig({ startHour: 3 })
  early.queue.enqueue({ catalogId: 'tower', overnightBatch: true })
  assert.equal(statuses(early.queue), 'BUILDING')

  const forced = rig()
  const item = forced.queue.enqueue({ catalogId: 'tower', overnightBatch: true })
  assert.equal(forced.queue.buildNow('nope'), false)
  assert.equal(forced.queue.buildNow(item.id), true)
  assert.equal(statuses(forced.queue), 'BUILDING')
  assert.ok(night.id)
})

test('queue: snapshot is plain JSON; restore requeues the interrupted job and drops junk', async () => {
  const first = rig()
  first.queue.enqueue({ catalogId: 'chair', seed: 7, placement: at })
  first.queue.enqueue({ catalogId: 'well' })
  await first.flush()
  first.jobs[0].onProgress(0.4)
  const saved = JSON.parse(JSON.stringify(first.queue.snapshot()))
  saved.items.push(null, { id: 'x', status: 'QUEUED', catalogId: 'dragon' }, { ...saved.items[1], id: 'y', placement: null })
  const second = rig({ saved })
  await second.flush()
  assert.equal(second.jobs.length, 1)
  assert.equal(second.jobs[0].item.seed, 7)
  assert.equal(second.jobs[0].item.progress, 0)
  assert.equal(statuses(second.queue), 'BUILDING,QUEUED')
  for (const junk of [null, 3, { items: 'no' }]) { second.queue.restore(junk); assert.equal(second.queue.getSnapshot().length, 0) }
})

test('queue: unknown speed gives no ETA; bad input is refused', () => {
  const { queue } = rig({ speed: 0 })
  queue.enqueue({ catalogId: 'chair' })
  queue.enqueue({ catalogId: 'well' })
  assert.deepEqual(queue.getSnapshot().map(i => i.cumulativeEtaSec), [null, null])
  assert.throws(() => queue.enqueue({ catalogId: 'dragon' }))
  assert.throws(() => queue.enqueue({ catalogId: 'chair', detail: 'x' }))
  assert.throws(() => queue.enqueue({ catalogId: 'chair', placement: { x: NaN, y: 0, z: 0 } }))
  assert.equal(queue.getSnapshot().length, 2)
})

test('store: falls back to memory when IndexedDB is missing or refuses', async () => {
  const refusing = { open() { throw new Error('SecurityError') } }
  for (const store of [await openStore(undefined), await openStore(refusing)]) {
    assert.equal(store.persistent, false)
    assert.ok(store.reason)
    const value = { positions: new Float32Array([1, 2, 3]), placement: at }
    await store.put('builds', 'a', value)
    assert.deepEqual(await store.get('builds', 'a'), value)
    assert.equal((await store.all('builds')).length, 1)
    await store.remove('builds', 'a')
    assert.equal(await store.get('builds', 'a'), undefined)
    await assert.rejects(store.all('nope'), /unknown store/)
  }
})

test('worker: bake, cancel, failure and speed messages', async () => {
  const sent = [], waiters = []
  globalThis.self = { postMessage: (message, transfer) => { sent.push({ ...message, transfer }); waiters.splice(0).forEach(w => w()) } }
  await import('./worker.mjs')
  const until = async match => { for (;;) { const found = sent.find(match); if (found) return found; await new Promise(resolve => waiters.push(resolve)) } }
  const post = data => self.onmessage({ data })

  post({ type: 'bake', jobId: 'a', spec: { id: 'table', seed: 1, detail: 'draft' } })
  const done = await until(m => m.type === 'done')
  assert.equal(done.jobId, 'a')
  assert.equal(done.transfer.length, 4)
  assert.ok(sent.some(m => m.type === 'progress' && m.jobId === 'a' && m.samples > 0))
  post({ type: 'bake', jobId: 'b', spec: { id: 'cottage', detail: 'museum' } })
  post({ type: 'cancel', jobId: 'b' })
  assert.equal((await until(m => m.jobId === 'b' && m.type !== 'progress')).type, 'cancelled')
  post({ type: 'bake', jobId: 'c', spec: { id: 'dragon' } })
  assert.match((await until(m => m.type === 'failed')).reason, /unknown forge item/)
  post({ type: 'measure' })
  assert.ok((await until(m => m.type === 'speed')).samplesPerSec > 0)
  post(null) // ignored
})
