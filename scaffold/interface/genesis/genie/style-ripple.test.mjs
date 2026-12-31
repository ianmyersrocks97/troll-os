import test from 'node:test'
import assert from 'node:assert/strict'
import {registerHooks} from 'node:module'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {RIPPLE_DURATION, RIPPLE_GLYPHS, maxRippleRadius, createStyleRippleState, paintRippleFrontier, createScreenRippleOverlay, RIPPLE_MOTIFS, rippleMotifFor} from './style-ripple.mjs'
import {TRACK_A_STYLES as worlds, TRACK_B_SKINS as skins, MORPH_ENTITIES as inks, createPantheonStyleController} from './pantheon-styles.mjs'
import {worldStyle} from './pantheon-world.mjs'
import {GAME_LOOKS} from '../arena/materials/lbf-looks.mjs'
import {homeForm, repertoire} from './morph3d.mjs'
import {blobShape, model3DShape, ringShape, windowShape, createGenieBody} from './body.mjs'
import {createGenieCloud} from '../spatial/genie-cloud.mjs'
import {createPress} from '../spatial/ink.mjs'

const three = pathToFileURL(join(dirname(cityRequire.resolve('three')), 'three.module.js')).href
const THREE = await import(three)
// The page builds call three.js "spatial-three"; so does this one import.
const hooks = registerHooks({resolve: (name, context, next) => name === 'spatial-three' ? {url: three, shortCircuit: true} : next(name, context)})
const {createPost, RIPPLE_FRAGMENT} = await import('../arena/post.mjs')
hooks.deregister()

const swap = (t, key, value) => {
  const old = Object.getOwnPropertyDescriptor(globalThis, key)
  Object.defineProperty(globalThis, key, {value, configurable: true, writable: true})
  t.after(() => { if (old) Object.defineProperty(globalThis, key, old); else delete globalThis[key] })
}
/** A canvas that counts what is drawn on it. A picture made with it knows the colours it was drawn in. */
function fakeCanvas(log = {}) {
  Object.assign(log, {text: 0, images: 0, strokes: 0, from: new Map(), calls: 0})
  const node = {width: 0, height: 0, style: {}, dataset: {}, colours: new Set(), log, setAttribute() {}, append() {}, remove() { node.gone = true }}
  const own = {
    fillText() { log.text++ }, strokeText() { log.text++ }, stroke() { log.strokes++ },
    drawImage(image, ...at) { log.images++; assert.ok(at.every(Number.isFinite)); log.from.set(image, (log.from.get(image) ?? 0) + 1) },
    createRadialGradient: () => ({addColorStop() {}}),
    getImageData: (x, y, w, h) => ({data: new Uint8ClampedArray(w * h * 4).fill(255)}),
    createImageData: (w, h) => ({data: new Uint8ClampedArray(w * h * 4)}),
  }
  const ctx = new Proxy(own, {
    get: (o, k) => k === 'canvas' ? node : o[k] ?? (() => { log.calls++ }),
    set: (o, k, v) => { if (k === 'fillStyle') node.colours.add(v); o[k] = v; return true },
  })
  node.getContext = () => ctx
  return node
}
const clear = log => { log.text = log.images = log.strokes = log.calls = 0; log.from.clear() }

// ---------------------------------------------------------------- the motifs
const MEMBERS = {
  ascii: 'default ascii engraved ascii_matrix ascii_mosaic swiss_mono cursor_wireframe', cel_ink: 'cel_ink_outline neobrutalism magnetic_ferrofluid anime_cel printed_comic linocut',
  crt_scan: 'crt_phosphor orbit_radial oscilloscope_mercury', bayer_dots: 'bayer_halftone dos_tui encrypted_ascii_swarm', origami_fold: 'torn_paper system_classic origami_folder paper_cutout cardboard',
  ps1_poly: 'ps1_psx nes_8bit low_poly_glitch_blob', toy_blocks: 'toy_block_voxel win98 snapping_block_swarm toy_bricks mosaic_tiles stained_glass', clay_sculpt: 'stopmotion_miniature blueprint_tech stepped_clay clay felt',
  depth_pixel: 'depth_pixelization broadcast_tally chroma_key_gel soft_pixel', watercolor_wash: 'watercolor tufte_print bleeding_ink_wash wax_crayon', ink_hatch: 'ink_crosshatch aero_ledger graphite_dust graphite crosshatch_ink',
  gouache_dab: 'gouache_oil eink_parchment living_paint_dab gouache kuwahara_oil', knit_yarn: 'multi_gauge_knit highvis_industrial braided_cord knit cross_stitch burlap corduroy embroidery crochet', clean_light: 'original',
}
const styled = Object.keys(MEMBERS).map(id => MEMBERS[id].split(' ')[0])      // one style for each motif

test('all 13 worlds, 13 skins, 13 bodies and 27 looks have the motif written down for them', () => {
  assert.deepEqual(RIPPLE_MOTIFS.map(m => m.id), Object.keys(MEMBERS))
  RIPPLE_MOTIFS.forEach((m, i) => { assert.equal(m.index, i); assert.ok(m.label && m.colors.length === 4 && [...m.colors, m.glow].every(c => /^#[0-9a-f]{6}$/.test(c)), m.id) })
  const listed = new Map(Object.entries(MEMBERS).flatMap(([id, list]) => list.split(' ').map(style => [style, id])))
  assert.deepEqual([worlds.length, skins.length, inks.length, GAME_LOOKS.length], [13, 13, 13, 27])
  for (const style of [...worlds, ...skins, ...inks, ...GAME_LOOKS]) {
    assert.ok(listed.has(style.id), style.id + ' is not on the list')
    assert.equal(rippleMotifFor(style.id).id, listed.get(style.id)); assert.equal(rippleMotifFor(style), rippleMotifFor(style.id))
  }
  for (const w of worlds) assert.equal(rippleMotifFor(w.id), rippleMotifFor(w.lookId), w.id + ' and the look it is drawn with')
  for (const none of ['default', undefined, null, '', 'no such style']) assert.equal(rippleMotifFor(none).id, 'ascii')
})

test('the old style leads, the new one follows; the way back swaps the two', () => {
  const s = createStyleRippleState(), ids = [...new Set([...worlds, ...skins, ...inks, ...GAME_LOOKS].map(x => x.id)), 'default']
  const play = (a, b) => { s.trigger(a, b); return [s.fromMotif.id, s.toMotif.id] }
  assert.deepEqual(play('neobrutalism', 'torn_paper'), ['cel_ink', 'origami_fold'])
  assert.deepEqual(play('torn_paper', 'neobrutalism'), ['origami_fold', 'cel_ink'])
  for (const a of ids) for (const b of ids) if (a !== b) assert.deepEqual(play(a, b), play(b, a).reverse())

  for (const [width, height] of [[1280, 720], [390, 844], [1, 1]]) {
    s.trigger('knit', 'crt_phosphor', {width, height})
    const gaps = [], lag = []; let last = 0, t = 0, waiting = []
    while (s.step(1 / 120)) {
      t += 1 / 120
      assert.ok(s.outRadius >= s.inRadius && s.inRadius > last); last = s.inRadius
      if (s.outRadius < s.maxRadius) { assert.ok(s.outRadius > s.inRadius); if (t > .3) gaps.push(s.outRadius - s.inRadius) }
      waiting.push([s.outRadius, t]); while (waiting.length && waiting[0][0] <= s.inRadius) { const [, at] = waiting.shift(); if (t < .7) lag.push(t - at) }
    }
    assert.ok(gaps.every(g => g > .07 && g < .2), Math.min(...gaps) + ' ' + Math.max(...gaps))
    assert.ok(Math.max(...lag) > .1 && Math.max(...lag) < .3, 'behind by ' + Math.max(...lag))
    assert.ok(t <= 1.6); assert.deepEqual([s.outRadius, s.inRadius, s.radius, s.radius1, s.radius2, s.echo1Radius], Array(6).fill(s.maxRadius))
  }
})

// ---------------------------------------------------------------- the state
test('the circle grows without a pause from the middle past every corner, slower towards the end', () => {
  assert.ok(RIPPLE_DURATION >= 1.4 && RIPPLE_DURATION <= 1.6)
  assert.ok(new Set(RIPPLE_GLYPHS).size >= 12)
  for (const [width, height] of [[1280, 720], [390, 844], [800, 800]]) {
    const s = createStyleRippleState(), corner = Math.hypot(.5 * width / height, .5)
    assert.equal(s.active, false); assert.equal(s.step(.1), false)
    assert.ok(maxRippleRadius(width, height) > corner)
    assert.equal(s.trigger('a', 'b', {width, height}), true)
    assert.equal(s.radius, 0)
    let last = 0, seconds = 0; const grown = []
    while (s.step(1 / 60)) { assert.ok(s.radius > last); grown.push(s.radius - last); last = s.radius; seconds += 1 / 60 }
    assert.ok(Math.abs(seconds - RIPPLE_DURATION) < .1, seconds)
    assert.ok(last > corner, 'the seam has left the picture before it ends')
    assert.ok(grown[0] > grown.at(-1) * 4, 'ease-out')
    assert.equal(s.radius, s.maxRadius); assert.equal(s.progress, 1); assert.equal(s.toId, 'b')
  }
})

test('the mask is new inside, old outside, round on any screen, with the seam and two weaker echoes', () => {
  for (const [width, height] of [[1280, 720], [390, 844]]) {
    const s = createStyleRippleState()
    s.trigger('a', 'b', {width, height})
    assert.equal(s.sampleMask(.5, .5).mixNew, 0, 'all old before the first step')
    for (let i = 0; i < 12; i++) s.step(1 / 60)
    const at = d => s.sampleMask(.5, .5 + d), across = d => s.sampleMask(.5 + d / s.aspect, .5)
    assert.equal(at(0).mixNew, 1); assert.equal(at(s.radius - .05).mixNew, 1)
    assert.equal(at(s.radius + .05).mixNew, 0); assert.equal(s.sampleMask(0, 0).mixNew, 0)
    assert.ok(Math.abs(at(s.radius).mixNew - .5) < 1e-6, 'a soft seam')
    for (const d of [.05, s.radius, s.echo1Radius]) for (const k of ['mixNew', 'ringGlow', 'echoGlow']) assert.ok(Math.abs(at(d)[k] - across(d)[k]) < 1e-9)
    assert.ok(s.echo1Radius > s.radius && s.echo2Radius > s.echo1Radius)
    assert.ok(at(s.radius).ringGlow > .99 && at(0).ringGlow < .01)
    const first = at(s.echo1Radius).echoGlow, second = at(s.echo2Radius).echoGlow, between = at((s.echo1Radius + s.echo2Radius) / 2).echoGlow
    assert.ok(first > second && second > between * 2, `${first} ${second} ${between}`)
    s.finish()
    for (const d of [0, .3, .7]) assert.deepEqual({...at(d), dist: 0}, {mixNew: 1, ringGlow: 0, echoGlow: 0, dist: 0})
  }
})

test('a second change halfway starts again from the middle; calm and unchanged styles never move', () => {
  const s = createStyleRippleState()
  s.trigger('a', 'b'); s.step(.4)
  const was = s.radius, seed = s.seed
  assert.ok(was > .3)
  assert.equal(s.trigger('b', 'c'), true)
  assert.deepEqual([s.fromId, s.toId, s.radius, s.elapsed, s.active], ['b', 'c', 0, 0, true])
  assert.notEqual(s.seed, seed)
  s.step(.1); assert.ok(s.radius > 0 && s.radius < was)
  assert.equal(s.step(.01, {calm: true}), false, 'calm chosen meanwhile')
  assert.equal(s.sampleMask(0, 0).mixNew, 1)
  for (const args of [['c', 'd', {calm: true}], ['d', 'd']]) {
    assert.equal(s.trigger(...args), false)
    assert.equal(s.active, false); assert.equal(s.toId, 'd'); assert.equal(s.sampleMask(0, 0).mixNew, 1)
  }
})

test('each wave is drawn in its own motif, bounded, and without symbols not one of the 14 writes or stamps', t => {
  const log = {}, ctx = fakeCanvas(log).getContext(), s = createStyleRippleState(), total = () => log.text + log.images + log.strokes + log.calls
  paintRippleFrontier(ctx, s, 1280, 720); assert.equal(total(), 0, 'nothing at rest')
  s.trigger('ascii', 'engraved'); s.step(.25); paintRippleFrontier(ctx, s, 1280, 720)
  assert.ok(log.text > 200, 'dense without a page too: written as text')

  let made = 0
  swap(t, 'document', {createElement: () => { made++; return fakeCanvas() }})
  /** Every colour that a wave is stroked or filled in. */
  const look = (from, to, symbolsEnabled, seconds = .5) => {
    const used = new Set(), own = {beginPath() {}, fill() { used.add(own.fillStyle) }, stroke() { used.add(own.strokeStyle); assert.ok(own.lineWidth > 0) }, drawImage() { own.images++ }, fillText() { own.text++ }, strokeText() { own.text++ }, images: 0, text: 0, calls: 0}
    const spy = new Proxy(own, {get: (o, k) => o[k] ?? ((...at) => { o.calls++; assert.ok(at.every(v => typeof v === 'boolean' || Number.isFinite(v)), String(k)); if (k === 'arc') assert.ok(at[2] >= 0) }), set: (o, k, v) => { o[k] = v; return true }})
    const w = createStyleRippleState(); w.trigger(from, to); for (let i = 0; i < seconds * 60; i++) w.step(1 / 60)
    paintRippleFrontier(spy, w, 1280, 720, {symbolsEnabled})
    return Object.assign(own, {used})
  }
  const bold = [3, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]                    // a pigment that only this motif uses
  styled.forEach((id, i) => {
    const other = styled[(i + 5) % 14]
    for (const seconds of [.017, .1, .5, 1.2]) for (const on of [true, false]) for (const [from, to] of [[id, other], [other, id]]) {
      const drawn = look(from, to, on, seconds)
      if (!on) assert.equal(drawn.text + drawn.images, 0, id)
      assert.ok(drawn.calls > 0 && drawn.calls < 16000, `${id}: ${drawn.calls} calls`)
    }
    const drawn = look(id, other, false); assert.ok(drawn.used.has(RIPPLE_MOTIFS[i].colors[bold[i]]) && drawn.used.has(RIPPLE_MOTIFS[(i + 5) % 14].colors[bold[(i + 5) % 14]]), id)
  })
  made = 0; look('ascii', 'knit', false); assert.equal(made, 0, 'not even a sheet')

  s.trigger('ascii', 'swiss_mono'); s.step(.25)
  clear(log); paintRippleFrontier(ctx, s, 1280, 720)
  assert.equal(log.text, 0, 'each symbol is drawn once, then stamped'); assert.ok(log.images > 100); assert.equal(log.from.size, 1)
  const sheets = [...log.from.keys()]
  s.step(.1); clear(log); paintRippleFrontier(ctx, s, 1280, 720)
  assert.ok([...log.from.keys()].every(c => sheets.includes(c)), 'and kept')

  // The symbol in one place over two seconds, sampled at 120 Hz.
  const slow = createStyleRippleState({duration: 60}), seen = []
  let here = null
  const spy = new Proxy({drawImage: (_, sx) => { here ??= sx }}, {get: (o, k) => o[k] ?? (() => {}), set: () => true})
  slow.trigger('a', 'b')
  for (let i = 0; i < 240; i++) { slow.step(1 / 120); here = null; paintRippleFrontier(spy, slow, 1280, 720); if (here !== null) seen.push(here) }
  const changes = seen.filter((v, i) => i && v !== seen[i - 1]).length
  assert.ok(changes > 0 && changes <= 6, changes + ' changes in 2 s')
})

// ---------------------------------------------------------------- Trollie
const pose = {x: 300, y: 260, scale: 1, sx: 1, sy: 1, look: [.2, .1], mouse: null, text: ':)'}
const shapes = () => ({blob: blobShape(160, 1), window: windowShape(240, 300, 'shop', 7), ring: ringShape({rings: [[88, 96]], tall: 125}, 2),
  zeus: model3DShape(repertoire.get('zeus'), 170), dragon: model3DShape(repertoire.get('coach-dragon'), 170)})
const wearing = (log, ink) => [...log.from].filter(([c]) => ink.shades.every(s => c.colours.has(s)) && c.colours.size <= 6).reduce((n, [, k]) => n + k, 0)

test('any two of the 13 bodies meet inside him: both drawn halfway, a flared seam, then only the new one', t => {
  swap(t, 'document', {createElement: () => fakeCanvas()})
  const all = shapes()
  for (const [name, shape] of Object.entries(all)) {
    const log = {}, canvas = fakeCanvas(log), body = createGenieBody({canvas, lean: true})
    body.setStyle(inks[0]); body.become(shape); body.draw(.6, pose)
    for (let i = 0; i < inks.length; i++) {
      const from = inks[i], to = inks[(i + 1) % inks.length]
      assert.equal(body.rippling, false)
      body.setStyle(to)
      assert.equal(body.style, to); assert.equal(body.rippling, true)
      let both = 0, ring = 0
      for (let k = 0; k < 12; k++) {
        clear(log); body.draw(1 / 30, pose)
        const a = wearing(log, from), b = wearing(log, to)
        if (a > 20 && b > 20) both++
        if (log.strokes >= 4) ring++
      }
      assert.ok(both >= 3, `${name}: ${from.id} and ${to.id} together in ${both} frames`)
      assert.ok(ring >= 10, `${name}: ring in ${ring} frames`)
      for (let k = 0; k < 30; k++) body.draw(.05, pose)
      clear(log); body.draw(.2, pose)
      assert.equal(body.rippling, false)
      assert.equal(wearing(log, from), 0, `${name}: nothing left of ${from.id}`)
      assert.ok(wearing(log, to) > 100); assert.equal(log.from.size, 1)
    }
  }
})

test('a third body halfway through keeps the first two around it; calm is there at once', t => {
  swap(t, 'document', {createElement: () => fakeCanvas()})
  let calm = false
  const log = {}, body = createGenieBody({canvas: fakeCanvas(log), lean: true, calm: () => calm}), [a, b, c, d] = inks
  body.setStyle(a); body.become(model3DShape(repertoire.get('zeus'), 170)); body.draw(.6, pose)
  body.setStyle(b); for (let k = 0; k < 8; k++) body.draw(1 / 30, pose)
  body.setStyle(c)
  let three = 0
  for (let k = 0; k < 8; k++) { clear(log); body.draw(1 / 30, pose); if ([a, b, c].every(i => wearing(log, i) > 5)) three++ }
  assert.ok(three > 0)
  calm = true; body.setStyle(d); clear(log); body.draw(.02, pose)
  assert.equal(body.rippling, false)
  assert.ok(wearing(log, d) > 100); assert.equal(log.from.size, 1, 'no old body and no ring')
})

test('without symbols the wave writes no text and stamps no picture, in every shape', t => {
  const made = []
  swap(t, 'document', {createElement: () => { const c = fakeCanvas(); made.push(c); return c }})
  for (const shape of Object.values(shapes())) {
    const log = {}, body = createGenieBody({canvas: fakeCanvas(log), lean: true})
    body.setSymbolsEnabled(false); body.setStyle(inks[0]); body.become(shape); body.draw(.6, pose)
    for (const ink of [...inks.slice(1), inks[0]]) {
      body.setStyle(ink)
      clear(log); for (let k = 0; k < 6; k++) body.draw(1 / 30, pose)
      assert.equal(log.text + log.images, 0); assert.ok(body.rippling && log.strokes > 0)
    }
  }
  assert.equal(made.length, 0, 'not even an atlas')
})

// ---------------------------------------------------------------- the 3D cloud
test('the cloud turns mote by mote from his middle outwards, in the same GPU buffers and without a new object', t => {
  let allocations = 0
  const tracked = {...THREE}
  for (const key of ['Vector2', 'Vector3', 'Matrix4', 'Color', 'Quaternion', 'MeshBasicMaterial', 'BoxGeometry', 'OctahedronGeometry', 'InstancedMesh', 'CanvasTexture'])
    tracked[key] = class extends THREE[key] { constructor(...args) { super(...args); allocations++ } }
  swap(t, 'document', {createElement: () => fakeCanvas()})
  const old = homeForm.style, cloud = createGenieCloud(tracked), motes = cloud.root.children[0], point = new THREE.Vector3()
  t.after(() => { cloud.dispose(); homeForm.style = old })
  const matrices = motes.instanceMatrix.array, colours = motes.instanceColor.array, outline = cloud.outline(point), count = allocations
  const rgb = hex => { const c = new THREE.Color(hex); return [c.r, c.g, c.b].map(v => Math.fround(v).toFixed(4)).join() }
  const of = ink => new Set(ink.palette.map(rgb))
  const frame = {visible: true, t: 0, breathe: 1, text: ':)'}
  const step = (seconds = 1 / 30) => { frame.t += seconds; cloud.update(frame) }
  const tally = (from, to) => {
    const A = of(from), B = of(to), out = {from: [], to: [], lead: [], trail: []}, lead = rgb(rippleMotifFor(from).glow), trail = rgb(rippleMotifFor(to).glow)
    for (let i = 0; i < motes.count; i++) {
      const c = [0, 1, 2].map(k => colours[i * 3 + k].toFixed(4)).join(), at = i * 16 + 12
      const far = Math.hypot(matrices[at] - frame.at[0], matrices[at + 1] - frame.at[1], matrices[at + 2] - frame.at[2])
      if (c === lead) out.lead.push(far); else if (c === trail) out.trail.push(far); else if (B.has(c) && !A.has(c)) out.to.push(far); else if (A.has(c) && !B.has(c)) out.from.push(far)
    }
    return out
  }
  frame.anchor = {x: 0, y: 0, z: 0}; frame.at = [0, 1.23, 0]
  let led = 0
  const mean = list => list.reduce((s, v) => s + v, 0) / list.length
  for (const model3D of [null, repertoire.get('zeus'), repertoire.get('coach-dragon')]) {
    frame.model3D = model3D; frame.entityStyle = inks[0].id
    step(); for (let k = 0; k < 60; k++) step()
    assert.equal(cloud.ripple.active, false)
    for (let i = 0; i < inks.length; i++) {
      const from = inks[i], to = inks[(i + 1) % inks.length]
      frame.entityStyle = to.id
      let mixed = 0, lead = 0, trail = 0, outward = 0
      step(0)
      assert.equal(cloud.entityStyle, to); assert.equal(cloud.ripple.active, true)
      for (let k = 0; k < 14; k++) {
        step()
        const n = tally(from, to)
        lead += n.lead.length; trail += n.trail.length
        if (n.lead.length > 2 && n.trail.length > 2) { led++; assert.ok(mean(n.lead) > mean(n.trail), 'the old style runs ahead') }
        if (n.from.length > 2 && n.to.length > 2) { mixed++; if (mean(n.to) < mean(n.from)) outward++ }
      }
      assert.ok(mixed > 0 && outward === mixed, `${from.id} > ${to.id}: ${outward} of ${mixed} mixed frames run outwards`)
      assert.ok(lead > 0 && trail > 0, `${from.id} > ${to.id}: lit ${lead} and ${trail}`)
      for (let k = 0; k < 40; k++) step()
      const end = tally(from, to)
      assert.equal(cloud.ripple.active, false); assert.equal(end.from.length + end.lead.length + end.trail.length, 0)
    }
  }
  assert.ok(led > 30)
  assert.equal(allocations, count)
  assert.equal(motes.instanceMatrix.array, matrices); assert.equal(motes.instanceColor.array, colours); assert.equal(cloud.outline(point), outline)
  cloud.root.traverse(n => { if (n.material) { assert.equal(n.material.blending, THREE.NormalBlending); assert.equal(n.material.transparent, false) } })
  frame.calm = true; frame.entityStyle = inks[3].id; step()
  assert.equal(cloud.ripple.active, false); assert.equal(tally(inks[0], inks[3]).lead.length + tally(inks[0], inks[3]).trail.length, 0)
})

// ---------------------------------------------------------------- the page
test('the shell, the world and a preset ask for a wave; a restored, repeated or unknown style does not', () => {
  const asked = [], done = [], saved = new Map(), storage = {getItem: k => saved.get(k), setItem: (k, v) => saved.set(k, v), removeItem: k => saved.delete(k)}
  const options = {storage, doc: null, onTrackA: a => done.push(a?.id ?? 'default'), onTrackB: b => done.push(b?.id ?? 'default'),
    swap(layer, paint, fromId, toId) { asked.push([layer, fromId, toId]); const n = done.length; paint(); assert.equal(done.length, n + 1) }}
  const c = createPantheonStyleController(options)
  for (let i = 0; i < 13; i++) { c.nextTrackA(); c.nextTrackB() }
  assert.deepEqual(asked.filter(a => a[0] === 'trackA').map(a => a[2]), worlds.map(w => w.id))
  assert.deepEqual(asked.filter(a => a[0] === 'trackB').map(a => a[2]), skins.map(s => s.id))
  assert.ok(asked.every(([, from, to]) => from !== to))
  asked.length = 0; c.applyPreset('LOR'); assert.deepEqual(asked.map(a => a[0]).sort(), ['trackA', 'trackB'])
  asked.length = 0; c.applyPreset('LOR'); c.setTrackB('no such skin'); assert.equal(asked.length, 0)
  done.length = 0; createPantheonStyleController(options)
  assert.equal(asked.length, 0); assert.ok(done.length >= 2, 'restored without one')
})

/** Just enough of a page: a clock run by hand, a body, and a room canvas with a picture. */
function page(t, {calm = false} = {}) {
  let frames = [], now = 1000
  const view = {innerWidth: 1280, innerHeight: 720, devicePixelRatio: 1, addEventListener() {}, cancelAnimationFrame() { frames = [] },
    requestAnimationFrame(f) { frames.push(f); return frames.length }, getComputedStyle: () => ({position: 'fixed', zIndex: '1', imageRendering: 'auto'})}
  const doc = {defaultView: view, documentElement: {dataset: calm ? {hgMotion: 'reduce'} : {}}, body: {append() {}}, hidden: false, made: [],
    createElement() { const c = fakeCanvas(); doc.made.push(c); return c }}
  swap(t, 'document', doc)
  const room = fakeCanvas()
  Object.assign(room, {id: 'roomCanvas', parentNode: {}, ownerDocument: doc, offsetLeft: 0, offsetTop: 0, laid: [], after(c) { room.laid.push(c) }, getBoundingClientRect: () => ({left: 0, top: 0, width: 1280, height: 720})})
  return {doc, room, run(n = 1) { for (let i = 0; i < n; i++) { const list = frames; frames = []; now += 1000 / 60; for (const f of list) f(now) } }, get waiting() { return frames.length }}
}

test('the page overlay stacks interrupted pictures, joins one choice into one ring and leaves nothing behind', t => {
  const p = page(t), overlay = createScreenRippleOverlay({doc: p.doc})
  t.after(() => overlay.dispose())
  assert.equal(createScreenRippleOverlay({doc: p.doc}), overlay, 'one ring for each page')
  p.room.width = 1280; p.room.height = 720
  assert.equal(p.waiting, 0); assert.equal(p.doc.made.length, 0)
  assert.equal(overlay.trigger({fromId: 'a', toId: 'b', source: p.room}), true)
  let painted = 0
  overlay.sweep(() => painted++, {fromId: 'x', toId: 'y'})            // no View Transition here: painted at once
  assert.equal(painted, 1); assert.equal(overlay.layers, 1)
  p.run(20)
  const at = overlay.state.radius; assert.ok(at > .2)
  overlay.trigger({fromId: 'b', toId: 'c', source: p.room})
  assert.equal(overlay.layers, 2); assert.equal(overlay.state.radius, 0)
  p.run(200)
  assert.equal(overlay.active, false); assert.equal(overlay.layers, 0); assert.equal(p.waiting, 0, 'no frame loop at rest')
  assert.ok(p.room.laid.every(c => c.gone))
  p.doc.documentElement.dataset.hgMotion = 'reduce'
  assert.equal(overlay.trigger({fromId: 'c', toId: 'd', source: p.room}), false)
  overlay.sweep(() => painted++, {fromId: 'y', toId: 'z'}); assert.equal(painted, 2); assert.equal(p.waiting, 0)
})

test('the Home Room hands its last print to the wave for each of the 13 worlds, and prints on undisturbed', t => {
  const p = page(t), overlay = createScreenRippleOverlay({doc: p.doc}), root = p.doc.documentElement.dataset
  t.after(() => overlay.dispose())
  const press = createPress(p.room, {v: 1, font: 'x', g: [], a: []})
  press.resize({cols: 4, rows: 2, cw: 6, ch: 9}); press.print()
  assert.equal(overlay.active, false)
  let from = null
  for (const world of worlds) {
    root.worldStyle = world.id; press.print()
    assert.equal(overlay.active, true); assert.equal(overlay.state.toId, world.id); assert.equal(overlay.layers, 1)
    // The stylesheet's filter for the old world goes with the old picture.
    if (from) assert.ok(p.room.laid.at(-1).style.cssText.endsWith('filter:' + (from.uniforms.filter ? 'none' : from.cssFilter)))
    press.print(); assert.equal(overlay.layers, 1, 'a repaint is no change')
    p.run(200); assert.equal(overlay.active, false)
    from = world
  }
  delete root.worldStyle; press.print({calm: true}); assert.equal(overlay.active, false)
})

// ---------------------------------------------------------------- WebGL
/** A renderer that writes down each pass: which fragment shader, into which target. */
function recorder() {
  const passes = []; let target = null
  const gl = new Proxy({isContextLost: () => false}, {get: (o, k) => o[k] ?? (() => {})})
  const known = {
    capabilities: {isWebGL2: true, maxSamples: 4}, shadowMap: {}, info: {render: {}, memory: {}}, properties: {get: () => ({})}, autoClear: true,
    getRenderTarget: () => target, setRenderTarget(v) { target = v }, getContext: () => gl,
    getClearColor: c => c, getClearAlpha: () => 1, getPixelRatio: () => 1, getSize: v => v.set(640, 360), getDrawingBufferSize: v => v.set(640, 360), getViewport: v => v, getScissor: v => v,
    render(scene) { passes.push({shader: scene.children[0]?.material?.fragmentShader, uniforms: scene.children[0]?.material?.uniforms, target}) },
  }
  return {passes, renderer: new Proxy(known, {get: (o, k) => k in o ? o[k] : () => {}, set: (o, k, v) => { o[k] = v; return true }})}
}

test('every world and all 27 looks start a wave in WebGL: nothing before, one pass during, nothing after', t => {
  let now = 5000
  swap(t, 'document', {createElement: () => fakeCanvas(), getElementById: () => null, documentElement: {dataset: {}}}); swap(t, 'performance', {now: () => now})
  const made = []
  const {passes, renderer} = recorder()
  const post = createPost(renderer, {lean: true, shared: {uTime: {value: 0}, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color()}}})
  const world = new THREE.Scene(), monsters = new THREE.Group(), camera = new THREE.PerspectiveCamera()
  const draw = () => { passes.length = 0; now += 16; post.render(world, monsters, camera); return passes.filter(p => p.shader === RIPPLE_FRAGMENT) }
  post.resize(640, 360, 1)
  post.setLook({id: 'clay'}); assert.equal(post.ripple.active, false, 'there is no old picture yet')
  assert.equal(draw().length, 0)
  const ids = [...worlds.map(w => w.id), ...GAME_LOOKS.map(l => l.id)]
  for (const id of ids) {
    const before = post.getLook().id
    passes.length = 0; const after = post.setLook({id, amt: 1}).id
    if (after === before) { assert.equal(post.ripple.active, false); continue }
    assert.equal(post.ripple.active, true, id)
    assert.deepEqual([post.ripple.fromId, post.ripple.toId], [before, after])
    assert.ok(passes.length >= 1 && passes.at(-1).target, 'the old picture is kept at once')
    made.push(passes.at(-1).target)
    assert.deepEqual([post.ripple.fromMotif, post.ripple.toMotif], [rippleMotifFor(before), rippleMotifFor(id)])
    const seen = draw()
    assert.deepEqual(seen[0].uniforms.uMotifs.value.toArray(), [rippleMotifFor(before).index, rippleMotifFor(id).index])
    assert.equal(seen.length, 1, id); assert.equal(seen[0].target, null); assert.equal(seen[0], passes.at(-1), 'over the finished frame')
    assert.equal(seen[0].uniforms.tPrev.value, made.at(-1).texture)
    let guard = 0; while (post.ripple.active && guard++ < 200) draw()
    assert.ok(guard < 130, 'about a second and a half'); assert.equal(draw().length, 0, id)
  }
  assert.ok(made.length >= 30); assert.equal(new Set(made).size, 1, 'one target for all of them')

  // Halfway through: the mixed picture becomes the old one, in a second target, and the two then take turns.
  post.setLook({id: 'clay'}); for (let i = 0; i < 20; i++) draw()
  const first = post.ripple.radius, held = passes.at(-1).uniforms.tPrev.value
  passes.length = 0; post.setLook({id: 'watercolor'})
  assert.equal(passes.at(-1).shader, RIPPLE_FRAGMENT); assert.notEqual(passes.at(-1).target.texture, held)
  assert.ok(first > .2); assert.equal(post.ripple.radius, 0)
  const next = passes.at(-1).target
  assert.equal(draw()[0].uniforms.tPrev.value, next.texture)
  passes.length = 0; post.setLook({id: 'knit'})
  assert.equal(passes.at(-1).uniforms.tPrev.value, next.texture); assert.equal(passes.at(-1).target, made[0], 'never the one it reads from')

  // Calm: by the caller or by the page's own setting.
  passes.length = 0; post.setLook({id: 'gouache', calm: true})
  assert.equal(passes.length, 0); assert.equal(post.ripple.active, false); assert.equal(draw().length, 0)
  document.documentElement.dataset.hgMotion = 'reduce'
  post.setLook({id: 'knit'}); assert.equal(post.ripple.active, false); assert.equal(draw().length, 0)
  let freed = 0
  for (const kept of [made[0], next]) kept.addEventListener('dispose', () => freed++)
  post.dispose(); assert.equal(freed, 2)
})

test('the shader compiles in Chrome: old outside, new inside, and every pair of motifs paints its own two waves', async t => {
  let browser
  try { browser = await cityRequire('playwright').chromium.launch({channel: 'chrome', args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader']}) }
  catch (error) { return t.skip('no Chrome: ' + error.message.split('\n')[0]) }
  t.after(() => browser.close())
  const tab = await browser.newPage()
  const pairs = [['neobrutalism', 'torn_paper'], ['torn_paper', 'neobrutalism'], ['knit', 'crt_phosphor'], ['crt_phosphor', 'knit'], ...styled.map((id, i) => [id, styled[(i + 3) % 14]])]
  const waves = pairs.map(([from, to]) => {
    const s = createStyleRippleState(); s.trigger(from, to, {width: 640, height: 360}); for (let i = 0; i < 18; i++) s.step(1 / 60)
    return {ring: [s.outRadius, s.inRadius, s.ringWidth, s.echo2Radius], motifs: [s.fromMotif.index, s.toMotif.index], move: [s.phase, s.seed, s.elapsed]}
  })
  const got = await tab.evaluate(({source, waves}) => {
    const c = Object.assign(document.createElement('canvas'), {width: 640, height: 360}), gl = c.getContext('webgl2')
    const compile = (type, text) => { const o = gl.createShader(type); gl.shaderSource(o, text); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(o)); return o }
    // The same head three.js puts before a ShaderMaterial.
    const head = '#version 300 es\nprecision highp float;precision highp int;precision highp sampler2D;\n'
    const vertex = compile(gl.VERTEX_SHADER, head + 'out vec2 vUv;void main(){vec2 q=vec2(gl_VertexID&1,gl_VertexID>>1)*2.;vUv=q;gl_Position=vec4(q*2.-1.,0.,1.);}')
    gl.bindTexture(gl.TEXTURE_2D, gl.createTexture()); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([200, 40, 40, 255])); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST)
    const build = defines => {
      const p = gl.createProgram()
      gl.attachShader(p, vertex); gl.attachShader(p, compile(gl.FRAGMENT_SHADER, head + defines + '#define varying in\n#define texture2D texture\nout vec4 pc_fragColor;\n#define gl_FragColor pc_fragColor\n' + source))
      gl.linkProgram(p); if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(p))
      return p
    }
    const shot = (p, {ring, motifs, move}) => {
      gl.useProgram(p)
      const at = n => gl.getUniformLocation(p, n), px = new Uint8Array(640 * 360 * 4)
      gl.uniform2f(at('uRes'), 640, 360); gl.uniform4f(at('uRing'), ...ring); gl.uniform2f(at('uMotifs'), ...motifs); gl.uniform3f(at('uMove'), ...move); gl.uniform1f(at('uCell'), .036)
      gl.drawArrays(gl.TRIANGLES, 0, 3); gl.readPixels(0, 0, 640, 360, gl.RGBA, gl.UNSIGNED_BYTE, px); return px
    }
    const any = build(''), pick = (px, x, y) => [...px.slice((y * 640 + x) * 4, (y * 640 + x) * 4 + 4)]
    const seen = waves.map(w => {
      const px = shot(any, w), own = shot(build(`#define FROM_MOTIF ${w.motifs[0]}\n#define TO_MOTIF ${w.motifs[1]}\n`), w)
      // The mean colour and the roughness of each wave: enough to tell stuff from stuff.
      const ring = R => { const sum = [0, 0, 0]; let n = 0, rough = 0; for (let y = 0; y < 360; y++) for (let x = 0; x < 639; x++) if (Math.abs(Math.hypot(x - 320, y - 180) / 360 - R) < .03) { const i = (y * 640 + x) * 4; n++; for (let k = 0; k < 3; k++) { sum[k] += px[i + k]; rough += Math.abs(px[i + k] - px[i + 4 + k]) } } return [...sum.map(v => v / n), rough / n] }
      return {middle: pick(px, 320, 180), corner: pick(px, 3, 3), out: ring(w.ring[0]), in: ring(w.ring[1]), same: px.every((v, i) => Math.abs(v - own[i]) < 3)}
    })
    const start = pick(shot(any, {ring: [0, 0, .035, 0], motifs: [1, 4], move: [0, 1, 0]}), 320, 180)
    return {seen, start, error: gl.getError()}
  }, {source: RIPPLE_FRAGMENT, waves})
  assert.equal(got.error, 0)
  assert.deepEqual(got.start, [200, 40, 40, 255], 'the first frame is all old: no flash')
  got.seen.forEach((w, i) => {
    assert.deepEqual(w.middle, [0, 0, 0, 0], pairs[i] + ': the new look shows through'); assert.deepEqual(w.corner, [200, 40, 40, 255], pairs[i] + ': the old one is untouched')
    assert.ok(w.same, pairs[i] + ': the short program for this pair paints the same')
  })
  const apart = (a, b) => Math.hypot(...a.map((v, k) => v - b[k]))
  const waves14 = got.seen.slice(4)
  for (const side of ['out', 'in']) for (let i = 0; i < 14; i++) for (let j = 0; j < i; j++) assert.ok(apart(waves14[i][side], waves14[j][side]) > 5, `${side}: ${pairs[i + 4]} against ${pairs[j + 4]}`)
  // Turned round, the ink that led now follows.
  const [there, back] = got.seen
  assert.ok(apart(there.out, back.in) < apart(there.out, back.out) && apart(there.in, back.out) < apart(there.in, back.in))
})
