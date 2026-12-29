// The Genie as menu: his states, his face, his words, and that he can do everything the old top bar could.
import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import {createBlobStateMachine, STATES} from '../../scaffold/interface/genesis/genie/state.mjs'
import {createAsciiFaceController, FACES, STARE} from '../../scaffold/interface/genesis/genie/faces.mjs'
import {createBlobMenuRegistry} from '../src/world/genie/menus.js'
import {createLines, LINES, PLACE_LINES} from '../../scaffold/interface/genesis/genie/lines.mjs'
import {createGenieBody, blobShape, formShape, windowShape, ringShape} from '../../scaffold/interface/genesis/genie/body.mjs'
import {findItem, nextInRing, placeRing} from '../../scaffold/interface/genesis/genie/ring.mjs'
import {names, SECTIONS} from '../../scaffold/interface/genesis/genie/pages.mjs'
import {askedPage, createMenu, wayTo} from '../../scaffold/interface/genesis/genie/menu.mjs'
import {parkAt, spotOf} from '../../scaffold/interface/genesis/genie/park.mjs'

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

test('Genie switches between the original Symbols and a text-free animated spirit', () => {
  const calls = [], gradient = {addColorStop() {}}, context = new Proxy({}, {get(g, key) {
    if (key in g) return g[key]
    if (key === 'createRadialGradient') return () => gradient
    return (...args) => calls.push([key, ...args])
  }})
  const canvas = {getContext: () => context}, body = createGenieBody({canvas})
  const originalDocument = globalThis.document
  globalThis.document = {createElement: () => canvas}
  const face = createAsciiFaceController({rng: () => 0})
  const pose = {x: 180, y: 200, scale: 1, sx: 1, sy: 1, look: [.3, .1], act: 'genie-juggling'}
  const draw = () => body.draw(.02, {...pose, text: face.text, expression: face.expression})
  const count = key => calls.filter(([name]) => name === key).length
  try {
    body.become(blobShape(180, 1))
    assert.equal(body.symbolsEnabled, true)
    draw()
    assert.ok(count('fillText') && count('drawImage'), 'original style starts by default')

    body.setSymbolsEnabled(false)
    calls.length = 0
    draw()
    assert.ok(count('clearRect') > 0, 'the previously painted glyphs are erased')
    assert.ok(count('bezierCurveTo') > 5, 'the wisp has a continuous silhouette and highlights')
    assert.ok(count('ellipse') > 4, 'eyes and iris highlights are drawn as shapes')
    const closed = count('ellipse')
    face.talk(true); face.update(.13)
    assert.equal(face.expression.mouthOpen, true)
    calls.length = 0
    draw()
    assert.ok(count('ellipse') > closed, 'talking opens a geometric mouth')
    assert.equal(count('fillText') + count('strokeText') + count('drawImage'), 0)

    body.become(windowShape(320, 220, 'arcane', 8))
    draw()
    assert.ok(count('roundRect'), 'page framing survives the style switch')
    body.become(ringShape({rings: [[85, 110]], tall: 130}, 0))
    draw()
    assert.ok(calls.some(([name, , , rx, ry]) => name === 'ellipse' && rx === 85 && ry === 110))
    assert.equal(count('fillText') + count('strokeText') + count('drawImage'), 0, 'gestures and menus never bring glyphs back')

    body.setSymbolsEnabled(true)
    calls.length = 0
    draw()
    assert.ok(count('drawImage') && count('fillText'), 'the original Symbols can be restored')
  } finally {
    if (originalDocument === undefined) delete globalThis.document
    else globalThis.document = originalDocument
  }
})

test('menus: every control of the old top bar and of the row under it is there and calls what it called', () => {
  const called = [], act = new Proxy({}, {get: (_, k) => (...a) => called.push([k, ...a].join(' '))}), s = {level: 'realm', realmName: 'Zeus', theme: 'arcane', themes: [{id: 'arcane', label: 'Arcane'}, {id: 'steampunk', label: 'Steampunk'}], biomes: ['classic', 'xenon_crystal', 'crimson_mycelia', 'aether_reef', 'obsidian_volt', 'ember_forge', 'red_desert'].map(id => ({id, name: id})), biome: 'classic', night: true, stars: 2, mobs: 3, wanted: '★★☆☆☆', building: false, ascii: true, chat: 'lots'}
  const r = createBlobMenuRegistry({act, get: () => s, open: p => called.push('page ' + p)}), all = list => list.flatMap(i => i.items ? all(i.items()) : [i]), items = [...all(r.page('genie').groups[0].items), ...r.page('chat').groups[0].items]
  assert.equal(new Set(items.map(i => i.id)).size, items.length, 'ids are unique')
  for (const i of items) { assert.ok(i.label && typeof i.run === 'function', i.id); i.run() }
  for (const c of ['go tree', 'go realm', 'go base', 'page zones', 'page shop', 'page wire', 'page menu', 'page realm', 'theme arcane', 'theme steampunk', 'spot homestead', 'spot city', 'spot meadow', 'time', 'calm', 'build', 'mend', 'print true', 'print false', 'chat news', ...s.biomes.map(b => 'biome ' + b.id)]) assert.ok(called.includes(c), c)
  s.level = 'tree'; const root = r.page('genie').groups[0].items.map(i => i.id); assert.ok(!root.includes('realm')); assert.equal(r.page('nothing'), null)
})

test('the old bars and the clarity setting are gone from the page', () => {
  const shell = text('shell.html'), css = text('world.css'), main = text('src/world/main.js')
  for (const id of ['top', 'levels', 'meter', 'theme', 'stop', 'fp-compass']) { assert.ok(!shell.includes(`id="${id}"`), id); assert.ok(!main.includes(`$('${id}')`), id); assert.ok(!css.includes(`#${id}{`), id) }
  assert.ok(shell.includes('id="world-bar"') && main.includes('genesis/genie/index.mjs'), 'the hotbar stays, Trollie is there')
  assert.doesNotMatch(main + text('../scaffold/interface/genesis/arena/post.mjs'), /pullout/i)
})

test('words: known moods, short, no line twice in a row; shapes: the page, his head and every picture have cells and a place for a face', () => {
  const panels = text('src/world/panels.js'), said = [...Object.entries(LINES).map(([k, l]) => ['tree', k, l]), ...Object.entries(PLACE_LINES).flatMap(([place, o]) => Object.entries(o).map(([k, l]) => [place, k, l]))]
  const known = {tree: page => new RegExp(`^    ${page}\\(|RINGS = .*\\b${page}: \\[`, 'm').test(panels), home: page => page in names, arena: page => ['gods', 'fights', 'build', 'places', 'set'].includes(page)}
  for (const [place, topic, list] of said) for (const [line, mood, page] of list) { if (page) assert.ok(known[place](page), page); if (/\bapp\b|fella|dressed/.test(line)) { assert.match(line, /cannot/); assert.equal(page, undefined) } assert.ok(mood in FACES, `${topic}: ${mood}`); assert.ok(line.length < 90, line) }
  assert.ok(LINES.ask.length >= 40 && LINES.ask.every(([line]) => line.includes('?')), 'he asks'); assert.equal(createLines(() => .3).pick('ask').page, LINES.ask.find(([line]) => line === createLines(() => .3).pick('ask').text)[2])
  const l = createLines(() => .3); let was = null; for (let i = 0; i < 200; i++) { const {text} = l.pick('idle'); assert.notEqual(text, was); was = text } assert.equal(l.pick('nothing'), null)
  const forms = JSON.parse(text('../scaffold/interface/genesis/genie-forms.json')), ids = new Set(forms.map(f => f.id.replace('genie-', ''))), index = text('../scaffold/interface/genesis/genie/index.mjs')
  for (const list of index.match(/const ACTS = \[.*|POSES = \[.*/g)) for (const [, id] of list.matchAll(/'([\w-]+)'/g)) assert.ok(ids.has(id), id)
  for (const s of [blobShape(200, 0), blobShape(200, 5), windowShape(420, 500, 'shop', 8), windowShape(350, 200, 'wire', 6), ringShape({rings: [[120, 130], [180, 250]], tall: 90}, 1), ...forms.map(f => formShape(f, 250))]) { assert.ok(s.cells.length > 900 && s.cells.length % 3 === 0 && s.cells.every(Number.isFinite)); assert.ok(s.face.w > 0 && s.face.h > 0) }
})

test('the ring: every page of the OS is in it, once, whatever the screen, with this screen and Stop', () => {
  assert.equal(SECTIONS.flatMap(s => Object.keys(s.pages)).length, Object.keys(names).length, 'no page in two sections')
  const genie = {favourite: null, chat: 'lots', pickFavourite() {}, openFavourite() {}, setChat() {}, park() {}}, went = []
  for (const from of ['tree', 'home', 'arena']) {
    const location = {protocol: 'http:', href: ''}, menu = createMenu({from, title: from, own: () => [{id: 'mine', label: 'Mine', run() {}}], stop: () => went.push('stop'), genie, live: true, location, openPage: from === 'home' ? p => went.push(p) : undefined}), all = []
    const walk = list => { assert.ok(list.length <= 14, 'two rings hold 14'); for (const i of list) { all.push(i); if (i.items) walk(i.items()) } }
    walk(menu()); assert.equal(new Set(all.map(i => i.id)).size, all.length, 'ids are unique'); assert.ok(all.every(i => i.label && (i.items || i.run)))
    assert.deepEqual(all.filter(i => i.page).map(i => i.page).sort(), Object.keys(names).sort()); assert.ok(findItem(menu(), 'mine'))
    findItem(menu(), 'page-games').run(); if (from === 'home') assert.equal(went.at(-1), 'games'); else assert.equal(location.href, '/#page=games')
    menu().at(-1).run(); assert.equal(went.at(-1), 'stop'); assert.equal(all.filter(i => i.id.startsWith('go-')).length, 2)
  }
})

test('the ways: what can open says where, what cannot says why', () => {
  assert.deepEqual(wayTo('home', {from: 'tree', live: true, page: 'docs'}), {href: '/#page=docs'}); assert.equal(wayTo('arena', {from: 'home', live: true}).href, '/arena')
  assert.equal(wayTo('home', {from: 'tree', protocol: 'file:', page: 'docs'}).href, '../scaffold/interface/genesis/Pantheon.local.html#page=docs'); assert.match(wayTo('tree', {from: 'arena', protocol: 'file:'}).href, /WorldTree\.local\.html$/)
  assert.match(wayTo('tree', {from: 'home', protocol: 'file:', kiosk: true}).why, /Home Room only/); assert.match(wayTo('tree', {from: 'home', protocol: 'https:'}).why, /not opened by the Coordinator/)
  assert.equal(askedPage('#page=docs'), 'docs'); assert.equal(askedPage('#page=constructor'), null); assert.equal(askedPage(''), null)
})

test('the ring on a screen: nothing overlaps, nothing leaves, 44 px, and the arrows reach everything', () => {
  const keys = ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight']; let rings = 0
  for (const [w, h, safe] of [[1600, 900, [0, 0, 0, 0]], [1280, 720, [0, 0, 0, 0]], [390, 844, [0, 0, 0, 0]], [390, 844, [47, 0, 34, 0]], [360, 740, [0, 0, 0, 0]], [844, 390, [0, 47, 21, 47]], [320, 568, [0, 0, 0, 0]]]) for (let n = 1; n <= 14; n++) {
    const s = placeRing(n, w, h, safe); if (!s) { assert.ok(w * h < 340000, `${w}x${h}: a ring for ${n}`); continue } rings++
    assert.ok(s.iw >= 44 && s.ih >= 44); assert.ok(2 * s.hw <= w - safe[1] - safe[3] + 1 && 2 * s.hh <= h - safe[0] - safe[2] + 1)
    s.spots.forEach(([x, y], i) => { assert.ok(Math.abs(x) + s.iw / 2 <= s.hw && Math.abs(y) + s.ih / 2 <= s.hh); s.spots.forEach(([a, b], j) => assert.ok(i === j || Math.abs(x - a) >= s.iw || Math.abs(y - b) >= s.ih, `${w}x${h} ${n}: ${i} on ${j}`)) })
    const seen = new Set([0]); for (const i of seen) for (const k of keys) seen.add(nextInRing(s.spots, i, k)); assert.equal(seen.size, n, `${w}x${h}: ${n}`)
  }
  assert.ok(rings > 70)
})

test('parked: the nearest edge, the same place after a turn of the phone, never under the notch', () => {
  assert.deepEqual(spotOf({x: 20, y: 400}, {w: 400, h: 800}), {side: 'left', k: .5}); assert.equal(spotOf({x: 200, y: 790}, {w: 400, h: 800}).side, 'bottom')
  for (const junk of [null, {}, {side: 'moon', k: .5}, {side: 'left', k: 7}, {side: 'left'}]) assert.equal(spotOf(junk), null)
  for (const side of ['left', 'right', 'top', 'bottom']) for (const k of [0, .5, 1]) for (const [w, h] of [[390, 844], [844, 390]]) {
    const [x, y] = parkAt({side, k}, {w, h, safe: [47, 10, 34, 10], bw: 80, bh: 100}); assert.ok(x >= 50 && x <= w - 50 && y >= 97 && y <= h - 84, `${side} ${k}`)
  }
})
