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

test('ambientCrystalPieces is deterministic, reduces count in lean mode, and freezes when breathe=0', () => {
  const full = ambientCrystalPieces({t: 2.3, breathe: 1, lean: false})
  const lean = ambientCrystalPieces({t: 2.3, breathe: 1, lean: true})
  assert.equal(full.length, 8)
  assert.equal(lean.length, 4)
  assert.deepEqual(full, ambientCrystalPieces({t: 2.3, breathe: 1, lean: false}))
  assert.deepEqual(ambientCrystalPieces({t: 1.0, breathe: 0}), ambientCrystalPieces({t: 9.0, breathe: 0}))
})
