import test from 'node:test'
import assert from 'node:assert/strict'
import {blowPose, guardOf, counter, BLOW, BLOW_TIME, CONTACT} from '../src/world/sandbox/arm-moves.js'
const O = {x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0}
test('drawn back first, out in a few frames, past the end, held, then home slower and by another way', () => {
  for (const kind of ['cross', 'hook', 'upper']) {
    const back = blowPose(kind, BLOW.wind - .001), out = blowPose(kind, CONTACT), held = blowPose(kind, CONTACT + BLOW.hold - .001)
    assert.ok(back.z > .05, 'towards him first'); assert.ok(out.z < held.z && held.z < -.25, 'overshoot, then settles'); assert.ok(out.rz > .7, 'the forearm turns in')
    assert.ok(.36 + held.x > .03, 'beside the middle, not on it'); assert.equal(blowPose(kind, BLOW_TIME), null)
    assert.ok(BLOW.strike <= 4 / 60 && BLOW.back / BLOW_TIME > .55 && BLOW.wind / BLOW_TIME < .2)
    const k = CONTACT + BLOW.hold + BLOW.back * .3, there = blowPose(kind, BLOW.wind + BLOW.strike * .5), home = blowPose(kind, k); assert.ok(Math.abs(there.y - home.y) + Math.abs(there.x - home.x) > .03)
  }
})
test('no jump anywhere, also when the next blow starts from an arm still out; the guard is not the same twice', () => {
  const far = blowPose('cross', CONTACT + .02); assert.deepEqual(blowPose('hook', 0, 1, far), far)
  let was = blowPose('hook', 0, 1, far); for (let t = .001; t < BLOW_TIME; t += .001) { const p = blowPose('hook', t, 1, far); assert.ok(Math.abs(p.z - was.z) < .16 && Math.abs(p.x - was.x) < .16, String(t)); was = p }
  assert.ok(Math.abs(was.x) + Math.abs(was.y) + Math.abs(was.z) < .02); assert.ok(guardOf(-1).y < guardOf(1).y && guardOf(-1).z < guardOf(1).z); assert.equal(counter(BLOW_TIME), 0); assert.ok(counter(CONTACT) > .99)
})
