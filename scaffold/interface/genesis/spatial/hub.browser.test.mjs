// H1c in a real page (Chrome, software GL). Local file only; no network.
// A filter that selects nothing must fail loudly, not pass.
// Opt-in measurements (HG_MEASURE=1) run the 60 s idle-CPU and the reflex probes
// and are reported, never asserted as the target-hardware gates:
//   HG_MEASURE=1 node --test --test-concurrency=1 spatial/hub.browser.test.mjs
import assert from 'node:assert/strict'
import {after, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {offlineWorld, resolveAlias, SPATIAL_ALIASES} from './world.mjs'
import {plainCommandIds, plainList, hubRects, intersects} from './hub.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('hub.browser.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, options, fn) => test(name, options, (...a) => { ran++; return fn(...a) })

const html = process.env.HG_ATLAS_HTML ? pathToFileURL(process.env.HG_ATLAS_HTML) : new URL('../Pantheon.local.html', import.meta.url)
const {chromium} = cityRequire('playwright')
// Launched by the first test that runs, so a filter that matches nothing starts no browser
// and the exit guard above can fail the run.
let browser
const launch = async () => (browser ??= await chromium.launch({channel: 'chrome', args: ['--disable-background-networking',
  '--disable-extensions', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']}))
after(() => browser?.close())

const HOME = 'slot:place:P01'
const room = p => p.locator('#homeRoom')
const info = p => p.evaluate(() => window.genieRoom)
async function wait(p, after = 0) {
  await p.waitForFunction(after => {
    const m = window.genieRoom, s = document.getElementById('homeRoom')?.dataset
    return m?.idle && m.frames > after && s.art !== 'loading' && s.relief !== 'loading'
  }, after, {timeout: 25_000})
  return info(p)
}
async function open(t, {block3D = false, reduced = true, width = 1132, height = 780} = {}) {
  const ctx = await (await launch()).newContext({offline: true, serviceWorkers: 'block', reducedMotion: reduced ? 'reduce' : 'no-preference',
    viewport: {width, height}})
  const p = await ctx.newPage()
  const problems = []
  p.on('request', r => { if (/^(https?|wss?):/i.test(r.url())) problems.push('external request') })
  p.on('console', m => { if (m.type() === 'error') problems.push(m.text().slice(0, 156)) })
  p.on('pageerror', e => problems.push(e.message))
  t.after(async () => { await ctx.close(); assert.deepEqual(problems, []) })
  await p.addInitScript(block => {
    const original = HTMLCanvasElement.prototype.getContext
    window.noGL = block
    window.pointerEvents = 0
    window.rafCalls = 0
    const raf = window.requestAnimationFrame.bind(window)
    window.requestAnimationFrame = fn => { window.rafCalls++; return raf(fn) }
    for (const type of ['pointerdown', 'mousedown', 'touchstart']) addEventListener(type, () => { window.pointerEvents++ }, true)
    addEventListener('click', e => { if (e.detail > 0) window.pointerEvents++ }, true)
    HTMLCanvasElement.prototype.getContext = function (kind) {
      if (kind === 'webgl2' && window.noGL) return null
      return original.apply(this, arguments)
    }
  }, block3D)
  p.setDefaultTimeout(18_000)
  await p.goto(html.href)
  await p.waitForSelector('body[data-ready="true"]')
  await p.evaluate(() => document.fonts.ready)
  return p
}
// Enter the Home Room the way the page documents it: type the command, press Enter.
async function enterRoom(p) {
  await p.locator('#command').focus()
  await p.keyboard.type('room')
  await p.keyboard.press('Enter')
  await p.locator('#homeRoom').waitFor()
}
// Tab from the top of the page until `test` accepts the focused element.
async function tabTo(p, predicate, arg, limit = 90) {
  await p.evaluate(() => { document.activeElement?.blur?.() })
  for (let i = 0; i < limit; i++) {
    await p.keyboard.press('Tab')
    if (await p.evaluate(`(${predicate})(document.activeElement, ${JSON.stringify(arg ?? null)})`)) return i + 1
  }
  throw new Error('Tab never reached ' + (arg ?? predicate))
}
const isAllPlaces = el => el?.getAttribute('aria-label') === 'All places'
const bySlot = (el, id) => el?.dataset?.slot === id
const byControl = (el, id) => el?.dataset?.control === id
const settleView = (p, zone, slot) => p.locator(`.roomComposition[data-zoom=${zone}][data-slot="${slot}"]`).waitFor()

check('keyboard alone reaches every plain-list command with effects off and no 3D, and nothing keeps animating',
  {timeout: 240_000}, async t => {
  const world = offlineWorld('plain', 'pantheon')
  const list = plainList(world)
  const expected = plainCommandIds(list)
  const p = await open(t, {block3D: true, reduced: true})
  await enterRoom(p)
  let frames = (await wait(p)).frames
  assert.equal(await room(p).getAttribute('data-style'), '3D')
  assert.equal((await info(p)).actual, '2.5D', 'no 3D was needed')

  const openList = async () => {
    await tabTo(p, isAllPlaces.toString())
    await p.keyboard.press('Enter')
    await p.locator('dialog[open] .roomPlaceList').waitFor()
  }
  await openList()
  const dom = await p.evaluate(() => [
    ...[...document.querySelectorAll('.roomPlaceList [data-slot]')].map(b => b.dataset.slot),
    ...[...document.querySelectorAll('dialog[open] [data-control]')].map(b => 'control:' + b.dataset.control)])
  assert.deepEqual([...dom].sort(), [...expected].sort(), 'the list on screen is the list in data')
  await p.keyboard.press('Escape')

  const places = list.sections.flatMap(s => s.items).map(i => i.id)
  for (const id of places) {
    await openList()
    await tabTo(p, bySlot.toString(), id, 120)
    await p.keyboard.press('Enter')
    await settleView(p, id === HOME ? 'Z2' : 'Z3', id)
    frames = (await wait(p, 0)).frames
  }
  for (const c of list.controls.filter(c => c.id !== 'stop')) {
    await openList()
    await tabTo(p, byControl.toString(), c.id, 140)
    await p.keyboard.press('Enter')
    await settleView(p, c.placeId === HOME ? 'Z2' : 'Z3', c.placeId)
    await wait(p, 0)
  }
  // Stop is a control too: reach it, press it, then release it with the keyboard.
  await openList()
  await tabTo(p, byControl.toString(), 'stop', 140)
  await p.keyboard.press('Enter')
  await p.getByText('Motion stopped', {exact: true}).waitFor()
  assert.equal(await room(p).getAttribute('data-paused'), 'true')
  await tabTo(p, el => el?.textContent?.trim() === 'Resume view')
  await p.keyboard.press('Enter')
  await p.waitForFunction(() => document.getElementById('homeRoom').dataset.paused === 'false')

  // The "Back to <place>" control (H3) is a control too: from the Home Room, reach it by Tab and return with Enter.
  const lastPlace = await p.locator('.roomComposition').getAttribute('data-slot')
  assert.equal(await p.locator('.roomComposition').getAttribute('data-zoom'), 'Z3', 'the last plain-list control left the view in a workspace')
  await p.locator('#roomCanvas').focus(); await p.keyboard.press('-')
  await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  await tabTo(p, el => el?.classList?.contains('roomResumeWork'), null, 140)
  assert.match(await p.evaluate(() => document.activeElement.textContent), /^Back to /)
  await p.keyboard.press('Enter')
  await settleView(p, 'Z3', lastPlace)
  await wait(p, 0)

  // Effects off: nothing is animating or scheduled once the view settles.
  const settled = await wait(p, 0)
  await p.waitForTimeout(1500)
  const rest = await info(p)
  assert.equal(rest.frames, settled.frames, 'no frame was scheduled at rest')
  assert.equal(rest.idle, true)
  assert.equal(await p.evaluate(() => document.getAnimations().length), 0, 'no CSS or Web animation is running')
  assert.equal(await p.evaluate(() => window.pointerEvents), 0, 'no pointer was used')
  assert.ok(frames > 0)
})

check('the command line reaches every command by keyboard: places, notes, room home, P01-P14, D01-D09 and every alias',
  {timeout: 240_000}, async t => {
  const world = offlineWorld('plain', 'pantheon')
  const p = await open(t, {block3D: true, reduced: true})
  await enterRoom(p)
  await wait(p)
  const type = async text => {
    await p.locator('#command').focus()
    await p.keyboard.press('Control+A')
    await p.keyboard.type(text)
    await p.keyboard.press('Enter')
  }
  const reach = async (text, zone, slot) => {
    await type(text)
    await settleView(p, zone, slot)
  }
  await type('places')
  await p.locator('dialog[open] .roomPlaceList').waitFor()
  await p.keyboard.press('Escape')
  await reach('notes', 'Z3', 'slot:place:P05')
  await reach('room home', 'Z2', HOME)
  const ids = [...world.places.map(x => x.id), ...world.domains.map(x => x.id)]
  for (const id of ids) {
    const key = id.split(':').at(-1).toLowerCase()
    await reach(key, id === HOME ? 'Z2' : 'Z3', id)
  }
  let aliases = 0
  for (const alias of SPATIAL_ALIASES) {
    const target = resolveAlias(world, alias)
    const id = target.domainId ?? target.placeId
    await reach(alias, id === HOME ? 'Z2' : 'Z3', id)
    aliases++
  }
  assert.ok(aliases >= 11)
  // A destination this view cannot show says so and changes nothing.
  await reach('room home', 'Z2', HOME)
  await type('backup_history')
  await p.getByText('Destination unavailable in this view.', {exact: true}).waitFor()
  assert.equal(await p.locator('.roomComposition').getAttribute('data-zoom'), 'Z2')
  assert.equal(await p.evaluate(() => window.pointerEvents), 0)
})

check('every panel states whether it is live, fixture or unavailable', {timeout: 90_000}, async t => {
  const p = await open(t, {block3D: true})
  await enterRoom(p)
  await wait(p)
  const read = () => p.evaluate(() => Object.fromEntries([...document.querySelectorAll('#homeRoom [data-panel]')]
    .map(n => [n.dataset.panel, {truth: n.dataset.panelTruth, text: n.textContent.trim(), visible: !!(n.offsetWidth || n.offsetHeight)}])))
  let t1 = await read()
  assert.deepEqual(Object.keys(t1).sort(), ['godslice', 'guide', 'map', 'scene', 'stage', 'workspace'])
  for (const [panel, v] of Object.entries(t1)) assert.match(v.truth, /^(live|fixture|unavailable)$/, panel)
  assert.equal(t1.map.truth, 'fixture')
  assert.equal(t1.map.text, 'Local map')
  assert.equal(t1.guide.truth, 'fixture')
  assert.match(t1.guide.text, /^Fixture · /)
  assert.match(t1.scene.text, /^Fixture · /)
  assert.match(t1.stage.text, /^Fixture · /)
  assert.equal(t1.godslice.truth, 'unavailable', 'no 3D here, so the god slice must say it is unavailable')
  assert.match(t1.godslice.text, /unavailable/i)
  // Open a workspace: its own panel now has a label, and none claims live offline.
  await p.locator('#command').focus()
  await p.keyboard.type('notes')
  await p.keyboard.press('Enter')
  await settleView(p, 'Z3', 'slot:place:P05')
  t1 = await read()
  assert.match(t1.workspace.text, /^Fixture · /)
  assert.equal(t1.workspace.visible, true)
  assert.ok(Object.values(t1).every(v => v.truth !== 'live'), 'nothing claims live offline')
})

check('the god slice is labelled fixture while its pack is mounted', {timeout: 90_000}, async t => {
  const p = await open(t, {block3D: false})
  await enterRoom(p)
  await p.waitForFunction(() => document.getElementById('homeRoom').dataset.godSlice === 'pack', null, {timeout: 40_000})
  const god = await p.locator('#godSliceLabel').evaluate(n => ({truth: n.dataset.panelTruth, text: n.textContent}))
  assert.deepEqual(god, {truth: 'fixture', text: 'God slice · admitted pack'})
})

// Theatre sizes at the two required viewports are asserted so the pure test's floors stay honest.
for (const [width, height, floor] of [[1280, 720, [900, 370]], [360, 640, [330, 215]]]) {
  check(`safe reading area at ${width}x${height}: slice, label and every marker stay out of it`, {timeout: 120_000}, async t => {
    const p = await open(t, {width, height})
    await enterRoom(p)
    await p.waitForFunction(() => document.getElementById('homeRoom').dataset.godSlice === 'pack', null, {timeout: 40_000})
    await wait(p)
    const measure = () => p.evaluate(() => {
      const box = n => { const r = n.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height} }
      const th = box(document.querySelector('.roomTheatre'))
      const g = document.getElementById('godSlice'), l = document.getElementById('godSliceLabel')
      return {theatre: th, slice: g && !g.hidden ? box(g) : null, label: box(l),
        markers: [...document.querySelectorAll('.roomBeacon')].map(b => ({name: b.getAttribute('aria-label'), ...box(b)}))}
    })
    const check1 = async (where) => {
      const m = await measure()
      assert.ok(m.theatre.w >= floor[0] && m.theatre.h >= floor[1], `${where}: theatre ${m.theatre.w}x${m.theatre.h}`)
      const {reading, godSlice} = hubRects(m.theatre.w, m.theatre.h)
      const abs = r => ({x: r.x + m.theatre.x, y: r.y + m.theatre.y, w: r.w, h: r.h})
      const band = abs(reading)
      assert.ok(m.slice, `${where}: god slice is shown`)
      const rel = {x: m.slice.x - m.theatre.x, y: m.slice.y - m.theatre.y, w: m.slice.w, h: m.slice.h}
      assert.equal(intersects(m.slice, band), false, `${where}: slice ${JSON.stringify(rel)} vs band ${reading.h}`)
      assert.ok([1, .75, .5].some(k => Math.abs(rel.w - godSlice.w * k) < 1 && Math.abs(rel.h - godSlice.h * k) < 1), `${where}: slice is a spec size (full, 3/4 or 1/2)`)
      assert.ok(m.label.y >= m.theatre.y - 0.5 && m.label.y + m.label.h <= band.y + band.h + 0.5,
        `${where}: label ${m.label.y - m.theatre.y}..${m.label.y + m.label.h - m.theatre.y} inside band ${reading.h}`)
      assert.ok(m.markers.length > 0, `${where}: has markers`)
      for (const mk of m.markers) assert.ok(mk.y >= band.y + band.h - 0.5, `${where}: marker "${mk.name}" top ${mk.y - m.theatre.y} < band ${reading.h}`)
      return m.markers.length
    }
    const home = await check1('Z2')
    await room(p).locator('.roomLeft button').first().focus()
    await p.keyboard.press('Enter')                       // World tree (Z0)
    await p.locator('.roomComposition[data-zoom=Z0]').waitFor()
    await wait(p)
    const tree = await check1('Z0')
    assert.ok(home >= 3 && tree >= 4, `markers seen: Z2 ${home}, Z0 ${tree}`)
  })
}

// The slice may sit in any clear corner (hub.mjs godPlacement) but never over a place marker, its
// label, a tree node point or the hub (stage centre), in the World Tree and all four region views.
for (const [width, height] of [[1280, 720], [360, 640]]) {
  check(`the god slice covers no marker, label, node or hub at ${width}x${height} in all five views`, {timeout: 180_000}, async t => {
    const world = offlineWorld('plain', 'pantheon')
    const p = await open(t, {width, height})
    await enterRoom(p)
    await p.waitForFunction(() => document.getElementById('homeRoom').dataset.godSlice === 'pack', null, {timeout: 40_000})
    let frames = (await wait(p)).frames
    const verify = async view => {
      frames = (await wait(p, frames)).frames
      await p.waitForTimeout(300)
      const m = await p.evaluate(() => {
        const t = document.querySelector('.roomTheatre').getBoundingClientRect()
        const box = n => { const r = n.getBoundingClientRect(); return {x: r.x - t.x, y: r.y - t.y, w: r.width, h: r.height} }
        const g = document.getElementById('godSlice')
        return {w: t.width, h: t.height, god: g && !g.hidden && getComputedStyle(g).display !== 'none' ? box(g) : null,
          label: box(document.getElementById('godSliceLabel')),
          markers: [...document.querySelectorAll('.roomBeacon')].flatMap(b => [{what: 'marker ' + b.getAttribute('aria-label'), ...box(b)},
            ...[...b.children].map((c, i) => ({what: `marker ${b.getAttribute('aria-label')} part ${i}`, ...box(c)}))]),
          // the drawn node under each marker: data-at is its point, as fractions of the theatre
          nodes: [...document.querySelectorAll('.roomBeacon')].map(b => ({id: b.getAttribute('aria-label'), at: b.dataset.at.split(',').map(Number)}))}
      })
      const where = `${view} ${width}x${height}`
      assert.ok(m.god, `${where}: the slice is shown`)
      const things = [...m.markers,
        ...m.nodes.map(n => ({what: 'node ' + n.id, x: n.at[0] * m.w - 22, y: n.at[1] * m.h - 22, w: 44, h: 44})),
        {what: 'hub (stage centre)', x: m.w / 2 - 28, y: m.h / 2 - 28, w: 56, h: 56},
        {what: 'god label', ...m.label}]
      assert.ok(things.length >= 7, `${where}: ${things.length} things checked`)
      for (const x of things) assert.equal(intersects(m.god, x), false, `${where}: slice ${JSON.stringify(m.god)} covers ${x.what} ${JSON.stringify(x)}`)
      if (width >= 1280) assert.ok(Math.abs(m.god.w - 160) < 1 && Math.abs(m.god.h - 120) < 1, `${where}: slice stays full size, got ${m.god.w}x${m.god.h}`)
    }
    await p.locator('#roomCanvas').focus()
    await p.keyboard.press('-')
    await p.locator('.roomComposition[data-zoom=Z0]').waitFor()
    await verify('Z0')
    for (const region of world.regions) {
      await p.locator(`.roomAnchors [data-anchor="${region}"]`).click()
      await p.locator('.roomComposition[data-zoom=Z1]').waitFor()
      await verify(region)
      await p.getByRole('button', {name: '← World tree', exact: true}).click()
      await p.locator('.roomComposition[data-zoom=Z0]').waitFor()
      frames = (await wait(p, frames)).frames
    }
  })
}

check('an actor pose repaints the picture without redoing the interface pass, then the room sleeps',
  {timeout: 120_000}, async t => {
  for (const style of ['3D', '2.5D']) {
    const p = await open(t, {reduced: false})
    await enterRoom(p)
    await p.waitForFunction(() => document.getElementById('homeRoom').dataset.godSlice === 'pack', null, {timeout: 40_000})
    if (style === '2.5D') await p.getByRole('button', {name: '2.5D', exact: true}).click()
    await p.waitForFunction(s => window.genieRoom?.actual === s && window.genieRoom.idle, style, {timeout: 30_000})
    await p.waitForTimeout(500)
    const before = await wait(p, 0)
    await p.getByLabel('Expression', {exact: true}).selectOption('6')
    await p.waitForFunction(f => window.genieRoom.frames >= f + 3, before.frames, {timeout: 20_000})
    const after = await wait(p, before.frames + 3)
    assert.ok(after.frames - before.frames >= 3, `${style}: the actor stepped through several exposures`)
    assert.ok(after.uiPasses - before.uiPasses <= 1, `${style}: ui passes ${before.uiPasses} -> ${after.uiPasses} for ${after.frames - before.frames} frames`)
    // A recentre is a camera move; the room must still settle and sleep after it.
    const canvas = p.locator('#roomCanvas')
    await canvas.focus()
    await p.keyboard.press('Home')
    await wait(p, 0)
    await p.waitForFunction(() => window.genieRoom.asleep, null, {timeout: 60_000})   // he breathes for LIFE_MS first
    const rest = await info(p)
    await p.waitForTimeout(1500)
    const slept = await info(p)
    assert.equal(slept.frames, rest.frames, `${style}: zero frames after settling`)
    assert.equal(slept.idle, true)
  }
})

check('after settling, no frame is scheduled in the normal (motion on) state either', {timeout: 90_000}, async t => {
  const p = await open(t, {reduced: false})
  await enterRoom(p)
  await p.waitForFunction(() => window.genieRoom?.source === 'glb-full', null, {timeout: 30_000})
  const alive = await info(p)
  await p.waitForTimeout(1500)
  assert.ok((await info(p)).frames > alive.frames, 'he walks in and breathes')
  assert.equal((await info(p)).uiPasses - alive.uiPasses <= 1, true, 'without redoing the interface pass')
  await p.waitForFunction(() => window.genieRoom.asleep, null, {timeout: 60_000})
  const a = await p.evaluate(() => ({f: window.genieRoom.frames, idle: window.genieRoom.idle, raf: window.rafCalls}))
  await p.waitForTimeout(3000)
  const b = await p.evaluate(() => ({f: window.genieRoom.frames, idle: window.genieRoom.idle, raf: window.rafCalls}))
  assert.equal(b.f - a.f, 0)
  assert.equal(b.idle, true)
  console.log('page rAF calls in 3 s at rest:', b.raf - a.raf)
})

check('the wheel zooms one level while the stage has focus and never otherwise', {timeout: 90_000}, async t => {
  const p = await open(t, {block3D: true})
  await enterRoom(p)
  await wait(p)
  const zoom = () => p.locator('.roomComposition').getAttribute('data-zoom')
  const box = await p.locator('#roomCanvas').boundingBox()
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await p.mouse.wheel(0, 120)
  await p.waitForTimeout(200)
  assert.equal(await zoom(), 'Z2', 'unfocused stage: the wheel is left to the page')
  await p.locator('#roomCanvas').focus()
  await p.mouse.wheel(0, 120)
  await p.locator('.roomComposition[data-zoom=Z0]').waitFor()
  await p.waitForTimeout(350)
  await p.mouse.wheel(0, -120)
  await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  assert.equal(await p.locator('#homeRoom').getAttribute('data-proposals'), '0')
})

// ---- opt-in measurements: reported, not the target-hardware gates --------------------------------
const MEASURE = process.env.HG_MEASURE === '1'
const measured = (name, options, fn) => (MEASURE ? check : (n, o, f) => test(n, {...o, skip: 'NOT_RUN: set HG_MEASURE=1'}, () => {}))(name, options, fn)

measured('idle CPU over 60 s with the room settled (headless software Chrome, this host)', {timeout: 150_000}, async t => {
  const p = await open(t, {reduced: false})
  await enterRoom(p)
  await p.waitForFunction(() => window.genieRoom?.idle && window.genieRoom.frames > 1, null, {timeout: 30_000})
  await p.waitForTimeout(1500)
  const cdp = await p.context().newCDPSession(p)
  await cdp.send('Performance.enable')
  const sample = async () => Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(m => [m.name, m.value]))
  const a = await sample(), frames0 = (await info(p)).frames
  await p.waitForTimeout(60_000)
  const b = await sample(), frames1 = (await info(p)).frames
  const busy = ((b.TaskDuration - a.TaskDuration) / (b.Timestamp - a.Timestamp)) * 100
  console.log(JSON.stringify({measure: 'idle_cpu_60s', renderer: 'headless Chrome, software GL, this host', pagePercent: +busy.toFixed(3),
    scriptPercent: +(((b.ScriptDuration - a.ScriptDuration) / (b.Timestamp - a.Timestamp)) * 100).toFixed(3), roomFrames: frames1 - frames0,
    proposedGate: '< 2 % on desktop'}))
  assert.equal(frames1 - frames0, 0)
})

measured('reflex: key press to first changed frame, in page (headless software Chrome, this host)', {timeout: 150_000}, async t => {
  const p = await open(t, {reduced: false})
  await enterRoom(p)
  await p.getByRole('button', {name: '2.5D', exact: true}).click()
  await p.waitForFunction(() => window.genieRoom?.actual === '2.5D' && window.genieRoom.idle, null, {timeout: 30_000})
  await p.locator('#roomCanvas').focus()
  const ms = await p.evaluate(async () => {
    const c = document.getElementById('roomCanvas'), out = []
    for (let i = 0; i < 40; i++) {
      await new Promise(r => setTimeout(r, 60))
      const f = window.genieRoom.frames, t0 = performance.now()
      c.dispatchEvent(new KeyboardEvent('keydown', {key: i % 2 ? 'ArrowLeft' : 'ArrowRight', bubbles: true, cancelable: true}))
      const t1 = performance.now()
      if (window.genieRoom.frames > f) out.push(t1 - t0)
    }
    return out
  })
  ms.sort((x, y) => x - y)
  const p95 = ms[Math.min(ms.length - 1, Math.ceil(ms.length * 0.95) - 1)]
  console.log(JSON.stringify({measure: 'reflex_key_to_frame', renderer: 'headless Chrome, software GL, 2.5D, this host', samples: ms.length,
    p50: +ms[Math.floor(ms.length / 2)].toFixed(2), p95: +p95.toFixed(2), proposedGate: 'p95 < 16 ms in page'}))
  assert.ok(ms.length >= 30, 'most key presses produced a changed frame inside the handler')
})
