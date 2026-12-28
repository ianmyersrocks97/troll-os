// Browser verification for the flowy Genie cloud, ASCII face, Lightning Split (<= 2 packs held),
// split cancellation at every stage, zero ghost traces after flashes, room sleep on Genie, and GPU counts.
import assert from 'node:assert/strict'
import {after, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'

const html = process.env.HG_ATLAS_HTML ? pathToFileURL(process.env.HG_ATLAS_HTML) : new URL('../Pantheon.local.html', import.meta.url)
const {chromium} = cityRequire('playwright')
let browser
const launch = async () => browser ??= await chromium.launch({channel: 'chrome', args: ['--disable-background-networking', '--disable-extensions',
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader']})
after(() => browser?.close())

async function open(t, {tier = null} = {}) {
  const ctx = await (await launch()).newContext({offline: true, serviceWorkers: 'block', viewport: {width: 1132, height: 780}})
  const p = await ctx.newPage()
  const problems = []
  p.on('request', r => { if (/^(https?|wss?):/i.test(r.url())) problems.push('external request') })
  p.on('console', m => { if (m.type() === 'error') problems.push(m.text().slice(0, 156)) })
  p.on('pageerror', e => problems.push(e.message))
  t.after(async () => { await ctx.close(); assert.deepEqual(problems, []) })
  await p.addInitScript(tId => {
    if (tId) { try { localStorage.setItem('hexgenie.v1.tier', JSON.stringify(tId)) } catch {} }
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
  }, tier)
  p.setDefaultTimeout(30_000)
  await p.goto(html.href)
  await p.waitForSelector('body[data-ready="true"]')
  await rest(p, 'poseidon')
  return p
}

const btn = (p, name) => p.getByRole('button', {name, exact: true})
const info = p => p.evaluate(() => ({...window.genieRoom, live: {...window.live}, most: window.most,
  guide: document.getElementById('homeRoom').dataset.guide, note: document.querySelector('.roomShowNote').textContent}))
const rest = (p, guide) => p.waitForFunction(g => {
  const r = window.genieRoom
  return document.getElementById('homeRoom')?.dataset.guide === g && r?.source === 'glb-full' && r.idle && r.held === 1 && !r.moving && !r.showing
}, guide, {timeout: 60_000})
const asleep = p => p.waitForFunction(() => window.genieRoom.asleep, null, {timeout: 60_000})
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
async function selectGuide(p, name) {
  await p.locator('.roomName').click()
  const dialog = p.getByRole('dialog')
  await dialog.getByRole('button', {name: new RegExp(`\\b${name}\\b`, 'i')}).click()
}

test('Trollie round trip keeps GPU counts equal and sleeps at zero frames with zero traces', {timeout: 240_000}, async t => {
  const p = await open(t)
  // Warm shared light + Genie cloud once, then measure a full round trip.
  await selectGuide(p, 'Trollie')
  await rest(p, 'genie')
  await asleep(p)
  const f0 = (await info(p)).frames
  await p.waitForTimeout(700)
  assert.equal((await info(p)).frames, f0, 'Trollie must draw 0 frames once asleep')
  await clean(p, 'genie rest')

  const before = await info(p)
  await selectGuide(p, 'Loki')
  await rest(p, 'loki')
  await selectGuide(p, 'Trollie')
  await rest(p, 'genie')
  await asleep(p)
  const after = await info(p)
  assert.deepEqual(after.live, before.live, 'GPU counts equal after Trollie round trip')
  assert.ok(after.most <= 2, `at most 2 packs held, saw ${after.most}`)
})

test('Lightning split enforces Pantheon tier, holds at most 2 packs, survives cancel, and ends on Loki with zero traces', {timeout: 240_000}, async t => {
  // 0) Default Butler tier disables Lightning split (M11).
  const pb = await open(t)
  await selectGuide(pb, 'Trollie')
  await rest(pb, 'genie')
  assert.equal(await btn(pb, 'Lightning split').isDisabled(), true)
  assert.equal(await btn(pb, 'Lightning split').getAttribute('title'), 'One body at this tier.')

  // 1) Pantheon tier: mid-split cancel via End demo settles cleanly with <= 2 packs.
  const p = await open(t, {tier: 'pantheon'})
  await selectGuide(p, 'Trollie')
  await rest(p, 'genie')
  await p.evaluate(() => { window.most = 0 })

  await btn(p, 'Lightning split').click()
  await p.waitForFunction(() => window.genieRoom.showing === 'split')
  await p.waitForTimeout(250)
  await btn(p, 'End demo').click()
  await p.waitForFunction(() => !window.genieRoom.showing && !window.genieRoom.moving && window.genieRoom.held === 1, null, {timeout: 60_000})
  const mid = await info(p)
  assert.ok(['genie', 'loki'].includes(mid.guide), `settled on valid guide: ${mid.guide}`)
  assert.ok(mid.most <= 2, `cancel held <= 2 packs, saw ${mid.most}`)

  // 2) Return to Genie if needed, then run a full Lightning Split to completion.
  if (mid.guide !== 'genie') {
    await selectGuide(p, 'Trollie')
    await rest(p, 'genie')
  }
  await p.evaluate(() => { window.most = 0 })
  await btn(p, 'Lightning split').click()
  await p.waitForFunction(() => window.genieRoom.showing === 'split')
  // While both halves are up and the room is still about the Genie, nothing offers to inspect him.
  const offers = await p.evaluate(async () => {
    const seen = []
    while (document.getElementById('homeRoom').dataset.guide === 'genie') {
      if (window.genieRoom.held === 2) seen.push(!!document.querySelector('#homeRoom [data-anchor=guide]') || !document.querySelector('.roomPortrait').disabled)
      await new Promise(requestAnimationFrame)
    }
    return seen
  })
  assert.ok(offers.length > 3 && !offers.slice(2).includes(true), 'offered ' + offers)
  await rest(p, 'loki')
  const done = await info(p)
  assert.ok(done.most <= 2, `full split held <= 2 packs, saw ${done.most}`)
  assert.equal(done.note, '')
  await clean(p, 'lightning split')
})
