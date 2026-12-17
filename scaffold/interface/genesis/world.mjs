// Pantheon world data + strict look/pack validation. Pure data, local only:
// no network, no storage, no DOM, no code from imported text. Everything imported is
// parsed as JSON, shape-checked against fixed keys, and rebuilt, never passed through.
const deepFreeze = o => (Object.values(o).forEach(v => typeof v === 'object' && deepFreeze(v)), Object.freeze(o))

const ROLE_KEYS = ['head', 'overseer', 'cleanup', 'messenger', 'craft']
const PLACE_KEYS = ['settings', 'messages', 'phone', 'clock', 'forge']
const SUBAREA_KEYS = ['research', 'practice', 'experimentation'] // PAN-09

// Theme-neutral cores (G-05): characteristics define a role/place; themes only rename them.
export const roles = deepFreeze({
  head: 'Runs the whole device. Takes your request and decides who handles it.',
  overseer: 'Keeps watch over time and schedules. Tracks what is running and what is due.',
  cleanup: 'Tidies up. Clears clutter, old files and finished jobs, and asks you first.',
  messenger: 'Carries messages and updates between you, your devices and the other helpers.',
  craft: 'Builds and customises. Changes how things look and makes new tools.',
})
export const characteristics = deepFreeze({
  roles: {
    head: ['leader', 'decisive', 'calm'],
    overseer: ['watchful', 'patient', 'orderly'],
    cleanup: ['thorough', 'discreet', 'steady'],
    messenger: ['quick', 'friendly', 'reliable'],
    craft: ['maker', 'patient', 'practical'],
  },
  places: {
    settings: ['control', 'authority', 'overview'],
    messages: ['travel', 'speed', 'news'],
    phone: ['device', 'upkeep', 'depth'],
    clock: ['time', 'cycles', 'order'],
    forge: ['making', 'heat', 'tools'],
  },
})
// Which place houses which role (assumption: matches menu to position by characteristics).
export const placeRole = deepFreeze({ settings: 'head', clock: 'overseer', phone: 'cleanup', messages: 'messenger', forge: 'craft' })

const zip = (keys, vals) => Object.fromEntries(keys.map((k, i) => [k, vals[i]]))
const theme = (names, places, subareas) => ({ names: zip(ROLE_KEYS, names), places: zip(PLACE_KEYS, places), subareas: zip(SUBAREA_KEYS, subareas) })

// Place order: settings, messages, phone, clock, forge. Names order: head, overseer, cleanup, messenger, craft.
// Every place name is unique across all five themes (tested).
export const themes = deepFreeze({
  greek: theme(['Zeus', 'Kronos', 'Hades', 'Hermes', 'Hephaestus'],
    ['Mount Olympus', 'The Winged Road', 'The Asphodel Fields', 'The Hourglass Shore', 'The Forge'],
    ['Library', 'Gymnasium', 'Oracle']),
  roman: theme(['Jupiter', 'Saturn', 'Pluto', 'Mercury', 'Vulcan'],
    ['Capitoline Hill', 'The Cursus Road', 'The Orcus Vault', 'Temple of Saturn', "Vulcan's Foundry"],
    ['Archive', 'Palaestra', 'Augury']),
  egyptian: theme(['Ra', 'Maat', 'Anubis', 'Thoth', 'Ptah'],
    ['The Solar Barque', 'The House of Life', 'The Duat Gate', 'The Scales Hall', 'The Memphis Workshop'],
    ['House of Scrolls', 'Training Court', 'Mystery Chamber']),
  chinese: theme(['Jade Emperor', 'Tai Sui', 'Yanluo', 'Taibai Jinxing', 'Lu Ban'],
    ['The Jade Palace', 'The Magpie Bridge', 'The Hall of Ten Courts', 'The Year Temple', 'The Celestial Smithy'],
    ["Scholar's Study", 'Training Yard', 'Alchemy Pavilion']),
  hindu: theme(['Indra', 'Kala', 'Shiva', 'Narada', 'Vishwakarma'],
    ['Amaravati', 'The Veena Path', 'Mount Kailasa', 'Kalachakra Hall', 'Vishwakarma Hall'],
    ['Vidya Grove', 'Abhyasa Court', 'Yajna Fire']),
})

export const moods = Object.freeze(['violet', 'city', 'neighborhood', 'space', 'greek'])
export const materials = Object.freeze(['jelly', 'water', 'paper', 'cloth', 'fire', 'crystal'])
export const ramps = Object.freeze(['mixed', 'letters', 'symbols'])

const own = (o, k) => Object.hasOwn(o, k)
const isObj = v => v !== null && typeof v === 'object' && !Array.isArray(v) && [Object.prototype, null].includes(Object.getPrototypeOf(v))
const exactKeys = (o, keys) => isObj(o) && Object.keys(o).length === keys.length && keys.every(k => own(o, k))
const pick = (v, list, what) => { if (!list.includes(v)) throw Error(`Bad ${what}`); return v }
const label = (v, what) => { // 1–32 characters of plain text: no control/format/private chars, no angle brackets
  if (typeof v !== 'string') throw Error(`Bad ${what}`)
  const s = v.normalize('NFC').trim()
  const n = [...s].length
  if (n < 1 || n > 32 || /[\p{C}<>]/u.test(s)) throw Error(`Bad ${what}`)
  return s
}
const group = (o, keys, what) => {
  if (!exactKeys(o, keys)) throw Error(`Bad ${what}`)
  return zip(keys, keys.map(k => label(o[k], `${what}.${k}`)))
}
const parse = (json, max, what) => {
  if (typeof json !== 'string' || json.length > max) throw Error(`${what} is missing or too large`)
  try { return JSON.parse(json) } catch { throw Error(`${what} is not valid JSON`) }
}

// ---- Look: one theme file (FORGE-08). Round trip is exact. ----
const LOOK_KEYS = ['theme', 'mood', 'material', 'ramp', 'names', 'places']
export function makeLook(themeId = 'greek') {
  if (typeof themeId !== 'string' || !own(themes, themeId)) throw Error('Unknown theme')
  const t = themes[themeId]
  return { theme: themeId, mood: 'violet', material: 'jelly', ramp: 'mixed', names: { ...t.names }, places: { ...t.places } }
}
// Throws Error on anything unexpected; returns a fresh object in canonical key order.
export function readLook(jsonString) {
  const o = parse(jsonString, 4096, 'Look')
  if (!exactKeys(o, LOOK_KEYS)) throw Error('Look has the wrong fields')
  return {
    theme: pick(o.theme, Object.keys(themes), 'theme'),
    mood: pick(o.mood, moods, 'mood'),
    material: pick(o.material, materials, 'material'),
    ramp: pick(o.ramp, ramps, 'ramp'),
    names: group(o.names, ROLE_KEYS, 'names'),
    places: group(o.places, PLACE_KEYS, 'places'),
  }
}
// Sub-areas (Research / Practice / Experimentation) for every place, in this look's own words.
export function placeSubareas(look) {
  const l = readLook(JSON.stringify(look))
  const t = themes[l.theme]
  return Object.fromEntries(PLACE_KEYS.map(p => [p, SUBAREA_KEYS.map(id => ({ id, name: `${l.places[p]}: ${t.subareas[id]}` }))]))
}

// ---- Theme mapper (PAN-13): candidate names from text the user pasted. ----
// Reads only the string it is given. Returns up to 12 distinct proper-name phrases, most
// frequent first; the UI offers them as choices for each slot and the user picks.
// ponytail: Latin-script capitalised phrases only, add a per-script rule if CJK/Devanagari text matters.
const STOP = new Set('The A An And But Or If In On At Of To For With By From As It Its He She They We You I His Her Their Our My This That These Those There Then When Where What Who How Why Not No Yes So Is Are Was Were Be'.split(' '))
export function mappingChoices(text) {
  if (typeof text !== 'string') return []
  const seen = new Map()
  const phrase = /\p{Lu}[\p{L}\p{M}'’-]*(?: (?:(?:of|the|de|la) )?\p{Lu}[\p{L}\p{M}'’-]*)*/gu
  for (const [m] of text.slice(0, 20000).matchAll(phrase)) {
    const words = m.split(' ')
    while (words.length && STOP.has(words[0])) words.shift()
    const name = words.join(' ')
    if (!name || [...name].length > 32) continue
    const e = seen.get(name) ?? { name, n: 0, at: seen.size }
    e.n++
    seen.set(name, e)
  }
  return [...seen.values()].sort((a, b) => b.n - a.n || a.at - b.at).slice(0, 12).map(e => e.name)
}

// ---- Local packs (S10). A pack is a plain record you store; every function returns a new one. ----
// Lifecycle: sealed -> open -> kept -> removed. Items are inert id labels such as "shape.explain.orbit":
// no paths, URLs, code or permissions can be expressed, so a pack never carries authority.
// local packs keep one or two items (keep_limit 2); skill/community/cosmetic keep everything.
const KINDS = ['skill', 'community', 'cosmetic', 'local']
const STATES = ['sealed', 'open', 'kept', 'removed']
const ITEM = /^[a-z][a-z0-9]*(\.[a-z0-9][a-z0-9-]*){1,3}$/
const PACK_ID = /^pack\.(skill|community|cosmetic|local)\.[a-z0-9][a-z0-9-]{0,47}$/
const LOCAL_KEEP = 2
const num = (v, max, what) => { if (typeof v !== 'number' || !Number.isFinite(v) || v < 0 || v > max) throw Error(`Bad ${what}`); return v }
const itemList = (v, max, min = 0) => {
  if (!Array.isArray(v) || v.length < min || v.length > max || new Set(v).size !== v.length ||
    !v.every(i => typeof i === 'string' && i.length <= 60 && ITEM.test(i))) throw Error('Bad items')
  return [...v]
}
// Validates and rebuilds a whole pack (also the import check).
function check(p) {
  if (!isObj(p)) throw Error('Bad pack')
  const kind = pick(p.kind, KINDS, 'kind')
  const local = kind === 'local'
  if (!exactKeys(p, ['id', 'kind', ...(local ? ['keep_limit'] : []), 'needs', 'items', 'state', 'kept'])) throw Error('Pack has the wrong fields')
  if (typeof p.id !== 'string' || !PACK_ID.test(p.id) || p.id.split('.')[1] !== kind) throw Error('Bad id')
  if (local && p.keep_limit !== LOCAL_KEEP) throw Error('Bad keep_limit')
  if (!exactKeys(p.needs, ['vram_gb', 'disk_mb'])) throw Error('Bad needs')
  const items = itemList(p.items, 12, 1)
  const state = pick(p.state, STATES, 'state')
  const kept = itemList(p.kept, local ? LOCAL_KEEP : 12)
  if (!kept.every(i => items.includes(i))) throw Error('Kept item is not in the pack')
  if ((state === 'kept') !== (kept.length > 0)) throw Error('Pack state does not match what is kept')
  return {
    id: p.id, kind, ...(local ? { keep_limit: LOCAL_KEEP } : {}),
    needs: { vram_gb: num(p.needs.vram_gb, 1024, 'vram_gb'), disk_mb: num(p.needs.disk_mb, 1e6, 'disk_mb') },
    items, state, kept,
  }
}
// New sealed pack. `needs` is {vram_gb, disk_mb}, both optional (default 0). kind defaults to 'local'.
export function createPack({ id, kind = 'local', items, needs = {} }) {
  if (!isObj(needs) || Object.keys(needs).some(k => k !== 'vram_gb' && k !== 'disk_mb')) throw Error('Bad needs')
  return check({ id, kind, ...(kind === 'local' ? { keep_limit: LOCAL_KEEP } : {}), needs: { vram_gb: needs.vram_gb ?? 0, disk_mb: needs.disk_mb ?? 0 }, items, state: 'sealed', kept: [] })
}
export function readPack(jsonString) { return check(parse(jsonString, 8192, 'Pack')) }
// Opening only reveals the listed items. Nothing is applied or installed.
export function openPack(pack) {
  const p = check(pack)
  if (p.state !== 'sealed') throw Error('Pack is already open')
  return { ...p, state: 'open' }
}
// local: `picks` is one or two listed items, the rest are discarded. Other kinds: omit `picks`, all are kept.
export function keepItems(pack, picks) {
  const p = check(pack)
  if (p.state !== 'open') throw Error('Open the pack first')
  if (p.kind !== 'local') {
    if (picks !== undefined) throw Error('This pack keeps everything')
    return { ...p, state: 'kept', kept: [...p.items] }
  }
  if (!Array.isArray(picks) || picks.length < 1 || picks.length > LOCAL_KEEP || new Set(picks).size !== picks.length ||
    !picks.every(i => p.items.includes(i))) throw Error('Keep one or two of the listed items')
  return { ...p, state: 'kept', kept: p.items.filter(i => picks.includes(i)) }
}
// Remove one kept item; removing the last one removes the pack.
export function removeItem(pack, item) {
  const p = check(pack)
  if (p.state !== 'kept' || !p.kept.includes(item)) throw Error('That item is not kept')
  const kept = p.kept.filter(i => i !== item)
  return { ...p, state: kept.length ? 'kept' : 'removed', kept }
}
// Every pack is removable in any state. Idempotent.
export function removePack(pack) { return { ...check(pack), state: 'removed', kept: [] } }
// PASS-09 facts to show before applying: what it changes, size on disk, hardware needed.
export function packFacts(pack) {
  const p = check(pack)
  const kept = p.state === 'kept'
  return {
    id: p.id, kind: p.kind, state: p.state, keep: p.kind === 'local' ? 'one or two' : 'all',
    changes: kept ? [...p.kept] : [...p.items], discarded: kept ? p.items.filter(i => !p.kept.includes(i)) : [],
    disk_mb: p.needs.disk_mb, vram_gb: p.needs.vram_gb,
  }
}
