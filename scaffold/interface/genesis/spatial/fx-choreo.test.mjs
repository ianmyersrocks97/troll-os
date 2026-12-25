import test from 'node:test'
import assert from 'node:assert/strict'
import {dirname, join} from 'node:path'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {
  CHOREO_KINDS,
  CHOREO_POOL,
  MIN_FLASH_GAP_MS,
  ambientCrystalPieces,
  choreoPieces,
  createFlashGate,
  createFxChoreo,
} from './fx-choreo.mjs'
import {HIT_MS} from './staging.mjs'
import {LIFE_MS, stepBreathe} from './actor-clock.mjs'

const threeModule = join(dirname(cityRequire.resolve('three')), 'three.module.js')
const THREE = await import(pathToFileURL(threeModule))

test('every choreography FX kind is deterministic, bold, finite, and ends cleanly', () => {
  for (const kind of CHOREO_KINDS) {
    let widest = 0
    for (let age = 0; age < HIT_MS; age += 30) {
      const rows = choreoPieces(kind, age)
      assert.deepEqual(rows, choreoPieces(kind, age))
      assert.ok(rows.length <= CHOREO_POOL)
      assert.ok(rows.flat().every(Number.isFinite))
      widest = Math.max(widest, ...rows.map(r => Math.max(r[3], r[4])))
    }
    assert.ok(widest >= 0.08, `${kind} too small for engraving: ${widest}`)
    assert.deepEqual(choreoPieces(kind, HIT_MS), [])
  }
  assert.deepEqual(choreoPieces('constructor', 10), [])
  assert.deepEqual(choreoPieces('lightning', -5), [])
})

test('flash gate enforces <= 3 flashes per second and restores room lights exactly', () => {
  const gate = createFlashGate()
  assert.equal(gate.trigger(1000, 200), true)
  assert.equal(gate.trigger(1100, 200), false, 'blocked within 334 ms window')
  assert.ok(gate.strength(1100) > 0.5)
  assert.equal(gate.strength(1250), 0)
  assert.equal(gate.trigger(1000 + MIN_FLASH_GAP_MS, 200), true)

  const key = new THREE.DirectionalLight(0xffd4aa, 2.0)
  key.userData.baseIntensity = 2.0
  const rim = new THREE.PointLight(0xbfa1ff, 8.0, 4)
  rim.userData.baseIntensity = 8.0
  const lights = {key, rim}

  const fx = createFxChoreo(THREE)
  fx.triggerFlash(2000, 240)
  fx.draw([{kind: 'lightning', age: 120, at: new THREE.Vector3(-1.95, 0, 1.6), colour: new THREE.Color('#b79aff')}], {now: 2120, lights})
  assert.equal(fx.flashing, true)
  assert.ok(key.intensity > 2.0 && rim.intensity > 8.0)

  fx.draw([], {now: 2400, lights})
  assert.equal(fx.flashing, false)
  assert.equal(key.intensity, 2.0)
  assert.equal(rim.intensity, 8.0)
  fx.dispose()
})

test('ambientCrystalPieces is deterministic, reduces count in lean mode, freezes when breathe=0, and fades smoothly without rewinding', () => {
  const full = ambientCrystalPieces({t: 2.3, breathe: 1, lean: false})
  const lean = ambientCrystalPieces({t: 2.3, breathe: 1, lean: true})
  assert.equal(full.length, 8)
  assert.equal(lean.length, 4)
  assert.deepEqual(full, ambientCrystalPieces({t: 2.3, breathe: 1, lean: false}))
  assert.deepEqual(ambientCrystalPieces({t: 1.0, breathe: 0}), ambientCrystalPieces({t: 9.0, breathe: 0}))

  // B2 regression check: after 5 minutes awake, fading breathe 1 -> 0 over 1.5 s at 24 fps must not whip/rewind.
  let prev = ambientCrystalPieces({t: 300, breathe: 1, lean: false})
  let maxStep = 0
  for (let frame = 1; frame <= 36; frame++) {
    const dt = frame / 24
    const cur = ambientCrystalPieces({t: 300 + dt, breathe: Math.max(0, 1 - dt / 1.5), lean: false})
    for (let i = 0; i < cur.length; i++) {
      maxStep = Math.max(maxStep, Math.hypot(cur[i][0] - prev[i][0], cur[i][1] - prev[i][1], cur[i][2] - prev[i][2]))
    }
    prev = cur
  }
  assert.ok(maxStep < 0.02, `expected smooth crystal fade (<0.02/frame), got ${maxStep}`)

  // B4 regression check: sleep-to-wake (t=0) and mid-fade re-wake must ease smoothly without jumping.
  let level = 0
  let born = 10_000, awake = born + LIFE_MS
  prev = ambientCrystalPieces({t: 0, breathe: 0, lean: false})
  let maxWakeStep = 0
  for (let frame = 0; frame <= 24; frame++) {
    const now = born + frame * (1000 / 24)
    level = stepBreathe({level, now, born, awake, dtMs: frame === 0 ? 0 : 1000 / 24})
    const cur = ambientCrystalPieces({t: (now - born) / 1000, breathe: level, lean: false})
    for (let i = 0; i < cur.length; i++) {
      maxWakeStep = Math.max(maxWakeStep, Math.hypot(cur[i][0] - prev[i][0], cur[i][1] - prev[i][1], cur[i][2] - prev[i][2]))
    }
    prev = cur
  }
  assert.ok(maxWakeStep < 0.02, `expected smooth crystal wake (<0.02/frame), got ${maxWakeStep}`)

  // Mid-fade re-wake (at 0.35 breathe) must ramp up smoothly without jumping to 1.0 in one frame.
  const midNow = awake - 525
  const midLevel = stepBreathe({level: 1, now: midNow, born, awake, dtMs: 41.7})
  const reAwake = midNow + LIFE_MS
  const nextLevel = stepBreathe({level: midLevel, now: midNow + 41.7, born, awake: reAwake, dtMs: 41.7})
  assert.ok(nextLevel - midLevel < 0.1, `mid-fade wake jumped too fast: ${midLevel} -> ${nextLevel}`)
})
