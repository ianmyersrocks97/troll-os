// Focus 21 H0b: closed scene, framing and presentation-transition contracts.
// The Python coordinator owns task and job transitions. This module only projects
// coordinator and Genesis bus events onto the four presentation regions of the
// H0a contract, as an inert table with closed guards. It never reads or writes a
// task, never starts a tool and grants nothing. No I/O.
import catalog from './world.json' with {type: 'json'}
import {LAUNCH_ROLES} from '../role-registry.mjs'
import {admitEvent, advanceCursor, zooms} from './beat.mjs'
import {WORLD_THEMES} from './world.mjs'

const freeze = Object.freeze
export const record = value => !!value && typeof value === 'object' && !Array.isArray(value) &&
  [Object.prototype, null].includes(Object.getPrototypeOf(value))
export const closed = (value, required, optional = []) => record(value) &&
  required.every(key => Object.hasOwn(value, key)) &&
  Object.keys(value).every(key => required.includes(key) || optional.includes(key))
const int = (value, min, max) => Number.isInteger(value) && value >= min && value <= max
export const unit = value => Number.isFinite(value) && value >= 0 && value <= 1
// Stable slot IDs named anywhere in the baked world catalog (14 places, 9 domains).
const slotIds = kind => {
  const found = new Set()
  JSON.stringify(catalog.world, (_, value) => {
    if (typeof value === 'string' && value.startsWith(`slot:${kind}:`)) found.add(value)
    return value
  })
  return found
}
export const PLACE_IDS = slotIds('place')
export const DOMAIN_IDS = slotIds('domain')

// ---- Four simultaneous regions -------------------------------------------------------
export const ACTIVITY = freeze(['DORMANT', 'IDLE', 'ATTENTIVE', 'DELIBERATING', 'ACTING', 'ALERTING', 'STOPPED'])
const IDLE_SUBSTATES = freeze(['DORMANT', 'IDLE', 'ATTENTIVE'])
export const POWER = freeze(['DESKTOP_REACTIVE', 'CALM', 'SUSPENDED', 'AOD_LOWBIT', 'WATCH_ACTIVE', 'XR_STEREO'])
const DEVICE_TIERS = freeze({aod: 'AOD_LOWBIT', watch: 'WATCH_ACTIVE', xr: 'XR_STEREO'})
// Genesis bus types projected into Activity (H0a "Four simultaneous state regions").
const BUS = freeze({rest: 'IDLE', listen: 'ATTENTIVE', progress: 'DELIBERATING', speak: 'ACTING', quiet: 'DORMANT'})
// Timer-driven events. Every chain of these must settle: no unbounded internal loop.
export const INTERNAL_EVENTS = freeze(['decay_end', 'alert_clear'])
export const EVENTS = freeze([...Object.keys(BUS), 'alert', ...INTERNAL_EVENTS, 'stop', 'resume_view', 'recover',
  'beat', 'reject_beat', 'calm', 'input', 'hide', 'show', 'device', 'device_lost',
  'zoom_in', 'zoom_out', 'home', 'jump', 'legacy_z4', 'profile_change'])

export const REST = freeze({activity: 'IDLE', resume: 'IDLE', pose: 0, power: 'DESKTOP_REACTIVE', place: 'Z2'})

/**
 * One parallel step. Unknown events or arguments fail closed (null). STOP and
 * recovery clear the pose, so they preempt every animation. Restarting the view
 * keeps a STOP latch; only the local Resume view releases the display latch.
 */
export function step(state, event, arg) {
  if (!EVENTS.includes(event)) return null
  let {activity, resume, pose, power, place} = state
  const stopped = activity === 'STOPPED'
  if (event === 'stop') { activity = 'STOPPED'; pose = 0 }
  else if (event === 'recover') { activity = stopped ? 'STOPPED' : resume; pose = 0 }
  else if (event === 'resume_view') { if (stopped) activity = 'IDLE', resume = 'IDLE' }
  else if (Object.hasOwn(BUS, event)) {
    if (!stopped) { activity = BUS[event]; if (IDLE_SUBSTATES.includes(activity)) resume = activity }
  } else if (event === 'alert') { if (!stopped) activity = 'ALERTING' }
  else if (event === 'alert_clear') { if (activity === 'ALERTING') activity = resume }
  else if (event === 'beat') {
    if (!int(arg, 0, 10)) return null
    if (!stopped) pose = arg
  } else if (event === 'decay_end' || event === 'reject_beat') pose = 0
  else if (event === 'calm') { if (power === 'DESKTOP_REACTIVE') power = 'CALM' }
  else if (event === 'input') { if (power === 'CALM') power = 'DESKTOP_REACTIVE' }
  else if (event === 'hide') power = 'SUSPENDED'
  else if (event === 'show') { if (power === 'SUSPENDED') power = 'DESKTOP_REACTIVE' }
  else if (event === 'device') {
    // arg = {tier, proven}. Device tiers stay gated on a recorded device proof.
    if (!closed(arg, ['tier', 'proven']) || !Object.hasOwn(DEVICE_TIERS, arg.tier) || typeof arg.proven !== 'boolean') return null
    if (arg.proven === true) power = DEVICE_TIERS[arg.tier]
  } else if (event === 'device_lost') { if (Object.values(DEVICE_TIERS).includes(power)) power = 'DESKTOP_REACTIVE' }
  else if (event === 'zoom_in') place = zooms[Math.min(3, zooms.indexOf(place) + 1)]
  else if (event === 'zoom_out') place = zooms[Math.max(0, zooms.indexOf(place) - 1)]
  else if (event === 'home') place = 'Z2'
  else if (event === 'legacy_z4') place = 'Z3'
  else if (event === 'jump') {
    // arg = a resolved alias or slot target; an unavailable (null) target leaves the view unchanged.
    if (arg !== null && !(closed(arg, ['placeId', 'domainId']) && PLACE_IDS.has(arg.placeId) &&
      (arg.domainId === null || DOMAIN_IDS.has(arg.domainId)))) return null
    if (arg) place = 'Z3'
  } else if (event === 'profile_change') { place = 'Z2'; pose = 0; if (!stopped) activity = 'IDLE', resume = 'IDLE' }
  return freeze({activity, resume, pose, power, place})
}

// ---- hive.scene.v1 adapter input -> SceneDesc ----------------------------------------
const SLOTS = new Set(Object.values(catalog.world.regions).flatMap(region =>
  region.places.flatMap(place => [place.slot_id, ...place.domains.map(domain => domain.slot_id)])))
export const TRUTH = freeze(['live', 'replay', 'mock', 'stale', 'NOT_RUN'])
const ROLES = freeze(LAUNCH_ROLES.map(role => role.id))
const panelId = /^[a-z][a-z0-9]{0,23}$/
const cursorId = /^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}$/
const sceneKeys = ['version', 'place', 'depth', 'slot_id', 'cursor', 'panels']
const panelKeys = ['panel', 'truth', 'age_ms']
export const SCENE_LIMITS = freeze({panels: 8, age_ms: 86_400_000, bytes: 4096})

/** Closed structural check. Legacy Z4 becomes workspace detail; Z4 is never emitted. */
export function parseScene(input) {
  if (typeof input === 'string') {
    if (input.length > SCENE_LIMITS.bytes) return {ok: false, error: 'invalid_scene'}
    try { input = JSON.parse(input) } catch { return {ok: false, error: 'invalid_scene'} }
  }
  const v = input
  if (!closed(v, sceneKeys, ['role', 'skin']) || v.version !== 'hive.scene.v1' ||
    !(zooms.includes(v.place) || v.place === 'Z4') || !int(v.depth, 0, 6) ||
    !SLOTS.has(v.slot_id) || !(v.cursor === null || (typeof v.cursor === 'string' && cursorId.test(v.cursor))) ||
    !Array.isArray(v.panels) || v.panels.length > SCENE_LIMITS.panels ||
    !v.panels.every(p => closed(p, panelKeys) && typeof p.panel === 'string' && panelId.test(p.panel) &&
      TRUTH.includes(p.truth) && int(p.age_ms, 0, SCENE_LIMITS.age_ms)) ||
    new Set(v.panels.map(p => p.panel)).size !== v.panels.length ||
    (Object.hasOwn(v, 'role') && !ROLES.includes(v.role)) ||
    (Object.hasOwn(v, 'skin') && !WORLD_THEMES.includes(v.skin))) return {ok: false, error: 'invalid_scene'}
  const legacy = v.place === 'Z4'
  return {ok: true, scene: freeze({
    place: legacy ? 'Z3' : v.place, depth: legacy ? Math.max(v.depth, 4) : v.depth, slotId: v.slot_id,
    cursor: v.cursor, panels: freeze(v.panels.map(p => freeze({panel: p.panel, truth: p.truth, age: p.age_ms}))),
    role: v.role ?? null, skin: v.skin ?? null,
  })}
}

/** Order and parse a coordinator scene event with the same cursor rules as StageBeat. */
export function projectSceneEvent(event, cursor) {
  const admitted = admitEvent(event, cursor, 'scene')
  if (!admitted.ok) return admitted
  const parsed = parseScene(event.scene)
  if (!parsed.ok) return {...parsed, cursor}
  return {...parsed, cursor: advanceCursor(cursor, event, admitted.id)}
}

// ---- Framing manifest ---------------------------------------------------------------
const frameKeys = ['scene_id', 'camera_anchor', 'subject_pivot', 'ui_left_safe', 'ui_right_safe',
  'base16_palette_seed', 'beat_enter', 'beat_peak', 'beat_hold', 'beat_exit']
export const CROPS = freeze({MICRO: [24, 24], WATCH: [20, 12], WATCH_PORTRAIT: [12, 7]})
const point = p => Array.isArray(p) && p.length === 2 && p.every(unit)
const rect = r => Array.isArray(r) && r.length === 4 && r.every(unit) && r[2] > 0 && r[3] > 0 &&
  r[0] + r[2] <= 1 && r[1] + r[3] <= 1
const disjoint = (a, b) => a[0] + a[2] <= b[0] || b[0] + b[2] <= a[0] || a[1] + a[3] <= b[1] || b[1] + b[3] <= a[1]

/**
 * Admit a framing manifest, optionally against a subject raster {crop, cells} of 0/1
 * per cell. Occupancy is foreground cells over the whole raster, 25% through 45%.
 * The watch on-pixel ratio needs the physical display and is reported NOT_RUN.
 */
export function parseFraming(manifest, raster) {
  const m = manifest
  const beats = closed(m, frameKeys) ? [m.beat_enter, m.beat_peak, m.beat_hold, m.beat_exit] : []
  if (!closed(m, frameKeys) || typeof m.scene_id !== 'string' || !cursorId.test(m.scene_id) ||
    !point(m.camera_anchor) || !point(m.subject_pivot) || !rect(m.ui_left_safe) || !rect(m.ui_right_safe) ||
    !disjoint(m.ui_left_safe, m.ui_right_safe) || m.ui_left_safe[0] + m.ui_left_safe[2] > 0.5 ||
    m.ui_right_safe[0] < 0.5 || typeof m.base16_palette_seed !== 'string' ||
    !/^[0-9a-f]{6}$/.test(m.base16_palette_seed) || !beats.every(t => int(t, 0, 600_000)) ||
    beats.some((t, i) => i && t < beats[i - 1])) return {ok: false, error: 'invalid_framing'}
  if (raster === undefined) return {ok: true, occupancy: null, onPixels: 'NOT_RUN'}
  const size = CROPS[raster?.crop]
  if (!size || !(raster.cells instanceof Uint8Array) || raster.cells.length !== size[0] * size[1] ||
    raster.cells.some(c => c > 1)) return {ok: false, error: 'invalid_raster'}
  const [cols, rows] = size
  let on = 0
  for (let i = 0; i < raster.cells.length; i++) {
    if (!raster.cells[i]) continue
    on++
    const x = (i % cols + 0.5) / cols, y = (Math.floor(i / cols) + 0.5) / rows
    for (const [rx, ry, rw, rh] of [m.ui_left_safe, m.ui_right_safe]) {
      if (x >= rx && x < rx + rw && y >= ry && y < ry + rh) return {ok: false, error: 'subject_in_safe_area'}
    }
  }
  const occupancy = on / raster.cells.length
  if (occupancy < 0.25 || occupancy > 0.45) return {ok: false, error: 'occupancy', occupancy}
  return {ok: true, occupancy, onPixels: 'NOT_RUN'}
}

// ---- Twelve intent bindings -----------------------------------------------------------
export const STAGES = freeze(['H0b', 'H1a', 'H1b', 'H1c', 'H2', 'H3', 'H4', 'H5', 'H6'])
// [id, existing owner, first stage (null = available now), first permitted result,
//  effect stage (null = no scene effect in this plan), extra proofs the effect needs]
const intentRows = [
  ['01_STATUS_GLANCE', '/api/health + authorized snapshot + P12', 'H1a', 'local status with age', null, []],
  ['02_NOTIFY_TRIAGE', 'NeedsYouQueue + Harmonia digest', 'H3', 'observe', 'H4', []],
  ['03_APP_LAUNCH', 'Focus 19 app isolation + approved launch adapter', 'H3', 'observe a harness-launched surface', 'H4', ['focus19_confinement']],
  ['04_CMD_DELEGATE', 'task API + S13 routing', 'H4', 'show a Proposal', 'H4', []],
  ['05_FOCUS_GUARD', 'Membrane.override + voice Quiet + manual lock', null, 'immediate local user override', null, []],
  ['06_NAV_GUIDE', 'World Mapper + existing menu', 'H2', 'opt-in highlights with plain-language alternatives', null, []],
  ['07_MEDIA_TRANSPORT', 'existing local media controls', 'H4', 'authorized player actions', 'H4', []],
  ['08_TIMER_ALARM', 'Focus 13 FocusChronometer', 'H3', 'read timers', 'H4', []],
  ['09_SYSTEM_RECOVERY', 'host reload + Sway supervision', 'H1a', 'local view recovery only', null, []],
  ['10_PERSONA_SWAP', 'RoleRegistry + presenter + skin selection', 'H1c', 'visual change only', 'H4', []],
  ['11_TIER_HANDOFF', 'paired-device mesh + redacted snapshot', 'H1a', 'read-only mirror', null, ['pairing', 'revocation']],
  ['12_PLAY_MINIGAME', 'Focus 16 Game Forge + isolated launcher', 'H2', 'project view only', 'H4', ['isolation_signoff', 'trap_save_stop_restore']],
]
export const INTENTS = freeze(intentRows.map(([id, owner, first, result, effect, needs]) =>
  freeze({id, owner, first, result, effect, needs: freeze(needs)})))

/**
 * An intent selects a pathway and never confers permission. An effect needs its
 * stage, an authorization from a trusted user channel and every named proof.
 */
export function intentResult(id, {stage = 'H0b', authorized = false, proofs = []} = {}) {
  const row = INTENTS.find(intent => intent.id === id)
  const at = STAGES.indexOf(stage)
  if (!row || at < 0 || !Array.isArray(proofs)) return {ok: false, error: 'unavailable', effect: false}
  if (row.first !== null && at < STAGES.indexOf(row.first)) return {ok: false, error: 'unavailable', effect: false}
  const needsMet = row.needs.every(proof => proofs.includes(proof))
  if (row.id === '11_TIER_HANDOFF' && !needsMet) return {ok: false, error: 'unavailable', effect: false}
  const effect = row.effect !== null && at >= STAGES.indexOf(row.effect) && authorized === true && needsMet
  return {ok: true, owner: row.owner, result: row.result, effect}
}
