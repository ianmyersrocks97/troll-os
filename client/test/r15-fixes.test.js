import test from 'node:test'
import assert from 'node:assert/strict'
import {createJobs} from '../src/world/jobs.js'

test('R14-H1 & M6: jobs.js resyncs gpu_lease_active on ready and forwards profile_changed / desk_changed', async () => {
  const prevDoc = globalThis.document
  const prevLoc = globalThis.location
  const prevFetch = globalThis.fetch
  const prevURL = globalThis.URL
  const prevWorker = globalThis.Worker
  const enc = new TextEncoder()

  let streamCtrl = null
  const push = obj => streamCtrl.enqueue(enc.encode(`data: ${JSON.stringify(obj)}\n\n`))

  globalThis.location = {protocol: 'http:', hostname: '127.0.0.1'}
  globalThis.document = {
    querySelector(sel) {
      if (sel === 'meta[name="hg-coordinator"]') {
        return {getAttribute: name => name === 'content' ? JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'tok'}) : null}
      }
      return null
    },
  }
  globalThis.fetch = async (url) => {
    const u = String(url)
    if (u.includes('/api/events')) {
      return {
        ok: true,
        status: 200,
        headers: {get: () => 'text/event-stream'},
        body: new ReadableStream({
          start(ctrl) {
            streamCtrl = ctrl
            push({type: 'ready', core_id: 'c1', gpu_lease_active: true})
          },
        }),
      }
    }
    return {
      ok: true,
      status: 200,
      headers: {get: () => 'application/json'},
      async json() {
        if (u.includes('/api/tasks')) return {tasks: []}
        return {stop_latched: false}
      },
      async text() { return u.includes('/api/tasks') ? '{"tasks":[]}' : '{"stop_latched":false}' },
    }
  }
  const origCreate = globalThis.URL?.createObjectURL
  const origRevoke = globalThis.URL?.revokeObjectURL
  if (!origCreate) globalThis.URL.createObjectURL = () => 'blob:fake'
  if (!origRevoke) globalThis.URL.revokeObjectURL = () => {}
  globalThis.Worker = class {
    postMessage() {}
    terminate() {}
  }

  const leaseEvents = []
  let profileChanges = 0
  let deskChanges = 0
  let jobs = null
  const store = {async get() { return null }, async put() {}}

  try {
    jobs = await createJobs({
      store,
      workerSource: '',
      onEvent() {},
      onLive() {},
      onGpuLease: ev => leaseEvents.push(ev),
      onProfileChanged: () => { profileChanges++ },
      onDeskChanged: () => { deskChanges++ },
    })
    await new Promise(r => setTimeout(r, 30))
    assert.ok(leaseEvents.some(e => e.phase === 'requested' && e.resync === true), JSON.stringify(leaseEvents))

    push({type: 'ready', core_id: 'c2', gpu_lease_active: false})
    push({type: 'desk_changed', event: 'step_done'})
    push({type: 'profile_changed'})
    await new Promise(r => setTimeout(r, 30))
    assert.ok(leaseEvents.some(e => e.phase === 'released' && e.resync === true), JSON.stringify(leaseEvents))
    assert.equal(deskChanges, 1)
    assert.equal(profileChanges, 1)
  } finally {
    try { streamCtrl?.close() } catch {}
    jobs?.dispose?.()
    globalThis.document = prevDoc
    globalThis.location = prevLoc
    globalThis.fetch = prevFetch
    if (!origCreate) delete globalThis.URL.createObjectURL
    if (!origRevoke) delete globalThis.URL.revokeObjectURL
    globalThis.Worker = prevWorker
  }
})
