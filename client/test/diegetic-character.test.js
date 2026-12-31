import test from 'node:test'
import assert from 'node:assert/strict'
import {ARCHETYPE_REGISTRY} from '../src/world/sandbox/sector-layout.js'
import {CharacterState, VERB_TO_CLIP, createDiegeticCharacter} from '../src/world/sandbox/diegetic-character.js'

test('all 10 archetype verbs map to valid shared animation clips', () => {
  const validClips = new Set(['typing', 'sorting', 'sketching', 'channeling'])
  for (const arch of ARCHETYPE_REGISTRY) {
    assert.ok(Object.hasOwn(VERB_TO_CLIP, arch.verb), arch.verb)
    assert.ok(validClips.has(VERB_TO_CLIP[arch.verb]), `${arch.verb} -> ${VERB_TO_CLIP[arch.verb]}`)
  }
})

test('character transitions IDLE -> RUNNING -> WAITING_FOR_USER -> DONE -> IDLE with collision-free stand offset', () => {
  const seen = []
  const char = createDiegeticCharacter({
    homePos: {x: 0, y: 0, z: 0},
    moveSpeed: 4,
    standOffset: 0.95,
    doneDurationSec: 1.5,
    onStateChange: s => seen.push(s.state),
  })
  assert.equal(char.getState().state, CharacterState.IDLE)
  assert.equal(char.getState().animationClip, 'ambient_idle')

  const anchor = {x: 4, y: 0, z: 0, yaw: 0}
  char.bindJob({toolId: 'family_calendar', slotIndex: 0, anchor, verb: 'pinning_checking', status: CharacterState.RUNNING})
  assert.equal(char.getState().state, CharacterState.RUNNING)
  assert.equal(char.getState().animationClip, 'sorting')

  // Walk to stand point (4, 0, 0.95) - never overlapping prop center (4, 0, 0).
  for (let i = 0; i < 40; i++) char.update(0.1)
  const arrived = char.getState()
  assert.equal(arrived.arrived, true)
  const distToProp = Math.hypot(arrived.position.x - anchor.x, arrived.position.z - anchor.z)
  assert.ok(distToProp >= 0.85 && distToProp <= 1.05, `unexpected stand distance: ${distToProp}`)

  // WAITING_FOR_USER faces camera and plays beckoning clip.
  char.bindJob({toolId: 'family_calendar', slotIndex: 0, anchor, verb: 'pinning_checking', status: CharacterState.WAITING_FOR_USER})
  const waiting = char.update(0.25, {cameraPos: {x: 4, y: 0, z: 10}})
  assert.equal(waiting.state, CharacterState.WAITING_FOR_USER)
  assert.equal(waiting.animationClip, 'beckoning')
  assert.ok(Math.abs(waiting.yaw) < 0.25, `expected facing camera yaw ~0, got ${waiting.yaw}`)

  // DONE celebrates briefly then returns to IDLE automatically.
  char.bindJob({toolId: 'family_calendar', slotIndex: 0, anchor, verb: 'pinning_checking', status: CharacterState.DONE})
  assert.equal(char.getState().animationClip, 'celebrating')
  for (let i = 0; i < 10; i++) char.update(0.2)
  assert.equal(char.getState().state, CharacterState.IDLE)
  assert.equal(char.getState().animationClip, 'ambient_idle')

  // Walks calmly back toward homePos.
  for (let i = 0; i < 40; i++) char.update(0.1)
  const back = char.getState()
  assert.ok(Math.hypot(back.position.x, back.position.z) < 0.2)
  assert.deepEqual(seen, ['RUNNING', 'WAITING_FOR_USER', 'DONE', 'IDLE'])
})

test('WAITING_FOR_USER and DONE both walk to the slot when triggered from afar', () => {
  const anchor = {x: 5, y: 0, z: 0, yaw: 0}
  const waitChar = createDiegeticCharacter({homePos: {x: 0, y: 0, z: 0}, moveSpeed: 4, standOffset: 0.95})
  waitChar.bindJob({toolId: 'family_calendar', slotIndex: 0, anchor, status: CharacterState.WAITING_FOR_USER})
  for (let i = 0; i < 40; i++) waitChar.update(0.1, {cameraPos: {x: 5, y: 0, z: 10}})
  const w = waitChar.getState()
  assert.equal(w.arrived, true)
  assert.equal(w.animationClip, 'beckoning')
  assert.ok(Math.hypot(w.position.x - anchor.x, w.position.z - anchor.z) <= 1.05)

  const doneChar = createDiegeticCharacter({homePos: {x: 0, y: 0, z: 0}, moveSpeed: 4, standOffset: 0.95, doneDurationSec: 1.0})
  doneChar.bindJob({toolId: 'family_calendar', slotIndex: 0, anchor, status: CharacterState.DONE})
  // Still walking after 0.5s: must remain DONE and not consume celebration timer before arrival.
  for (let i = 0; i < 5; i++) doneChar.update(0.1)
  assert.equal(doneChar.getState().state, CharacterState.DONE)
  assert.equal(doneChar.getState().arrived, false)
  // Arrive (~1.27s total) then confirm DONE while celebrating before 1.0s expires.
  for (let i = 0; i < 10; i++) doneChar.update(0.1)
  assert.equal(doneChar.getState().state, CharacterState.DONE)
  assert.equal(doneChar.getState().arrived, true)
  for (let i = 0; i < 12; i++) doneChar.update(0.1)
  assert.equal(doneChar.getState().state, CharacterState.IDLE)
})
