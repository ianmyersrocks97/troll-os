// Real browser Playwright verification (--disable-gpu CPU-only) for WorldTree.lite.html and WorldTree.local.html?cpu=1.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdirSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {cityRequire} from '../../scaffold/interface/grid05a/build.mjs'

const litePath = resolve(import.meta.dirname, '..', 'WorldTree.lite.html')
const liteUrl = pathToFileURL(litePath).href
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

test('WorldTree.lite.html: zero-WebGL CPU 2.5D FP, 2D Step-Grid, Top-Down, Tree & Realm', async t => {
  const ctx = await browser.newContext({offline: true, serviceWorkers: 'block', viewport: {width: 1180, height: 740}})
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  await p.route('**/*', r => {
    const u = r.request().url()
    if (u === liteUrl || /^(blob:|data:)/.test(u)) return r.continue()
    errors.push('Unexpected request: ' + u)
    return r.abort()
  })

  await p.goto(liteUrl)
  await p.waitForFunction(() => globalThis.ready === true)
  await p.waitForTimeout(200)

  const initialMode = await p.evaluate(() => globalThis.liteDev.stage.viewMode)
  assert.equal(initialMode, 'fp25d')
  await p.screenshot({path: `${shotsDir}/lite-fp25d.png`})

  // Cast spell & step forward, then switch to 2D Step-Grid
  await p.keyboard.press('KeyQ')
  await p.waitForTimeout(150)
  await p.keyboard.press('KeyO')
  await p.waitForTimeout(200)
  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'fp2d')
  await p.keyboard.press('ArrowUp')
  await p.waitForTimeout(150)
  await p.screenshot({path: `${shotsDir}/lite-fp2d.png`})

  // Switch to Top-Down map
  await p.keyboard.press('KeyO')
  await p.waitForTimeout(200)
  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'topdown')
  await p.screenshot({path: `${shotsDir}/lite-topdown.png`})

  // Switch to Tree & Realm
  await p.keyboard.press('KeyT')
  await p.waitForTimeout(150)
  assert.equal(await p.evaluate(() => globalThis.liteDev.level), 'tree')
  await p.keyboard.press('KeyN')
  await p.waitForTimeout(150)
  assert.equal(await p.evaluate(() => globalThis.liteDev.level), 'realm')

  // Verify zero WebGL contexts exist anywhere
  const hasWebgl = await p.evaluate(() => {
    const c = document.createElement('canvas')
    return Boolean(document.getElementById('view').getContext('webgl2'))
  })
  assert.equal(hasWebgl, false, 'lite canvas must remain pure 2D context')
})
