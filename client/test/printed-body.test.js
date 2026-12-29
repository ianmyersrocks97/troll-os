import test from 'node:test'
import assert from 'node:assert/strict'
import {bodyParts, createStir, printBody, printPack} from '../src/world/sandbox/printed-body.js'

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
test('body profiles reach the shared press without rewriting a material shader or bypassing faces', () => {
  const onBeforeCompile = () => {}
  const customProgramCacheKey = () => 'authored shading'
  const make = name => ({name, isMesh: true, userData: {}, material: {
    isMeshStandardMaterial: true, userData: {}, onBeforeCompile, customProgramCacheKey,
  }})
  const face = make('guide-face-uv'), cloak = make('cloak'), hand = make('hand_left')
  const pack = {traverse: fn => [face, cloak, hand].forEach(fn)}
  printPack({Vector3: class {}}, pack)
  assert.equal(face.userData.preserveTexture, true)
  assert.equal(hand.userData.preserveTexture, true)
  assert.equal(cloak.userData.preserveTexture, undefined)
  assert.equal(cloak.material.userData.surface, 'Burlap / Sackcloth')
  const skin = make('skin').material
  printBody(skin, {skin: 1})
  assert.equal(skin.userData.surface, 'Short Sleek Animal Coat')
  for (const material of [face.material, hand.material, cloak.material, skin]) {
    assert.equal(material.onBeforeCompile, onBeforeCompile)
    assert.equal(material.customProgramCacheKey, customProgramCacheKey)
    assert.equal(material.defines, undefined)
  }
})
