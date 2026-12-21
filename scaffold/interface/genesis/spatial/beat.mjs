import v1 from './stagebeat-v1.json' with {type: 'json'}
import {SPATIAL_ALIASES, WORLD_THEMES} from './world.mjs'

export const STAGE_MODES = Object.freeze(['BUTLER', 'GENIE', 'PANTHEON'])
const extraActions = ['CHANGE_ROOM', 'SET_MODE', 'ADD_PROP']
export const v2Actions = Object.freeze([...v1.properties.action.enum, ...extraActions])
export const zooms = Object.freeze(['Z0', 'Z1', 'Z2', 'Z3'])
const assetId = /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$/
const eventId = /^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}$/
const themeKey = /^[a-z][a-z0-9_-]{0,39}$/

const poses = [
  ['Neutral', 'NEUTRAL', 0],
  ['Joy', 'HAPPY', 1],
  ['Anger', 'ANGRY', 1],
  ['Sadness', 'SAD', 1],
  ['Fear', 'FEAR', 1],
  ['Love', 'HAPPY', 0.65],
  ['Confusion', 'CURIOUS_THINK', 1],
  ['Excitement', 'HAPPY', 1],
  ['Calm', 'RELAXED', 1],
  ['Shyness', 'SAD', 0.30],
  ['Pride', 'HAPPY', 0.85],
]
export const EMOTION_POSES = Object.freeze(poses.map(([pose]) => pose))
const legacyIndices = new Map([
  ['NEUTRAL', 0], ['DISGUST', 0], ['CONTEMPT', 0],
  ['HAPPY', 1], ['ANGRY', 2], ['SAD', 3], ['FEAR', 4], ['SURPRISED', 4],
  ['CURIOUS_THINK', 6], ['RELAXED', 8], ['FOCUSED_ALERT', 8],
])
const validWeight = weight => Number.isFinite(weight) && weight >= 0 && weight <= 1
const validIndex = index => Number.isInteger(index) && index >= 0 && index < poses.length
const neutral = Object.freeze({index: 0, pose: 'Neutral', legacy: 'NEUTRAL', weight: 0})

/** Retain the exact board index alongside the legacy affect and weighted pose. */
export function poseToLegacyAffect(index, weight = 1) {
  if (!validIndex(index) || !validWeight(weight)) return neutral
  const [pose, legacy, multiplier] = poses[index]
  return weight === 0
    ? {...neutral, index}
    : {index, pose, legacy, weight: weight * multiplier}
}

/** Lossy legacy input uses the incoming weight without applying an authored multiplier. */
export function legacyAffectToPose(legacy, weight) {
  const index = legacyIndices.get(legacy)
  if (!index || !validWeight(weight) || weight === 0) return neutral
  return {index, pose: poses[index][0], legacy: poses[index][1], weight}
}

export function decayAffect(index, elapsedMs, durationMs, weight = 1) {
  if (!Number.isFinite(elapsedMs) || elapsedMs < 0 ||
    !Number.isFinite(durationMs) || durationMs <= 0 || !validWeight(weight)) return neutral
  return poseToLegacyAffect(index, weight * Math.max(0, 1 - elapsedMs / durationMs))
}

function matches(pattern, value) {
  return typeof value === 'string' && pattern.exec(value)?.[0] === value
}

function jsonRecord(value) {
  if (!value || typeof value !== 'object') return false
  const prototype = Object.getPrototypeOf(value)
  return (prototype === Object.prototype || prototype === null) &&
    Reflect.ownKeys(value).every(key => {
      const field = Object.getOwnPropertyDescriptor(value, key)
      return typeof key === 'string' && field.enumerable && Object.hasOwn(field, 'value')
    })
}

// StageBeat has flat primitive fields. Scan member names before JSON.parse can
// discard duplicates, including spellings that use equivalent JSON escapes.
function readFlatJson(input) {
  if (input.length > 8192) return null
  const begin = /^[\t\n\r ]*\{[\t\n\r ]*/.exec(input)
  if (!begin) return null
  const string = /"(?:[^"\\\u0000-\u001f]|\\(?:["\\/bfnrt]|u[\da-fA-F]{4}))*"/.source
  const number = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.source
  const space = /[\t\n\r ]*/.source
  const member = new RegExp(`(${string})${space}:${space}(?:${string}|${number}|true|false|null)${space}([,}])${space}`, 'y')
  const names = new Set()
  member.lastIndex = begin[0].length
  while (member.lastIndex < input.length) {
    const match = member.exec(input)
    if (!match) return null
    const key = JSON.parse(match[1])
    if (names.has(key)) return null
    names.add(key)
    if (match[2] === '}') return member.lastIndex === input.length ? JSON.parse(input) : null
  }
  return null
}

function failure(error) {
  return {ok: false, error, affect: neutral}
}

function validPlainText(value) {
  return !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\p{Cs}]|<\s*\/?\s*[a-z!?]/iu.test(value)
}

/** Structural parsing only. This does not bind a character, room, or prop. */
export function parseStageBeat(input, {themes = WORLD_THEMES, modes = STAGE_MODES} = {}) {
  const value = typeof input === 'string' ? readFlatJson(input) : input
  if (!jsonRecord(value)) return failure('invalid_beat')

  const versioned = Object.hasOwn(value, 'version')
  if (versioned && value.version !== 2) return failure('invalid_beat')
  const required = v1.required
  const extra = versioned ? ['version', 'place', 'realm', 'theme'] : []
  if (versioned && value.action === 'SET_MODE') extra.push('mode')
  if (versioned && value.action === 'ADD_PROP') extra.push('prop_id')
  if (!required.every(key => Object.hasOwn(value, key)) ||
    !Object.keys(value).every(key => required.includes(key) || extra.includes(key))) {
    return failure('invalid_beat')
  }

  const rules = v1.properties
  const actions = versioned ? v2Actions : rules.action.enum
  const validIds = versioned ? matches(assetId, value.god_id) && matches(assetId, value.room_id)
    : rules.god_id.enum.includes(value.god_id) && rules.room_id.enum.includes(value.room_id)
  if (!actions.includes(value.action) || !validIds || !rules.camera_shot.enum.includes(value.camera_shot) ||
    !Number.isInteger(value.emotion_index) || value.emotion_index < rules.emotion_index.minimum ||
    value.emotion_index > rules.emotion_index.maximum || typeof value.dialogue !== 'string' ||
    value.dialogue.length > rules.dialogue.maxLength * 2 || [...value.dialogue].length > rules.dialogue.maxLength) {
    return failure('invalid_beat')
  }

  if (versioned && (
    !validPlainText(value.dialogue) ||
    (Object.hasOwn(value, 'place') && !zooms.includes(value.place)) ||
    (Object.hasOwn(value, 'realm') && !SPATIAL_ALIASES.includes(value.realm)) ||
    (Object.hasOwn(value, 'theme') && (!matches(themeKey, value.theme) ||
      !Array.isArray(themes) || !themes.includes(value.theme))) ||
    (value.action === 'SET_MODE' && (!Object.hasOwn(value, 'mode') || !STAGE_MODES.includes(value.mode) ||
      !Array.isArray(modes) || !modes.includes(value.mode))) ||
    (value.action === 'ADD_PROP' && (!Object.hasOwn(value, 'prop_id') || !matches(assetId, value.prop_id)))
  )) return failure('invalid_beat')

  return {ok: true, beat: {...value}}
}

function packBinding(pack, beat) {
  if (pack == null) return 'pack_unavailable'
  if (!Array.isArray(pack) || pack.length > 256) return 'invalid_binding'
  const pairs = new Set()
  let binding
  for (const entry of pack) {
    if (!jsonRecord(entry) || Object.keys(entry).length !== 3 ||
      !['god_id', 'room_id', 'props'].every(key => Object.hasOwn(entry, key)) ||
      !matches(assetId, entry.god_id) || !matches(assetId, entry.room_id) ||
      !Array.isArray(entry.props) || entry.props.length > 128 ||
      Array.from(entry.props).some(prop => !matches(assetId, prop)) ||
      new Set(entry.props).size !== entry.props.length) return 'invalid_binding'
    const pair = `${entry.god_id}/${entry.room_id}`
    if (pairs.has(pair)) return 'invalid_binding'
    pairs.add(pair)
    if (entry.god_id === beat.god_id && entry.room_id === beat.room_id) binding = entry
  }
  return binding ?? 'invalid_binding'
}

/** Bind both versions to the exact pair supplied by the admitted local pack. */
export function parseBeat(input, options = {}) {
  const parsed = parseStageBeat(input, options)
  if (!parsed.ok) return parsed
  const {beat} = parsed
  const binding = packBinding(options.pack, beat)
  if (typeof binding === 'string') return failure(binding)
  if (beat.action === 'ADD_PROP' &&
    (options.currentRoom !== beat.room_id || !binding.props.includes(beat.prop_id))) return failure('invalid_binding')
  return {ok: true, beat, affect: poseToLegacyAffect(beat.emotion_index)}
}

const resync = Object.freeze(['agui_snapshot', 'authenticated_task_state'])
const recentLimit = 64
const ordinal = value => Number.isSafeInteger(value) && value >= 0
const eventFields = ['profile', 'generation', 'sequence', 'source', 'event_id', 'beat']

/** Initialize or replace the playback cursor with coordinates from the trusted snapshot. */
export function createBeatCursor({profile, generation, sequence}) {
  if (!matches(eventId, profile) || !ordinal(generation) || !ordinal(sequence)) {
    throw new TypeError('Invalid spatial beat cursor')
  }
  return {profile, generation, sequence, seen: [], needsSnapshot: false}
}

/**
 * Order one coordinator event in a caller-owned cursor. `payload` names the single
 * presentational field the envelope carries. Returns a failure, or the dedupe id.
 */
export function admitEvent(event, cursor, payload = 'beat') {
  const fields = [...eventFields.slice(0, -1), payload]
  if (!jsonRecord(event) || Object.keys(event).length !== fields.length ||
    !fields.every(key => Object.hasOwn(event, key)) ||
    !matches(eventId, event.profile) || !ordinal(event.generation) || !ordinal(event.sequence) ||
    !matches(eventId, event.source) || !matches(eventId, event.event_id)) {
    return {...failure('invalid_event'), cursor}
  }
  if (event.profile !== cursor.profile || event.generation < cursor.generation) {
    return {...failure('stale_generation'), cursor}
  }
  const id = `${event.source}/${event.event_id}`
  if (event.generation === cursor.generation && cursor.seen.includes(id)) {
    return {...failure('duplicate_event'), cursor}
  }
  if (cursor.needsSnapshot || event.generation > cursor.generation || event.sequence > cursor.sequence + 1) {
    return {...failure('snapshot_required'), cursor: {...cursor, needsSnapshot: true}, resync}
  }
  if (event.sequence <= cursor.sequence) return {...failure('stale_sequence'), cursor}
  return {ok: true, id}
}

/** Advance the cursor past an admitted event. */
export function advanceCursor(cursor, event, id) {
  return {...cursor, sequence: event.sequence, seen: [...cursor.seen.slice(1 - recentLimit), id]}
}

/**
 * Project in-order presentational events into a caller-owned cursor. A gap stays
 * latched until the caller installs a fresh trusted cursor. No I/O is performed.
 */
export function projectBeatEvent(event, cursor, options = {}) {
  const admitted = admitEvent(event, cursor)
  if (!admitted.ok) return admitted
  const parsed = parseBeat(event.beat, options)
  if (!parsed.ok) return {...parsed, cursor}
  return {...parsed, cursor: advanceCursor(cursor, event, admitted.id)}
}
