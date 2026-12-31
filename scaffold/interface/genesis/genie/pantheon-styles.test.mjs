import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {PANTHEON_ROOMS as rooms, TRACK_A_STYLES as worlds, TRACK_B_SKINS as skins, MORPH_ENTITIES as inks,
  contrastRatio, validateContrast, createPantheonStyleController as controller} from './pantheon-styles.mjs'
import {filterPixels} from './pantheon-world.mjs'
import {GAME_LOOKS} from '../arena/materials/lbf-looks.mjs'
import {homeForm, repertoire} from './morph3d.mjs'
import {blobShape, model3DShape, ringShape, windowShape, createGenieBody} from './body.mjs'
import {createGenieCloud} from '../spatial/genie-cloud.mjs'
import {createMenu} from './menu.mjs'
import {findItem, placeRing} from './ring.mjs'
import {createBlobMenuRegistry} from '../../../../client/src/world/genie/menus.js'

const THREE = await import(pathToFileURL(join(dirname(cityRequire.resolve('three')), 'three.module.js')))
const models = ['zeus', 'coach-dragon', 'toy-anchor'].map(id => repertoire.get(id))

test('13 immutable serializable room manifests map to the 27 existing looks or three dedicated passes', () => {
  assert.equal(GAME_LOOKS.length, 27)
  for (const list of [rooms, worlds, skins, inks]) {
    assert.ok(Object.isFrozen(list) && list.every(Object.isFrozen))
    assert.equal(list.length, 13)
    assert.equal(new Set(list.map(x => x.id ?? x.presetId)).size, 13)
  }
  assert.deepEqual(JSON.parse(JSON.stringify(rooms)), rooms)
  assert.equal(rooms.map(r => r.roomCode).join(' '), 'CRE AUD SEC BKP ARC OPS FAB VID DEV DOC FIN LOR FLD')
  assert.equal(worlds.map(a => a.lookId).join(' '),
    'anime_cel crt_phosphor bayer_halftone paper_cutout ps1_psx toy_bricks clay soft_pixel ascii watercolor crosshatch_ink gouache knit')
  for (const [i, room] of rooms.entries()) {
    assert.equal(room.room, i + 1)
    assert.equal(room.trackA, worlds[i]); assert.equal(room.trackB, skins[i]); assert.equal(room.morphEntity, inks[i])
    assert.ok(worlds[i].cssFilter && (worlds[i].uniforms.filter || GAME_LOOKS.some(x => x.id === worlds[i].lookId)))
    assert.equal(inks[i].glyphs.length, 27)
    assert.equal(inks[i].shades.length, 6)
    assert.ok(inks[i].shades.every(c => /^#[0-9a-f]{6}$/i.test(c)))
    assert.ok(contrastRatio(inks[i].faceBg, inks[i].faceFg) >= 4.5)
  }
})

test('AA text, actions and Stop on every skin, inaccessible colors fail closed', () => {
  const css = readFileSync(new URL('pantheon-skins.css', import.meta.url), 'utf8')
  assert.equal(contrastRatio('#000000', '#ffffff'), 21)
  assert.ok(contrastRatio('#777777', '#ffffff') < 4.5)
  for (const skin of skins) {
    assert.ok(css.includes('html[data-ui-skin="' + skin.id + '"]'))
    assert.equal(Object.keys(skin.tokens).length, 12)
    assert.ok(validateContrast(skin))
    for (const [fg, bg] of [['text-primary','bg-surface'], ['on-accent','accent-primary'], ['on-danger','danger-bg']]) {
      assert.ok(!validateContrast({...skin.tokens, ['--' + fg]: skin.tokens['--' + bg]}))
    }
  }
  assert.ok(!validateContrast({}))
})

test('OPS uses a generic matte toy-block palette independent of the reference manufacturer', () => {
  const ops = rooms[5]
  assert.equal(ops.presetId, 'ops_toy_blocks')
  assert.ok(ops.morphEntity.blockGrid && Number.isInteger(ops.morphEntity.snapPx))
  assert.doesNotMatch(JSON.stringify(ops), /lego|b40000|0055bf|f2cd37|237841|f2f3f2|1b2a34|fe8a18|a0a5a9|582a12|6c6e68/i)
})

function host() {
  const props = new Map(), attrs = new Map(), saved = new Map(), events = []
  const style = {getPropertyValue: key => props.get(key), setProperty: (k,v) => props.set(k,v), removeProperty: k => props.delete(k)}
  const doc = {documentElement: {style, setAttribute: (k,v) => attrs.set(k,v), removeAttribute: k => attrs.delete(k)}}
  const storage = {getItem: k => saved.get(k), setItem: (k,v) => saved.set(k,v), removeItem: k => saved.delete(k)}
  const options = {doc, storage, onTrackA: a => events.push(a?.id), onTrackB: b => events.push(b?.id), onEntity: e => events.push(e?.id)}
  return {props, attrs, saved, events, options}
}

test('independent swaps, saved mix, invalid IDs, restore, reset and unavailable storage', () => {
  const h = host(), c = controller(h.options)
  assert.equal(c.current.presetId, 'default')
  h.props.set('--radius', '5rem')
  c.applyPreset(10); h.events.length = 0
  c.setTrackB('neobrutalism'); c.setEntityStyle('braided_cord')
  assert.deepEqual(h.events, ['neobrutalism', 'braided_cord'])
  assert.deepEqual(c.current, {presetId: 'mixed', trackA: 'watercolor', trackB: 'neobrutalism', morphEntity: 'braided_cord'})
  assert.equal(h.attrs.get('data-world-style'), 'watercolor')
  assert.equal(h.attrs.get('data-ui-skin'), 'neobrutalism')
  assert.equal(h.props.get('--radius'), '0px')
  const fresh = host()
  assert.deepEqual(controller({...fresh.options, storage: h.options.storage}).current, c.current)
  const old = c.current
  assert.equal(c.setTrackA('invalid'), old)
  assert.equal(c.applyPreset('invalid'), old)
  c.setTrackA('default'); assert.equal(c.current.trackB, 'neobrutalism')
  c.reset()
  assert.deepEqual([...h.props], [['--radius', '5rem']])
  assert.equal(h.attrs.size + h.saved.size, 0)
  assert.equal(controller({storage: {getItem() { throw Error('blocked') }}}).applyPreset('AUD').trackA, 'crt_phosphor')
})

test('cycling visits each room and layer once, independent random choices and legacy takeover', () => {
  const c = controller()
  for (const [fn,key] of [['nextPreset','presetId'],['nextTrackA','trackA'],['nextTrackB','trackB'],['nextEntityStyle','morphEntity']]) {
    c.reset()
    const cycle = rooms.map(() => c[fn]()[key])
    assert.equal(new Set(cycle).size, 13)
    assert.equal(c[fn]()[key], cycle[0])
  }
  const rolls = [9/13, 0, .999]
  assert.deepEqual(c.randomize(() => rolls.shift()), {presetId:'mixed', trackA:'watercolor', trackB:'neobrutalism', morphEntity:'braided_cord'})
  assert.equal(c.releaseWorld().trackA, 'default')
  assert.equal(c.current.morphEntity, 'braided_cord')
})

test('4x4 ordered monochrome coverage, RGB555 dithering and CRT lines leave alpha intact', () => {
  const draw = id => {
    const data = new Uint8ClampedArray(64).fill(128)
    filterPixels({data, width:4, height:4}, id)
    assert.ok(data.every((v,i) => i % 4 !== 3 || v === 128))
    return data
  }
  const mono = draw(2), crt = draw(1), psx = draw(3)
  assert.equal(mono.filter(v => v === 255).length, 24)
  assert.ok(mono.every((v,i) => i % 4 === 3 || v === 0 || v === 255))
  assert.ok(crt[1] > crt[0] && crt[1] > crt[17])
  assert.deepEqual(new Set(psx.filter((_,i) => i % 4 !== 3)), new Set([123,132]))
})

test('partial Home Room prints preserve Bayer phase without changing the surrounding scene', () => {
  for (const mode of [1,2,3]) {
    const full = {width:8,height:8,data:new Uint8ClampedArray(256).fill(137)}
    const part = {...full, data:full.data.slice()}
    filterPixels(full,mode)
    filterPixels(part,mode,1,3,6,7)
    for (let i=0; i<256; i++) {
      const x = i >> 2 & 7, y = i >> 5
      assert.equal(part.data[i], x>=1 && x<6 && y>=3 && y<7 ? full.data[i] : 137)
    }
  }
})

function canvasHarness(t) {
  let glyphs = 0, atlas = 0, trace = 0, face, anchor, fill
  const stack = []
  const ctx = new Proxy({
    save() { stack.push(ctx.fillStyle) },
    restore() { ctx.fillStyle = stack.pop() },
    createRadialGradient: () => ({addColorStop() {}}),
    translate(x, y) { anchor = [x,y] },
    fillText(text) { glyphs++; face = text; fill = ctx.fillStyle },
    strokeText() { glyphs++ },
    drawImage(_, u,v,w,h,x,y,s) {
      glyphs++
      if (!Number.isFinite(u+v+w+h+x+y+s)) assert.fail('non-finite glyph coordinate')
      trace += x * 3 + y * 7 + u + v
    },
  }, {get: (o,k) => o[k] ?? noop})
  function noop() {}
  const old = globalThis.document
  globalThis.document = {createElement: () => ({getContext: () => new Proxy({fillText() { atlas++ }}, {get: (o,k) => o[k] ?? noop})})}
  t.after(() => { if (old) globalThis.document = old; else delete globalThis.document })
  return {canvas: {getContext: () => ctx}, read: () => ({glyphs, atlas, trace, face, anchor, fill}),
    clear() { glyphs = trace = atlas = 0; face = anchor = fill = null }}
}
const pose = {x:200,y:240,scale:1,sx:1,sy:1,look:[.25,.1],mouse:[212,201],text:'B^{'}
test('all materials re-ink blob, window, ring and three baked models, freeze and honor symbol suppression', t => {
  const ui = canvasHarness(t)
  let calm = false
  const body = createGenieBody({canvas: ui.canvas, lean:true, calm: () => calm})
  for (const ink of inks) {
    const shapes = [blobShape(160,1), windowShape(240,300,'shop',7), ringShape({rings:[[88,96]], tall:125},2),
      ...models.map(m => model3DShape(m,160))]
    ui.clear()
    body.setSymbolsEnabled(true); body.setStyle(ink.id)
    for (const shape of shapes) {
      body.become(shape); body.stir(); body.draw(.8, pose)
      const {face, fill, glyphs, anchor} = ui.read()
      assert.ok(glyphs > 100)
      assert.equal(face, pose.text); assert.equal(fill, ink.faceFg)
      if (shape.model3D) {
        assert.ok(Math.abs(anchor[0] - pose.x - shape.face.x) < 1e-5)
        assert.ok(Math.abs(anchor[1] - pose.y - shape.face.y) < 1e-5)
      }
      calm = true
      ui.clear(); body.draw(.3, pose)
      const still = ui.read()
      ui.clear(); body.draw(1, pose)
      assert.deepEqual(ui.read(), still, ink.id)
      calm = false
    }
    body.setSymbolsEnabled(false); body.setStyle(null); body.setStyle(ink)
    ui.clear()
    for (const shape of shapes) { body.become(shape); body.draw(.2, {...pose, act:'genie-juggling'}) }
    assert.equal(ui.read().glyphs + ui.read().atlas, 0)
  }
  body.setStyle('default'); assert.equal(body.style, null)
})

test('changing material on a held dragon replaces the atlas only once and leaves the face live between clay frames', t => {
  const ui = canvasHarness(t), body = createGenieBody({canvas:ui.canvas})
  const c = controller({onEntity: body.setStyle})
  const dragon = model3DShape(models[1], 180)
  body.become(dragon)
  c.applyPreset('DOC'); c.setTrackB('neobrutalism'); c.setEntityStyle('braided_cord')
  body.draw(.6,pose)
  assert.equal(body.style.id,'braided_cord'); assert.equal(ui.read().atlas, 27 * 6)
  ui.clear(); c.setTrackA('gouache_oil'); body.draw(.2,pose)
  assert.equal(ui.read().atlas, 0)
  c.setEntityStyle('stepped_clay'); body.draw(.1,pose)
  ui.clear(); body.draw(.01,pose); assert.equal(ui.read().glyphs,0)
  body.draw(.01,{...pose,text:':O'}); assert.equal(ui.read().face,':O')
  assert.equal(dragon.model3D.id,'coach-dragon')
})

test('all 251 model surfaces accept every material with finite coordinates', t => {
  const ui = canvasHarness(t), body = createGenieBody({canvas:ui.canvas, lean:true, calm:()=>true})
  assert.equal(repertoire.count,251)
  const shapes = repertoire.list().map(m => model3DShape(m,150,256))
  for (const ink of inks) {
    body.setStyle(ink)
    for (const shape of shapes) {
      body.become(shape); ui.clear(); body.draw(.05,pose)
      assert.equal(ui.read().face, pose.text)
      assert.ok(ui.read().glyphs > 200)
    }
  }
})

test('cloud reuses its GPU buffers, geometry, face texture and outline pool across all materials, orbital and model poses', t => {
  canvasHarness(t)
  let allocations = 0
  const tracked = {...THREE}
  for (const key of ['Vector2','Vector3','Matrix4','Color','Quaternion','MeshBasicMaterial','BoxGeometry','OctahedronGeometry','InstancedMesh','CanvasTexture']) {
    tracked[key] = class extends THREE[key] { constructor(...args) { super(...args); allocations++ } }
  }
  const cloud = createGenieCloud(tracked), [motes, face] = cloud.root.children
  const matrices = motes.instanceMatrix.array, colors = motes.instanceColor.array
  const point = new THREE.Vector3(), iterator = cloud.outline(point), texture = cloud.faceTexture
  const original = homeForm.style, count = allocations, palettes = new Set()
  t.after(() => { cloud.dispose(); homeForm.style = original })
  for (const ink of inks) {
    homeForm.style = ink
    const frame = {visible:true, t:1.02, model3D:null, text:':D', morphT:1}
    cloud.update(frame)
    assert.equal(cloud.entityStyle, ink)
    palettes.add(colors.slice(0,24).join())
    for (const model3D of [null,...models]) {
      frame.model3D = model3D
      frame.entityStyle = ink.id
      frame.calm = false; frame.t = 1
      cloud.update(frame)
      if (ink.fpsCap < 60) {
        const held = matrices.slice()
        frame.t += .001; cloud.update(frame)
        assert.deepEqual(matrices,held)
      }
      frame.calm = true; cloud.update(frame)
      const still = matrices.slice()
      frame.t = 4; cloud.update(frame)
      assert.deepEqual(matrices, still)
      assert.ok(matrices.every(Number.isFinite) && colors.every(Number.isFinite))
      assert.equal(cloud.faceText, ':D'); assert.equal(cloud.faceTexture, texture)
      assert.equal(motes.instanceMatrix.array, matrices); assert.equal(motes.instanceColor.array, colors)
      assert.equal(cloud.outline(point),iterator)
      for (const mesh of [face,motes]) {
        assert.equal(mesh.material.blending,THREE.NormalBlending)
        assert.equal(mesh.material.transparent,false)
      }
    }
  }
  assert.equal(palettes.size,13)
  assert.equal(allocations,count)
  cloud.update({visible:true,entityStyle:null})
  assert.equal(cloud.entityStyle,null)
})

test('shared and standalone rings expose 13 unique direct picks, six actions and bounded touch layouts', () => {
  const styles = controller()
  const genie = {styles, get currentStyle() {return styles.current}, setStyle:styles.applyPreset,
    nextStyle:styles.nextPreset, resetStyle:styles.reset, randomizeStyle:styles.randomize}
  const registry = createBlobMenuRegistry({genie, act:{}, get:()=>({level:'tree'})})
  const roots = [registry.page('genie').groups[0].items,
    ...['tree','home','arena'].map(from => createMenu({from, genie, own:()=>[]})())]
  for (const root of roots) {
    const menu = root.find(i=>i.id==='styles13')
    assert.equal(menu.label,'13 Styles')
    const actions = menu.items(), groups = actions.filter(i=>i.items)
    assert.equal(actions.length,8)
    assert.deepEqual(groups.map(g=>g.items().length),[7,6])
    const seen = new Set()
    for (const list of [root,actions,...groups.map(g=>g.items())]) {
      for (const i of list) { assert.ok(!seen.has(i.id)); seen.add(i.id) }
      assert.ok(list.length <= 14)
      for (const [w,h] of [[390,844],[1280,720]]) {
        const r = placeRing(list.length,w,h)
        assert.ok(r && r.iw>=44 && r.ih>=44)
        r.spots.forEach(([x,y],i) => r.spots.slice(i+1).forEach(([a,b]) => assert.ok(Math.abs(x-a)>=r.iw || Math.abs(y-b)>=r.ih)))
      }
    }
    groups.flatMap(g=>g.items()).forEach((item,i)=>{ item.run(); assert.equal(styles.current.presetId,rooms[i].presetId) })
    for (const key of ['next','mix','world','shell','body','reset']) findItem(actions,'style-'+key).run()
    assert.equal(styles.current.presetId,'default')
  }
})
