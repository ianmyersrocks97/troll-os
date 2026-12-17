// Extended glyph coverage for the Genesis atlas (REN-05, REN-06).
//
//   build time  stageFont(fontBytes)   -> compact staged data: only codepoints the verified font really has
//   load time   expand(staged)         -> ids and fit modes (ids 0..109 stay City's; extended ids start at EXT_BASE)
//   browser     measureGlyphs(staged)  -> cached atlas canvas + coverage + six-region ink per glyph, measured, not assumed
//
// No network, no dependencies, no Node-only imports, so build.mjs and the browser bundle share the file.
// Ink geometry is City's: 24 x 36 cell, 1 px gutter, 22 x 34 content box, R channel = ink, six regions
// (two across, three down, area weighted) exactly as shape.mts six() reads them.

export const FONT_SHA256 = '5590990c82e097397517f275f430af4546e1c45cff408bde4255dad142479dcb' // JetBrains Mono Bold v2.304
export const CORE_IDS = 110            // City ids 0..109 (ramp, edges, ASCII 32..126) never change
export const EXT_BASE = CORE_IDS       // extended glyph i is atlas id EXT_BASE + i, ascending codepoint
export const MAX_GLYPHS = 4096         // bounds staged data, atlas canvas (<= 4096 px tall) and measuring time
export const MAX_FONT_BYTES = 4 << 20
export const CELL = Object.freeze({w: 24, h: 36, gutter: 1, cw: 22, ch: 34})
const SIZE_MAX = 36, SIZE_MIN = 19     // City literal glyphs: start at the cell height, step down until the ink fits

// 'text' glyphs keep their natural shape on City's shared baseline and shrink only on overflow (make_atlas literal()).
// 'tile' glyphs (box, block, Braille) are stretched from the font's line cell to the content box so neighbours join.
export const GROUPS = Object.freeze([
  {name: 'latin1',   fit: 'text', ranges: [[0xA1, 0xFF]]},
  {name: 'latinA',   fit: 'text', ranges: [[0x100, 0x17F]]},
  {name: 'latinB',   fit: 'text', ranges: [[0x180, 0x24F]]},
  {name: 'latinAdd', fit: 'text', ranges: [[0x1E00, 0x1EFF]]},
  {name: 'greek',    fit: 'text', ranges: [[0x370, 0x3FF], [0x1F00, 0x1FFF]]},
  {name: 'cyrillic', fit: 'text', ranges: [[0x400, 0x52F]]},
  {name: 'arrows',   fit: 'text', ranges: [[0x2190, 0x21FF], [0x27F0, 0x27FF], [0x2900, 0x297F]]},
  {name: 'math',     fit: 'text', ranges: [[0x2200, 0x22FF], [0x27C0, 0x27EF], [0x2980, 0x29FF], [0x2A00, 0x2AFF]]},
  {name: 'box',      fit: 'tile', ranges: [[0x2500, 0x257F]]},
  {name: 'block',    fit: 'tile', ranges: [[0x2580, 0x259F]]},
  {name: 'geometry', fit: 'text', ranges: [[0x25A0, 0x25FF]]},
  {name: 'braille',  fit: 'tile', ranges: [[0x2800, 0x28FF]]}
])
const INVISIBLE = new Set([0xAD]) // soft hyphen: present in fonts, never drawn

// ---------------------------------------------------------------- font cmap (build time, any JS runtime)

export function parseFont(input) {
  const bytes = input instanceof Uint8Array ? input : new Uint8Array(input)
  if (bytes.length < 12 || bytes.length > MAX_FONT_BYTES) throw new RangeError('Font size out of bounds')
  const d = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  const magic = d.getUint32(0)
  if (magic !== 0x00010000 && magic !== 0x74727565) throw new Error('Not a TrueType (glyf) font')
  const count = d.getUint16(4)
  if (count > 64) throw new RangeError('Too many font tables')
  const table = {}
  for (let i = 0; i < count; i++) {
    const o = 12 + 16 * i
    const tag = String.fromCharCode(bytes[o], bytes[o + 1], bytes[o + 2], bytes[o + 3])
    const offset = d.getUint32(o + 8), length = d.getUint32(o + 12)
    if (offset + length > bytes.length) throw new RangeError('Font table past end of file: ' + tag)
    table[tag] = offset
  }
  for (const tag of ['head', 'hhea', 'maxp', 'hmtx', 'cmap', 'loca', 'glyf']) if (table[tag] === undefined) throw new Error('Font lacks ' + tag)
  const upm = d.getUint16(table.head + 18), longLoca = d.getInt16(table.head + 50) === 1
  const ascent = d.getInt16(table.hhea + 4), descent = -d.getInt16(table.hhea + 6), metrics = d.getUint16(table.hhea + 34)
  const glyphs = d.getUint16(table.maxp + 4)
  if (!upm || !metrics) throw new Error('Font metrics missing')

  const cmap = table.cmap, subs = []
  for (let i = 0, n = d.getUint16(cmap + 2); i < n; i++) {
    const platform = d.getUint16(cmap + 4 + 8 * i), encoding = d.getUint16(cmap + 6 + 8 * i)
    if (!(platform === 0 || (platform === 3 && (encoding === 1 || encoding === 10)))) continue
    const at = cmap + d.getUint32(cmap + 8 + 8 * i), format = d.getUint16(at)
    if (format === 4 || format === 12) subs.push([format, at])
  }
  if (!subs.length) throw new Error('Font has no Unicode cmap (format 4 or 12)')

  function format4(at, cp) {
    if (cp > 0xFFFF) return 0
    const x2 = d.getUint16(at + 6), end = at + 14, start = end + x2 + 2, delta = start + x2, range = delta + x2
    let lo = 0, hi = x2 / 2 - 1
    while (lo < hi) { const m = (lo + hi) >> 1; if (d.getUint16(end + 2 * m) >= cp) hi = m; else lo = m + 1 }
    if (lo > hi || d.getUint16(end + 2 * lo) < cp || d.getUint16(start + 2 * lo) > cp) return 0
    const offset = d.getUint16(range + 2 * lo)
    if (!offset) return (cp + d.getInt16(delta + 2 * lo)) & 0xFFFF
    const gid = d.getUint16(range + 2 * lo + offset + 2 * (cp - d.getUint16(start + 2 * lo)))
    return gid ? (gid + d.getInt16(delta + 2 * lo)) & 0xFFFF : 0
  }
  function format12(at, cp) {
    const n = d.getUint32(at + 12)
    if (n > 65536) throw new RangeError('cmap too large')
    let lo = 0, hi = n - 1
    while (lo <= hi) {
      const m = (lo + hi) >> 1, g = at + 16 + 12 * m, first = d.getUint32(g), last = d.getUint32(g + 4)
      if (cp < first) hi = m - 1
      else if (cp > last) lo = m + 1
      else return d.getUint32(g + 8) + cp - first
    }
    return 0
  }
  function gidOf(cp) {
    for (const [format, at] of subs) {
      const gid = format === 4 ? format4(at, cp) : format12(at, cp)
      if (gid > 0 && gid < glyphs) return gid
    }
    return 0
  }
  const advanceOf = gid => d.getUint16(table.hmtx + 4 * Math.min(gid, metrics - 1))
  const loca = gid => longLoca ? d.getUint32(table.loca + 4 * gid) : 2 * d.getUint16(table.loca + 2 * gid)
  const blank = gid => loca(gid) === loca(gid + 1)
  const space = gidOf(0x20) || gidOf(0x4D)
  if (!space) throw new Error('Font has neither space nor M')
  return {upm, ascent, descent, glyphs, advance: advanceOf(space), gidOf, has: cp => gidOf(cp) > 0, advanceOf, blank}
}

// ---------------------------------------------------------------- staged data

export async function sha256Hex(bytes) {
  const digest = await globalThis.crypto.subtle.digest('SHA-256', bytes)
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('')
}

// Pure and synchronous. Excluded, with a reason, instead of guessed:
//   missing   no cmap entry (or .notdef)       advance  not the mono cell width (combining marks, wide glyphs)
//   blank     empty outline (cannot hold ink)  invisible  soft hyphen
export function stageGlyphs(fontBytes, {sha256 = null} = {}) {
  const font = parseFont(fontBytes)
  const groups = [], excluded = {missing: [], advance: [], blank: [], invisible: []}, seen = new Set()
  for (const g of GROUPS) {
    const kept = []
    for (const [lo, hi] of g.ranges) for (let cp = lo; cp <= hi; cp++) {
      if (seen.has(cp)) throw new Error('Overlapping groups at U+' + cp.toString(16))
      seen.add(cp)
      let reason = null
      if (INVISIBLE.has(cp)) reason = 'invisible'
      else {
        const gid = font.gidOf(cp)
        if (!gid) reason = 'missing'
        else if (font.advanceOf(gid) !== font.advance) reason = 'advance'
        else if (font.blank(gid)) reason = 'blank'
      }
      if (reason) excluded[reason].push(cp); else kept.push(cp)
    }
    groups.push({n: g.name, fit: g.fit, r: runs(kept)})
  }
  const staged = {v: 1, font: {name: 'JetBrains Mono Bold v2.304', sha256, upm: font.upm, advance: font.advance,
    ascent: font.ascent, descent: font.descent}, g: groups, x: Object.fromEntries(Object.entries(excluded).map(([k, v]) => [k, runs(v)]))}
  staged.key = fnv(JSON.stringify([staged.font, groups]))
  expand(staged) // validate what we are about to hand over
  return staged
}

// Build-time entry point: verify the exact pinned font, then stage it.
export async function stageFont(fontBytes, {expectedSha256 = FONT_SHA256} = {}) {
  const bytes = fontBytes instanceof Uint8Array ? fontBytes : new Uint8Array(fontBytes)
  const hash = await sha256Hex(bytes)
  if (hash !== expectedSha256) throw new Error('Font changed: ' + hash)
  return stageGlyphs(bytes, {sha256: hash})
}

// Flat inclusive [lo, hi, lo, hi, ...] from a sorted codepoint list.
function runs(list) {
  const out = []
  for (const cp of list) {
    if (out.length && out[out.length - 1] === cp - 1) out[out.length - 1] = cp
    else out.push(cp, cp)
  }
  return out
}
function fnv(text) {
  let h = 0x811c9dc5
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 0x01000193)
  return (h >>> 0).toString(16).padStart(8, '0')
}

// Validate and expand staged data. Extended id of cps[i] is EXT_BASE + i. Throws on anything malformed, so a
// hand-edited or truncated JSON cannot reach the renderer. allowCore lets tests calibrate against ASCII.
export function expand(staged, {allowCore = false} = {}) {
  if (!staged || staged.v !== 1 || !Array.isArray(staged.g) || !staged.font) throw new Error('Unknown staged glyph data')
  const items = []
  for (const group of staged.g) {
    if (group.fit !== 'text' && group.fit !== 'tile') throw new Error('Bad fit mode')
    const r = group.r
    if (!Array.isArray(r) || r.length % 2) throw new Error('Bad ranges in ' + group.n)
    for (let i = 0; i < r.length; i += 2) {
      const lo = r[i], hi = r[i + 1]
      if (!Number.isInteger(lo) || !Number.isInteger(hi) || lo > hi || hi > 0xFFFF) throw new Error('Bad range in ' + group.n)
      if (!allowCore && lo < 0xA0) throw new Error('Extended glyphs must stay above ASCII/C1')
      if (lo <= 0xDFFF && hi >= 0xD800) throw new Error('Surrogates are not glyphs')
      if (items.length + hi - lo + 1 > MAX_GLYPHS) throw new RangeError('More than ' + MAX_GLYPHS + ' glyphs')
      for (let cp = lo; cp <= hi; cp++) items.push([cp, group.fit === 'tile' ? 1 : 0])
    }
  }
  items.sort((a, b) => a[0] - b[0])
  for (let i = 1; i < items.length; i++) if (items[i][0] === items[i - 1][0]) throw new Error('Duplicate codepoint')
  const cps = Uint16Array.from(items, a => a[0]), tile = Uint8Array.from(items, a => a[1]), index = new Map(Array.from(cps, (c, i) => [c, i]))
  const idOf = cp => index.has(cp) ? EXT_BASE + index.get(cp) : -1
  return {cps, tile, count: cps.length, idOf, cpOf: id => cps[id - EXT_BASE], has: cp => index.has(cp)}
}

// ---------------------------------------------------------------- six-region ink (same arithmetic as shape.mts six())

// Top-left first, row order. Samples are ink coverage (0..1 after dividing by scale). Pixels are weighted by
// overlap so even a 22 x 34 glyph has six equal-area regions.
export function six(width, height, samples, scale = 1) {
  if (!Number.isSafeInteger(width) || !Number.isSafeInteger(height) || width < 1 || height < 1 || width * height !== samples.length) throw new RangeError('Invalid cell')
  const out = new Float64Array(6)
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    const value = samples[y * width + x] / scale
    if (!Number.isFinite(value) || value < 0 || value > 1) throw new RangeError('Invalid linear sample')
    for (let j = 0; j < 3; j++) {
      const dy = Math.min(3 * y + 3, (j + 1) * height) - Math.max(3 * y, j * height)
      if (dy <= 0) continue
      for (let i = 0; i < 2; i++) {
        const dx = Math.min(2 * x + 2, (i + 1) * width) - Math.max(2 * x, i * width)
        if (dx > 0) out[2 * j + i] += value * dx * dy
      }
    }
  }
  return out.map(n => n / samples.length)
}

// ---------------------------------------------------------------- browser measurement

const cache = new Map() // key -> Promise<atlas>; at most 2 live atlases (each is about 10 MB at 3000 glyphs)
export function clearGlyphCache() { cache.clear() }

function makeCanvas(w, h) {
  if (globalThis.document) { const c = document.createElement('canvas'); c.width = w; c.height = h; return c }
  return new OffscreenCanvas(w, h)
}
const tick = () => new Promise(done => setTimeout(done))

/** Measured, cached extended atlas. Resolves to
 *  {canvas, cols, rows, count, cps, coverage, six, ok, px, rejected, complete, ms, rect(id), lookup(cp), idOf(cp)}.
 *  canvas: grey atlas (R = ink) laid out like City's, 24 x 36 cells, extended index i at col i % cols, row i / cols.
 *  Glyphs that do not render in the shipped font (width off, no ink, will not fit) are rejected: ok = 0, id kept.
 *  Not cached when maxMs ran out (complete = false). */
export function measureGlyphs(staged, options = {}) {
  const {family = 'JetBrains', cols = 64, ss = 4} = options
  const key = [staged.key, family, cols, ss].join('|')
  if (cache.has(key)) return cache.get(key)
  const run = build(staged, options).then(atlas => { if (!atlas.complete && cache.get(key) === run) cache.delete(key); return atlas }, error => { cache.delete(key); throw error })
  cache.set(key, run)
  while (cache.size > 2) cache.delete(cache.keys().next().value)
  return run
}

async function build(staged, {family = 'JetBrains', weight = 'bold', cols = 64, ss = 4, maxMs = 8000, sliceMs = 12, signal, fonts = globalThis.document?.fonts, createCanvas = makeCanvas} = {}) {
  const set = expand(staged), n = set.count, rows = Math.max(1, Math.ceil(n / cols))
  if (!Number.isInteger(cols) || cols < 1 || cols * CELL.w > 4096 || rows * CELL.h > 4096) throw new RangeError('Atlas would exceed 4096 px')
  const started = performance.now()
  const text = Array.from(set.cps, c => String.fromCodePoint(c)).join('')
  if (fonts) await fonts.load(`${weight} ${SIZE_MAX}px ${family}`, text) // makes the face available; absent glyphs fall through to measureList's check
  const atlas = createCanvas(cols * CELL.w, rows * CELL.h)
  const actx = atlas.getContext('2d', {willReadFrequently: true})
  actx.fillStyle = '#000'; actx.fillRect(0, 0, atlas.width, atlas.height)
  const result = {canvas: atlas, cols, rows, count: n, baseId: EXT_BASE, cps: set.cps, coverage: new Float32Array(n), six: new Float32Array(6 * n),
    ok: new Uint8Array(n), px: new Uint8Array(n), rejected: [], complete: true, ms: 0, idOf: set.idOf,
    rect: id => { const i = id - EXT_BASE; return {x: (i % cols) * CELL.w + CELL.gutter, y: Math.floor(i / cols) * CELL.h + CELL.gutter, w: CELL.cw, h: CELL.ch} },
    lookup: cp => { const i = set.idOf(cp) - EXT_BASE; return i < 0 || !result.ok[i] ? null : {id: EXT_BASE + i, coverage: result.coverage[i], six: result.six.subarray(6 * i, 6 * i + 6)} }}
  const image = actx.createImageData(CELL.cw, CELL.ch)
  const m = measurer({family, weight, ss, createCanvas, font: staged.font})
  let slice = performance.now()
  for (let i = 0; i < n; i++) {
    if (signal?.aborted) throw new Error('Glyph measuring aborted')
    if (performance.now() - started > maxMs) { result.complete = false; break }
    if (performance.now() - slice > sliceMs) { await tick(); slice = performance.now() }
    const got = m.measure(set.cps[i], set.tile[i] ? 'tile' : 'text')
    if (got.reason) { result.rejected.push([set.cps[i], got.reason]); continue }
    result.ok[i] = 1; result.px[i] = got.px; result.coverage[i] = got.coverage; result.six.set(got.six, 6 * i)
    for (let k = 0; k < got.ink.length; k++) { const o = 4 * k; image.data[o] = image.data[o + 1] = image.data[o + 2] = got.ink[k]; image.data[o + 3] = 255 }
    const r = result.rect(EXT_BASE + i)
    actx.putImageData(image, r.x, r.y)
  }
  result.ms = performance.now() - started
  return result
}

/** The per-glyph probe. measure(cp, 'text'|'tile') -> {ink: Uint8 22x34, coverage, six, px} or {reason}.
 *  Reasons: 'width' (the font did not draw it: a fallback font has another advance), 'nofit', 'blank'. Exported so tests
 *  can calibrate against City's ASCII numbers with the same code path. */
export function measurer({family = 'JetBrains', weight = 'bold', ss = 4, createCanvas = makeCanvas, font}) {
  const W = CELL.cw * ss, H = CELL.ch * ss
  const canvas = createCanvas(W, H), ctx = canvas.getContext('2d', {willReadFrequently: true})
  const advance = font.advance / font.upm, line = (font.ascent + font.descent) / font.upm
  const cap = new Map()
  const face = px => `${weight} ${px}px ${family}`
  function capHeight(px) {
    if (!cap.has(px)) { ctx.font = face(px * ss); cap.set(px, ctx.measureText('H').actualBoundingBoxAscent) }
    return cap.get(px)
  }
  function paint(cp, mode) {
    const ch = String.fromCodePoint(cp)
    ctx.setTransform(1, 0, 0, 1, 0, 0)
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H)
    ctx.fillStyle = '#fff'; ctx.textBaseline = 'alphabetic'
    if (mode === 'tile') {
      const em = SIZE_MAX * ss
      ctx.font = face(em); ctx.textAlign = 'left'
      if (Math.abs(ctx.measureText(ch).width - advance * em) > 0.02 * em) return null
      ctx.setTransform(W / (advance * em), 0, 0, H / (line * em), 0, 0)
      ctx.fillText(ch, 0, font.ascent / font.upm * em)
      return SIZE_MAX
    }
    for (let px = SIZE_MAX; px >= SIZE_MIN; px--) {
      ctx.font = face(px * ss); ctx.textAlign = 'center'
      const t = ctx.measureText(ch)
      if (Math.abs(t.width - advance * px * ss) > 0.02 * px * ss) return null // not the shipped face
      const base = H / 2 + capHeight(px) / 2
      if (base - t.actualBoundingBoxAscent < 0 || base + t.actualBoundingBoxDescent > H || W / 2 - t.actualBoundingBoxLeft < 0 || W / 2 + t.actualBoundingBoxRight > W) continue
      ctx.fillText(ch, W / 2, base)
      return px
    }
    return 0
  }
  return {measure(cp, mode) {
    const px = paint(cp, mode)
    if (px === null) return {reason: 'width'}
    if (px === 0) return {reason: 'nofit'}
    const data = ctx.getImageData(0, 0, W, H).data, ink = new Uint8Array(CELL.cw * CELL.ch)
    let sum = 0
    for (let y = 0; y < CELL.ch; y++) for (let x = 0; x < CELL.cw; x++) { // BOX downsample of the supersampled red channel
      let s = 0
      for (let j = 0; j < ss; j++) for (let i = 0; i < ss; i++) s += data[4 * ((y * ss + j) * W + x * ss + i)]
      sum += ink[y * CELL.cw + x] = Math.round(s / (ss * ss))
    }
    if (!sum) return {reason: 'blank'}
    return {ink, px, coverage: sum / (255 * ink.length), six: six(CELL.cw, CELL.ch, ink, 255)}
  }}
}
