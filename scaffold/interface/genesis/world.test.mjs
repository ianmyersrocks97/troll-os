import test from 'node:test'
import assert from 'node:assert/strict'
import { themes, roles, characteristics, placeRole, makeLook, readLook, placeSubareas, mappingChoices,
  createPack, readPack, openPack, keepItems, removeItem, removePack, packFacts } from './world.mjs'

const R = ['head', 'overseer', 'cleanup', 'messenger', 'craft']
const P = ['settings', 'messages', 'phone', 'clock', 'forge']
const bad = (look, patch) => JSON.stringify({ ...look, ...patch })

test('five themes with full, distinct data', () => {
  assert.deepEqual(Object.keys(themes), ['greek', 'roman', 'egyptian', 'chinese', 'hindu'])
  assert.deepEqual(Object.keys(roles), R)
  assert.deepEqual(Object.keys(characteristics.roles), R)
  assert.deepEqual(Object.keys(characteristics.places), P)
  assert.deepEqual(Object.keys(placeRole).sort(), [...P].sort())
  const places = [], names = []
  for (const t of Object.values(themes)) {
    assert.deepEqual(Object.keys(t.names), R)
    assert.deepEqual(Object.keys(t.places), P)
    assert.deepEqual(Object.keys(t.subareas), ['research', 'practice', 'experimentation'])
    places.push(...Object.values(t.places)); names.push(...Object.values(t.names))
  }
  assert.equal(new Set(places).size, 25, 'place names distinct across themes')
  assert.equal(new Set(names).size, 25, 'position names distinct across themes')
  assert.equal(themes.greek.names.head, 'Zeus')
  assert.equal(themes.greek.places.forge, 'The Forge')
  assert.ok(!('christian' in themes))
})

test('theme data is frozen', () => {
  assert.throws(() => { 'use strict'; themes.greek.names.head = 'X' })
  assert.throws(() => { 'use strict'; roles.head = 'X' })
})

test('makeLook defaults and copies', () => {
  const l = makeLook()
  assert.deepEqual(l, { theme: 'greek', mood: 'violet', material: 'jelly', ramp: 'mixed', names: themes.greek.names, places: themes.greek.places })
  l.names.head = 'Changed'
  assert.equal(themes.greek.names.head, 'Zeus')
  for (const id of Object.keys(themes)) assert.equal(makeLook(id).theme, id)
  for (const x of ['nope', 'toString', '__proto__', 5, null]) assert.throws(() => makeLook(x))
})

test('readLook round trip is identical for every theme', () => {
  for (const id of Object.keys(themes)) {
    const l = makeLook(id)
    const back = readLook(JSON.stringify(l))
    assert.deepEqual(back, l)
    assert.equal(JSON.stringify(back), JSON.stringify(l))
  }
  const custom = { ...makeLook('hindu'), mood: 'space', material: 'crystal', ramp: 'symbols', names: { ...makeLook().names, head: '天帝' } }
  assert.deepEqual(readLook(JSON.stringify(custom)), custom)
})

test('readLook sanitises text', () => {
  const l = makeLook()
  const out = readLook(bad(l, { names: { ...l.names, head: '  Zeus\u0301  ' } }))
  assert.equal(out.names.head, 'Zeus\u0301'.normalize('NFC'))
})

test('readLook rejects anything off-spec', () => {
  const l = makeLook()
  const cases = [
    undefined, null, 5, '', 'not json', '[]', 'null', '"x"',
    ' '.repeat(5000) + JSON.stringify(l),
    bad(l, { theme: 'christian' }), bad(l, { theme: 'toString' }),
    bad(l, { mood: 'angry' }), bad(l, { material: 'lava' }), bad(l, { ramp: 'emoji' }),
    bad(l, { extra: 1 }),
    '{"__proto__":{"x":1},' + JSON.stringify(l).slice(1),
    JSON.stringify({ ...l, theme: undefined }),
    bad(l, { names: { ...l.names, head: 7 } }),
    bad(l, { names: { ...l.names, head: '' } }),
    bad(l, { names: { ...l.names, head: '   ' } }),
    bad(l, { names: { ...l.names, head: 'x'.repeat(33) } }),
    bad(l, { names: { ...l.names, head: 'a\nb' } }),
    bad(l, { names: { ...l.names, head: '<b>Zeus</b>' } }),
    bad(l, { names: { ...l.names, head: 'Ze\u200dus' } }),
    bad(l, { names: { ...l.names, head: 'Ze\u202eus' } }),
    bad(l, { names: { ...l.names, extra: 'x' } }),
    bad(l, { names: { head: 'Zeus' } }),
    bad(l, { names: [] }),
    bad(l, { places: { ...l.places, forge: { a: 1 } } }),
    bad(l, { places: { ...l.places, bogus: 'x' } }),
    bad(l, { places: null }),
  ]
  for (const c of cases) assert.throws(() => readLook(c), Error, String(c).slice(0, 60))
  assert.equal({}.x, undefined, 'prototype not polluted')
})

test('placeSubareas gives three per place in the look\'s own words', () => {
  const s = placeSubareas(makeLook('egyptian'))
  assert.deepEqual(Object.keys(s), P)
  assert.deepEqual(s.forge.map(x => x.id), ['research', 'practice', 'experimentation'])
  assert.equal(s.forge[0].name, 'The Memphis Workshop: House of Scrolls')
  const names = Object.values(s).flat().map(x => x.name)
  assert.equal(new Set(names).size, 15)
  assert.throws(() => placeSubareas({ theme: 'x' }))
})

test('mappingChoices proposes names from pasted text only', () => {
  const text = 'The Shire is quiet. Frodo and Samwise leave the Shire. Gandalf the Grey waits at Rivendell. Frodo returns.'
  const c = mappingChoices(text)
  assert.deepEqual(c.slice(0, 2), ['Shire', 'Frodo'])
  assert.ok(c.includes('Gandalf the Grey') && c.includes('Rivendell') && c.includes('Samwise'))
  assert.ok(!c.includes('The') && !c.includes('And'))
  assert.equal(new Set(c).size, c.length)
  assert.deepEqual(mappingChoices(''), [])
  assert.deepEqual(mappingChoices(null), [])
  assert.deepEqual(mappingChoices(42), [])
  assert.deepEqual(mappingChoices('no names here at all'), [])
  const many = Array.from({ length: 40 }, (_, i) => 'Name' + String.fromCharCode(65 + (i % 26)) + String.fromCharCode(97 + (i % 26)) + i).join(' . ')
  assert.ok(mappingChoices(many).length <= 12)
  for (const n of mappingChoices(text)) assert.doesNotThrow(() => readLook(bad(makeLook(), { names: { ...makeLook().names, head: n } })))
})

const spec = { id: 'pack.local.2026-12-16-a', items: ['shape.explain.orbit', 'theme.egyptian.glyphs', 'shape.progress.ring'], needs: { vram_gb: 8, disk_mb: 300 } }

test('local pack: create, open, keep one, remove later', () => {
  const sealed = createPack(spec)
  assert.deepEqual(sealed, { id: spec.id, kind: 'local', keep_limit: 2, needs: { vram_gb: 8, disk_mb: 300 }, items: spec.items, state: 'sealed', kept: [] })
  assert.deepEqual(packFacts(sealed).changes, spec.items)
  const open = openPack(sealed)
  assert.equal(sealed.state, 'sealed', 'input not mutated')
  const kept = keepItems(open, ['theme.egyptian.glyphs'])
  assert.deepEqual(packFacts(kept), { id: spec.id, kind: 'local', state: 'kept', keep: 'one or two', changes: ['theme.egyptian.glyphs'], discarded: ['shape.explain.orbit', 'shape.progress.ring'], disk_mb: 300, vram_gb: 8 })
  const gone = removeItem(kept, 'theme.egyptian.glyphs')
  assert.equal(gone.state, 'removed')
  assert.deepEqual(gone.kept, [])
  assert.deepEqual(readPack(JSON.stringify(kept)), kept)
})

test('local pack keeps one or two, never more or none or foreign', () => {
  const open = openPack(createPack(spec))
  assert.equal(keepItems(open, [spec.items[2], spec.items[0]]).kept.length, 2)
  assert.deepEqual(keepItems(open, [spec.items[2], spec.items[0]]).kept, [spec.items[0], spec.items[2]])
  for (const picks of [[], spec.items, undefined, 'shape.explain.orbit', ['nope.item'], [spec.items[0], spec.items[0]]])
    assert.throws(() => keepItems(open, picks))
  assert.throws(() => keepItems(createPack(spec), [spec.items[0]]), /Open/)
  assert.throws(() => openPack(open))
})

test('removeItem keeps pack until last item goes; removePack works in any state', () => {
  const two = keepItems(openPack(createPack(spec)), spec.items.slice(0, 2))
  const one = removeItem(two, spec.items[0])
  assert.equal(one.state, 'kept'); assert.deepEqual(one.kept, [spec.items[1]])
  assert.throws(() => removeItem(one, spec.items[0]))
  for (const p of [createPack(spec), openPack(createPack(spec)), two]) assert.deepEqual(removePack(p), { ...p, state: 'removed', kept: [] })
  assert.equal(removePack(removePack(two)).state, 'removed')
})

test('community/skill/cosmetic packs keep everything', () => {
  for (const kind of ['community', 'skill', 'cosmetic']) {
    const p = createPack({ id: `pack.${kind}.x1`, kind, items: ['skill.draw.pencil', 'skill.draw.ink'] })
    assert.ok(!('keep_limit' in p))
    assert.deepEqual(p.needs, { vram_gb: 0, disk_mb: 0 })
    assert.throws(() => keepItems(openPack(p), ['skill.draw.pencil']))
    const k = keepItems(openPack(p))
    assert.deepEqual(k.kept, p.items)
    assert.equal(packFacts(k).keep, 'all')
    assert.equal(removeItem(k, 'skill.draw.ink').state, 'kept')
  }
})

test('packs carry no authority: strict ids, items, fields', () => {
  const ok = createPack(spec)
  const mk = patch => () => createPack({ ...spec, ...patch })
  assert.throws(mk({ id: 'pack.community.x', kind: 'local' }))
  assert.throws(mk({ id: 'pack.local.Bad Id' }))
  assert.throws(mk({ kind: 'admin' }))
  assert.throws(mk({ items: [] }))
  assert.throws(mk({ items: Array.from({ length: 13 }, (_, i) => `shape.a.i${i}`) }))
  assert.throws(mk({ items: ['shape.a.b', 'shape.a.b'] }))
  for (const item of ['../etc/passwd', 'C:/x.exe', 'https://x.test/a', 'a', 'Shape.A.B', 'shape.a.b;rm', 'shape.a.b/c', '', 5, null])
    assert.throws(mk({ items: [item] }), Error, String(item))
  assert.throws(mk({ needs: { vram_gb: -1 } }))
  assert.throws(mk({ needs: { disk_mb: Infinity } }))
  assert.throws(mk({ needs: { disk_mb: '300' } }))
  assert.throws(mk({ needs: { permissions: ['all'] } }))
  const j = patch => JSON.stringify({ ...ok, ...patch })
  for (const c of [j({ permissions: ['fs'] }), j({ exec: 'x' }), j({ keep_limit: 5 }), j({ state: 'open', kept: ['shape.explain.orbit'] }),
    j({ state: 'kept', kept: [] }), j({ kept: ['other.item.x'], state: 'kept' }), j({ state: 'bogus' }), j({ needs: { vram_gb: 1, disk_mb: 1, url: 'x' } }),
    '{"__proto__":{}}', 'x', ' '.repeat(9000), undefined])
    assert.throws(() => readPack(c), Error, String(c).slice(0, 60))
  const { keep_limit, ...noKeep } = ok
  assert.throws(() => readPack(JSON.stringify(noKeep)))
  assert.equal(readPack(JSON.stringify(ok)).id, ok.id)
})
