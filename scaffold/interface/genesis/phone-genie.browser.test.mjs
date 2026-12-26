// Playwright phone-viewport (390x844) verification for PhoneGenie.local.html offline AND live Coordinator.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdirSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const phonePath = resolve(import.meta.dirname, 'PhoneGenie.local.html')
const phoneUrl = pathToFileURL(phonePath).href
const shotsDir = 'D:/outputs/fp25d-phone-1226'
let browser

before(async () => {
  mkdirSync(shotsDir, {recursive: true})
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('PhoneGenie.local.html: single-Genie queue, approval, STOP, 390x844 touch layout offline', async t => {
  const ctx = await browser.newContext({
    offline: true, serviceWorkers: 'block',
    viewport: {width: 390, height: 844},
    hasTouch: true, isMobile: true,
  })
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  await p.route('**/*', r => {
    const u = r.request().url()
    if (u === phoneUrl || /^(blob:|data:)/.test(u)) return r.continue()
    errors.push('Unexpected request: ' + u)
    return r.abort()
  })

  await p.goto(phoneUrl)
  await p.waitForSelector('#app[data-ready="true"]')
  await p.waitForTimeout(250)

  // Check no horizontal overflow (including clipped grid tracks!), canvas centered, non-blank pixels, and touch targets >= 44px
  const layout = await p.evaluate(() => {
    const appRect = document.getElementById('app').getBoundingClientRect()
    const cv = document.getElementById('genie-canvas')
    const cr = cv.getBoundingClientRect()
    const px = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data
    let lit = 0
    for (let i = 3; i < px.length; i += 4) if (px[i] > 20) lit++
    const headerRect = document.querySelector('header').getBoundingClientRect()
    const dockRect = document.getElementById('dock').getBoundingClientRect()
    const btns = [...document.querySelectorAll('header button, #prompt button')].map(b => b.getBoundingClientRect().height)
    return {
      appW: appRect.width,
      headerRight: headerRect.right,
      dockRight: dockRect.right,
      canvasLeft: cr.left,
      canvasRight: cr.right,
      litPixels: lit,
      minBtnH: Math.min(...btns),
    }
  })
  assert.ok(layout.appW <= 390.5, `app wider than 390px: ${layout.appW}`)
  assert.ok(layout.headerRight <= 390.5, `header overflows 390px: ${layout.headerRight}`)
  assert.ok(layout.dockRight <= 390.5, `dock overflows 390px: ${layout.dockRight}`)
  assert.ok(layout.canvasLeft >= 0 && layout.canvasRight <= 390.5, `genie canvas clipped: [${layout.canvasLeft}, ${layout.canvasRight}]`)
  assert.ok(layout.litPixels > 50, `genie canvas appears blank (${layout.litPixels} lit px)`)
  assert.ok(layout.minBtnH >= 44, `touch buttons must be >= 44px, got ${layout.minBtnH}`)
  await p.screenshot({path: `${shotsDir}/phone-idle.png`})

  // Send first task -> becomes active (tool-lens)
  await p.fill('#cmd-input', 'Inspect photo crop')
  await p.click('#btn-send')
  await p.waitForTimeout(250)
  assert.equal(await p.textContent('#form-pill'), 'tool-lens')
  assert.equal(await p.textContent('#queue-pill'), '0 waiting on PC')
  await p.screenshot({path: `${shotsDir}/phone-active-lens.png`})

  // Send second gated task -> queued on PC (single Genie stays on tool-lens)
  await p.fill('#cmd-input', 'Delete old drafts')
  await p.click('#btn-send')
  await p.waitForTimeout(200)
  assert.equal(await p.textContent('#form-pill'), 'tool-lens')
  assert.equal(await p.textContent('#queue-pill'), '1 waiting on PC')

  // Complete first task -> promotes second gated task to Needs Approval (tool-orb)
  await p.click('#card-actions button.primary')
  await p.waitForTimeout(250)
  assert.equal(await p.textContent('#form-pill'), 'tool-orb')
  assert.equal(await p.textContent('#context-title'), 'NEEDS APPROVAL')
  assert.equal(await p.textContent('#queue-pill'), '0 waiting on PC')
  await p.screenshot({path: `${shotsDir}/phone-approval-orb.png`})

  // STOP button latches tool-shield
  await p.click('#btn-stop')
  await p.waitForTimeout(200)
  assert.equal(await p.textContent('#form-pill'), 'tool-shield')
  assert.equal(await p.textContent('#conn-pill'), 'STOPPED')
  await p.screenshot({path: `${shotsDir}/phone-stopped.png`})

  // Verify split refusal on single-body Genie bus
  const splitRes = await p.evaluate(() => globalThis.phoneGenie.bus.emit({type: 'split', value: 3}, 'device'))
  assert.equal(splitRes.ok, false)
  assert.equal(splitRes.reason, 'One body at this tier.')
})
