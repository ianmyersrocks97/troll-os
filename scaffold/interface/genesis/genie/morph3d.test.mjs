import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {registerHooks} from 'node:module'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {CATEGORIES, LOCOMOTIONS, POINT_COUNT} from './model3d-sampler.mjs'
import {repertoire, createMorph3DState, setMorph3D, stepMorph3D, computeBodyPose3D, deformPoint3D, projectModel3DToCells} from './morph3d.mjs'
import {blobShape, formShape, model3DShape, windowShape, ringShape, createGenieBody} from './body.mjs'
import FORMS from '../genie-forms.json' with {type: 'json'}
import {createGenieCloud, CLOUD_POOL} from '../spatial/genie-cloud.mjs'
import {createBlobMenuRegistry} from '../../../../client/src/world/genie/menus.js'
import {createMenu} from './menu.mjs'
import {findItem} from './ring.mjs'

const THREE = await import(pathToFileURL(join(dirname(cityRequire.resolve('three')), 'three.module.js')))
// Mirror Vite's ?raw handling of the one CSS asset. All JS and JSON are native Node imports.
const hooks = registerHooks({load(url, context, next) {
  if (!url.endsWith('/genie.css?raw')) return next(url, context)
  return {format: 'module', shortCircuit: true, source: 'export default ' + JSON.stringify(readFileSync(new URL(url), 'utf8'))}
}})
const {createGenie} = await import('./index.mjs')
hooks.deregister()

const near = (a, b, tolerance = 1e-6) => assert.ok(Math.abs(a - b) <= tolerance, a + ' vs ' + b)
const A = repertoire.get('zeus'), B = repertoire.get('coach-dragon'), C = repertoire.get('toy-anchor')
const motion = {time: 1.3, look: [.8, -.65], vx: 170, vy: -80, squash: .28, stir: .67}

test('all 251 baked surfaces project into finite, shaded glyphs and readable face boxes', () => {
  assert.equal(repertoire.count, 251)
  for (const category of CATEGORIES) {
    const list = repertoire.byCategory(category)
    assert.ok(list.length > 1)
    const state = createMorph3DState()
    for (const entry of list) {
      setMorph3D(state, entry)
      stepMorph3D(state, .61)
      assert.deepEqual(state.curPts, repertoire.points(entry.id))
      const shape = model3DShape(entry, 180)
      assert.equal(shape.model3D, entry)
      assert.equal(shape.cells.length, 1024 * 3)
      assert.ok(shape.cells.every(Number.isFinite))
      assert.ok(Object.values(shape.face).every(Number.isFinite))
      assert.ok(shape.face.w >= 26 && shape.face.h >= 13)
      const levels = new Set()
      for (let i = 2; i < shape.cells.length; i += 3) levels.add(shape.cells[i])
      assert.ok(levels.size > 2 && [...levels].every(n => Number.isInteger(n) && n >= 0 && n <= 8))
      assert.notEqual(shape.cells[POINT_COUNT * 3], shape.cells[0])
    }
  }
})

test('rapid retargeting keeps the current curl, unit normals, face, gait and immutable cache', () => {
  const original = repertoire.points(A.id).slice(), s = createMorph3DState(A)
  setMorph3D(s, B)
  stepMorph3D(s, .275)
  near(s.morphT, .5)
  assert.ok(s.curPts.some((x, i) => i % 6 === 0 && Math.abs(x - (s.fromPts[i] + s.toPts[i]) / 2) > .05))
  for (const m of [C, A, B, A, C]) {
    const points = s.curPts.slice(), face = {...s.curFace}, weights = s.weights.slice()
    setMorph3D(s, m); stepMorph3D(s, 0)
    assert.equal(s.morphT, 0)
    assert.deepEqual(s.fromPts, points); assert.deepEqual(s.curPts, points)
    assert.deepEqual(s.curFace, face); assert.deepEqual(s.fromFace, face); assert.deepEqual(s.weights, weights)
    stepMorph3D(s, .14)
    assert.ok(s.curPts.every(Number.isFinite))
    for (let j = 3; j < s.curPts.length; j += 6) near(Math.hypot(s.curPts[j], s.curPts[j+1], s.curPts[j+2]), 1)
  }
  stepMorph3D(s, 0, true)
  assert.equal(s.morphT, 1)
  assert.deepEqual(s.curPts, repertoire.points(C.id)); assert.deepEqual(s.curFace, C.faceAnchor)
  assert.deepEqual(repertoire.points(A.id), original)
})

test('all six gaits animate independently and come to exact rest in reduced motion', () => {
  const positions = new Set()
  for (const gait of LOCOMOTIONS) {
    const sample = p => deformPoint3D(.72, -.52, .38, computeBodyPose3D(p, gait))
    const a = sample(motion), b = sample({...motion, time: 3.25})
    assert.notDeepEqual(a, b)
    positions.add(JSON.stringify(a))
    assert.deepEqual(sample({...motion, calm: true}), {x: .72, y: -.52, z: .38})
    const pose = computeBodyPose3D({...motion, vx: 1500, vy: -1500}, gait)
    assert.ok(Math.abs(pose.yaw) <= .65 && Math.abs(pose.pitch) <= .38 && Math.abs(pose.roll) <= .28)
    near(pose.radial * pose.radial * pose.stretch, 1)
    computeBodyPose3D({...motion, dt: .05, stare: true}, gait, pose)
    assert.ok(pose.yaw > 0 && pose.yaw < .65)
    computeBodyPose3D({...motion, calm: true}, gait, pose)
    assert.equal(pose.yaw, 0)
  }
  assert.equal(positions.size, 6)
})

test('projected anchors match a coincident surface vertex under perspective, banking and squash', () => {
  for (const gait of LOCOMOTIONS) {
    const entry = repertoire.list().find(e => e.locomotion === gait)
    const f = entry.faceAnchor, pts = repertoire.points(entry.id).slice()
    pts.set([f.x, f.y, f.z])
    const {face, cells, pose} = projectModel3DToCells(pts, f, gait, 200, {...motion, count: 768})
    assert.equal(cells.length, 768 * 3)
    near(face.x, cells[0], .00002); near(face.y, cells[1], .00002)
    near(face.roll, -pose.roll); near(face.yaw, pose.yaw)
    const q = deformPoint3D(f.x, f.y, f.z, pose)
    near(face.z, q.z); near(face.x, q.x * 340 / (3.4 - q.z)); near(face.y, -q.y * 340 / (3.4 - q.z))
  }
})

function browser(t) {
  const labels = [], angles = [], centers = [], nodes = new Map()
  let images = 0, strokes = 0, curves = 0, frame, now = performance.now()
  const context = new Proxy({
    createRadialGradient: () => ({addColorStop() {}}),
    fillText(text) { labels.push(text) }, strokeText() { strokes++ }, drawImage() { images++ },
    rotate(r) { angles.push(r) }, translate(x, y) { centers.push([x,y]) }, bezierCurveTo() { curves++ },
  }, {get(target, k) { return target[k] ?? (() => {}) }})
  const doc = {createElement() {
    return {
      style: {}, dataset: {}, children: [], classList: {toggle() {}, add() {}, remove() {}, contains() { return false }},
      set id(v) { nodes.set(v, this) }, setAttribute() {}, getContext: () => context, addEventListener() {},
      get firstChild() { return this.children[0] }, get lastChild() { return this.children.at(-1) },
      append(...children) { this.children.push(...children) }, replaceChildren(...children) { this.children = children },
      focus() { doc.activeElement = this; this.onfocus?.() },
    }
  }}
  doc.body = doc.createElement(); doc.head = doc.createElement()
  const globals = {document: doc, innerWidth: 1280, innerHeight: 720, getComputedStyle: () => ({}),
    location: {protocol: 'file:'}, requestAnimationFrame: fn => { frame = fn }, addEventListener() {}, matchMedia: () => ({matches: false})}
  for (const [key, value] of Object.entries(globals)) {
    const prev = Object.getOwnPropertyDescriptor(globalThis, key)
    Object.defineProperty(globalThis, key, {configurable: true, value})
    t.after(() => { if (prev) Object.defineProperty(globalThis, key, prev); else delete globalThis[key] })
  }
  return {canvas: doc.createElement(), labels, angles, centers, get images() { return images }, get curves() { return curves },
    get glyphs() { return images + strokes + labels.length },
    click(id) { nodes.get('do-' + id).onclick({detail: 0}) },
    tick(frames = 1) { for (let i = 0; i < frames; i++) frame(now += 50) }}
}

test('one canvas swims between 2D and 3D shapes, draws only live text on the head and respects Symbols off', t => {
  const ui = browser(t), body = createGenieBody({canvas: ui.canvas})
  const p = {...motion, x: 200, y: 100, scale: 1, sx: 1, sy: 1, text: '(-_-)'}
  const s = model3DShape(A, 200)
  s.rows = ['wrong']
  body.become(blobShape(180, 2)); body.draw(.02, p)
  body.become(s); body.draw(.4, p)
  assert.equal(ui.labels.at(-1), p.text); assert.ok(ui.images > 1024)
  near(ui.angles.at(-1), s.face.roll)
  near(ui.centers.at(-1)[0], p.x + s.face.x); near(ui.centers.at(-1)[1], p.y + s.face.y)
  const b = model3DShape(B, 200)
  body.become(b); body.draw(0, p)
  assert.deepEqual(b.cells, s.cells)
  body.draw(.2, {...p, text: ':O'})
  assert.notDeepEqual(b.cells, s.cells); assert.equal(ui.labels.at(-1), ':O')
  const prop = model3DShape(C, 200), interrupted = model3DShape(A, 200)
  body.become(prop); body.draw(.7, p)
  body.become(interrupted); body.draw(0, p)
  assert.deepEqual(interrupted.cells, prop.cells, 'stir does not teleport a bouncing prop')
  body.setSymbolsEnabled(false)
  const before = ui.glyphs
  for (const shape of [model3DShape(C, 200), windowShape(350, 210, 'wire', 7), ringShape({rings: [[82,92]], tall: 100}, 2), formShape(FORMS[0], 180), blobShape(200, 3)]) {
    body.become(shape); body.draw(.04, {...p, act: 'genie-juggling'})
  }
  assert.equal(ui.glyphs, before); assert.ok(ui.curves > 5)
})

const companion = (t, where = 'tree', still = () => false) => {
  const g = createGenie({place: where, rng: () => .1, still, menu: {title: 'Here', own: () => [], stop() {}},
    rect: () => ({left: 10, top: 40, width: 340, height: 400})})
  g.setChat('news'); t.after(() => g.dispose())
  return g
}

test('real ring actions preview and cycle every category, stay open, then restore the held model', t => {
  const ui = browser(t), g = companion(t)
  g.openRing(); ui.click('forms3d')
  assert.deepEqual(g.ring.path, ['forms3d'])
  for (const cat of CATEGORIES) {
    ui.click('form3d-' + cat)
    assert.equal(g.currentModel3D.category, cat)
    const first = g.currentModel3D
    ui.click('form3d-' + cat); assert.notEqual(g.currentModel3D, first)
    assert.equal(g.ring.open, true)
  }
  ui.tick(10)
  assert.ok(ui.angles.length)
  ui.click('form3d-blob'); assert.equal(g.currentModel3D, null)
  ui.click('form3d-random'); const first = g.currentModel3D
  ui.click('form3d-next'); const held = g.currentModel3D
  assert.notEqual(first, held)
  g.ring.close(); g.open('work'); ui.tick(12); g.open(null); ui.tick(12)
  g.react('travel', {form: 'genie-as-zeus'}); ui.tick(120)
  assert.equal(g.currentModel3D, held); assert.equal(g.act, null)
  g.clearMorph(); assert.equal(g.currentModel3D, null)
})

test('all three shared menus and standalone World Tree expose bounded sections and a complete unique cycle', t => {
  browser(t); const g = companion(t)
  const registry = createBlobMenuRegistry({genie: g, act: {}, get: () => ({level: 'tree'})})
  const versions = [registry.page('genie').groups[0].items]
  for (const from of ['home','tree','arena']) versions.push(createMenu({from, title: 'Here', genie: g, own: () => []})())
  for (const root of versions) {
    const items = root.find(i => i.label === '3D Forms').items()
    assert.ok(root.length <= 14 && items.length === 10)
    assert.equal(new Set(items.map(i => i.id)).size, 10)
    assert.ok(items.every(i => i.stay))
    assert.deepEqual(items.slice(3).map(i => i.label), ['Gods','Walkers','Monsters','Coaches','Foes','Props','Items'])
    for (const cat of CATEGORIES) {
      const all = repertoire.byCategory(cat), seen = new Set()
      const button = findItem(items, 'form3d-' + cat)
      for (let i = 0; i < all.length; i++) seen.add(button.run().id)
      assert.deepEqual(seen, new Set(all.map(e => e.id)))
    }
  }
})

test('held, temporary, idle, reaction and reduced-motion lifetimes stay distinct', t => {
  const ui = browser(t)
  let calm = true
  const g = companion(t, 'tree', () => calm)
  ui.tick(190); assert.equal(g.currentModel3D, null)
  g.morphTo(A.id); ui.tick(2); const count = ui.images
  assert.equal(g.morphTo('absent'), null); assert.equal(g.currentModel3D, A)
  g.morphTo(B.id); ui.tick(); assert.ok(ui.images > count)
  assert.equal(g.morphRandom('unknown'), null)
  for (let i = 0; i < 10; i++) {
    const old = g.currentModel3D
    assert.notEqual(g.morphRandom('god'), old)
  }
  g.clearMorph(); calm = false; ui.tick(); g.brain.activity()
  g.react('travel', {form: 'genie-as-zeus'})
  assert.equal(g.currentModel3D, A)
  ui.tick(90); assert.equal(g.currentModel3D, null)
  g.morphTo(B.id, {hold: false}); ui.tick(90)
  assert.equal(g.currentModel3D, null)
  g.brain.activity(); ui.tick(190)
  assert.ok(g.currentModel3D)
})

test('room clock drives cloud entry, interrupted morphs, transformed face, reusable bounds and GPU pools', t => {
  browser(t)
  for (const lean of [false, true]) {
    const cloud = createGenieCloud(THREE, {lean}), [motes, face] = cloud.root.children
    const point = new THREE.Vector3(), anchor = {x: 1, y: 2, z: 3}, n = lean ? 128 : 256
    const matrix = motes.instanceMatrix.array, colors = motes.instanceColor.array
    const update = (model3D, morphT) => cloud.update({visible: true, anchor, t: motion.time, ...motion, model3D, morphT, text: ':O'})
    update(null); const orbit = matrix.slice()
    update(A, 0); assert.deepEqual(matrix, orbit)
    update(A, 1); assert.equal(motes.count, n); assert.equal(cloud.faceText, ':O')
    assert.equal(face.material.transparent, false); assert.equal(face.material.alphaTest, .45)
    assert.equal(face.material.blending, THREE.NormalBlending)
    const f = A.faceAnchor, q = deformPoint3D(f.x, f.y, f.z, computeBodyPose3D(motion, A.locomotion))
    near(face.position.x, anchor.x + q.x); near(face.position.y, anchor.y + 1.23 + q.y); near(face.position.z, anchor.z + q.z)
    const before = matrix.slice()
    update(B, .38); assert.notDeepEqual(matrix, before)
    const mid = matrix.slice(), head = face.position.clone()
    update(C, 0); assert.deepEqual(matrix, mid); assert.deepEqual(face.position, head)
    update(C, 1); assert.ok(matrix.every(Number.isFinite)); assert.ok(colors.every(Number.isFinite))
    const it = cloud.outline(point), pair = it.next().value
    let i = 0
    for (const [v, r] of cloud.outline(point)) {
      assert.ok(r > 0 && Number.isFinite(r))
      if (i < n) { near(v.x, matrix[16*i+12]); near(v.y, matrix[16*i+13]); near(v.z, matrix[16*i+14]) }
      else assert.deepEqual(v, face.position)
      i++
    }
    assert.equal(i, n + 1)
    cloud.setModel3D(A)
    for (let j = 0; j < 35; j++) cloud.update({visible: true, t: 1.3 + j / 50})
    assert.equal(cloud.outline(point), it); assert.equal(it.next().value, pair)
    assert.equal(motes.instanceMatrix.array, matrix); assert.equal(motes.instanceColor.array, colors)
    cloud.update({visible: true, t: 4, reduced: true}); const still = matrix.slice()
    cloud.update({visible: true, t: 14, breathe: 0}); assert.deepEqual(matrix, still)
    cloud.setModel3D(null); cloud.update({visible: true})
    assert.equal(motes.count, lean ? 18 : CLOUD_POOL)
    cloud.dispose(); cloud.dispose()
    assert.equal([...cloud.outline(point)].length, 0)
  }
})

test('Home Room selection feeds its cloud and leaves the split effect available', t => {
  const ui = browser(t)
  const g = companion(t, 'home'), cloud = createGenieCloud(THREE)
  g.morphTo(A.id); g.face.flash('love'); ui.tick()
  cloud.update({visible: true, t: 1})
  assert.equal(cloud.faceText, ':3')
  assert.equal(cloud.root.children[0].count, POINT_COUNT)
  cloud.update({visible: true, splitting: true})
  assert.equal(cloud.faceText, 'B^{')
  assert.equal(cloud.root.children[0].count, CLOUD_POOL)
  g.clearMorph(); cloud.update({visible: true})
  assert.equal(cloud.root.children[0].count, CLOUD_POOL)
  cloud.dispose()
})

test('new Object3D, GLB bytes and prepared entries join the live repertoire immediately', t => {
  browser(t); const g = companion(t)
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshBasicMaterial())
  const bytes = readFileSync(new URL('../arena/bodies/toy-anchor.glb', import.meta.url))
  for (const [input, id] of [[mesh,'custom-box'], [bytes,'custom-glb'], [C,'custom-entry']]) {
    const entry = g.registerModel3D(input, {id})
    assert.equal(g.morphTo(id), entry)
    assert.equal(g.repertoire.points(id).length, POINT_COUNT * 6)
  }
  mesh.geometry.dispose(); mesh.material.dispose()
})
