// The Genie as menu: his states, his face, his words, and that he can do everything the old top bar could.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {createBlobStateMachine, STATES} from '../src/world/genie/state.js'
import {createAsciiFaceController, FACES, STARE} from '../src/world/genie/faces.js'
import {createBlobMenuRegistry} from '../src/world/genie/menus.js'
import {createLines, LINES} from '../src/world/genie/lines.js'
import {blobShape, formShape, windowShape} from '../src/world/genie/body.js'

const text = p => readFileSync(join(import.meta.dirname, '..', p), 'utf8')

test('states: he reacts, turns into menus and back, and stares only when nobody does anything', () => {
  const seen = [], m = createBlobStateMachine({morph: .5, react: 1, stareAfter: 5, stare: 3, rng: () => 0, onChange: s => seen.push(s)}), run = s => { for (let i = 0; i < s * 20; i++) m.update(.05) }
  assert.equal(m.state, 'COMPANION_IDLE')
  assert.equal(m.react(), true); assert.equal(m.state, 'COMPANION_REACTIVE'); run(1.1); assert.equal(m.state, 'COMPANION_IDLE')
  run(5); assert.equal(m.state, 'FOURTH_WALL_STARE'); m.activity(); assert.equal(m.state, 'COMPANION_IDLE')
  run(4); assert.equal(m.state, 'COMPANION_IDLE', 'moving starts the wait again'); run(1.2); assert.equal(m.state, 'FOURTH_WALL_STARE')
  assert.equal(m.open('genie'), true); assert.equal(m.state, 'MORPHING'); assert.equal(m.open('genie'), false)
  assert.equal(m.react(), false, 'a menu keeps its shape'); run(.6); assert.equal(m.state, 'MENU_ACTIVE'); run(60); assert.equal(m.state, 'MENU_ACTIVE')
  m.open('zones'); assert.equal(m.state, 'MORPHING'); assert.equal(m.menu, 'zones'); run(.6)
  assert.equal(m.close(), true); assert.equal(m.menu, null); run(.6); assert.equal(m.state, 'COMPANION_IDLE'); assert.equal(m.close(), false)
  assert.ok(STATES.every(s => seen.includes(s)))
})

test('faces: all the keyboard faces of the order, a blink, a talking mouth and the stare', () => {
  for (const f of [':)', ':D', 'o_O', '>_<', '(-_-)', 'T_T', ':-P', 'O_O', '^o^', '¬_¬']) assert.ok(Object.values(FACES).includes(f), f)
  const f = createAsciiFaceController({rng: () => 0}); assert.equal(f.text, ':)')
  f.flash('effort', 1); assert.equal(f.text, '>_<'); f.update(1.1); assert.equal(f.text, ':)')
  f.talk(true); const said = new Set(); for (let i = 0; i < 20; i++) { f.update(.05); said.add(f.text) } assert.ok(said.has(':O') && said.has(':)'))
  f.talk(false); const looks = new Set(); for (let i = 0; i < 80; i++) { f.update(.05); looks.add(f.text) } assert.ok(looks.has(';)'), 'he blinks')
  f.stare(true); const stare = new Set(); for (let i = 0; i < 200; i++) { f.update(.05); stare.add(f.text) } for (const m of STARE) assert.ok(stare.has(FACES[m]), m)
})

test('menus: every control of the old top bar and of the row under it is there and calls what it called', () => {
  const called = [], act = new Proxy({}, {get: (_, k) => (...a) => called.push([k, ...a].join(' '))}), s = {level: 'realm', realmName: 'Zeus', home: true, theme: 'arcane', themes: [{id: 'arcane', label: 'Arcane'}, {id: 'steampunk', label: 'Steampunk'}], biomes: ['classic', 'xenon_crystal', 'crimson_mycelia', 'aether_reef', 'obsidian_volt', 'ember_forge', 'red_desert'].map(id => ({id, name: id})), biome: 'classic', night: true, stars: 2, mobs: 3, wanted: '★★☆☆☆', building: false, ascii: true, chat: 'lots'}
  const r = createBlobMenuRegistry({act, get: () => s, open: p => called.push('page ' + p)}), items = r.pages.flatMap(p => r.page(p).groups.flatMap(g => g.items))
  assert.equal(new Set(items.map(i => i.id)).size, items.length, 'ids are unique')
  for (const i of items) { assert.ok(i.label && typeof i.run === 'function', i.id); i.run() }
  for (const c of ['home', 'go tree', 'go realm', 'go base', 'page zones', 'page shop', 'page wire', 'page menu', 'theme arcane', 'theme steampunk', 'stopAll', 'spot homestead', 'spot city', 'spot meadow', 'time', 'calm', 'build', 'mend', 'print true', 'print false', 'chat news', ...s.biomes.map(b => 'biome ' + b.id)]) assert.ok(called.includes(c), c)
  s.level = 'tree'; s.home = false; const root = r.page('genie').groups[0].items.map(i => i.id); assert.ok(!root.includes('realm') && !root.includes('home')); assert.equal(r.page('nothing'), null)
})

test('the old bars and the clarity setting are gone from the page', () => {
  const shell = text('shell.html'), css = text('world.css'), main = text('src/world/main.js')
  for (const id of ['top', 'levels', 'meter', 'theme', 'stop', 'fp-compass']) { assert.ok(!shell.includes(`id="${id}"`), id); assert.ok(!main.includes(`$('${id}')`), id); assert.ok(!css.includes(`#${id}{`), id) }
  assert.ok(shell.includes('id="world-bar"') && shell.includes('id="genie"'), 'the hotbar stays, the Genie is there')
  assert.doesNotMatch(main + text('../scaffold/interface/genesis/arena/post.mjs'), /pullout/i)
})

test('words: known moods, short, no line twice in a row; shapes: the page, his head and every picture have cells and a place for a face', () => {
  const panels = text('src/world/panels.js')
  for (const [topic, list] of Object.entries(LINES)) for (const [line, mood, page] of list) { if (page) assert.match(panels, new RegExp(`^    ${page}\\(`, 'm'), page); if (/\bapp\b|fella|dressed/.test(line)) { assert.match(line, /cannot/); assert.equal(page, undefined) } assert.ok(mood in FACES, `${topic}: ${mood}`); assert.ok(line.length < 90, line) }
  assert.ok(LINES.ask.length >= 40 && LINES.ask.every(([line]) => line.includes('?')), 'he asks'); assert.equal(createLines(() => .3).pick('ask').page, LINES.ask.find(([line]) => line === createLines(() => .3).pick('ask').text)[2])
  const l = createLines(() => .3); let was = null; for (let i = 0; i < 200; i++) { const {text} = l.pick('idle'); assert.notEqual(text, was); was = text } assert.equal(l.pick('nothing'), null)
  const forms = JSON.parse(text('../scaffold/interface/genesis/genie-forms.json')), ids = new Set(forms.map(f => f.id.replace('genie-', ''))), index = text('src/world/genie/index.js')
  for (const list of index.match(/const ACTS = \[.*|POSES = \[.*/g)) for (const [, id] of list.matchAll(/'([\w-]+)'/g)) assert.ok(ids.has(id), id)
  for (const s of [blobShape(200, 0), blobShape(200, 5), windowShape(420, 500, 'shop', 8), windowShape(350, 200, 'wire', 6), ...forms.map(f => formShape(f, 250))]) { assert.ok(s.cells.length > 900 && s.cells.length % 3 === 0 && s.cells.every(Number.isFinite)); assert.ok(s.face.w > 0 && s.face.h > 0) }
})
