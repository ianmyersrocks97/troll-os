import test from 'node:test'
import assert from 'node:assert/strict'
import {join} from 'node:path'
import {pathToFileURL} from 'node:url'

import {
  HAND_STATES,
  SIGN_CATALOG,
  SPELL_TO_SIGN,
  normalizeHandLandmarks,
  classifyHandSign,
  createHandSignTracker,
} from '../src/input/handSigns.js'
import {
  FACTOR_SYMBOL_SHAPES,
  MAX_RING_SEQUENCE,
  buildFactorSymbolMesh,
  createFirstPersonViewmodel,
} from '../src/world/sandbox/fp-viewmodel.js'
import {disposeMyr5ShadingCache} from '../src/world/sandbox/myr5-shading.js'

const threePath = join(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3', 'node_modules/three/build/three.module.js')
const THREE = await import(pathToFileURL(threePath).href)

/** Synthesizes 21 normalized MediaPipe hand landmarks matching a desired finger_curl_mask & wrist position. */
function fakeLandmarks(curls, {wristX = 0.5, wristY = 0.55, scale = 0.14} = {}) {
  const lm = Array.from({length: 21}, () => ({x: wristX, y: wristY, z: 0}))
  lm[0] = {x: wristX, y: wristY, z: 0}
  lm[5] = {x: wristX - scale * 0.35, y: wristY - scale * 0.9, z: 0}
  lm[9] = {x: wristX, y: wristY - scale, z: 0}
  lm[17] = {x: wristX + scale * 0.42, y: wristY - scale * 0.85, z: 0}

  // Thumb tip (4) distance from pinky MCP (17) encodes thumb curl
  const thumbDist = scale * (0.55 + (1 - curls[0]) * 0.95)
  lm[2] = {x: wristX - scale * 0.4, y: wristY - scale * 0.4, z: 0}
  lm[4] = {x: lm[17].x - thumbDist, y: lm[17].y, z: 0}

  // Index, Middle, Ring, Pinky: PIP at 1.0*scale, TIP at ratio*scale from wrist
  const xOffs = [-0.35, -0.08, 0.16, 0.40]
  const pairs = [[6, 8], [10, 12], [14, 16], [18, 20]]
  for (let i = 0; i < 4; i++) {
    const c = curls[i + 1]
    const ratio = 0.92 + (1 - c) * 0.72
    const [pip, tip] = pairs[i]
    lm[pip] = {x: wristX + scale * xOffs[i], y: wristY - scale * 1.15, z: 0}
    const pipDist = Math.hypot(lm[pip].x - wristX, lm[pip].y - wristY)
    const dirX = (lm[pip].x - wristX) / pipDist
    const dirY = (lm[pip].y - wristY) / pipDist
    lm[tip] = {x: wristX + dirX * pipDist * ratio, y: wristY + dirY * pipDist * ratio, z: 0}
  }
  return lm
}

test('Hand sign classifier normalizes by wrist-to-MCP scale, classifies signs, handles bottom-15% dead-zone & two-handed proximity', () => {
  // Bottom 15% resting-hand dead-zone forces IDLE
  const resting = fakeLandmarks([0.1, 0.0, 0.0, 0.9, 0.9], {wristY: 0.91})
  const restRes = classifyHandSign(resting)
  assert.equal(restRes.deadzone, true)
  assert.equal(restRes.signId, 'idle_open')

  // Fire sign (index + middle up, ring + pinky curled) works at two completely different camera distances!
  const fireNear = fakeLandmarks([0.1, 0.0, 0.0, 0.9, 0.9], {scale: 0.22})
  const fireFar = fakeLandmarks([0.1, 0.0, 0.0, 0.9, 0.9], {scale: 0.08})
  const rNear = classifyHandSign(fireNear)
  const rFar = classifyHandSign(fireFar)
  assert.equal(rNear.signId, 'elem_fire_t1')
  assert.equal(rFar.signId, 'elem_fire_t1')
  assert.ok(rNear.confidence >= 0.85 && rFar.confidence >= 0.85)

  // Lightning horns (index + pinky up, middle + ring curled)
  const bolt = fakeLandmarks([0.3, 0.0, 0.9, 0.9, 0.0])
  assert.equal(classifyHandSign(bolt).signId, 'elem_lightning_t1')

  // Two-handed Domain seal (wrists within proximity threshold mitigates rear-hand occlusion)
  const domL = fakeLandmarks([0.2, 0.0, 0.02, 0.9, 0.92], {wristX: 0.45, wristY: 0.50})
  const domR = fakeLandmarks([0.2, 0.0, 0.02, 0.9, 0.92], {wristX: 0.56, wristY: 0.51})
  const domRes = classifyHandSign(domR, domL)
  assert.equal(domRes.signId, 'cast_domain_t1')
  assert.ok(domRes.confidence >= 0.85)
})

test('3-stage hysteresis buffer confirms after hold_ms, resists flicker above confidence_exit, and honors SANDBOX stance gate', () => {
  const events = []
  const tracker = createHandSignTracker({
    holdMs: 100,
    confidenceEnter: 0.80,
    confidenceExit: 0.55,
    onSignConfirmed: e => events.push(e),
  })
  const fireLm = fakeLandmarks([0.1, 0.0, 0.0, 0.9, 0.9])

  // Stage 1: 40ms + 40ms = 80ms -> still READING, not confirmed yet
  tracker.update({right: fireLm}, 0.04, {stanceMode: 'COMBAT'})
  assert.equal(tracker.hands.right.state, HAND_STATES.READING)
  assert.equal(events.length, 0)
  tracker.update({right: fireLm}, 0.04, {stanceMode: 'COMBAT'})
  assert.equal(tracker.hands.right.state, HAND_STATES.READING)
  assert.equal(events.length, 0)

  // Stage 2: crosses 100ms -> locks CONFIRMED_HOLD and emits SIGN_CONFIRMED!
  tracker.update({right: fireLm}, 0.03, {stanceMode: 'COMBAT'})
  assert.equal(tracker.hands.right.state, HAND_STATES.CONFIRMED_HOLD)
  assert.equal(tracker.hands.right.activeSign, 'elem_fire_t1')
  assert.equal(events.length, 1)
  assert.equal(events[0].spellId, 'pele.caldera_forge')

  // SANDBOX stance gate: allows pose preview on left hand without emitting spell-dispatch event
  tracker.update({left: fireLm}, 0.12, {stanceMode: 'SANDBOX'})
  assert.equal(tracker.hands.left.activeSign, 'elem_fire_t1')
  assert.equal(events.length, 1, 'SANDBOX stance must not emit spell SIGN_CONFIRMED event')

  // Resting-hand dead-zone resets cleanly to IDLE
  tracker.update({right: fakeLandmarks([0.1, 0.0, 0.0, 0.9, 0.9], {wristY: 0.92})}, 0.05, {stanceMode: 'COMBAT'})
  assert.equal(tracker.hands.right.state, HAND_STATES.IDLE)
})

test('Skyrim Dual First-Person Viewmodel + Doctor Strange Time-Stone Rings grow symbol sequence, printed like the spells', () => {
  const vm = createFirstPersonViewmodel({THREE, fov: 60, aspect: 16 / 9})
  assert.equal(vm.camera.fov, 60)
  assert.ok(vm.slots.left.rig.fingers.length === 5 && vm.slots.right.rig.fingers.length === 5)
  assert.notEqual(vm.slots.left.phaseOffset, vm.slots.right.phaseOffset, 'L/R idle sway phases must be offset')

  // Every factor sign builds a crisp pure-geometry symbol mesh
  const dummyMat = new THREE.MeshBasicMaterial()
  const geos = []
  for (const signId of Object.keys(FACTOR_SYMBOL_SHAPES)) {
    const sym = buildFactorSymbolMesh(THREE, signId, dummyMat, g => { geos.push(g); return g })
    assert.ok(sym.children.length >= 2, `symbol ${signId} must have medallion + geometric glyph`)
  }
  for (const g of geos) g.dispose()
  dummyMat.dispose()

  // Time-Stone ring materials carry no bitmap; with ink they are runes and bright lines, marked as printed, and no clarity setting exists
  let taggedRingMeshes = 0
  vm.slots.right.rings.root.traverse(o => {
    if (o.isMesh) {
      taggedRingMeshes++
      assert.ok(!o.material.map, 'ring materials must be untextured'); assert.equal(o.material.userData.asciiClarityAlpha, undefined)
    }
  })
  assert.ok(taggedRingMeshes >= 6, `expected Time-Stone concentric rings, got ${taggedRingMeshes}`)
  const inked = createFirstPersonViewmodel({THREE, ink: {uniforms: {}, INK: '/*ink*/', INK_BLEND: {}}}), runes = []
  inked.slots.right.rings.root.traverse(o => { if (o.isMesh) { assert.match(o.material.fragmentShader, /2\.5\)/); if (o.name === 'runes') runes.push(o) } })
  assert.equal(runes.length, 4); inked.addRingFactor('right', 'elem_fire_t1'); inked.update(.03); inked.dispose()

  // Chain growing spell sequence around the hand: 1 -> 2 -> 4 factors unfurl Rings 1, 2, 3!
  vm.addRingFactor('right', 'elem_fire_t1')
  vm.addRingFactor('right', 'cast_cleave_t1')
  vm.addRingFactor('right', 'elem_void_t1')
  vm.addRingFactor('right', 'elem_lightning_t1')
  assert.equal(vm.getSequence('right').length, 4)
  assert.ok(vm.slots.right.confirmPop > 0.9, 'confirm pop impulse must trigger on sign lock')

  // Step viewmodel update & verify Time-Stone rings open and hands animate with procedural sway + punch
  vm.triggerPunch(1)
  for (let i = 0; i < 12; i++) vm.update(0.03, {walkSpeed: 2.5, yawDelta: 0.02, pitchDelta: -0.01, headLean: {roll: 6}})
  assert.equal(vm.slots.right.rings.root.visible, true)

  vm.clearRings()
  assert.equal(vm.getSequence('right').length, 0)
  vm.dispose()
  disposeMyr5ShadingCache()
})
