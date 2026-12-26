// Sky Fist without a picture: the rules of the air fight.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createSkyFight, finisherFor, centre, girth, REACH, COST, KI} from '../src/world/sandbox/sky-fight.js'
import {isLandingSign, classifyHandSign} from '../src/input/handSigns.js'

const DT = 1 / 60, IDLE = {strafe: 0, ahead: 0, rise: 0, dash: false, charge: false, shot: false, heavy: false, guard: false, lean: 0}
function arena({foes = 1, at = [0, 20, -12], hp = 30, height = 2.4, random = () => .9, wall = () => 0} = {}) {
  const p = {x: 0, y: 20, z: 0}, log = [], hits = [], list = Array.from({length: foes}, (_, i) => ({uid: 'm' + i, x: at[0] + i * 6, y: at[1], z: at[2], vx: 0, vy: 0, vz: 0, yaw: 0, phase: i, hp, arch: {height, speed: 4.5, damage: 1, name: 'Foe'}}))
  const s = createSkyFight({p, ground: () => 4, random, enemies: () => list.filter(m => m.hp > 0), hurt: (m, d) => { m.hp -= d; return m.hp <= 0 }, smash: (a, r, f) => wall(a, r, f), onHit: (f, d) => hits.push(d), fx: (n, a, o) => log.push(n)})
  let look = {x: 0, y: 0, z: -1}
  const run = (secs, input = {}, {pilot = true} = {}) => { for (let i = 0; i < Math.round(secs * 60); i++) { const o = s.step(DT, {...IDLE, ...input, look, right: {x: -look.z, y: 0, z: look.x}}); p.x += o.v.x * DT; p.y += o.v.y * DT; p.z += o.v.z * DT
    if (o.look) { const x = o.look.x - p.x, y = o.look.y - p.y - 1.2, z = o.look.z - p.z, n = Math.hypot(x, y, z) || 1; look = {x: x / n, y: y / n, z: z / n} }
    if (pilot) for (const m of list) if (m.hp > 0) s.pilot(m, DT) } }
  const far = (m = list[0]) => { const c = centre(m); return Math.hypot(c.x - p.x, c.y - p.y - 1.2, c.z - p.z) }
  return {s, p, m: list[0], list, run, log, hits, far, start() { s.takeOff(); run(1.6, {}, {pilot: false}); p.x = p.z = 0; p.y = at[1]; run(DT, {}, {pilot: false}) }}
}
test('on the ground nothing is tracked, and landing lets go of everything', () => {
  const a = arena()
  assert.equal(a.s.attack(), null); assert.equal(a.s.pilot(a.m, DT), false); assert.equal(a.s.lock, null)
  a.start(); assert.equal(a.s.lock, a.m); a.run(.1); a.m.sky.mode = 'aim'
  a.s.land(); assert.equal(a.m.sky, null, 'no aim is kept for the next flight'); assert.equal(a.s.lock, null); assert.equal(a.s.on, false); assert.equal(a.s.pilot(a.m, DT), false); assert.equal(a.m.sky, null); assert.equal(a.s.struck(a.m, 'jab'), 'miss')
})
test('a punch from afar closes the gap by itself and lands; circling keeps the distance', () => {
  const a = arena(); a.start(); assert.ok(a.far() > REACH + girth(a.m))
  a.s.attack(); a.run(1, {}, {pilot: false}); assert.equal(a.m.hp, 29); assert.ok(a.far() < REACH + girth(a.m) + 1)
  const b = arena({at: [0, 20, -14]}); b.start(); const was = b.far(); b.run(2.5, {strafe: 1}, {pilot: false}); assert.ok(Math.abs(b.far() - was) < 3, `${b.far()} was ${was}`); assert.ok(b.p.x !== 0)
})
test('the fourth blow throws, by the way he leans', () => {
  assert.deepEqual([{}, {rise: 1}, {rise: -1}, {ahead: -1}, {strafe: -1}, {strafe: 1}].map(finisherFor), ['knock', 'up', 'down', 'down', 'gut', 'sweep'])
  for (const [lean, check] of [[{}, m => m.vz < -15], [{rise: 1}, m => m.vy > 20], [{rise: -1}, m => m.vy < -20], [{strafe: 1}, m => m.vx > 15], [{strafe: -1}, m => m.sky.mode === 'stun']]) {
    const a = arena({at: [0, 20, -3]}); a.start(); a.p.y = 20; a.p.z = 0
    for (let i = 0; i < 3; i++) { a.s.attack(); a.run(.2, {}, {pilot: false}) }
    a.run(DT, lean, {pilot: false}); a.s.attack(); assert.ok(check(a.m), JSON.stringify([lean, a.m]))
  }
})
test('pinball: while it flies a punch vanishes behind it for ki; without ki he chases', () => {
  const a = arena({at: [0, 20, -3], hp: 60}); a.start()
  for (let i = 0; i < 4; i++) { a.s.attack(); a.run(.2) }
  assert.equal(a.s.prey, a.m); const ki = a.s.ki, z = a.m.z
  assert.equal(a.s.attack(), 'pinball'); assert.ok(a.s.ki <= ki - COST.vanish + 1); assert.ok(a.p.z < z, 'he stands on the far side'); assert.ok(a.m.vz > 0, 'and sends it back')
  for (let i = 0; i < 12 && a.s.ki >= COST.vanish; i++) { a.run(.15); a.s.attack() }
  a.run(.15); assert.equal(a.s.attack(), 'chase')
})
test('a guard holds against light blows and breaks under a smash; a short dash shakes off a swing', () => {
  const a = arena({at: [0, 20, -3]}); a.start(); a.m.sky = {mode: 'guard', left: 9, t: 0}
  assert.equal(a.s.attack(), 'blocked'); assert.equal(a.m.hp, 30)
  a.run(.9, {heavy: true}, {pilot: false}); a.run(.1, {}, {pilot: false}); assert.ok(a.m.hp <= 25, String(a.m.hp))
  const b = arena({at: [0, 20, -3]}); b.start(); b.m.sky = {mode: 'wind', left: .2, t: 0, cd: 1}; b.run(.3, {dash: true, strafe: 1}); assert.equal(b.hits.length, 0)
})
test('defence: too late hurts, held blocks, at the last moment he is behind it; a punch then is a counter', () => {
  const hit = arena({at: [0, 20, -3]}); hit.start(); assert.equal(hit.s.struck(hit.m, 'jab'), 'hit'); assert.equal(hit.s.mode, 'knock'); hit.run(.2, {}, {pilot: false}); hit.run(.05, {dash: true}, {pilot: false}); assert.equal(hit.s.mode, 'free', 'he catches himself')
  const held = arena({at: [0, 20, -3]}); held.start(); held.run(.5, {guard: true}, {pilot: false}); assert.equal(held.s.struck(held.m, 'beam'), 'block'); assert.equal(held.s.struck(held.m, 'rush'), 'hit', 'a full charge goes through a guard')
  const late = arena({at: [0, 20, -3]}); late.start(); late.run(.05, {guard: true}, {pilot: false}); assert.equal(late.s.struck(late.m, 'jab'), 'dodge'); assert.ok(late.p.z < late.m.z); assert.equal(late.hits.length, 0)
  const c = arena({at: [0, 20, -3]}); c.start(); c.m.sky = {mode: 'wind', left: .1, t: 0}; const ki = c.s.ki; assert.equal(c.s.attack(), 'counter'); assert.equal(c.s.ki, ki); assert.equal(c.m.hp, 27)
})
test('clash: punching wins it, doing nothing loses it', () => {
  for (const win of [true, false]) {
    const a = arena({at: [0, 20, -16]}); a.start(); a.m.sky = {mode: 'aim', left: 1, t: 0, cd: 1}; a.run(.5, {shot: true}, {pilot: false}); a.run(DT, {}, {pilot: false}); assert.equal(a.s.clash?.kind, 'beam')
    for (let i = 0; i < 40 && a.s.clash; i++) { if (win) a.s.attack(); a.run(.12) }
    assert.equal(a.s.clash, null); win ? assert.ok(a.m.hp <= 26) : assert.equal(a.hits.length, 1)
  }
})
test('thrown through a wall it hurts more; into the ground it leaves a crater; nobody sinks below the ground', () => {
  const a = arena({at: [0, 20, -3], wall: at => at.z < -8 ? 5 : 0}); a.start(); for (let i = 0; i < 4; i++) { a.s.attack(); a.run(.2) }
  a.run(.6); assert.ok(a.log.includes('through')); assert.ok(a.m.hp <= 24, String(a.m.hp))
  const b = arena({at: [0, 12, -3]}); b.start(); b.p.y = 12; b.run(.3, {}, {pilot: false}); for (let i = 0; i < 4; i++) { b.s.attack(); b.run(.2, {rise: i > 1 ? -1 : 0}, {pilot: false}) } b.run(1); assert.ok(b.log.includes('crater')); assert.ok(b.m.y >= 4)
  b.run(4, {rise: -1}); assert.ok(b.p.y >= 4, String(b.p.y))
})
test('a long fight stays sane: finite numbers, ki inside its bounds, a monster left far behind is let go, some blows on both sides', () => {
  let n = 7; const a = arena({foes: 6, at: [-12, 14, -18], hp: 4000, random: () => (n = n * 16807 % 2147483647) / 2147483647}); a.start()
  for (let i = 0; i < 900; i++) { const r = i % 9; if (r % 2) a.s.attack(); a.run(.1, {dash: r === 3, strafe: r === 3 || r === 6 ? 1 : 0, guard: r === 5, heavy: r > 6, charge: r === 0, shot: r === 2, rise: r === 4 ? -1 : 0}); assert.ok([a.p.x, a.p.y, a.p.z, ...a.list.flatMap(m => [m.x, m.y, m.z])].every(Number.isFinite)); assert.ok(a.s.ki >= 0 && a.s.ki <= KI) }
  assert.ok(a.list.every(m => !m.sky || Math.hypot(m.x - a.p.x, m.z - a.p.z) < 96)); assert.ok(a.hits.length > 3, 'they hit him ' + a.hits.length); assert.ok(a.list.some(m => m.hp < 3900))
})
const hand = (curls, down = false, x = .3) => { const S = .14, d = down ? 1 : -1, y = .4, lm = Array.from({length: 21}, () => ({x, y, z: 0})); lm[5] = {x: x - S * .35, y: y + d * S * .9, z: 0}; lm[9] = {x, y: y + d * S, z: 0}; lm[13] = {x: x + S * .2, y: y + d * S * .95, z: 0}; lm[17] = {x: x + S * .4, y: y + d * S * .8, z: 0}
  lm[2] = {x: x - S * .4, y: y + d * S * .4, z: 0}; lm[4] = {x: lm[17].x - S * (1.5 - curls[0] * .95), y: lm[17].y, z: 0}
  ;[[6, 8, -.3], [10, 12, 0], [14, 16, .25], [18, 20, .5]].forEach(([a, b, o], i) => { const far = 1.35, c = curls[i + 1]; lm[a] = {x: x + S * o, y: y + d * S * far, z: 0}; lm[b] = {x: x + S * o, y: y + d * S * far * (1.64 - c * .72), z: 0} }); return lm }
test('landing sign: both open hands pointing down, nothing less; wings are read as Sky Fist and a fist is not', () => {
  const down = hand([0, 0, 0, 0, 0], true), up = hand([0, 0, 0, 0, 0]), fist = hand([.9, 1, 1, 1, 1], true)
  assert.equal(isLandingSign({left: down, right: down}), true)
  for (const bad of [{left: down}, {left: down, right: up}, {left: fist, right: fist}, {left: up, right: up}, undefined, {}]) assert.equal(isLandingSign(bad ?? {}), false)
  assert.equal(classifyHandSign(hand([0, .9, .95, .9, 0])).signId, 'cast_sky_t1'); assert.notEqual(classifyHandSign(hand([.8, .95, .95, .95, .95])).signId, 'cast_sky_t1')
})
