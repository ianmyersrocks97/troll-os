import test from 'node:test'
import {TOOLS, checkCall, createJobWatch} from './hive.mjs'
import {createGate, wav} from './senses.mjs'
import assert from 'node:assert/strict'
import {GODS, PANTHEON_ROSTER, GENIE_KIT, GESTURES, loadoutFor, spellById, godOfSpell} from './roster.mjs'
import {createHands, poseOf, releases, LOST_MS} from './gesture.mjs'
import {createSpellFSM} from './spell-fsm.mjs'
import {createDirector} from './director.mjs'
import {bakeClip, readClip, castIssue, nextRehearsal, TITANS} from './clips.mjs'
import lock from '../spatial/pack-lock.json' with {type: 'json'}

// A drawn hand: which fingers are up, where the thumb is.
function hand({up = [1, 1, 1, 1], thumb = 'out', x = .5, y = .7, size = .12, cross = false} = {}) {
  const pts = Array.from({length: 21}, () => ({x, y, z: 0})), at = (i, dx, dy) => { pts[i] = {x: x + dx * size, y: y - dy * size, z: 0} }
  at(0, 0, 0); at(1, -.3, .25); at(2, -.5, .5); at(3, -.65, .7)
  up.forEach((on, f) => {
    const dx = (f - 1) * .24, base = 5 + f * 4
    at(base, dx, 1)
    if (on) { at(base + 1, dx, 1.45); at(base + 2, dx, 1.75); at(base + 3, dx, 2) }
    else { at(base + 1, dx, 1.3); at(base + 2, dx, 1.05); at(base + 3, dx, .75) }
  })
  if (cross) { at(8, .06, 2); at(12, -.18, 2.02) }
  if (thumb === 'pinch') { at(8, -.45, 1.75); at(4, -.5, 1.65) } else if (thumb === 'in') at(4, -.2, .8); else at(4, -.8, .95)
  return pts
}
const FIST = {up: [0, 0, 0, 0], thumb: 'in'}, POINT = {up: [1, 0, 0, 0], thumb: 'in'}

test('24 gods, each with a pack, distinct primes, real gestures and a lesson that can be practised', () => {
  assert.equal(GODS.length, 24)
  for (const id of GODS) {
    const g = PANTHEON_ROSTER[id]
    assert.equal(g.id, id)
    assert.ok(lock.packs[id + '-lean.glb'], id + ' has a body')
    assert.equal(new Set(g.abilities.map(a => a.primeGesture)).size, g.abilities.length, id + ' primes')
    for (const a of g.abilities) assert.ok(GESTURES.includes(a.primeGesture) && GESTURES.includes(a.releaseGesture) && a.chantKeywords.length, a.id)
    assert.ok(g.abilities.some(a => a.id === g.mentorLesson.practiceSpellId), id + ' lesson')
  }
  assert.equal(loadoutFor('genie'), GENIE_KIT)
  assert.equal(loadoutFor('constructor'), GENIE_KIT)
  assert.equal(spellById('nope'), null)
  assert.equal(godOfSpell('wukong.clone_strike'), 'sun_wukong')
})

test('poses are told apart', () => {
  const pose = o => poseOf(hand(o)).pose
  assert.equal(pose({}), 'PALM')
  assert.equal(pose(FIST), 'FIST')
  assert.equal(pose(POINT), 'POINT')
  assert.equal(pose({thumb: 'pinch'}), 'PINCH')
  assert.equal(pose({up: [1, 1, 0, 0]}), 'TWO_FINGERS')
  assert.equal(pose({up: [1, 1, 0, 0], cross: true}), 'CROSSED')
})

test('two hands clasp or mould; a returning hand is not a flick', () => {
  const h = createHands()
  assert.equal(h.read([hand({x: .47}), hand({x: .53})], 0).pose, 'CLASP')
  assert.equal(h.read([hand({x: .4}), hand({x: .65})], 33).pose, 'MOLD')
  const again = createHands()
  again.read([hand({...FIST, x: .1})], 0)
  assert.equal(again.read([], LOST_MS + 40).lost, true)
  const back = again.read([hand({...FIST, x: .9})], LOST_MS + 80)
  assert.equal(releases('FORWARD_FLICK', back, 'FIST_CLENCH'), false)
})

function cast(steps, loadout = GENIE_KIT) {
  const out = [], fsm = createSpellFSM(e => out.push(e)), hands = createHands()
  fsm.setLoadout(loadout)
  let ms = 0
  for (const s of steps) {
    if (s.say) { fsm.chant(s.say, ms); continue }
    for (let i = 0; i < (s.frames ?? 1); i++) { ms += 33; fsm.update(hands.read(s.none ? [] : [].concat(s.hand).map(h => hand({...h, x: (h.x ?? .5) + (s.dx ?? 0) * i})), ms)) }
  }
  return out
}
const types = out => out.filter(e => e.type !== 'CHANNEL').map(e => e.type + ' ' + e.spell)

test('cleave: pinch, drag, open; time slows while it is held', () => {
  const out = cast([{hand: {thumb: 'pinch', x: .3}, frames: 6}, {hand: {thumb: 'pinch', x: .3}, dx: .03, frames: 8}, {hand: {x: .54}, frames: 2}])
  assert.deepEqual(types(out), ['PRIME genie.cleave', 'RELEASE genie.cleave'])
  assert.equal(out[0].timeScale, .15)
  assert.equal(out.at(-1).timeScale, 1)
  assert.ok(out.at(-1).aim.x - out.at(-1).start.x > .1)
})
test('purple: fist and flick; the chant doubles it, before or after the prime', () => {
  for (const early of [true, false]) {
    const say = {say: 'purple'}, hold = {hand: FIST, frames: 7}
    const out = cast([...(early ? [say, hold] : [hold, say]), {hand: FIST, dx: .07, frames: 5}])
    assert.deepEqual(types(out), ['PRIME genie.purple', 'RELEASE genie.purple'])
    assert.equal(out.at(-1).power, 2)
  }
})
test('a dropped frame keeps the spell, a lost hand cancels it and nothing fires', () => {
  const kept = cast([{hand: FIST, frames: 7}, {none: true, frames: 2}, {hand: FIST, frames: 3}])
  assert.deepEqual(types(kept), ['PRIME genie.purple'])
  const lost = cast([{hand: {thumb: 'pinch'}, frames: 7}, {none: true, frames: 9}])
  assert.deepEqual(types(lost), ['PRIME genie.cleave', 'CANCEL genie.cleave'])
})
test('domain opens on the word release; a held spell ends by itself; changing god cancels', () => {
  assert.deepEqual(types(cast([{hand: {up: [1, 1, 0, 0], cross: true}, frames: 8}, {say: 'release'}])), ['PRIME genie.domain', 'RELEASE genie.domain'])
  assert.equal(types(cast([{hand: POINT, frames: 380}]))[1], 'CANCEL genie.blue')
  const out = [], fsm = createSpellFSM(e => out.push(e.type))
  fsm.setLoadout(GENIE_KIT); fsm.press('genie.blue', 0, {x: 0, y: 0, z: 0}); fsm.setLoadout(loadoutFor('zeus'), 10)
  assert.deepEqual(out, ['PRIME', 'CANCEL'])
  assert.equal(fsm.press('genie.blue', 20, {x: 0, y: 0, z: 0}), false)
})
test('every god spell can be cast with drawn hands', () => {
  const PRIME = {PALM_OPEN: {}, FIST_CLENCH: FIST, PINCH_DRAG: {thumb: 'pinch'}, INDEX_MIDDLE_CROSS: {up: [1, 1, 0, 0], cross: true}, TWO_FINGER_POINT: {up: [1, 1, 0, 0]},
    TWO_HAND_CLASP: [{x: .47}, {x: .53}], MOLD_TWO_HANDS: [{x: .4}, {x: .65}]}
  const END = {FORWARD_FLICK: s => ({hand: s, dx: .08, frames: 6}), PALM_PUSH_OUT: () => ({hand: {}, dx: .08, frames: 7}), CLAP_IMPACT: () => ({hand: PRIME.TWO_HAND_CLASP, frames: 3})}
  for (const id of GODS) for (const a of PANTHEON_ROSTER[id].abilities) {
    const p = PRIME[a.primeGesture], end = END[a.releaseGesture]?.(p) ?? {hand: PRIME[a.releaseGesture], frames: 4}
    assert.deepEqual(types(cast([{hand: p, frames: 7}, end], [a])).slice(0, 2), ['PRIME ' + a.id, 'RELEASE ' + a.id], a.id)
  }
})

function direct() {
  const log = [], timers = []
  const d = createDirector({onMode: (m, x) => log.push(m + (x.phase ? ':' + x.phase : '')), onStill: s => log.push('still ' + s.url), onSuspend: s => log.push('suspend ' + s),
    onDefeat: async () => log.push('defeat'), onPresent: async j => log.push('present ' + j.artifact), onLesson: g => log.push('lesson ' + g.id), onLaunch: async () => {}, onEntry: async () => {},
    onTouchdown: t => log.push('touchdown ' + t.seed), setTimer: f => timers.push(f), clearTimer: id => { if (id) timers[id - 1] = () => {} }})
  return {d, log, timers}
}
test('a heavy job gives up the 3D, loops its stills, then wins and presents', async () => {
  const {d, log, timers} = direct()
  d.battle({id: 'a', god: 'loki', heavy: true, artifact: 'clip', stills: [{url: 1, ms: 9}, {url: 2, ms: 9}]})
  timers.at(-1)(); timers.at(-1)()
  assert.deepEqual(log, ['suspend true', 'FREEZE_FRAME_COMBAT', 'still 1', 'still 2', 'still 1'])
  await d.finish()
  assert.deepEqual(log.slice(5), ['suspend false', 'VICTORY_AND_PRESENTATION', 'defeat', 'present clip', 'SANDBOX_LIVE_3D'])
})
test('an old scene cannot end a new one; a failed job presents nothing', async () => {
  const {d, log, timers} = direct()
  d.offDuty(['zeus', 'hera'])
  const old = timers[0]
  d.battle({id: 'b', god: 'zeus'})
  old()
  assert.equal(d.mode, 'LIVE_COMBAT')
  const winning = d.finish()
  d.teach('golem')
  assert.equal(await winning, false)
  assert.equal(d.mode, 'MENTOR_TEACH_ARRIVAL')
  assert.ok(!log.some(l => String(l).startsWith('present')))
  d.battle({id: 'c', god: 'zeus'}); d.abandon('failed')
  assert.equal(d.mode, 'SANDBOX_LIVE_3D')
  assert.throws(() => d.gearUp('nobody'))
})

test('a scene that begins during the present is not ended by it', async () => {
  let hand, d
  d = createDirector({onMode() {}, onStill() {}, onSuspend() {}, onDefeat: async () => {}, onPresent: () => new Promise(done => { hand = done }), onLesson() {}})
  d.battle({id: 'a', god: 'zeus'})
  const won = d.finish()
  await new Promise(setImmediate)
  d.teach('golem'); hand()
  assert.equal(await won, false)
  assert.equal(d.mode, 'MENTOR_TEACH_ARRIVAL')
})

test('clips: same seed same fight, ordered, small, and a changed file is refused', () => {
  for (const god of GODS) for (const foe of ['titan', 'hypermodern']) {
    const a = bakeClip({god, foe, seed: 7}), text = JSON.stringify(a)
    assert.equal(text, JSON.stringify(bakeClip({god, foe, seed: 7})))
    assert.ok(text.length < 20_000 && a.beats.every((b, i) => !i || b.t >= a.beats[i - 1].t), god)
    assert.deepEqual(readClip(text), a)
    assert.throws(() => readClip(text.replace('"do":"cast"', '"do":"rm"').replace('"do":"throw"', '"do":"x"')))
  }
  assert.throws(() => bakeClip({god: 'zeus', titan: 'toString'}))
})
test('issues find their god; rehearsals visit everyone', () => {
  assert.deepEqual(castIssue({text: 'Render the holiday video'}), {god: 'loki', foe: 'titan', titan: 'leviathan', severity: 'warning', heavy: true})
  assert.equal(castIssue({kind: 'build.failed', failed: true}).severity, 'critical')
  assert.equal(castIssue({text: 'race condition in worker'}).foe, 'hypermodern')
  assert.equal(castIssue({text: 'something else'}).god, 'zeus')
  const have = []
  for (let i = 0; i < 23; i++) have.push(nextRehearsal(have, i))
  assert.equal(new Set(have.map(c => c.god)).size, 23)
  assert.ok(have.every(c => c.titan === null || TITANS[c.titan]))
})

import {createPieces, FIXED, RESTING} from './pieces.mjs'
import {cityBlocks, meadowBlocks, groundOf} from './layout.mjs'
test('blocks: a tower falls when its foot goes, comes to rest, and reset puts every block back exactly', () => {
  const p = createPieces(200, () => 0), blocks = []
  for (let y = 0; y < 8; y++) blocks.push({x: 0, y: y + .5, z: 0, w: 1, h: 1, d: 1, base: y === 0, key: [0, y, 0]})
  p.add(blocks)
  const first = p.pos.slice(0, 24), mark = p.mark()
  assert.equal(p.blast(0, .5, 0, .9, 6), 1)
  assert.equal(p.standing(), 0)                                 // everything above lost its support
  for (let i = 0; i < 1200 && p.moving.size; i++) p.step(1 / 60)
  assert.equal(p.moving.size, 0)
  assert.ok(p.state.subarray(0, 8).every(s => s === RESTING))
  assert.ok(Math.max(...[...Array(8)].map((_, i) => p.pos[i * 3 + 1])) < 1.5)
  p.add([{x: 5, y: .5, z: 0, w: 1, h: 1, d: 1, base: true, key: [0, 0, 0]}])
  p.rewind(mark); p.reset()
  assert.deepEqual(p.pos.slice(0, 24), first)
  assert.equal(p.count, 8); assert.equal(p.standing(), 8)
  p.blast(0, .5, 0, 3, 6); p.step(.1); p.mend(0, 0, 5)
  for (let i = 0; i < 600; i++) p.step(1 / 60)
  assert.ok(p.state.subarray(0, 8).every(s => s === FIXED))
})
test('world: the same seed lays the same blocks, it fits, and nothing hangs in the air', () => {
  for (const seed of [1, 7, 4242]) {
    const g = groundOf(seed), all = [...cityBlocks(seed), ...meadowBlocks(seed, g).blocks]
    assert.deepEqual(all, [...cityBlocks(seed), ...meadowBlocks(seed, groundOf(seed)).blocks])
    const p = createPieces(9000, g)
    for (const b of all) assert.ok(p.add(b), 'fits')
    assert.ok(p.count > 3000 && p.count < 8200, String(p.count))
    p.blast(500, 0, 500, 1, 1)
    p.wake(0, 0, 400)
    assert.equal(p.standing(), p.count, 'nothing falls by itself')
  }
})

test('tools: only the six, only what they take, nothing inherited', () => {
  assert.equal(Object.keys(TOOLS).length, 6)
  assert.deepEqual(checkCall('pantheon.cast_spell', {spell: 'genie.purple', at: [1, 2, 3]}).args.at, [1, 2, 3])
  for (const [t, a] of [['toString', {}], ['pantheon.shell', {}], ['pantheon.cast_spell', {spell: 'rm'}], ['pantheon.cast_spell', {spell: 'genie.blue', at: [1, NaN, 2]}], ['pantheon.reset_arena', {x: 1}], ['pantheon.queue_world_build', {item: 'house', count: 99}],
    ['pantheon.play_victory_present', {label: 'x'.repeat(81)}], ['pantheon.play_victory_present', {label: 'a\nb'}], ['pantheon.set_scene_state', {}], ['pantheon.genie_morph', []]]) assert.throws(() => checkCall(t, a), undefined, t + JSON.stringify(a))
})
test('jobs: only news is told, and an ended job is history', () => {
  const w = createJobWatch(), t = (state, id = 1) => w({id, run: {state}, goal: 'Render'})?.what ?? null
  assert.deepEqual([t('done', 9), t('queued'), t('running'), t('running'), t('done'), t('done')], [null, null, 'start', 'progress', 'done', null])
  t('running', 2); assert.equal(t('failed', 2), 'lost'); assert.equal(w({}), null)
})
test('voice: a phrase is cut out of silence and packed as a wave file', () => {
  const out = [], gate = createGate({onPhrase: s => out.push(s)}), quiet = new Float32Array(1600), loud = new Float32Array(1600).fill(.2)
  for (const b of [quiet, quiet, loud, loud, loud, quiet, quiet, quiet, quiet, quiet, quiet]) gate(b)
  assert.equal(out.length, 1)
  const file = wav(out[0]); assert.equal(String.fromCharCode(...file.slice(0, 4)), 'RIFF'); assert.equal(file.length, 44 + out[0].length * 2)
})
