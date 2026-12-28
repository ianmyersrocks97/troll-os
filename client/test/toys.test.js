import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {createFirstPersonViewmodel} from '../src/world/sandbox/fp-viewmodel.js'
import {createHoldables, fall} from '../src/world/sandbox/holdables.js'
import {GROUPS, LAMP_COLOURS, placeToys, SQUARE, toyGeometry, ZONES} from '../src/world/sandbox/toys.js'
import {ALIENS, ITEMS} from '../src/world/sandbox/toy-list.js'
import life from '../src/world/sandbox/life-lock.json' with {type: 'json'}

const city = (process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3') + '/node_modules/three/', load = f => import(pathToFileURL(city + f).href)
const THREE = await load('build/three.module.js'), {GLTFLoader} = await load('examples/jsm/loaders/GLTFLoader.js')
const bytesOf = id => { const b = readFileSync(new URL(`../../scaffold/interface/genesis/arena/bodies/${id}.glb`, import.meta.url)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length) }
const all = placeToys(), kinds = all.flatMap(s => s.on.map(o => o[0])), clear = (a, b) => Math.hypot(a.x - b.x, a.z - b.z)

test('the whole roster is there: 51 names over 50 bodies in eight groups, every body pinned', () => {
  assert.equal(new Set(ALIENS.map(a => a[0])).size, 51); assert.equal(new Set(ALIENS.map(a => a[2])).size, 50); assert.deepEqual(new Set(ALIENS.map(a => a[1])), new Set(Object.keys(GROUPS)))
  for (const id of [...ALIENS.map(a => a[2]), ...ITEMS.map(i => i[0]), 'door', 'chair', 'crescent-lantern']) assert.ok(life.bodies['toy-' + id], id)
  assert.deepEqual(kinds.filter(k => k.group).map(k => k.name).sort(), ALIENS.map(a => a[0]).sort()); assert.deepEqual(kinds.filter(k => k.painted).map(k => k.name).sort(), ITEMS.map(i => i[1]).sort())
  assert.equal(kinds.filter(k => k.man).length, 32); assert.equal(all.filter(s => s.sort === 'figures').length, 8)
})

test('placing: the same every time, nothing too close, nothing where it may not be', () => {
  assert.deepEqual(placeToys(), all); assert.deepEqual(placeToys({keep: [{r: 1}]}), all, 'a player without a place')
  const keep = [{x: 32, z: 45, r: 2.2}, {x: -40, z: -11, r: 3}], some = placeToys({keep, free: (x, z) => x < 40 && z > -20})
  assert.ok(some.length > 20); for (const [i, a] of some.entries()) { assert.ok(a.x < 40 && a.z > -20); for (const k of keep) assert.ok(clear(a, k) > k.r + a.room - 1e-9); for (const b of some.slice(i + 1)) assert.ok(clear(a, b) > a.room + b.room - 1e-9, a.sort + b.sort) }
  for (const s of all) assert.ok(ZONES.some(z => clear(z, s) <= z.r)); assert.deepEqual(placeToys({free: () => false}), [], 'left out, never forced')
})

const vm = createFirstPersonViewmodel({THREE}); vm.wear(await new GLTFLoader().parseAsync(bytesOf('player-hands'), ''))
test('thumb and index of either hand meet every thing', () => {
  const bad = []; for (const k of kinds) for (const side of ['left', 'right']) if (!vm.slots[side].fingers.fit(k.shape).touch.slice(0, 2).every(Boolean)) bad.push(side + ' ' + k.name + ' ' + JSON.stringify(k.shape))
  assert.deepEqual([...new Set(bad)], [])
})

test('every thing falls, lies still and never sinks', () => {
  for (const kind of kinds) { const b = {kind, p: {x: 0, y: 2, z: 0}, v: {x: 2, y: -20, z: 1}}; let t = 0; for (; t < 20 && !b.still; t += 1 / 30) fall(b, 1 / 30, () => 0, () => null); assert.ok(b.still && Math.abs(b.p.y - kind.rest) < 1e-6, kind.name) }
})

test('a body fills the size its list gives, standing or like a handle', async () => {
  const make = toyGeometry({THREE, loader: new GLTFLoader(), bytesOf})
  for (const k of kinds.filter((k, i) => !k.man && i % 5 === 0 || k.man === 'knight')) {
    const g = await make(k); g.computeBoundingBox(); const {min, max} = g.boundingBox, up = k.lie ? 'x' : 'y'
    assert.ok(Math.abs(max[up] - k.rest) < .003 && Math.abs(min[up] + k.rest) < .003, `${k.name} ${min[up]} ${max[up]} ${k.rest}`); if (k.shape.kind === 'rod') assert.ok(Math.abs(max.y - k.shape.h) < .008, k.name)
  }
})

test('hands work doors, cupboards and lamps, and chessmen come to rest on squares', () => {
  const camera = new THREE.PerspectiveCamera(72, 16 / 9, .1, 100), hold = createHoldables({THREE, scene: new THREE.Scene(), room: {top: () => 0, solid: () => false}, ground: () => 0, camera, viewmodel: vm}), before = hold.things.length
  hold.furnish(all, async () => new THREE.BufferGeometry()); assert.equal(hold.things[1].name, 'ball'); assert.ok(hold.things.length > before + 140)
  const go = (p, secs = .1) => { camera.position.set(p.x, Math.max(1.7, p.y + .3), p.z + .9); camera.lookAt(p.x, p.y, p.z); camera.updateMatrixWorld(); for (let t = 0; t < secs; t += 1 / 60) { hold.control(1 / 60); vm.update(1 / 60); hold.update(1 / 60, camera.position) } }, tap = () => { hold.press(); hold.release() }
  const at = sort => hold.stands.find(s => s.sort === sort), cupboard = at('cabinet'), inside = hold.things.find(t => t.stand === cupboard && t.up !== null)
  go(cupboard.work.p); assert.equal(hold.near.verb, 'open'); assert.equal(inside.mesh.visible, false); tap(); go(cupboard.work.p, 1.5); assert.ok(cupboard.work.open > .9 && inside.mesh.visible); assert.equal(hold.hands.right.took, null, 'the hand stays empty')
  go(inside.p); assert.equal(hold.near.name, inside.name); hold.press(); go(inside.p, 1.5); assert.equal(hold.hands.right.took?.t, inside); hold.release(); go(inside.p, 2)
  const lamp = at('lamp'), seen = []; for (let i = 0; i <= LAMP_COLOURS.length; i++) { go(lamp.work.p); seen.push(lamp.work.work.colour); tap() } assert.equal(new Set(seen).size, LAMP_COLOURS.length + 1); assert.ok(hold.lamps.length)
  const board = at('chess'), pawn = hold.things.find(t => t.stand === board && t.kind.man === 'pawn'); go(pawn.p)
  pawn.p.set(board.x + .01, board.y + .9, board.z + .05); hold.loose(pawn, new THREE.Vector3()); go(board.work?.p ?? pawn.p, 2); for (const a of ['x', 'z']) assert.ok(Math.abs(Math.abs((pawn.p[a] - board[a]) / SQUARE % 1) - .5) < 1e-6, a)
  hold.dispose()
})
