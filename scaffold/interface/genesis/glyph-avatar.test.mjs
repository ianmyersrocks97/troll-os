import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { VOWELS, VOWEL_POSES, mouthAt, drawGlyph, createGlyphAvatar } from './glyph-avatar.mjs'

// "hello" at 14 characters per second (the contract example).
const HELLO = [
  { t0: 0.0, t1: 0.0714, vowel: 'n' },
  { t0: 0.0714, t1: 0.2857, vowel: 'e' },
  { t0: 0.2857, t1: 0.3571, vowel: 'o' },
]

// A recording 2D context: every clearRect starts a new draw, and each draw keeps its call list as a signature.
function fakeCanvas() {
  const draws = []
  let cur = null
  const rec = (name) => (...a) => {
    if (name === 'clearRect') { cur = []; draws.push(cur) }
    cur?.push([name, ...a])
  }
  const ctx = {}
  for (const n of ['clearRect', 'beginPath', 'arc', 'ellipse', 'moveTo', 'lineTo', 'fill', 'stroke']) ctx[n] = rec(n)
  return { canvas: { width: 100, height: 100, getContext: () => ctx }, draws: () => draws.map((d) => JSON.stringify(d)) }
}
function sig(vowel) {
  const f = fakeCanvas()
  drawGlyph(f.canvas.getContext('2d'), vowel, { width: 100, height: 100 })
  return f.draws()[0]
}

// A fake animation clock: raf queues callbacks, step() advances time and runs what was queued.
function clock(hz) {
  let t = 1000
  let nextId = 1
  const queue = new Map()
  const c = { rafCalls: 0, cafIds: [], lastId: null }
  c.raf = (cb) => { c.rafCalls += 1; c.lastId = nextId++; queue.set(c.lastId, cb); return c.lastId }
  c.caf = (id) => { c.cafIds.push(id); queue.delete(id) }
  c.now = () => t
  c.pending = () => queue.size
  c.step = () => {
    t += 1000 / hz
    const run = [...queue.values()]
    queue.clear()
    for (const cb of run) cb()
  }
  c.runOut = () => { for (let i = 0; i < 10000 && queue.size > 0; i++) c.step() }
  return c
}

test('mouthAt exact boundaries', () => {
  assert.equal(mouthAt(HELLO, 0), 'n')
  assert.equal(mouthAt(HELLO, 0.0713), 'n')
  assert.equal(mouthAt(HELLO, 0.0714), 'e')
  assert.equal(mouthAt(HELLO, 0.2856), 'e')
  assert.equal(mouthAt(HELLO, 0.2857), 'o')
  assert.equal(mouthAt(HELLO, 0.357), 'o')
  assert.equal(mouthAt(HELLO, 0.3571), 'n')
  assert.equal(mouthAt(HELLO, -0.0001), 'n')
  assert.equal(mouthAt(HELLO, 99), 'n')
  for (const bad of [null, undefined, 'x', {}, 7]) assert.equal(mouthAt(bad, 0.1), 'n')
  for (const t of [NaN, Infinity, '0.1', null, undefined]) assert.equal(mouthAt(HELLO, t), 'n')
  assert.equal(mouthAt([{ t0: 'a', t1: 1, vowel: 'a' }, null, { t0: 0, t1: 1, vowel: 'zz' }], 0.5), 'n')
  assert.deepEqual(VOWELS, ['a', 'i', 'u', 'e', 'o', 'n'])
  assert.ok(Object.isFrozen(VOWEL_POSES))
})

test('speak draws only on change and stops requesting frames', async () => {
  const expected = [sig('e'), sig('o'), sig('n')]
  for (const hz of [60, 240]) {
    const c = clock(hz)
    const f = fakeCanvas()
    const av = createGlyphAvatar({ canvas: f.canvas, raf: c.raf, caf: c.caf, now: c.now })
    assert.equal(f.draws().length, 1, 'rest pose drawn once on creation')
    assert.equal(c.rafCalls, 0, 'no frame requested before speak')
    const p = av.speak(HELLO)
    c.runOut()
    assert.equal(await p, 'completed')
    assert.deepEqual(f.draws().slice(1), expected, `draw order e, o, n at ${hz} Hz`)
    const rafAfter = c.rafCalls
    for (let i = 0; i < 20; i++) c.step()
    assert.equal(c.rafCalls, rafAfter, 'no raf after completion')
    assert.equal(c.pending(), 0)
    assert.deepEqual(av.state(), { speaking: false, last_vowel: 'n', draws: 4, destroyed: false })
  }
})

test('stop mid-speech resolves interrupted and rests', async () => {
  const c = clock(60)
  const f = fakeCanvas()
  const av = createGlyphAvatar({ canvas: f.canvas, raf: c.raf, caf: c.caf, now: c.now })
  const p = av.speak(HELLO)
  for (let i = 0; i < 6; i++) c.step() // ~100 ms in: the mouth is on 'e'
  assert.equal(av.state().last_vowel, 'e')
  const pendingId = c.lastId
  av.stop()
  assert.equal(await p, 'interrupted')
  assert.ok(c.cafIds.includes(pendingId), 'caf got the pending frame id')
  assert.equal(f.draws().at(-1), sig('n'), 'last draw is the rest pose')
  const rafAfter = c.rafCalls
  const drawsAfter = f.draws().length
  for (let i = 0; i < 20; i++) c.step()
  av.stop() // idempotent
  assert.equal(c.rafCalls, rafAfter, 'no raf after stop')
  assert.equal(f.draws().length, drawsAfter, 'no extra draw after a second stop')
  assert.equal(av.state().speaking, false)
})

test('second speak interrupts the first', async () => {
  const c = clock(60)
  const av = createGlyphAvatar({ canvas: fakeCanvas().canvas, raf: c.raf, caf: c.caf, now: c.now })
  const p1 = av.speak(HELLO)
  c.step()
  const p2 = av.speak(HELLO)
  assert.equal(await p1, 'interrupted')
  assert.equal(av.state().speaking, true)
  c.runOut()
  assert.equal(await p2, 'completed')
})

test('works without a 2D context or canvas', async () => {
  for (const canvas of [undefined, {}, { getContext: () => null }]) {
    const c = clock(60)
    const av = createGlyphAvatar({ canvas, raf: c.raf, caf: c.caf, now: c.now })
    assert.equal(av.state().draws, 1)
    const p = av.speak(HELLO)
    c.runOut()
    assert.equal(await p, 'completed')
    av.pose('a')
    assert.equal(av.state().last_vowel, 'a')
    av.stop()
    assert.deepEqual(av.state(), { speaking: false, last_vowel: 'n', draws: 6, destroyed: false })
  }
  assert.doesNotThrow(() => drawGlyph(null, 'a', { width: 10, height: 10 }))
})

test('destroy is terminal', async () => {
  const c = clock(60)
  const f = fakeCanvas()
  const av = createGlyphAvatar({ canvas: f.canvas, raf: c.raf, caf: c.caf, now: c.now })
  const p = av.speak(HELLO)
  c.step()
  av.destroy()
  assert.equal(await p, 'interrupted')
  const drawn = f.draws().length
  const rafCalls = c.rafCalls
  await assert.rejects(av.speak(HELLO))
  av.pose('a')
  av.stop()
  av.destroy()
  for (let i = 0; i < 10; i++) c.step()
  assert.equal(f.draws().length, drawn, 'nothing drawn after destroy')
  assert.equal(c.rafCalls, rafCalls)
  assert.equal(av.state().destroyed, true)
  assert.equal(av.state().speaking, false)
})

test('invalid frames throw TypeError and leave state unchanged', async () => {
  const c = clock(60)
  const f = fakeCanvas()
  const av = createGlyphAvatar({ canvas: f.canvas, raf: c.raf, caf: c.caf, now: c.now })
  const before = av.state()
  const bad = [
    'x', null, {}, [null], [{}], [{ t0: 0, t1: NaN, vowel: 'a' }], [{ t0: '0', t1: 1, vowel: 'a' }],
    [{ t0: 0, t1: 1, vowel: 'z' }], [{ t0: 0, t1: 1 }], [{ t0: 0, t1: Infinity, vowel: 'a' }],
  ]
  for (const frames of bad) await assert.rejects(av.speak(frames), TypeError)
  assert.deepEqual(av.state(), before)
  assert.equal(c.rafCalls, 0)
  assert.throws(() => av.pose('z'), TypeError)
  assert.deepEqual(av.state(), before)
  // an invalid call does not interrupt speech that is already running
  const p = av.speak(HELLO)
  await assert.rejects(av.speak([{ t0: 0, t1: 1, vowel: 'q' }]), TypeError)
  assert.equal(av.state().speaking, true)
  c.runOut()
  assert.equal(await p, 'completed')
})

test('static policy', () => {
  const src = readFileSync(resolve(import.meta.dirname, 'glyph-avatar.mjs'), 'utf8')
  assert.ok(!/\bimport\b/.test(src), 'no import')
  assert.ok(!/\bsetTimeout\b|\bsetInterval\b/.test(src), 'no timers')
  assert.ok(!/innerHTML|outerHTML|insertAdjacentHTML/.test(src), 'no HTML sinks')
  assert.ok(!/\bfetch\b|\bXMLHttpRequest\b|\bWebSocket\b/.test(src), 'no network')
  assert.ok(!/\bWorker\b/.test(src), 'no Worker')
  assert.ok(!/webgl/i.test(src), 'no WebGL')
  assert.ok(!/getUserMedia/.test(src), 'no getUserMedia')
  assert.ok(!/https?:\/\//i.test(src), 'no http(s) URLs')
  assert.ok(!/\beval\s*\(|\bnew\s+Function\b/.test(src), 'no eval')
  const forbiddenUiRe = /\bstreak\b|\bcountdown\b|\bbadge\b|\blootbox\b|\bfomo\b|\bxp\b|\bleaderboard\b|\btrophy\b|\bachievement\b|daily bonus|limited time|act now|don't miss|last chance|hurry/i
  assert.ok(!forbiddenUiRe.test(src), 'zero forbidden non-calm copy words')
})

test('empty playback interrupts speech and clears a manual pose', async () => {
  const c = clock(60)
  const f = fakeCanvas()
  const avatar = createGlyphAvatar({ canvas: f.canvas, raf: c.raf, caf: c.caf, now: c.now })
  for (const speaking of [false, true]) {
    const pending = speaking ? avatar.speak(HELLO) : avatar.pose('a')
    if (speaking) for (let i = 0; i < 6; i++) c.step()
    assert.notEqual(avatar.state().last_vowel, 'n')
    assert.equal(await avatar.speak([]), 'completed')
    if (speaking) assert.equal(await pending, 'interrupted')
    assert.equal(avatar.state().last_vowel, 'n')
    assert.equal(c.pending(), 0)
  }
})
