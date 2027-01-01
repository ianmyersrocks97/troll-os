// Two waves for every change of style. The first runs out from the middle in the hand of the OLD style (ink that splatters, yarn, folded
// paper); the second follows close behind in the hand of the NEW one, and inside it the new style is there. Going back plays the same two the
// other way round. Pure state first, then the 2D painter, then the page overlay; arena/post.mjs draws the same motifs in WebGL.
// Lengths are in heights of the picture, so the circle is round on any screen. No three.js here: the Lite build carries this file.
export const RIPPLE_DURATION = 1.55
export const RIPPLE_GLYPHS = '01@#*=+~:/\\oO8%$<>^'
const TAU = Math.PI * 2, GOLDEN = .6180339887, GAP = .21
/** Changes this close together are one choice (a preset swaps the world, the shell and the body): they share one wave. */
const JOIN = .1
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), fract = v => v - Math.floor(v)
const smooth = (a, b, v) => { const k = clamp((v - a) / (b - a), 0, 1); return k * k * (3 - 2 * k) }
const hash = v => fract(Math.sin(v * 127.1 + 11.7) * 43758.5453)

// ---------------------------------------------------------------- the motifs
const motifOf = new Map()
/** colors: four pigments, for the painter here and for the shader. glow: its light, also on a dark page. styles: who plays it. */
function motif(index, id, label, ramp, glow, styles) {
  const m = Object.freeze({index, id, label, colors: Object.freeze(ramp.split(' ').map(c => '#' + c)), glow: '#' + glow})
  for (const style of styles.split(' ')) motifOf.set(style, m)
  return m
}
export const RIPPLE_MOTIFS = Object.freeze([
  motif(0, 'ascii', 'Swirling symbols', 'ffffff e8d8ff b98bff 120a22', 'e8d8ff', 'default ascii engraved ascii_matrix ascii_mosaic swiss_mono cursor_wireframe'),
  motif(1, 'cel_ink', 'Comic ink splatter', '09090f ffffff ff625c 2a2a38', 'f7f7ff', 'cel_ink_outline neobrutalism magnetic_ferrofluid anime_cel printed_comic linocut'),
  motif(2, 'crt_scan', 'Phosphor trace', '4dffa6 43e8ff ff4d7a 02140f', '4dffa6', 'crt_phosphor orbit_radial oscilloscope_mercury'),
  motif(3, 'bayer_dots', 'Ordered dither', 'f4fff4 5dff86 22dd63 06120a', '5dff86', 'bayer_halftone dos_tui encrypted_ascii_swarm'),
  motif(4, 'origami_fold', 'Folded paper', 'fff5db e3b778 b37943 5a3820', 'ffe9c4', 'torn_paper system_classic origami_folder paper_cutout cardboard'),
  motif(5, 'ps1_poly', 'Snapped shards', '947bef ef73ce ffd671 211039', 'ff9be0', 'ps1_psx nes_8bit low_poly_glitch_blob'),
  // Plain chamfered nursery blocks: no studs, no tubes, nobody's brand colours.
  motif(6, 'toy_blocks', 'Matte toy blocks', '8fae9a cf8a63 efd9a8 8aa6b8', 'f3e2b8', 'toy_block_voxel win98 snapping_block_swarm toy_bricks mosaic_tiles stained_glass'),
  motif(7, 'clay_sculpt', 'Stop-motion clay', 'd98660 efb486 b85a40 4a2119', 'ffc79e', 'stopmotion_miniature blueprint_tech stepped_clay clay felt'),
  motif(8, 'depth_pixel', 'Split pixels', 'dfe6ee 35e6f5 f04fc4 2b3144', '7df3ff', 'depth_pixelization broadcast_tally chroma_key_gel soft_pixel'),
  motif(9, 'watercolor_wash', 'Wet pigment bloom', '6f9bd1 b58ac4 27406f fff9ef', 'a9c8f2', 'watercolor tufte_print bleeding_ink_wash wax_crayon'),
  motif(10, 'ink_hatch', 'Pen crosshatch', '1d1d20 6d6c6b fffcee 414243', 'f4f1e6', 'ink_crosshatch aero_ledger graphite_dust graphite crosshatch_ink'),
  motif(11, 'gouache_dab', 'Palette-knife dabs', 'b23749 d5872b ffcd69 304385', 'ffd98a', 'gouache_oil eink_parchment living_paint_dab gouache kuwahara_oil'),
  motif(12, 'knit_yarn', 'Knitted yarn', 'd6915c f4c38a 9c4f4a 351f29', 'ffd3a1', 'multi_gauge_knit highvis_industrial braided_cord knit cross_stitch burlap corduroy embroidery crochet'),
  motif(13, 'clean_light', 'Clean glass light', 'ffffff 9fe8ff ffc4ec dfeaff', 'd8f6ff', 'original'),
])
/** Of any world, skin, body or look, or of its descriptor. A style nobody knows ripples in symbols, as the page itself does. */
export const rippleMotifFor = style => motifOf.get(style?.id ?? style) ?? RIPPLE_MOTIFS[0]

// ---------------------------------------------------------------- the state
/** From the middle to a corner, and as far again as the ring is wide. */
export const maxRippleRadius = (width, height) => Math.hypot(.5 * (width / Math.max(1, height)), .5) + .14

/** No movement wanted: by the system, or by the page's own setting. */
export function rippleCalm(doc = globalThis.document) {
  if (doc?.documentElement?.dataset?.hgMotion === 'reduce') return true
  try { return Boolean(globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) } catch { return false }
}

export function createStyleRippleState({duration = RIPPLE_DURATION} = {}) {
  const s = {
    active: false, elapsed: 0, duration, progress: 1, maxRadius: maxRippleRadius(1, 1), aspect: 1,
    /** The leading wave, in the motif of the old style, and the one behind it that uncovers the new style in its own. */
    outRadius: 0, inRadius: 0, fromMotif: RIPPLE_MOTIFS[0], toMotif: RIPPLE_MOTIFS[0],
    fromId: null, toId: null, phase: 0, ringWidth: .035, seed: 0,
    /** A faint swell ahead of both. */
    echo2Radius: 0,
    get radius() { return s.inRadius }, get echo1Radius() { return s.outRadius },
    get radius1() { return s.outRadius }, get radius2() { return s.inRadius },
    /** Starts at the middle, also when another wave is still under way. False: nothing to animate, the new style is there. */
    trigger(fromId, toId, {width = 1280, height = 720, calm = false} = {}) {
      s.fromId = fromId; s.toId = toId; s.seed++
      s.fromMotif = rippleMotifFor(fromId); s.toMotif = rippleMotifFor(toId)
      s.aspect = width / Math.max(1, height); s.maxRadius = maxRippleRadius(width, height)
      if (calm || fromId === toId) return s.finish()
      s.active = true
      s.elapsed = s.progress = s.phase = s.outRadius = s.inRadius = s.echo2Radius = 0
      return true
    },
    // No default object here: the cloud calls this in its frame loop, which may not allocate.
    step(dt, options) {
      if (!s.active) return false
      if (options?.calm) return s.finish()
      s.elapsed += Math.max(0, dt)
      s.progress = Math.min(1, s.elapsed / s.duration)
      s.phase = s.elapsed * .9
      // The second wave hangs back more and more, until it is about .17 (or a sixth of a second) behind: in = out^2 / (out + gap).
      // `far` is where the first one is when the second leaves the picture.
      const m = s.maxRadius, gap = GAP * clamp(s.aspect, .62, 1), far = (m + Math.sqrt(m * m + 4 * m * gap)) / 2
      const out = far * (1 - (1 - s.progress) ** 2.2)
      s.inRadius = Math.min(m, out * out / (out + gap)); s.outRadius = Math.min(m, out)
      s.echo2Radius = out + gap * .62 * smooth(0, .12, s.progress)
      return s.progress >= 1 ? s.finish() : true
    },
    finish() {
      s.active = false; s.progress = 1; s.elapsed = s.duration
      s.outRadius = s.inRadius = s.echo2Radius = s.maxRadius
      return false
    },
    /** nx, ny: 0..1 over the picture. mixNew: how much of the new style shows there. */
    sampleMask(nx, ny, aspect = s.aspect) {
      const dist = Math.hypot((nx - .5) * aspect, ny - .5)
      if (!s.active) return {mixNew: 1, ringGlow: 0, echoGlow: 0, dist}
      const soft = Math.min(s.ringWidth * .5, s.radius), glow = (r, w) => r > 0 ? Math.exp(-(((dist - r) / w) ** 2)) : 0
      return {
        mixNew: s.radius > 0 ? 1 - smooth(s.radius - soft, s.radius + soft, dist) : 0,
        ringGlow: glow(s.radius, s.ringWidth), echoGlow: Math.max(glow(s.echo1Radius, s.ringWidth * .7), glow(s.echo2Radius, s.ringWidth * .7) * .7), dist,
      }
    },
  }
  return s
}

// ---------------------------------------------------------------- the 2D painter
const FONT = 'Glyph, ui-monospace, monospace', sheets = new Map()
/** The symbols, each drawn once with its shadow. The browser rasters text anew for every angle, and a ring has hundreds of them;
 *  a turned picture costs nothing. null where no canvas can be made: then the ring is written as text. */
function glyphSheet(em, colour) {
  const doc = globalThis.document
  if (!doc?.createElement) return null
  const px = Math.ceil(em / 4) * 8, key = `${px} ${colour} ${doc.fonts?.check?.('12px Glyph')}`
  let sheet = sheets.get(key)
  if (!sheet) {
    const cell = Math.ceil(px * 1.5), canvas = doc.createElement('canvas'), g = canvas.getContext?.('2d')
    if (!g) return null
    canvas.width = cell * RIPPLE_GLYPHS.length; canvas.height = cell
    g.font = `800 ${px}px ${FONT}`; g.textAlign = 'center'; g.textBaseline = 'middle'
    ;[...RIPPLE_GLYPHS].forEach((ch, i) => { ink(g, ch, (i + .5) * cell, cell / 2, px, colour) })
    if (sheets.size > 11) sheets.clear()
    sheets.set(key, sheet = {canvas, cell, grow: 1 / px})
  }
  return sheet
}
function ink(g, ch, x, y, em, colour) {
  g.fillStyle = 'rgba(18,10,34,.6)'; g.fillText(ch, x + em * .07, y + em * .09)      // white on white paper would be lost
  g.fillStyle = colour; g.fillText(ch, x, y)
}

// One pen for all motifs. A ring has N places, each CW wide; u runs along it, v outwards, both in pixels from the place. N only ever
// doubles (256 at most), so nothing jumps about while the circle grows. Everything of one colour goes into one path.
let G, CX, CY, R, E, N, CW, T, SEED, FADE, TURN, WIDE, HIGH, GRID = 0, C = 1, S = 0, X = 0, Y = 0
const rnd = (i, k = 0) => hash(i + k * 57.3 + SEED * 31)
/** To place i. False: it is off the page. */
function seat(i, n = N) {
  const a = TAU * i / n + TURN
  C = Math.cos(a); S = Math.sin(a); X = CX + C * R; Y = CY + S * R
  return X > -4 * E && Y > -4 * E && X < WIDE + 4 * E && Y < HIGH + 4 * E
}
const snap = v => GRID ? Math.round(v / GRID) * GRID : v
const px = (u, v) => snap(CX + C * (R + v) - S * u), py = (u, v) => snap(CY + S * (R + v) + C * u)
const move = (u, v) => G.moveTo(px(u, v), py(u, v)), line = (u, v) => G.lineTo(px(u, v), py(u, v))
const tri = (a, b, c, d, e, f) => { move(a, b); line(c, d); line(e, f); G.closePath() }
const dot = (u, v, r) => { const x = px(u, v), y = py(u, v); G.moveTo(x + r, y); G.arc(x, y, r, 0, TAU) }
const ring = (v, back = false) => { const r = Math.max(.01, R + v); G.moveTo(CX + r, CY); G.arc(CX, CY, r, 0, TAU, back) }
const fill = (colour, a = 1) => { G.globalAlpha = FADE * a; G.fillStyle = colour; G.fill() }
const stroke = (colour, w, a = 1) => { G.globalAlpha = FADE * a; G.strokeStyle = colour; G.lineWidth = w; G.stroke() }
/** shape(i) at every place of the ring that shows and that pick(i) wants, as one path. */
function path(shape, pick, n = N) { G.beginPath(); for (let i = 0; i < n; i++) if ((!pick || pick(i)) && seat(i, n)) shape(i) }
const band = (colour, w, a, v = 0) => { G.beginPath(); ring(v); stroke(colour, w, a) }

function paintSymbols(c, symbols) {
  if (!symbols) {                                    // the same swirl, as strokes, crosses and rings
    path(i => {
      const v = (rnd(i) - .5) * E, k = E * .3
      if (i % 3 === 0) dot(0, v, k)
      else { move(-k, v - k); line(k, v + k); if (i % 3 === 1) { move(k, v - k); line(-k, v + k) } }
    })
    stroke(c[3], E * .3, .5); return stroke(c[0], E * .14)
  }
  const count = Math.min(460, Math.floor(TAU * R / (E * .42))), sheet = glyphSheet(E, c[0]), wide = sheet ? sheet.cell * sheet.grow * E : 0
  if (!sheet) G.font = `800 ${E.toFixed(1)}px ${FONT}`
  G.globalAlpha = FADE
  for (let i = 0; i < count; i++) {
    // By golden steps: as the circle grows new symbols fall into the gaps and those already there stay where they are.
    const h = rnd(i), a = TAU * fract(i * GOLDEN + SEED * .37) + T * .9
    const at = R * (1 + .01 * Math.sin(a * 3 + T * 1.8 + SEED)) + (h - .5) * E * 1.9, x = CX + Math.cos(a) * at, y = CY + Math.sin(a) * at
    if (x < -E || y < -E || x > WIDE + E || y > HIGH + E) continue
    // A symbol changes at most 2.5 times a second and nothing ever blinks.
    const glyph = Math.floor(hash(i * 3.7 + Math.floor(T * 2.5 + h * 7)) * RIPPLE_GLYPHS.length), turn = a + Math.PI / 2 + (hash(h * 91) - .5) * .9
    G.translate(x, y); G.rotate(turn)
    if (sheet) G.drawImage(sheet.canvas, glyph * sheet.cell, 0, sheet.cell, sheet.cell, -wide / 2, -wide / 2, wide, wide)
    else ink(G, RIPPLE_GLYPHS[glyph], 0, 0, E, c[0])
    G.rotate(-turn); G.translate(-x, -y)
  }
}
function paintInk(c) {
  const tip = i => E * (.5 + 2.3 * rnd(i) ** 2)
  G.beginPath()
  for (let i = 0; i < N; i++) { seat(i - .5); line(0, E * .35); seat(i); line(-CW * .14, tip(i) * .55); line(0, tip(i)); line(CW * .14, tip(i) * .55) }
  G.closePath(); ring(-E * .8, true)
  for (let i = 0; i < N; i++) if (rnd(i) > .5 && seat(i)) dot(0, tip(i) + E * .5, E * (.1 + .16 * rnd(i, 1)))
  stroke(c[1], E * .34); fill(c[0])
  band(c[1], E * .17, 1, -E * .18)
}
function paintTrace(c) {
  band(c[3], E * 2.6, .6)
  G.beginPath(); for (let k = -2; k < 3; k++) ring(k * E * .55); stroke(c[0], 1, .3)
  for (const [k, colour] of [[-1, c[2]], [1, c[1]], [0, c[0]]]) {
    G.beginPath()
    for (let i = 0; i <= N * 2; i++) { seat(i, N * 2); line(0, E * (.95 * Math.sin(i * TAU / 8 - T * 5 + k * .4) + k * .1)) }
    stroke(colour, E * .17, k ? .75 : 1)
  }
}
const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
function paintDither(c) {
  band(c[3], E * 2.1, .82)
  for (const key of [0, 1]) {
    G.beginPath()
    for (let i = 0; i < N * 2; i++) if ((i % 8 === 3) === Boolean(key) && seat(i, N * 2)) for (let r = 0; r < 6; r++) {
      if ((BAYER[(r & 3) * 4 + (i & 3)] + .5) / 16 > 1 - Math.abs(r - 2.5) * .3) continue
      const q = E * .3; G.rect(px(0, (r - 2.5) * E * .42) - q / 2, py(0, (r - 2.5) * E * .42) - q / 2, q, q)
    }
    fill(c[key])
  }
}
function paintFolds(c) {
  const n = N / 2, w = CW, lo = -E * 1.3, hi = E * 1.35, edge = i => E * .18 * rnd(i, 2)
  band(c[3], E * 2.9, .3)
  path(i => tri(-w, lo, 0, hi + edge(i), 0, lo), null, n); fill(c[0])
  path(i => tri(w, lo, 0, hi + edge(i), 0, lo), null, n); fill(c[1])
  path(i => tri(-w, lo, -w, hi + E * .4, 0, hi + edge(i)), null, n); fill(c[2])
  path(i => tri(w, lo, w, hi + E * .4, 0, hi + edge(i)), null, n); fill(c[1], .82)
  path(i => { move(-w, lo); line(0, hi + edge(i)); line(w, lo); move(0, lo); line(0, hi + edge(i)) }, null, n); stroke('#ffffff', Math.max(1, E * .07), .9)
}
function paintShards(c) {
  GRID = E * .3                                      // every corner snaps, as on a console without subpixels
  for (let k = 3; k >= 0; k--) {
    path(i => tri(-CW * .8, -E * (.4 + rnd(i, 1)), CW * (rnd(i, 2) - .3), E * (.4 + 2 * rnd(i, 3)), CW * .8, -E * .6 * rnd(i, 4)), i => i % 4 === k)
    fill(c[k])
  }
  path(i => { const x = px(0, 0), y = py(0, 0); for (let k = 0; k < 4; k++) G.rect(x + GRID * (k % 2) * 2, y + GRID * k, GRID * .6, GRID * .6) }, i => i % 2); fill('#fff7de', .8)
  GRID = 0
}
function paintBlocks(c) {
  const w = CW * .47, h = E * .46, k = E * .13
  const block = (v, u) => { move(u - w + k, v - h); line(u + w - k, v - h); line(u + w, v - h + k); line(u + w, v + h - k); line(u + w - k, v + h); line(u - w + k, v + h); line(u - w, v + h - k); line(u - w, v - h + k); G.closePath() }
  // The outer course is not finished: its blocks still drop into place.
  const each = (i, f) => { f(-E * .52, 0); if (rnd(i, 5) > .28) f(E * (.5 + .5 * Math.max(0, rnd(i, 6) - T * .8)), CW / 2) }
  for (let j = 0; j < 4; j++) { path(i => each(i, block), i => Math.floor(rnd(i, 7) * 4) === j); fill(c[j]); stroke('#3a2a26', Math.max(1, E * .07), .75) }
  path(i => each(i, (v, u) => { move(u - w + k * 1.4, v + h - k * 1.2); line(u + w - k * 1.4, v + h - k * 1.2) })); stroke('#fff8e8', E * .11, .65)
  path(i => each(i, (v, u) => { move(u - w + k * 1.4, v - h + k * 1.2); line(u + w - k * 1.4, v - h + k * 1.2) })); stroke('#3a2a26', E * .11, .35)
}
function paintClay(c) {
  const step = Math.floor(T * 12), size = i => E * (.5 + .38 * rnd(i)), at = i => E * ((rnd(i, 1) - .5) * 1.3 + (hash(i + step * 7.7) - .5) * .12)      // twelve pictures a second
  path(i => dot(0, at(i), size(i) + E * .12)); fill(c[3], .7)
  for (let k = 0; k < 3; k++) { path(i => dot(0, at(i), size(i)), i => i % 3 === k); fill(c[k]) }
  path(i => { const x = px(0, at(i)) - size(i) * .3, y = py(0, at(i)) - size(i) * .35, r = size(i) * .26; G.moveTo(x + r, y); G.arc(x, y, r, 0, TAU) }); fill('#ffe9d2', .55)
  path(i => { const x = px(0, at(i)), y = py(0, at(i)); for (let k = .35; k < .8; k += .2) { G.moveTo(x + size(i) * k, y); G.arc(x, y, size(i) * k, 0, 1.9) } }, i => i % 2); stroke(c[3], Math.max(.7, E * .05), .4)      // a thumb was here
}
function paintPixels(c) {
  const q = E * .72, off = E * .2
  const squares = d => i => { for (let k = 0; k < 3; k++) { const v = (rnd(i, k) - .5) * E * 2.8; G.rect(Math.round((CX + C * (R + v)) / q) * q - q / 2 + d, Math.round((CY + S * (R + v)) / q) * q - q / 2, q, q) } }
  path(squares(-off)); fill(c[1]); path(squares(off)); fill(c[2])
  path(squares(0)); fill(c[3]); path(squares(0), i => i % 3); fill('#8d9bb0'); path(squares(0), i => i % 3 === 1); fill(c[0])
}
function paintWash(c) {
  const n = N * 2
  for (let k = 0; k < 2; k++) {
    G.beginPath()
    for (const side of [1, -1]) {
      for (let i = 0; i <= n; i++) {
        const j = side > 0 ? i : n - i, a = TAU * j / n                         // around one way, and back inside
        seat(j, n)
        const v = E * side * (1.2 + .3 * Math.sin(j * TAU / 16 + SEED + k * 2 + side) + .24 * Math.sin(a * 7 + SEED * 3 + side) + .2 * Math.sin(a * 13 + k * 4))
        i ? line(0, v) : move(0, v)
      }
      G.closePath()
    }
    fill(c[k], .36); stroke(c[2], Math.max(1, E * .1), .5)          // the pigment pools where the water stops
  }
  band(c[0], E * 1.1, .22)
}
function paintHatch(c) {
  band(c[2], E * 2.7, .66); band(c[1], E * 1.3, .25)
  const pen = (k, side) => i => { const l = E * (.8 + .7 * rnd(i, k)), x = px(0, (rnd(i, k + 1) - .5) * E), y = py(0, (rnd(i, k + 1) - .5) * E); G.moveTo(x - l, y + l * side); G.lineTo(x + l, y - l * side) }
  path(pen(0, 1), null, N * 2); stroke(c[0], Math.max(1, E * .09), .9)
  path(pen(3, -1), i => i % 3); stroke(c[3], Math.max(1, E * .075), .85)
}
function paintDabs(c) {
  const at = i => (i % 2 ? .62 : -.62) * E + (rnd(i, 1) - .5) * E * .7, turn = i => Math.atan2(C, -S) + .35 + (rnd(i, 2) - .5) * .7
  for (let k = 0; k < 4; k++) {
    const mine = i => Math.floor(rnd(i, 3) * 4) === k
    path(i => { const x = px(0, at(i)), y = py(0, at(i)), a = turn(i); G.moveTo(x + Math.cos(a) * E * 1.45, y + Math.sin(a) * E * 1.45); G.ellipse(x, y, E * 1.45, E * .56, a, 0, TAU) }, mine); fill(c[k])
    // Bristles, and the ridge the knife leaves.
    path(i => { const x = px(0, at(i)), y = py(0, at(i)), a = turn(i), p = Math.cos(a) * E, q = Math.sin(a) * E; for (const o of [-.28, .02, .3]) { G.moveTo(x - p * .8 - q * o, y - q * .8 + p * o); G.lineTo(x + p * .75 - q * o, y + q * .75 + p * o) } }, mine)
    stroke(k === 3 ? '#8fa0dc' : '#fff2cf', Math.max(.8, E * .07), .5)
  }
}
function paintYarn(c) {
  const w = CW * .36, stitch = v => { move(-w, v + E * .42); line(0, v - E * .36); line(w, v + E * .42) }
  for (let k = 2; k >= 0; k--) {
    path(() => stitch((k - 1) * E * .86)); stroke(c[3], E * .5); stroke(c[k === 1 ? 1 : k ? 2 : 0], E * .36)
    path(() => { for (const s of [-1, 1]) for (const f of [.2, .5, .8]) { const u = w * f * s, v = (k - 1) * E * .86 + E * (.78 * f - .36); move(u - E * .1, v - E * .02); line(u + E * .1, v + E * .06) } }); stroke(c[3], Math.max(.7, E * .05), .55)      // the twist
  }
}
function paintGlass(c) {
  band(c[1], E * .7, .35, -E * .42); band(c[2], E * .7, .35, E * .42); band(c[0], E * .2, .95)
  G.beginPath()
  for (const [a, l] of [[-2.3, .5], [.7, .32], [2.4, .16]]) { G.moveTo(CX + Math.cos(a - l) * R, CY + Math.sin(a - l) * R); G.arc(CX, CY, R, a - l, a + l) }
  stroke(c[0], E * .62, .7)
}
const PAINT = [paintSymbols, paintInk, paintTrace, paintDither, paintFolds, paintShards, paintBlocks, paintClay, paintPixels, paintWash, paintHatch, paintDabs, paintYarn, paintGlass]

/** Both waves, each in its own motif. cx, cy: the middle; scale: pixels in one length of the state; size: of a symbol, a stitch or a block;
 *  limit: where the rings fade out. Without symbols nothing is written and no picture is stamped: every motif is then plain geometry. */
export function paintRippleFrontier(ctx, state, width, height, {cx = width / 2, cy = height / 2, scale = height,
  size = clamp(Math.min(width, height) * .03, 12, 26), limit = Infinity, symbolsEnabled = true} = {}) {
  if (!ctx || !state?.active || !(state.outRadius > 0)) return
  ctx.save()
  ctx.lineCap = ctx.lineJoin = 'round'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
  G = ctx; CX = cx; CY = cy; T = state.elapsed; WIDE = limit === Infinity ? width : Infinity; HIGH = limit === Infinity ? height : Infinity
  for (let k = 0; k < 2; k++) {
    const r = k ? state.inRadius : state.outRadius, m = k ? state.toMotif : state.fromMotif
    R = r * scale; FADE = clamp((limit - r) / .12, 0, 1)
    if (R < 1 || FADE <= 0 || r >= state.maxRadius) continue
    E = m.index ? Math.min(size, R * .5) : size
    N = clamp(2 ** Math.floor(Math.log2(TAU * R / (E * .8))), 8, 256); CW = TAU * R / N
    SEED = state.seed + k * 17; TURN = state.phase * (k ? .3 : -.3)
    band(m.glow, E * 3, .12); band(m.glow, E * 1.4, .16)
    PAINT[m.index](m.colors, symbolsEnabled)
  }
  R = state.echo2Radius * scale; FADE = clamp((limit - state.echo2Radius) / .12, 0, 1)
  if (FADE > 0) band(state.fromMotif.glow, size * .5, .16)
  ctx.restore()
}

const overlays = new WeakMap()
/** The wave over a page. One for each document, whoever asks: the world, the room and the shell then share one ring.
 *  trigger({source}): the picture in that canvas is frozen as it is and lies on it until the wave has passed; call it before you change it.
 *  sweep(paint): the same for the page itself. paint() changes it, with a View Transition where there is one. */
export function createScreenRippleOverlay({doc = globalThis.document, canvasId = 'pantheon-ripple'} = {}) {
  const view = doc?.defaultView, root = doc?.documentElement
  if (!view || !doc.body?.append || !view.requestAnimationFrame) return {state: createStyleRippleState(), active: false, trigger: () => false, sweep(paint) { paint(); return false }, setSymbolsEnabled() {}, dispose() {}}
  if (overlays.has(doc)) return overlays.get(doc)
  const state = createStyleRippleState()
  let canvas = null, ctx = null, layers = [], raf = 0, last = 0, w = 0, h = 0, ratio = 1, symbols = true
  let cover = null, jobs = [], names = ['default', 'default'], pressed = false

  function show() {
    if (!canvas) {
      canvas = doc.createElement('canvas'); canvas.id = canvasId; canvas.setAttribute('aria-hidden', 'true')
      canvas.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:2147483000;view-transition-name:pantheon-ripple'
      doc.body.append(canvas); ctx = canvas.getContext('2d')
    }
    canvas.style.display = 'block'
  }
  function fit() {
    const now = Math.min(view.devicePixelRatio || 1, 1.5)
    if (w === view.innerWidth && h === view.innerHeight && ratio === now && canvas.width > 1) return
    w = view.innerWidth; h = view.innerHeight; ratio = now
    canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio)
  }
  function begin(fromId, toId) {
    show(); fit()
    if (!(state.active && state.elapsed < JOIN)) { state.trigger(fromId, toId, {width: w, height: h}); last = 0 }
    raf ||= view.requestAnimationFrame(tick)
  }
  /** The old picture, straight above the canvas it came from and so below everything that lies on that canvas. */
  function freeze(source, filter) {
    if (!source.parentNode || !source.width || !source.height) return
    const c = doc.createElement('canvas'), g = c.getContext('2d'), css = view.getComputedStyle(source), fixed = css.position === 'fixed', at = source.getBoundingClientRect()
    c.width = source.width; c.height = source.height
    if (!g) return
    g.drawImage(source, 0, 0)
    c.setAttribute('aria-hidden', 'true'); c.dataset.styleRipple = ''
    c.style.cssText = `position:${fixed ? 'fixed' : 'absolute'};left:${fixed ? at.left : source.offsetLeft}px;top:${fixed ? at.top : source.offsetTop}px;right:auto;bottom:auto;margin:0;width:${at.width}px;height:${at.height}px;pointer-events:none;z-index:${css.zIndex};image-rendering:${css.imageRendering};filter:${filter || 'none'}`
    source.after(c)            // an older frozen picture stays above this one, with the hole it already has
    layers.push({c, g, source})
    // ponytail: six frozen pictures at most; a seventh change within one wave drops the outermost. Flatten them if anybody can press that fast.
    if (layers.length > 6) layers.shift().c.remove()
  }
  function open({c, g, source}) {
    const b = source.getBoundingClientRect(), R = state.radius * h, soft = Math.min(R, state.ringWidth * h * .6)
    if (!b.width || !b.height || R <= 0) return
    g.setTransform(c.width / b.width, 0, 0, c.height / b.height, -b.left * c.width / b.width, -b.top * c.height / b.height)
    const hole = g.createRadialGradient(w / 2, h / 2, R - soft, w / 2, h / 2, R)
    hole.addColorStop(0, '#000'); hole.addColorStop(1, 'rgba(0,0,0,0)')
    g.globalCompositeOperation = 'destination-out'; g.fillStyle = hole
    g.beginPath(); g.arc(w / 2, h / 2, R, 0, TAU); g.fill()
  }
  function tick(now) {
    raf = 0
    const dt = last ? Math.min(.05, (now - last) / 1000) : 0
    last = now
    // Somebody already waits with the next skin: this one hurries out of the way.
    state.step(cover?.anim && jobs.length ? dt * 4 : dt, {calm: rippleCalm(doc)})
    if (!state.active) return end()
    fit(); layers.forEach(open)
    // Never smaller: when another wave starts meanwhile, the page stays as open as it is until that one gets there.
    if (cover?.anim) cover.anim.currentTime = Math.max(cover.anim.currentTime, Math.min(999, state.radius / state.maxRadius * 1000))
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0); ctx.clearRect(0, 0, w, h)
    paintRippleFrontier(ctx, state, w, h, {symbolsEnabled: symbols})
    raf = view.requestAnimationFrame(tick)
  }
  function end() {
    if (raf) view.cancelAnimationFrame(raf)
    raf = 0; state.finish()
    for (const l of layers) l.c.remove()
    layers = []
    if (canvas) { canvas.style.display = 'none'; canvas.width = canvas.height = 1 }     // no cost while nothing changes
    uncover()
    if (jobs.length) launch()
  }

  const flush = () => { const list = jobs; jobs = []; for (const paint of list) paint() }
  /** The page itself is covered: its old picture outside the circle, itself inside. */
  function launch() {
    if (!doc.startViewTransition || doc.hidden || rippleCalm(doc)) { flush(); return begin(...names) }
    show(); fit()
    root.dataset.styleSweep = ''
    let vt
    try { vt = doc.startViewTransition(flush) } catch { delete root.dataset.styleSweep; flush(); return begin(...names) }
    const mine = cover = {vt, anim: null}
    vt.ready.then(() => {
      if (cover !== mine) return
      begin(...names)
      const R = state.maxRadius * h
      mine.anim = root.animate({clipPath: ['circle(0px at 50% 50%)', `circle(${R}px at 50% 50%)`]}, {duration: 1000, fill: 'both', pseudoElement: '::view-transition-new(root)'})
      mine.anim.pause(); mine.anim.currentTime = state.radius / state.maxRadius * 1000
    }).catch(() => { if (cover === mine) { uncover(); flush(); begin(...names) } })
    vt.finished.catch(() => {}).then(() => { if (cover !== mine) return; uncover(); if (jobs.length && !state.active) launch() })
  }
  function uncover() {
    if (!cover) return
    const {vt, anim} = cover
    cover = null; anim?.cancel(); vt.skipTransition(); delete root.dataset.styleSweep
  }
  // While a View Transition runs the browser gives every press to <html>, a press on Stop too. So the first press ends it
  // and goes to what lies under the finger. The ring runs on over the new skin.
  const onPointerDown = e => { pressed = Boolean(cover) && e.target === root; if (cover) { uncover(); flush() } }
  const onClick = e => {
    if (!pressed) return
    pressed = false
    const under = e.isTrusted && e.target === root ? doc.elementFromPoint(e.clientX, e.clientY)?.closest('button,a,label,input,select,textarea,summary,[role],canvas') : null
    if (under) { e.stopImmediatePropagation(); under.focus?.({preventScroll: true}); under.click() }
  }
  view.addEventListener('pointerdown', onPointerDown, true)
  view.addEventListener('click', onClick, true)

  const api = {
    state,
    get active() { return state.active }, get covered() { return Boolean(cover) }, get layers() { return layers.length },
    setSymbolsEnabled(on) { symbols = Boolean(on) },
    trigger({fromId, toId, source = null, filter = '', calm = false} = {}) {
      if (calm || fromId === toId || doc.hidden || rippleCalm(doc)) return false
      if (source) freeze(source, filter)
      begin(fromId, toId)
      return true
    },
    sweep(paint, {fromId, toId, calm = false} = {}) {
      jobs.push(paint)
      if (calm || fromId === toId || doc.hidden || rippleCalm(doc)) { flush(); return false }
      names = [jobs.length > 1 ? names[0] : fromId, toId]      // several waiting changes are one, from what shows now to the last
      if (!cover) launch()
      return true
    },
    dispose() {
      jobs = []; end(); canvas?.remove()
      view.removeEventListener?.('pointerdown', onPointerDown, true)
      view.removeEventListener?.('click', onClick, true)
      overlays.delete(doc)
    },
  }
  overlays.set(doc, api)
  return api
}
