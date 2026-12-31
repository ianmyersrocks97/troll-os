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

test('R15-M4 & L2: failed desksLive keeps active GPU lease and late reply after clearLiveDesks is discarded', async () => {
  const {readFileSync} = await import('node:fs')
  const src = readFileSync(new URL('../src/world/main.js', import.meta.url), 'utf8')
  const start = src.indexOf('let liveDesks = null')
  const end = src.indexOf('function applyDeskBuildEvent(')
  assert.ok(start >= 0 && end > start, 'could not locate live desk sync block in main.js')
  const snippet = src.slice(start, end)

  const makeHarness = (desksLive) => {
    const fn = new Function('deps', `
      let {gpuLeaseActive, manualHeadless, computeNote, stage, keeper, tierSurface, panels, perfGovernor, govWarmupUntil, hive, sectorLayout, propStage, diegeticChar, resolveArchetypeId, ARCHETYPE_MAP, CharacterState, RenderTier} = deps
      ${snippet}
      return {
        clearLiveDesks,
        syncLiveDesks,
        getState: () => ({liveDesks, watchedDeskId, gpuLeaseActive, running: stage.running}),
      }
    `)
    return fn({
      gpuLeaseActive: true,
      manualHeadless: false,
      computeNote: '',
      stage: {is2D: false, running: false, yield() { this.running = false }, resume: async () => { this.running = true; return true }},
      keeper: {touched() {}},
      tierSurface: {render() {}, setToolStatus() {}},
      panels: {open: null, fresh() {}, say() {}, paint() {}},
      perfGovernor: {getState: () => ({activeTier: '3d'}), resetSamples() {}},
      govWarmupUntil: 0,
      hive: {isLive: () => true, desksLive},
      sectorLayout: {getState: () => ({slots: []})},
      propStage: {setPropStatus() {}, getAnchorWorldPos: () => null},
      diegeticChar: {bindJob() {}},
      resolveArchetypeId: x => x,
      ARCHETYPE_MAP: {},
      CharacterState: {RUNNING: 'RUNNING', DONE: 'DONE', WAITING_FOR_USER: 'WAITING_FOR_USER', IDLE: 'IDLE'},
      RenderTier: {TIER_3D: '3d'},
    })
  }

  // M-4: rejected desksLive() clears liveDesks, NEVER drops active GPU lease or restarts 3D.
  const hFail = makeHarness(async () => { throw new Error('403 guest') })
  const resFail = await hFail.syncLiveDesks()
  assert.equal(resFail, null)
  assert.equal(hFail.getState().liveDesks, null)
  assert.equal(hFail.getState().gpuLeaseActive, true)
  assert.equal(hFail.getState().running, false)

  // L-2: late reply started before clearLiveDesks() is discarded.
  let resolveSlow = null
  const hRace = makeHarness(() => new Promise(r => { resolveSlow = r }))
  const pending = hRace.syncLiveDesks()
  hRace.clearLiveDesks()
  resolveSlow({ok: true, desks: {bookshelf_nook: {state: 'DONE'}}, gpu_lease_active: false})
  const resRace = await pending
  assert.equal(resRace, null)
  assert.equal(hRace.getState().liveDesks, null)
  assert.equal(hRace.getState().gpuLeaseActive, true)
})
