// Shared, serializable descriptors. Keep the heavy World Tree texture pack out of Home and Lite.
import {TRACK_A_STYLES as filters, worldStyle} from './pantheon-world.mjs'

const freeze = Object.freeze
const critical = 'system-ui, "Segoe UI", sans-serif'
const mono = 'ui-monospace, Consolas, monospace'
const serif = 'Georgia, "Times New Roman", serif'
const colors = ramp => freeze(ramp.split(' ').map(hex => '#' + hex))

export const TRACK_A_STYLES = freeze(filters.map(style => freeze({...style, engine: 'three-webgl2'})))
export {worldStyle}

function skin(id, ramp, width, radius, shadow, font = critical) {
  const [bg, fg, border, accent, on] = colors(ramp)
  return freeze({id, skinId: id, name: id.replaceAll('_', ' '), tokens: freeze({
    '--bg-surface': bg, '--text-primary': fg, '--border-color': border,
    '--border-width': width + 'px', '--shadow-offset': shadow, '--radius': radius + 'px',
    '--accent-primary': accent, '--on-accent': on, '--danger-bg': '#991435', '--on-danger': '#ffffff',
    '--font-display': font, '--font-critical': critical,
  })})
}
export const TRACK_B_SKINS = freeze([
  skin('neobrutalism', 'fffdf7 101014 000000 ff625c 101014', 3, 0, '4px 4px 0 #000', '"Arial Black", system-ui, sans-serif'),
  skin('orbit_radial', '071d29 d6ffff 65eed9 65eed9 061d28', 1, 26, '0 0 16px #1fe9cb55'),
  skin('dos_tui', '021308 a5ffac 56ef85 56ef85 021308', 4, 0, '4px 4px 0 #021308', mono),
  skin('system_classic', 'faf8ee 161516 252321 232224 fffdf6', 2, 5, '2px 2px 0 #252321', 'Verdana, sans-serif'),
  skin('nes_8bit', '171530 fff3cb ffd671 ffd671 171530', 4, 0, '5px 5px 0 #a54468', 'Glyph, monospace'),
  skin('win98', 'd4d4cd 111129 383847 122883 ffffff', 3, 0, '2px 2px 0 #24252b', 'Tahoma, sans-serif'),
  skin('blueprint_tech', '0b3266 e7f8ff 9dedff 9dedff 0b2851', 1, 2, '0 3px 8px #06173466', mono),
  skin('broadcast_tally', '11151b fffafa ffa593 ff7569 170c09', 2, 4, '0 2px 0 #06080b', '"Arial Narrow", sans-serif'),
  skin('swiss_mono', 'fbfbfb 131619 181818 004d63 ffffff', 1, 0, 'none', mono),
  skin('tufte_print', 'fffff5 24221e 554335 803321 fffff5', 1, 0, 'none', serif),
  skin('aero_ledger', 'edf8ff 142646 24537c 104774 ffffff', 1, 9, '0 4px 12px #09244c44', '"Segoe UI", sans-serif'),
  skin('eink_parchment', 'f1e6cc 312817 543e29 644226 fff6df', 1, 3, '2px 2px 0 #543e29', serif),
  skin('highvis_industrial', '202425 ffffe6 e8ff56 e8ff56 14160b', 3, 6, '0 4px 0 #090c0b', '"Arial Black", sans-serif'),
])

function luminance(hex) {
  if (!/^#[0-9a-f]{6}$/i.test(hex)) return NaN
  const channel = start => {
    const x = parseInt(hex.slice(start, start + 2), 16) / 255
    return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4
  }
  return .2126 * channel(1) + .7152 * channel(3) + .0722 * channel(5)
}
export function contrastRatio(a, b) {
  const x = luminance(a), y = luminance(b)
  return (Math.max(x, y) + .05) / (Math.min(x, y) + .05)
}
export function validateContrast(skin) {
  const t = skin?.tokens ?? skin
  return !!t && contrastRatio(t['--bg-surface'], t['--text-primary']) >= 4.5 &&
    contrastRatio(t['--border-color'], t['--bg-surface']) >= 4.5 &&
    contrastRatio(t['--accent-primary'], t['--on-accent']) >= 4.5 &&
    contrastRatio(t['--danger-bg'], t['--on-danger']) >= 4.5
}

function entity(id, name, ramp, triples, options = {}) {
  const shades = colors(ramp)
  return freeze({id, entityId: id, name, shades, glyphs: triples.replaceAll(' ', ''),
    glowColor: shades[3], faceBg: shades[0], faceFg: shades[5], faceGlow: shades[4],
    fpsCap: 60, snapPx: 0, spikeAmp: 0, waveAmp: 0, rgbSplit: 0, blockGrid: false,
    wireframe: false, paperWash: false, palette: shades, ...options})
}
export const MORPH_ENTITIES = freeze([
  entity('magnetic_ferrofluid', 'Magnetic Ferrofluid', '030307 090912 141520 252738 838898 ffffff',
    '.,: !|/ ^v~ <>+ rxz VYX AKW ##% @M8', {spikeAmp: .36}),
  entity('oscilloscope_mercury', 'Oscilloscope Mercury', '00202b 006861 04aa91 21e6bf 62ffff edffff',
    '.:- ~_^ |=+ ()~ coo SUI XZH O08 @MW', {waveAmp: .08}),
  entity('encrypted_ascii_swarm', 'Encrypted ASCII Swarm', '001b0a 085425 099541 22dd63 65ff84 d5ffda',
    '.:1 |01 010 1AF 7C3 92E B0D #8% @M0', {cascade: true}),
  entity('origami_folder', 'Origami Folder', '382319 815032 b37943 daa868 f3ce91 fff5db',
    '.,- :/+ <>^ vAV YXT KLF ZNH W#A M8@', {fold: true}),
  entity('low_poly_glitch_blob', 'Low-Poly Glitch Blob', '211039 522973 735ab5 947bef ef73ce fff7de',
    '._: --| /=+ <>? []x XZV HKA %#0 MW@', {fpsCap: 15, snapPx: 4, scan: true}),
  entity('snapping_block_swarm', 'Snapping Block Swarm', '362625 83604d 5c928c ca805a eac280 fff1d6',
    '._- :|! []+ LTF UOH EZX HKN #8B M@W', {snapPx: 7, blockGrid: true}),
  entity('stepped_clay', 'Stepped Clay', '381c19 833e32 b85a40 d98660 efb486 fff0d4',
    '.,: ~;o ocu ()O CSQ OGD OB8 08% @MW', {fpsCap: 12, squash: .08}),
  entity('chroma_key_gel', 'Chroma-Key Gel', '121437 443575 b44ea6 f264ce 40eff9 eaffff',
    '.:, :;~ -=+ ico o0O SQD X8B %#H @MW', {snapPx: 3, rgbSplit: 2}),
  entity('cursor_wireframe', 'Cursor Wireframe', '08141c 214252 507883 20c4d8 8bebff ffffff',
    '.:- |/+ <>^ v[] 01x XYZ AHK #0% MW@', {wireframe: true}),
  entity('bleeding_ink_wash', 'Bleeding Ink Wash', '192345 384b77 687ca3 ac8766 c9c8c9 fff9ef',
    '.,: ;~~ -+o icu ecS soO Q8B %W# @M8', {paperWash: true}),
  entity('graphite_dust', 'Graphite Dust', '1b1b1d 414243 686867 8a8986 c8c6bc fffef4',
    '.,: /// |=+ xx/ xXX HXZ KNN %#H MW@', {hatch: true}),
  entity('living_paint_dab', 'Living Paint Dab', '211837 304385 b23749 d5872b ffcd69 fff2cf',
    '.,; :~- =+c rsu CSU 38O BDG ##% W@M', {paperWash: true, impasto: true}),
  entity('braided_cord', 'Braided Cord', '351f29 754339 ac654d d6915c f4c38a fff3d7',
    '.:, vuV ()v uvV YUX XWV %%X #M8 @MW', {braid: true}),
])
const entities = new Map(MORPH_ENTITIES.map(e => [e.id, e]))
export const entityStyle = value => entities.get(value?.id ?? value) ?? null

export const PANTHEON_ROOMS = freeze([
  ['cre_cel_ferrofluid', 'CRE', 'Creative & Design', '2.5D'],
  ['aud_crt_mercury', 'AUD', 'Audio & Music', '2.5D'],
  ['sec_bayer_ascii', 'SEC', 'Security & Cyber-Vault', '2D'],
  ['bkp_torn_origami', 'BKP', 'Backup & Archives', '2D'],
  ['arc_ps1_glitch', 'ARC', 'Arcade & Gaming', '3D'],
  ['ops_toy_blocks', 'OPS', 'Workflows & Business Ops', '2.5D'],
  ['fab_stopmotion_clay', 'FAB', '3D, CAD & Fabrication', '3D'],
  ['vid_depth_pixel', 'VID', 'Video & Broadcast', '2.5D'],
  ['dev_ascii_wireframe', 'DEV', 'Software & Execution', '2D'],
  ['doc_watercolor_ink', 'DOC', 'Docs, Legal & Clinical', '2D'],
  ['fin_ink_graphite', 'FIN', 'Finance & Spreadsheets', '2D'],
  ['lor_gouache_paint', 'LOR', 'Research, Lore & World Tree', '3D'],
  ['fld_knit_cord', 'FLD', 'Field, Trades & Logistics', '2.5D'],
].map(([presetId, roomCode, name, layoutMode], i) => freeze({presetId, room: i + 1, roomCode, name,
  layoutMode, trackA: TRACK_A_STYLES[i], trackB: TRACK_B_SKINS[i], morphEntity: MORPH_ENTITIES[i]})))

const KEY = 'hexgenie-pantheon-v1'
const defaults = freeze({presetId: 'default', trackA: 'default', trackB: 'default', morphEntity: 'default'})
const layers = {trackA: TRACK_A_STYLES, trackB: TRACK_B_SKINS, morphEntity: MORPH_ENTITIES}
const next = (list, id) => list[(list.findIndex(i => i.id === id) + 1) % list.length].id
const findRoom = key => PANTHEON_ROOMS.find(r => r.presetId === key || r.roomCode === key || r.room === Number(key))
const ids = room => ({trackA: room.trackA.id, trackB: room.trackB.id, morphEntity: room.morphEntity.id})

export function createPantheonStyleController({doc = globalThis.document, onTrackA, onTrackB, onEntity, storage, swap} = {}) {
  const root = doc?.documentElement, original = new Map()
  let state = defaults, built = false
  /** swap(layer, paint, fromId, toId): the host may show the change its own way, but must call paint. A restored style is simply there. */
  const show = (layer, from, paint) => built && swap && from[layer] !== state[layer] ? swap(layer, paint, from[layer], state[layer]) : paint()
  function attr(name, value) {
    if (value) root?.setAttribute(name, value)
    else root?.removeAttribute(name)
  }
  function shell(skin) {
    attr('data-ui-skin', skin?.id)
    const style = root?.style
    if (!style) return
    if (skin) {
      for (const [key, value] of Object.entries(skin.tokens)) {
        if (!original.has(key)) original.set(key, style.getPropertyValue?.(key))
        style.setProperty(key, value)
      }
    } else {
      for (const [key, value] of original) value ? style.setProperty(key, value) : style.removeProperty(key)
      original.clear()
    }
  }
  function apply(patch, notifyWorld = true) {
    const before = state, values = {...before}
    for (const [key, list] of Object.entries(layers)) {
      if (!Object.hasOwn(patch, key)) continue
      const id = patch[key]?.id ?? patch[key] ?? 'default'
      if (id !== 'default' && !list.some(item => item.id === id)) return before
      values[key] = id
    }
    const skin = TRACK_B_SKINS.find(b => b.id === values.trackB)
    if (skin && !validateContrast(skin)) return before
    const room = PANTHEON_ROOMS.find(r => r.trackA.id === values.trackA && r.trackB.id === values.trackB && r.morphEntity.id === values.morphEntity)
    const clear = Object.keys(layers).every(k => values[k] === 'default')
    state = clear ? defaults : freeze({...values, presetId: room?.presetId ?? 'mixed'})
    if (before.trackB !== state.trackB) show('trackB', before, () => { shell(skin); onTrackB?.(skin ?? null) })
    if (before.morphEntity !== state.morphEntity) onEntity?.(entityStyle(state.morphEntity))
    if (before.trackA !== state.trackA || (notifyWorld && Object.hasOwn(patch, 'trackA'))) {
      const a = TRACK_A_STYLES.find(style => style.id === state.trackA) ?? null
      const paint = () => { attr('data-world-style', a?.id); if (notifyWorld) onTrackA?.(a) }
      notifyWorld ? show('trackA', before, paint) : paint()
    }
    try { clear ? storage?.removeItem(KEY) : storage?.setItem(KEY, JSON.stringify(state)) } catch { /* private browsing */ }
    return state
  }
  const reset = () => apply(defaults)
  function applyPreset(key) {
    if (key === 'default' || key === null) return reset()
    const room = findRoom(key?.presetId ?? key)
    return room ? apply(ids(room)) : state
  }
  let saved
  try { saved = JSON.parse(storage?.getItem(KEY) ?? 'null') } catch { /* corrupted preference */ }
  if (saved && Object.keys(layers).every(k => typeof saved[k] === 'string')) {
    // A skin-only preference must not overwrite the host's independently saved look.
    apply(saved, saved.trackA !== 'default')
  }
  built = true
  return {
    get current() { return state }, get state() { return state },
    applyPreset, reset, validateContrast,
    setTrackA: trackA => apply({trackA}), setTrackB: trackB => apply({trackB}),
    setEntityStyle: morphEntity => apply({morphEntity}),
    // Legacy look controls take over Track A without calling themselves recursively.
    releaseWorld: () => apply({trackA: 'default'}, false),
    nextPreset: () => applyPreset(((findRoom(state.presetId)?.room ?? 0) % PANTHEON_ROOMS.length) + 1),
    nextTrackA: () => apply({trackA: next(TRACK_A_STYLES, state.trackA)}),
    nextTrackB: () => apply({trackB: next(TRACK_B_SKINS, state.trackB)}),
    nextEntityStyle: () => apply({morphEntity: next(MORPH_ENTITIES, state.morphEntity)}),
    randomize(rng = Math.random) {
      const pick = list => list[Math.min(list.length - 1, Math.floor(rng() * list.length))].id
      return apply({trackA: pick(TRACK_A_STYLES), trackB: pick(TRACK_B_SKINS), morphEntity: pick(MORPH_ENTITIES)})
    },
  }
}
