import test from 'node:test'
import assert from 'node:assert/strict'
import {createJobs, isOpen} from '../src/world/jobs.js'

const until = async f => { for (let i = 0; i < 1000 && !f(); i++) await new Promise(r => setTimeout(r, 5)); assert.ok(f(), String(f)) }
const store = {get: async () => null, put: async () => {}}
/** The workshop's thread: answers at once, or never. */
class Bench { static hold = false
  postMessage(m) { if (m.type === 'bake' && !Bench.hold) setTimeout(() => this.onmessage({data: {type: 'done', jobId: m.jobId, result: {ms: 5, samples: 9, indices: [0, 1, 2]}}})) }
  terminate() {} }
globalThis.Worker = Bench

test('jobs: hours of orders leave no history behind, and a repeat asks first', async () => {
  let no = null, told = 0
  const jobs = await createJobs({store, workerSource: '', onLive() {}, onEvent: (j, what) => { if (what === 'done') { told++; j.told = true } }, mayStart: () => { if (no) throw Error(no) }})
  const make = () => jobs.order({order: {cmd: 'order.furniture', item: 'chair', detail: 'draft'}, item: 'chair', title: 'Chair', god: 'golem', site: {x: 1, z: 1}})
  for (let i = 0; i < 90; i++) make()
  await until(() => told === 90); assert.ok(jobs.list.length <= 61, String(jobs.list.length))
  Bench.hold = true; const j = make(); await until(() => j.state === 'running'); await jobs.cancel(j); assert.equal(j.state, 'cancelled')
  no = 'taken'; await assert.rejects(jobs.retry(j), /taken/); assert.equal(j.state, 'cancelled')
  no = null; Bench.hold = false; await jobs.retry(j); await until(() => j.state === 'done')
  Bench.hold = true; const old = make(); await jobs.cancel(old); for (let i = 0; i < 90; i++) await jobs.cancel(make())
  await until(() => jobs.list.length <= 60); assert.ok(!jobs.list.includes(old))
  Bench.hold = false; await jobs.retry(old); assert.equal(jobs.list.filter(j => j === old).length, 1, 'tried again, it is in the list again'); await until(() => old.state === 'done'); jobs.dispose()
})
test('HIVE: a wire that comes back asks again; what was let go stays gone until it moves; the old is forgotten but not lost', async () => {
  let tasks = [{id: 1, goal: 'one', run: {state: 'running', items: []}}], wire, lists = 0
  const say = e => wire.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(e)}\n\n`)), put = (id, state) => { tasks = tasks.filter(t => t.id !== id).concat({id, goal: 't' + id, run: {state, items: []}}); say({type: 'task', task: tasks.at(-1)}) }
  globalThis.location = {protocol: 'http:', hostname: '127.0.0.1'}
  globalThis.document = {querySelector: q => q.includes('hg-coordinator') ? {getAttribute: () => JSON.stringify({baseUrl: 'http://127.0.0.1:1', token: 't'})} : null}
  globalThis.fetch = async url => { if (String(url).endsWith('/api/events')) return new Response(new ReadableStream({start(c) { wire = c; say({type: 'ready'}) }})); lists++; return Response.json({tasks}) }
  const news = [], jobs = await createJobs({store, workerSource: '', onLive() {}, onEvent: (j, what) => news.push(j.id + ' ' + what)}), get = id => jobs.get('hive:' + id)
  try {
    await until(() => get(1)?.state === 'running' && lists >= 2)
    tasks = [{...tasks[0], run: {state: 'failed', items: []}}]; wire.close()                 // the Coordinator restarts; nobody tells
    await until(() => get(1).state === 'failed')
    const n = news.length; jobs.forget(get(1)); put(1, 'failed'); await until(() => get(1).lines.at(-1).includes('event')); assert.equal(get(1).state, 'cancelled'); assert.equal(news.length, n)
    put(1, 'running'); await until(() => get(1).state === 'running'); put(1, 'done'); await until(() => get(1).state === 'done'); get(1).told = true
    for (let i = 2; i < 90; i++) { put(i, 'running'); put(i, 'done'); await until(() => get(i)?.state === 'done'); get(i).told = true }
    assert.ok(jobs.list.length <= 61, String(jobs.list.length))
    assert.equal(get(1), null); put(1, 'running'); await until(() => get(1) && isOpen(get(1)))
  } finally { jobs.dispose() }
})
