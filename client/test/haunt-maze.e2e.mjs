// Browser E2E + 10-Cycle WebGL Memory Leak Test for the Procedural Round-Evolving Maze.
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {inflateSync} from 'node:zlib'
import {cityRequire, pinned} from '../../scaffold/interface/grid05a/build.mjs'

function decodePngVariance(buf) {
  let pos = 8, width = 0, height = 0, colorType = 2
  const idat = []
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos)
    const type = buf.toString('ascii', pos + 4, pos + 8)
    const data = buf.subarray(pos + 8, pos + 8 + len)
    if (type === 'IHDR') { width = data.readUInt32BE(0); height = data.readUInt32BE(4); colorType = data[9] }
    else if (type === 'IDAT') idat.push(data)
    else if (type === 'IEND') break
    pos += 12 + len
  }
  const bpp = colorType === 6 ? 4 : colorType === 2 ? 3 : 1
  const raw = inflateSync(Buffer.concat(idat))
  const stride = width * bpp
  const prev = new Uint8Array(stride), cur = new Uint8Array(stride)
  const paeth = (a, b, c) => {
    const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c)
    return (pa <= pb && pa <= pc) ? a : (pb <= pc ? b : c)
  }
  let sum = 0, sum2 = 0, n = 0, off = 0
  for (let y = 0; y < height; y++) {
    const f = raw[off++]
    for (let x = 0; x < stride; x++) {
      const byte = raw[off++]
      const a = x >= bpp ? cur[x - bpp] : 0
      const b = prev[x]
      const c = x >= bpp ? prev[x - bpp] : 0
      let v = byte
      if (f === 1) v = (byte + a) & 255
      else if (f === 2) v = (byte + b) & 255
      else if (f === 3) v = (byte + ((a + b) >> 1)) & 255
      else if (f === 4) v = (byte + paeth(a, b, c)) & 255
      cur[x] = v
    }
    if (y % 2 === 0) {
      for (let x = 0; x < width; x += 2) {
        const i = x * bpp
        const l = 0.299 * cur[i] + 0.587 * (bpp >= 3 ? cur[i + 1] : cur[i]) + 0.114 * (bpp >= 3 ? cur[i + 2] : cur[i])
        sum += l; sum2 += l * l; n++
      }
    }
    prev.set(cur)
  }
  const mean = n ? sum / n : 0
  return n ? (sum2 / n - mean * mean) : 0
}

pinned('package-lock.json')
const url = pathToFileURL(resolve(import.meta.dirname, '../WorldTree.local.html'))
url.searchParams.set('sandbox', '1')
url.hash = 'dev'

const browser = await cityRequire('playwright').chromium.launch({
  channel: 'chrome',
  args: [
    '--disable-background-networking',
    '--disable-extensions',
    '--use-angle=d3d11',
    '--enable-gpu',
    '--ignore-gpu-blocklist',
  ],
})

const errors = []
try {
  const page = await browser.newPage({offline: true, viewport: {width: 1280, height: 720}, permissions: []})
  page.on('pageerror', e => { console.error('PAGEERROR:', e.message); errors.push('pageerror: ' + e.message) })
  page.on('console', m => { if (m.type() === 'error') { console.error('CONSOLE:', m.text()); errors.push('console: ' + m.text()) } })

  await page.goto(url.href, {waitUntil: 'domcontentloaded'})
  await page.waitForFunction(() => globalThis.ready === true || globalThis.failed === true, {timeout: 30000})
  await page.evaluate(() => {
    localStorage.removeItem('hg-haunt-basement-intro-seen')
    globalThis.dev.enterBasement('starter-home')
  })
  await page.waitForSelector('.hh-cine-overlay', {state: 'visible', timeout: 10000})
  await page.getByRole('button', {name: 'Skip Intro (Esc)'}).click()
  await page.waitForSelector('.hh-hud', {state: 'visible', timeout: 10000})

  // Verify window.hauntDebug exists
  const apiKeys = await page.evaluate(() => Object.keys(globalThis.hauntDebug || {}))
  assert.ok(apiKeys.includes('advanceRound') && apiKeys.includes('toggleMinimap') && apiKeys.includes('runRebuildCycle'), `Missing hauntDebug API: ${apiKeys}`)

  // Wait for warm GPU frames AND any async boss GLB parse before recording baseline memory
  await page.waitForTimeout(2200)
  const waitFrames = async n => page.evaluate(count => new Promise(resolve => {
    let i = 0; const step = () => (++i >= count ? resolve() : requestAnimationFrame(step)); requestAnimationFrame(step)
  }), n)
  await waitFrames(25)
  // Warm up 6 rebuild cycles to max escalation (R7: radius 5, 4 doors, 3 objectives, 44-52 cells)
  // and wait for any async boss GLB upload so baseline captures steady-state GPU memory
  await page.evaluate(() => {
    for (let i = 0; i < 6; i++) globalThis.hauntDebug.runRebuildCycle()
  })
  await waitFrames(20)
  await page.waitForFunction(() => {
    const m = globalThis.dev.basementScene.getMonsterInfo()
    return !m.visible || Boolean(globalThis.dev.basementScene.scene.children.some(c => c.userData?.rigged))
  }, {timeout: 10000}).catch(() => {})
  await waitFrames(10)

  const baseline = await page.evaluate(() => {
    const m = globalThis.dev.stage.renderer.info.memory
    return {geometries: m.geometries, textures: m.textures}
  })

  // 10 consecutive ACTIVE_ROUND -> EXTRACTION_RETURN -> INTERMISSION rebuild cycles
  const memHistory = []
  for (let i = 0; i < 10; i++) {
    const info = await page.evaluate(() => {
      globalThis.hauntDebug.runRebuildCycle()
      const m = globalThis.dev.stage.renderer.info.memory
      const st = globalThis.hauntDebug.getMazeState()
      return {roundIndex: st.roundIndex, outerCells: st.outerCellCount, ok: st.connectivityOk, geometries: m.geometries, textures: m.textures}
    })
    assert.equal(info.ok, true, `Cycle ${i + 1} connectivity failed`)
    await waitFrames(4)
    memHistory.push(info)
  }

  const afterMem = await page.evaluate(() => {
    const m = globalThis.dev.stage.renderer.info.memory
    return {geometries: m.geometries, textures: m.textures}
  })
  assert.equal(afterMem.geometries, baseline.geometries, `Geometry leak detected: baseline=${baseline.geometries} after=${afterMem.geometries} history=${JSON.stringify(memHistory.map(h => h.geometries))}`)
  assert.equal(afterMem.textures, baseline.textures, `Texture leak detected: baseline=${baseline.textures} after=${afterMem.textures} history=${JSON.stringify(memHistory.map(h => h.textures))}`)

  // Test window.hauntDebug.advanceRound() opens minimap and mutates topology
  const adv = await page.evaluate(() => globalThis.hauntDebug.advanceRound())
  assert.equal(adv.roundIndex, 18)
  assert.equal(adv.hubState, 'INTERMISSION')
  await page.waitForSelector('.hh-minimap', {state: 'visible', timeout: 5000})
  await page.waitForTimeout(200)
  const mapPng = await page.locator('.hh-minimap').screenshot()
  const mapVar = decodePngVariance(mapPng)
  assert.ok(mapVar > 200, `Minimap appears blank/flat (variance=${mapVar.toFixed(1)})`)

  assert.deepEqual(errors, [], `Console/page errors:\n${errors.join('\n')}`)
  console.log('HAUNT MAZE E2E + MEMORY LEAK PASSED:', {
    baseline,
    afterMem,
    finalRound: adv.roundIndex,
    finalOuterCells: adv.outerCellCount,
    mutations: adv.mutations,
    minimapVariance: Math.round(mapVar),
    errors: 0,
  })
} finally {
  await browser.close()
}
