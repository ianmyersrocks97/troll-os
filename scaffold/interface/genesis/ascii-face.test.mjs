import test from 'node:test'
import assert from 'node:assert/strict'
import {
  EMOTICONS,
  ROOM_EMOTION_FACES,
  VOWEL_EMOTICONS,
  drawAsciiAvatar,
  emoticonForVowel,
  faceForRoomEmotion,
  faceForShape,
  inFaceMask,
} from './ascii-face.mjs'

test('expressive shapes receive printable ASCII emoticons; utility shapes receive null', () => {
  const expressive = ['breathe', 'perk', 'shrug', 'laugh-ripple', 'orbit', 'weave', 'sleep', 'awake', 'broken', 'pantheon-split', 'genie-joy', 'genie-juggling']
  for (const id of expressive) {
    const f = faceForShape(id, {t: 1.234})
    assert.ok(f, `expected face for ${id}`)
    assert.match(f.text, /^[\x21-\x7e]+$/, `printable ASCII only: ${f.text}`)
    assert.ok(f.mask && Number.isFinite(f.mask.rx) && f.mask.rx > 0)
  }
  const nonExpressive = ['node-graph', 'split-compare', 'timeline', 'ring', 'path', 'compass', 'mini-window', 'mini-playfield', 'timepiece', 'keypad', 'constellation', 'portrait', 'star-whorl', 'constructor']
  for (const id of nonExpressive) {
    assert.equal(faceForShape(id, {t: 1.234}), null, `expected no face for ${id}`)
  }
})

test('calm and reduced motion always rest with eyes open and never blink', () => {
  for (const t of [0, 1.2, 4.1, 4.15, 4.19, 11.5]) {
    const c = faceForShape('breathe', {t, calm: true})
    const r = faceForShape('breathe', {t, reduced: true})
    assert.equal(c.text, ':)')
    assert.equal(r.text, ':)')
    assert.equal(c.y, c.mask.cy)
    assert.equal(faceForRoomEmotion(0, {t, calm: true}), ':)')
    assert.equal(faceForRoomEmotion(0, {t, reduced: true}), ':)')
    assert.equal(faceForRoomEmotion(0, {t, breathe: 0}), ':)')
  }
})

test('animated breathe blinks, shows playful :p, reacts to low confidence, and stays deterministic in t', () => {
  assert.deepEqual(faceForShape('breathe', {t: 1.234}), faceForShape('breathe', {t: 1.234}))
  assert.equal(faceForShape('breathe', {t: 1.234}).text, ':)')
  assert.equal(faceForShape('breathe', {t: 4.12}).text, ';)')
  assert.equal(faceForShape('breathe', {t: 11.2}).text, ':p')
  assert.equal(faceForShape('breathe', {t: 1.2, fray: 0.6}).text, ':/')
  assert.equal(faceForShape('pantheon-split', {t: 0.2, phase: 0.3}).text, 'B^{')
  assert.equal(faceForShape('pantheon-split', {t: 0.5, phase: 0.9}).text, ':D')
})

test('fixed face mask depends only on shapeId and not on transient expression text', () => {
  const m1 = faceForShape('breathe', {t: 1.2}).mask
  const m2 = faceForShape('breathe', {t: 4.12}).mask
  const m3 = faceForShape('breathe', {t: 11.2}).mask
  assert.deepEqual(m1, m2)
  assert.deepEqual(m2, m3)
  assert.equal(inFaceMask(m1, m1.cx, m1.cy), true)
  assert.equal(inFaceMask(m1, 0.9, 0.9), false)
})

test('vowel lip-sync emoticons and drawAsciiAvatar cover all vowels cleanly', () => {
  assert.equal(Object.keys(VOWEL_EMOTICONS).length, 6)
  for (const [v, face] of Object.entries(VOWEL_EMOTICONS)) {
    assert.equal(emoticonForVowel(v), face)
    assert.match(face, /^[\x21-\x7e]+$/)
  }
  assert.equal(emoticonForVowel('constructor'), ':)')
  assert.equal(ROOM_EMOTION_FACES.length, 11)
  assert.equal(EMOTICONS.confident, 'B^{')

  const texts = []
  const mockCtx = {
    clearRect() {}, fillRect() {}, beginPath() {}, arc() {}, quadraticCurveTo() {}, closePath() {},
    fill() {}, stroke() {}, ellipse() {},
    fillText(str) { texts.push(str) },
  }
  drawAsciiAvatar(mockCtx, 'a', {width: 240, height: 240})
  assert.ok(texts.includes(':O'))
})
