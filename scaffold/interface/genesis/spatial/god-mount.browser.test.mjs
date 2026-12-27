// God slice in the real Home Room (desktop Chrome, software WebGL2). Uses the test fixture
// packs that already ship in the room; a missing one is simulated by emptying its template.
import assert from 'node:assert/strict'
import {after, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {FALLBACK_LABEL, MOUNT_LABEL} from './god-mount.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('god-mount.browser.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, fn) => test(name, {timeout: 120_000}, (...a) => { ran++; return fn(...a) })

const html = process.env.HG_ATLAS_HTML ? pathToFileURL(process.env.HG_ATLAS_HTML) : new URL('../Pantheon.local.html', import.meta.url)
const {chromium} = cityRequire('playwright')
// Launched by the first test, not a before() hook: a filter that matches nothing must exit, not hang on Chrome.
let browser
const launch = async () => browser ??= await chromium.launch({channel: 'chrome', args: ['--disable-background-networking', '--disable-extensions',
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader']})
after(() => browser?.close())

async function open(t, {block3D = false} = {}) {
  const ctx = await (await launch()).newContext({offline: true, serviceWorkers: 'block', reducedMotion: 'reduce', viewport: {width: 1132, height: 780}})
  const p = await ctx.newPage()
  const problems = []
  p.on('request', r => { if (/^(https?|wss?):/i.test(r.url())) problems.push('external request') })
  p.on('console', m => { if (m.type() === 'error') problems.push(m.text().slice(0, 156)) })
  p.on('pageerror', e => problems.push(e.message))
  t.after(async () => { await ctx.close(); assert.deepEqual(problems, []) })
  await p.addInitScript(block => {
    const original = HTMLCanvasElement.prototype.getContext
    window.noGL = block
    window.csp = []
    window.rafCalls = 0
    const raf = window.requestAnimationFrame.bind(window)
    window.requestAnimationFrame = fn => { window.rafCalls++; return raf(fn) }
    document.addEventListener('securitypolicyviolation', e => window.csp.push(e.violatedDirective))
    HTMLCanvasElement.prototype.getContext = function (kind) {
      if (kind === 'webgl2' && window.noGL) return null
      return original.apply(this, arguments)
    }
  }, block3D)
  p.setDefaultTimeout(18_000)
  await p.goto(html.href)
  await p.waitForSelector('body[data-ready="true"]')
  return p
}
const slice = p => p.locator('#homeRoom').getAttribute('data-god-slice')
const settled = (p, mode) => p.waitForFunction(m => {
  const room = document.getElementById('homeRoom')
  return room?.dataset.godSlice === m && window.genieRoom?.idle
}, mode, {timeout: 25_000})
const label = p => p.locator('#godSliceLabel').innerText()
// A label can be in the page and still not be on it: count only words the viewer can see.
const shown = (p, words) => p.locator('#homeRoom').evaluate((room, words) => [...room.querySelectorAll('*')].some(n =>
  !n.children.length && n.textContent.includes(words) && n.getBoundingClientRect().width > 0 &&
  n.checkVisibility({opacityProperty: true, visibilityProperty: true})), words)
const btn = (p, name) => p.getByRole('button', {name, exact: true})

check('Poseidon pack is admitted, mounts as a real WebGL canvas, and rest schedules nothing', async t => {
  const p = await open(t)
  await settled(p, 'pack')
  assert.equal(await label(p), MOUNT_LABEL)
  assert.equal(await p.locator('#godSlice').evaluate(n => !n.hidden), true)
  assert.equal(await p.locator('#godSlice canvas').count(), 1, 'one active render path')
  assert.equal(await p.locator('#godSlice canvas').getAttribute('data-path'), 'webgl2')
  // Art, relief and the slice settle; he walks in, breathes for LIFE_MS, then the room sleeps. Watch that rest.
  await p.waitForTimeout(3000)
  await p.waitForFunction(() => window.genieRoom?.asleep, null, {timeout: 60_000})
  const before = await p.evaluate(() => window.rafCalls)
  await p.waitForTimeout(1500)
  assert.equal(await p.evaluate(() => window.rafCalls), before, 'no frames scheduled at rest')
  assert.deepEqual(await p.evaluate(() => window.csp), [])
})

check('a god whose pack is missing falls back to the board drawing with the visible label, disposes the slice, and the pack returns on revisit', async t => {
  const p = await open(t)
  await settled(p, 'pack')
  // Daedalus keeps a carved stand-in, Atlas (the last guide, before Poseidon) has none; both must end as their board drawing.
  await p.evaluate(() => { for (const id of ['daedalus-full', 'atlas-full']) document.getElementById(id).content.textContent = '' })
  await btn(p, 'Previous guide').click()
  await p.waitForFunction(() => window.genieRoom?.source === 'board-relief', null, {timeout: 30000})
  await btn(p, 'Next guide').click()
  await settled(p, 'pack')
  await btn(p, 'Next guide').click()
  await settled(p, 'fallback')
  await p.waitForFunction(() => window.genieRoom?.source === 'board-relief', null, {timeout: 30000})
  assert.match(await label(p), new RegExp(FALLBACK_LABEL))
  assert.ok(await shown(p, 'Board drawing · pack unavailable'), 'the stage says so where it can be read')
  assert.equal(await p.locator('#godSlice').evaluate(n => n.hidden), true)
  assert.equal(await p.locator('#godSlice canvas').count(), 0, 'old asset canvas removed')
  await btn(p, 'Previous guide').click()
  await settled(p, 'pack')
  assert.equal(await p.locator('#godSlice canvas').count(), 1)
})

check('no WebGL: fallback label says 3D is unavailable and the room stays usable', async t => {
  const p = await open(t, {block3D: true})
  await settled(p, 'fallback')
  assert.match(await label(p), /God slice unavailable · showing existing room/)
  assert.match(await label(p), /3D unavailable/)
  assert.ok(await shown(p, '3D unavailable'))
  assert.equal(await p.locator('#godSlice canvas').count(), 0)
})

check('WebGL context loss on the slice falls back and leaves the visible stage alone', async t => {
  const p = await open(t)
  await settled(p, 'pack')
  await p.locator('#godSlice canvas').evaluate(c => c.getContext('webgl2').getExtension('WEBGL_lose_context').loseContext())
  await settled(p, 'fallback')
  assert.match(await label(p), /WebGL context lost/)      // for diagnosis only: this label is not drawn
  assert.deepEqual(await p.evaluate(() => [genieRoom.actual, genieRoom.source, genieRoom.reason]), ['3D', 'glb-full', ''], 'the stage people see is another canvas and stays whole')
  assert.equal(await p.locator('#godSlice canvas').count(), 0)
})
