// All 24 Home Rooms, full and lean: the contract, the budget, each unlike the others, nobody walks into anything,
// nothing stands in the view, and nothing is left behind.
import test from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../../grid05a/build.mjs'
import {GUIDES} from '../boards.mjs'
import {ROOM_LIGHT_COUNTS, ROOM_MAX_TRIANGLES, countRoomTriangles, extractLights, resolveGodRoom, validateRoom} from '../room-contract.mjs'
import {HOME, changePlan, handPlan, splitPlan} from '../staging.mjs'
import {GOD_ROOMS} from './index.mjs'
import {PEDESTAL, raise} from './rooms.mjs'
import {STYLES} from './styles.mjs'
import {makeWorkshop} from './workshop.mjs'

const THREE = await import(pathToFileURL(join(dirname(cityRequire.resolve('three')), 'three.module.js')))
const gods = GUIDES.map(g => g.id), meshes = root => { const all = []; root.traverse(o => o.isMesh && all.push(o)); return all }
const bare = (god, lean) => { const root = new THREE.Group(), w = makeWorkshop(THREE, {lean, palette: STYLES[god].palette}); raise(w, STYLES[god]); return {root, dispose: w.finish(root)} }
/** Every surface of a root as points at most `step` apart. */
function points(root, step, see) {
  const [a, b, c] = [0, 1, 2].map(() => new THREE.Vector3())
  for (const {geometry: {attributes: {position}, index}} of meshes(root)) for (let i = 0; i < index.count; i += 3) {
    [a, b, c].forEach((v, k) => v.fromBufferAttribute(position, index.getX(i + k)))
    const n = Math.max(1, Math.ceil(Math.max(a.distanceTo(b), b.distanceTo(c), c.distanceTo(a)) / step))
    for (let u = 0; u <= n; u++) for (let v = 0; v <= n - u; v++) { const s = u / n, t = v / n, r = 1 - s - t; see(a.x * r + b.x * s + c.x * t, a.y * r + b.y * s + c.y * t, a.z * r + b.z * s + c.z * t) }
  }
}

test('there is a room for each of the 24 guides and for nobody else', () => {
  assert.equal(gods.length, 24)
  assert.deepEqual(Object.keys(GOD_ROOMS).sort(), [...gods].sort())
})

test('every room keeps Room Contract v1 and its budget, full and lean, and no two are alike', () => {
  const camera = new THREE.PerspectiveCamera(30, 16 / 9, .1, 100), shapes = new Set(), colours = new Set()
  camera.position.set(0, 3.5, 10.5); camera.lookAt(0, 2.8, 0); camera.updateMatrixWorld()
  for (const god of gods) {
    const count = {}
    for (const lean of [false, true]) {
      const room = GOD_ROOMS[god](THREE, {god, lean, light: '#ffffff'})
      try {
        assert.deepEqual(validateRoom(THREE, room), {ok: true, errors: []}, god)
        assert.equal(room.version, 1); assert.equal(room.root.userData.relic, null); assert.deepEqual(room.pedestal, [3.11, 1.36, .43])
        assert.deepEqual(extractLights(room.root).counts, ROOM_LIGHT_COUNTS)
        assert.ok(room.lights.key.isDirectionalLight && room.lights.fill.isDirectionalLight && room.lights.rim.isPointLight)
        assert.equal(extractLights(room.root).rim, room.lights.rim)
        for (const [name, anchor] of Object.entries(room.anchors)) assert.ok(anchor.clone().project(camera).toArray().every(v => Math.abs(v) < 1), `${god}: ${name} is out of the picture`)
        assert.ok(meshes(room.root).length <= 5, 'one draw a surface')
        count[lean] = countRoomTriangles(room.root)
        assert.ok(count[lean] <= ROOM_MAX_TRIANGLES)
        const shape = createHash('sha256'), colour = createHash('sha256')
        for (const {geometry: {attributes}, material} of meshes(room.root)) {
          assert.equal(material.map ?? null, null)
          for (const key of ['position', 'normal', 'color']) assert.ok(attributes[key].array.every(Number.isFinite), `${god}: ${key}`)
          shape.update(Buffer.from(attributes.position.array.buffer)); colour.update(Buffer.from(attributes.color.array.buffer))
        }
        shapes.add(shape.digest('hex')); colours.add(colour.digest('hex'))
      } finally { room.dispose() }
    }
    assert.ok(count.true <= count.false * .78, `${god}: lean ${count.true} of ${count.false}`)
  }
  assert.equal(shapes.size, 48); assert.equal(colours.size, 48)
})

test('the resolver takes the custom room of every god, not the fallback', () => {
  for (const god of gods) { const room = resolveGodRoom(THREE, {god, lean: true}); assert.equal(room.root.name, STYLES[god].place); room.dispose() }
})

test('the guides walk free: nothing within .8 of any way they take, up to head height', () => {
  const CELL = .05, taken = new Set(), work = {hit: [1], duration: 2.5}, plans = [
    [changePlan(null), p => [p.lead]], [changePlan({...HOME}), p => [p.lead, p.other]],
    ...[1.7, 2.2, 2.9].map(reach => [handPlan({giver: work, taker: work, reach}), p => [p.giver, p.taker]]), [splitPlan(), p => [p.godA, p.godB]], [splitPlan({reach: 2.35}), p => [p.godA, p.godB]]]
  for (const [plan, who] of plans) for (let ms = 0; ms <= plan.total; ms += 40) for (const at of who(plan.at(ms))) {
    if (!at || at.hidden) continue
    for (let x = -.8; x <= .8; x += CELL) for (let z = -.8; z <= .8; z += CELL) if (Math.hypot(x, z) < .78) taken.add(Math.round((at.x + x) / CELL) + ',' + Math.round((at.z + z) / CELL))
  }
  assert.ok(taken.size > 3000)
  const wrong = []
  for (const god of gods) for (const lean of [false, true]) {
    const {root, dispose} = bare(god, lean), hits = []
    points(root, .12, (x, y, z) => { if (y > .1 && y < 3.2 && taken.has(Math.round(x / CELL) + ',' + Math.round(z / CELL))) hits.push([x, y, z].map(v => v.toFixed(2)).join(' ')) })
    dispose(); if (hits.length) wrong.push(`${god} ${lean ? 'lean' : 'full'}, ${hits.length} points: ${hits.filter((_, i) => i % Math.ceil(hits.length / 5) === 0).join(' | ')}`)
  }
  assert.deepEqual(wrong, [])
})

test('from everywhere the camera goes, guide, book, tree and pedestal are seen; the place above the pedestal is empty', () => {
  const targets = [[HOME.x, .5, HOME.z], [HOME.x, 1.6, HOME.z], [HOME.x, 2.6, HOME.z], [HOME.x, 3.1, HOME.z], [.1, 1.45, 1.1], [.74, 3.12, .7], [-.9, 3.4, .3], [2.2, 3.4, .3], ...[1.5, 2.2, 3.05].flatMap(y => [[2.6, y, .5], [3.6, y, .5]])].map(p => new THREE.Vector3(...p))
  const eyes = [[0, 2.8, 0, 11.35], [0, 2.8, 0, 13.25], [HOME.x, 2.55, 1.13, 6.82], [3.11, 2.21, .43, 5.2]].flatMap(([x, y, z, r]) => [-.33, 0, .33].flatMap(yaw => [-.76, .72, 2.2].map(up => new THREE.Vector3(x + Math.sin(yaw) * r, y + up, z + Math.cos(yaw) * r))))
  const ray = new THREE.Raycaster()
  for (const god of gods) {
    const {root, dispose} = bare(god, false), solid = meshes(root)
    // Only what stands before the furthest target can hide anything: keep those triangles, so that this test stays quick.
    for (const {geometry} of solid) { const {position} = geometry.attributes, keep = []; for (let i = 0; i < geometry.index.count; i += 3) { const t = [0, 1, 2].map(k => geometry.index.getX(i + k)); if (t.some(v => position.getZ(v) > .25 && position.getY(v) > .1)) keep.push(...t) } geometry.setIndex(keep) }
    for (const eye of eyes) for (const target of targets) {
      ray.set(eye, target.clone().sub(eye).normalize()); ray.far = eye.distanceTo(target)
      const hit = ray.intersectObjects(solid)[0]
      assert.equal(hit, undefined, `${god}: ${hit?.point.toArray().map(v => v.toFixed(2))} hides ${target.toArray()} from ${eye.toArray().map(v => v.toFixed(1))}`)
    }
    dispose()
    const room = GOD_ROOMS[god](THREE, {god}), [px, py, pz] = PEDESTAL
    points(room.root, .2, (x, y, z) => assert.ok(!(Math.abs(x - px) < .575 && y > py + .03 && y < py + 1.75 && Math.abs(z - pz) < .5), `${god}: ${[x, y, z]} is in the place of his item`))
    room.dispose()
  }
})

test('a room is thrown away once, wholly, and leaves the stage', () => {
  for (const god of gods) {
    const room = GOD_ROOMS[god](THREE, {god, lean: true}), host = new THREE.Scene(), parts = meshes(room.root), gone = {geometry: 0, material: 0}
    host.add(room.root)
    for (const mesh of parts) for (const what of ['geometry', 'material']) mesh[what].addEventListener('dispose', () => gone[what]++)
    room.dispose(); room.dispose()
    assert.deepEqual(gone, {geometry: parts.length, material: parts.length}); assert.equal(room.root.children.length, 0); assert.equal(host.children.length, 0)
  }
})
