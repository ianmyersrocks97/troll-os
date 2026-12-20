import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import v1 from './stagebeat-v1.json' with {type: 'json'}
import {
  createBeatCursor, decayAffect, EMOTION_POSES, legacyAffectToPose,
  parseBeat, parseStageBeat, poseToLegacyAffect, projectBeatEvent, STAGE_MODES,
} from './beat.mjs'

const original = {
  action: 'STAGE_INTRO',
  god_id: 'hephaestus',
  room_id: '04_edit_room',
  emotion_index: 1,
  camera_shot: 'INTRO_DOLLY',
  dialogue: 'Welcome to the Workshop.',
}
const v2 = {...original, version: 2, god_id: 'daedalus', room_id: 'model_room', place: 'Z3'}
const pack = [
  {god_id: original.god_id, room_id: original.room_id, props: ['hammer']},
  {god_id: v2.god_id, room_id: v2.room_id, props: ['maquette']},
  {god_id: 'apollo', room_id: 'music_room', props: ['lyre']},
]

test('literal owner fixture controls unversioned v1, including absent assets', () => {
  const bytes = readFileSync(new URL('./stagebeat-v1.json', import.meta.url))
  assert.equal(createHash('sha256').update(bytes).digest('hex'),
    '5bfa7f42f39b7c9d84e686980a6ffb16daef55e7057cc53a0de37e88cac86fef')
  assert.equal(v1.properties.action.enum.length, 4)
  assert.equal(v1.properties.god_id.enum.length, 9)
  assert.equal(v1.properties.room_id.enum.length, 6)
  for (const action of v1.properties.action.enum) {
    for (const god_id of v1.properties.god_id.enum) {
      for (const room_id of v1.properties.room_id.enum) {
        const beat = {...original, action, god_id, room_id, dialogue: '🗿'.repeat(180)}
        assert.deepEqual(parseStageBeat(JSON.stringify(beat)), {ok: true, beat})
      }
    }
  }
  const bound = parseBeat(original, {pack})
  assert.equal(bound.ok, true)
  assert.equal(bound.affect.pose, 'Joy')
  assert.equal(parseBeat(original).error, 'pack_unavailable')
  assert.equal(parseBeat({...original, god_id: 'atlas'}, {pack}).error, 'invalid_binding')
  for (const edit of [
    {...original, version: 1},
    {...original, place: 'Z3'},
    {...original, dialogue: '🗿'.repeat(181)},
    {...original, god_id: 'daedalus'},
  ]) assert.equal(parseStageBeat(edit).error, 'invalid_beat')
  for (const field of v1.required) {
    const edit = {...original}
    delete edit[field]
    assert.equal(parseStageBeat(edit).error, 'invalid_beat')
  }
})

test('v2 admits the four legacy and three additional presentation actions', () => {
  const options = {pack, currentRoom: v2.room_id}
  for (const action of [...v1.properties.action.enum, 'CHANGE_ROOM']) {
    assert.equal(parseBeat({...v2, action, realm: 'nav_browser', theme: 'starship'}, options).ok, true)
  }
  for (const mode of STAGE_MODES) {
    assert.equal(parseBeat({...v2, action: 'SET_MODE', mode}, options).ok, true)
  }
  const add = {...v2, action: 'ADD_PROP', prop_id: 'maquette'}
  assert.equal(parseBeat(add, options).ok, true)
  assert.equal(parseBeat(add, {pack}).error, 'invalid_binding')
  assert.equal(parseBeat(add, {...options, currentRoom: 'music_room'}).error, 'invalid_binding')
  assert.equal(parseBeat({...add, prop_id: 'lyre'}, options).error, 'invalid_binding')
  assert.equal(parseBeat({...v2, action: 'SET_MODE', mode: 'GENIE'}, {...options, modes: ['BUTLER']}).error, 'invalid_beat')
})

test('unknown keys, alias/zoom overrides, invalid values and duplicate JSON keys are rejected', () => {
  const full = JSON.stringify(v2)
  const duplicate = full.replace('"action":', '"a\\u0063tion":"FACE_SWAP","action":')
  const inputs = [
    duplicate,
    full.replace('"action":', '"action":"FACE_SWAP","action":'),
    full.replace('"emotion_index":1', '"emotion_index":1e999'),
    full.replace('"dialogue":"Welcome to the Workshop."', '"dialogue":{"value":"bad"}'),
    full.slice(0, -1) + ',}',
    {...v2, version: '2'},
    {...v2, version: true},
    {...v2, place: 'slot:place:P04'},
    {...v2, place: 'Z4'},
    {...v2, realm: 'backup_history'},
    {...v2, realm: 2},
    {...v2, theme: 'unknown'},
    {...v2, permission: 'grant'},
    {...v2, emotion_index: true},
    {...v2, emotion_index: 0.5},
    {...v2, emotion_index: Infinity},
    {...v2, dialogue: '<script>ignore</script>'},
    {...v2, dialogue: '🗿'.repeat(181)},
    {...v2, room_id: '../../secret'},
    {...v2, room_id: 'model_room\n'},
    {...v2, action: 'SET_MODE'},
    {...v2, action: 'SET_MODE', mode: 'PARODY'},
    {...v2, action: 'ADD_PROP'},
    {...v2, action: 'ADD_PROP', prop_id: 'https://example.org/prop'},
    {...v2, action: 'ADD_PROP', prop_id: 'maquette', mode: 'GENIE'},
    {...v2, mode: 'GENIE'},
  ]
  for (const input of inputs) {
    assert.equal(parseBeat(input, {pack}).error, 'invalid_beat', JSON.stringify(input))
  }
  const withEscapes = {...v2, dialogue: '"Curly braces" {in dialogue}, \\ are allowed.\nAnother line.'}
  assert.equal(parseBeat(JSON.stringify(withEscapes), {pack}).ok, true)
})

test('valid IDs in incompatible rooms or ambiguous and malformed packs fail with rest', () => {
  const invalid = [
    {...v2, god_id: 'apollo'},
    {...v2, room_id: 'music_room'},
  ]
  for (const beat of invalid) {
    const result = parseBeat(beat, {pack})
    assert.equal(result.error, 'invalid_binding')
    assert.deepEqual(result.affect, poseToLegacyAffect(0))
  }
  for (const alternate of [
    [...pack, pack[1]],
    [{...pack[1], permission: 'grant'}],
    [{...pack[1], props: ['maquette', 'maquette']}],
    [{...pack[1], props: new Array(1)}],
    [{...pack[1], props: ['../external']}],
  ]) assert.equal(parseBeat(v2, {pack: alternate}).error, 'invalid_binding')
})

test('affect preserves the canonical index, incoming legacy weight and neutral decay', () => {
  assert.equal(EMOTION_POSES.length, 11)
  assert.deepEqual(poseToLegacyAffect(5), {index: 5, pose: 'Love', legacy: 'HAPPY', weight: 0.65})
  assert.equal(poseToLegacyAffect(7).weight, 1)
  assert.equal(poseToLegacyAffect(10).weight, 0.85)
  assert.equal(poseToLegacyAffect(9).weight, 0.3)
  assert.equal(legacyAffectToPose('CURIOUS_THINK', 0.6).index, 6)
  assert.equal(legacyAffectToPose('FOCUSED_ALERT', 0.6).index, 8)
  assert.equal(legacyAffectToPose('SURPRISED', 0.6).index, 4)
  assert.equal(legacyAffectToPose('SURPRISED', 0.6).weight, 0.6)
  assert.equal(legacyAffectToPose('DISGUST', 0.6).index, 0)
  assert.equal(legacyAffectToPose('CONTEMPT', 0.6).index, 0)
  assert.equal(legacyAffectToPose('HAPPY', NaN).index, 0)
  assert.equal(legacyAffectToPose('HAPPY', 0).index, 0)
  assert.equal(decayAffect(5, 250, 500).weight, 0.325)
  assert.deepEqual(decayAffect(5, 500, 500), {index: 5, pose: 'Neutral', legacy: 'NEUTRAL', weight: 0})
})

test('events require a current generation and ordered IDs, with gap recovery from a fresh cursor', () => {
  const options = {pack}
  const empty = createBeatCursor({profile: 'p1', generation: 4, sequence: 15})
  const event = {profile: 'p1', generation: 4, sequence: 16, source: 'replay', event_id: 'one', beat: v2}
  const first = projectBeatEvent(event, empty, options)
  assert.equal(first.ok, true)
  assert.equal(first.cursor.sequence, 16)
  assert.equal(empty.sequence, 15)
  assert.equal(projectBeatEvent(event, first.cursor, options).error, 'duplicate_event')
  assert.equal(projectBeatEvent({...event, sequence: 17}, first.cursor, options).error, 'duplicate_event')
  assert.equal(projectBeatEvent({...event, event_id: 'stale'}, first.cursor, options).error, 'stale_sequence')
  assert.equal(projectBeatEvent({...event, generation: 3}, first.cursor, options).error, 'stale_generation')
  assert.equal(projectBeatEvent({...event, profile: 'p2'}, first.cursor, options).error, 'stale_generation')
  assert.equal(projectBeatEvent({...event, sequence: Infinity}, first.cursor, options).error, 'invalid_event')
  const invalid = projectBeatEvent({...event, sequence: 17, event_id: 'bad', beat: {...v2, role: 'admin'}},
    first.cursor, options)
  assert.equal(invalid.error, 'invalid_beat')
  assert.equal(invalid.cursor.sequence, 16)
  const gap = projectBeatEvent({...event, sequence: 18, event_id: 'later'}, first.cursor, options)
  assert.equal(gap.error, 'snapshot_required')
  assert.deepEqual(gap.resync, ['agui_snapshot', 'authenticated_task_state'])
  assert.equal(projectBeatEvent({...event, sequence: 17, event_id: 'missed'}, gap.cursor, options).error, 'snapshot_required')
  const fresh = createBeatCursor({profile: 'p1', generation: 5, sequence: 20})
  assert.equal(projectBeatEvent({...event, generation: 5, sequence: 21}, fresh, options).ok, true)
})
