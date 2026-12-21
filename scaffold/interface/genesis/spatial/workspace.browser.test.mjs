// H3 in a real page (Chrome, software GL). Local file only; no network.
// The wait corridor is read-only: it observes a surface a harness reports and issues nothing.
// Real clocks here (the exact 799/801/3999/4001/9999/10001 boundaries are in workspace.test.mjs
// with an injected clock); this file proves the wiring: words, label, one timer per threshold,
// no frames, no commands, hidden/teardown, and the Z3 cursor.
// A filter that selects nothing must fail loudly, not pass.
import assert from 'node:assert/strict'
import {after, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'

let ran = 0
process.on('exit', () => { if (!ran) { console.error('workspace.browser.test.mjs: zero tests ran'); process.exitCode = 1 } })
const check = (name, options, fn) => test(name, options, (...a) => { ran++; return fn(...a) })

const html = process.env.HG_ATLAS_HTML ? pathToFileURL(process.env.HG_ATLAS_HTML) : new URL('../Pantheon.local.html', import.meta.url)
const {chromium} = cityRequire('playwright')
let browser
const launch = async () => (browser ??= await chromium.launch({channel: 'chrome', args: ['--disable-background-networking',
  '--disable-extensions', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']}))
after(() => browser?.close())

async function open(t, {width = 1132, height = 780, hook = true} = {}) {
  const ctx = await (await launch()).newContext({offline: true, serviceWorkers: 'block', reducedMotion: 'reduce', viewport: {width, height}})
  const p = await ctx.newPage()
  const problems = []
  p.on('request', r => { if (/^(https?|wss?):/i.test(r.url())) problems.push('external request') })
  p.on('console', m => { if (m.type() === 'error') problems.push(m.text().slice(0, 156)) })
  p.on('pageerror', e => problems.push(e.message))
  t.after(async () => { await ctx.close(); assert.deepEqual(problems, []) })
  await p.addInitScript(({hook}) => {
    const original = HTMLCanvasElement.prototype.getContext
    window.noGL = true
    // The observe entry exists only when the page asks for the test hook; the product page never does.
    if (hook) window.genieRoomTest = true
    window.rafCalls = 0; window.effects = 0; window.rafStacks = []
    const raf = window.requestAnimationFrame.bind(window)
    window.requestAnimationFrame = fn => { window.rafCalls++; window.rafStacks.push(new Error().stack.split('\n').slice(2, 5).join(' < ').replace(/file:[^ )]*\//g, '')); return raf(fn) }
    // Anything that could reach out: counted, and the test asserts zero.
    const count = (obj, name) => { const f = obj?.[name]; if (f) obj[name] = function () { window.effects++; return f.apply(this, arguments) } }
    count(window, 'fetch'); count(window, 'open'); count(navigator, 'sendBeacon'); count(XMLHttpRequest.prototype, 'open')
    const WS = window.WebSocket; window.WebSocket = function () { window.effects++; return new WS(...arguments) }
    HTMLCanvasElement.prototype.getContext = function (kind) {
      if (kind === 'webgl2' && window.noGL) return null
      return original.apply(this, arguments)
    }
  }, {hook})
  p.setDefaultTimeout(18_000)
  await p.goto(html.href)
  await p.waitForSelector('body[data-ready="true"]')
  await p.evaluate(() => document.fonts.ready)
  await p.locator('#command').focus()
  await p.keyboard.type('room')
  await p.keyboard.press('Enter')
  await p.locator('#homeRoom').waitFor()
  await p.waitForFunction(() => window.genieRoom?.idle && document.getElementById('homeRoom').dataset.art !== 'loading')
  return p
}
const zone = p => p.locator('.roomComposition').getAttribute('data-zoom')
const slot = p => p.locator('.roomComposition').getAttribute('data-slot')
const phase = p => p.locator('#homeRoom').getAttribute('data-wait')
const box = p => p.locator('.roomWait')
const observe = (p, e) => p.evaluate(e => window.genieRoomObserve(e), e)
async function openNotes(p) {
  await p.getByRole('button', {name: 'Open Notes', exact: true}).click()
  await p.locator('[data-zoom=Z3]').waitFor()
}
// Node-side polling: Playwright's own in-page polling uses requestAnimationFrame and would count as frames.
async function untilPhase(p, want, timeout = 14_000) {
  const end = Date.now() + timeout
  while (Date.now() < end) { if (await phase(p) === want) return; await p.waitForTimeout(20) }
  assert.fail('never reached ' + want + ', at ' + await phase(p))
}
const wstat = p => p.evaluate(() => window.genieRoom.wait)

check('task cursor: the Z3 place and its child survive Z3 -> Z2 -> Z3 by the Back button, with the keys left as they were, and through the World tree', {timeout: 90_000}, async t => {
  const p = await open(t)
  const key = async k => { await p.locator('#roomCanvas').focus(); await p.keyboard.press(k) }
  // No history: no way back is offered.
  assert.equal(await p.locator('.roomResumeWork').isVisible(), false)
  await openNotes(p)
  const notes = await slot(p)
  // Go one level down inside the place: a child domain (the cursor is not just "the first place").
  await p.getByRole('button', {name: 'All places', exact: true}).click()
  await p.locator('.roomPlaceList .roomChild').first().click()
  await p.waitForFunction(first => document.querySelector('.roomComposition').dataset.slot !== first, notes)
  const child = await slot(p)
  assert.match(child, /^slot:domain:/)
  assert.equal(await p.locator('.roomResumeWork').isVisible(), false, 'in Z3 the button is not offered')
  await key('-')
  await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  const back = p.locator('.roomResumeWork')
  assert.equal(await back.isVisible(), true, 'Z2 offers the way back')
  assert.match(await back.innerText(), /^Back to /)
  await key('+'); await p.waitForTimeout(200)
  assert.equal(await zone(p), 'Z2', 'the existing rule stands: + from the Home Room stays in the Home Room')
  await back.click(); await p.locator('.roomComposition[data-zoom=Z3]').waitFor()
  assert.equal(await slot(p), child, 'button: same child domain')
  // By keyboard alone: Tab to the button and press Enter.
  await key('-'); await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  await back.focus(); await p.keyboard.press('Enter'); await p.locator('.roomComposition[data-zoom=Z3]').waitFor()
  assert.equal(await slot(p), child, 'keyboard: same child domain')
  // Through the World tree and back: Z3 -> Z2 -> Z0 -> Z2 -> Z3.
  await key('-'); await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  await key('-'); await p.locator('.roomComposition[data-zoom=Z0]').waitFor()
  await key('+'); await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  await back.click(); await p.locator('.roomComposition[data-zoom=Z3]').waitFor()
  assert.equal(await slot(p), child, 'through Z0: same child domain')
  // Choosing another place replaces the cursor; the button then returns to the new one.
  await p.getByRole('button', {name: 'All places', exact: true}).click()
  await p.locator('.roomPlaceList [data-slot]:not(.roomChild)').nth(3).click()
  await p.locator('.roomComposition[data-zoom=Z3]').waitFor()
  const other = await slot(p)
  assert.notEqual(other, child)
  await key('-'); await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  await back.click(); await p.locator('.roomComposition[data-zoom=Z3]').waitFor()
  assert.equal(await slot(p), other, 'the newer cursor wins')
  assert.equal(await p.locator('#homeRoom').getAttribute('data-proposals'), '0')
})

check('task cursor, stale: a stopped room offers no Back control; resuming brings it back to the same place', {timeout: 60_000}, async t => {
  const p = await open(t)
  await openNotes(p)
  const notes = await slot(p)
  await p.locator('#roomCanvas').focus(); await p.keyboard.press('-')
  await p.locator('.roomComposition[data-zoom=Z2]').waitFor()
  const back = p.locator('.roomResumeWork')
  assert.equal(await back.isVisible(), true)
  await p.getByRole('button', {name: 'Stop', exact: true}).click()
  await p.waitForFunction(() => document.getElementById('homeRoom').dataset.paused === 'true')
  assert.equal(await back.isVisible(), false, 'stopped: the control is gone, not left dead')
  await p.getByRole('button', {name: 'Resume view', exact: true}).click()
  await p.waitForFunction(() => document.getElementById('homeRoom').dataset.paused === 'false')
  assert.equal(await back.isVisible(), true, 'resumed: the cursor was kept')
  await back.click(); await p.locator('.roomComposition[data-zoom=Z3]').waitFor()
  assert.equal(await slot(p), notes)
})

check('wait, cold launch: nothing before 800 ms, corridor after, chip at 4 s, abort at 10 s; honest label; no frames, no commands', {timeout: 90_000}, async t => {
  const p = await open(t)
  await openNotes(p)
  await p.waitForTimeout(2500) // the Z3 entrance and the desk engine's one-off page load settle; only frames after this are the wait's
  while (!(await p.evaluate(() => window.genieRoom.idle))) await p.waitForTimeout(50)
  const before = await p.evaluate(() => ({raf: window.rafCalls, frames: window.genieRoom.frames, hash: location.hash}))
  const t0 = Date.now()
  assert.equal(await observe(p, {type: 'launch', role: 'image', source: 'harness'}), true)
  assert.equal(await phase(p), 'launching')
  assert.equal((await wstat(p)).timer, true, 'one timer is set for the 800 ms threshold')
  assert.equal(await box(p).isVisible(), false, 'nothing shown while the launch has not exceeded 800 ms')
  await untilPhase(p, 'corridor')
  const corridorAt = Date.now() - t0
  assert.ok(corridorAt >= 790 && corridorAt < 2500, 'corridor at ' + corridorAt + ' ms')
  assert.equal(await box(p).isVisible(), true)
  let words = await box(p).innerText()
  assert.match(words, /Poseidon/); assert.match(words, /opening the workspace/)
  assert.match(words, /Fixture · Simulated wait/, 'offline harness event is a fixture, never Live')
  assert.doesNotMatch(words, /Live|%|\bspinner\b/)
  assert.equal(await box(p).locator('.roomTruth').getAttribute('data-panel-truth'), 'fixture')
  assert.equal(await box(p).getByRole('button').isVisible(), false, 'no chip yet')
  await untilPhase(p, 'chip')
  const chipAt = Date.now() - t0
  assert.ok(chipAt >= 3990 && chipAt < 6000, 'chip at ' + chipAt + ' ms')
  assert.equal(await box(p).getByRole('button', {name: 'Stop watching', exact: true}).isVisible(), true)
  assert.match(await box(p).innerText(), /nothing is cancelled/)
  await untilPhase(p, 'aborted')
  const abortAt = Date.now() - t0
  assert.ok(abortAt >= 9990 && abortAt < 12000, 'abort at ' + abortAt + ' ms')
  assert.match(await box(p).innerText(), /did not appear within 10 s/)
  // Observation only: still in the same place, nothing sent, nothing opened, no frames, and a timer per threshold at most.
  assert.equal(await zone(p), 'Z3')
  assert.equal(await slot(p), 'slot:place:P05')
  await p.waitForTimeout(1500)
  const after = await p.evaluate(() => ({raf: window.rafCalls, frames: window.genieRoom.frames, hash: location.hash, effects: window.effects,
    proposals: document.getElementById('homeRoom').dataset.proposals, panel: document.getElementById('homeRoom') !== null}))
  assert.equal(after.effects, 0, 'no fetch, open, beacon, XHR or WebSocket')
  assert.equal(after.hash, before.hash); assert.equal(after.proposals, '0'); assert.equal(after.panel, true)
  assert.equal(after.raf, before.raf, 'the wait scheduled no frame: ' + JSON.stringify(await p.evaluate(n => window.rafStacks.slice(n), before.raf)))
  assert.equal(after.frames, before.frames, 'the room drew no frame')
  assert.deepEqual(await wstat(p), {phase: 'aborted', timer: false}, 'no timer after the wait ended')
})

check('wait, utterance end: feedback at once, no timer, ends on the surface; a seen fixture surface is still never Live', {timeout: 60_000}, async t => {
  const p = await open(t)
  await openNotes(p)
  await observe(p, {type: 'utterance_end', role: 'plan', source: 'harness'})
  assert.equal(await phase(p), 'feedback')
  assert.equal(await box(p).isVisible(), true, 'visible with no delay')
  assert.match(await box(p).innerText(), /Athena is thinking/)
  await p.waitForTimeout(1200)
  assert.equal(await phase(p), 'feedback', 'no 800 ms rule for an utterance')
  assert.deepEqual(await wstat(p), {phase: 'feedback', timer: false}, 'no timer for the utterance wait')
  await observe(p, {type: 'surface'})
  assert.equal(await phase(p), 'ready')
  const words = await box(p).innerText()
  assert.match(words, /appeared/); assert.match(words, /Fixture/); assert.doesNotMatch(words, /Live/)
  await box(p).getByRole('button', {name: 'Dismiss', exact: true}).click()
  assert.equal(await phase(p), 'idle'); assert.equal(await box(p).isVisible(), false)
})

check('wait: a surface that arrives early never shows the corridor; the corridor is only in the Z3 view', {timeout: 60_000}, async t => {
  const p = await open(t)
  await observe(p, {type: 'launch', role: 'craft', source: 'harness'})
  await p.waitForTimeout(1000)
  assert.equal(await phase(p), 'corridor')
  assert.equal(await p.locator('.roomWait').count() > 0 && await box(p).isVisible(), false, 'Home Room (Z2): the box is not shown')
  await openNotes(p)
  assert.equal(await box(p).isVisible(), true, 'entering Z3 shows the running wait')
  await observe(p, {type: 'surface'})
  assert.equal(await phase(p), 'ready')
  assert.equal(await box(p).isVisible(), true, 'a surface after the corridor shows the result')
  assert.equal(await box(p).locator('.roomTruth').getAttribute('data-panel-truth'), 'fixture')
  await observe(p, {type: 'launch', role: 'craft', source: 'harness'})
  await observe(p, {type: 'surface'})
  assert.equal(await phase(p), 'ready')
  assert.equal(await box(p).isVisible(), false, 'a surface inside 800 ms flashes nothing')
})

check('wait: an unknown or hostile role renders as "Unknown role", with no crash and no echo', {timeout: 60_000}, async t => {
  const p = await open(t)
  await openNotes(p)
  for (const role of ['<img src=x onerror=window.pwned=1>', '__proto__', 'x'.repeat(4000), 42, '']) {
    await observe(p, {type: 'utterance_end', role, source: 'harness'})
    const text = await box(p).innerText()
    assert.match(text, /Unknown role/)
    assert.doesNotMatch(text, /onerror|__proto__|xxxx/)
    assert.equal(await box(p).locator('img').count(), 0)
  }
  assert.equal(await p.evaluate(() => window.pwned), undefined)
  await observe(p, {type: 'utterance_end', role: 'sound', source: 'harness'})
  assert.match(await box(p).innerText(), /Role · .* · /)
  assert.doesNotMatch(await box(p).innerText(), /Unknown role/, 'a launch role is named')
})

check('trust: a page-reachable observation that says source:"harness" is never Live; the product page has no observe entry', {timeout: 60_000}, async t => {
  // Product page: no test flag, so no entry point on window at all.
  const plain = await open(t, {hook: false})
  assert.equal(await plain.evaluate(() => typeof window.genieRoomObserve), 'undefined', 'no observe entry in the product page')
  assert.equal(await plain.evaluate(() => window.genieRoomObserve?.({type: 'launch', source: 'harness'}) ?? 'unreachable'), 'unreachable')
  // Test page: self-asserted trust never yields Live. (The connected-coordinator case is in workspace.test.mjs:
  // this offline Local build cannot be made to connect, so here the label is Fixture for both reasons.)
  const p = await open(t)
  await openNotes(p)
  const attacks = [{type: 'launch', role: 'image', source: 'harness'}, {type: 'launch', role: 'image', source: 'harness', verified: true, live: true, trusted: true},
    {type: 'utterance_end', role: 'plan', source: 'harness', verified: true}]
  for (const attack of attacks) {
    await observe(p, attack)
    await p.waitForTimeout(900) // past the quiet window, so the box and its label are on screen
    await observe(p, {type: 'surface', source: 'harness', verified: true})
    assert.equal(await phase(p), 'ready')
    const label = box(p).locator('.roomTruth')
    assert.equal(await label.getAttribute('data-panel-truth'), 'fixture', JSON.stringify(attack))
    assert.doesNotMatch(await box(p).innerText(), /Live/)
  }
})

check('wait: hidden pauses the timer without losing the state; closing the room stops it', {timeout: 60_000}, async t => {
  const p = await open(t)
  await openNotes(p)
  await observe(p, {type: 'launch', role: 'image', source: 'harness'})
  await p.evaluate(() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); document.dispatchEvent(new Event('visibilitychange')) })
  assert.deepEqual(await wstat(p), {phase: 'launching', timer: false}, 'hidden: the timer is cleared')
  await p.waitForTimeout(1300)
  assert.equal(await phase(p), 'launching', 'hidden: nothing fired, nothing changed')
  await p.evaluate(() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => false}); document.dispatchEvent(new Event('visibilitychange')) })
  assert.equal(await phase(p), 'corridor', 'visible again: the clock decides')
  assert.deepEqual(await wstat(p), {phase: 'corridor', timer: true})
  await p.locator('#roomCanvas').focus()
  await p.keyboard.press('Escape') // back to the desk: the room is closed
  await p.locator('#homeRoom').waitFor({state: 'detached'})
  await p.waitForTimeout(1500)
  assert.equal(await p.evaluate(() => typeof window.genieRoomObserve), 'undefined', 'closed: nothing is observed')
})
