// Canonical ASCII emoticon expression engine for the flowy interconnected Genie.
// Pure logic (no DOM/Three required for state & expression lookup) plus 2D Canvas
// and 3D CanvasTexture helpers. Printable ASCII only (matches hash-pinned JetBrains Mono Bold).

export const VOWEL_EMOTICONS = Object.freeze({
  a: ':O',
  i: ':D',
  u: ':o',
  e: ':E',
  o: ':0',
  n: ':)',
})

export const EMOTICONS = Object.freeze({
  happy: ':)',
  warm: ':-)',
  blink: ';)',
  joy: ':D',
  playful: ':p',
  confident: 'B^{',
  cool: 'B-)',
  sad: ':(',
  unsure: ':/',
  curious: 'o_O',
  surprised: ':O',
  anger: '>:(',
  love: ':3',
  sleep: '-_-',
  glitch: ':|',
})

// Fixed face-mask boxes per expressive shape (normalized -1..1 space).
// Mask bounds depend ONLY on shapeId, never on transient expression strings, so
// 2.5D pose caches (orb-hold.mjs) remain valid across blinks and mouth swaps.
const GENIE_MASK = Object.freeze({cx: 0, cy: -0.34, rx: 0.28, ry: 0.15})

const SHAPE_PROFILES = Object.freeze(Object.assign(Object.create(null), {
  breathe:          {base: ':)',  blink: ';)', alt: ':p', mask: GENIE_MASK, blinkEvery: 4.2, altEvery: 12.0},
  perk:             {base: ':O',  blink: ':)', alt: null, mask: {cx: 0, cy: -0.22, rx: 0.25, ry: 0.14}, blinkEvery: 3.6},
  awake:            {base: ':D',  blink: ';)', alt: null, mask: {cx: 0, cy: -0.22, rx: 0.25, ry: 0.14}, blinkEvery: 3.8},
  shrug:            {base: ':/',  blink: '-_-', alt: null, mask: {cx: 0, cy: -0.18, rx: 0.25, ry: 0.14}, blinkEvery: 4.8},
  broken:           {base: ':(',  blink: ':(', alt: null, mask: {cx: 0, cy: -0.18, rx: 0.26, ry: 0.14}, blinkEvery: 0},
  'laugh-ripple':   {base: ':D',  blink: ';)', alt: ':O', mask: {cx: 0, cy: -0.22, rx: 0.26, ry: 0.14}, blinkEvery: 3.2},
  orbit:            {base: 'o_O', blink: '-_-', alt: ':/', mask: {cx: 0, cy: -0.04, rx: 0.24, ry: 0.13}, blinkEvery: 4.5},
  weave:            {base: 'B^{', blink: 'B-)', alt: null, mask: {cx: 0, cy: -0.02, rx: 0.26, ry: 0.14}, blinkEvery: 5.0},
  sleep:            {base: '-_-', blink: '-_-', alt: null, mask: {cx: 0, cy: 0.18, rx: 0.26, ry: 0.13}, blinkEvery: 0},
  'pantheon-split': {base: 'B^{', blink: ':O', alt: null, mask: {cx: 0, cy: -0.26, rx: 0.26, ry: 0.14}, blinkEvery: 0},
  // Named Genie emotion / idle forms (mapped cleanly to classic ASCII emoticons)
  'genie-joy':        {base: ':D',  blink: ';)', mask: GENIE_MASK, blinkEvery: 3.8},
  'genie-excitement': {base: ':D',  blink: 'B)', mask: GENIE_MASK, blinkEvery: 3.2},
  'genie-anger':      {base: '>:(', blink: '>:(', mask: GENIE_MASK, blinkEvery: 0},
  'genie-sadness':    {base: ':(',  blink: ':(', mask: GENIE_MASK, blinkEvery: 0},
  'genie-fear':       {base: ':O',  blink: 'o_O', mask: GENIE_MASK, blinkEvery: 3.0},
  'genie-love':       {base: ':3',  blink: ';)', mask: GENIE_MASK, blinkEvery: 4.0},
  'genie-confusion':  {base: 'o_O', blink: ':/', mask: GENIE_MASK, blinkEvery: 4.2},
  'genie-calm':       {base: ':)',  blink: '-_-', mask: GENIE_MASK, blinkEvery: 5.2},
  'genie-shyness':    {base: ':/',  blink: '-_-', mask: GENIE_MASK, blinkEvery: 4.4},
  'genie-pride':      {base: 'B^{', blink: 'B-)', mask: GENIE_MASK, blinkEvery: 4.8},
  'genie-yawn':       {base: ':O',  blink: '-_-', mask: GENIE_MASK, blinkEvery: 0},
  'genie-tapping':    {base: ':/',  blink: ':/', mask: GENIE_MASK, blinkEvery: 4.0},
  'genie-juggling':   {base: ':p',  blink: ';p', mask: GENIE_MASK, blinkEvery: 3.4},
  'genie-yo-yo':      {base: ':p',  blink: ';)', mask: GENIE_MASK, blinkEvery: 4.0},
  'genie-whistle':    {base: ':3',  blink: ';)', mask: GENIE_MASK, blinkEvery: 4.2},
  'genie-bubblegum':  {base: ':o',  blink: ':O', mask: GENIE_MASK, blinkEvery: 3.6},
  'genie-headstand':  {base: ':p',  blink: ';p', mask: GENIE_MASK, blinkEvery: 3.8},
  'genie-snooze':     {base: '-_-', blink: '-_-', mask: GENIE_MASK, blinkEvery: 0},
  'genie-wiping':     {base: ':)',  blink: ';)', mask: GENIE_MASK, blinkEvery: 4.0},
  'genie-chasing':    {base: ':O',  blink: 'o_O', mask: GENIE_MASK, blinkEvery: 3.2},
}))

// Home Room / 3D emotion index mapping (matches spatial/beat.mjs EMOTION_POSES order:
// 0 Neutral, 1 Joy, 2 Focus, 3 Curiosity, 4 Calm, 5 Alert, 6 Empathy, 7 Pride, 8 Resolve, 9 Thinking, 10 Grateful)
export const ROOM_EMOTION_FACES = Object.freeze([
  ':)',   // 0 Neutral / Calm
  ':D',   // 1 Joy
  'B^{',  // 2 Focus
  'o_O',  // 3 Curiosity
  ':)',   // 4 Calm
  ':O',   // 5 Alert
  ':(',   // 6 Empathy / Concern
  'B-)',  // 7 Pride
  'B^{',  // 8 Resolve
  ':/',   // 9 Thinking
  ':p',   // 10 Playful / Grateful
])

const SPEAK_CYCLE = Object.freeze([':O', ':D', ':o', ':)', ':E', ':0'])

/**
 * Return the active ASCII face spec for an engine shape, or null for non-expressive
 * shapes (charts, keypads, rings, menus, portraits, etc.). Pure & deterministic in t.
 */
export function faceForShape(shapeId, {
  t = 0,
  calm = false,
  reduced = false,
  speaking = 0,
  fray = 0,
  phase = 1,
} = {}) {
  if (typeof shapeId !== 'string') return null
  let profile = Object.hasOwn(SHAPE_PROFILES, shapeId) ? SHAPE_PROFILES[shapeId] : null
  if (!profile && shapeId.startsWith('genie-')) {
    profile = {base: 'B^{', blink: ';)', alt: null, mask: GENIE_MASK, blinkEvery: 4.5}
  }
  if (!profile) return null

  const still = !!(calm || reduced)
  let text = profile.base
  let state = 'rest'

  if (shapeId === 'pantheon-split') {
    text = phase < 0.72 ? 'B^{' : ':D'
    state = phase < 0.72 ? 'charge' : 'split'
  } else if (fray > 0.25) {
    text = ':/'
    state = 'unsure'
  } else if (!still && speaking > 0.08 && shapeId === 'laugh-ripple') {
    const idx = Math.floor(Math.max(0, t) * (5 + speaking * 6)) % SPEAK_CYCLE.length
    text = SPEAK_CYCLE[idx]
    state = 'speak'
  } else if (!still && phase < 0.2) {
    text = EMOTICONS.glitch
    state = 'swap'
  } else if (!still) {
    const time = Math.max(0, t)
    if (profile.alt && profile.altEvery > 0) {
      const aMod = time % profile.altEvery
      if (aMod > profile.altEvery - 1.1 && aMod < profile.altEvery - 0.15) {
        text = profile.alt
        state = 'alt'
      }
    }
    if (state === 'rest' && profile.blinkEvery > 0 && profile.blink) {
      const bMod = time % profile.blinkEvery
      if (bMod > profile.blinkEvery - 0.16) {
        text = profile.blink
        state = 'blink'
      }
    }
  }

  // Slight organic hover matching the Genie's breathing phase (0 in calm/reduced).
  const bobY = still ? 0 : -0.025 * Math.sin(t * 1.6)
  return {
    text,
    state,
    still,
    x: profile.mask.cx,
    y: profile.mask.cy + bobY,
    mask: profile.mask,
  }
}

/**
 * Return the ASCII emoticon for a 3D Home Room emotion index (0..10), with deterministic
 * blinking that settles to eyes-open when calm/reduced or breathe <= 0.05.
 */
export function faceForRoomEmotion(emotionIndex = 0, {
  t = 0,
  calm = false,
  reduced = false,
  breathe = 1,
  splitting = false,
  contact = false,
} = {}) {
  if (splitting) return 'B^{'
  if (contact) return ':D'
  const idx = Number.isInteger(emotionIndex) ? Math.max(0, Math.min(ROOM_EMOTION_FACES.length - 1, emotionIndex)) : 0
  const base = ROOM_EMOTION_FACES[idx] ?? ':)'
  if (calm || reduced || breathe <= 0.05) return base
  const cycle = Math.max(0, t) % 4.4
  if (cycle > 4.24 && (base === ':)' || base === ':D' || base === ':p')) return ';)'
  return base
}

/** True when (x, y) in normalized -1..1 space falls inside the fixed face-clearing oval. */
export function inFaceMask(mask, x, y) {
  if (!mask) return false
  const dx = (x - mask.cx) / mask.rx
  const dy = (y - mask.cy) / mask.ry
  return dx * dx + dy * dy < 1
}

/** Map a speech vowel ('a'|'i'|'u'|'e'|'o'|'n') to an ASCII emoticon string. */
export function emoticonForVowel(vowel) {
  return Object.hasOwn(VOWEL_EMOTICONS, vowel) ? VOWEL_EMOTICONS[vowel] : VOWEL_EMOTICONS.n
}

/**
 * Drop-in Canvas2D renderer for glyph-avatar.mjs (injected from focus17-panels.mjs).
 * Draws the flowy violet ASCII Genie silhouette with glowing ASCII vowel emoticons.
 */
export function drawAsciiAvatar(ctx2d, vowel, {width = 128, height = 128} = {}) {
  if (!ctx2d) return
  const w = Number.isFinite(width) && width > 0 ? width : 128
  const h = Number.isFinite(height) && height > 0 ? height : 128
  const cx = w / 2
  const cy = h / 2
  const r = Math.min(w, h) * 0.42
  const face = emoticonForVowel(vowel)

  ctx2d.clearRect(0, 0, w, h)
  if (typeof ctx2d.fillRect === 'function') {
    ctx2d.fillStyle = '#090711'
    ctx2d.fillRect(0, 0, w, h)
  }

  // Flowy Genie hood + wispy tail silhouette.
  ctx2d.fillStyle = '#532578'
  ctx2d.strokeStyle = '#cd92ff'
  ctx2d.lineWidth = Math.max(1.5, r * 0.06)
  ctx2d.beginPath()
  ctx2d.arc(cx, cy - r * 0.14, r * 0.72, Math.PI * 0.9, Math.PI * 0.1, false)
  if (typeof ctx2d.quadraticCurveTo === 'function') {
    ctx2d.quadraticCurveTo(cx + r * 0.65, cy + r * 0.55, cx + r * 0.12, cy + r * 0.95)
    ctx2d.quadraticCurveTo(cx - r * 0.15, cy + r * 0.75, cx - r * 0.28, cy + r * 0.58)
    ctx2d.quadraticCurveTo(cx - r * 0.68, cy + r * 0.35, cx - r * 0.68, cy + r * 0.08)
  }
  ctx2d.closePath()
  ctx2d.fill()
  ctx2d.stroke()

  // Dark cleared face band inside the Genie hood.
  ctx2d.fillStyle = '#140a24'
  ctx2d.beginPath()
  ctx2d.ellipse(cx, cy - r * 0.16, r * 0.52, r * 0.28, 0, 0, Math.PI * 2)
  ctx2d.fill()

  // Crisp glowing ASCII emoticon (and orbiting decorative symbols).
  if (typeof ctx2d.fillText === 'function') {
    ctx2d.textAlign = 'center'
    ctx2d.textBaseline = 'middle'
    ctx2d.fillStyle = '#fdf6ff'
    ctx2d.font = `700 ${Math.max(14, Math.round(r * 0.48))}px JetBrains, monospace`
    ctx2d.fillText(face, cx, cy - r * 0.14)
    ctx2d.fillStyle = '#b578e4'
    ctx2d.font = `700 ${Math.max(9, Math.round(r * 0.22))}px JetBrains, monospace`
    ctx2d.fillText('@', cx - r * 0.82, cy - r * 0.58)
    ctx2d.fillText('#', cx + r * 0.84, cy - r * 0.52)
    ctx2d.fillText('*', cx + r * 0.76, cy + r * 0.36)
  }
}

/**
 * Create a lazily-updated 3D CanvasTexture for rendering crisp ASCII emoticons
 * on the 3D Genie cloud head. Uploads only when the text actually changes, waits
 * for document.fonts.ready when available, and uses thick strokes readable after
 * spatial/ink.mjs cell engraving (M10).
 */
export function createFaceTexture(THREE, {width = 256, height = 128} = {}) {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')
  const texture = new THREE.CanvasTexture(canvas)
  texture.minFilter = THREE.LinearFilter
  texture.magFilter = THREE.LinearFilter
  texture.generateMipmaps = false

  let current = '', ink = null
  let fontReady = false
  let disposed = false

  function paint(text) {
    if (disposed || !ctx) return
    ctx.clearRect(0, 0, width, height)
    // Solid dark face plate behind the emoticon so opaque alpha cut-outs stay sharp.
    ctx.fillStyle = ink?.faceBg ?? '#120822'
    ctx.beginPath()
    ctx.ellipse(width / 2, height / 2, width * 0.46, height * 0.42, 0, 0, Math.PI * 2)
    ctx.fill()
    ctx.strokeStyle = ink?.faceGlow ?? '#b578e4'
    ctx.lineWidth = 6
    ctx.stroke()

    // Thick bold ASCII strokes (>= 2 cells wide after ink.mjs engraving).
    ctx.font = `900 ${Math.round(height * 0.62)}px JetBrains, monospace`
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.lineJoin = 'round'
    ctx.strokeStyle = ink?.faceFg ?? '#fdf6ff'
    ctx.lineWidth = 4
    ctx.strokeText(text, width / 2, height * 0.53)
    ctx.fillStyle = ink?.faceFg ?? '#ffffff'
    ctx.fillText(text, width / 2, height * 0.53)
    texture.needsUpdate = true
  }

  if (typeof document !== 'undefined' && document.fonts?.ready) {
    document.fonts.ready.then(() => {
      fontReady = true
      if (!disposed && current) paint(current)
    }).catch(() => {})
  }

  return {
    texture,
    get text() { return current },
    get fontReady() { return fontReady },
    update(text, style = null) {
      const next = typeof text === 'string' && text.length ? text : ':)'
      if (next === current && ink === style) return false
      ink = style
      current = next
      paint(next)
      return true
    },
    dispose() {
      if (disposed) return
      disposed = true
      texture.dispose()
      canvas.width = canvas.height = 1
    },
  }
}
