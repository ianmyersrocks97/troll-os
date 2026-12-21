// Focus 21 H1c: the Home Room hub as data. One place for the plain command list,
// the per-panel truth words, the hub geometry with its safe reading area and the
// command-equivalence table. Pure: no DOM, no I/O, no timers, nothing here can
// start a job or grant anything. The room reads these and draws them.
import {labelFor} from './navigation.mjs'
import {TRUTH} from './scene.mjs'
import {KEYS, GESTURES} from './input.mjs'

const freeze = Object.freeze

// ---- Plain list: every destination and control, in reading order -----------------------
/**
 * The "All places" list as data. Sections follow the world's region order; a place
 * is followed by its child domains. `controls` are the seven edition controls.
 * showPlaces draws exactly this, so a test of this value is a test of the list.
 */
export function plainList(world) {
  const sections = []
  for (const region of world.regions) {
    const items = []
    for (const place of world.places.filter(p => p.region === region)) {
      for (const slot of [place, ...world.domains.filter(d => d.parent === place.id)]) {
        items.push(freeze({id: slot.id, key: slot.key, title: slot.title, plain: slot.plain, child: !!slot.parent}))
      }
    }
    if (items.length) sections.push(freeze({region, label: labelFor(region), items: freeze(items)}))
  }
  const controls = Object.values(world.controls).map(c => freeze({id: c.id, label: c.label, placeId: c.placeId}))
  return freeze({sections: freeze(sections), controls: freeze(controls)})
}

/** Every command the plain list must reach: slot ids first, then control ids. */
export function plainCommandIds(list) {
  return [...list.sections.flatMap(s => s.items.map(i => i.id)), ...list.controls.map(c => 'control:' + c.id)]
}

// ---- Per-panel truth ---------------------------------------------------------------------
// Three words for the person; scene.mjs TRUTH is the machine vocabulary they map onto.
export const PANELS = freeze(['map', 'stage', 'guide', 'scene', 'workspace', 'godslice'])
export const PANEL_TRUTH = freeze({live: 'Live', fixture: 'Fixture', unavailable: 'Unavailable'})
export const SCENE_TRUTH = freeze({live: 'live', fixture: 'mock', unavailable: 'NOT_RUN'})
if (!Object.values(SCENE_TRUTH).every(t => TRUTH.includes(t))) throw new Error('scene truth vocabulary drifted')

/**
 * What each panel's content really is right now.
 *   live        read from the authorized coordinator just now
 *   fixture     local art, saved catalog or baked text, never HIVE state
 *   unavailable not showing (missing, loading, failed or not connected)
 * `map` is the room's map status text; `god` is the view's data-god-slice value.
 * Returns {panel: {truth, note}}. A note is plain text for the panel's own label.
 */
export function panelTruths({map, art, frame, god, zone}) {
  const mapTruth = map === 'HIVE connected' ? 'live' : map === 'Local map' ? 'fixture' : 'unavailable'
  const artTruth = art === 'ready' ? 'fixture' : 'unavailable'
  return freeze({
    map: freeze({truth: mapTruth, note: map}),
    stage: freeze(frame ? {truth: 'fixture', note: 'Local art'} : {truth: 'unavailable', note: 'Not drawn yet'}),
    guide: freeze({truth: artTruth, note: art === 'ready' ? 'Local drawings' : art === 'loading' ? 'Loading drawings' : 'Drawings missing'}),
    scene: freeze({truth: artTruth, note: art === 'ready' ? 'Local backdrops' : art === 'loading' ? 'Loading backdrops' : 'Backdrops missing'}),
    workspace: freeze(mapTruth === 'live'
      ? {truth: 'live', note: 'Names from HIVE · text is local'}
      : mapTruth === 'fixture' ? {truth: 'fixture', note: 'Saved catalog · no task data'}
        : {truth: 'unavailable', note: 'Map unavailable'}),
    godslice: freeze(god === 'pack' ? {truth: 'fixture', note: 'Admitted local pack'}
      : {truth: 'unavailable', note: god === 'loading' ? 'Pack loading' : 'Pack unavailable'}),
    zone,
  })
}

// ---- Hub geometry and the safe reading area ---------------------------------------------
/**
 * The theatre is the stage box. Text the person must read (the panel labels and
 * the truth words) lives in a reading band along its top edge. Nothing drawn over
 * the stage may enter that band: not the god slice, not a marker.
 * Calibration knobs: tune on the real kiosk screen. `minHeight` must hold the god
 * label wrapped to three lines at the narrowest supported width.
 */
const inset = 8, godSlice = freeze({w: 160, h: 120}), labelMaxWidth = 0.7
export const HUB = freeze({
  inset,                                      // px from the theatre edge
  godSlice,                                   // bottom-right
  reading: freeze({fraction: 0.16, minHeight: 72}),
  labelMaxWidth,                              // god label, fraction of the theatre width
  // The two overlay boxes are styled from this spec, so the CSS cannot drift from it.
  css: freeze({
    // left/top/width/height are set per layout by the room (godPlacement); these are the first-paint defaults.
    godHost: `position:absolute;right:${inset}px;bottom:${inset}px;width:${godSlice.w}px;height:${godSlice.h}px;` +
      `max-width:calc(100% - ${2 * inset}px);z-index:4;pointer-events:none`,
    godLabel: `position:absolute;left:${inset}px;top:${inset}px;z-index:4;max-width:${labelMaxWidth * 100}%;` +
      'pointer-events:none;color:#c8d8e8;background:#06050dcc;padding:.2em .45em',
  }),
})

export const intersects = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

/** Pixel rectangles inside a theatre of width w and height h. */
export function hubRects(w, h) {
  const band = Math.min(h, Math.max(HUB.reading.minHeight, Math.round(h * HUB.reading.fraction)))
  const reading = {x: 0, y: 0, w, h: band}
  const gw = Math.min(HUB.godSlice.w, w - 2 * HUB.inset)
  const gh = Math.min(HUB.godSlice.h, h - HUB.inset - band)
  const godSlice = gw > 0 && gh > 0
    ? {x: w - HUB.inset - gw, y: h - HUB.inset - gh, w: gw, h: gh}
    : null
  return {reading, godSlice, label: {x: HUB.inset, y: HUB.inset, w: Math.min(w - 2 * HUB.inset, Math.round(w * HUB.labelMaxWidth)), h: band - HUB.inset}}
}

/**
 * Where the god slice goes in a theatre of w x h, given the marker boxes ({x,y,w,h})
 * the room has already laid out (markers and node boxes); the stage-centre hub is added here. Largest of the full 160x120, then 3/4 and 1/2 of it
 * (never over half the theatre's width or height), in the first corner that is clear:
 * bottom-right, bottom-left, top-right, top-left below the reading band, each `inset`
 * from the edge and `gap` from every marker. Null when no corner is clear: the room then
 * collapses the slice to its labelled chip.
 */
const godScales = freeze([1, .75, .5]), godGap = 4
/** The 44px touch box of a tree node at point [fx, fy] (fractions of the theatre). */
export const nodeBox = ([fx, fy], w, h) => ({x: fx * w - 22, y: fy * h - 22, w: 44, h: 44})
export function godPlacement(w, h, boxes) {
  // A stage that is not finite and positive has no placement. A box with any non-finite field
  // cannot be tested (NaN compares false, so it would never collide): it blocks the slice, so null.
  if (!(Number.isFinite(w) && Number.isFinite(h) && w > 0 && h > 0)) return null
  if (boxes.some(b => !(Number.isFinite(b.x) && Number.isFinite(b.y) && Number.isFinite(b.w) && Number.isFinite(b.h)))) return null
  const {reading} = hubRects(w, h)
  boxes = [...boxes, {x: w / 2 - 28, y: h / 2 - 28, w: 56, h: 56}]    // the hub: stage centre
  const top = reading.y + reading.h + HUB.inset
  for (const s of godScales) {
    const gw = Math.round(HUB.godSlice.w * s), gh = Math.round(HUB.godSlice.h * s)
    if (gw > w / 2 || gh > h / 2) continue
    const right = w - HUB.inset - gw, bottom = h - HUB.inset - gh
    for (const [x, y] of [[right, bottom], [HUB.inset, bottom], [right, top], [HUB.inset, top]]) {
      const r = {x, y, w: gw, h: gh}
      if (y < top || y > bottom) continue
      const grown = {x: x - godGap, y: y - godGap, w: gw + 2 * godGap, h: gh + 2 * godGap}
      if (!boxes.some(b => intersects(grown, b))) return r
    }
  }
  return null
}

// ---- Command equivalence ----------------------------------------------------------------
// Each hub view command and the ways to reach it. `key` names must exist in
// input.mjs KEYS and `gesture` names in GESTURES; a command with no hand gesture
// says why. Hand sensors are not connected to the room (H4), so a gesture here is
// the reducer's mapping, not a live camera path.
export const COMMANDS = freeze([
  {id: 'stop', key: ['Pause', 'BrowserStop', 'MediaStop'], button: 'Stop', gesture: 'open_palm'},
  {id: 'resume_view', key: [], button: 'Resume view', gesture: null,
    why: 'a gesture or sensor must never release the Stop latch'},
  {id: 'zoom_in', key: ['+', '='], wheel: -1, gesture: 'two_hand_spread'},
  {id: 'zoom_out', key: ['-'], wheel: 1, gesture: 'two_hand_close'},
  {id: 'home', key: [], button: 'Home Room', command: 'room home', gesture: null,
    why: 'no gesture is defined for leaving a destination; zoom out and the Home Room button reach it'},
  {id: 'jump', key: [], button: 'All places', command: 'places', gesture: null,
    why: 'a hand gesture cannot name a destination; the voice alias and the list are the paths'},
].map(c => freeze({key: [], ...c})))

export function commandProblems(table = COMMANDS) {
  const bad = []
  for (const c of table) {
    if (!c.key.length && !c.button && !c.command) bad.push(c.id + ': no keyboard-operable path')
    for (const k of c.key) if (!Object.hasOwn(KEYS, k)) bad.push(c.id + ': unknown key ' + k)
    if (c.gesture !== null && !GESTURES.some(g => g.gesture === c.gesture)) bad.push(c.id + ': unknown gesture ' + c.gesture)
    if (c.gesture === null && !c.why) bad.push(c.id + ': no gesture and no reason')
  }
  return bad
}
