import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {createFirstPersonViewmodel} from '../src/world/sandbox/fp-viewmodel.js'
import {createHoldables, fall, KINDS} from '../src/world/sandbox/holdables.js'
import {gapTo} from '../src/world/sandbox/player-hands.js'
import {createGrip, freeHands, gripOf, LOST_S, rollOf, throwSpeed} from '../src/input/handGrip.js'
import {createHandSignTracker} from '../src/input/handSigns.js'
import {readBody} from '../src/input/combatTracker.js'
import {drawnHand, detector} from './drawn-hand.mjs'

// The hands here are drawn, not filmed (drawn-hand.mjs); they go in where the detector's answers go in.
const city = (process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3') + '/node_modules/three/', load = f => import(pathToFileURL(city + f).href)
const THREE = await load('build/three.module.js'), {GLTFLoader} = await load('examples/jsm/loaders/GLTFLoader.js')
const pack = async () => { const b = readFileSync(new URL('../../scaffold/interface/genesis/arena/bodies/player-hands.glb', import.meta.url)); return new GLTFLoader().parseAsync(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), '') }
const seen = hands => { const b = readBody(detector(Object.fromEntries(Object.entries(hands).map(([side, o]) => [side, drawnHand({...o, side})])))); return b.handLandmarks }
const one = (o, side = 'right') => seen({[side]: o})[side]
const OPEN = {curl: .1}, SHUT = {curl: .85}

test('fingers close to the size of the thing: tips on its skin, a small thing by a nearly shut hand', async () => {
  const vm = createFirstPersonViewmodel({THREE}); vm.wear(await pack())
  for (const side of ['left', 'right']) {
    const {fingers} = vm.slots[side], bend = f => f.q.slice(3).reduce((sum, q, i) => sum + q.angleTo(fingers.joints[i + 3].bind), 0)
    for (const {name, shape} of Object.values(KINDS)) assert.ok(fingers.fit(shape).touch.slice(0, 2).every(Boolean), `${side}: thumb and index feel the ${name}`)
    const orb = r => ({kind: 'orb', grip: 'orb', radii: [r, r, r]}), [small, big] = [.032, .05].map(r => fingers.fit(orb(r)))
    assert.ok(bend(small) > bend(big) + .5, side); assert.ok(Math.abs(big.pos.z) > Math.abs(small.pos.z))
  }
  vm.dispose()
})

test('the skin of a thing: nothing at its edge, below nothing inside', () => {
  assert.ok(Math.abs(gapTo(KINDS.ball.shape, 0, .041, 0)) < 1e-9); assert.ok(gapTo(KINDS.ball.shape, .02, 0, 0) < 0); assert.ok(Math.abs(gapTo(KINDS.jar.shape, .05, 0, 0) - .012) < 1e-9)
  assert.ok(gapTo(KINDS.ring.shape, 0, 0, 0) > .02, 'a ring is empty in the middle')
})

test('a flick throws with the hand\'s own speed, a still hand drops, an old swing is forgotten', () => {
  const trail = (v, n = 20) => Array.from({length: n}, (_, i) => ({x: v[0] * i / 60, y: v[1] * i / 60, z: v[2] * i / 60, t: i / 60})), end = 19 / 60
  assert.deepEqual(throwSpeed(trail([.05, .1, 0]), end), {x: 0, y: 0, z: 0})
  const f = throwSpeed(trail([0, 1, -3]), end), speed = Math.hypot(f.x, f.y, f.z)
  assert.ok(speed > 3.1 && speed < 8, String(speed)); assert.ok(Math.abs(f.y / f.z + 1 / 3) < 1e-6, 'the same way the hand went')
  assert.ok(Math.hypot(...Object.values(throwSpeed(trail([0, 0, -40]), end))) <= 13.01)
  assert.deepEqual(throwSpeed(trail([0, 0, -3]), end + 1), {x: 0, y: 0, z: 0}); assert.deepEqual(throwSpeed([], 0), {x: 0, y: 0, z: 0})
})

test('closing grabs, thumb to index pinches, and a half-shut hand changes nothing', () => {
  for (const side of ['left', 'right']) {
    const state = (o, was) => gripOf(one(o, side), was).state
    assert.equal(state(OPEN), 'open'); assert.equal(state(SHUT), 'grab'); assert.equal(state({curl: .1, pinch: 1}), 'pinch'); assert.equal(state({curl: 1}), 'grab', 'the thumb of a fist lies on the index: no pinch')
    for (const was of ['open', 'grab', 'pinch']) assert.equal(state({curl: .45}, was), was)
    assert.equal(state(OPEN, 'grab'), 'open'); assert.equal(state({pinch: .5}, 'pinch'), 'pinch'); assert.equal(state(OPEN, 'pinch'), 'open')
  }
  const g = createGrip(), news = []
  for (let i = 0; i < 80; i++) { const n = g.see(one({curl: .42 + .06 * Math.sin(i * 1.7), shake: .03}), .1); if (n) news.push(n) }
  assert.deepEqual(news, [], 'shaking about the middle')
})

test('a lost hand holds on for half a second', () => {
  const g = createGrip(), shut = () => one({...SHUT, shake: .01})
  assert.equal(g.see(shut(), .1), 'grab')
  for (let t = 0; t < LOST_S - .06; t += .05) assert.equal(g.see(null, .05), null)
  assert.equal(g.state, 'grab'); assert.equal(g.see(shut(), .05), null)
  const news = []; for (let t = 0; t < 1; t += .05) news.push(g.see(null, .05)); assert.deepEqual(news.filter(Boolean), ['lost']); assert.equal(g.state, 'open')
})

test('the wrist\'s turn is read as an angle, the same way for both hands', () => {
  for (const side of ['left', 'right']) for (const roll of [-1.2, -.4, .5, 1.3]) assert.ok(Math.abs(rollOf(one({...SHUT, roll}, side), rollOf(one(SHUT, side))).angle - roll) < .05, side + roll)
  let turn = null; for (let a = 0; a <= 4; a += .4) turn = rollOf(one({...SHUT, roll: a}), turn); assert.ok(Math.abs(turn.angle - 4) < .05, 'past half a turn it goes on counting')
})

test('things bounce, roll, lie still and never sink, however fast they come', () => {
  for (const kind of Object.values(KINDS).filter(k => !k.fixed)) {
    const b = {kind, p: {x: 0, y: 3, z: 0}, v: {x: 2, y: -60, z: 1}}, floor = x => x > 1 ? .5 : 0, wall = () => null
    let low = 9, t = 0; for (; t < 30 && !b.still; t += 1 / 30) { fall(b, 1 / 30, floor, wall); low = Math.min(low, b.p.y - floor(b.p.x)) }
    assert.ok(low >= kind.rest - 1e-9, kind.name); assert.ok(b.still, kind.name)
  }
  const b = {kind: KINDS.ball, p: {x: 0, y: 1, z: 0}, v: {x: 9, y: 0, z: 0}}; for (let i = 0; i < 60; i++) fall(b, 1 / 60, () => 0, (a, to) => to.x > .5 ? 'x' : null); assert.ok(b.p.x <= .5)
})

/** The page in small: camera, arms, things and sign reader, joined as main.js joins them. */
async function world() {
  const camera = new THREE.PerspectiveCamera(72, 16 / 9, .1, 100), scene = new THREE.Scene(), vm = createFirstPersonViewmodel({THREE}), said = []
  vm.wear(await pack()); camera.position.set(33.3, 1.7, 44.1); camera.rotation.set(-.62, 0, 0); camera.updateMatrixWorld()
  const hold = createHoldables({THREE, scene, room: {top: () => 0, solid: () => false}, ground: () => 0, camera, viewmodel: vm}), signs = createHandSignTracker({onSignConfirmed: e => said.push(e.signId)})
  const ball = hold.things[1]
  let look = null, t = 0
  /** Where the camera has to see the hand for it to be on this thing. */
  const over = o => { const q = camera.worldToLocal(o.p.clone()), k = .52 / -(q.z * 1.384); return {x: .5 + q.x * 1.1 * k / 1.05, y: .5 - (q.y * 1.1 * k - .02) / .9 * 4 / 3} }
  const run = (secs, hands, may = true) => { for (let end = t + secs; t < end; t += 1 / 60) {
    const h = typeof hands === 'function' ? hands(1 - (end - t) / secs) : hands
    if (Math.round(t * 60) % 6 === 0) look = Object.keys(h).length ? seen(Object.fromEntries(Object.entries(h).map(([s, o]) => [s, {shake: .01, ...o}]))) : null
    hold.control(1 / 60, {seen: look, middle: .375, may})
    for (const s of ['left', 'right']) if (hold.holds(s)) signs.lockSign(s, 'idle_open', {emitEvent: false})
    signs.update(freeHands(look, hold.busy), 1 / 60, {stanceMode: 'COMBAT'}); vm.update(1 / 60); hold.update(1 / 60, camera.position)
  } }
  return {hold, vm, said, run, over, ball, right: hold.hands.right, left: hold.hands.left, camera}
}
const HIGH = {x: .66, y: .5}

test('beside a thing a closing hand takes it, and no sign, spell or punch comes of it', async () => {
  const w = await world(), on = w.over(w.ball); let hits = 0
  w.run(.5, {right: {...on, ...OPEN}}); assert.equal(w.right.target?.t, w.ball); w.run(.6, {right: {...on, ...SHUT}}); assert.equal(w.right.took?.t, w.ball)
  w.run(1, {right: {...HIGH, ...SHUT}}); assert.ok(w.right.took.up && w.ball.p.y > 1.2, 'lifted'); assert.deepEqual(w.said, [])
  w.vm.triggerPunch(1, 1, () => hits++); assert.ok(w.vm.slots.right.punchT < 0, 'the full hand strikes nobody'); assert.ok(w.vm.slots.left.punchT >= 0)
  // The other hand is free for signs meanwhile.
  w.run(.8, {right: {...HIGH, ...SHUT}, left: {x: .2, y: .5, ...SHUT}}); assert.ok(w.said.includes('fist_guard')); assert.equal(w.right.took?.t, w.ball)
})

test('away from things, and in the air, a closing hand is the fist it always was', async () => {
  const w = await world(); w.camera.rotation.set(0, Math.PI, 0); w.camera.updateMatrixWorld()
  w.run(.4, {right: {...HIGH, ...OPEN}}); w.run(.5, {right: {...HIGH, ...SHUT}}); assert.equal(w.right.took, null); assert.ok(w.said.includes('fist_guard'))
  const f = await world(), on = f.over(f.ball); f.run(.4, {right: {...on, ...OPEN}}, false); f.run(.5, {right: {...on, ...SHUT}}, false); assert.equal(f.right.took, null); assert.ok(f.said.includes('fist_guard'))
})

test('opening drops it from a still hand and throws it from a flick; it can be caught again', async () => {
  const w = await world(), on = w.over(w.ball), get = () => { w.hold.dropAll(); w.hold.home(w.ball); w.run(1, {right: {...on, ...OPEN}}); w.run(.5, {right: {...on, ...SHUT}}); w.run(1, {right: {x: .56, y: .7, ...SHUT}}); assert.ok(w.right.took?.up) }
  get(); w.run(.3, {right: {x: .56, y: .7, ...OPEN}}); assert.equal(w.ball.state, 'loose'); assert.ok(Math.hypot(w.ball.v.x, w.ball.v.z) < .01, 'straight down')
  get(); w.camera.rotation.set(-.1, 0, 0); w.camera.updateMatrixWorld(); w.run(.4, {right: {x: .56, y: .7, ...SHUT}})
  w.run(.25, k => ({right: {x: .55, y: .7 - .5 * k, ...SHUT}})); w.run(.12, {right: {x: .55, y: .2, ...OPEN}}); assert.equal(w.ball.state, 'loose'); assert.ok(w.ball.v.y > 1, 'up: ' + w.ball.v.y)
  w.run(.4, k => ({right: {x: .55, y: .2 + .25 * k, ...OPEN}})); w.run(.3, {right: {x: .55, y: .45, ...SHUT}}); assert.equal(w.right.took?.t, w.ball, 'caught')
})

test('the dial and the lid follow the wrist and stay where he left them; a lost hand lets go', async () => {
  const w = await world(), jar = w.hold.things[0], on = w.over(jar), full = {x: .6, y: .55, ...SHUT}
  w.run(.5, {right: {...on, ...OPEN}}); w.run(.5, {right: {...on, ...SHUT}}); w.run(1, {right: full, left: {x: .15, y: .9, ...OPEN}})
  const lid = w.over(jar); w.run(.7, {right: full, left: {...lid, ...OPEN}}); w.run(.6, {right: full, left: {...lid, ...SHUT}}); assert.equal(w.left.took?.part, 'lid')
  w.run(1.2, k => ({right: full, left: {...lid, ...SHUT, roll: Math.min(1, k * 1.3)}})); assert.ok(Math.abs(jar.angle - 1) < .12, String(jar.angle))
  w.run(.6, {right: full, left: {...lid, ...OPEN, roll: 1}}); const left = jar.angle; w.run(.6, {right: full}); assert.equal(jar.angle, left); assert.equal(w.right.took?.t, jar)
  w.run(.4, {}); assert.equal(w.right.took?.t, jar); w.run(.4, {}); assert.equal(w.right.took, null); assert.equal(jar.state, 'loose')
})
