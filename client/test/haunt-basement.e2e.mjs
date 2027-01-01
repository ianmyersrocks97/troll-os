// Browser E2E smoke test for the Horror Haunt Basement on built WorldTree.local.html?sandbox=1#dev
// Verifies: starter home hatch, Trolley 3-beat cinematic, real 3D Hanging ID Card canvas,
// solo roguelite run, REC HUD, Visual Playtest Lab (F8) preset switching + KidMode + ALL-STOP,
// run reset inside basement, exit back to starter home, and zero console/page/CSP errors.
import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {inflateSync} from 'node:zlib'
import {cityRequire, pinned} from '../../scaffold/interface/grid05a/build.mjs'

function decodePngStats(buf) {
  let pos = 8
  let width = 0, height = 0, colorType = 2
  const idat = []
  while (pos < buf.length) {
    const len = buf.readUInt32BE(pos)
    const type = buf.toString('ascii', pos + 4, pos + 8)
    const data = buf.subarray(pos + 8, pos + 8 + len)
    if (type === 'IHDR') {
      width = data.readUInt32BE(0)
      height = data.readUInt32BE(4)
      colorType = data[9]
    } else if (type === 'IDAT') {
      idat.push(data)
    } else if (type === 'IEND') {
      break
    }
    pos += 12 + len
  }
  const bpp = colorType === 6 ? 4 : colorType === 2 ? 3 : 1
  const raw = inflateSync(Buffer.concat(idat))
  const stride = width * bpp
  const prev = new Uint8Array(stride)
  const cur = new Uint8Array(stride)
  const paeth = (a, b, c) => {
    const p = a + b - c
    const pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c)
    return (pa <= pb && pa <= pc) ? a : (pb <= pc ? b : c)
  }
  let sum = 0, sum2 = 0, n = 0
  let off = 0
  for (let y = 0; y < height; y++) {
    const filter = raw[off++]
    for (let x = 0; x < stride; x++) {
      const byte = raw[off++]
      const a = x >= bpp ? cur[x - bpp] : 0
      const b = prev[x]
      const c = x >= bpp ? prev[x - bpp] : 0
      let v = byte
      if (filter === 1) v = (byte + a) & 255
      else if (filter === 2) v = (byte + b) & 255
      else if (filter === 3) v = (byte + ((a + b) >> 1)) & 255
      else if (filter === 4) v = (byte + paeth(a, b, c)) & 255
      cur[x] = v
    }
    if (y % 4 === 0) {
      for (let x = 0; x < width; x += 4) {
        const i = x * bpp
        const r = cur[i], g = bpp >= 3 ? cur[i + 1] : r, bl = bpp >= 3 ? cur[i + 2] : r
        const lum = 0.299 * r + 0.587 * g + 0.114 * bl
        sum += lum; sum2 += lum * lum; n++
      }
    }
    prev.set(cur)
  }
  const mean = n ? sum / n : 0
  return {mean, meanNorm: mean / 255, variance: n ? (sum2 / n - mean * mean) : 0}
}

function decodePngPixels(buf) {
  let pos = 8
  let width = 0, height = 0, colorType = 2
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
  const out = new Uint8Array(height * stride)
  const paeth = (a, b, c) => {
    const p = a + b - c
    const pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c)
    return (pa <= pb && pa <= pc) ? a : (pb <= pc ? b : c)
  }
  let off = 0
  for (let y = 0; y < height; y++) {
    const filter = raw[off++]
    const row = y * stride
    const prev = (y - 1) * stride
    for (let x = 0; x < stride; x++) {
      const byte = raw[off++]
      const a = x >= bpp ? out[row + x - bpp] : 0
      const b = y > 0 ? out[prev + x] : 0
      const c = (y > 0 && x >= bpp) ? out[prev + x - bpp] : 0
      let v = byte
      if (filter === 1) v = (byte + a) & 255
      else if (filter === 2) v = (byte + b) & 255
      else if (filter === 3) v = (byte + ((a + b) >> 1)) & 255
      else if (filter === 4) v = (byte + paeth(a, b, c)) & 255
      out[row + x] = v
    }
  }
  return {width, height, bpp, data: out}
}

function countPngDiffPixels(bufA, bufB, threshold = 24) {
  const a = decodePngPixels(bufA), b = decodePngPixels(bufB)
  if (a.width !== b.width || a.height !== b.height || a.bpp !== b.bpp) return -1
  let changed = 0
  const len = a.width * a.height
  for (let i = 0; i < len; i++) {
    const p = i * a.bpp
    const d = Math.abs(a.data[p] - b.data[p]) + Math.abs(a.data[p + 1] - b.data[p + 1]) + Math.abs(a.data[p + 2] - b.data[p + 2])
    if (d > threshold) changed++
  }
  return changed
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
  page.on('pageerror', err => { console.error('PAGEERROR:', err.stack || err.message); errors.push('pageerror: ' + err.message) })
  page.on('console', msg => {
    if (msg.type() === 'error') { console.error('CONSOLE.ERROR:', msg.text()); errors.push('console.error: ' + msg.text()) }
  })

  await page.goto(url.href, {waitUntil: 'domcontentloaded'})
  await page.waitForFunction(() => globalThis.ready === true || globalThis.failed === true, {timeout: 30000})
  const boot = await page.evaluate(() => ({ready: Boolean(globalThis.ready), failed: Boolean(globalThis.failed), cover: document.getElementById('cover-line')?.textContent || ''}))
  assert.equal(boot.ready, true, `WorldTree failed to start: ${JSON.stringify(boot)} errors=${JSON.stringify(errors)}`)

  // 1. Starter home hatch exists in Sandbox
  const hatchIds = await page.evaluate(() => [...globalThis.dev.basementEntrances.keys()])
  assert.ok(hatchIds.includes('starter-home'), `Missing starter-home hatch: ${hatchIds}`)

  // 2. Enter basement -> Trolley 3-beat cinematic opens
  await page.evaluate(() => {
    localStorage.removeItem('hg-haunt-basement-intro-seen')
    globalThis.dev.enterBasement('starter-home')
  })
  await page.waitForSelector('.hh-cine-overlay', {state: 'visible', timeout: 10000})
  assert.equal(await page.evaluate(() => globalThis.dev.level), 'basement')
  assert.equal(await page.evaluate(() => globalThis.dev.trolleyCinematic.beat), 0)

  // H5: Pre-run ALL-STOP (F9) latches during Beat 0 AND persists across Begin Solo Run!
  await page.keyboard.press('F9')
  await page.waitForSelector('.hh-stop-banner', {state: 'visible', timeout: 5000})
  assert.equal(await page.evaluate(() => globalThis.dev.basementDirector.getState().allStopped), true)

  // Beat 0 -> Beat 1 (Rules)
  await page.getByRole('button', {name: 'Next'}).click()
  assert.equal(await page.evaluate(() => globalThis.dev.trolleyCinematic.beat), 1)

  // Beat 1 -> Beat 2 (Exact 3D Hanging ID Card)
  await page.getByRole('button', {name: 'Next'}).click()
  assert.equal(await page.evaluate(() => globalThis.dev.trolleyCinematic.beat), 2)
  await page.waitForSelector('.hh-badge-stage', {state: 'visible', timeout: 10000})
  await page.waitForFunction(() => {
    const s = globalThis.dev.trolleyCinematic.getBadgeViewer()?.getLoadStatus?.()
    return s && s.frontOk && s.backOk && s.maskOk && s.clipOk
  }, {timeout: 15000})
  await page.waitForTimeout(400)
  const badgeBox = await page.locator('.hh-badge-stage').boundingBox()
  assert.ok(badgeBox && badgeBox.width >= 300 && badgeBox.height >= 280, `Badge canvas too small for legible card: ${JSON.stringify(badgeBox)}`)

  // 1280x720 intro fit: Begin Solo Run button MUST be fully visible without scrolling
  const beginBox = await page.getByRole('button', {name: 'Begin Solo Run'}).boundingBox()
  assert.ok(beginBox && beginBox.y + beginBox.height <= 720, `Begin Solo Run cut off at 1280x720: ${JSON.stringify(beginBox)}`)

  // Round 4 #2: "As painted" hair color Natural vs Blue must visibly tint real scalp pixels with ZERO blue bleed onto cream background!
  await page.evaluate(() => {
    const v = globalThis.dev.trolleyCinematic.getBadgeViewer()
    v?.setPaused?.(true)
    v?.setCard({headIndex: 0, faceStyle: 0, hairColorIndex: 0})
  })
  await page.waitForTimeout(450)
  const paintedNatPng = await page.locator('.hh-badge-stage').screenshot()
  await page.evaluate(() => globalThis.dev.trolleyCinematic.getBadgeViewer()?.setCard({headIndex: 0, faceStyle: 0, hairColorIndex: 9}))
  await page.waitForTimeout(450)
  const paintedBluePng = await page.locator('.hh-badge-stage').screenshot()
  await page.evaluate(() => globalThis.dev.trolleyCinematic.getBadgeViewer()?.setPaused?.(false))
  const pA = decodePngPixels(paintedNatPng), pB = decodePngPixels(paintedBluePng)
  const isCream = (px, py, pxX) => {
    const i = (py * px.width + pxX) * px.bpp
    const r = px.data[i], g = px.data[i + 1], b = px.data[i + 2]
    return r > 170 && g > 170 && b > 155 && Math.abs(r - g) < 25 && Math.abs(r - b) < 35
  }
  let scalpBluePx = 0
  let minX = pA.width, maxX = -1, minY = pA.height, maxY = -1
  let creamSamples = 0
  let bgBlueBleed = 0
  const yStart = Math.round(pA.height * 0.15)
  const yEnd = Math.round(pA.height * 0.56)
  for (let y = yStart; y < yEnd; y++) {
    for (let x = 2; x < pA.width - 2; x++) {
      const i = (y * pA.width + x) * pA.bpp
      const blueShift = (pB.data[i + 2] - pA.data[i + 2]) - (pB.data[i] - pA.data[i])
      if (blueShift > 15) {
        scalpBluePx++
        if (x < minX) minX = x
        if (x > maxX) maxX = x
        if (y < minY) minY = y
        if (y > maxY) maxY = y
      }
      if (isCream(pA, y, x) && isCream(pA, y - 2, x) && isCream(pA, y + 2, x) && isCream(pA, y, x - 2) && isCream(pA, y, x + 2)) {
        creamSamples++
        if (blueShift > 15) bgBlueBleed++
      }
    }
  }
  const scalpW = maxX >= minX ? maxX - minX + 1 : 0
  const scalpH = maxY >= minY ? maxY - minY + 1 : 0
  assert.ok(scalpBluePx >= 150, `"As painted" Natural vs Blue changed too few scalp pixels (${scalpBluePx})`)
  assert.ok(scalpW <= 50 && scalpH <= 35, `"As painted" blue tint spread outside scalp (${scalpW}x${scalpH}, bbox ${minX}..${maxX},${minY}..${maxY})`)
  assert.ok(creamSamples >= 500, `Cream background sample count too low (${creamSamples})`)
  assert.equal(bgBlueBleed, 0, `"As painted" hair tint bled blue onto interior cream background (${bgBlueBleed} of ${creamSamples} sampled bg pixels)`)
  // Round 5 Blocking A: verify pixels below neck (torso & profession item) match between "As painted" Natural and Blue
  let lowerBodyChangedPx = 0
  const bodyY0 = Math.round(pA.height * 0.52)
  const bodyY1 = Math.round(pA.height * 0.56)
  const bodyX0 = Math.round(pA.width * 0.40)
  const bodyX1 = Math.round(pA.width * 0.60)
  for (let y = bodyY0; y < bodyY1; y++) {
    for (let x = bodyX0; x < bodyX1; x++) {
      const i = (y * pA.width + x) * pA.bpp
      const maxDelta = Math.max(
        Math.abs(pB.data[i] - pA.data[i]),
        Math.abs(pB.data[i + 1] - pA.data[i + 1]),
        Math.abs(pB.data[i + 2] - pA.data[i + 2]),
      )
      if (maxDelta > 12) lowerBodyChangedPx++
    }
  }
  assert.equal(lowerBodyChangedPx, 0, `"As painted" hair tint altered ${lowerBodyChangedPx} below-neck torso/profession pixels`)

  // Round 6: verify profession headgear pixels (P2, P18, P21, P33, P35 on head 30) are unchanged under Short/Long/Mohawk/Afro,
  // and hat/helmet professions (P18, P21, P33, P35) show ZERO blue hair poking above hatTopY!
  const headgearCheck = await page.evaluate(async () => {
    const v = globalThis.dev.trolleyCinematic.getBadgeViewer()
    v.setPaused(true)
    const sheet = v.frontCanvas
    if (!sheet) return {ok: false, reason: 'missing frontCanvas'}
    const ctx = sheet.getContext('2d', {willReadFrequently: true})
    const readTpl = id => {
      const b64 = document.getElementById(id)?.content?.textContent?.replace(/\s+/g, '')
      if (!b64) return null
      const bin = atob(b64)
      const u8 = new Uint8Array(bin.length)
      for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i)
      return u8
    }
    const fit = JSON.parse(new TextDecoder().decode(readTpl('haunt-cards-fit-json')))
    const WX = 212, WY = 530, WW = 1076, WH = 764
    const drawSize = WH, dx = WX + (WW - drawSize) / 2, dy = WY
    const maskCanvas = document.createElement('canvas')
    maskCanvas.width = WW; maskCanvas.height = WH
    const mctx = maskCanvas.getContext('2d', {willReadFrequently: true})
    const hatProfs = new Set([18, 21, 33, 35])
    const styles = [[1, 'Short'], [10, 'Long'], [12, 'Mohawk'], [5, 'Afro']]
    const failures = []
    for (const p of [2, 18, 21, 33, 35]) {
      const bytes = readTpl(`haunt-card-prof-${p}`)
      if (!bytes) { failures.push(`missing prof-${p}`); continue }
      const url = URL.createObjectURL(new Blob([bytes], {type: 'image/webp'}))
      const img = new Image()
      await new Promise(r => { img.onload = r; img.onerror = r; img.src = url })
      URL.revokeObjectURL(url)
      const hangs = fit?.hangs?.[p - 1] === 1
      const rise = hangs ? (fit?.rise?.[30] ?? 0) : 0
      mctx.clearRect(0, 0, WW, WH)
      mctx.drawImage(img, dx - WX, -rise * drawSize, drawSize, drawSize)
      const mask = mctx.getImageData(0, 0, WW, WH).data
      let hatTopY = WH
      if (hatProfs.has(p)) {
        const cx0 = Math.round(WW * 0.36), cx1 = Math.round(WW * 0.64)
        for (let y = 0; y < WH * 0.5 && hatTopY === WH; y++) {
          for (let x = cx0; x <= cx1; x++) {
            if (mask[(y * WW + x) * 4 + 3] > 200) { hatTopY = y; break }
          }
        }
      }
      v.setCard({beliefId: 'belief-1', professionId: `profession-${p}`, headIndex: 30, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
      await v.setPhoto('character')
      const base = ctx.getImageData(WX, WY, WW, WH).data
      for (const [si, sname] of styles) {
        v.setCard({beliefId: 'belief-1', professionId: `profession-${p}`, headIndex: 30, faceStyle: si, hairColorIndex: 9, photoId: 'character'})
        await v.setPhoto('character')
        const cur = ctx.getImageData(WX, WY, WW, WH).data
        let gearDiff = 0, abovePoke = 0, opaqueSamples = 0
        for (let y = 0; y < WH; y++) {
          const rowOff = y * WW * 4
          const insideBorder = y >= 1 && y < WH - 1
          for (let x = 0; x < WW; x++) {
            const i = rowOff + x * 4
            if (insideBorder && x >= 1 && x < WW - 1) {
              // 4-neighbor eroded alpha === 255 excludes 1-px WebP bilinear edge resampling while guarding all interior headgear pixels
              const isOpaque = mask[i + 3] === 255 &&
                mask[i - 4 + 3] === 255 &&
                mask[i + 4 + 3] === 255 &&
                mask[i - WW * 4 + 3] === 255 &&
                mask[i + WW * 4 + 3] === 255
              if (isOpaque) {
                opaqueSamples++
                if (Math.abs(cur[i] - base[i]) > 2 || Math.abs(cur[i + 1] - base[i + 1]) > 2 || Math.abs(cur[i + 2] - base[i + 2]) > 2) {
                  gearDiff++
                }
              }
            }
            if (hatProfs.has(p) && y < hatTopY - 1 && (cur[i + 2] - cur[i]) > 45) {
              abovePoke++
            }
          }
        }
        if (gearDiff > 0 || abovePoke > 0 || opaqueSamples < 500) {
          failures.push(`P${p} ${sname}: gearDiff=${gearDiff} abovePoke=${abovePoke} opaqueSamples=${opaqueSamples}`)
        }
      }
    }
    v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: 0, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
    await v.setPhoto('character')
    v.setPaused(false)
    return {ok: failures.length === 0, failures}
  })
  assert.equal(headgearCheck.ok, true, `Headgear covered or poked through by hair: ${JSON.stringify(headgearCheck.failures)}`)

  // Hair style visual change check on Beat 2 card canvas (Crop vs Blue Mohawk)
  await page.evaluate(() => globalThis.dev.trolleyCinematic.getBadgeViewer()?.setCard({faceStyle: 4, hairColorIndex: 1}))
  await page.waitForTimeout(350)
  const cropPng = await page.locator('.hh-badge-stage').screenshot()
  await page.evaluate(() => globalThis.dev.trolleyCinematic.getBadgeViewer()?.setCard({faceStyle: 12, hairColorIndex: 9}))
  await page.waitForTimeout(350)
  const mohawkPng = await page.locator('.hh-badge-stage').screenshot()
  assert.equal(Buffer.compare(cropPng, mohawkPng) !== 0, true, 'Changing Hair Style/Color did not visibly update the card photo!')

  // C1: assert card art & clip loaded + varied non-navy rendered pixels (via real compositor PNG)
  const badgePng = await page.locator('.hh-badge-stage').screenshot()
  const badgePx = decodePngStats(badgePng)
  const badgeStats = await page.evaluate(() => {
    const v = globalThis.dev.trolleyCinematic.getBadgeViewer()
    const status = v?.getLoadStatus?.()
    const note = document.querySelector('.hh-badge-note')?.textContent || ''
    const hostBox = document.querySelector('.hh-cine-badge-host')?.getBoundingClientRect()
    const barBox = document.querySelector('.hh-badge-bar')?.getBoundingClientRect()
    return {
      status,
      note,
      barFits: Boolean(hostBox && barBox && barBox.bottom <= hostBox.bottom + 2),
    }
  })
  badgeStats.variance = badgePx.variance
  assert.equal(badgeStats.status.frontOk, true, `Badge front art failed: ${JSON.stringify(badgeStats)}`)
  assert.equal(badgeStats.status.backOk, true, `Badge back art failed: ${JSON.stringify(badgeStats)}`)
  assert.equal(badgeStats.status.maskOk, true, `Badge masks failed: ${JSON.stringify(badgeStats)}`)
  assert.equal(badgeStats.status.clipOk, true, `Badge carabiner clip failed: ${JSON.stringify(badgeStats)}`)
  assert.equal(/could not load/i.test(badgeStats.note), false, `Badge reported load failure: ${badgeStats.note}`)
  assert.ok(badgeStats.variance > 40, `Badge pixels look flat/blank (variance=${badgeStats.variance.toFixed(1)})`)
  assert.equal(badgeStats.barFits, true, `Badge controls bar clipped in intro host: ${JSON.stringify(badgeStats)}`)

  // H9: Enter on focused Flip Card button must NOT close intro cinematic
  const flipBtn = page.getByRole('button', {name: 'Flip Card'})
  await flipBtn.focus()
  await page.keyboard.press('Enter')
  await page.waitForTimeout(200)
  assert.equal(await page.evaluate(() => globalThis.dev.trolleyCinematic.isOpen), true, 'Enter on Flip Card closed cinematic!')
  assert.equal(await page.evaluate(() => globalThis.dev.trolleyCinematic.beat), 2)

  // 3. Begin Solo Run while pre-run ALL-STOP is STILL latched -> verify H5 + Round 4 #1 Reset Run persistence, then resume
  await page.getByRole('button', {name: 'Begin Solo Run'}).click()
  await page.waitForSelector('.hh-hud', {state: 'visible', timeout: 10000})
  assert.equal(await page.evaluate(() => globalThis.dev.basementDirector.getState().allStopped), true, 'H5: pre-run ALL-STOP dropped on Begin Solo Run!')
  assert.equal(await page.locator('.hh-stop-banner').isVisible(), true, 'H5: STOP banner vanished on Begin Solo Run!')
  await page.keyboard.press('F8')
  await page.waitForSelector('.hh-lab', {state: 'visible', timeout: 5000})
  await page.locator('.hh-lab').getByRole('button', {name: 'Reset Run'}).click()
  await page.waitForTimeout(300)
  const afterLabReset = await page.evaluate(() => ({
    allStopped: globalThis.dev.basementDirector.getState().allStopped,
    nowMs: globalThis.dev.basementDirector.getState().nowMs,
  }))
  assert.equal(afterLabReset.allStopped, true, 'Round 4 #1: Reset Run released ALL-STOP!')
  assert.equal(afterLabReset.nowMs, 1000, `Round 4 #1: clock advanced after Reset Run while ALL-STOPped (${afterLabReset.nowMs})`)
  assert.equal(await page.locator('.hh-stop-banner').isVisible(), true, 'Round 4 #1: STOP banner vanished on Reset Run!')
  await page.keyboard.press('F8')
  await page.waitForSelector('.hh-lab', {state: 'hidden', timeout: 5000})
  await page.keyboard.press('F9')
  await page.waitForSelector('.hh-stop-banner', {state: 'hidden', timeout: 5000})
  assert.equal(await page.evaluate(() => globalThis.dev.basementDirector.getState().allStopped), false)
  const runState1 = await page.evaluate(() => globalThis.dev.basementDirector.getState())
  assert.ok(runState1.hauntType, 'No active haunt after Begin Solo Run')
  assert.ok(['PREP', 'R1'].includes(runState1.phase), `Unexpected initial phase: ${runState1.phase}`)

  // H1: Measure HONEST scene-only WebGL basement brightness (hide HUD, STOP, and Genie overlays!)
  await page.waitForTimeout(450)
  const measureSceneLuma = async () => {
    const hiddenPrev = await page.evaluate(() => {
      const els = [...document.querySelectorAll('.hh-hud, .hh-floating-stop, .hh-stop-banner, #genie, .genie-root, .genie-says, .genie-live')]
      return els.map(el => {
        const prev = el.style.visibility
        el.style.visibility = 'hidden'
        return prev
      })
    })
    const buf = await page.locator('#view').screenshot()
    await page.evaluate(prevList => {
      const els = [...document.querySelectorAll('.hh-hud, .hh-floating-stop, .hh-stop-banner, #genie, .genie-root, .genie-says, .genie-live')]
      els.forEach((el, i) => { el.style.visibility = prevList[i] ?? '' })
    }, hiddenPrev)
    return decodePngStats(buf).meanNorm
  }
  const adultLuma = await measureSceneLuma()
  assert.ok(adultLuma >= 0.085, `Adult basement SCENE-ONLY too dark (meanLuma=${adultLuma.toFixed(3)})`)

  // C4: Mouse look under pointer lock moves yaw (simulate locked mousemove cleanly)
  const yawCheck = await page.evaluate(() => {
    const canvas = document.getElementById('view')
    const before = globalThis.dev.basementScene.player.yaw
    const desc = Object.getOwnPropertyDescriptor(Document.prototype, 'pointerLockElement')
    Object.defineProperty(document, 'pointerLockElement', {configurable: true, get: () => canvas})
    document.dispatchEvent(new MouseEvent('mousemove', {movementX: 120, movementY: 10, bubbles: true}))
    if (desc) Object.defineProperty(document, 'pointerLockElement', desc)
    else delete document.pointerLockElement
    const after = globalThis.dev.basementScene.player.yaw
    return {before, after, delta: Math.abs(after - before)}
  })
  assert.ok(yawCheck.delta > 0.1, `Mouse look failed under pointer lock: ${JSON.stringify(yawCheck)}`)

  // H2: Visible monster follows synced target position
  const monsterSync = await page.evaluate(() => {
    const st = globalThis.dev.basementDirector.getState()
    const before = globalThis.dev.basementScene.getMonsterInfo()
    globalThis.dev.basementScene.syncState({...st, monsterNode: 'corner-b'})
    const after = globalThis.dev.basementScene.getMonsterInfo()
    return {targetX: after.targetPos.x, targetZ: after.targetPos.z, beforeX: before.pos.x}
  })
  assert.ok(Math.abs(monsterSync.targetX - 5.0) < 0.01 && Math.abs(monsterSync.targetZ - 4.0) < 0.01, `Monster sync target mismatch: ${JSON.stringify(monsterSync)}`)

  // 4. Visual Playtest Lab (F8): Default, horror_ps1_bodycam, kid_storybook_knitted + KidMode
  await page.keyboard.press('F8')
  await page.waitForSelector('.hh-lab', {state: 'visible', timeout: 5000})

  // Lab layout check: zero right-edge clipping & Hide button stays inside panel
  const labFit = await page.evaluate(() => {
    const lab = document.querySelector('.hh-lab')
    const hideBtn = lab?.querySelector('.hh-modal-head button')
    if (!lab || !hideBtn) return {ok: false}
    const lr = lab.getBoundingClientRect()
    const br = hideBtn.getBoundingClientRect()
    return {ok: lab.scrollWidth <= lab.clientWidth + 2 && br.right <= lr.right + 2, scrollW: lab.scrollWidth, clientW: lab.clientWidth, brRight: br.right, lrRight: lr.right}
  })
  assert.equal(labFit.ok, true, `Playtest Lab clips on the right: ${JSON.stringify(labFit)}`)

  // Single ALL-STOP button check (no overlap!)
  const stopBtnCount = await page.locator('button:visible').filter({hasText: /ALL-STOP|RESUME/}).count()
  assert.equal(stopBtnCount, 1, `Expected 1 visible ALL-STOP button, found ${stopBtnCount}`)

  await page.selectOption('.hh-lab select[aria-label="HauntStyle preset"]', 'horror_ps1_bodycam')
  assert.equal(await page.evaluate(() => globalThis.dev.basementScene.bodycam?.getPresetId?.()), 'horror_ps1_bodycam')

  // Enable KidMode -> must switch off adult preset immediately & enforce floor >= 0.40
  const kidBox = page.locator('.hh-lab input[type="checkbox"]').first()
  await kidBox.check()
  await page.waitForTimeout(350)
  const kidLuma = await measureSceneLuma()
  const kidEff = await page.evaluate(() => ({
    preset: globalThis.dev.basementScene.bodycam?.getPresetId?.(),
    eff: globalThis.dev.basementScene.bodycam?.getEffectiveParams?.(),
    kidState: globalThis.dev.basementDirector.getState().kidMode,
  }))
  assert.equal(kidEff.kidState, true)
  assert.ok(kidLuma >= adultLuma * 1.15, `KidMode scene-only brightness not clearly brighter than adult (${kidLuma.toFixed(3)} vs ${adultLuma.toFixed(3)})`)
  if (kidEff.eff) {
    assert.ok(kidEff.eff.walkFloor >= 0.40, `KidMode walkFloor < 0.40: ${kidEff.eff.walkFloor}`)
    assert.equal(kidEff.eff.scanline, 0)
    assert.ok(kidEff.eff.grain <= 0.045)
  }

  await page.selectOption('.hh-lab select[aria-label="HauntStyle preset"]', 'kid_storybook_knitted')
  assert.equal(await page.evaluate(() => globalThis.dev.basementScene.bodycam?.getPresetId?.()), 'kid_storybook_knitted')

  // H5: Open ID card modal, verify M11 bar fit inside card modal, floating ALL-STOP sits above modal, and F9 toggles ALL-STOP
  await page.getByRole('button', {name: 'ID Card (I)'}).click()
  await page.waitForSelector('.hh-card-modal', {state: 'visible', timeout: 5000})
  await page.waitForTimeout(300)
  const cardModalBarFits = await page.evaluate(() => {
    const hostBox = document.querySelector('.hh-card-host')?.getBoundingClientRect()
    const barBox = document.querySelector('.hh-card-modal .hh-badge-bar')?.getBoundingClientRect()
    return Boolean(hostBox && barBox && barBox.bottom <= hostBox.bottom + 2)
  })
  assert.equal(cardModalBarFits, true, 'Badge controls bar clipped in card modal!')
  const stopOnTop = await page.evaluate(() => {
    const btn = document.querySelector('.hh-floating-stop')
    const r = btn?.getBoundingClientRect()
    if (!btn || !r) return false
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)
    return Boolean(hit && (hit === btn || btn.contains(hit)))
  })
  assert.equal(stopOnTop, true, 'Floating ALL-STOP is covered by card modal!')
  await page.keyboard.press('F9')
  await page.waitForSelector('.hh-stop-banner', {state: 'visible', timeout: 5000})
  assert.equal(await page.evaluate(() => globalThis.dev.basementDirector.getState().allStopped), true)
  await page.keyboard.press('F9')
  assert.equal(await page.evaluate(() => globalThis.dev.basementDirector.getState().allStopped), false)
  await page.getByRole('button', {name: 'Close (I)'}).click()
  await page.waitForSelector('.hh-card-modal', {state: 'hidden', timeout: 5000})
  // Also verify KeyI shortcut opens/closes card modal when not focused on a form field
  await page.evaluate(() => document.activeElement?.blur?.())
  await page.keyboard.press('KeyI')
  await page.waitForSelector('.hh-card-modal', {state: 'visible', timeout: 5000})
  await page.keyboard.press('KeyI')
  await page.waitForSelector('.hh-card-modal', {state: 'hidden', timeout: 5000})

  // Reset run inside basement
  await page.getByRole('button', {name: 'Reset Run'}).click()
  const runState2 = await page.evaluate(() => globalThis.dev.basementDirector.getState())
  assert.equal(runState2.runNumber, runState1.runNumber + 1)

  // 5. Exit cleanly back to starter player home
  await page.getByRole('button', {name: 'Exit to Home'}).click()
  await page.waitForTimeout(300)
  assert.equal(await page.evaluate(() => globalThis.dev.level), 'base')
  assert.equal(await page.locator('.hh-hud').isHidden(), true)

  // 6. Repeat visit shows fast-start prompt (Skip/Replay support)
  await page.evaluate(() => globalThis.dev.enterBasement('starter-home'))
  await page.waitForSelector('.hh-cine-fast', {state: 'visible', timeout: 5000})
  await page.getByRole('button', {name: 'Exit to Home'}).click()
  assert.equal(await page.evaluate(() => globalThis.dev.level), 'base')

  assert.deepEqual(errors, [], `Console/page errors detected:\n${errors.join('\n')}`)
  console.log('HAUNT BASEMENT E2E PASSED:', {
    hatchIds,
    firstHaunt: runState1.hauntType,
    badgeSize: {w: Math.round(badgeBox.width), h: Math.round(badgeBox.height)},
    badgeVariance: Math.round(badgeStats.variance),
    adultLuma: Number(adultLuma.toFixed(3)),
    kidLuma: Number(kidLuma.toFixed(3)),
    yawDelta: Number(yawCheck.delta.toFixed(3)),
    resetRunNumber: runState2.runNumber,
    errors: 0,
  })
} finally {
  await browser.close()
}
