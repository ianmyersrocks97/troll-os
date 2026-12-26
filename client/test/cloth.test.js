import test from 'node:test'
import assert from 'node:assert/strict'
import {createClothSim, clothCell, CLOTH_CELL_PX} from '../src/world/sandbox/cloth.js'
import {REALM_PRESS_FRAGMENT, CLOTH_ALPHA, CLOTH_ALPHA_MIN, ASCII_MATERIAL_ROWS} from '../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

const hung = () => {
  const s = createClothSim({cols: 11, rows: 15, width: 1.4, height: 3})
  for (let x = 0; x < 11; x++) s.pins.set([x / 10 * 1.1, 4, Math.sin(x * 1.5) * .04], x * 3)
  s.settle(); for (let i = 0; i < 240; i++) s.step([0, 0, 0], [])
  return s
}
const hem = (s, a) => { let v = 0; for (let x = 0; x < s.cols; x++) v += s.p[((s.rows - 1) * s.cols + x) * 3 + a]; return v / s.cols }

test('cloth hangs without stretching, a blow swings it out and it comes back', () => {
  const s = hung(), y = hem(s, 1), z = hem(s, 2)
  assert.ok(Math.abs(4 - y - 3) < .3, 'hem at ' + y)
  for (let i = 0; i < 12; i++) { s.impulse(.55, 2, -.6, 3, 9); s.step([0, 0, 0], []) }
  let far = 0
  for (let i = 0; i < 60; i++) { s.step([0, 0, 0], []); far = Math.max(far, Math.abs(hem(s, 2) - z)) }
  assert.ok(far > .4, 'swung ' + far)
  for (let i = 0; i < 1500; i++) s.step([0, 0, 0], [])
  assert.ok(Math.abs(hem(s, 2) - z) < .12)
  assert.ok(s.p.every(Number.isFinite))
})
test('no blow, however hard, throws a cape flat', () => {
  const s = createClothSim({cols: 9, rows: 11, width: .8, height: .95}), top = 3
  for (let x = 0; x < 9; x++) s.pins.set([x / 8 * .5, top, 0], x * 3)
  s.settle(); for (let i = 0; i < 120; i++) s.step([0, 0, 0], [])
  for (let i = 0; i < 6; i++) { s.impulse(.25, 2.4, -.8, 4, 60); s.step([0, 0, 0], []) }
  let high = 0, out = 0
  for (let i = 0; i < 90; i++) { s.step([0, 0, 0], []); high = Math.max(high, hem(s, 1)); out = Math.max(out, Math.abs(hem(s, 2))) }
  assert.ok(out > .35 && high < top - .15, `out ${out} high ${high}`)
})
test('nobody stands inside the cloth and a respawn does not tear it across the city', () => {
  const s = hung(), body = {x: .55, y: 2.2, z: .1, r: .5}
  for (let i = 0; i < 90; i++) s.step([0, 0, 0], [body])
  for (let i = s.cols * 3; i < s.p.length; i += 3) assert.ok(Math.hypot(s.p[i] - body.x, s.p[i + 1] - body.y, s.p[i + 2] - body.z) > body.r * .97)
  for (let x = 0; x < s.cols; x++) s.pins[x * 3] += 80
  s.step([0, 0, 0], [])
  assert.ok(hem(s, 0) > 79)
})
test('printed characters stay inside their size band at every distance and at least 3.5 times denser than the near world', () => {
  for (let d = 1; d < 48; d *= 1.07) {
    const {cell, blend} = clothCell(d, 700), px = cell * 700 / d
    assert.ok(px <= CLOTH_CELL_PX + 1e-6 && px > CLOTH_CELL_PX / Math.SQRT2 - 1e-6, d + 'm ' + px)
    assert.ok(blend >= 0 && blend <= 1)
    assert.ok(8 * 11 / (px * px * .6) > 3.4)
  }
})
test('the mark of printed cloth lies above every other material and is passed through', () => {
  assert.ok(ASCII_MATERIAL_ROWS.every(r => r.alpha < CLOTH_ALPHA_MIN) && CLOTH_ALPHA > CLOTH_ALPHA_MIN)
  assert.match(REALM_PRESS_FRAGMENT, /ownMark>1\.60/)
})
