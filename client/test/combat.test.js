import test from 'node:test'
import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import * as c from '../src/input/combatTracker.js'
const THREE = createRequire((process.env.CITY_ROOT ?? 'D:/hive-work/city-pin-b42edd3') + '/package.json')('three')
const near = (a, b, e = 1e-4) => assert.ok(Math.abs(a - b) <= e, `${a} is not ${b}`)
const R = d => d * Math.PI / 180
const head = ({yaw = 0, pitch = 0, roll = 0}, at = [3, -2, -40]) => new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(R(pitch), R(yaw), R(roll), 'YXZ')).setPosition(...at).toArray()

test('dead zone: nothing inside three degrees, no jump at the edge', () => {
  for (const v of [0, 2.99, 3, -3]) assert.equal(c.deadzone(v), 0)
  near(c.deadzone(3.01), .01); near(c.deadzone(-10), -7)
})
test('YXZ keeps lean, nod and turn apart, and the signs are those of the camera', () => {
  const a = c.headAngles(THREE, head({yaw: 30, pitch: 20, roll: 12}))
  near(a.yaw, 30); near(a.pitch, -20); near(a.roll, -12)
  // A strong turn alone must not read as a lean. This is what two ears on a picture get wrong.
  const turned = c.headAngles(THREE, head({yaw: 55, pitch: 25}))
  near(turned.roll, 0); near(turned.yaw, 55)
})
test('lean: dead zone, 15 degrees at most, peek follows, and everything is eased', () => {
  const lean = c.createHeadLean(THREE)
  const settle = roll => { assert.ok(lean.see(head({roll}))); for (let i = 0; i < 200; i++) lean.update(1 / 60); return lean.now }
  near(settle(2.9).roll, 0); near(settle(8).roll, -5); near(settle(60).roll, -15); near(lean.now.peek, .32); near(settle(-60).roll, 15); near(lean.now.peek, -.32)
  lean.see(head({roll: 60})); lean.update(1 / 60)
  assert.ok(lean.now.roll < 15 && lean.now.roll > 5, 'it does not snap')
})
test('recalibrate: a crooked seat becomes the middle, also when the head is turned', () => {
  const lean = c.createHeadLean(THREE)
  assert.equal(lean.recalibrate(), false)
  lean.see(head({yaw: 25, pitch: -10, roll: 9})); assert.ok(lean.recalibrate())
  lean.see(head({yaw: 25, pitch: -10, roll: 9})); for (let i = 0; i < 200; i++) lean.update(1 / 60)
  for (const k of ['yaw', 'pitch', 'roll', 'peek']) near(lean.now[k], 0, 1e-3)
})
test('bad matrices are refused', () => {
  const lean = c.createHeadLean(THREE)
  for (const bad of [null, [], Array(15).fill(0), Array(16).fill(NaN)]) assert.equal(lean.see(bad), false)
})
test('the palm counts after 0.6 s, once, and starts over when it drops', () => {
  const h = c.createHold(c.PALM_S)
  assert.equal(h(true, .59), false); assert.equal(h(false, .1), false); assert.equal(h(true, .3), false); assert.equal(h(true, .3), true); assert.equal(h(true, 9), false)
  h(false, .1); assert.equal(h(true, .6), true)
})
test('stance gate: both hands above the shoulders for 0.3 s, or an enemy near', () => {
  const g = c.createStanceGate(), up = {hands: [2, 2.1], shoulders: 1.5}
  assert.equal(g.update(up, .29), 'SANDBOX'); assert.equal(g.update({hands: [2, 1], shoulders: 1.5}, .1), 'SANDBOX')
  assert.equal(g.update(up, .2), 'SANDBOX'); assert.equal(g.update(up, .1), 'COMBAT')
  assert.equal(g.update({}, 1), 'COMBAT'); assert.equal(g.update({}, .6), 'SANDBOX')
  assert.equal(g.update({enemy: true}, .016), 'COMBAT')
  assert.equal(c.createStanceGate().update({hands: [9], shoulders: 1}, 1), 'SANDBOX', 'one hand is not a guard')
})
test('time: 0.05 when still, 1 at a punch, always 1 in the sandbox', () => {
  assert.equal(c.timeScaleFor([]), .05); assert.equal(c.timeScaleFor([0, NaN]), .05); assert.equal(c.timeScaleFor([.1, 9]), 1); near(c.timeScaleFor([1.2]), .5)
  const k = c.createClock()
  for (let i = 0; i < 300; i++) { k.update('COMBAT', [0], 1 / 60); assert.ok(k.scale >= .05 && k.scale <= 1) }
  near(k.scale, .05, 1e-3)
  for (let i = 0; i < 300; i++) k.update('SANDBOX', [0], 1 / 60)
  near(k.scale, 1, 1e-3)
})
test('lock-on: only inside the cone, the nearest to the middle; circling keeps the distance', () => {
  const eye = {x: 0, y: 0, z: 0}, f = {x: 0, y: 0, z: -1}, on = d => ({x: Math.sin(R(d)) * 8, y: 0, z: -Math.cos(R(d)) * 8})
  const [a, b, out] = [on(24), on(-10), on(26)]
  assert.equal(c.pickTarget(eye, f, [out]), null); assert.equal(c.pickTarget(eye, f, [out, a, b]), b); assert.equal(c.pickTarget(eye, f, [on(180), eye]), null)
  assert.equal(c.orbitSpeed(10), 0); assert.ok(c.orbitSpeed(-30) < 0)
  let p = {x: 0, z: 5}
  const first = c.orbit(p, {x: 0, z: 0}, c.orbitSpeed(-40), .1)
  assert.ok(first.x > 0, 'turning right walks to the right')
  for (let i = 0; i < 100; i++) p = c.orbit(p, {x: 0, z: 0}, 1.6, .05)
  near(Math.hypot(p.x, p.z), 5)
})
test('body: MediaPipe counts downwards, we count upwards; unsure points are nobody\'s hands', () => {
  const pose = v => { const p = Array.from({length: 33}, () => ({x: .5, y: .5, visibility: v})); p[11] = {x: .6, y: .6, visibility: 1}; p[12] = {x: .4, y: .6, visibility: 1}; p[15].y = p[16].y = .3; return {landmarks: [p]} }
  const sure = c.readBody({pose: pose(1)}), g = c.createStanceGate()
  assert.ok(sure.hands.every(y => y > sure.shoulders)); assert.equal(g.update(sure, .3), 'COMBAT')
  assert.equal(c.readBody({pose: pose(.2)}).hands, null)
  assert.deepEqual(c.readBody({}), {matrix: null, hands: null, shoulders: null, wrists: null, palm: false})
})
test('speed: a gap in the pictures is not a punch', () => {
  const s = c.createSpeed()
  s({x: 0, y: 0}, 0); assert.ok(s({x: .1, y: 0}, .05) > 1); assert.equal(s({x: 5, y: 0}, 2), 0); assert.equal(s(null, 2.1), 0)
})

test('wrists: a tick that looked at the palm changes no arm; speed is measured from look to look', () => {
  const w = c.createWrists(), at = x => [{x, y: 0}, null]
  w(at(0), true, 0)
  let v; for (let i = 1; i <= 20; i++) v = w(at(Math.floor(i / 2) * .1), i % 2 === 0, i * .05)
  assert.ok(Math.abs(v[0] - 1) < .01, String(v)); assert.equal(v[1], 0)
  assert.deepEqual(w(null, true, 1.05), [0, 0])
})
