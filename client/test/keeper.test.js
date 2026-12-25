import test from 'node:test'
import assert from 'node:assert/strict'
import {createRoom} from '../src/world/room.js'
import {createKeeper} from '../src/world/keeper.js'

const until = async f => { for (let i = 0; i < 300 && !f(); i++) await new Promise(r => setTimeout(r, 5)); assert.ok(f(), String(f)) }
const copy = v => v === undefined ? null : JSON.parse(JSON.stringify(v))
/** The service as it is: one file, a revision, a conflict. */
const service = () => { const s = {file: null, up: true, saves: 0, slow: 0,
  async load() { return s.up ? {ok: true, state: copy(s.file), broken: s.broken ?? null} : {ok: false, error: 'offline'} },
  async save(state) { state = copy(state); s.saves++; await new Promise(r => setTimeout(r, s.slow)); if (!s.up) return {ok: false, error: 'offline'}; if (s.file && s.file.rev !== state.rev) return {ok: false, error: 'conflict'}; s.file = {...state, rev: state.rev + 1}; return {ok: true, rev: s.file.rev} },
  get open() { return s.up }}; return s }
const browser = () => { let v; return {get: () => copy(v), set: x => { v = copy(x); return true }} }
/** One window. */
const page = async (link, local) => {
  const w = {asked: 0, question: null, at: {x: 30, y: 4, z: 40, yaw: 0}}
  w.room = createRoom(null, () => w.keeper.touched())
  w.keeper = createKeeper({room: w.room, file: () => { w.room.player = w.at; return w.room.state() }, link, local, wait: 10, again: 15,
    adopt: s => w.room.load(s), ask: q => { w.asked++; w.question = q; return () => { w.question = null } }})
  w.opened = await w.keeper.open(); if (w.opened.state) w.room.load(w.opened.state); w.keeper.begin()
  w.set = (x, block) => w.room.run({cmd: 'block.set', x, y: 9, z: 9, block})
  return w
}
const has = (state, x) => createRoom(state).solid(x, 9, 9)

test('keeper: a change during a save is neither lost nor its own conflict', async () => {
  const link = service(), local = browser(), w = await page(link, local); link.slow = 30
  w.set(1, 'gold'); w.keeper.save(); w.set(2, 'gold'); w.keeper.save(); w.keeper.save()
  await until(() => !w.keeper.dirty && link.file?.rev === 2)
  assert.ok(has(link.file, 1) && has(link.file, 2)); assert.equal(w.asked, 0); assert.equal(link.saves, 2)
  assert.deepEqual([local.get().dirty, local.get().state.rev], [false, 2])
})
test('keeper: two windows, one question, and either answer is carried out', async () => {
  for (const answer of ['theirs', 'mine']) {
    const link = service(), local = browser(), a = await page(link, local); a.set(1, 'gold'); await until(() => link.file?.rev === 1)
    const b = await page(link, local); a.set(2, 'gold'); await until(() => link.file.rev === 2)
    b.set(3, 'gold'); await until(() => b.question); b.set(4, 'gold'); await b.keeper.save(); await b.keeper.reconcile(); assert.equal(b.asked, 1)
    b.keeper.leave(); assert.ok(has(local.get().state, 2), 'the newer copy in the browser stays')
    link.up = false; assert.equal(await b.question[answer](), false); assert.ok(b.question, 'no answer from the service: he can ask again'); link.up = true
    await b.question[answer](); await until(() => !b.keeper.dirty)
    assert.deepEqual([1, 2, 3, 4].map(x => has(link.file, x)), answer === 'theirs' ? [true, true, false, false] : [true, false, true, true])
    assert.equal(b.question, null); b.set(5, 'gold'); await until(() => has(link.file, 5))
  }
})
test('keeper: an untouched old window that closes writes over nothing', async () => {
  const link = service(), local = browser(), a = await page(link, local); a.set(1, 'gold'); await until(() => !a.keeper.dirty)
  const b = await page(link, local); b.set(2, 'gold'); await until(() => !b.keeper.dirty); link.up = false
  a.keeper.leave(); assert.ok(has(local.get().state, 2))
  b.set(3, 'gold'); b.keeper.leave(); const c = await page(link, local); c.keeper.leave(); assert.ok(has(local.get().state, 3) && local.get().dirty)
  b.at = {x: 9, y: 4, z: 9, yaw: 1}; link.up = true; await b.keeper.reconcile(); b.keeper.leave()
  assert.equal((await page(link, local)).opened.state.player.x, 9, 'where he stood is kept without a save')
})
test('keeper: work done without the service is saved later, or asked about when the file went on', async () => {
  const link = service(), local = browser(), a = await page(link, local); a.set(1, 'gold'); const back = a.keeper.reconcile(); a.keeper.save(); a.keeper.reconcile(); await back; await until(() => !a.keeper.dirty)
  await new Promise(r => setTimeout(r, 40)); assert.equal(link.saves, 1, 'one change, one save, also when the service has just come back')
  link.up = false; a.set(2, 'gold'); a.keeper.leave(); link.up = true
  const b = await page(link, local); await until(() => has(link.file, 2)); assert.equal(b.asked, 0)
  link.up = false; b.set(3, 'gold'); b.keeper.leave(); link.up = true; link.file.rev = 9
  const c = await page(link, local); assert.equal(c.asked, 1); assert.equal(c.opened.sure, false); assert.ok(c.room.solid(3, 9, 9)); await c.question.mine(); await until(() => link.file.rev === 10 && has(link.file, 3))
  // Saved, but the page closed before it heard so: nothing to ask.
  local.set({dirty: true, state: {...link.file, rev: 9}}); assert.equal((await page(link, local)).asked, 0)
})
test('keeper: a damaged file is named, the copy in the browser steps in and is written; a room from a file too', async () => {
  const link = service(), local = browser(), a = await page(link, local); a.set(1, 'gold'); await until(() => !a.keeper.dirty)
  link.file = null; link.broken = 'x.broken.json'
  const b = await page(link, local); assert.equal(b.opened.broken, 'x.broken.json'); assert.ok(!b.opened.sure); await until(() => link.file && has(link.file, 1))
  b.keeper.replace(createRoom().state()); await until(() => !has(link.file, 1)); assert.equal(b.asked, 0)
})
