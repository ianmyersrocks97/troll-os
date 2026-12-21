// H1b browser evidence: DESKTOP CHROME ONLY (software WebGL2 via SwiftShader). WebKitGTK and KVM are NOT_RUN.
// Page runs under the exact CSP string of the kiosk bundle (shell.html). A null face texture fails
// even when geometry passes; so does any CSP violation, console error or network request.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {mkdirSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {join, resolve} from 'node:path'
import {inflateSync} from 'node:zlib'
import {after, before, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {chunkSource} from './chunks.mjs'
import {buildHarness, KIOSK_CSP} from './h1b-harness.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('h1b.browser.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, {timeout: 120_000}, (...a) => { ran++; return fn(...a) })

const dir = resolve(process.env.HG_H1B_DIR || join(process.env.TEMP || 'D:/hive-work/focus21-briefs/w4/tmp', `h1b-${process.pid}`))
const {chromium} = cityRequire('playwright')
let context

before(async () => {
  mkdirSync(join(dir, 'profile'), {recursive: true})
  writeFileSync(join(dir, 'h1b.html'), await buildHarness())
  context = await chromium.launchPersistentContext(join(dir, 'profile'), {
    channel: 'chrome', args: ['--disable-background-networking', '--disable-extensions', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
    offline: true, serviceWorkers: 'block', viewport: {width: 640, height: 480},
  })
})
after(async () => { await context?.close(); rmSync(dir, {recursive: true, force: true}) })

const bytesOf = name => { const b = readFileSync(new URL(name, import.meta.url)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length) }
async function chunks(bytes, size = 24 * 1024) { const out = []; for await (const c of chunkSource(bytes, size)) out.push(c); return out }

// ---- known signature: decode the embedded face PNG in Node (RGBA/RGB 8-bit, no interlace)
function facePng(bytes) {
  const v = new DataView(bytes), n = v.getUint32(12, true), bin = 20 + n
  const spec = JSON.parse(new TextDecoder().decode(new Uint8Array(bytes, 20, n)))
  const bv = spec.bufferViews[spec.images[0].bufferView]
  return Buffer.from(bytes, bin + 8 + bv.byteOffset, bv.byteLength)
}
function decodePng(png) {
  let at = 8, w, h, type, idat = []
  while (at < png.length) {
    const len = png.readUInt32BE(at), tag = png.toString('ascii', at + 4, at + 8), body = png.subarray(at + 8, at + 8 + len)
    if (tag === 'IHDR') { w = body.readUInt32BE(0); h = body.readUInt32BE(4); type = body[9]; assert.equal(body[8], 8); assert.equal(body[12], 0) }
    if (tag === 'IDAT') idat.push(body)
    at += 12 + len
  }
  const bpp = {2: 3, 6: 4}[type]
  assert.ok(bpp, 'PNG colour type ' + type)
  const raw = inflateSync(Buffer.concat(idat)), stride = w * bpp, out = Buffer.alloc(h * stride)
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], line = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1))
    for (let x = 0; x < stride; x++) {
      const a = x >= bpp ? out[y * stride + x - bpp] : 0, b = y ? out[(y - 1) * stride + x] : 0, c = x >= bpp && y ? out[(y - 1) * stride + x - bpp] : 0
      const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c)
      const pred = [0, a, b, (a + b) >> 1, pa <= pb && pa <= pc ? a : pb <= pc ? b : c][f]
      out[y * stride + x] = (line[x] + pred) & 255
    }
  }
  const rgba = Buffer.alloc(w * h * 4)
  for (let i = 0; i < w * h; i++) { for (let k = 0; k < 3; k++) rgba[i * 4 + k] = out[i * bpp + k]; rgba[i * 4 + 3] = bpp === 4 ? out[i * 4 + 3] : 255 }
  return {w, h, rgba}
}
const POINTS = n => [[1, 1], [n >> 1, n >> 1], [n >> 2, n >> 1], [(3 * n) >> 2, (3 * n) >> 2], [n >> 1, n >> 3], [n - 2, n - 2], [n >> 3, (7 * n) >> 3]]
const SIGNATURE = {'poseidon-lean.glb': {px: 64, sha256: 'c2222fd1aae8835a4b57924182e8968f55fdf4196e2851367d5c596ab8a97498'}, 'poseidon.glb': {px: 128, sha256: 'e3b8df214b8910451b30c724542c0edbe0e34fb498653ed7b52f38eda8ecfa3e'}}   // sha256 of the Node-decoded RGBA face pixels

async function openPage(t) {
  const page = await context.newPage()
  const problems = []
  await page.addInitScript(() => { window.__csp = []; document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + e.blockedURI)) })
  page.on('request', r => { if (!r.url().startsWith('file:') && !r.url().startsWith('blob:') && !r.url().startsWith('data:')) problems.push('network request ' + r.url().slice(0, 60)) })
  page.on('console', m => { if (m.type() === 'error') problems.push('console: ' + m.text().slice(0, 150)) })
  page.on('pageerror', e => problems.push('pageerror: ' + e.message))
  await page.goto(pathToFileURL(join(dir, 'h1b.html')).href)
  await page.waitForFunction(() => document.title === 'h1b-ready')
  page.problems = problems
  let csp = null
  const close = page.close.bind(page)
  page.close = async () => { if (!page.isClosed()) { csp = await page.evaluate(() => window.__csp); await close() } }
  t.after(async () => {
    await page.close()
    assert.deepEqual([...problems, ...(csp ?? ['no CSP report'])], [], 'zero CSP errors / console errors / network requests')
  })
  return page
}
const start = (page, cs) => page.evaluate(([c]) => window.h1b.start(c, [320, 240]), [cs])
const texels = (page, n) => page.evaluate(p => window.h1b.slice.readFaceTexels(p), POINTS(n))
const state = page => page.evaluate(() => {
  const s = window.h1b.slice, map = s?.face?.material?.map
  return {path: s.path, canvases: [...document.querySelectorAll('#host canvas')].map(c => c.dataset.path), hostPath: document.getElementById('host').dataset.path,
    map: Boolean(map), image: map ? [map.image.naturalWidth, map.image.naturalHeight] : null,
    uploaded: Boolean(map && s.renderer && s.renderer.properties.get(map).__webglTexture)}
})
function expected(name) {
  const bytes = bytesOf(name), {w, h, rgba} = decodePng(facePng(bytes))
  assert.equal(w, SIGNATURE[name].px)
  return {px: w, sha256: createHash('sha256').update(rgba).digest('hex'),
    texels: POINTS(w).map(([x, y]) => Array.from(rgba.subarray((y * w + x) * 4, (y * w + x) * 4 + 3)))}
}
function sameTexels(got, want) {
  assert.ok(got, 'GPU readback exists')
  got.forEach((px, i) => px.slice(0, 3).forEach((c, k) => assert.ok(Math.abs(c - want[i][k]) <= 3, `texel ${i} ch ${k}: gpu ${c} vs png ${want[i][k]}`)))
  assert.ok(new Set(want.map(String)).size > 2, 'signature is not a flat colour')
}

for (const name of ['poseidon-lean.glb', 'poseidon.glb']) {
  check(`face texture is real on first render and after context loss/restore (${name}, desktop Chrome)`, async t => {
    const want = expected(name)
    assert.equal(want.sha256, SIGNATURE[name].sha256, 'decoded face pixels match the pinned signature')
    const page = await openPage(t)
    const res = await start(page, await chunks(bytesOf(name)))
    assert.deepEqual([res.path, res.source], ['webgl2', 'pack'])
    let s = await state(page)
    assert.deepEqual([s.canvases, s.hostPath, s.map, s.image, s.uploaded], [['webgl2'], 'webgl2', true, [want.px, want.px], true])
    sameTexels(await texels(page, want.px), want.texels)
    const lit = await page.evaluate(() => {   // the whole god is drawn, not just the quad
      const sl = window.h1b.slice; sl.render()
      const gl = sl.renderer.getContext(), px = new Uint8Array(320 * 240 * 4)
      gl.readPixels(0, 0, 320, 240, gl.RGBA, gl.UNSIGNED_BYTE, px)
      let diff = 0; for (let i = 0; i < px.length; i += 4) if (Math.abs(px[i] - 0x10) + Math.abs(px[i + 1] - 0x20) + Math.abs(px[i + 2] - 0x30) > 24) diff++
      return diff
    })
    assert.ok(lit > 2000, `god geometry drawn (${lit} non-clear pixels)`)
    // forced loss
    await page.evaluate(() => { const e = window.h1b.slice.glCanvas.getContext('webgl2').getExtension('WEBGL_lose_context'); window.__lose = e; e.loseContext() })
    await page.waitForFunction(() => window.h1b.slice.path === 'canvas2d')
    s = await state(page)
    assert.deepEqual([s.canvases, s.hostPath, s.map], [['canvas2d'], 'canvas2d', true], 'one active path while lost; face map retained')
    const flat = await page.evaluate(() => { const c = document.querySelector('#host canvas'); const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (Math.abs(d[i] - 0x10) > 24) n++; return n })
    assert.ok(flat > 2000, 'canvas2d fallback shows the face image')
    await page.evaluate(() => window.__lose.restoreContext())
    await page.waitForFunction(() => window.h1b.slice.path === 'webgl2')
    s = await state(page)
    assert.deepEqual([s.canvases, s.hostPath, s.map, s.image, s.uploaded], [['webgl2'], 'webgl2', true, [want.px, want.px], true], 're-uploaded after restore')
    sameTexels(await texels(page, want.px), want.texels)
    const gpu = await page.evaluate(() => ({logs: window.h1b.logs, used: window.h1b.slice.gpu.used}))
    assert.equal(gpu.used, false)
    assert.ok(gpu.logs.some(l => /webgpu probe: navigator\.gpu (present|absent); render path stays webgl2/.test(l)))
    assert.ok(gpu.logs.includes('webgl context lost: canvas2d fallback') && gpu.logs.includes('webgl context restored'))
  })
}

check('dispose force-loses the WebGL context exactly once, is safe twice, and replacements do not grow the live-context count', async t => {
  const page = await openPage(t)
  const cs = await chunks(bytesOf('poseidon-lean.glb'))
  const r = await page.evaluate(async c => {
    const h = window.h1b, ctxs = [], losses = []
    for (let i = 0; i < 6; i++) {
      if (h.slice) h.slice.dispose()                                    // replacement: the previous slice goes first
      await h.start(c, [320, 240])
      const gl = h.slice.renderer.getContext(), ext = gl.getExtension('WEBGL_lose_context'), n = losses.length
      losses.push(0); const real = ext.loseContext.bind(ext); ext.loseContext = () => { losses[n]++; return real() }
      ctxs.push(gl)
    }
    const live = () => ctxs.filter(g => !g.isContextLost()).length
    const liveAfterCycles = live(), last = h.slice
    const logsBefore = h.logs.length
    last.dispose(); last.dispose()                                      // second call must be a no-op
    await new Promise(r => setTimeout(r, 100))                           // let any async contextlost event fire
    return {liveAfterCycles, liveAfterDispose: live(), losses, renderer: last.renderer, hosted: document.querySelectorAll('#host canvas').length,
      newLogs: h.logs.slice(logsBefore).filter(l => /context (lost|restored)/.test(l)), renderNoop: (last.render(), document.querySelectorAll('#host canvas').length)}
  }, cs)
  assert.equal(r.liveAfterCycles, 1, 'only the newest slice holds a live context after 6 offer/replace cycles')
  assert.equal(r.liveAfterDispose, 0, 'dispose loses the last context')
  assert.deepEqual(r.losses, [1, 1, 1, 1, 1, 1], 'forceContextLoss exactly once per slice, even with dispose called twice')
  assert.equal(r.renderer, null, 'renderer reference dropped')
  assert.deepEqual([r.hosted, r.renderNoop, r.newLogs], [0, 0, []], 'no canvas left in the host, render after dispose is a no-op, no spurious fallback log')
})

check('a missing, corrupt, incomplete or oversize pack falls back to the single canvas2d path', async t => {
  const lean = bytesOf('poseidon-lean.glb')
  const png = (() => { const v = new DataView(lean), n = v.getUint32(12, true), bin = 20 + n, spec = JSON.parse(new TextDecoder().decode(new Uint8Array(lean, 20, n))); return bin + 8 + spec.bufferViews[spec.images[0].bufferView].byteOffset })()
  const corrupt = lean.slice(0); new Uint8Array(corrupt).fill(0x5a, png + 60, png + 200)          // admits (magic intact), cannot decode
  const noMap = (() => { const v = new DataView(lean), n = v.getUint32(12, true), spec = JSON.parse(new TextDecoder().decode(new Uint8Array(lean, 20, n))); const out = lean.slice(0)
    const text = new TextDecoder().decode(new Uint8Array(lean, 20, n)).replace('"baseColorTexture"', '"baseColorTextuxe"'); new Uint8Array(out).set(new TextEncoder().encode(text), 20); return out })()
  const cases = {
    corrupt: await chunks(corrupt), noMap: await chunks(noMap), oversize: await chunks(new ArrayBuffer(4 * 1024 * 1024 + 4096)),
    incomplete: (await chunks(lean)).slice(0, 3), empty: [], notGlb: await chunks(new Uint8Array(500).buffer),
  }
  for (const [label, cs] of Object.entries(cases)) {
    const page = await openPage(t)
    const res = await start(page, cs)
    assert.deepEqual([label, res.path, res.source], [label, 'canvas2d', 'fallback'])
    assert.ok(res.reason, label + ' has a reason')
    const s = await page.evaluate(() => ({canvases: [...document.querySelectorAll('#host canvas')].map(c => c.dataset.path), face: Boolean(window.h1b.slice.face)}))
    assert.deepEqual([s.canvases, s.face], [['canvas2d'], false], label)
    await page.close()
  }
})

check('extras and face UV survive an export/reimport round trip (desktop Chrome)', async t => {
  for (const name of ['poseidon-lean.glb', 'poseidon.glb']) {
    const page = await openPage(t)
    const b64 = Buffer.from(bytesOf(name)).toString('base64')
    const r = await page.evaluate(async b64 => { const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0)); return window.h1b.roundTrip(bin.buffer) }, b64)
    assert.deepEqual(r.b.extras, r.a.extras)
    assert.ok(Object.keys(r.a.extras).length >= 15 && r.a.extras.crops && r.a.extras.visemes.length === 6)
    assert.deepEqual(r.b.frontUV, r.a.frontUV)
    assert.deepEqual(r.b.uv, r.a.uv)
    assert.ok(r.a.uv.length > 100)
    assert.deepEqual(r.b.texture, r.a.texture)
    assert.equal(r.reAdmitted.ok, true, 'the reimported pack passes admission again')
    assert.equal(r.clips[1], r.clips[0])
    await page.close()
  }
})

check('negative controls: a null face texture and a CSP violation are both caught by this gate', async t => {
  const page = await openPage(t)
  await start(page, await chunks(bytesOf('poseidon-lean.glb')))
  const want = expected('poseidon-lean.glb')
  sameTexels(await texels(page, want.px), want.texels)                    // control passes while the texture is real
  await page.evaluate(() => { window.h1b.slice.face.material.map = null })
  const s = await state(page)
  assert.equal(s.map, false, 'state() reports the null texture')
  assert.equal(await page.evaluate(p => window.h1b.slice.readFaceTexels(p), POINTS(want.px)), null)
  assert.throws(() => sameTexels(null, want.texels), /GPU readback exists/)
  const wrong = want.texels.map(p => p.map(c => 255 - c))
  assert.throws(() => sameTexels(wrong, want.texels), /texel/)             // wrong pixels fail
  await page.evaluate(() => { new Image().src = 'https://example.invalid/x.png'; fetch('https://example.invalid/y').catch(() => {}) })
  await page.waitForFunction(() => window.__csp.length >= 2)
  const seen = await page.evaluate(() => window.__csp.splice(0))
  assert.ok(seen.some(v => v.startsWith('img-src')) && seen.some(v => v.startsWith('connect-src') || v.startsWith('default-src')), seen.join(','))
  assert.ok(page.problems.length >= 1, 'console/network reporters saw it')
  page.problems.length = 0                                                // consumed by this control only
})
check('the page CSP is the kiosk bundle CSP (fetch and external images blocked)', () => {
  const bundle = readFileSync(new URL('../HexGenieOS.html', import.meta.url), 'utf8')
  assert.ok(bundle.includes('content="' + KIOSK_CSP + '"'), 'HexGenieOS.html carries the same CSP string')
  assert.match(KIOSK_CSP, /default-src 'none'/)
  assert.match(KIOSK_CSP, /img-src data: blob:/)
  assert.doesNotMatch(KIOSK_CSP, /connect-src/)
})
