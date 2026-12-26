import test from 'node:test'
import assert from 'node:assert/strict'
import {createCastCamera, tierFor, KILL_REST} from '../src/world/sandbox/cast-camera.js'
const eye = {x: 0, y: 5, z: 0}, look = {x: 0, y: 0, z: -1}, at = {x: 0, y: 4, z: -20}
const run = (c, secs, dt = 1 / 60, all = []) => { for (let i = 0; i < Math.round(secs / dt); i++) all.push(c.step(dt, eye, look)); return all }
test('one or two signs stay in his eyes; three and four go behind him; five go up', () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5, 9].map(tierFor), [0, 0, 0, 1, 1, 2, 2])
  const c = createCastCamera({}); assert.equal(c.cast(2, {at}), 0); assert.equal(c.step(.1, eye, look), null)
  c.cast(3, {at}); const s = run(c, .5).at(-1); assert.ok(s.pos.z > 2 && s.pos.y > 5); assert.equal(s.k, 1); assert.equal(s.time, 1); assert.ok(run(c, 1).at(-1) === null)
})
test('the great one looks steeply down on it, slow, and is over within two and a half seconds', () => {
  const c = createCastCamera({}); c.cast(6, {at}); const all = run(c, 1.75), s = all.at(-1), down = Math.atan2(s.pos.y - s.to.y, Math.hypot(s.pos.x - s.to.x, s.pos.z - s.to.z)) * 180 / Math.PI
  assert.ok(down > 60 && down < 80, String(down)); assert.ok(s.time > .24 && s.time < .36); assert.ok(run(c, .75).at(-1) === null)
  assert.ok(all.every((q, i) => !i || Math.hypot(q.pos.x - all[i - 1].pos.x, q.pos.y - all[i - 1].pos.y, q.pos.z - all[i - 1].pos.z) < 1.2), 'no jumps')
})
test('the last enemy falls slowly, above every other shot, and not twice within ten seconds', () => {
  const c = createCastCamera({}); assert.equal(c.kill(at, 2, false), false); c.cast(5, {at}); run(c, .3); assert.equal(c.kill(at, 3), true); assert.equal(c.tier, 3); assert.equal(c.cast(9, {at}), 0)
  const s = run(c, 1).at(-1); assert.ok(s.time < .2); run(c, 2); assert.equal(c.busy, false); assert.equal(c.kill(at), false); run(c, KILL_REST); assert.equal(c.kill(at), true)
})
test('a wall on one side: the last fall is watched from the other', () => {
  const c = createCastCamera({clear: (a, b) => b.x > 0 ? .2 : 1}); c.kill({x: 0, y: 5, z: -4}); assert.ok(run(c, 1).every(s => s.k < .9 || s.pos.x < 0))
})
test('he can always go on: a cancel is back in his eyes at once; the frame rate does not matter; walls shorten the boom', () => {
  const c = createCastCamera({}); c.cast(5, {at}); run(c, .3); assert.equal(c.cancel(), true); assert.ok(run(c, .3).at(-1), 'the key that follows at once does not end it'); run(c, .2); assert.equal(c.cancel(), true); assert.equal(run(c, .16).at(-1), null); assert.equal(c.cancel(), false)
  const slow = createCastCamera({}); slow.cast(3, {at}); assert.ok(Math.abs(run(slow, .5, 1 / 10).at(-1).pos.z - 2.5) < .01)
  const wall = createCastCamera({clear: () => .5}); wall.cast(3, {at}); assert.ok(run(wall, .5).at(-1).pos.z < 1.2)
})
