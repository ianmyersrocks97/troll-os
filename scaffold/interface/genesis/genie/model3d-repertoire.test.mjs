import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync, existsSync} from 'node:fs'
import {dirname, join} from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {
  BAND_COUNT, CATEGORIES, LOCOMOTIONS, POINT_COUNT, classifyLocomotion, createRepertoire3D, decodeModelPoints, encodeModelPoints,
  parseGlbTriangles, sampleGlbToModel3D, sampleObject3DToModel3D, sampleTrianglesToModel3D,
} from './model3d-sampler.mjs'
import {OUT, bakeRepertoire} from './bake-repertoire-3d.mjs'

const here = dirname(fileURLToPath(import.meta.url)), genesis = join(here, '..'), raw = JSON.parse(readFileSync(OUT, 'utf8')), all = createRepertoire3D(raw)
const glb = path => readFileSync(join(genesis, path)), near = (a, b, e, why) => assert.ok(Math.abs(a - b) <= e, `${why ?? ''} ${a} is not ${b}`)

/** Layers go up, and in a layer he goes once round from -PI to PI. */
function inOrder(points, id) {
  const per = points.length / 6 / BAND_COUNT; let floor = -Infinity
  for (let b = 0; b < BAND_COUNT; b++) {
    let top = -Infinity, turn = -Infinity
    for (let i = b * per; i < (b + 1) * per; i++) {
      const [x, y, z] = points.subarray(i * 6, i * 6 + 3), a = Math.atan2(z, x)
      assert.ok(y >= floor - 1e-6, `${id}: point ${i} lies under the layer below`); assert.ok(a >= turn - 1e-5, `${id}: point ${i} turns back`)
      top = Math.max(top, y); turn = a
    }
    floor = top
  }
}

test('the repertoire holds every kind of model, more than 200 of them', () => {
  assert.equal(raw.version, 1); assert.equal(raw.pointCount, POINT_COUNT); assert.equal(POINT_COUNT, 256)
  assert.ok(all.count >= 200, `${all.count} models`); assert.equal(new Set(raw.models.map(m => m.id)).size, all.count)
  assert.deepEqual(all.categories(), [...CATEGORIES].sort())
  for (const [cat, least] of Object.entries({god: 24, walker: 9, monster: 12, coach: 30, foe: 34, prop: 100, item: 20})) assert.ok(all.byCategory(cat).length >= least, `${cat}: ${all.byCategory(cat).length}`)
  for (const mode of LOCOMOTIONS) assert.ok(all.list().some(m => m.locomotion === mode), mode)
})

test('every model: 256 places, real numbers, normals one long, a face in front of it, and the one order', () => {
  for (const m of all.list()) {
    const p = all.points(m.id); assert.equal(p.length, 256 * 6, m.id)
    for (let i = 0; i < p.length; i += 6) {
      for (let k = 0; k < 6; k++) assert.ok(Number.isFinite(p[i + k]) && Math.abs(p[i + k]) <= 1.02, `${m.id} ${i} ${p[i + k]}`)
      near(Math.hypot(p[i + 3], p[i + 4], p[i + 5]), 1, 1e-5, m.id)
      for (let k = 0; k < 3; k++) assert.ok(Math.abs(p[i + k]) <= m.aspect[k] + .01, `${m.id}: outside its own box`)
    }
    assert.ok(CATEGORIES.includes(m.category) && LOCOMOTIONS.includes(m.locomotion) && m.name && m.source, m.id)
    assert.equal(Math.max(...m.aspect), 1, m.id); assert.ok(Math.min(...m.aspect) > 0, m.id)
    const f = m.faceAnchor
    for (const k of 'xyz') assert.ok(Math.abs(f[k]) <= 1.2, `${m.id} face ${k} ${f[k]}`)
    assert.ok(f.w >= .34 && f.w <= .68 && f.h >= .2 && f.h <= .4, `${m.id} face ${f.w} x ${f.h}`)
    // Nothing the face covers stands in front of it.
    for (let i = 0; i < p.length; i += 6) if (Math.abs(p[i] - f.x) < f.w / 2 - .02 && Math.abs(p[i + 1] - f.y) < f.h / 2 - .02) assert.ok(p[i + 2] < f.z, `${m.id}: a point pokes through the face`)
    inOrder(p, m.id)
  }
})

test('gods and walkers wear the face on the head: in the top third and near the middle', () => {
  for (const m of [...all.byCategory('god'), ...all.byCategory('walker')]) {
    assert.ok(m.faceAnchor.y > m.aspect[1] / 3 && Math.abs(m.faceAnchor.x) < .3, `${m.id} ${JSON.stringify(m.faceAnchor)}`)
  }
})

test('from one model to another every point stays at its share of the height', () => {
  const layerOf = p => Array.from({length: BAND_COUNT}, (_, b) => { let s = 0; for (let i = b * 16; i < (b + 1) * 16; i++) s += p[i * 6 + 1]; return s / 16 })
  for (const id of ['zeus', 'coach-dragon', 'kraken', 'toy-chair', 'item_hephaestus_hammer']) { const l = layerOf(all.points(id)); for (let b = 1; b < BAND_COUNT; b++) assert.ok(l[b] >= l[b - 1], id) }
})

test('points to text and back: within half a step of a byte, with and without btoa', () => {
  const p = new Float32Array(256 * 6)
  for (let i = 0; i < p.length; i += 6) { const a = i * .37, b = i * .11, n = [Math.cos(a) * Math.cos(b), Math.sin(b), Math.sin(a) * Math.cos(b)]; p.set([Math.sin(i), Math.cos(i * 1.7), Math.sin(i * .3), ...n], i) }
  const text = encodeModelPoints(p), back = decodeModelPoints(text)
  p.forEach((v, i) => near(back[i], v, .01, `value ${i}`))
  const {btoa, atob} = globalThis
  try { globalThis.btoa = globalThis.atob = undefined; assert.equal(encodeModelPoints(p), text); assert.deepEqual(decodeModelPoints(text), back) } finally { globalThis.btoa = btoa; globalThis.atob = atob }
  assert.throws(() => decodeModelPoints(text, 128), /expected 768/)
  assert.deepEqual([...decodeModelPoints(encodeModelPoints([5, -5, 0, 0, 0, 0]), 1)], [1, -1, 0, 0, 0, 1])
})

test('a new bake of everything gives the file that lies here, and leaves out only what it says', () => {
  const {repertoire, skipped, failed} = bakeRepertoire({before: raw})
  assert.deepEqual(failed, []); assert.deepEqual(repertoire, raw)
  assert.deepEqual(skipped.filter(([, why]) => !why.startsWith('same model as')).map(([f]) => f), ['cosmic_flight_dash', 'elemental_fireball', 'street_shockwave_slam', 'titan_beam_charge'].map(f => `sandbox/animations/${f}.glb`))
})

test('where the relics are missing, a new bake keeps the ones it had', () => {
  const {repertoire, failed, notes} = bakeRepertoire({before: raw, sources: [{dir: join(here, 'no-such-folder'), label: 'pantheon_glb', category: () => 'item', outside: true}]})
  assert.equal(repertoire.models.length, all.byCategory('item').length); assert.deepEqual(failed, []); assert.match(notes[0], /kept/)
})

test('a .glb read while the page runs gives the entry that was baked', () => {
  for (const [id, path] of [['zeus', 'spatial/zeus-lean.glb'], ['brute', 'arena/monsters/brute.glb'], ['coach-dragon', 'arena/bodies/coach-dragon.glb'], ['toy-anchor', 'arena/bodies/toy-anchor.glb']]) {
    const {name, category, source} = all.get(id), {points, ...entry} = sampleGlbToModel3D(glb(path), {id, name, category, source})
    assert.deepEqual(entry, all.get(id)); assert.deepEqual(points, all.points(id))
  }
})

// ---- GLBs made here

/** One buffer view after another. views: [bytes, byteStride?]. */
function makeGlb(json, views) {
  let at = 0; const bufferViews = views.map(([b, byteStride]) => { const v = {buffer: 0, byteOffset: at, byteLength: b.byteLength, ...(byteStride && {byteStride})}; at += Math.ceil(b.byteLength / 4) * 4; return v })
  const bin = Buffer.alloc(at); views.forEach(([b], i) => Buffer.from(b.buffer, b.byteOffset, b.byteLength).copy(bin, bufferViews[i].byteOffset))
  let text = Buffer.from(JSON.stringify({asset: {version: '2.0'}, buffers: [{byteLength: at}], bufferViews, ...json})); text = Buffer.concat([text, Buffer.alloc((4 - text.length % 4) % 4, 32)])
  const head = Buffer.alloc(20), mid = Buffer.alloc(8); head.writeUInt32LE(0x46546c67, 0); head.writeUInt32LE(2, 4); head.writeUInt32LE(28 + text.length + at, 8); head.writeUInt32LE(text.length, 12); head.writeUInt32LE(0x4e4f534a, 16); mid.writeUInt32LE(at, 0); mid.writeUInt32LE(0x004e4942, 4)
  return Buffer.concat([head, text, mid, bin])
}
test('quantized, interleaved and nested: Int16 places and Int8 normals under a matrix and a turned parent', () => {
  const v = new DataView(new ArrayBuffer(3 * 12)), P = [[-32767, 0, 0], [32767, 0, 0], [0, 32767, 0]]
  P.forEach((p, i) => { p.forEach((x, k) => v.setInt16(i * 12 + k * 2, x, true)); v.setInt8(i * 12 + 10, 127) })
  const file = makeGlb({
    extensionsUsed: ['KHR_mesh_quantization'], extensionsRequired: ['KHR_mesh_quantization'], scene: 0, scenes: [{nodes: [0]}],
    nodes: [{children: [1], translation: [10, 0, 0], rotation: [0, Math.SQRT1_2, 0, Math.SQRT1_2]}, {mesh: 0, matrix: [2, 0, 0, 0, 0, 4, 0, 0, 0, 0, 1, 0, 0, 1, 0, 1]}],
    meshes: [{primitives: [{attributes: {POSITION: 0, NORMAL: 1}, indices: 2}]}],
    accessors: [{bufferView: 0, componentType: 5122, normalized: true, count: 3, type: 'VEC3'}, {bufferView: 0, byteOffset: 8, componentType: 5120, normalized: true, count: 3, type: 'VEC3'}, {bufferView: 1, componentType: 5121, count: 3, type: 'SCALAR'}],
  }, [[v, 12], [new Uint8Array([0, 1, 2])]])
  const t = parseGlbTriangles(file.buffer.slice(file.byteOffset, file.byteOffset + file.length))
  assert.equal(t.triangleCount, 1); assert.equal(t.meshCount, 1);
  // Scaled 2 x 4 and lifted 1, then turned a quarter round Y: x goes to -z, z to x.
  [10, 1, 2, 10, 1, -2, 10, 5, 0].forEach((x, i) => near(t.positions[i], x, 1e-4, `place ${i}`))
  for (let i = 0; i < 3; i++) [1, 0, 0].forEach((x, k) => near(t.normals[i * 3 + k], x, 1e-6, 'normal'))
})
test('a skin stands as its bones stand, and a mirrored part keeps its outside out', () => {
  const place = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]), identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
  const base = {meshes: [{primitives: [{attributes: {POSITION: 0, JOINTS_0: 1, WEIGHTS_0: 2}}]}], accessors: [{bufferView: 0, componentType: 5126, count: 3, type: 'VEC3'}, {bufferView: 1, componentType: 5121, count: 3, type: 'VEC4'}, {bufferView: 2, componentType: 5126, count: 3, type: 'VEC4'}, {bufferView: 3, componentType: 5126, count: 2, type: 'MAT4'}]}
  const views = [[place], [new Uint8Array([0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0])], [new Float32Array([1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0])], [new Float32Array([...identity, ...identity])]]
  // The node of a skinned mesh does not count; its bones do.
  const skinned = parseGlbTriangles(makeGlb({...base, scenes: [{nodes: [0, 1, 2]}], nodes: [{mesh: 0, skin: 0, translation: [50, 0, 0]}, {}, {translation: [0, 0, 7]}], skins: [{joints: [1, 2], inverseBindMatrices: 3}]}, views))
  assert.deepEqual([...skinned.positions], [0, 0, 0, 1, 0, 0, 0, 1, 7])
  const flat = {meshes: [{primitives: [{attributes: {POSITION: 0}}]}], accessors: base.accessors.slice(0, 1), scenes: [{nodes: [0]}]}
  const facing = scale => sampleTrianglesToModel3D({id: 'tri', ...parseGlbTriangles(makeGlb({...flat, nodes: [{mesh: 0, scale}]}, views.slice(0, 1)))}).points[5]
  assert.equal(facing([1, 1, 1]), 1); assert.equal(facing([-1, 1, 1]), 1)
})
test('what cannot be read says so', () => {
  assert.throws(() => parseGlbTriangles(new ArrayBuffer(4)), /too short/); assert.throws(() => parseGlbTriangles(new Uint8Array(40)), /Not a GLB/)
  assert.throws(() => parseGlbTriangles(glb('arena/bodies/toy-anchor.glb').subarray(0, 5000)), /cut off/)
  const tri = {scenes: [{nodes: [0]}], nodes: [{mesh: 0}], accessors: [{bufferView: 0, componentType: 5126, count: 3, type: 'VEC3'}]}
  const draco = makeGlb({...tri, extensionsRequired: ['KHR_draco_mesh_compression'], accessors: [{componentType: 5126, count: 3, type: 'VEC3'}], meshes: [{primitives: [{attributes: {POSITION: 0}, extensions: {KHR_draco_mesh_compression: {bufferView: 0, attributes: {POSITION: 0}}}}]}]}, [[new Float32Array(9)]])
  assert.throws(() => parseGlbTriangles(draco), /Unsupported compression: KHR_draco/)
  const packed = makeGlb({...tri, meshes: [{primitives: [{attributes: {POSITION: 0}}]}], bufferViews: [{buffer: 0, byteLength: 36, extensions: {EXT_meshopt_compression: {}}}]}, [[new Float32Array(9)]])
  assert.throws(() => parseGlbTriangles(packed), /Unsupported compression: EXT_meshopt/)
  assert.throws(() => sampleTrianglesToModel3D({id: 'none', positions: new Float32Array(9)}), /no triangles/)
})

// ---- live objects

/** A box as Three.js would hand it over, without Three.js. */
function boxGeometry(w, h, d) {
  const position = [], index = []
  for (let a = 0; a < 3; a++) for (const s of [-1, 1]) { const b = (a + 1) % 3, c = (a + 2) % 3, n = position.length / 3; for (const [u, v] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) { const p = []; p[a] = s; p[b] = u * s; p[c] = v; position.push(p[0] * w / 2, p[1] * h / 2, p[2] * d / 2) } index.push(n, n + 1, n + 2, n, n + 2, n + 3) }
  return {attributes: {position: {array: new Float32Array(position), itemSize: 3, count: position.length / 3}}, index: {array: new Uint16Array(index)}}
}
const at = (x, y, z) => ({elements: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]})
test('a live object joins the repertoire: a mock Object3D, a bare geometry, the bytes of a file, a ready entry', () => {
  const r = createRepertoire3D(raw), was = r.count, geometry = boxGeometry(1, 2, .5)
  const robot = {name: 'robot', updateMatrixWorld() {}, matrixWorld: at(0, 0, 0), children: [
    {isMesh: true, geometry, matrixWorld: at(0, 0, 0), children: []}, {isMesh: true, geometry: boxGeometry(.5, .5, .5), matrixWorld: at(0, 1.25, 0), children: []},
    {isMesh: true, visible: false, geometry, matrixWorld: at(90, 0, 0), children: []},
  ]}
  const e = r.register(robot, {category: 'coach'})
  assert.equal(r.count, was + 1); assert.equal(r.get('robot'), e); assert.equal(e.locomotion, 'biped'); assert.deepEqual(e.aspect, [.4, 1, .2]); inOrder(r.points('robot'), 'robot')
  assert.ok(e.faceAnchor.y > .5, 'on the small box on top'); assert.ok(!('points' in e))
  const p = r.points('robot'); let out = 0; for (let i = 0; i < p.length; i += 6) if (Math.max(Math.abs(p[i + 3]), Math.abs(p[i + 4]), Math.abs(p[i + 5])) > .55) out++; assert.ok(out > 250, 'the sides of a box look straight out')
  assert.equal(r.register(geometry, {id: 'slab'}).category, 'prop'); assert.equal(r.points('slab').length, 1536)
  const bytes = glb('arena/bodies/coach-dragon.glb')
  for (const b of [bytes, bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length)]) assert.equal(r.register(b, {id: 'coach-dragon', category: 'coach', name: 'Dragon', source: 'arena/bodies/coach-dragon.glb'}).pts, all.get('coach-dragon').pts)
  assert.equal(r.count, was + 2, 'the same id takes the old place')
  const {points, ...ready} = sampleObject3DToModel3D(geometry, {id: 'ready'}); assert.equal(points.length, 1536); assert.deepEqual(r.register(ready), ready)
  const nameless = r.register(geometry); assert.ok(r.has(nameless.id)); assert.throws(() => r.register({id: 'bad', pts: 'AAAA', aspect: [1, 1, 1], faceAnchor: {}, category: 'prop'}), /bytes/); assert.ok(!r.has('bad'))
})

test('the registry: ids, round and round, by category, at random, and nothing for a stranger', () => {
  const ids = all.ids(); assert.equal(ids.length, all.count); assert.equal(all.next(ids[0]).id, ids[1]); assert.equal(all.next(ids.at(-1)).id, ids[0]); assert.equal(all.next('nobody').id, ids[0])
  const gods = all.byCategory('god'); assert.equal(all.next(gods.at(-1).id, 'god').id, gods[0].id)
  assert.equal(all.random('item', () => 0).category, 'item'); assert.equal(all.random(undefined, () => .999999).id, ids.at(-1)); assert.equal(all.random(null, () => 1).id, ids.at(-1))
  assert.equal(all.get('nobody'), null); assert.equal(all.points('nobody'), null); assert.equal(all.has('zeus'), true); assert.equal(all.points('zeus'), all.points('zeus'))
  const none = createRepertoire3D(); assert.equal(none.count, 0); assert.equal(none.next('x'), null); assert.equal(none.random(), null); assert.throws(() => createRepertoire3D({version: 2}), /version/)
})

test('how things move', () => {
  const is = (id, mode, more) => assert.equal(all.get(id)?.locomotion ?? classifyLocomotion({id, ...more}), mode, id)
  for (const id of ['zeus', 'thor', 'coach-lifter', 'foe-dracula', 'toy-boku']) is(id, 'biped')
  for (const id of ['camazotz', 'coach-dragon', 'foe-fairy', 'foe-m-bat']) is(id, 'winged')
  for (const id of ['monster-cerberus', 'coach-hound', 'coach-ram', 'foe-m-wolf', 'foe-m-spider', 'toy-puppy']) is(id, 'quadruped')
  for (const id of ['kraken', 'leviathan', 'shoggoth', 'coach-ghost', 'coach-octopus', 'foe-m-wraith', 'genie']) is(id, 'serpentine')
  for (const id of ['item_zeus_sceptre', 'coach-hoop', 'coach-lume', 'toy-crystal-ball']) is(id, 'floating_relic')
  for (const id of ['coach-anvil', 'toy-chair', 'toy-pyramid', 'coach-timber']) is(id, 'bouncy_prop')
  is('beast', 'quadruped', {category: 'monster', aspect: [.4, .5, 1]})
})

// Three.js lives with the City. Where it is not installed there is nothing to compare with.
const THREE = await (async () => { try { const {cityRequire} = await import('../../grid05a/build.mjs'), dir = dirname(cityRequire.resolve('three')); return {...await import(pathToFileURL(join(dir, 'three.module.js'))), loader: join(dir, '../examples/jsm/loaders/GLTFLoader.js')} } catch { return null } })()
test('real Three.js: its own loader and this one see the same model', {skip: !THREE}, async t => {
  if (!existsSync(THREE.loader)) return t.skip('no GLTFLoader')
  const {GLTFLoader} = await import(pathToFileURL(THREE.loader))
  for (const [id, path] of [['brute', 'arena/monsters/brute.glb'], ['coach-dragon', 'arena/bodies/coach-dragon.glb']]) {
    const b = glb(path), {scene} = await new GLTFLoader().parseAsync(b.buffer.slice(b.byteOffset, b.byteOffset + b.length), ''), m = all.get(id)
    const live = sampleObject3DToModel3D(scene, {id, name: m.name, category: m.category, source: m.source})
    assert.deepEqual(live.aspect, m.aspect); assert.deepEqual(live.faceAnchor, m.faceAnchor); assert.equal(live.pts, m.pts, id)
  }
})
test('real Three.js: a bent skin is sampled as it is bent', {skip: !THREE}, () => {
  const geometry = new THREE.BoxGeometry(.2, 2, .2, 1, 8, 1), n = geometry.attributes.position.count, top = i => geometry.attributes.position.getY(i) > 0 ? 1 : 0
  geometry.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(Array.from({length: n}, (_, i) => [top(i), 0, 0, 0]).flat(), 4)); geometry.setAttribute('skinWeight', new THREE.Float32BufferAttribute(Array.from({length: n}, () => [1, 0, 0, 0]).flat(), 4))
  const mesh = new THREE.SkinnedMesh(geometry, new THREE.MeshBasicMaterial()), bones = [new THREE.Bone(), new THREE.Bone()]; bones[0].add(bones[1]); mesh.add(bones[0]); mesh.bind(new THREE.Skeleton(bones))
  const straight = sampleObject3DToModel3D(mesh, {id: 'arm'}); bones[1].rotation.x = Math.PI / 2; const bent = sampleObject3DToModel3D(mesh, {id: 'arm'})
  assert.deepEqual(straight.aspect, [.1, 1, .1]); near(bent.aspect[1], bent.aspect[2], .15, 'as deep as high'); assert.ok(bent.aspect[2] > .8)
})
