import test from 'node:test'
import assert from 'node:assert/strict'
import {bodyParts, createStir, printBody, PRINT} from '../src/world/sandbox/printed-body.js'
import {tagAsciiMaterial, CLOTH_ALPHA} from '../../scaffold/interface/genesis/arena/realm-ascii-shader.mjs'

const TAN = [.72, .53, .4], GREY = [.6, .6, .6], PURPLE = [.33, .22, .45], GOLD = [.85, .7, .3]
const body = [ // x, y, z, colour, follows the head
  ...[-.04, -.02, 0, .02, .04].flatMap(x => [[x, 1.55, .12, TAN, 1], [x, 1.57, .12, TAN, 1]]),   // cheeks and nose
  ...[-.03, 0, .03].flatMap(x => [[x, 1.44, .12, GREY, 1], [x, 1.4, .12, GREY, .6]]),            // beard
  [.09, 1.62, -.1, GREY, 1], [0, 1.72, 0, PURPLE, 1], [0, 1.74, .05, GOLD, 1],                    // hair, hat, crown
  ...Array.from({length: 20}, (_, i) => [i * .02, .8, .1, PURPLE, 0]), [.6, 1.1, 0, TAN, 0]]      // robe, hand
const parts = bodyParts({position: body.flatMap(v => v.slice(0, 3)), colourAt: i => body[i][3], headAt: i => body[i][4], mouth: [0, 1.5, .12]})
const at = i => [parts[i * 2], parts[i * 2 + 1]].map(v => Math.round(v))

test('the painted colours tell hair and beard, skin, and robe apart', () => {
  for (let i = 0; i < 10; i++) assert.deepEqual(at(i), [0, 1], 'cheek ' + i)
  for (let i = 10; i < 17; i++) assert.deepEqual(at(i), [1, 0], 'beard or hair ' + i)
  assert.deepEqual(at(17), [0, 0], 'a hat of the robe\'s cloth is not hair')
  assert.deepEqual(at(18), [0, 0], 'a crown is not hair')
  assert.deepEqual(at(19), [0, 0]); assert.deepEqual(at(body.length - 1), [0, 1], 'hand')
})
test('hair is shaken by a jerk, settles again, and a respawn does not shake it', () => {
  const s = createStir(); let x = 0
  s(0, 0, 0, 1 / 60); for (let i = 0; i < 60; i++) assert.ok(s(0, 0, 0, 1 / 60) < .01)
  let top = 0; for (let i = 0; i < 12; i++) top = Math.max(top, s(x += .05, 0, 0, 1 / 60))
  assert.ok(top > .2 && top <= 1, 'top ' + top)
  let v; for (let i = 0; i < 300; i++) v = s(x, 0, 0, 1 / 60); assert.ok(v < .02)
  assert.ok(s(80, 0, 0, 1 / 60) < .02)
})
test('the print keeps its own mark even on a material that was tagged before', () => {
  const m = printBody(tagAsciiMaterial({isMeshStandardMaterial: true, userData: {}, onBeforeCompile() {}, customProgramCacheKey: () => 'std'}, 'character'), {skin: 1})
  const s = {uniforms: {}, vertexShader: '#include <common>\n#include <begin_vertex>', fragmentShader: '#include <common>\n#include <opaque_fragment>\n#include <tonemapping_fragment>'}
  m.onBeforeCompile(s)
  const marks = [...s.fragmentShader.matchAll(/gl_FragColor\.a=([\d.]+)/g)].map(x => +x[1])
  assert.equal(marks.at(-1), CLOTH_ALPHA)
  assert.ok(s.vertexShader.includes('vPrintCell=') && s.fragmentShader.includes('strew(c,') && s.uniforms.tPrint === PRINT.tPrint)
  const key = m.customProgramCacheKey(); printBody(m); assert.equal(m.customProgramCacheKey(), key, 'printed once')
})
