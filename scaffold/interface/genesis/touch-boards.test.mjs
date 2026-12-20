// Charter: 3B offline / M4 stop / R7 + Q-H + Q-J.
// Tests all six owner coach-app w/r118-recovered touch-physics boards offline with zero LLMs.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {BOARD_MATERIALS, createSkin} from './touch-skin.mjs'

test('All six owner physics boards boot, produce distinct finite fields, and settle on reset offline', async t => {
  // Jelly stamps inputs with performance.now(). Its events and the simulated
  // frames must use the same clock, even if importing the boards took seconds.
  let nowMs = 100
  t.mock.method(performance, 'now', () => nowMs)
  const realFetch = globalThis.fetch
  globalThis.fetch = () => { throw Error('network must not be touched by touch physics') }
  try {
    assert.deepEqual(BOARD_MATERIALS, ['jelly', 'water', 'paper', 'cloth', 'fire', 'crystal'])
    const signatures = []
    for (const mat of BOARD_MATERIALS) {
      const skin = createSkin({provider: mat, vibrate: () => true})
      await skin.ready()
      assert.equal(skin.provider, mat)
      assert.ok(skin.constants && typeof skin.constants === 'object', mat + ' constants loaded')

      skin.step(nowMs)
      skin.input([{type: 'down', x: -0.2, y: 0.35}])
      nowMs += 32
      skin.step(nowMs)
      skin.input([{type: 'move', x: 0.35, y: -0.25}])
      nowMs += 32
      skin.step(nowMs)

      assert.equal(skin.down, true)
      assert.ok(skin.live(), mat + ' must be live under drag')
      const f = skin.field(0.15, 0.05)
      assert.ok([f.dx, f.dy, f.dz, f.gx, f.gy].every(Number.isFinite), mat + ' finite field')
      assert.ok(Math.abs(f.dx) + Math.abs(f.dy) + Math.abs(f.dz) > 0, mat + ' non-zero field response')

      const sample = {x: 0.15, y: 0.05, density: 0}
      assert.equal(skin.displace(0.15, 0.05, sample), true)
      assert.ok(Number.isFinite(sample.x) && Number.isFinite(sample.y) && Number.isFinite(sample.density))
      assert.ok(skin.trail().length >= 1, mat + ' emits trail')
      signatures.push(JSON.stringify([f.dx.toFixed(4), f.dy.toFixed(4), f.dz.toFixed(4)]))

      skin.input([{type: 'up', vx: 1.2, vy: -0.4}])
      assert.equal(skin.down, false)

      await skin.reset()
      assert.equal(skin.live(), false, mat + ' settles cleanly on reset')
      assert.equal(skin.trailCount(), 0)
      skin.dispose()
    }
    assert.equal(new Set(signatures).size, 6, 'all 6 physics boards must have distinct physics signatures')
  } finally {
    globalThis.fetch = realFetch
  }
})

test('Single skin instance switches seamlessly across all six owner materials', async () => {
  const skin = createSkin({provider: 'jelly', now: () => 500})
  await skin.ready()
  for (const mat of BOARD_MATERIALS) {
    await skin.setProvider(mat)
    assert.equal(skin.provider, mat)
    assert.equal(skin.stats.provider, mat)
    skin.input([{type: 'down', x: 0, y: 0}, {type: 'up'}])
  }
  skin.dispose()
})
