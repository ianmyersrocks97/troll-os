// Focus 17 Lane 2: first-party glyph avatar. A head, two eye dots and a mouth that follows six manual vowel poses.
// Canvas 2D only. Zero idle redraw: nothing is requested or drawn unless it is speaking. No face input of any kind.

export const VOWELS = ['a', 'i', 'u', 'e', 'o', 'n']

// Manual vowel poses: mouth opening and width, 0..1. 'n' is lips closed (rest).
export const VOWEL_POSES = Object.freeze({
  a: { open: 0.9, width: 0.55 },
  i: { open: 0.2, width: 0.9 },
  u: { open: 0.35, width: 0.3 },
  e: { open: 0.5, width: 0.75 },
  o: { open: 0.7, width: 0.4 },
  n: { open: 0.0, width: 0.5 },
})

const isVowel = (v) => typeof v === 'string' && Object.hasOwn(VOWEL_POSES, v)
const isNum = (x) => typeof x === 'number' && Number.isFinite(x)

// Pure: the vowel at time t (seconds). 'n' outside the timeline, in a gap, or for bad input.
export function mouthAt(frames, t) {
  if (!Array.isArray(frames) || !isNum(t)) return 'n'
  for (const f of frames) {
    if (f && isNum(f.t0) && isNum(f.t1) && isVowel(f.vowel) && f.t0 <= t && t < f.t1) return f.vowel
  }
  return 'n'
}

// Pure drawing: head circle, two eye dots, mouth from VOWEL_POSES.
export function drawGlyph(ctx2d, vowel, { width = 128, height = 128 } = {}) {
  if (!ctx2d) return
  const w = isNum(width) && width > 0 ? width : 128
  const h = isNum(height) && height > 0 ? height : 128
  const pose = VOWEL_POSES[isVowel(vowel) ? vowel : 'n']
  const cx = w / 2
  const cy = h / 2
  const r = Math.min(w, h) * 0.42
  ctx2d.clearRect(0, 0, w, h)
  ctx2d.fillStyle = '#e8e4f0'
  ctx2d.strokeStyle = '#1a1a24'
  ctx2d.lineWidth = Math.max(1, r * 0.05)
  ctx2d.beginPath()
  ctx2d.arc(cx, cy, r, 0, Math.PI * 2)
  ctx2d.fill()
  ctx2d.stroke()
  ctx2d.fillStyle = '#1a1a24'
  for (const dx of [-0.38, 0.38]) {
    ctx2d.beginPath()
    ctx2d.arc(cx + r * dx, cy - r * 0.25, r * 0.07, 0, Math.PI * 2)
    ctx2d.fill()
  }
  const mw = r * (0.1 + 0.55 * pose.width)
  const mh = r * 0.45 * pose.open
  const my = cy + r * 0.4
  ctx2d.beginPath()
  if (pose.open <= 0) {
    ctx2d.moveTo(cx - mw, my)
    ctx2d.lineTo(cx + mw, my)
    ctx2d.stroke()
  } else {
    ctx2d.ellipse(cx, my, mw, mh, 0, 0, Math.PI * 2)
    ctx2d.fill()
  }
}

function checkFrames(frames) {
  if (!Array.isArray(frames)) throw new TypeError('frames must be an array')
  for (const f of frames) {
    if (!f || typeof f !== 'object' || !isNum(f.t0) || !isNum(f.t1) || !isVowel(f.vowel)) {
      throw new TypeError('each frame needs finite t0, t1 and a known vowel')
    }
  }
}

export function createGlyphAvatar({ canvas, raf, caf, now, render = drawGlyph } = {}) {
  const g = globalThis
  const rafFn = raf ?? g.requestAnimationFrame?.bind(g)
  const cafFn = caf ?? g.cancelAnimationFrame?.bind(g)
  const nowFn = now ?? g.performance?.now?.bind(g.performance)
  const ctx = canvas?.getContext?.('2d') ?? null
  const paint = typeof render === 'function' ? render : drawGlyph

  let destroyed = false
  let speaking = false
  let lastVowel = null
  let draws = 0
  let pending = null // {id, resolve, frames, end, start}
  let rafId = null

  const draw = (v) => {
    if (ctx) paint(ctx, v, { width: canvas.width, height: canvas.height })
    lastVowel = v
    draws += 1
  }
  const rest = () => { if (lastVowel !== 'n') draw('n') }

  function finish(outcome) {
    const p = pending
    if (rafId !== null && cafFn) cafFn(rafId)
    rafId = null
    pending = null
    speaking = false
    if (p) p.resolve(outcome)
    return p
  }

  function tick() {
    rafId = null
    const p = pending
    if (!p) return
    const elapsed = (nowFn() - p.start) / 1000
    if (elapsed >= p.end) {
      rest()
      finish('completed')
      return
    }
    const v = mouthAt(p.frames, elapsed)
    if (v !== lastVowel) draw(v)
    rafId = rafFn(tick)
  }

  function speak(frames) {
    if (destroyed) return Promise.reject(new Error('avatar is destroyed'))
    try {
      checkFrames(frames)
    } catch (e) {
      return Promise.reject(e)
    }
    if (typeof rafFn !== 'function' || typeof nowFn !== 'function') {
      return Promise.reject(new Error('no animation frame source'))
    }
    finish('interrupted')
    const copy = frames.map((f) => ({ t0: f.t0, t1: f.t1, vowel: f.vowel }))
    const end = copy.reduce((m, f) => Math.max(m, f.t1), 0)
    if (copy.length === 0) { rest(); return Promise.resolve('completed') }
    return new Promise((resolve) => {
      pending = { resolve, frames: copy, end, start: nowFn() }
      speaking = true
      rafId = rafFn(tick)
    })
  }

  function stop() {
    if (destroyed && !pending) return
    finish('interrupted')
    rest()
  }

  function pose(vowel) {
    if (destroyed) return
    if (!isVowel(vowel)) throw new TypeError('unknown vowel')
    if (speaking) return
    draw(vowel)
  }

  function destroy() {
    if (destroyed) return
    stop()
    destroyed = true
  }

  draw('n')

  return {
    speak,
    stop,
    pose,
    destroy,
    state: () => ({ speaking, last_vowel: lastVowel, draws, destroyed }),
  }
}
