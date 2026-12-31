import test from 'node:test'
import assert from 'node:assert/strict'
import {createTownie, assign, REPORT_S} from '../src/world/townie.js'
import * as r from '../src/world/room.js'

const job = (o = {}) => ({id: 'j1', state: 'running', progress: 0, site: {x: 5, z: 5}, ...o})
const walkIn = n => { let left = n; return {crates: {x: 0, z: 0}, go: () => --left <= 0 && ((left = n), true)} }
const now = {crates: {}, go: () => true}

test('townie: all six states, in order, and the work lasts exactly as long as the job', () => {
  const seen = [], b = createTownie({id: 1, onState: x => seen.push(x.state)}), j = job()
  assert.equal(b.step(1, now), 'IDLE'); assert.ok(b.take(j)); assert.equal(b.take(job({id: 'j2'})), false)
  const way = walkIn(3)
  b.step(.1, way); b.step(.1, way); assert.equal(b.state, 'FETCH'); b.step(.1, way); assert.equal(b.state, 'WORK'); assert.ok(b.carrying)
  for (let i = 0; i < 1000; i++) b.step(1, now)
  assert.equal(b.state, 'WORK', 'no timer ends the work')
  j.state = 'done'; b.step(.1, now); assert.equal(b.state, 'DEPOSIT'); b.step(.1, now); assert.equal(b.state, 'REPORT')
  b.step(REPORT_S - .1, now); assert.equal(b.state, 'REPORT'); b.step(.2, now)
  assert.equal(b.job, null); assert.deepEqual(seen, ['FETCH', 'WORK', 'DEPOSIT', 'REPORT', 'IDLE'])
})
test('townie: a job done before he arrives is still delivered', () => {
  const b = createTownie({id: 1}), j = job({state: 'done'})
  b.take(j); assert.deepEqual([1, 2, 3].map(() => b.step(.1, now)), ['WORK', 'DEPOSIT', 'REPORT'])
})
for (const when of ['FETCH', 'WORK']) test(`townie: a failure while in ${when} blocks, a retry starts again from the crates`, () => {
  const b = createTownie({id: 1}), j = job({reason: 'disk full'})
  b.take(j); if (when === 'WORK') b.step(.1, now)
  assert.equal(b.state, when)
  j.state = 'failed'; b.step(.1, now); assert.equal(b.state, 'BLOCKED'); assert.equal(b.carrying, false)
  for (let i = 0; i < 100; i++) b.step(9, now)
  assert.equal(b.state, 'BLOCKED', 'it does not free itself')
  assert.equal(b.retry(), false, 'the same dead job is no retry'); assert.equal(b.retry(job({state: 'cancelled'})), false)
  const again = job({id: 'j2'})
  assert.ok(b.retry(again)); assert.equal(b.state, 'FETCH'); assert.equal(b.job, again)
  again.state = 'done'; for (let i = 0; i < 3; i++) b.step(.1, now)
  assert.equal(b.state, 'REPORT')
})
test('townie: blocked, then the job was restarted elsewhere, let go, or cancelled', () => {
  const start = () => { const b = createTownie({id: 1}), j = job({state: 'failed'}); b.take(j); b.step(.1, now); return [b, j] }
  let [b, j] = start(); j.state = 'running'; assert.equal(b.step(.1, now), 'FETCH')
  ;[b, j] = start(); assert.ok(b.letGo()); assert.equal(b.state, 'IDLE'); assert.equal(b.job, null); assert.equal(b.letGo(), false)
  ;[b, j] = start(); j.state = 'cancelled'; assert.equal(b.step(.1, now), 'IDLE')
})
test('assign: one bot a job, never more than the slots, nothing that was already told', () => {
  const bots = [1, 2, 3].map(id => createTownie({id})), jobs = ['a', 'b', 'c'].map(id => job({id}))
  assign(bots, [job({id: 'x', state: 'cancelled'}), job({id: 'y', told: true}), ...jobs], 2)
  assert.deepEqual(bots.map(b => b.job?.id), ['a', 'b', undefined])
  assign(bots, jobs, 2); assert.equal(bots[2].job, null); assign(bots, jobs, 3); assert.equal(bots[2].job.id, 'c')
  bots[0].job.state = 'failed'; bots[0].step(.1, now); bots[2].job.state = 'cancelled'; bots[2].step(.1, now)
  assign(bots, [job({id: 'd', state: 'done'})], 2); assert.equal(bots[2].job.id, 'd', 'a blocked one holds no slot, a finished job is still told')
})

test('room: blocks survive the trip to the file and back', () => {
  const a = r.createRoom()
  a.run({cmd: 'block.set', x: 5, y: 6, z: 7, block: 'gold'}); a.run({cmd: 'thing.put', id: 't1', item: 'lamp', seed: 4, detail: 'draft', x: 9, y: 4, z: 9, yaw: 0})
  a.run({cmd: 'pin.put', id: 'p1', widget: 'dial', source: 'vram', title: 'Memory', body: '', x: 9, y: 4, z: 9, yaw: 0}); a.run({cmd: 'temple.open', god: 'golem', x: 50, z: 10})
  a.player = {x: 31, y: 4, z: 40, yaw: 0}
  const file = JSON.stringify(a.state()), b = r.createRoom(JSON.parse(file))
  assert.equal(JSON.stringify(b.state()), file); assert.equal(b.damaged, false); assert.ok(file.length < 40_000)
})
test('room: every command can be undone, and tells what it changed', () => {
  const a = r.createRoom(), before = () => JSON.stringify(a.state())
  for (const c of [{cmd: 'block.set', x: 30, y: 8, z: 30, block: 'crystal'}, {cmd: 'block.fill', x0: 1, y0: 5, z0: 1, x1: 4, y1: 1, z1: 3, block: 'brick'},
    {cmd: 'temple.open', god: 'zeus', x: 3, z: 3}, {cmd: 'trophy.add', id: 'k', name: 'Kraken', when: 5}]) {
    const was = before(), {undo, diff} = a.run(c)
    assert.notEqual(before(), was); assert.ok(diff.length)
    a.run(undo); assert.equal(before(), was, c.cmd)
  }
  a.run({cmd: 'trophy.add', id: 'k', name: 'Kraken', when: 5}); const was = before()
  a.run(a.run({cmd: 'trophy.remove', id: 'k'}).undo); assert.equal(before(), was)
  assert.equal(a.run({cmd: 'block.set', x: 30, y: 15, z: 30, block: null}).undo, null, 'nothing changed, nothing to undo')
})
test('room: commands from outside are checked', () => {
  const a = r.createRoom(), was = JSON.stringify(a.state())
  for (const bad of [null, [], 'x', {}, {cmd: 'constructor'}, {cmd: 'block.set', x: 1, y: 1, z: 1}, {cmd: 'block.set', x: 64, y: 1, z: 1, block: 'gold'}, {cmd: 'block.set', x: 1, y: 0, z: 1, block: null},
    {cmd: 'block.set', x: 1, y: 1, z: 1, block: 'toString'}, {cmd: 'block.set', x: 1, y: 1, z: 1, block: 'gold', extra: 1}, {cmd: 'block.fill', x0: 0, y0: 1, z0: 0, x1: 63, y1: 19, z1: 63, block: null},
    {cmd: 'thing.put', id: 'a b', item: 'lamp', seed: 1, detail: 'draft', x: 1, y: 1, z: 1, yaw: 0}, {cmd: 'temple.open', god: '__proto__', x: 1, z: 1}, {cmd: 'pin.remove', id: 'none'}]) assert.throws(() => a.run(bad), JSON.stringify(bad))
  assert.equal(JSON.stringify(a.state()), was)
})
test('room: a damaged file gives a fresh room and says so; one bad entry is only left out', () => {
  const good = r.createRoom().state()
  for (const bad of [{}, {version: 1}, {...good, blocks: [1, 1]}, {...good, blocks: [80000, 99, 1920, 0]}, {...good, blocks: [-5, 0]}]) assert.equal(r.createRoom(bad).damaged, true)
  const room = r.createRoom({...good, pins: [{id: 'x', widget: 'bomb'}, null], player: {x: 1e9, y: 0, z: 0, yaw: 0}})
  assert.equal(room.damaged, false); assert.equal(room.lists.pins.length, 0); assert.equal(room.player, null)
})
test('look and walk: a ray finds the block and the cell before it; nobody falls through or walks into walls', () => {
  const a = r.createRoom(), hit = r.look(a, {x: 10.5, y: 5.6, z: 10.5}, {x: 0, y: -1, z: 0})
  assert.deepEqual([hit.x, hit.y, hit.z, hit.before.y], [10, 3, 10, 4]); assert.equal(r.look(a, {x: 10.5, y: 5.6, z: 10.5}, {x: 0, y: 1, z: 0}), null)
  const p = {x: 10, y: 15, z: 10}, v = {x: 0, y: -60, z: 0}; let down = false
  for (let i = 0; i < 40; i++) down = r.walk(a, p, {...v}, .1) || down
  assert.ok(down); assert.equal(p.y, 4)
  const q = {x: 22, y: 4, z: 27}; for (let i = 0; i < 100; i++) r.walk(a, q, {x: 9, y: 0, z: 0}, .1)
  assert.ok(q.x < 23.8, 'the house wall holds')
  const e = {x: 1, y: 4, z: 1}; for (let i = 0; i < 50; i++) r.walk(a, e, {x: -9, y: 0, z: 0}, .1); assert.ok(e.x >= .3)
})

import * as plans from '../src/world/plans.js'
import {checkOrder, hiveState, readTask} from '../src/world/jobs.js'
import {createGovernor} from '../src/world/link.js'
import {GODS} from '../../scaffold/interface/genesis/arena/roster.mjs'
test('plans: every temple and wing fits, no two temples touch, each has its way in', () => {
  const taken = new Map()
  for (const g of GODS) {
    const cells = plans.templeCells(g), {x, z, facing} = plans.templeSite(g), a = r.createRoom()
    a.run({cmd: 'blocks.lay', cells})
    for (const [cx, , cz] of cells) { const k = cx + ',' + cz; assert.ok(!taken.has(k) || taken.get(k) === g, g + ' stands on ' + taken.get(k)); taken.set(k, g) }
    for (const s of [0, 1, 2]) for (const y of [4, 5]) assert.equal(a.solid(x + facing[0] * s, y, z + facing[1] * s), false, g + ': the portal is walled up')
    assert.equal(a.solid(x, 3, z), true)
  }
  for (let n = 0; plans.wingCells(n); n++) { const cells = plans.wingCells(n), a = r.createRoom(); a.run({cmd: 'blocks.lay', cells}); for (const [x, , z] of cells) assert.ok(!taken.has(x + ',' + z)) }
  assert.equal(plans.wingCells(3), null)
  const c = plans.CRATES; assert.equal(r.createRoom().solid(Math.floor(c.x), 4, Math.floor(c.z)), false)
})
test('plans: three wings, then no more', () => {
  const room = {cmd: 'order.room'}
  assert.deepEqual([[], [0], [0, 2], [0, 1, 2]].map(b => plans.planOf(room, new Set(b))?.wing), [0, 1, 1, undefined])
  assert.equal(plans.planOf({cmd: 'order.temple', god: 'iris'}, new Set()).item, 'arch')
})
test('orders from outside are checked', () => {
  assert.deepEqual(checkOrder({cmd: 'order.furniture', item: 'lamp'}), {cmd: 'order.furniture', item: 'lamp', detail: 'draft'})
  for (const bad of [null, {}, {cmd: 'order.furniture'}, {cmd: 'order.furniture', item: 'tower'}, {cmd: 'order.temple', god: 'thor'}, {cmd: 'order.room', x: 1}, {cmd: 'order.room', detail: 'huge'}]) assert.throws(() => checkOrder(bad))
})
test('HIVE records: the shapes task_store.py really writes', () => {
  const ok = [{action: 'read-file', revoked: null}], items = [{name: 'a.png', status: 'done'}, {name: 'b.png', status: 'pending'}]
  const see = t => { const {steps, state, paused, draft} = readTask(t); return [state, paused, draft, steps.map(s => s.state).join()] }
  assert.deepEqual(see({authorized: ok, inputs: {}}), ['queued', false, true, ''])
  const recorded = {kind: 'stage6', recovery: {step: 'recorded'}, run: null}
  assert.deepEqual(see(recorded), ['done', false, false, ''])
  assert.deepEqual(see({...recorded, kind: 'audio'}), ['done', false, false, ''])
  assert.deepEqual(see({...recorded, state: 'failed'}), ['failed', false, false, ''])
  assert.deepEqual(see({...recorded, kind: 'photo'}), ['queued', false, true, ''])
  assert.deepEqual(see({authorized: ok, run: {state: 'running', items}}), ['running', false, false, 'done,queued'])
  assert.deepEqual(see({authorized: ok, run: {state: 'paused', items}}), ['queued', true, false, 'done,queued'])
  assert.deepEqual(see({authorized: [{action: 'read-file', revoked: 5}]}), ['cancelled', false, true, ''])
  assert.deepEqual(see({authorized: ok, run: {state: 'revoked', items}}).slice(0, 1), ['cancelled'])
  assert.equal(readTask({run: {items: 'junk'}}).steps.length, 0)
})
test('HIVE words and the governor: an unknown word opens nothing, one spike changes nothing', () => {
  assert.deepEqual(['done', 'revoked', 'RUNNING', 'paused', 'error', '??'].map(hiveState), ['done', 'cancelled', 'running', 'queued', 'failed', 'queued'])
  const g = createGovernor()
  assert.deepEqual(['NORMAL', 'NORMAL', 'CRITICAL', 'NORMAL', 'CRITICAL', 'CRITICAL', null, null].map(g), [null, 'NORMAL', 'NORMAL', 'NORMAL', 'NORMAL', 'CRITICAL', 'CRITICAL', null])
})

test('plans: HIVE\'s desk stands on free ground, outside every wing and temple', () => {
  for (const cells of [0, 1, 2].map(plans.wingCells).concat(GODS.map(plans.templeCells))) assert.ok(!cells.some(([x, , z]) => Math.abs(x + .5 - plans.DESK.x) < 1.5 && Math.abs(z + .5 - plans.DESK.z) < 1.5))
})

import {createFallback2DStage} from '../src/world/stage2d.js'
import {buildTelemetryWsUrl, readTelemetryMeta, createLink} from '../src/world/link.js'

function _fakeThree() {
  return {
    Color: class { constructor(v) { this.value = v } },
    PerspectiveCamera: class { constructor(fov, aspect, near, far) { Object.assign(this, {fov, aspect, near, far}) } updateProjectionMatrix() { this.updated = true } },
  }
}

function _mock2dCtx() {
  const ops = []
  const ctx = new Proxy({}, {
    get(_t, prop) {
      if (prop === 'createLinearGradient') return () => ({addColorStop() {}})
      if (prop === 'measureText') return s => ({width: String(s).length * 7})
      return (...args) => ops.push([String(prop), args])
    },
    set(_t, prop, value) { ops.push(['set:' + String(prop), value]); return true },
  })
  return {ctx, ops}
}

test('world 2D fallback stage: zero overlap across all 24 gods, realm card picking, null-ctx safe', () => {
  const {ctx, ops} = _mock2dCtx()
  const canvas = {width: 0, height: 0, getContext: kind => kind === '2d' ? ctx : null, getBoundingClientRect: () => ({left: 0, top: 0})}
  const prevW = globalThis.innerWidth, prevH = globalThis.innerHeight
  globalThis.innerWidth = 800; globalThis.innerHeight = 600
  try {
    const stage = createFallback2DStage({canvas, onFrame() {}, onLost() {}, THREE: _fakeThree()})
    assert.equal(stage.is2D, true)
    assert.equal(stage.mode, '2d')
    assert.equal(stage.post.depth, null)
    assert.equal(stage.post.look.uWarp.value, 0)
    stage.light({}); stage.freeze(true); stage.settle(); stage.show({})

    stage.set2dSnapshot({
      level: 'tree',
      gods: GODS.map((id, i) => ({id, name: id, colour: '#6ff0da', working: i === 0, busy: i < 2})),
    })
    stage.draw()
    assert.ok(ops.some(([op]) => op === 'fillText'))
    const boxes = stage.getTreeHitboxes()
    assert.equal(boxes.length, GODS.length)
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const d = Math.hypot(boxes[i].x - boxes[j].x, boxes[i].y - boxes[j].y)
        assert.ok(d >= 42, `overlap between ${boxes[i].god} and ${boxes[j].god}: ${d.toFixed(1)}px`)
      }
    }
    assert.equal(stage.pick2d(boxes[0].x, boxes[0].y), boxes[0].god)
    assert.equal(stage.pick2d(5, 5), null)

    const job0 = {id: 'j1', god: 'golem', title: 'Forge lamp', state: 'running', progress: 0.5}
    stage.set2dSnapshot({level: 'realm', realmGod: 'golem', jobs: [job0]})
    stage.draw()
    assert.equal(stage.pick2d(boxes[0].x, boxes[0].y), null)
    assert.equal(stage.pick2dRealm(40, 150), job0)
    assert.equal(stage.pick2dRealm(700, 500), null)

    const room = r.createRoom()
    stage.set2dSnapshot({level: 'base', room, player: {x: 32, y: 4, z: 45}, yaw: 0})
    stage.draw()
    stage.stop()

    const bare = createFallback2DStage({canvas: {getContext: () => null}, onFrame() {}, onLost() {}, THREE: _fakeThree()})
    bare.draw()
    assert.equal(bare.is2D, true)
    assert.equal(bare.pick2d(10, 10), null)
    assert.equal(bare.pick2dRealm(10, 10), null)
    bare.stop()
  } finally {
    globalThis.innerWidth = prevW; globalThis.innerHeight = prevH
  }
})

test('telemetry WS URL builder, meta reader, and token refresh on daemon restart', async () => {
  const loc = {protocol: 'http:', hostname: '127.0.0.1', host: '127.0.0.1:8765', port: '8765'}
  assert.equal(buildTelemetryWsUrl({location: loc, coordinatorMeta: null, telemetryMeta: null}), null)
  assert.equal(buildTelemetryWsUrl({location: {protocol: 'file:', host: ''}, coordinatorMeta: null, telemetryMeta: {token: 'abc+1/2'}}), null)
  assert.equal(
    buildTelemetryWsUrl({location: loc, coordinatorMeta: null, telemetryMeta: {token: 'tok+1/='}}),
    'ws://127.0.0.1:8765/?token=tok%2B1%2F%3D',
  )
  assert.equal(
    buildTelemetryWsUrl({location: loc, coordinatorMeta: {baseUrl: 'http://127.0.0.1:8765'}, telemetryMeta: {token: 'abc', port: 9100}}),
    'ws://127.0.0.1:9100/?token=abc',
  )
  const doc = {querySelector: sel => sel === 'meta[name="hg-telemetry"]' ? {getAttribute: () => JSON.stringify({token: 's3cr3t', port: 8766})} : null}
  assert.deepEqual(readTelemetryMeta(doc), {token: 's3cr3t', port: 8766})
  const badDoc = {querySelector: () => ({getAttribute: () => '{bad json'})}
  assert.equal(readTelemetryMeta(badDoc), null)

  // Daemon-served mode: starts with NO meta, fetches /session-token, refreshes on reconnect.
  const openedUrls = []
  let tokN = 0
  class FakeWS {
    constructor(url) { openedUrls.push(url); this.readyState = 1; queueMicrotask(() => this.onopen?.()) }
    close() { this.readyState = 3; this.onclose?.() }
    send() {}
  }
  const lnk = createLink({
    onData() {}, onOpen() {}, location: loc, doc: {querySelector: () => null}, WS: FakeWS,
    fetchImpl: async () => ({ok: true, json: async () => ({token: `fresh_token_${++tokN}_abcdef`, port: 8765})}),
  })
  try {
    assert.equal(lnk.possible, true)
    await new Promise(r => setTimeout(r, 20))
    assert.equal(openedUrls[0], 'ws://127.0.0.1:8765/?token=fresh_token_1_abcdef')
    const refreshed = await lnk.refreshMeta()
    assert.equal(refreshed.token, 'fresh_token_2_abcdef')
  } finally {
    lnk.close()
  }

  // Coordinator mode: refreshes via /api/world/telemetry-session with X-HG-Token header.
  let seenHeaders = null
  const coordDoc = {querySelector: sel => sel === 'meta[name="hg-coordinator"]' ? {getAttribute: () => JSON.stringify({baseUrl: 'http://127.0.0.1:8765', token: 'ctok'})} : null}
  const lnk2 = createLink({
    onData() {}, onOpen() {}, location: loc, doc: coordDoc, WS: FakeWS,
    fetchImpl: async (_url, opts) => { seenHeaders = opts.headers; return {ok: true, json: async () => ({ok: true, session: {token: 'coord_tok_1234567890', port: 9100}})} },
  })
  try {
    await new Promise(r => setTimeout(r, 20))
    assert.equal(seenHeaders?.['X-HG-Token'], 'ctok')
    assert.equal(openedUrls.at(-1), 'ws://127.0.0.1:9100/?token=coord_tok_1234567890')
  } finally {
    lnk2.close()
  }
})

import {attachStageLifecycle} from '../src/world/stage-lifecycle.js'

function _makeFakeStageHarness() {
  const listeners = new Map()
  const canvas = {
    addEventListener(type, fn, opts) {
      if (!listeners.has(type)) listeners.set(type, [])
      listeners.get(type).push({fn, once: Boolean(opts?.once)})
    },
    emit(type, ev = {}) {
      const list = listeners.get(type) ?? []
      listeners.set(type, list.filter(item => !item.once))
      for (const item of list) item.fn(ev)
    },
  }
  let lost = false, lossCalls = 0, restoreCalls = 0, resizes = 0, rafSeq = 0, cancelled = []
  const rafs = new Map()
  const events = []
  const gl = {isContextLost: () => lost}
  const renderer = {
    shadowMap: {autoUpdate: true, needsUpdate: false},
    forceContextLoss() {
      lossCalls++
      lost = true
      canvas.emit('webglcontextlost', {preventDefault() { events.push('preventDefault') }})
    },
    forceContextRestore() {
      restoreCalls++
      setTimeout(() => {
        lost = false
        canvas.emit('webglcontextrestored', {})
      }, 5)
    },
  }
  const lc = attachStageLifecycle({
    canvas,
    gl,
    renderer,
    resize: () => resizes++,
    frame: () => {},
    onLost: (isLost, info) => events.push({isLost, voluntary: Boolean(info?.voluntary)}),
    onLightPlace: (p) => { p.relightCount = (p.relightCount ?? 0) + 1; p.envTarget = {dispose() { p.disposed = (p.disposed ?? 0) + 1 }} },
    raf: (cb) => { const id = ++rafSeq; rafs.set(id, cb); return id },
    caf: (id) => { cancelled.push(id); rafs.delete(id) },
    now: () => 100,
  })
  return {
    canvas, gl, renderer, lc, events,
    get lossCalls() { return lossCalls },
    get restoreCalls() { return restoreCalls },
    get resizes() { return resizes },
    get cancelled() { return cancelled },
    setLost(v) { lost = v },
  }
}

test('world compute dial: yield releases once, resume coalesces, rapid re-yield returns false, saved world unchanged', async () => {
  const h = _makeFakeStageHarness()
  const placeA = {scene: {environment: 'envA'}, envTarget: {dispose() { this.gone = true }}}
  const placeB = {scene: {environment: 'envB'}, envTarget: {dispose() { this.gone = true }}}
  h.lc.trackPlace(placeA); h.lc.trackPlace(placeB)

  const worldRoom = r.createRoom()
  worldRoom.run({cmd: 'block.set', x: 10, y: 5, z: 10, block: 'gold'})
  const beforeJson = JSON.stringify(worldRoom.state())

  assert.equal(h.lc.start(), true)
  assert.equal(h.lc.running, true)

  // Calling yield() repeatedly releases context at most ONCE and disposes all envTargets.
  assert.equal(h.lc.yield(), true)
  assert.equal(h.lc.yield(), false)
  assert.equal(h.lossCalls, 1)
  assert.equal(h.lc.running, false)
  assert.equal(h.lc.yielded, true)
  assert.equal(h.lc.tier, 'headless')
  assert.ok(h.cancelled.length >= 1)
  assert.equal(placeA.scene.environment, null)
  assert.equal(placeB.scene.environment, null)

  // Concurrent resume() calls coalesce into a single forceContextRestore().
  const [ok1, ok2] = await Promise.all([h.lc.resume(), h.lc.resume()])
  assert.equal(ok1, true); assert.equal(ok2, true)
  assert.equal(h.restoreCalls, 1)
  assert.equal(h.lc.running, true)
  assert.equal(h.lc.yielded, false)
  assert.equal(h.lc.tier, 'full')
  assert.equal(placeA.relightCount, 1)
  assert.equal(placeB.relightCount, 1)
  assert.equal(h.renderer.shadowMap.needsUpdate, true)
  assert.ok(h.resizes >= 1)

  // Rapid yield() while resume() is in flight re-yields cleanly and resolves false.
  h.lc.yield()
  const inflight = h.lc.resume()
  h.lc.yield()
  assert.equal(await inflight, false)
  assert.equal(h.lc.yielded, true)
  assert.equal(h.lc.running, false)
  assert.equal(h.lc.tier, 'headless')

  // Involuntary context loss followed by restore recovers automatically.
  assert.equal(await h.lc.resume(), true)
  h.setLost(true)
  h.canvas.emit('webglcontextlost', {preventDefault() {}})
  assert.equal(h.lc.running, false)
  h.setLost(false)
  h.canvas.emit('webglcontextrestored', {})
  await new Promise(done => setTimeout(done, 15))
  assert.equal(h.lc.running, true)

  // Still tier pauses shadowMap autoUpdate without losing context.
  const lossesBeforeStill = h.lossCalls
  assert.equal(await h.lc.setTier('still'), true)
  assert.equal(h.lc.tier, 'still')
  assert.equal(h.renderer.shadowMap.autoUpdate, false)
  assert.equal(h.lossCalls, lossesBeforeStill)

  assert.equal(JSON.stringify(worldRoom.state()), beforeJson, 'saved world state is byte-identical')
})

test('world compute dial Round 2 fixes: I3 still vs pressure, I4 driver-lost then yield, Minor 6 timeout, Minor 7 2D fallback', async () => {
  // I3: user's Still choice persists across pressure freeze toggles; Full 3D never overrides active CRITICAL freeze.
  const h = _makeFakeStageHarness()
  h.lc.start()
  assert.equal(await h.lc.setTier('still'), true)
  assert.equal(h.renderer.shadowMap.autoUpdate, false)
  h.lc.setPressureFreeze(true)
  h.lc.setPressureFreeze(false)
  assert.equal(h.renderer.shadowMap.autoUpdate, false, 'clearing pressure must not turn off user Still')
  assert.equal(h.lc.tier, 'still')

  h.lc.setPressureFreeze(true)
  assert.equal(await h.lc.setTier('full'), true)
  assert.equal(h.renderer.shadowMap.autoUpdate, false, 'Full 3D must not override active CRITICAL freeze')
  h.lc.setPressureFreeze(false)
  assert.equal(h.renderer.shadowMap.autoUpdate, true)

  // I4: driver takes context -> user calls yield() -> browser restores context -> lifecycle re-releases immediately.
  const h4 = _makeFakeStageHarness()
  h4.lc.start()
  h4.setLost(true)
  h4.canvas.emit('webglcontextlost', {preventDefault() {}})
  assert.equal(h4.lc.yield(), false)
  assert.equal(h4.lc.yielded, true)
  assert.equal(h4.lc.tier, 'headless')
  const lossesBeforeRestore = h4.lossCalls
  h4.setLost(false)
  h4.canvas.emit('webglcontextrestored', {})
  assert.equal(h4.lossCalls, lossesBeforeRestore + 1, 're-releases context on restore when wantOff is set')
  assert.equal(h4.lc.yielded, true)
  assert.equal(h4.lc.tier, 'headless')
  assert.equal(h4.lc.running, false)

  // Minor 6: missing webglcontextlost event times out instead of hanging resume().
  const stuckListeners = new Map()
  const stuckCanvas = {
    addEventListener(type, fn) { (stuckListeners.get(type) ?? stuckListeners.set(type, []).get(type)).push(fn) },
    emit() {},
  }
  const stuckLc = attachStageLifecycle({
    canvas: stuckCanvas,
    gl: {isContextLost: () => true},
    renderer: {shadowMap: {autoUpdate: true, needsUpdate: false}, forceContextLoss() {}, forceContextRestore() {}},
    resize() {},
    frame() {},
    onLost() {},
    onLightPlace() {},
    raf: () => 1,
    caf() {},
    now: () => 0,
    restoreTimeoutMs: 15,
  })
  assert.equal(stuckLc.yield(), false)
  assert.equal(await stuckLc.resume(), false)

  // R3-M1 & R4-m1: no-op forceContextLoss() (e.g. missing WEBGL_lose_context) returns false,
  // leaves contextLost false, cleans up the unused listener, marks stale so resume() rebuilds envs.
  let noopLost = false
  let noopRemoved = 0
  let noopDisposed = 0
  let noopRelit = 0
  const noopPlace = {envTarget: {dispose() { noopDisposed += 1 }}, scene: {environment: 'env'}}
  const noopRenderer = {shadowMap: {autoUpdate: true, needsUpdate: false}, forceContextLoss() {}, forceContextRestore() {}}
  const noopLc = attachStageLifecycle({
    canvas: {
      addEventListener() {},
      removeEventListener(type) { if (type === 'webglcontextlost') noopRemoved += 1 },
    },
    gl: {isContextLost: () => noopLost},
    renderer: noopRenderer,
    resize() {},
    frame() {},
    onLost() {},
    onLightPlace(p) { if (p === noopPlace) noopRelit += 1 },
    raf: () => 1,
    caf() {},
    now: () => 0,
  })
  noopLc.trackPlace(noopPlace)
  assert.equal(noopLc.yield(), false)
  assert.equal(noopLc.contextLost, false)
  assert.equal(noopDisposed, 1)
  assert.equal(noopRemoved, 1)
  assert.equal(await noopLc.resume(), true)
  assert.equal(noopRelit, 1)
  assert.equal(noopRenderer.shadowMap.needsUpdate, true)
  assert.equal(noopLc.running, true)

  // R14-M6: allowStart=false blocks resume() and setTier('full') without claiming active/running.
  let canStart = false
  const gatedLc = attachStageLifecycle({
    canvas: {addEventListener() {}, removeEventListener() {}},
    gl: {isContextLost: () => false},
    renderer: {shadowMap: {autoUpdate: true, needsUpdate: false}, forceContextLoss() {}, forceContextRestore() {}},
    resize() {},
    frame() {},
    onLost() {},
    onLightPlace() {},
    raf: () => 1,
    caf() {},
    now: () => 0,
  })
  gatedLc.setCanStart(() => canStart)
  assert.equal(await gatedLc.setTier('full'), false)
  assert.equal(gatedLc.running, false)
  assert.equal(await gatedLc.resume(), false)
  assert.equal(gatedLc.running, false)
  canStart = true
  assert.equal(await gatedLc.setTier('full'), true)
  assert.equal(gatedLc.running, true)

  // Minor 7: 2D fallback rejects invalid tiers and repeated yield() returns false.
  const stage2d = createFallback2DStage({canvas: {getContext: () => null}, onFrame() {}, onLost() {}, THREE: _fakeThree()})
  assert.throws(() => stage2d.setTier('turbo'), /Invalid compute tier/)
  assert.equal(stage2d.yield(), true)
  assert.equal(stage2d.yield(), false)
  stage2d.stop()
})

test('every body in the world is opened for one named god in lean quality', async () => {
  const {readFile} = await import('node:fs/promises')
  for (const f of ['gods.js', 'sandbox/player-body.js', 'sandbox/city-citizens.js']) {
    const calls = (await readFile(new URL('../src/world/' + f, import.meta.url), 'utf8')).match(/await loadGuidePack\(.*/g)
    assert.ok(calls?.length, f); for (const call of calls) assert.match(call, /\{god(: id)?, quality: 'lean'/, f)
  }
})
