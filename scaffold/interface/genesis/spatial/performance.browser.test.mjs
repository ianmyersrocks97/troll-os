// Two guides on one stage, in the real page: the change of guide, Show task, Hand over, and everything that ends them.
import assert from 'node:assert/strict'
import {after, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {GUIDES} from './boards.mjs'

const html = process.env.HG_ATLAS_HTML ? pathToFileURL(process.env.HG_ATLAS_HTML) : new URL('../Pantheon.local.html', import.meta.url)
const {chromium} = cityRequire('playwright')
let browser
const launch = async () => browser ??= await chromium.launch({channel: 'chrome', args: ['--disable-background-networking', '--disable-extensions',
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader']})
after(() => browser?.close())

async function open(t, {reduced = false, width = 1132, height = 780} = {}) {
  const ctx = await (await launch()).newContext({offline: true, serviceWorkers: 'block', reducedMotion: reduced ? 'reduce' : 'no-preference', viewport: {width, height}})
  const p = await ctx.newPage()
  const problems = []
  p.on('request', r => { if (/^(https?|wss?):/i.test(r.url())) problems.push('external request') })
  p.on('console', m => { if (m.type() === 'error') problems.push(m.text().slice(0, 156)) })
  p.on('pageerror', e => problems.push(e.message))
  t.after(async () => { await ctx.close(); assert.deepEqual(problems, []) })
  await p.addInitScript(() => {
    // Every texture and buffer of the room's own renderer, made minus deleted.
    const get = HTMLCanvasElement.prototype.getContext
    window.live = {Texture: 0, Buffer: 0}
    window.most = 0
    HTMLCanvasElement.prototype.getContext = function (kind) {
      const gl = get.apply(this, arguments)
      if (kind === 'webgl2' && gl && this.dataset.roomStage === '3d' && !window.roomGL) {
        window.roomGL = gl
        for (const what of Object.keys(window.live)) {
          const make = gl['create' + what].bind(gl), drop = gl['delete' + what].bind(gl)
          gl['create' + what] = () => { window.live[what]++; return make() }
          gl['delete' + what] = x => { if (x) window.live[what]--; drop(x) }
        }
      }
      return gl
    }
    setInterval(() => { window.most = Math.max(window.most, window.genieRoom?.held ?? 0) }, 4)
  })
  p.setDefaultTimeout(30_000)
  await p.goto(html.href)
  await p.waitForSelector('body[data-ready="true"]')
  await rest(p, 'poseidon')
  return p
}
const btn = (p, name) => p.getByRole('button', {name, exact: true})
const room = p => p.locator('#homeRoom')
const info = p => p.evaluate(() => ({...window.genieRoom, live: {...window.live}, most: window.most,
  guide: document.getElementById('homeRoom').dataset.guide, note: document.querySelector('.roomShowNote').textContent}))
// The selected guide stands alone at his place and nothing performs.
const rest = (p, guide) => p.waitForFunction(g => {
  const r = window.genieRoom
  return document.getElementById('homeRoom')?.dataset.guide === g && r?.source === 'glb-full' && r.idle && r.held === 1 && !r.moving && !r.showing
}, guide, {timeout: 60_000})
const asleep = p => p.waitForFunction(() => window.genieRoom.asleep, null, {timeout: 60_000})
const moving = p => p.waitForFunction(() => window.genieRoom.moving && window.genieRoom.held === 2)
// Only the cells around the guides are redrawn while they move. Draw the sleeping room once more as a whole:
// a patch of the picture that then changes was left behind. Patches, because the partial print may choose other
// symbols of the same weight for the night sky.
const patches = p => p.locator('#roomCanvas').evaluate(c => {
  const [w, h] = [36, 20], {data} = c.getContext('2d').getImageData(0, 0, c.width, c.height), sum = Array(w * h * 3).fill(0)
  for (let y = 0, i = 0; y < c.height; y++) for (let x = 0; x < c.width; x++, i += 4) {
    const at = ((y * h / c.height | 0) * w + (x * w / c.width | 0)) * 3
    for (let k = 0; k < 3; k++) sum[at + k] += data[i + k]
  }
  return sum.map(v => v * w * h / c.width / c.height)
})
async function clean(p, why) {
  await asleep(p)
  const {frames} = await info(p), kept = await patches(p)
  await p.locator('#roomCanvas').press('Home')
  await p.waitForFunction(n => window.genieRoom.frames > n && window.genieRoom.asleep, frames)
  const most = Math.max(...(await patches(p)).map((v, i) => Math.abs(v - kept[i])))
  assert.ok(most <= 5, `${why} left a trace: a patch differs by ${most}`)
}
async function handTo(p, name) {
  await btn(p, 'Hand over').click()
  const dialog = p.getByRole('dialog', {name: 'Hand the work to'})
  await dialog.getByRole('button', {name: new RegExp(`\\b${name}\\b`, 'i')}).click()
}

test('changing guide keeps the old one until the new one has loaded, then both are on the stage, then one', {timeout: 240_000}, async t => {
  const p = await open(t)
  await btn(p, 'Next guide').click()          // the first change makes the shared light, which stays
  await rest(p, 'daedalus')
  await btn(p, 'Previous guide').click()
  await rest(p, 'poseidon')
  await asleep(p)
  const before = await info(p)
  assert.equal(before.held, 1)
  // The words follow the figures: at every change of the panel the name, the picture and the marker agree,
  // and the room is about the old guide until the new one is on the stage with his pedestal.
  await p.evaluate(() => {
    const room = document.getElementById('homeRoom'), seen = window.seen = []
    const look = () => seen.push([room.dataset.guide, document.querySelector('.roomName').textContent, document.querySelector('.roomPortrait canvas').getAttribute('aria-label').split(' ')[0],
      document.querySelector('[data-anchor=guide]').textContent.replace('◇', ''), window.genieRoom.held === 2 && window.genieRoom.moving].join('|'))
    new MutationObserver(look).observe(room, {attributes: true, attributeFilter: ['data-guide', 'data-coming']})
  })
  await btn(p, 'Next guide').click()
  assert.equal(await room(p).getAttribute('data-coming'), 'daedalus')
  assert.equal(await room(p).getAttribute('data-guide'), 'poseidon')
  await moving(p)
  assert.equal(await btn(p, 'Previous guide').isEnabled(), true)
  await rest(p, 'daedalus')
  assert.equal(await room(p).getAttribute('data-coming'), '')
  const told = [...new Set(await p.evaluate(() => window.seen))]
  assert.equal(told[0].startsWith('poseidon|Poseidon|Poseidon|Poseidon|'), true, told[0])
  assert.deepEqual(told.slice(1), ['daedalus|Daedalus|Daedalus|Daedalus|true'])
  await btn(p, 'Previous guide').click()
  await rest(p, 'poseidon')
  await asleep(p)
  const after = await info(p)
  assert.deepEqual(after.live, before.live, 'the same guide holds the same graphics memory as before')
  assert.equal(after.most, 2)
  await clean(p, 'change')
})

test('rapid clicking: the last choice wins, two packs at most, nothing is kept', {timeout: 240_000}, async t => {
  const p = await open(t)
  await btn(p, 'Next guide').click()
  await rest(p, 'daedalus')
  await btn(p, 'Previous guide').click()
  await rest(p, 'poseidon')
  const before = await info(p)
  for (let i = 0; i < 9; i++) { await btn(p, 'Next guide').click(); if (i % 3 === 2) await p.waitForTimeout(350) }
  assert.equal(await room(p).getAttribute('data-coming'), GUIDES[9].id, 'every click counts from the last choice')
  await rest(p, GUIDES[9].id)
  for (let i = 0; i < 9; i++) await btn(p, 'Previous guide').click()
  await rest(p, 'poseidon')
  const after = await info(p)
  assert.ok(after.most <= 2, String(after.most))
  assert.deepEqual(after.live, before.live)
})

test('show task moves, says it is a demonstration, and settles to the same picture asleep', {timeout: 240_000}, async t => {
  const p = await open(t)
  await asleep(p)
  const truth = await room(p).locator('.roomTruth').allTextContents()
  await btn(p, 'Show task').click()
  await p.waitForFunction(() => window.genieRoom.moving)
  const during = await info(p)
  assert.deepEqual([during.showing, during.note, during.asleep], ['task', 'Demonstration · no job is running', false])
  assert.deepEqual(await room(p).locator('.roomTruth').allTextContents(), truth, 'the truth labels do not change')
  assert.equal(await btn(p, 'End demo').getAttribute('aria-pressed'), 'true')
  await rest(p, 'poseidon')
  assert.equal((await info(p)).note, '')
  await clean(p, 'task')
})

test('hand over ends on the receiver, alone, saved and asleep', {timeout: 240_000}, async t => {
  const p = await open(t)
  await handTo(p, 'Hermes')
  await moving(p)
  const during = await info(p)
  assert.deepEqual([during.guide, during.showing, during.note], ['poseidon', 'hand', 'Demonstration · no job is running'])
  await p.waitForFunction(() => document.getElementById('homeRoom').dataset.guide === 'hermes' && window.genieRoom.showing === 'hand')
  await rest(p, 'hermes')
  const end = await info(p)
  assert.deepEqual([end.note, end.most], ['', 2])
  assert.equal(await p.evaluate(() => JSON.parse(sessionStorage.getItem('hexgenie.room.view')).guide), 'hermes')
  assert.equal(await room(p).getAttribute('data-proposals'), '0')
  await asleep(p)
  const frames = (await info(p)).frames
  await p.waitForTimeout(700)
  assert.equal((await info(p)).frames, frames)
  await clean(p, 'hand over')
})

test('Stop, a dialog, the tree, another style, hiding, a click and lost graphics each end a performance in a valid state', {timeout: 400_000}, async t => {
  const p = await open(t)
  const midway = async () => { await rest(p, 'poseidon'); await handTo(p, 'Athena'); await moving(p); await p.waitForTimeout(1200) }
  const over = async why => {
    const s = await info(p)
    assert.deepEqual([s.showing, s.moving, s.note], ['', false, ''], why)
    assert.ok(s.held <= 1, why)
  }
  await midway()
  await btn(p, 'Stop').click()
  await btn(p, 'Resume view').waitFor()
  await over('Stop')
  const stopped = await info(p)
  await p.waitForTimeout(600)
  assert.equal((await info(p)).frames, stopped.frames)
  await btn(p, 'Resume view').click()

  await midway()
  await btn(p, 'Display settings').click()
  await over('dialog')
  await btn(p, 'Close Display').click()

  await midway()
  await btn(p, 'World tree').first().click()
  await over('tree')
  await btn(p, 'Home Room').first().click()

  await midway()
  await btn(p, '2.5D').click()
  await over('style')
  assert.equal(await btn(p, 'Show task').isVisible(), false)
  await btn(p, '3D').click()

  await midway()
  await p.evaluate(() => {
    for (const hidden of [true, false]) {
      Object.defineProperty(document, 'hidden', {value: hidden, configurable: true})
      document.dispatchEvent(new Event('visibilitychange'))
    }
    delete document.hidden
  })
  await over('hidden')

  await midway()
  await btn(p, 'End demo').click()
  await over('end')

  await midway()
  await p.evaluate(() => { window.loss = window.roomGL.getExtension('WEBGL_lose_context'); window.loss.loseContext() })
  await p.waitForFunction(() => window.genieRoom.actual === '2.5D' && window.genieRoom.idle)
  await over('loss')
  await p.evaluate(() => window.loss.restoreContext())
  await rest(p, 'poseidon')

  await midway()
  await btn(p, 'Next guide').click()
  await rest(p, 'daedalus')
  await btn(p, 'Previous guide').click()

  // The graphics are already gone when a frame is drawn, before the browser has said so.
  await midway()
  await p.evaluate(() => {
    window.loss.loseContext()
    document.getElementById('roomCanvas').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowLeft'}))
  })
  await p.waitForFunction(() => window.genieRoom.actual === '2.5D' && window.genieRoom.idle)
  await over('lost in a frame')
  await p.evaluate(() => window.loss.restoreContext())
  await rest(p, 'poseidon')
})

test('without motion nothing performs: the task is unavailable and handing over is choosing', {timeout: 120_000}, async t => {
  const p = await open(t, {reduced: true})
  assert.equal(await btn(p, 'Show task').isDisabled(), true)
  await handTo(p, 'Hera')
  assert.equal(await room(p).getAttribute('data-guide'), 'hera')
  await rest(p, 'hera')
  assert.equal((await info(p)).asleep, true)
})

test('the two buttons are named, large enough and inside a phone screen', {timeout: 120_000}, async t => {
  const p = await open(t, {width: 360, height: 780})
  for (const name of ['Show task', 'Hand over']) {
    const box = await btn(p, name).boundingBox()
    assert.ok(box.height >= 44 && box.width >= 44 && box.x >= 0 && box.x + box.width <= 360, `${name} ${JSON.stringify(box)}`)
  }
  assert.equal(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
})
