// node --test glyphs.test.mjs   (offline; the browser half uses local Chrome like browser.test.mjs and skips without it)
import {test, after, before} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createHash} from 'node:crypto'
import {cityRequire} from '../grid05a/build.mjs'
import {FONT_SHA256, EXT_BASE, CORE_IDS, MAX_GLYPHS, GROUPS, parseFont, stageGlyphs, stageFont, expand, six} from './glyphs.mjs'

const FONT = process.env.HG_FONT || 'C:/lbf-work/lb016/tools/materials/fonts/JetBrainsMono-Bold.ttf'
const CITY = process.env.CITY_ROOT || 'C:/Repos/hexgenie-city'
const bytes = readFileSync(FONT)
const gluph = new URL('./glyphs.mjs', import.meta.url)
const flat = r => { const o = []; for (let i = 0; i < r.length; i += 2) for (let c = r[i]; c <= r[i + 1]; c++) o.push(c); return o }
const kept = s => s.g.flatMap(g => flat(g.r))
const group = (s, n) => flat(s.g.find(g => g.n === n).r)

test('the pinned font is the verified JetBrains Mono Bold v2.304; a changed byte is refused', async () => {
  assert.equal(createHash('sha256').update(bytes).digest('hex'), FONT_SHA256)
  const staged = await stageFont(bytes)
  assert.equal(staged.font.sha256, FONT_SHA256)
  const bad = Uint8Array.from(bytes); bad[bad.length - 5] ^= 1
  await assert.rejects(stageFont(bad), /Font changed/)
})

test('cmap parser: monospace metrics, ASCII present, CJK absent, truncated/garbage rejected', () => {
  const f = parseFont(bytes)
  assert.deepEqual([f.upm, f.advance, f.ascent, f.descent], [1000, 600, 1020, 300])
  for (const c of 'AHg@~') assert.ok(f.has(c.charCodeAt(0)), c)
  for (const cp of [0x4E00, 0x2800, 0x1F600, 0x0378]) assert.equal(f.has(cp), false, cp.toString(16))
  assert.throws(() => parseFont(bytes.subarray(0, 4000)), RangeError)
  assert.throws(() => parseFont(new Uint8Array(64)), /TrueType/)
})

test('staging keeps exactly what the font has, with a reason for every drop', async () => {
  const s = await stageFont(bytes), f = parseFont(bytes)
  const all = kept(s)
  assert.equal(all.length, 928)
  const gone = Object.values(s.x).flatMap(flat)
  assert.equal(all.length + gone.length, GROUPS.flatMap(g => g.ranges).reduce((n, [a, b]) => n + b - a + 1, 0), 'every wanted codepoint is kept or excluded')
  for (const cp of all) {
    const gid = f.gidOf(cp)
    assert.ok(gid > 0, 'kept U+' + cp.toString(16) + ' is in the cmap')
    assert.equal(f.advanceOf(gid), 600)
    assert.ok(!f.blank(gid))
  }
  for (const cp of flat(s.x.missing)) assert.equal(f.has(cp), false, 'missing U+' + cp.toString(16))
  // Evidence, matched against fontTools on the same file: these are real holes in the font.
  assert.equal(group(s, 'braille').length, 0, 'v2.304 Bold has no Braille')
  assert.equal(group(s, 'greek').length, 79, 'Greek Extended (1F00-1FFF) is absent')
  for (const cp of [0x0400, 0x04FF, 0x1E86, 0x0370, 0x03FF, 0x2800, 0x28FF, 0x1F00]) assert.ok(gone.includes(cp), cp.toString(16))
  for (const cp of [0x00E9, 0x0416, 0x03A9, 0x2192, 0x2211, 0x2588, 0x2500, 0x25B2, 0x0152]) assert.ok(all.includes(cp), cp.toString(16))
  assert.deepEqual(flat(s.x.invisible), [0xAD])
  // Compact: staged JSON stays small enough to inline.
  assert.ok(JSON.stringify(s).length < 6000, String(JSON.stringify(s).length))
  // Deterministic.
  assert.equal(stageGlyphs(bytes, {sha256: FONT_SHA256}).key, s.key)
})

test('ids: ASCII 110 untouched, extended ids start at 110 in ascending codepoint order', async () => {
  const set = expand(await stageFont(bytes))
  assert.equal(CORE_IDS, 110); assert.equal(EXT_BASE, 110)
  assert.equal(set.cps[0], 0xA1)
  assert.equal(set.idOf(0xA1), 110)
  assert.equal(set.idOf(0x41), -1, 'ASCII is never an extended glyph')
  assert.equal(set.idOf(0x4E00), -1)
  for (let i = 1; i < set.count; i++) assert.ok(set.cps[i] > set.cps[i - 1])
  assert.equal(set.cpOf(set.idOf(0x2588)), 0x2588)
  assert.ok(set.count <= MAX_GLYPHS)
  assert.equal(set.tile[set.idOf(0x2588) - EXT_BASE], 1)
  assert.equal(set.tile[set.idOf(0x00E9) - EXT_BASE], 0)
})

test('malformed staged data is refused before it reaches a renderer', async () => {
  const good = await stageFont(bytes), ok = patch => expand({...good, g: [{n: 'x', fit: 'text', r: [0xA1, 0xA5], ...patch}]})
  ok({})
  assert.throws(() => expand(null), /Unknown/)
  assert.throws(() => expand({...good, v: 2}), /Unknown/)
  assert.throws(() => ok({r: [0xA1]}), /Bad ranges/)
  assert.throws(() => ok({r: [0xA5, 0xA1]}), /Bad range/)
  assert.throws(() => ok({r: [0x41, 0x5A]}), /ASCII/)
  assert.throws(() => ok({r: [0xD800, 0xD801]}), /Surrogates/)
  assert.throws(() => ok({r: [0x1F600, 0x1F601]}), /Bad range/)
  assert.throws(() => ok({fit: 'wide'}), /fit/)
  assert.throws(() => ok({r: [0xA1, 0xA3, 0xA2, 0xA4]}), /Duplicate/)
  assert.throws(() => expand({...good, g: [{n: 'x', fit: 'text', r: [0x100, 0x100 + MAX_GLYPHS]}]}), RangeError)
})

test('six regions: empty, solid, bars, diagonal, validation (same arithmetic as shape.mts)', () => {
  const w = 22, h = 34, make = f => Array.from({length: w * h}, (_, i) => f(i % w, Math.floor(i / w)) ? 1 : 0)
  const near = (a, b) => a.every((v, i) => Math.abs(v - b[i]) < 1e-9)
  assert.ok(near(six(w, h, make(() => 0)), [0, 0, 0, 0, 0, 0]))
  assert.ok(near(six(w, h, make(() => 1)), [1, 1, 1, 1, 1, 1]))
  assert.ok(near(six(w, h, make((x, y) => y < 17)), [1, 1, 0.5, 0.5, 0, 0]))        // upper half block
  assert.ok(near(six(w, h, make(x => x >= 11)), [0, 1, 0, 1, 0, 1]))                // right half block
  const d = six(w, h, make((x, y) => x / w > y / h)) // upper-right triangle
  assert.ok(d[1] > d[0] && d[1] > d[2] && d[4] < d[1] && d[5] < d[3])
  assert.throws(() => six(2, 2, [0, 0, 0]), RangeError)
  assert.throws(() => six(1, 1, [1.5]), RangeError)
  assert.throws(() => six(1, 1, [NaN]), RangeError)
  assert.ok(near(six(1, 1, [255], 255), [1, 1, 1, 1, 1, 1]))
})

test('six() matches City shape.mts on random cells when Node can load the .mts', async t => {
  let shape
  try { shape = await import('../shape.mts') } catch (e) { t.skip('cannot load shape.mts: ' + e.message); return }
  let seed = 7; const rnd = () => (seed = (Math.imul(seed, 1103515245) + 12345) >>> 0) / 2 ** 32
  for (const [w, h] of [[22, 34], [5, 7], [1, 1], [2, 3]]) {
    const cell = Array.from({length: w * h}, rnd)
    assert.deepEqual(Array.from(six(w, h, cell)), Array.from(shape.six(w, h, cell)))
  }
})

// ------------------------------------------------------------------ real browser: font pixels, ink, cache, missing glyphs

let browser, page, failures = [], requests = []
before(async () => {
  try {
    browser = await cityRequire('playwright').chromium.launch({channel: 'chrome', args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions']})
  } catch (e) { console.log('Browser half skipped:', e.message.split('\n')[0]); return }
  page = await browser.newPage({offline: true, serviceWorkers: 'block'})
  page.on('pageerror', e => failures.push(e.message))
  await page.route('**/*', route => {
    const url = route.request().url()
    requests.push(url)
    if (url === 'http://glyphs.local/') return route.fulfill({contentType: 'text/html', body: `<!doctype html><style>@font-face{font-family:JetBrains;src:url(data:font/ttf;base64,${bytes.toString('base64')}) format('truetype');font-weight:100 900}</style><body>x`})
    if (url === 'http://glyphs.local/glyphs.mjs') return route.fulfill({contentType: 'text/javascript', body: readFileSync(gluph)})
    return route.abort()
  })
  await page.goto('http://glyphs.local/')
  await page.evaluate(async () => { window.G = await import('http://glyphs.local/glyphs.mjs') })
})
after(async () => {
  await browser?.close()
  assert.deepEqual(failures, [])
  assert.deepEqual(requests.filter(u => !u.startsWith('http://glyphs.local/')), [], 'no network request left the page')
})
const live = fn => async t => { if (!page) return t.skip('no local Chrome'); await fn(t) }

test('browser: same method reproduces City ASCII ink (calibration), then extended ink is real', live(async () => {
  const atlas = JSON.parse(readFileSync(CITY + '/src/renderer/atlas.json'))
  const r = await page.evaluate(async staged => {
    const {measurer, expand} = G
    await document.fonts.load('bold 36px JetBrains', 'A')
    const m = measurer({font: staged.font})
    const out = {}
    for (const ch of '@#HAgjQ.-%_') { const v = m.measure(ch.codePointAt(0), 'text'); out[ch] = [v.coverage, v.px, Array.from(v.six)] }
    return out
  }, await stageFont(bytes))
  let worst = 0
  for (const [ch, [cov, px]] of Object.entries(r)) {
    const want = atlas.literalCoverage[ch.charCodeAt(0) - 32]
    worst = Math.max(worst, Math.abs(cov - want))
    assert.ok(px >= 19 && px <= 36)
  }
  // Canvas and PIL anti-alias differently, so near, not identical; both use the same box and baseline.
  assert.ok(worst < 0.03, 'worst City coverage error ' + worst.toFixed(4))
  console.log('calibration: worst |coverage - City| over 11 ASCII glyphs =', worst.toFixed(4))
}))

test('browser: measured atlas for all 928 present glyphs, cached, in bounds, ids stable', live(async () => {
  const staged = await stageFont(bytes)
  const r = await page.evaluate(async staged => {
    const t0 = performance.now()
    const a = await G.measureGlyphs(staged)
    const first = performance.now() - t0
    const again = await G.measureGlyphs(staged)
    const px = (cp) => { const l = a.lookup(cp); return l && {id: l.id, coverage: l.coverage, six: Array.from(l.six)} }
    const g = a.canvas.getContext('2d').getImageData(0, 0, a.canvas.width, a.canvas.height).data
    // round trip: re-derive ink from the cached canvas pixels for a few glyphs and compare with the table
    const re = cp => {
      const l = a.lookup(cp), rc = a.rect(l.id), s = []
      for (let y = 0; y < rc.h; y++) for (let x = 0; x < rc.w; x++) s.push(g[4 * ((rc.y + y) * a.canvas.width + rc.x + x)])
      return Array.from(G.six(rc.w, rc.h, s, 255))
    }
    return {first, same: a === again, count: a.count, ok: Array.from(a.ok).reduce((n, v) => n + v, 0), rejected: a.rejected, complete: a.complete,
      w: a.canvas.width, h: a.canvas.height, e: px(0x00E9), full: px(0x2588), top: px(0x2580), bar: px(0x2500), pipe: px(0x2502), omega: px(0x03A9), zhe: px(0x0416), arrow: px(0x2192),
      miss: a.lookup(0x2800), cjk: a.lookup(0x4E00), ascii: a.lookup(0x41), idE: a.idOf(0xE9), re: [re(0x2588), re(0x00E9), re(0x2500)]}
  }, staged)
  assert.equal(r.complete, true); assert.equal(r.count, 928); assert.deepEqual(r.rejected, []); assert.equal(r.ok, 928)
  assert.ok(r.same, 'second call returns the cached atlas')
  assert.ok(r.w <= 4096 && r.h <= 4096, r.w + 'x' + r.h)
  console.log('atlas', r.w + 'x' + r.h, 'px, first measure', r.first.toFixed(0), 'ms')
  assert.ok(r.first < 8000)
  assert.equal(r.idE, expand(staged).idOf(0xE9))
  // full block fills the cell, upper half block fills the top two rows and half the middle
  assert.ok(r.full.coverage > 0.97 && r.full.six.every(v => v > 0.95), JSON.stringify(r.full))
  const t = r.top.six; assert.ok(t[0] > 0.95 && t[1] > 0.95 && Math.abs(t[2] - 0.5) < 0.12 && t[4] < 0.05 && t[5] < 0.05, JSON.stringify(t))
  // box light horizontal: ink only in the middle band, symmetric left/right; vertical: symmetric top/bottom, left-right equal
  const b = r.bar.six; assert.ok(b[0] < 0.05 && b[4] < 0.05 && b[2] > 0.1 && Math.abs(b[2] - b[3]) < 0.02, JSON.stringify(b))
  const p = r.pipe.six; assert.ok(p[0] > 0.1 && Math.abs(p[0] - p[4]) < 0.05 && Math.abs(p[0] - p[1]) < 0.05, JSON.stringify(p))
  // letters have ink, an accent adds weight on top of e
  for (const g of [r.e, r.omega, r.zhe, r.arrow]) assert.ok(g.coverage > 0.05 && g.coverage < 0.6, JSON.stringify(g))
  assert.equal(r.miss, null, 'Braille is absent in the verified font'); assert.equal(r.cjk, null); assert.equal(r.ascii, null)
  // atlas pixels round-trip to the table (8-bit quantisation only)
  for (const [i, cp] of [[0, 0x2588], [1, 0x00E9], [2, 0x2500]]) {
    const want = {0x2588: r.full, 0x00E9: r.e, 0x2500: r.bar}[cp].six
    r.re[i].forEach((v, k) => assert.ok(Math.abs(v - want[k]) < 0.01, cp.toString(16) + ' region ' + k))
  }
}))

test('browser: a codepoint the font lacks is rejected, not measured; time bound, abort and size limits are honoured', live(async () => {
  const staged = await stageFont(bytes)
  const r = await page.evaluate(async staged => {
    const m = G.measurer({font: staged.font})
    const cjk = m.measure(0x4E00, 'text'), braille = m.measure(0x28FF, 'tile'), face = m.measure(0x00E9, 'text')
    // Ask the atlas to measure codepoints the font lacks: they stay rejected with their id kept, and the rest still work.
    const lacking = {v: 1, key: 'lacking', font: staged.font, g: [{n: 'x', fit: 'text', r: [0x4E00, 0x4E01, 0xE9, 0xE9]}]}
    const a = await G.measureGlyphs(lacking, {family: 'JetBrains'})
    const limited = await G.measureGlyphs({...staged, key: 'limited'}, {maxMs: 0})
    const again = await G.measureGlyphs({...staged, key: 'limited'}, {maxMs: 0})
    const aborted = new AbortController(); aborted.abort()
    const err = await G.measureGlyphs({...staged, key: 'aborted'}, {signal: aborted.signal}).then(() => null, e => e.message)
    const wide = await G.measureGlyphs({...staged, key: 'cols'}, {cols: 4096}).then(() => null, e => e.message)
    return {cjk, braille, face: face.reason ?? 'ok', rej: a.rejected, ok: Array.from(a.ok), ids: [a.idOf(0x4E00), a.idOf(0xE9)],
      limited: {complete: limited.complete, ok: Array.from(limited.ok).filter(Boolean).length, again: limited === again}, err, wide}
  }, staged)
  assert.equal(r.cjk.reason, 'width'); assert.equal(r.braille.reason, 'width'); assert.equal(r.face, 'ok')
  assert.deepEqual(r.rej, [[0x4E00, 'width'], [0x4E01, 'width']])
  assert.deepEqual(r.ok, [1, 0, 0]); assert.deepEqual(r.ids, [111, 110]) // ascending codepoint: U+E9 is index 0
  assert.equal(r.limited.complete, false); assert.equal(r.limited.ok, 0); assert.equal(r.limited.again, false, 'an incomplete atlas is not cached')
  assert.match(r.err, /aborted/); assert.match(r.wide, /4096/)
}))
