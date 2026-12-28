// Portable Forge: one strict, versioned JSON archive of what the user made in the Forge.
// Carries ONLY: the validated Look, the personal shape shelf (+ which one is selected) and the
// material meaning links. Never: licenses, GLB/private head geometry, credentials, names kept
// outside the look, server capabilities, raw drafts, pack authority, commands, code, permissions.
// Everything read is parsed as JSON, shape-checked against fixed keys and REBUILT through the
// project validators (readLook, readShelf, readMeaning); nothing imported is passed through.
// Import is a replace of whole sections, so it is previewed, confirmed, undoable and truthful
// about storage. Pure functions first, then a small DOM creator. No network, no eval.
import {readLook} from './world.mjs'
import {readShelf} from './forge-studio.mjs'
import {readMeaning} from './material-controls.mjs'
import * as controls from './controls.mjs'

export const FORMAT = 'hexgenie-forge'
export const VERSION = 1
export const MAX_CHARS = 32768 // a full archive is ~4 KB; the cap only bounds hostile input
const ARCHIVE_KEYS = ['format', 'version', 'look', 'shapes', 'meanings']
const SHAPES_KEYS = ['items', 'selected']
const MEANING_KEYS = ['active', 'haptic', 'links']
const LINK_KEYS = ['idle', 'busy', 'saved', 'private', 'stream', 'document']
const LINK_LABEL = {idle: 'Ready', busy: 'Working', saved: 'Saved', private: 'Resting', stream: 'Speaking', document: 'Documents'}
const SECTIONS = ['look', 'shapes', 'meanings']
const SECTION_LABEL = {look: 'Look', shapes: 'Personal shapes', meanings: 'Material meanings'}
const ID = /^[-a-z0-9]{1,32}$/ // same rule as the shape reader

// Keys a Forge file must never carry (checked at any depth <= 6 before the schema check, so the
// message says why). Matched case-insensitively with - and _ removed.
const EXCLUDED = ['head', 'heads', 'glb', 'geometry', 'mesh', 'license', 'licenses', 'licence', 'credential', 'credentials',
  'token', 'tokens', 'secret', 'password', 'apikey', 'key', 'capability', 'capabilities', 'permission', 'permissions',
  'pack', 'packs', 'draft', 'drafts', 'message', 'messages', 'server', 'command', 'commands', 'code', 'script', 'url', 'path']
const excluded = new Set(EXCLUDED)
const PROTO = new Set(['__proto__', 'constructor', 'prototype'])

const own = (o, k) => Object.hasOwn(o, k)
const plain = v => v !== null && typeof v === 'object' && !Array.isArray(v) && [Object.prototype, null].includes(Object.getPrototypeOf(v))
const exact = (o, keys) => plain(o) && Object.keys(o).length === keys.length && keys.every(k => own(o, k))
const need = (ok, message) => { if (!ok) throw Error(message) }

function scan(v, depth = 0) {
  if (v === null || typeof v !== 'object' || depth > 6) return
  if (Array.isArray(v)) return v.forEach(x => scan(x, depth + 1))
  for (const k of Object.keys(v)) {
    need(!PROTO.has(k), 'This file uses a reserved key and was rejected.')
    const norm = k.toLowerCase().replace(/[-_]/g, '')
    need(!excluded.has(norm), `This file carries "${EXCLUDED.find(x => x === norm)}", which Forge files never include.`)
    // look.names / look.places use role and place names as keys (head, messages...): the look validator owns those.
    if (k !== 'names' && k !== 'places') scan(v[k], depth + 1)
  }
}
function parseText(text) {
  need(typeof text === 'string' && text.length > 0, 'Choose a Forge file.')
  need(text.length <= MAX_CHARS, 'That file is too large to be a Forge file.')
  if (text.charCodeAt(0) === 0xFEFF) text = text.slice(1)
  let v
  try { v = JSON.parse(text) } catch { throw Error('That file is not valid JSON.') }
  need(plain(v), 'That file is not a Forge or look file.')
  scan(v)
  return {v, text}
}

// ---- Section validators: each returns a fresh canonical value or throws. ----
export function canonLook(v) { return readLook(JSON.stringify(v)) }
export function canonShapes(v) {
  need(exact(v, SHAPES_KEYS) && Array.isArray(v.items), 'Bad shapes section.')
  const items = readShelf(JSON.stringify({version: 1, items: v.items})).map(({id, mask}) => ({id, mask}))
  const selected = v.selected
  need(selected === null || (typeof selected === 'string' && ID.test(selected) && items.some(i => i.id === selected)),
    'The selected shape is not on the shelf.')
  return {items, selected}
}
export function canonMeanings(v) {
  need(exact(v, MEANING_KEYS) && exact(v.links, LINK_KEYS), 'Bad material meanings.')
  const m = readMeaning(JSON.stringify(v)) // the project validator also checks every material name
  return {active: m.active, haptic: m.haptic, links: Object.fromEntries(LINK_KEYS.map(k => [k, m.links[k]]))}
}

// ---- Schema read / write ----
export function writeArchive({look, shapes, meanings}) {
  const text = JSON.stringify({format: FORMAT, version: VERSION, look: canonLook(look), shapes: canonShapes(shapes), meanings: canonMeanings(meanings)}, null, 2) + '\n'
  need(text.length <= MAX_CHARS, 'This Forge is too large to export.')
  return text
}
// Reads a Forge archive OR a legacy look-only file. Returns {kind, look, shapes, meanings}
// where shapes/meanings are null for a legacy look (those sections are then left alone).
export function readPortable(text) {
  const {v, text: clean} = parseText(text)
  if (!own(v, 'format')) return {kind: 'look', look: readLook(clean), shapes: null, meanings: null}
  need(exact(v, ARCHIVE_KEYS), 'That Forge file has the wrong fields.')
  need(v.format === FORMAT, 'That is not a Troll OS Forge file.')
  need(Number.isInteger(v.version) && v.version >= 1, 'Bad Forge file version.')
  need(v.version === VERSION, 'This Forge file is from a newer version and cannot be read here.')
  return {kind: 'archive', look: canonLook(v.look), shapes: canonShapes(v.shapes), meanings: canonMeanings(v.meanings)}
}
export function readArchive(text) {
  const r = readPortable(text)
  need(r.kind === 'archive', 'That is a look file, not a Forge archive.')
  return r
}
// The legacy look file, byte-compatible with places.mjs "Export look".
export const writeLegacyLook = look => JSON.stringify(canonLook(look), null, 2)

// ---- Adapter: how the app exposes its live state. See portable-forge.md. ----
const METHODS = ['getLook', 'setLook', 'getShelf', 'setShelf', 'getSelected', 'setSelected', 'getMeaning', 'setMeaning']
function checkAdapter(a) {
  need(a && METHODS.every(m => typeof a[m] === 'function'), 'Portable Forge adapter is incomplete.')
}
// Setters must return exactly true (saved to device storage) or false (applied for this session
// only), or throw (not applied). Anything else is an adapter bug and is treated as a failure.
const call = (a, name, ...args) => {
  const r = a[name](...structuredClone(args))
  if (r !== true && r !== false) { // it may well have written: treat as half-applied so it is restored
    throw Object.assign(Error('The adapter did not say whether it saved.'), {partial: true})
  }
  return r
}
const guard = fn => { try { return {v: fn()} } catch (e) { return {e: e.message} } }

// Current state, canonical, per section. A section that cannot be read is `null` with a reason
// in `problems`, and is then never overwritten by an import.
export function readCurrent(a) {
  checkAdapter(a)
  const cur = {look: null, shapes: null, meanings: null, problems: {}}
  const look = guard(() => canonLook(a.getLook()))
  look.e ? cur.problems.look = look.e : cur.look = look.v
  const shapes = guard(() => {
    const items = canonShapes({items: a.getShelf(), selected: null}).items
    const sel = a.getSelected()
    return {items, selected: typeof sel === 'string' && items.some(i => i.id === sel) ? sel : null}
  })
  shapes.e ? cur.problems.shapes = shapes.e : cur.shapes = shapes.v
  const meanings = guard(() => canonMeanings(a.getMeaning()))
  meanings.e ? cur.problems.meanings = meanings.e : cur.meanings = meanings.v
  return cur
}
const fingerprint = cur => JSON.stringify([cur.look, cur.shapes, cur.meanings, cur.problems])

export function exportForge(a) {
  const cur = readCurrent(a)
  const bad = SECTIONS.filter(k => cur.problems[k])
  need(!bad.length, `Cannot export: ${bad.map(k => SECTION_LABEL[k]).join(', ')} could not be read (${bad.map(k => cur.problems[k]).join('; ')}).`)
  return writeArchive(cur)
}

// ---- Preview ----
const show = v => `"${v}"`
const onOff = v => v ? 'on' : 'off'
function diffLook(a, b) {
  const out = []
  for (const k of ['theme', 'mood', 'material', 'ramp']) if (a[k] !== b[k]) out.push(`${k[0].toUpperCase() + k.slice(1)}: ${a[k]} → ${b[k]}`)
  for (const g of ['names', 'places']) for (const k of Object.keys(a[g])) if (a[g][k] !== b[g][k]) out.push(`${g === 'names' ? 'Name' : 'Place'} ${k}: ${show(a[g][k])} → ${show(b[g][k])}`)
  return out
}
function diffShapes(a, b) {
  const out = [], old = new Map(a.items.map(i => [i.id, i.mask])), next = new Map(b.items.map(i => [i.id, i.mask]))
  for (const [id, mask] of next) out.push(!old.has(id) ? `Adds shape ${show(id)}` : old.get(id) !== mask ? `Changes shape ${show(id)}` : null)
  for (const id of old.keys()) if (!next.has(id)) out.push(`Removes shape ${show(id)} (not in the file)`)
  const filtered = out.filter(Boolean)
  const reordered = a.items.map(i => i.id).join() !== b.items.map(i => i.id).join()
  if (!filtered.length && reordered) filtered.push('Changes the shelf order')
  if (a.selected !== b.selected) filtered.push(`Selected shape: ${a.selected ? show(a.selected) : 'none'} → ${b.selected ? show(b.selected) : 'none'} (shown now; the choice itself is not kept after a reload)`)
  return filtered
}
function diffMeanings(a, b) {
  const out = []
  if (a.active !== b.active) out.push(`Match material to task: ${onOff(a.active)} → ${onOff(b.active)}`)
  if (a.haptic !== b.haptic) out.push(`Vibrate on touch: ${onOff(a.haptic)} → ${onOff(b.haptic)}`)
  for (const k of LINK_KEYS) if (a.links[k] !== b.links[k]) out.push(`${LINK_LABEL[k]}: ${a.links[k]} → ${b.links[k]}`)
  return out
}
const DIFF = {look: diffLook, shapes: diffShapes, meanings: diffMeanings}

// plan = what WOULD change. Pure; touches nothing. section.change: same | changed | kept | blocked.
export function planImport(cur, incoming) {
  const sections = SECTIONS.map(key => {
    const label = SECTION_LABEL[key]
    if (!incoming[key]) return {key, label, change: 'kept', lines: ['Not in this file. Stays as it is.']}
    if (cur.problems[key]) return {key, label, change: 'blocked', lines: [`Your current ${label.toLowerCase()} could not be read (${cur.problems[key]}), so it will not be replaced.`]}
    const lines = DIFF[key](cur[key], incoming[key])
    return {key, label, change: lines.length ? 'changed' : 'same', lines: lines.length ? lines : ['Already matches.']}
  })
  const changes = sections.filter(s => s.change === 'changed').length
  const blocked = sections.filter(s => s.change === 'blocked').length
  const summary = changes
    ? `Replace ${sections.filter(s => s.change === 'changed').map(s => s.label.toLowerCase()).join(', ')}?${blocked ? ' Some sections are blocked and stay as they are.' : ''}`
    : blocked ? 'Nothing can be replaced.' : 'Nothing would change.'
  return {sections, changes, summary, fingerprint: fingerprint(cur)}
}

// ---- Apply, rollback ----
const WRITE = {
  look: (a, v) => call(a, 'setLook', v),
  shapes: (a, v) => { // a throw from setSelected leaves the shelf already written: flag it so it is restored
    const r = call(a, 'setShelf', v.items)
    try { return call(a, 'setSelected', v.selected) && r } catch (e) { e.partial = true; throw e }
  },
  meanings: (a, v) => call(a, 'setMeaning', v),
}
const frozen = v => (v && typeof v === 'object' && Object.values(v).forEach(frozen), Object.freeze(v))
const snapshotOf = cur => frozen(structuredClone({look: cur.look, shapes: cur.shapes, meanings: cur.meanings}))
const names = keys => keys.map(k => SECTION_LABEL[k].toLowerCase()).join(', ')
const cap = t => t[0].toUpperCase() + t.slice(1)

// Restore the given sections. Returns {restored: Map(key -> true (saved) | false (session only / unconfirmed)), failed: Map(key -> why)}.
function restore(a, snap, keys) {
  const failed = new Map(), restored = new Map()
  for (const key of [...keys].reverse()) {
    if (!snap[key]) continue
    let saved = false, err = ''
    try { saved = WRITE[key](a, snap[key]) } catch (e) { err = e.message }
    // Trust the live state, not the setter: it counts as restored only if it now reads back as the snapshot.
    if (JSON.stringify(readCurrent(a)[key]) === JSON.stringify(snap[key])) restored.set(key, saved)
    else failed.set(key, err || 'It did not read back as it was.')
  }
  return {restored, failed}
}

// Replaces every section the plan marks "changed". On any failure it restores what it touched.
// `expect` is plan.fingerprint from the preview: if Forge changed since, nothing is written.
export function applyImport(a, incoming, {expect} = {}) {
  const cur = readCurrent(a), plan = planImport(cur, incoming)
  if (expect !== undefined && expect !== plan.fingerprint)
    return {status: 'stale', message: 'Forge changed after the preview. Nothing was replaced. Review the file again.', sections: [], snapshot: null}
  const snapshot = snapshotOf(cur)
  if (!plan.changes) return {status: 'nothing', message: 'Nothing changed.', sections: plan.sections.map(s => ({key: s.key, status: s.change === 'blocked' ? 'blocked' : 'unchanged', message: s.lines[0]})), snapshot}
  const out = new Map(plan.sections.map(s => [s.key, {key: s.key, status: s.change === 'blocked' ? 'blocked' : 'unchanged', message: s.lines[0]}]))
  const attempted = []
  let failure = null
  for (const s of plan.sections.filter(s => s.change === 'changed')) {
    if (failure) { out.set(s.key, {key: s.key, status: 'skipped', message: 'Not attempted.'}); continue }
    attempted.push(s.key)
    try {
      const saved = WRITE[s.key](a, incoming[s.key])
      out.set(s.key, {key: s.key, status: saved ? 'saved' : 'session-only', message: saved ? 'Saved on this device.' : 'Applied for this session only. Device storage did not keep it.'})
    } catch (e) { // trust the live state, not the throw: a section that no longer reads back as before gets restored
      const untouched = !e.partial && JSON.stringify(readCurrent(a)[s.key]) === JSON.stringify(snapshot[s.key])
      failure = e.message; out.set(s.key, {key: s.key, status: 'failed', message: e.message + (untouched ? ' Not applied.' : '')})
      if (untouched) attempted.pop()
    }
  }
  let status, message
  if (failure) {
    const {failed, restored} = restore(a, snapshot, attempted)
    // Restored in memory but storage did not confirm it: the imported version may still be on the device.
    const unsaved = attempted.filter(k => restored.get(k) === false)
    for (const k of attempted) {
      const e = out.get(k), note = restored.get(k) ? ' Restored to what it was.' : ' Restored for this session only; device storage did not confirm it.'
      if (failed.has(k)) { out.set(k, {key: k, status: 'rollback-failed', message: 'Could not be restored: ' + failed.get(k)}) }
      else if (e.status !== 'failed') out.set(k, {key: k, status: restored.get(k) ? 'rolled-back' : 'rollback-unsaved', message: note.trim()})
      else e.message += note
    }
    if (failed.size) { status = 'rollback-incomplete'; message = `Import failed (${failure}) and ${names([...failed.keys()])} could not be restored. Export a copy of what you have and check the Forge.` }
    else if (unsaved.length) { status = 'rollback-unsaved'; message = `Import stopped (${failure}). ${cap(names(unsaved))} ${unsaved.length > 1 ? 'were' : 'was'} restored for this session, but device storage did not confirm it, so the imported version may come back when this page reloads. Export a copy of what you have and check the Forge.` }
    else { status = 'rolled-back'; message = `Import stopped (${failure}). Everything was restored. Nothing was replaced.` }
  } else {
    const session = attempted.filter(k => out.get(k).status === 'session-only')
    status = session.length ? 'session-only' : 'applied'
    message = session.length
      ? `Replaced ${names(attempted)}. Device storage did not keep ${names(session)}, so ${session.length > 1 ? 'they' : 'it'} will be lost when this page reloads.`
      : `Replaced ${names(attempted)}. You can undo this import.`
  }
  return {status, message, sections: SECTIONS.map(k => out.get(k)), snapshot}
}

// Put a snapshot (from an applyImport result) back. Validates it again first.
export function rollback(a, snapshot) {
  checkAdapter(a)
  let snap
  try {
    need(plain(snapshot), 'Bad snapshot.')
    snap = {look: snapshot.look && canonLook(snapshot.look), shapes: snapshot.shapes && canonShapes(snapshot.shapes), meanings: snapshot.meanings && canonMeanings(snapshot.meanings)}
  } catch (e) { return {status: 'rollback-incomplete', message: 'The undo record is damaged. Nothing was changed.', sections: []} }
  const keys = SECTIONS.filter(k => snap[k])
  const {restored, failed} = restore(a, snap, keys)
  const sections = keys.map(k => failed.has(k) ? {key: k, status: 'rollback-failed', message: failed.get(k)}
    : {key: k, status: restored.get(k) ? 'saved' : 'session-only', message: restored.get(k) ? 'Restored and saved.' : 'Restored for this session only.'})
  if (failed.size) return {status: 'rollback-incomplete', message: `Could not restore ${names([...failed.keys()])}. Export a copy of what you have and check the Forge.`, sections}
  const session = sections.filter(s => s.status === 'session-only').map(s => s.key)
  return {status: session.length ? 'session-only' : 'restored', sections,
    message: session.length ? `Restored. Device storage did not keep ${names(session)}; reloading will lose that.` : 'Restored what you had before the import.'}
}

// ---- Convenience adapter over the app's live state + localStorage ----
// state: main.mjs' `state` ({look, meaning}); applyLook: places.mjs `change` (stores the look itself,
// we verify by reading it back); afterShelf: rebuild the shape studio (it reads storage once, at creation).
const KEY = k => 'hexgenie.v1.' + k
export function writeKey(storage, key, value) { // true only if the exact text is read back
  try { const s = JSON.stringify(value); storage.setItem(KEY(key), s); return storage.getItem(KEY(key)) === s } catch { return false }
}
export function stateAdapter({state, applyLook, refresh = () => {}, afterShelf = () => {}, getSelected = () => null, setSelected = () => true, storage = globalThis.localStorage}) {
  return {
    getLook: () => state.look,
    setLook(look) { applyLook(look); try { return storage.getItem(KEY('look')) === JSON.stringify(look) } catch { return false } },
    getShelf() { const raw = storage.getItem(KEY('forgeShapes')); return raw === null ? [] : readShelf(raw) }, // same rules as the studio
    // The studio can only show a shelf it loads from storage, so a failed write is a failure, not "session only".
    setShelf(items) {
      if (!writeKey(storage, 'forgeShapes', {version: 1, items})) throw Error('Device storage is unavailable, so the shelf was not changed.')
      afterShelf(items); return true
    },
    getSelected, setSelected,
    getMeaning: () => state.meaning,
    setMeaning(m) { // mutate in place: the material panel holds these objects
      state.meaning.active = m.active; state.meaning.haptic = m.haptic; Object.assign(state.meaning.links, m.links)
      refresh(); return writeKey(storage, 'feel', state.meaning)
    },
  }
}

// ---- UI: returns an array of nodes for the Forge page ----
// opts.ui can override any of el/button/p/h/row/upload/download/fileButton (tests do).
// opts.onChange(report) runs after anything was written or restored; report = {message, sections, snapshot}.
// The app should re-render the Forge page then (stale controls, the shape studio) and pass the report
// back as opts.initial so the result and the Undo button survive the re-render.
export function portablePanel(a, {ui = {}, onChange = () => {}, initial = null, file = 'HexGenie-forge.json'} = {}) {
  checkAdapter(a)
  const {el, button, p, h, row, upload, download, fileButton} = {...controls, ...ui}
  const status = el('p', {role: 'status', className: 'pf-status'})
  const report = el('ul', {className: 'pf-report'})
  const view = el('section', {className: 'pf-review', hidden: true, tabIndex: -1, 'aria-label': 'Review before replacing'})
  const undoSlot = el('div', {className: 'pf-undo'})
  let staged = null, snapshot = null
  const say = (m, items = []) => { status.textContent = m; report.replaceChildren(...items.map(s => el('li', {}, `${s.label ?? SECTION_LABEL[s.key]}: ${s.message}`))) }
  const close = () => { staged = null; view.hidden = true; view.replaceChildren() }
  const fail = (prefix, e) => say(prefix + (e?.message ?? 'Unknown problem.'))

  const publish = r => { say(r.message, r.sections); offerUndo(); onChange({message: r.message, sections: r.sections, snapshot}) }
  function offerUndo() {
    undoSlot.replaceChildren(snapshot ? button('Undo import', () => {
      const r = rollback(a, snapshot)
      if (r.status !== 'rollback-incomplete') snapshot = null // keep the record if the undo itself failed
      publish(r)
    }) : '')
  }
  function cancel() { close(); say('Import canceled. Nothing changed.') }
  function confirm() {
    if (!staged) return
    const {incoming, plan} = staged
    close()
    let r
    try { r = applyImport(a, incoming, {expect: plan.fingerprint}) } catch (e) { return fail('Could not import: ', e) }
    if (['applied', 'session-only'].includes(r.status)) snapshot = r.snapshot
    if (r.status === 'stale' || r.status === 'nothing') { say(r.message, r.sections); offerUndo() } else publish(r)
  }
  function stage(text) {
    close()
    let incoming, plan
    try { incoming = readPortable(text); plan = planImport(readCurrent(a), incoming) } catch (e) { return fail('Could not read that file. Nothing changed. ', e) }
    staged = {incoming, plan}
    say('Review the changes below. Nothing has been replaced yet.')
    const title = el('h4', {}, incoming.kind === 'archive' ? 'Forge file' : 'Look file only')
    const list = el('ul', {className: 'pf-sections'}, ...plan.sections.map(s =>
      el('li', {className: 'pf-' + s.change}, el('strong', {}, `${s.label} · ${{same: 'no change', changed: 'will change', kept: 'untouched', blocked: 'blocked'}[s.change]}`),
        el('ul', {}, ...s.lines.map(t => el('li', {}, t))))))
    const go = plan.changes ? button('Replace with this file', confirm, 'primary') : ''
    view.onkeydown = e => { if (e.key === 'Escape') { e.stopPropagation(); cancel() } }
    view.append(title, p(plan.summary), list, row(go, button('Cancel', cancel)))
    view.hidden = false
    view.focus?.({preventScroll: false})
  }

  const exportAll = () => { try { download(file, exportForge(a), 'application/json'); say('Forge exported. The file holds your look, personal shapes and material meanings only.') } catch (e) { fail('', e) } }
  const exportLook = () => { try { download('HexGenie-look.json', writeLegacyLook(a.getLook()), 'application/json'); say('Look exported.') } catch (e) { fail('', e) } }
  if (initial && typeof initial.message === 'string') {
    snapshot = initial.snapshot ?? null
    say(initial.message, Array.isArray(initial.sections) ? initial.sections : [])
    offerUndo()
  }
  return [
    h('Carry your Forge'),
    p('One file holds your look, your own shapes and what each material means. It never holds heads, licenses, logins, drafts or anything that can run. Importing replaces whole sections, after you review them.', 'quiet'),
    row(fileButton('Export Forge', exportAll, 'primary'), fileButton('Export look only', exportLook),
      upload('Import Forge or look', '.json', MAX_CHARS, stage)),
    status, report, view, undoSlot,
  ]
}
