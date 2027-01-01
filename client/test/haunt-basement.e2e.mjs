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

  // Round 6 + Round 8: verify P2 headset (2D profLayer), all 3D refitted hats (zero hair above top,
  // zero hat-to-cut gap, zero style overwrite above cutY), and exact mask.g painted-hair recolouring.
  const headgearCheck = await page.evaluate(async () => {
    const v = globalThis.dev.trolleyCinematic.getBadgeViewer()
    v.setPaused(true)
    const sheet = v.frontCanvas
    if (!sheet) return {ok: false, reason: 'missing frontCanvas'}
    const WX = 212, WY = 530, WW = 1076, WH = 764
    // Read via a dedicated willReadFrequently scratch canvas so frontCanvas never triggers Chromium GPU->CPU migration mid-test
    const readCanvas = document.createElement('canvas')
    readCanvas.width = WW; readCanvas.height = WH
    const rctx = readCanvas.getContext('2d', {willReadFrequently: true})
    const grabSheet = () => {
      rctx.clearRect(0, 0, WW, WH)
      rctx.drawImage(sheet, WX, WY, WW, WH, 0, 0, WW, WH)
      return rctx.getImageData(0, 0, WW, WH).data
    }
    const readTpl = id => {
      const b64 = document.getElementById(id)?.content?.textContent?.replace(/\s+/g, '')
      if (!b64) return null
      const bin = atob(b64)
      const u8 = new Uint8Array(bin.length)
      for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i)
      return u8
    }
    const thingsFit = JSON.parse(new TextDecoder().decode(readTpl('haunt-things-fit-json')))
    const fit = JSON.parse(new TextDecoder().decode(readTpl('haunt-cards-fit-json')))
    const drawSize = WH, dx = WX + (WW - drawSize) / 2
    const maskCanvas = document.createElement('canvas')
    maskCanvas.width = WW; maskCanvas.height = WH
    const mctx = maskCanvas.getContext('2d', {willReadFrequently: true})
    const failures = []

    // 1. P2 headset (2D profLayer) interior opaque pixels unchanged under Short/Long/Mohawk/Afro
    {
      const bytes = readTpl('haunt-card-prof-2')
      if (!bytes) failures.push('missing prof-2')
      else {
        const url = URL.createObjectURL(new Blob([bytes], {type: 'image/webp'}))
        const img = new Image()
        await new Promise(r => { img.onload = r; img.onerror = r; img.src = url })
        URL.revokeObjectURL(url)
        const rise = fit?.hangs?.[1] === 1 ? (fit?.rise?.[30] ?? 0) : 0
        mctx.clearRect(0, 0, WW, WH)
        mctx.drawImage(img, dx - WX, -rise * drawSize, drawSize, drawSize)
        const mask = mctx.getImageData(0, 0, WW, WH).data
        v.setCard({beliefId: 'belief-1', professionId: 'profession-2', headIndex: 30, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
        await v.setPhoto('character')
        const base = grabSheet()
        for (const [si, sname] of [[1, 'Short'], [10, 'Long'], [12, 'Mohawk'], [5, 'Afro']]) {
          v.setCard({beliefId: 'belief-1', professionId: 'profession-2', headIndex: 30, faceStyle: si, hairColorIndex: 9, photoId: 'character'})
          await v.setPhoto('character')
          const cur = grabSheet()
          let gearDiff = 0, opaqueSamples = 0
          for (let y = 1; y < WH - 1; y++) {
            const rowOff = y * WW * 4
            for (let x = 1; x < WW - 1; x++) {
              const i = rowOff + x * 4
              const isOpaque = mask[i + 3] === 255 && mask[i - 4 + 3] === 255 && mask[i + 4 + 3] === 255 && mask[i - WW * 4 + 3] === 255 && mask[i + WW * 4 + 3] === 255
              if (isOpaque) {
                opaqueSamples++
                if (Math.abs(cur[i] - base[i]) > 2 || Math.abs(cur[i + 1] - base[i + 1]) > 2 || Math.abs(cur[i + 2] - base[i + 2]) > 2) gearDiff++
              }
            }
          }
          if (gearDiff > 0 || opaqueSamples < 500) failures.push(`P2 ${sname}: gearDiff=${gearDiff} opaqueSamples=${opaqueSamples}`)
        }
      }
    }

    // 2. 3D refitted hats/helmets on head 0 and head 30: zero blue hair above hat top, zero hat-to-cut gap, zero overwrite above cutPx-2
    const hatProfs = [18, 21, 28, 33, 35, 54, 84, 97]
    const hatStyles = [[1, 'Short'], [10, 'Long'], [12, 'Mohawk'], [5, 'Afro']]
    for (const h of [0, 30]) {
      const hFit = thingsFit.heads[h]
      for (const p of hatProfs) {
        const isHelmet = p === 35
        const cutY = isHelmet ? 0.42 : (hFit.crown * 0.42 + 0.05)
        const cutPx = Math.round((0.5 - (cutY - (-0.52)) / 3.9) * drawSize)

        // Measure hat top row at the 1.05x worn-with-hair scale (Short Natural) so blue hats (P18/P54/P97) never self-trigger abovePoke
        v.setCard({beliefId: 'belief-1', professionId: `profession-${p}`, headIndex: h, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
        await v.setPhoto('character')
        const hatNat = grabSheet()
        v.setCard({beliefId: 'belief-1', professionId: `profession-${p}`, headIndex: h, faceStyle: 1, hairColorIndex: 0, photoId: 'character'})
        await v.setPhoto('character')
        const hatWithHairNat = grabSheet()
        v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: h, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
        await v.setPhoto('character')
        const bareNat = grabSheet()

        const isCreamBg = (buf, i) => Math.abs(buf[i] - 232) <= 8 && Math.abs(buf[i + 1] - 230) <= 8 && Math.abs(buf[i + 2] - 222) <= 8
        let hatTopY = WH
        const cx0 = Math.round(WW * 0.44), cx1 = Math.round(WW * 0.56)
        for (let y = 0; y < WH * 0.55; y++) {
          const rowOff = y * WW * 4
          for (let x = Math.round(WW * 0.32); x < Math.round(WW * 0.68); x++) {
            const i = rowOff + x * 4
            const diffBare = Math.abs(hatWithHairNat[i] - bareNat[i]) + Math.abs(hatWithHairNat[i + 1] - bareNat[i + 1]) + Math.abs(hatWithHairNat[i + 2] - bareNat[i + 2])
            if (y < hatTopY && diffBare > 25 && !isCreamBg(hatWithHairNat, i)) hatTopY = y
          }
        }
        // Check hat-to-cut gap on central head strip (excluding P35 full-face helmet where cutY=0.42 is inside the mask)
        if (!isHelmet) {
          let maxGapRows = 0
          for (let x = cx0; x <= cx1; x += 2) {
            let lowestHatY = -1
            for (let y = cutPx + 2; y >= Math.max(0, hatTopY); y--) {
              const i = (y * WW + x) * 4
              const diffBare = Math.abs(hatNat[i] - bareNat[i]) + Math.abs(hatNat[i + 1] - bareNat[i + 1]) + Math.abs(hatNat[i + 2] - bareNat[i + 2])
              if (!isCreamBg(hatNat, i) && (diffBare > 20 || y < cutPx - 2)) { lowestHatY = y; break }
            }
            const gap = lowestHatY >= 0 ? Math.max(0, cutPx - lowestHatY) : cutPx - hatTopY
            if (gap > maxGapRows) maxGapRows = gap
          }
          if (maxGapRows > 3) failures.push(`H${h} P${p}: hatGap=${maxGapRows}px (cutPx=${cutPx}, hatTopY=${hatTopY})`)
        }

        let refTop = null
        for (const [si, sname] of hatStyles) {
          v.setCard({beliefId: 'belief-1', professionId: `profession-${p}`, headIndex: h, faceStyle: si, hairColorIndex: 9, photoId: 'character'})
          await v.setPhoto('character')
          const cur = grabSheet()
          let abovePoke = 0, topDiff = 0
          for (let y = 0; y < WH; y++) {
            const rowOff = y * WW * 4
            for (let x = 0; x < WW; x++) {
              const i = rowOff + x * 4
              if (y < hatTopY - 1 && (cur[i + 2] - cur[i]) > 45) abovePoke++
              if (refTop && y < cutPx - 2) {
                if (Math.abs(cur[i] - refTop[i]) > 2 || Math.abs(cur[i + 1] - refTop[i + 1]) > 2 || Math.abs(cur[i + 2] - refTop[i + 2]) > 2) topDiff++
              }
            }
          }
          if (!refTop) refTop = cur
          if (abovePoke > 0 || topDiff > 0) failures.push(`H${h} P${p} ${sname}: abovePoke=${abovePoke} topDiff=${topDiff}`)
        }
      }
    }

    // 3. Round 8 Blocking #2: painted hair recolouring under 3D style on hairTone heads
    {
      v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: 30, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
      await v.setPhoto('character')
      const h30Nat = grabSheet()
      v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: 30, faceStyle: 12, hairColorIndex: 9, photoId: 'character'})
      await v.setPhoto('character')
      const h30Mohawk = grabSheet()
      let templeBluePx = 0
      // Left & right temple bands outside central Mohawk strip
      for (let y = Math.round(WH * 0.16); y < Math.round(WH * 0.34); y++) {
        for (const [x0, x1] of [[Math.round(WW * 0.40), Math.round(WW * 0.47)], [Math.round(WW * 0.53), Math.round(WW * 0.60)]]) {
          for (let x = x0; x <= x1; x++) {
            const i = (y * WW + x) * 4
            const shift = (h30Mohawk[i + 2] - h30Nat[i + 2]) - (h30Mohawk[i] - h30Nat[i])
            if (shift > 20) templeBluePx++
          }
        }
      }
      if (templeBluePx < 80) failures.push(`H30 blue Mohawk temple recolour too low: ${templeBluePx}`)

      v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: 20, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
      await v.setPhoto('character')
      const h20Nat = grabSheet()
      v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: 20, faceStyle: 1, hairColorIndex: 4, photoId: 'character'})
      await v.setPhoto('character')
      const h20Auburn = grabSheet()
      let warmPx = 0
      for (let y = Math.round(WH * 0.14); y < Math.round(WH * 0.36); y++) {
        for (let x = Math.round(WW * 0.40); x <= Math.round(WW * 0.60); x++) {
          const i = (y * WW + x) * 4
          const shift = (h20Auburn[i] - h20Nat[i]) - (h20Auburn[i + 2] - h20Nat[i + 2])
          if (shift > 20) warmPx++
        }
      }
      if (warmPx < 80) failures.push(`H20 auburn Short recolour too low: ${warmPx}`)
    }

    // 4. Round 9 Blocking #1 regression: non-hairTone heads wearing 3D hats in "As painted" mode + Auburn must stay identical to Natural
    for (const {h, p} of [{h: 13, p: 35}, {h: 53, p: 37}, {h: 1, p: 93}]) {
      v.setCard({beliefId: 'belief-1', professionId: `profession-${p}`, headIndex: h, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
      await v.setPhoto('character')
      const nat = grabSheet()
      v.setCard({beliefId: 'belief-1', professionId: `profession-${p}`, headIndex: h, faceStyle: 0, hairColorIndex: 4, photoId: 'character'})
      await v.setPhoto('character')
      const aub = grabSheet()
      let diffPx = 0
      for (let i = 0; i < nat.length; i += 4) {
        const d = Math.abs(aub[i] - nat[i]) + Math.abs(aub[i + 1] - nat[i + 1]) + Math.abs(aub[i + 2] - nat[i + 2])
        if (d > 15) diffPx++
      }
      if (diffPx > 0) failures.push(`Round 9 B1 H${h}/P${p} faceStyle=0 Auburn vs Natural diffPx=${diffPx}`)
    }

    // 5. Round 9 Blocking #2 regression: registered mask.g recolours crown cleanly without stray blue flecks on clean-skin nose/lip/brow bands
    const cellToX = u => Math.max(0, Math.min(WW - 1, Math.round((dx - WX) + u * drawSize)))
    const cellToY = v => Math.max(0, Math.min(WH - 1, Math.round(v * drawSize)))
    const countBlueShift = (nat, blu, u0, u1, v0, v1) => {
      const x0 = cellToX(u0), x1 = cellToX(u1)
      const y0 = cellToY(v0), y1 = cellToY(v1)
      let hits = 0
      for (let y = y0; y <= y1; y++) {
        const rowOff = y * WW * 4
        for (let x = x0; x <= x1; x++) {
          const i = rowOff + x * 4
          if ((blu[i + 2] - nat[i + 2]) - (blu[i] - nat[i]) > 20) hits++
        }
      }
      return hits
    }
    const maskRegChecks = [
      {h: 15, cleanBands: [{name: 'nose', v0: 0.421, v1: 0.435}, {name: 'lower-lip', v0: 0.463, v1: 0.472}]},
      {h: 30, cleanBands: [{name: 'nose', v0: 0.426, v1: 0.435}, {name: 'lip', v0: 0.463, v1: 0.472}]},
      {h: 43, cleanBands: [{name: 'above-brow', v0: 0.358, v1: 0.367}, {name: 'nose-lip', v0: 0.448, v1: 0.466}]},
      {h: 66, cleanBands: [{name: 'nose', v0: 0.389, v1: 0.394}, {name: 'lip', v0: 0.421, v1: 0.430}]},
    ]
    for (const {h, cleanBands} of maskRegChecks) {
      v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: h, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
      await v.setPhoto('character')
      const nat = grabSheet()
      v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: h, faceStyle: 0, hairColorIndex: 9, photoId: 'character'})
      await v.setPhoto('character')
      const blu = grabSheet()
      const crownHits = countBlueShift(nat, blu, 0.35, 0.65, 0.16, 0.25)
      if (crownHits < 100) failures.push(`Round 9 B2 H${h} crown blue hits too low: ${crownHits}`)
      for (const band of cleanBands) {
        const stray = countBlueShift(nat, blu, 0.46, 0.54, band.v0, band.v1)
        if (stray > 2) failures.push(`Round 9 B2 H${h} stray blue on ${band.name}: ${stray}`)
      }
    }

    v.setCard({beliefId: 'belief-1', professionId: 'profession-1', headIndex: 0, faceStyle: 0, hairColorIndex: 0, photoId: 'character'})
    await v.setPhoto('character')
    v.setPaused(false)
    return {ok: failures.length === 0, failures}
  })
  assert.equal(headgearCheck.ok, true, `Headgear/hair-recolour check failed: ${JSON.stringify(headgearCheck.failures)}`)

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
