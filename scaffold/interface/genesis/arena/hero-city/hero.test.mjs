import test from 'node:test'
import assert from 'node:assert/strict'
import {rng} from '../clips.mjs'
import {N, CELL, WORLD, DIRS, createMaze, lane, wrapDelta, mod, crimeSpot} from './maze.mjs'
import {HOUSES, fracture} from './blocks.mjs'
import {createCar, createAutopilot, pushOut, TOP_BOOST} from './drive.mjs'
import {createFrameBudget, createLadder, CAPS} from './ladder.mjs'
import {createAbilities} from './abilities.mjs'
import {readSigil, SIGILS} from './sigil.mjs'
import {createPoseCombat, elbowAngle, leanOf} from './pose-combat.mjs'

test('maze: no dead ends, all connected, both sides agree, same seed same town', () => {
  for (let seed = 0; seed < 60; seed++) {
    const m = createMaze(seed), seen = new Set(['0,0']), todo = [[0, 0]]
    while (todo.length) {
      const [i, j] = todo.pop()
      for (const d of m.exits(i, j)) { const a = mod(i + DIRS[d][0], N), b = mod(j + DIRS[d][1], N); if (!seen.has(a + ',' + b)) { seen.add(a + ',' + b); todo.push([a, b]) } }
    }
    assert.equal(seen.size, N * N)
    let shut = 0
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      assert.ok(m.degree(i, j) >= 2, `dead end at ${i},${j} seed ${seed}`)
      for (let d = 0; d < 4; d++) { assert.equal(m.has(i, j, d), m.has(i + DIRS[d][0], j + DIRS[d][1], (d + 2) % 4)); shut += !m.has(i, j, d) }
    }
    assert.ok(shut > 60, 'still a maze, not an open grid')
  }
  assert.deepEqual(createMaze(7).open, createMaze(7).open)
  assert.notDeepEqual(createMaze(7).open, createMaze(8).open)
})
test('wrap: the town repeats exactly and every distance is the short one', () => {
  const m = createMaze(3), r = rng(1)
  for (let n = 0; n < 4000; n++) {
    const x = Math.floor(r() * WORLD), z = Math.floor(r() * WORLD)
    assert.equal(m.road(x, z), m.road(x + WORLD, z - 2 * WORLD))
    const d = wrapDelta(x - z)
    assert.ok(Math.abs(d) <= WORLD / 2 && mod(d - (x - z), WORLD) === 0)
  }
})
test('lanes: joined end to end and always on asphalt', () => {
  const m = createMaze(5)
  for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) for (const out of m.exits(i, j)) for (const back of m.exits(i, j)) {
    if (back === out) continue
    const pts = lane(i, j, (back + 2) % 4, out), next = lane(i + DIRS[out][0], j + DIRS[out][1], out, out)
    for (const [x, z] of pts) assert.ok(m.road(x, z), 'lane leaves the road')
    assert.ok(Math.hypot(pts.at(-1)[0] - next[0][0], pts.at(-1)[1] - next[0][1]) < 3)
    for (let k = 1; k < pts.length; k++) assert.ok(Math.hypot(pts[k][0] - pts[k - 1][0], pts[k][1] - pts[k - 1][1]) < 4)
  }
})
const walls = m => (x, z) => {                    // the blocks round one crossing, as boxes
  const i = Math.round(x / CELL), j = Math.round(z / CELL), out = []
  for (const a of [-1, 1]) for (const b of [-1, 1]) out.push({nx: (i + a / 2) * CELL, nz: (j + b / 2) * CELL, hw: 17.5, hd: 17.5})
  for (let d = 0; d < 4; d++) if (!m.has(i, j, d)) out.push({nx: (i + DIRS[d][0] / 2) * CELL, nz: (j + DIRS[d][1] / 2) * CELL, hw: 17.5, hd: 17.5})
  return out
}
test('car: never flips, never leaves the ground, never enters a wall, whatever is pressed', () => {
  const r = rng(9), m = createMaze(2), near = walls(m), car = createCar({near})
  let want = {}, fastest = 0
  for (let n = 0; n < 60 * 240; n++) {
    if (n % 25 === 0) want = {steer: r() * 4 - 2, throttle: r() * 3 - 1, boost: r() < .4, brake: r() < .2}
    if (n === 500) want = {steer: NaN, throttle: Infinity}
    car.update(n % 97 ? 1 / 60 : .4, want)
    assert.equal(car.y, 0)
    assert.ok(Math.abs(car.pitch) < .1 && Math.abs(car.roll) < .1)
    for (const k of ['x', 'z', 'yaw', 'vx', 'vz']) assert.ok(Number.isFinite(car[k]), k)
    for (const b of near(car.x, car.z)) assert.ok(Math.abs(car.x - b.nx) > b.hw || Math.abs(car.z - b.nz) > b.hd, 'inside a wall')
    fastest = Math.max(fastest, Math.hypot(car.vx, car.vz))
  }
  assert.ok(fastest > 15 && fastest < TOP_BOOST * 1.1)
})
test('car: right is right, it stops, and it can go back', () => {
  const car = createCar()
  for (let i = 0; i < 90; i++) car.update(1 / 60, {throttle: 1, steer: .5})
  assert.ok(car.z < -5 && car.x > .5 && car.yaw < 0)
  for (let i = 0; i < 180; i++) car.update(1 / 60, {brake: true})
  assert.ok(Math.abs(car.speed) < .1)
  for (let i = 0; i < 60; i++) car.update(1 / 60, {throttle: -1})
  assert.ok(car.speed < -4 && car.speed >= -9.1)
})
test('autopilot: stays on the road from awkward starts, through many crossings', () => {
  for (const seed of [1, 2, 3, 4]) {
    const m = createMaze(seed), r = rng(seed), car = createCar({x: r() * 6 - 3, z: r() * 6 - 3, yaw: r() * 6, near: walls(m)}), pilot = createAutopilot({maze: m, random: r}), cells = new Set()
    let off = 0, way = 0
    for (let n = 0; n < 60 * 150; n++) {
      const ox = car.x, oz = car.z
      car.update(1 / 60, pilot.update(car, 1 / 60)); way += Math.hypot(car.x - ox, car.z - oz)
      if (n > 600 && !m.road(car.x, car.z)) off++
      cells.add(Math.round(car.x / CELL) + ',' + Math.round(car.z / CELL))
      if (n === 4000) { car.x += WORLD; car.z -= WORLD; pilot.shift(WORLD, -WORLD) }
    }
    assert.ok(off < 30, `off the road for ${off} frames, seed ${seed}`)
    assert.ok(way > 1300, `only ${way} m`)
    assert.ok(cells.size > 15)
  }
})
test('pushOut: from the side and from inside', () => {
  const box = {nx: 0, nz: 0, hw: 2, hd: 5}, p = {x: 2.5, z: 0}, q = {x: 1.5, z: 0}
  assert.ok(pushOut(p, 1, [box])); assert.ok(Math.abs(p.x - 3) < 1e-9)
  pushOut(q, 1, [box]); assert.ok(Math.abs(q.x - 3) < 1e-9)
  assert.equal(pushOut({x: 9, z: 0}, 1, [box]), null)
})
test('ladder: 10 small, up to 5 big, 3 flying, 1 kaiju, then again', () => {
  const l = createLadder(), most = {small: 0, big: 0, titan: 0, kaiju: 0}, seen = []
  for (let n = 0; n < 200 && l.stage !== 'done'; n++) {
    if (seen.at(-1) !== l.stage) seen.push(l.stage)
    const kind = l.stage
    for (let k = l.want(); k > 0; k--) l.arrived(kind)
    most[kind] = Math.max(most[kind], l.alive[kind]); l.beaten(kind)
  }
  assert.deepEqual(seen, ['small', 'big', 'titan', 'kaiju'])
  assert.deepEqual(l.cleared, {...CAPS})
  assert.equal(most.small, 10); assert.ok(most.big > 1 && most.big <= 5); assert.equal(most.titan, 3); assert.equal(most.kaiju, 1)
  assert.equal(l.want(), 0)
  let again = false
  for (let n = 0; n < 400 && !again; n++) again = l.tick(.05)
  assert.ok(again); assert.equal(l.stage, 'small'); assert.equal(l.round, 2)
})
test('ladder: heat goes up early, slow frames hold the small ones back and merge them', () => {
  const l = createLadder()
  assert.equal(l.want(true), 0); assert.ok(!l.flight)
  for (let k = l.want(); k > 0; k--) l.arrived('small')
  assert.deepEqual(l.merge(), {kind: 'small', take: 10, give: 'big', make: 4})
  assert.equal(l.stage, 'big'); assert.equal(l.alive.small, 0)
  l.warm(2); assert.equal(l.stage, 'titan'); assert.ok(l.flight)
  l.warm(NaN); l.warm(9); assert.equal(l.heat, 3); assert.equal(l.stage, 'kaiju'); assert.equal(l.merge(), null)
})
test('frame budget: one second rolling, floors, one event at a time', () => {
  const b = createFrameBudget()
  let events = 0
  for (let i = 0; i < 120; i++) events += b.push(1 / 60)
  assert.ok(Math.abs(b.fps - 60) < .5); assert.equal(events, 0)
  for (let i = 0; i < 100; i++) events += b.push(1 / 40)
  assert.ok(b.below); assert.equal(events, 1)
  for (let i = 0; i < 240; i++) events += b.push(1 / 40)
  assert.equal(events, 2)
  for (let i = 0; i < 70; i++) b.push(1 / 60)
  assert.ok(!b.below); assert.equal(b.push(NaN), false); assert.equal(b.push(-1), false)
  const phone = createFrameBudget({floor: 45})
  for (let i = 0; i < 100; i++) phone.push(1 / 50)
  assert.ok(!phone.below)
})
test('abilities: rest, needs, unknown', () => {
  const a = createAbilities()
  assert.ok(a.cast('blink').ok); assert.equal(a.cast('blink').reason, 'resting'); assert.equal(a.resting.blink, 1)
  a.tick(1.1); assert.equal(a.resting.blink, .5)
  a.tick(1.2); assert.ok(a.cast('blink').ok)
  assert.equal(a.cast('fly').reason, 'locked'); assert.ok(a.cast('fly', ['flight']).ok)
  assert.equal(a.cast('constructor').reason, 'unknown'); assert.equal(a.cast('push', ['stunned']).reason, 'stunned'); assert.equal(a.resting.push, 0)
})
const draw = (points, {size = .4, x = .3, y = .3, jitter = 0, r = rng(4), n = 30} = {}) => {
  const out = [], each = Math.ceil(n / points.length)
  for (let i = 1; i < points.length; i++) for (let k = 0; k <= each; k++) {
    const t = k / each, p = points[i - 1], q = points[i]
    out.push({x: x + (p.x + (q.x - p.x) * t) * size + (r() - .5) * jitter, y: y + (p.y + (q.y - p.y) * t) * size + (r() - .5) * jitter, t: out.length, stroke: 0})
  }
  return out
}
test('$P: knows its signs at any size, shaky or backwards, and refuses scribble', () => {
  for (const [name, shape] of Object.entries(SIGILS)) for (const size of [.12, .5]) {
    assert.equal(readSigil(draw(shape, {size, jitter: size * .05}))?.name, name, name)
    assert.equal(readSigil(draw([...shape].reverse(), {size}))?.name, name, name + ' backwards')
  }
  const r = rng(77)
  let wrong = 0
  for (let i = 0; i < 60; i++) if (readSigil(Array.from({length: 24}, () => ({x: r(), y: r()})))) wrong++
  assert.ok(wrong <= 3, `${wrong} of 60 scribbles were read as signs`)
})
test('$P: malformed drawings are null, never an error', () => {
  for (const bad of [null, undefined, 5, 'circle', [], [{x: 0, y: 0}], [{x: 0, y: 0}, {x: NaN, y: 1}], [null, null, null], Array(10).fill({x: .5, y: .5}), draw(SIGILS.circle, {size: .02}), Array(5000).fill({x: 1, y: 2})])
    assert.equal(readSigil(bad), null)
})
function body({reach = .3, nose = 0} = {}) {
  const p = Array.from({length: 33}, () => ({x: .5, y: .8, z: 0, visibility: .9}))
  p[0] = {x: .5 + nose, y: .2, z: 0, visibility: 1}
  p[11] = {x: .6, y: .4, z: 0, visibility: 1}; p[12] = {x: .4, y: .4, z: 0, visibility: 1}
  for (const [s, e, w, k] of [[11, 13, 15, reach], [12, 14, 16, .3]]) {
    const a = Math.acos(k), S = p[s]
    p[e] = {x: S.x, y: S.y + .12 * Math.sin(a), z: -.09 * k, visibility: 1}; p[w] = {x: S.x, y: S.y, z: -.18 * k, visibility: 1}
  }
  return p
}
test('punch: a fast straight arm at 15 and 30 pictures a second, not a slow one, not twice', () => {
  for (const hz of [15, 30]) {
    const c = createPoseCombat(), got = [], n = hz === 15 ? 2 : 4
    let t = 0
    const go = reach => { t += 1000 / hz; got.push(...c.read(body({reach}), t).punches) }, hold = (reach, times) => { for (let i = 0; i < times; i++) go(reach) }
    const snap = times => { for (let i = 1; i <= times; i++) go(.3 + .69 * i / times) }
    hold(.3, 6); snap(n); hold(.99, 5)
    assert.equal(got.length, 1, hz + ' Hz'); assert.equal(got[0].hand, 'left')
    hold(.3, 5); snap(n); assert.equal(got.length, 2)
    hold(.3, 5); snap(40); assert.equal(got.length, 2, 'slow reach')
  }
  assert.ok(Math.abs(elbowAngle({x: 0, y: 0}, {x: 1, y: 0}, {x: 2, y: 0}) - 180) < 1e-6)
  assert.ok(Math.abs(elbowAngle({x: 0, y: 1}, {x: 0, y: 0}, {x: 1, y: 0}) - 90) < 1e-6)
})
test('lean without a face: the camera of the arena blanks points 0 to 10', () => {
  const at = shift => { const p = Array.from({length: 33}, (_, i) => i < 11 ? {x: 0, y: 0, z: 0, visibility: 0} : {x: .5, y: .5, z: 0, visibility: 1}); p[11].x = .6 + shift; p[12].x = .4 + shift; p[23].x = .56; p[24].x = .44; return p }
  assert.equal(leanOf(at(0)), 0)
  assert.ok(leanOf(at(-.12)) > .5); assert.ok(leanOf(at(.12)) < -.5)
  const seated = at(.12); seated[23].visibility = 0
  assert.equal(leanOf(seated), 0)
  const c = createPoseCombat(); let dodge = null
  for (let i = 1; i < 8; i++) dodge ??= c.read(at(-.14), i * 66).dodge
  assert.equal(dodge, 'right')
  assert.equal(readSigil(new Array(10)), null)
})
test('lean: deadzone, sign, one slip per lean, rubbish is quiet', () => {
  assert.equal(leanOf(body()), 0); assert.equal(leanOf(body({nose: .01})), 0)
  assert.ok(leanOf(body({nose: -.12})) > .5); assert.ok(leanOf(body({nose: -.12}), {mirrored: true}) < -.5); assert.equal(leanOf(body({nose: 2})), -1)
  const c = createPoseCombat(), got = []
  let t = 0
  for (const nose of [0, 0, -.16, -.16, -.16, -.16, 0, 0, 0, 0, .16, .16, .16, .16]) got.push(c.read(body({nose}), t += 66).dodge)
  assert.deepEqual(got.filter(Boolean), ['right', 'left'])
  for (const bad of [null, [], Array(33).fill(null), Array(33).fill({}), 'x']) { const o = c.read(bad, t += 66); assert.deepEqual(o.punches, []); assert.equal(o.dodge, null) }
  assert.deepEqual(c.read(body(), NaN).punches, [])
})

test('every kind of house breaks into 12 to 20 pieces that together are still the house', () => {
  const volume = solid => { const c = [0, 1, 2].map(k => solid[0].v[0][k]); let sum = 0; for (const f of solid) for (let i = 1; i + 1 < f.v.length; i++) { const [a, b, d] = [f.v[0], f.v[i], f.v[i + 1]].map(p => [0, 1, 2].map(k => p[k] - c[k])); sum += Math.abs(a[0] * (b[1] * d[2] - b[2] * d[1]) - a[1] * (b[0] * d[2] - b[2] * d[0]) + a[2] * (b[0] * d[1] - b[1] * d[0])) / 6 } return sum }
  HOUSES.forEach(({name, solids}, k) => {
    const pieces = fracture(solids, 16 + k % 2 * 2, 31 + k), before = solids.reduce((n, s) => n + volume(s), 0), after = pieces.reduce((n, s) => n + volume(s), 0)
    assert.ok(pieces.length >= 12 && pieces.length <= 20, `${name}: ${pieces.length}`)
    assert.ok(Math.abs(after - before) < before * .01, `${name}: ${before} became ${after}`)
  })
})
test('walls of a house look outward', () => {
  for (const {solids} of HOUSES) for (const solid of solids) {
    const all = solid.flatMap(f => f.v), c = [0, 1, 2].map(k => all.reduce((s, p) => s + p[k], 0) / all.length)
    for (const f of solid) assert.ok([0, 1, 2].reduce((s, k) => s + (f.v[0][k] - c[k]) * f.n[k], 0) > 0)
  }
})
test('trouble turns up one or two blocks ahead, on asphalt, never behind', () => {
  const maze = createMaze(5), r = rng(9)
  for (let n = 0; n < 300; n++) {
    const i = Math.floor(r() * 10), j = Math.floor(r() * 10), d = maze.exits(i, j)[0], yaw = Math.atan2(-DIRS[d][0], -DIRS[d][1]), blocks = 1 + n % 2, s = crimeSpot(maze, i * CELL, j * CELL, yaw, blocks, r), l = Math.hypot(s.x - i * CELL, s.z - j * CELL)
    assert.ok(maze.road(s.x, s.z)); assert.ok(l > 40 && l < blocks * CELL + 10, String(l))
  }
})
