// Made-up movements only: node --test pointer.test.mjs (after senses_files.py put the page together, HX_SENSES_DIR says where)
import assert from 'node:assert/strict'
import {test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {join} from 'node:path'
const at = pathToFileURL(join(process.env.HX_SENSES_DIR, 'pointer.mjs'))
const {createHandPointer, createHeadPointer, createQuiet, readFace, TUNING} = await import(at)

// A hand seen from the front, wrist at the bottom, size s. up: which of index, middle, ring, little are straight.
function hand({x = .5, y = .5, s = .2, up = [1, 1, 1, 1], pinch = false} = {}) {
  const p = Array.from({length: 21}, () => [x, y, 0])
  p[0] = [x, y + s, 0]
  ;[[5, -.3], [9, 0], [13, .2], [17, .4]].forEach(([k, dx], i) => {
    p[k] = [x + dx * s, y, 0]
    p[k + 1] = [x + dx * s, y - .4 * s, 0]
    p[k + 2] = [x + dx * s, y - .7 * s, 0]
    p[k + 3] = up[i] ? [x + dx * s, y - 1.1 * s, 0] : [x + dx * s, y + .3 * s, 0]
  })
  p[4] = pinch ? [p[8][0] + .05 * s, p[8][1], 0] : [x - .9 * s, y + .2 * s, 0]
  return p
}
const POINT = [1, 0, 0, 0]
const run = (step, frames, from = 0) => frames.map((f, i) => step(f, from + i * 50)).filter(Boolean)
const times = (n, f) => Array.from({length: n}, () => f)

test('a finger moves the dot, mirrored, and reaches every edge', () => {
  const go = createHandPointer()
  const right = run(go, times(12, [hand({x: .16, up: POINT})])).at(-1)
  assert.equal(right.act, 'move')
  assert.ok(right.x > .98, 'the picture is a mirror: ' + right.x)
  const left = run(go, times(30, [hand({x: .95, y: .9, up: POINT})]), 1000).at(-1)
  assert.ok(left.x < .02 && left.y > .7, JSON.stringify(left))
})
test('a pinch presses once where the dot was, a long one rests, a lost one never presses', () => {
  const go = createHandPointer()
  const was = run(go, times(10, [hand({up: POINT})])).at(-1)
  assert.deepEqual(run(go, times(6, [hand({x: .53, up: POINT, pinch: true})]), 500), [])
  const got = run(go, times(3, [hand({x: .53, up: POINT})]), 800)
  assert.deepEqual(got.map(s => s.act), ['click', 'move', 'move'])
  assert.deepEqual([got[0].x, got[0].y], [was.x, was.y])
  run(go, times(40, [hand({up: POINT, pinch: true})]), 1000)
  assert.ok(!run(go, times(3, [hand({up: POINT})]), 3000).some(s => s.act === 'click'), 'a long pinch')
  run(go, times(4, [hand({up: POINT, pinch: true})]), 4000)
  const lost = run(go, times(10, []), 4200)
  assert.deepEqual(lost.map(s => s.act), ['hide'])
})
test('an open palm held still stops once; one that is passing by does not', () => {
  const go = createHandPointer()
  assert.deepEqual(run(go, times(10, [hand()])).map(s => s.act), [], 'half a second is not enough')
  assert.deepEqual(run(go, times(40, [hand()]), 500).map(s => s.act), ['stop'])
  const wave = createHandPointer()
  assert.deepEqual(run(wave, Array.from({length: 40}, (_, i) => [hand({x: .5 + .3 * Math.sin(i / 2)})])).filter(s => s.act === 'stop'), [])
})
test('two hands zoom and never stop; two fingers scroll', () => {
  const go = createHandPointer()
  const pair = d => [hand({x: .5 - d, s: .1}), hand({x: .5 + d, s: .1})]
  assert.deepEqual(run(go, [...times(30, pair(.12)), ...times(3, pair(.2)), ...times(3, pair(.12))]).map(s => s.act), ['zoom_in', 'zoom_out'])
  const read = createHandPointer()
  run(read, times(5, [hand({up: POINT})]))
  const rolled = run(read, Array.from({length: 10}, (_, i) => [hand({y: .5 + i * .02, up: [1, 1, 0, 0]})]), 250)
  assert.ok(rolled.length > 5 && rolled.every(s => s.act === 'scroll' && s.dy > 0))
})

const face = (yaw, open = .3, pitch = 0) => ({yaw, pitch, open})
test('the head moves the dot from its own middle, and shut eyes press', () => {
  const go = createHeadPointer()
  assert.deepEqual(run(go, times(TUNING.centreFrames - 1, face(.03))), [], 'first it learns the middle')
  const middle = run(go, times(5, face(.03)), 600).at(-1)
  assert.deepEqual(middle, {x: .5, y: .5, act: 'move'})
  // The person turns to their right: in the unmirrored picture the nose goes left.
  const right = run(go, times(20, face(-.05)), 900).at(-1)
  assert.ok(right.x > .8, 'right: ' + right.x)
  assert.deepEqual(run(go, times(3, face(-.05, .1)), 2000), [])
  assert.equal(run(go, [face(-.05)], 2150)[0].act, 'move', 'a natural blink')
  run(go, times(10, face(-.02, .1)), 2200)
  const press = run(go, [face(-.05)], 2700)[0]
  assert.equal(press.act, 'click')
  assert.equal(press.x > .8, true, 'the press lands where the dot waited')
  run(go, times(50, face(-.05, .1)), 3000)
  assert.equal(run(go, [face(-.05)], 5500)[0].act, 'move', 'asleep is not a press')
  assert.deepEqual(run(go, times(20, null), 6000).map(s => s.act), ['hide'])
})
test('a tilted head reads the same as a straight one', () => {
  const p = Array.from({length: 478}, () => ({x: .5, y: .5}))
  Object.assign(p, {1: {x: .52, y: .5}, 234: {x: .4, y: .5}, 454: {x: .6, y: .5}, 10: {x: .5, y: .35}, 152: {x: .5, y: .65}})
  for (const [up, down, a, b] of [[159, 145, 33, 133], [386, 374, 263, 362]]) Object.assign(p, {[up]: {x: .5, y: .49}, [down]: {x: .5, y: .5}, [a]: {x: .48, y: .5}, [b]: {x: .52, y: .5}})
  const turn = (q, r) => ({x: .5 + (q.x - .5) * Math.cos(r) - (q.y - .5) * Math.sin(r), y: .5 + (q.x - .5) * Math.sin(r) + (q.y - .5) * Math.cos(r)})
  const straight = readFace(p), tilted = readFace(p.map(q => turn(q, .4)))
  for (const k of ['yaw', 'pitch', 'open']) assert.ok(Math.abs(straight[k] - tilted[k]) < 1e-9, k)
  assert.ok(Math.abs(straight.yaw - .1) < 1e-9)
})

test('a page that froze for 12 seconds does not say the camera is gone, and a camera without pictures still does', () => {
  const quiet = createQuiet(0)
  assert.ok(quiet.look(12000) <= 500)
  quiet.reset()
  let ms = 12000
  while (ms < 17000) quiet.look(ms += 250)
  assert.equal(quiet.look(ms), 5000)
})
