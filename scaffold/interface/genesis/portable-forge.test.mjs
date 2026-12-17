import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {makeLook, readLook} from './world.mjs'
import {stamps} from './forge-studio.mjs'
import {MAX_CHARS, FORMAT, writeArchive, readArchive, readPortable, writeLegacyLook, readCurrent, planImport, applyImport,
  rollback, exportForge, stateAdapter, writeKey, portablePanel} from './portable-forge.mjs'

const links = () => ({idle: 'jelly', busy: 'fire', saved: 'crystal', private: 'cloth', stream: 'water', document: 'paper'})
const meaning = (over = {}) => ({active: false, haptic: false, links: links(), ...over})
const shelf = (...ids) => ids.map(id => {const s = stamps.find(x => x.id === id); return {id: s.id, mask: s.mask}})
const parts = (over = {}) => ({look: makeLook(), shapes: {items: shelf('moth', 'owl'), selected: 'owl'}, meanings: meaning({active: true}), ...over})
const text = (over = {}) => writeArchive(parts(over))
const raw = (mutate, base = text()) => {const o = JSON.parse(base); mutate(o); return JSON.stringify(o)}

// An in-memory app. `fail[name]` = how many calls of that setter throw (true = once); `persist: false` makes setters report session-only.
function app(over = {}) {
  const s = {look: makeLook('greek'), shelf: shelf('star'), selected: null, meaning: meaning(), calls: [], fail: {}, persist: true, ...over}
  const set = (name, fn) => v => {s.calls.push(name); if (s.fail[name]) {s.fail[name]--; throw Error(name + ' broke')} fn(v); return s.persist}
  return {s, adapter: {
    getLook: () => s.look, getShelf: () => s.shelf, getSelected: () => s.selected, getMeaning: () => s.meaning,
    setLook: set('setLook', v => {s.look = v}), setShelf: set('setShelf', v => {s.shelf = v}),
    setSelected: set('setSelected', v => {s.selected = v}), setMeaning: set('setMeaning', v => {s.meaning = v}),
  }}
}
const world = s => JSON.stringify([s.look, s.shelf, s.selected, s.meaning])

test('archive round trip is exact and canonical', () => {
  const t = text()
  const a = readArchive(t)
  assert.equal(writeArchive(a), t)
  assert.deepEqual(Object.keys(JSON.parse(t)), ['format', 'version', 'look', 'shapes', 'meanings'])
  assert.equal(JSON.parse(t).format, FORMAT)
  assert.deepEqual(a.shapes.items.map(i => i.id), ['moth', 'owl'])
  assert.equal(a.shapes.selected, 'owl')
  assert.deepEqual(a.look, readLook(JSON.stringify(makeLook())))
  assert.ok(t.length < MAX_CHARS / 4)
  // reordered keys still read, and come out canonical
  const o = JSON.parse(t)
  assert.equal(writeArchive(readArchive(JSON.stringify({meanings: o.meanings, shapes: o.shapes, look: o.look, version: 1, format: FORMAT}))), t)
  // empty shelf, no selection, every theme
  for (const th of ['greek', 'roman', 'egyptian', 'chinese', 'hindu'])
    assert.equal(writeArchive(readArchive(writeArchive(parts({look: makeLook(th), shapes: {items: [], selected: null}})))), writeArchive(parts({look: makeLook(th), shapes: {items: [], selected: null}})))
})

test('legacy look files still import and export unchanged', () => {
  const look = {...makeLook('roman'), mood: 'space'}
  const legacy = JSON.stringify(look, null, 2) // what places.mjs "Export look" writes
  assert.equal(writeLegacyLook(look), legacy)
  const r = readPortable(legacy)
  assert.equal(r.kind, 'look');assert.equal(r.shapes, null);assert.equal(r.meanings, null)
  assert.deepEqual(r.look, look)
  assert.throws(() => readArchive(legacy), /look file/)
  assert.throws(() => readPortable(JSON.stringify({...look, extra: 1})), /wrong fields/)
  assert.throws(() => readPortable(JSON.stringify({...look, mood: 'neon'})), /Bad mood/)
})

test('custom names keep the look validator rules', () => {
  const look = makeLook(); look.names.head = 'Zé  ' ; look.places.forge = 'Ünï Forge'
  const t = text({look})
  assert.equal(readArchive(t).look.names.head, 'Zé')
  for (const bad of ['', 'x'.repeat(33), 'a<b', 'a\u0000b', 'tab\tname', 'bell\u0007', 'zero​width', 'lone\uD800', 1, null, 'a‮b'])
    assert.throws(() => readArchive(raw(o => {o.look.names.overseer = bad})), /Bad/, JSON.stringify(bad))
  // raw control characters are not even valid JSON
  assert.throws(() => readArchive(text().replace('Zeus', 'Ze\nus')), /not valid JSON/)
})

test('malformed archives are rejected before anything is built', () => {
  const t = text()
  const rejects = [
    ['', /Choose a Forge file/], ['{', /not valid JSON/], ['null', /not a Forge/], ['[]', /not a Forge/], ['"x"', /not a Forge/], ['42', /not a Forge/],
    [raw(o => {o.format = 'other'}), /not a HexGenie Forge/], [raw(o => {o.version = 2}), /newer version/], [raw(o => {o.version = 0}), /Bad Forge file version/],
    [raw(o => {o.version = '1'}), /Bad Forge file version/], [raw(o => {o.version = 1.5}), /Bad Forge file version/],
    [raw(o => {o.extra = 1}), /wrong fields/], [raw(o => {delete o.shapes}), /wrong fields/], [raw(o => {delete o.meanings}), /wrong fields/],
    [raw(o => {o.look.extra = 1}), /wrong fields/], [raw(o => {o.look = []}), /wrong fields/],
    [raw(o => {o.shapes.extra = 1}), /Bad shapes/], [raw(o => {o.shapes = []}), /Bad shapes/], [raw(o => {o.shapes.items = 'x'}), /Bad shapes/],
    [raw(o => {o.shapes.items[0].mask = '#'}), /Invalid drawing grid/], [raw(o => {o.shapes.items[0].mask = '.'.repeat(169)}), /Empty or duplicate/],
    [raw(o => {o.shapes.items[0].mask = o.shapes.items[0].mask.replace('#', 'x')}), /Invalid drawing grid/],
    [raw(o => {o.shapes.items[0].id = 'Bad ID'}), /shape ID/], [raw(o => {o.shapes.items[0].id = '../x'}), /shape ID/],
    [raw(o => {o.shapes.items[1].id = o.shapes.items[0].id}), /duplicate/], [raw(o => {o.shapes.items[0].extra = 1}), /Invalid saved drawing/],
    [raw(o => {o.shapes.selected = 'star'}), /not on the shelf/], [raw(o => {o.shapes.selected = 7}), /not on the shelf/], [raw(o => {delete o.shapes.selected}), /Bad shapes/],
    [raw(o => {o.meanings.links.idle = 'lava'}), /Invalid material/], [raw(o => {o.meanings.links.extra = 'jelly'}), /Bad material/],
    [raw(o => {delete o.meanings.links.idle}), /Bad material/], [raw(o => {o.meanings.active = 'yes'}), /Invalid material/],
    [raw(o => {o.meanings.haptic = 1}), /Invalid material/], [raw(o => {o.meanings.extra = 1}), /Bad material/],
  ]
  for (const [input, re] of rejects) assert.throws(() => readArchive(input), re, input.slice(0, 80))
  const many = shelf('star', 'heart', 'crown', 'moth', 'lotus', 'kite', 'eye', 'orbit', 'wave', 'moon', 'owl', 'gem')
  assert.equal(readArchive(text({shapes: {items: many, selected: null}})).shapes.items.length, 12) // 12 is the studio capacity
  assert.throws(() => readArchive(raw(o => {o.shapes.items.push({id: 'extra-one', mask: many[0].mask})}, text({shapes: {items: many, selected: null}}))), /Invalid saved shape rack/)
  assert.throws(() => writeArchive(parts({look: {...makeLook(), mood: 'x'}})), /Bad mood/)
  assert.ok(t) // untouched
})

test('prototype keys and control characters are refused', () => {
  const t = text()
  for (const [k, where] of [['__proto__', 'top'], ['constructor', 'look'], ['prototype', 'shapes'], ['__proto__', 'links']]) {
    const bad = where === 'top' ? t.replace('{', `{"${k}":{"polluted":1},`)
      : where === 'look' ? t.replace('"look": {', `"look": {"${k}":1,`)
      : where === 'shapes' ? t.replace('"shapes": {', `"shapes": {"${k}":1,`)
      : t.replace('"links": {', `"links": {"${k}":1,`)
    assert.throws(() => readArchive(bad), /reserved key/, k + ' ' + where)
    assert.equal({}.polluted, undefined)
  }
  assert.equal(Object.getPrototypeOf(readArchive(t).look), Object.prototype)
  const ids = text({shapes: {items: shelf('moth'), selected: null}})
  for (const bad of ['mo\u0000th', 'mo th', 'MOTH', 'mo​th', 'móth'])
    assert.throws(() => readArchive(raw(o => {o.shapes.items[0].id = bad}, ids)), /shape ID|Invalid/, JSON.stringify(bad))
  assert.throws(() => readArchive(raw(o => {o.look.names.head = '\u0000'})), /Bad/)
  assert.ok(readArchive('﻿' + t)) // a BOM from an editor is tolerated
})

test('private heads, licenses, credentials and authority never enter', () => {
  const t = text()
  for (const k of ['heads', 'head', 'glb', 'geometry', 'license', 'licenses', 'credentials', 'token', 'apiKey', 'api_key', 'password', 'capabilities', 'permissions',
    'packs', 'pack', 'drafts', 'draft', 'messages', 'server', 'commands', 'code', 'script', 'url', 'path'])
    assert.throws(() => readPortable(raw(o => {o[k] = 1})), /never include/, k)
  assert.throws(() => readPortable(raw(o => {o.shapes.heads = []})), /"heads"/)
  assert.throws(() => readPortable(raw(o => {o.look.license = 'x'})), /"license"/)
  assert.throws(() => readPortable(raw(o => {o.meanings.links.token = 'jelly'})), /"token"/)
  assert.throws(() => readPortable(raw(o => {o.shapes.items[0].glb = 'x.glb'})), /"glb"/)
  assert.throws(() => readPortable(JSON.stringify({...makeLook(), heads: [{index: 0, rows: ['1']}]})), /"heads"/) // a legacy look carrying heads
  // the writer cannot emit them either: unknown fields never survive canonicalisation
  const out = writeArchive({...parts(), heads: [1], token: 'x', look: makeLook()})
  assert.deepEqual(Object.keys(JSON.parse(out)), ['format', 'version', 'look', 'shapes', 'meanings'])
  assert.ok(!/heads|token|license|glb/i.test(out))
  assert.ok(!/[A-Za-z]:[\\/]|https?:|\\u00/.test(out))
  assert.ok(t)
})

test('oversized data is refused without parsing', () => {
  assert.throws(() => readPortable('x'.repeat(MAX_CHARS + 1)), /too large/)
  assert.throws(() => readPortable(' '.repeat(MAX_CHARS) + '{}'), /too large/)
  assert.throws(() => readPortable('['.repeat(MAX_CHARS)), /not valid JSON/) // depth bomb under the cap
  assert.throws(() => readArchive(raw(o => {o.look.names.head = 'a'.repeat(5000)})), /Bad|too large/)
  assert.throws(() => readArchive(raw(o => {o.shapes.items = Array.from({length: 500}, () => ({id: 'a', mask: '#'.repeat(169)}))})), /too large|Invalid saved shape rack/)
  assert.throws(() => readPortable(JSON.stringify({a: 'b'.repeat(MAX_CHARS)})), /too large/)
})

test('preview describes exactly what would change and touches nothing', () => {
  const {s, adapter} = app()
  const before = world(s)
  const incoming = readArchive(text({look: {...makeLook('roman'), mood: 'space'}}))
  const plan = planImport(readCurrent(adapter), incoming)
  assert.equal(plan.changes, 3)
  const by = Object.fromEntries(plan.sections.map(x => [x.key, x]))
  assert.ok(by.look.lines.includes('Theme: greek → roman') && by.look.lines.includes('Mood: violet → space'))
  assert.ok(by.look.lines.some(l => l.startsWith('Name head: "Zeus" → "Jupiter"')))
  assert.deepEqual(by.shapes.lines, ['Adds shape "moth"', 'Adds shape "owl"', 'Removes shape "star" (not in the file)', 'Selected shape: none → "owl" (shown now; the choice itself is not kept after a reload)'])
  assert.deepEqual(by.meanings.lines, ['Match material to task: off → on'])
  assert.match(plan.summary, /^Replace look, personal shapes, material meanings\?/)
  assert.equal(world(s), before)
  assert.equal(s.calls.length, 0)
  // identical file: nothing to do
  const same = planImport(readCurrent(adapter), readArchive(writeArchive(readCurrent(adapter))))
  assert.equal(same.changes, 0);assert.equal(same.summary, 'Nothing would change.')
  // a legacy look leaves shapes and meanings alone
  const legacy = planImport(readCurrent(adapter), readPortable(writeLegacyLook({...makeLook(), mood: 'city'})))
  assert.deepEqual(legacy.sections.map(x => x.change), ['changed', 'kept', 'kept'])
  // a damaged current shelf is blocked, never overwritten
  const bad = app({shelf: 'damaged'})
  const blocked = planImport(readCurrent(bad.adapter), incoming)
  assert.equal(blocked.sections.find(x => x.key === 'shapes').change, 'blocked')
  const r = applyImport(bad.adapter, incoming)
  assert.equal(bad.s.shelf, 'damaged');assert.ok(!bad.s.calls.includes('setShelf'))
  assert.equal(r.status, 'applied');assert.equal(r.sections[1].status, 'blocked')
  assert.throws(() => exportForge(bad.adapter), /Cannot export/)
  // selection is only reported for personal shapes
  const builtin = app({selected: 'firebird'})
  assert.equal(readCurrent(builtin.adapter).shapes.selected, null)
})

test('apply replaces, reports the truth, and rollback restores exactly', () => {
  const {s, adapter} = app({selected: 'star'})
  const before = world(s)
  const r = applyImport(adapter, readArchive(text()))
  assert.equal(r.status, 'applied')
  assert.deepEqual(r.sections.map(x => x.status), ['unchanged', 'saved', 'saved']) // look already stock greek
  assert.deepEqual(s.shelf.map(i => i.id), ['moth', 'owl']);assert.equal(s.selected, 'owl');assert.equal(s.meaning.active, true)
  assert.ok(Object.isFrozen(r.snapshot) && Object.isFrozen(r.snapshot.shapes.items[0]))
  const undone = rollback(adapter, r.snapshot)
  assert.equal(undone.status, 'restored')
  assert.equal(world(s), before)
  assert.equal(rollback(adapter, JSON.parse(JSON.stringify(r.snapshot))).status, 'restored') // plain copy works too
  // a second apply of the same file is a no-op and writes nothing
  applyImport(adapter, readArchive(text()))
  s.calls.length = 0
  assert.equal(applyImport(adapter, readArchive(text())).status, 'nothing')
  assert.equal(s.calls.length, 0)
  // a damaged undo record changes nothing
  s.calls.length = 0
  assert.equal(rollback(adapter, {look: {mood: 'x'}, shapes: null, meanings: null}).status, 'rollback-incomplete')
  assert.equal(s.calls.length, 0)
})

test('stale preview: if Forge changed since, nothing is written', () => {
  const {s, adapter} = app()
  const incoming = readArchive(text())
  const {fingerprint} = planImport(readCurrent(adapter), incoming)
  s.look = {...s.look, mood: 'city'}
  const before = world(s)
  const r = applyImport(adapter, incoming, {expect: fingerprint})
  assert.equal(r.status, 'stale');assert.equal(world(s), before);assert.equal(s.calls.length, 0)
})

test('partial failure rolls back what was written and says so', () => {
  const incoming = readArchive(text({look: makeLook('roman')}))
  for (const name of ['setShelf', 'setSelected', 'setMeaning']) {
    const {s, adapter} = app()
    const before = world(s)
    s.fail[name] = true
    const r = applyImport(adapter, incoming)
    assert.equal(r.status, 'rolled-back', name)
    assert.ok(r.sections.every(x => x.status !== 'rollback-failed'), name)
    assert.equal(world(s), before, name + ' restored')
    assert.match(r.message, new RegExp(name + ' broke'))
    assert.match(r.message, /Nothing was replaced/)
  }
  // failure in the middle skips the rest
  const mid = app();mid.s.fail.setShelf = true
  const m = applyImport(mid.adapter, incoming)
  assert.deepEqual(m.sections.map(x => x.status), ['rolled-back', 'failed', 'skipped'])
  assert.ok(!mid.s.calls.includes('setMeaning'))
  // restore also fails: be honest about it
  const hard = app()
  const base = hard.adapter.setLook
  let n = 0
  hard.adapter.setLook = v => {if (++n > 1) throw Error('disk gone'); return base(v)}
  hard.s.fail.setShelf = true
  const h = applyImport(hard.adapter, incoming)
  assert.equal(h.status, 'rollback-incomplete');assert.match(h.message, /look could not be restored/)
  assert.equal(h.sections[0].status, 'rollback-failed')
  // an adapter that does not say whether it saved is a failure, not a success
  const vague = app()
  vague.adapter.setMeaning = v => {vague.s.meaning = v}
  const before = world(vague.s)
  const vr = applyImport(vague.adapter, incoming)
  // its rollback cannot say it saved either, so the result must not claim nothing was replaced
  assert.equal(vr.status, 'rollback-unsaved');assert.match(vr.message, /did not say/);assert.doesNotMatch(vr.message, /Nothing was replaced/)
  assert.equal(world(vague.s), before.replace(/\n/g, ''))
  // a setter that changes state and then throws (without flagging partial) is still rolled back
  const liar = app()
  const lbefore = world(liar.s)
  let once = true
  liar.adapter.setShelf = v => {liar.s.shelf = v; if (once) {once = false; throw Error('late throw')} return true}
  const lr = applyImport(liar.adapter, incoming)
  assert.equal(world(liar.s), lbefore, 'shelf put back');assert.equal(lr.status, 'rolled-back')
  // a shelf that cannot be written is refused by the state adapter (see below), a missing setter by the panel
  assert.throws(() => readCurrent({}), /incomplete/)
})

test('storage failure is reported as session-only, never as saved', () => {
  const {s, adapter} = app({persist: false})
  const r = applyImport(adapter, readArchive(text({look: makeLook('roman')})))
  assert.equal(r.status, 'session-only')
  assert.ok(r.sections.every(x => x.status === 'session-only'))
  assert.match(r.message, /did not keep look, personal shapes, material meanings/)
  assert.match(r.message, /lost when this page reloads/)
  assert.ok(!/saved on this device/i.test(r.message))
  assert.equal(s.look.theme, 'roman')
  const u = rollback(adapter, r.snapshot)
  assert.equal(u.status, 'session-only');assert.match(u.message, /did not keep/)
})

test('stateAdapter verifies storage by reading it back', () => {
  const mem = () => {const m = new Map(); return {m, getItem: k => m.get(k) ?? null, setItem: (k, v) => {m.set(k, v)}}}
  const good = mem()
  const state = {look: makeLook(), meaning: meaning()}
  const linksObj = state.meaning.links
  let shelfEvents = 0
  const adapter = stateAdapter({state, storage: good, afterShelf: () => {shelfEvents++}, refresh: () => {},
    applyLook: look => {state.look = look; good.setItem('hexgenie.v1.look', JSON.stringify(look))}})
  const r = applyImport(adapter, readArchive(text({look: makeLook('chinese')})))
  assert.equal(r.status, 'applied')
  assert.equal(state.look.theme, 'chinese')
  assert.equal(state.meaning.links, linksObj, 'meaning mutated in place, identity kept')
  assert.equal(state.meaning.active, true)
  assert.equal(shelfEvents, 1)
  assert.equal(JSON.parse(good.m.get('hexgenie.v1.forgeShapes')).version, 1)
  assert.deepEqual(readCurrent(adapter).shapes.items.map(i => i.id), ['moth', 'owl'])
  assert.equal(rollback(adapter, r.snapshot).status, 'restored')
  assert.deepEqual(readCurrent(adapter).shapes.items, [])
  // quota: setItem throws -> shelf is refused (the studio could not show it), look/meaning restored
  const full = mem(), orig = full.setItem
  const st2 = {look: makeLook(), meaning: meaning()}
  const a2 = stateAdapter({state: st2, storage: full, applyLook: look => {st2.look = look; orig(  'hexgenie.v1.look', JSON.stringify(look))}})
  full.setItem = (k, v) => {if (k.endsWith('forgeShapes')) throw Error('quota'); orig(k, v)}
  const w = applyImport(a2, readArchive(text({look: makeLook('chinese')})))
  assert.equal(w.status, 'rolled-back');assert.match(w.message, /shelf was not changed/)
  assert.equal(st2.look.theme, 'greek');assert.equal(st2.meaning.active, false)
  // silent drop: setItem "succeeds" but nothing is kept -> report false, not true
  assert.equal(writeKey({setItem() {}, getItem: () => null}, 'x', {a: 1}), false)
  assert.equal(writeKey({setItem() {throw Error('q')}, getItem: () => null}, 'x', 1), false)
  assert.equal(writeKey(mem(), 'x', {a: 1}), true)
  // look not persisted -> session-only
  const st3 = {look: makeLook(), meaning: meaning()}
  const a3 = stateAdapter({state: st3, storage: mem(), applyLook: look => {st3.look = look}})
  assert.equal(applyImport(a3, readPortable(writeLegacyLook(makeLook('hindu')))).status, 'session-only')
})

test('stateAdapter: storage that throws never yields a false "Nothing was replaced"', () => {
  const mem = () => {const m = new Map(); return {m, getItem: k => m.get(k) ?? null, setItem: (k, v) => {m.set(k, v)}}}
  // SecurityError on every access; applyLook behaves like places.mjs change(): it swallows storage errors
  const deny = {getItem() {throw Object.assign(Error('denied'), {name: 'SecurityError'})}, setItem() {throw Object.assign(Error('denied'), {name: 'SecurityError'})}}
  const st = {look: makeLook('greek'), meaning: meaning()}
  const a = stateAdapter({state: st, storage: deny, applyLook: look => {st.look = look; try {deny.setItem('hexgenie.v1.look', JSON.stringify(look))} catch {}}})
  const r = applyImport(a, readPortable(writeLegacyLook(makeLook('roman'))))
  if (/Nothing was replaced/.test(r.message)) assert.equal(st.look.theme, 'greek', 'claimed nothing replaced, so the look must be back')
  assert.equal(r.status, 'session-only');assert.equal(st.look.theme, 'roman');assert.match(r.message, /lost when this page reloads/)
  // look persists, shelf hits quota, then storage stays full during rollback: the disk still holds the import
  const full = mem(), put = full.setItem
  const s2 = {look: makeLook('greek'), meaning: meaning()}
  let quota = false
  full.setItem = (k, v) => {if (quota || k.endsWith('forgeShapes')) {quota = true; throw Error('QuotaExceededError')} put(k, v)}
  const a2 = stateAdapter({state: s2, storage: full, applyLook: look => {s2.look = look; try {full.setItem('hexgenie.v1.look', JSON.stringify(look))} catch {}}})
  const w = applyImport(a2, readArchive(text({look: makeLook('roman')})))
  assert.equal(s2.look.theme, 'greek', 'live look restored')
  assert.equal(JSON.parse(full.m.get('hexgenie.v1.look')).theme, 'roman', 'the device still holds the import')
  assert.equal(w.status, 'rollback-unsaved');assert.doesNotMatch(w.message, /Nothing was replaced/)
  assert.match(w.message, /Look was restored for this session/);assert.match(w.message, /may come back when this page reloads/)
  assert.equal(w.sections[0].status, 'rollback-unsaved')
  // a corrupt stored shelf wrapper is blocked, exactly as the studio would reject it
  for (const bad of ['{"version":99,"items":[]}', '{"version":1,"items":[],"extra":1}']) {
    const m = mem();m.setItem('hexgenie.v1.forgeShapes', bad)
    const plan = planImport(readCurrent(stateAdapter({state: {look: makeLook(), meaning: meaning()}, storage: m, applyLook: () => {}})), readArchive(text()))
    assert.equal(plan.sections.find(x => x.key === 'shapes').change, 'blocked', bad)
  }
})

// ---- UI against a tiny fake DOM ----
class Node {
  constructor(tag) {this.tag = tag; this.kids = []; this.hidden = false; this._t = ''}
  append(...k) {this.kids.push(...k.map(x => typeof x === 'string' ? Object.assign(new Node('#text'), {_t: x}) : x))}
  replaceChildren(...k) {this.kids = []; this.append(...k)}
  setAttribute(k, v) {(this.attrs ??= {})[k] = v}
  focus() {Node.focused = this}
  get textContent() {return this.tag === '#text' ? this._t : this.kids.length ? this.kids.map(k => k.textContent).join('') : this._t}
  set textContent(v) {this.kids = []; this._t = String(v)}
  all(f, out = []) {if (f(this)) out.push(this); this.kids.forEach(k => k.all(f, out)); return out}
}
globalThis.document = {createElement: t => new Node(t)}
function ui(a, over = {}) {
  const seen = {downloads: [], changed: 0}
  const el = (tag, attr = {}, ...k) => {const n = new Node(tag); for (const [x, v] of Object.entries(attr)) x.startsWith('aria-') ? n.setAttribute(x, v) : n[x] = v; n.append(...k); return n}
  const button = (label, fn, cls = '') => el('button', {className: cls, onclick: fn}, label)
  const nodes = portablePanel(a, {initial: over.initial, onChange: r => {seen.changed++; seen.report = r}, ui: {
    button, fileButton: button, upload: (label, accept, limit, fn) => {seen.pick = fn; seen.limit = limit; return el('div', {}, label)},
    download: (name, content, mime) => seen.downloads.push({name, content, mime}), ...over.ui}})
  const root = el('div', {}, ...nodes)
  const btn = label => root.all(n => n.tag === 'button' && n.textContent === label)[0]
  const status = root.all(n => n.role === 'status')[0]
  const review = root.all(n => n.className === 'pf-review')[0]
  return {root, btn, status, review, seen}
}

test('panel: preview, cancel, confirm, undo — nothing changes before Replace', async () => {
  const {s, adapter} = app()
  const before = world(s)
  const p = ui(adapter)
  assert.equal(p.review.hidden, true)
  assert.equal(p.btn('Replace with this file'), undefined)
  p.seen.pick(text())
  assert.equal(p.review.hidden, false)
  assert.equal(Node.focused, p.review)
  assert.match(p.review.textContent, /Review before|Forge file/)
  assert.match(p.review.textContent, /Adds shape "moth"/)
  assert.match(p.status.textContent, /Nothing has been replaced yet/)
  assert.equal(world(s), before);assert.equal(s.calls.length, 0)
  // Cancel
  p.btn('Cancel').onclick()
  assert.equal(p.review.hidden, true);assert.equal(world(s), before)
  assert.match(p.status.textContent, /canceled. Nothing changed/)
  // Escape also cancels
  p.seen.pick(text());p.review.onkeydown({key: 'Escape', stopPropagation() {}})
  assert.equal(p.review.hidden, true);assert.equal(s.calls.length, 0)
  // Confirm
  p.seen.pick(text())
  p.btn('Replace with this file').onclick()
  assert.equal(p.review.hidden, true)
  assert.match(p.status.textContent, /^Replaced personal shapes, material meanings\. You can undo/)
  assert.deepEqual(s.shelf.map(i => i.id), ['moth', 'owl']);assert.equal(p.seen.changed, 1)
  assert.match(p.root.textContent, /Personal shapes: Saved on this device/)
  // Undo
  p.btn('Undo import').onclick()
  assert.equal(world(s), before);assert.equal(p.btn('Undo import'), undefined)
  assert.match(p.status.textContent, /Restored what you had/);assert.equal(p.seen.changed, 2)
})

test('panel: bad files, no-op files, failures and stale previews are explained', () => {
  const {s, adapter} = app()
  const p = ui(adapter)
  for (const bad of ['nope', raw(o => {o.heads = []}), '', 'x'.repeat(MAX_CHARS + 1)]) {
    p.seen.pick(bad)
    assert.equal(p.review.hidden, true)
    assert.match(p.status.textContent, /^Could not read that file\. Nothing changed\./)
  }
  assert.match((p.seen.pick(raw(o => {o.heads = []})), p.status.textContent), /"heads"/)
  assert.equal(s.calls.length, 0)
  // no change: no Replace button, Cancel only
  p.seen.pick(writeArchive(readCurrent(adapter)))
  assert.match(p.review.textContent, /Nothing would change/)
  assert.equal(p.btn('Replace with this file'), undefined);assert.ok(p.btn('Cancel'))
  p.btn('Cancel').onclick()
  // failure mid-import
  s.fail.setMeaning = true
  p.seen.pick(text({look: makeLook('roman')}))
  p.btn('Replace with this file').onclick()
  assert.match(p.status.textContent, /Everything was restored/);assert.equal(s.look.theme, 'greek');assert.equal(p.btn('Undo import'), undefined)
  // stale: state moves between preview and confirm
  s.fail = {}
  p.seen.pick(text())
  s.look = {...s.look, mood: 'city'}
  const frozenWorld = world(s)
  p.btn('Replace with this file').onclick()
  assert.match(p.status.textContent, /changed after the preview/);assert.equal(world(s), frozenWorld)
  // exports
  p.btn('Export Forge').onclick()
  assert.equal(p.seen.downloads.length, 1)
  assert.equal(p.seen.downloads[0].name, 'HexGenie-forge.json');assert.equal(readArchive(p.seen.downloads[0].content).look.mood, 'city')
  p.btn('Export look only').onclick()
  assert.equal(p.seen.downloads[1].content, JSON.stringify(s.look, null, 2))
  assert.equal(p.seen.limit, MAX_CHARS)
  s.shelf = 'damaged'
  p.btn('Export Forge').onclick()
  assert.match(p.status.textContent, /Cannot export/);assert.equal(p.seen.downloads.length, 2)
})

test('panel: user text is only ever shown as text', () => {
  const look = makeLook(); look.names.head = 'A&B "quote" \'x\''
  const {adapter} = app()
  const p = ui(adapter)
  p.seen.pick(text({look}))
  assert.match(p.review.textContent, /"A&B "quote" 'x'"/)
  const src = readFileSync(new URL('./portable-forge.mjs', import.meta.url), 'utf8')
  for (const banned of [/innerHTML|outerHTML|insertAdjacentHTML|document\.write/, /\beval\s*\(|new Function|import\s*\(/, /\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|navigator\./, /Math\.random|Date\.now/])
    assert.ok(!banned.test(src), String(banned))
})

test('panel: a re-render keeps the result and the Undo button through `initial`', () => {
  const {s, adapter} = app()
  const before = world(s)
  const first = ui(adapter)
  first.seen.pick(text());first.btn('Replace with this file').onclick()
  const report = first.seen.report
  assert.match(report.message, /^Replaced/);assert.ok(report.snapshot)
  const again = ui(adapter, {initial: report}) // what the app does after navigate('forge', false)
  assert.match(again.status.textContent, /^Replaced/)
  again.btn('Undo import').onclick()
  assert.equal(world(s), before);assert.equal(again.seen.report.snapshot, null)
  assert.equal(ui(adapter, {initial: {message: 5}}).status.textContent, '') // junk initial is ignored
})
