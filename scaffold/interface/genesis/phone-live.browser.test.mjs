// Live Coordinator Playwright test for /phone (390x844) and /world-lite (1180x740).
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {mkdtempSync, readFileSync, rmSync, existsSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const REPO = resolve(import.meta.dirname, '..', '..', '..')
const PY = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
let proc, tmpDir, ready, browser

async function waitReady(readyPath, timeoutMs = 120000) {
  const start = Date.now()
  while (Date.now() - start < timeoutMs) {
    if (existsSync(readyPath)) {
      const txt = readFileSync(readyPath, 'utf8').trim()
      if (txt) return JSON.parse(txt)
    }
    await new Promise(r => setTimeout(r, 150))
  }
  throw Error('Coordinator did not write ready file in time')
}

before(async () => {
  tmpDir = mkdtempSync(join(tmpdir(), 'hg-phone-live-'))
  const readyPath = join(tmpDir, 'ready.json')
  proc = spawn(PY, [
    '-B', '-m', 'scaffold.coordinator.server',
    '--state-dir', join(tmpDir, 'state'),
    '--port', '0',
    '--no-dbos',
    '--ready-file', readyPath,
  ], {cwd: REPO, env: {...process.env, PYTHONPATH: REPO}, stdio: ['ignore', 'pipe', 'pipe']})
  let stdout = '', stderr = ''
  proc.stdout.on('data', d => { stdout += d.toString() })
  proc.stderr.on('data', d => { stderr += d.toString() })
  try {
    ready = await waitReady(readyPath)
  } catch (e) {
    proc.kill()
    throw Error(e.message + '\nstdout: ' + stdout + '\nstderr: ' + stderr)
  }
  // Wait for HTTP /api/health to respond
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(ready.baseUrl + '/api/health', {headers: {'X-HG-Token': ready.token}})
      if (r.ok) break
    } catch {}
    await new Promise(r => setTimeout(r, 150))
  }
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})

after(async () => {
  await browser?.close()
  proc?.kill()
  if (tmpDir) try { rmSync(tmpDir, {recursive: true, force: true}) } catch {}
})

test('Live Coordinator /phone (390x844): command, queue, approval, STOP', async t => {
  const ctx = await browser.newContext({viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true})
  const p = await ctx.newPage()
  const errors = []
  let allowExpected503 = false
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => {
    if (m.type() !== 'error') return
    if (allowExpected503 && m.text().includes('503 (Service Unavailable)')) return
    errors.push(m.text())
  })

  await p.setExtraHTTPHeaders({'X-HG-Token': ready.token})
  await p.goto(ready.baseUrl + '/phone')
  await p.waitForSelector('#app[data-ready="true"]')
  await p.waitForFunction(() => document.getElementById('conn-pill')?.textContent === 'PC Local', {timeout: 15000})
  assert.equal(await p.textContent('#conn-pill'), 'PC Local')

  await p.fill('#cmd-input', 'Inspect photo crop')
  await p.click('#btn-send')
  await p.waitForFunction(() => document.getElementById('form-pill')?.textContent === 'tool-lens', {timeout: 5000})
  assert.equal(await p.textContent('#queue-pill'), '0 waiting on PC')

  await p.fill('#cmd-input', 'Delete old drafts')
  await p.click('#btn-send')
  await p.waitForFunction(() => document.getElementById('queue-pill')?.textContent === '1 waiting on PC', {timeout: 5000})

  await p.click('#card-actions button.primary')
  await p.waitForFunction(() => document.getElementById('form-pill')?.textContent === 'tool-orb', {timeout: 5000})
  assert.equal(await p.textContent('#context-title'), 'NEEDS APPROVAL')

  await p.click('#btn-stop')
  await p.waitForFunction(() => document.getElementById('conn-pill')?.textContent === 'STOPPED', {timeout: 5000})
  assert.equal(await p.textContent('#form-pill'), 'tool-shield')

  // HTTP transport ordering fence: pre-STOP delayed /state must not overwrite STOPPED UI [H5]
  let releaseDelayedPoll
  const delayedGate = new Promise(r => { releaseDelayedPoll = r })
  let heldOne = false
  const pollHandler = async route => {
    if (!heldOne) {
      heldOne = true
      await delayedGate
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ok: true, single_body: true, active_form: 'tool-desk', tool_form: 'desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 'old', effect_id: 'e', revision: 1, text: 'STALE_HTTP_POLL', tool_form: 'desk', active_form: 'tool-desk', state: 'active'}}),
      })
      return
    }
    await route.continue()
  }
  await p.route('**/api/v4/phone/state', pollHandler)
  const typedStopResp = p.waitForResponse(r => r.url().includes('/api/v4/phone/command') && r.request().method() === 'POST', {timeout: 10000})
  await p.evaluate(() => {
    void globalThis.phoneGenie.refresh()
    void globalThis.phoneGenie.sendText('STOP')
  })
  await typedStopResp
  await p.waitForFunction(() => document.getElementById('conn-pill')?.textContent === 'STOPPED', {timeout: 5000})
  releaseDelayedPoll()
  await p.waitForTimeout(200)
  await p.unroute('**/api/v4/phone/state', pollHandler)
  assert.equal(await p.textContent('#conn-pill'), 'STOPPED', 'delayed pre-STOP HTTP /state must not revert STOPPED')
  assert.notEqual(await p.textContent('#caption'), 'STALE_HTTP_POLL')

  // HTTP transport mutation fence: delayed sendCommand, approve, and resume started BEFORE STOP must NOT overwrite STOPPED [P1-1]
  for (const [pattern, trigger, label] of [
    ['**/api/v4/phone/command', () => { void globalThis.phoneGenie.sendText('Draft delayed') }, 'STALE_HTTP_CMD'],
    ['**/api/v4/phone/resume', () => { void globalThis.phoneGenie.resumeQueue() }, 'STALE_HTTP_RES'],
    ['**/api/v4/phone/approve', () => { document.querySelector('#card-actions button.primary').click() }, 'STALE_HTTP_APPR'],
  ]) {
    let release, markInFlight
    const gate = new Promise(r => { release = r })
    const inFlight = new Promise(r => { markInFlight = r })
    let held = false
    const handler = async route => {
      if (!held && !(route.request().postData() || '').includes('"STOP"')) {
        held = true
        markInFlight()
        await gate
        await route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({ok: true, single_body: true, active_form: 'tool-desk', tool_form: 'desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 'm1', effect_id: 'e1', revision: 1, text: label, tool_form: 'desk', active_form: 'tool-desk', state: 'active'}})})
        return
      }
      await route.continue()
    }
    if (pattern.endsWith('/approve')) {
      const seedHandler = route => route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({ok: true, single_body: true, active_form: 'tool-orb', tool_form: 'desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 'm-appr', effect_id: 'e1', revision: 1, text: 'Wait approve', tool_form: 'desk', active_form: 'tool-orb', state: 'waiting_approval'}})})
      await p.route('**/api/v4/phone/state', seedHandler)
      await p.evaluate(() => { void globalThis.phoneGenie.refresh() })
      await p.waitForFunction(() => document.getElementById('context-title')?.textContent === 'NEEDS APPROVAL' && Boolean(document.querySelector('#card-actions button.primary')), {timeout: 5000})
      await p.route(pattern, handler)
      await p.evaluate(trigger)
      await inFlight
      await p.unroute('**/api/v4/phone/state', seedHandler)
    } else {
      await p.route(pattern, handler)
      await p.evaluate(trigger)
      await inFlight
    }
    const loopStopResp = p.waitForResponse(r => r.url().includes('/api/v4/phone/stop') && r.request().method() === 'POST', {timeout: 10000})
    await p.click('#btn-stop')
    await loopStopResp
    await p.waitForFunction(() => document.getElementById('conn-pill')?.textContent === 'STOPPED', {timeout: 5000})
    release()
    await p.waitForTimeout(200)
    await p.unroute(pattern, handler)
    assert.equal(await p.textContent('#conn-pill'), 'STOPPED', `delayed HTTP ${pattern} must not revert STOPPED`)
    assert.equal(held, true, `expected ${pattern} request to have been intercepted`)
    assert.notEqual(await p.textContent('#caption'), label)
  }

  // P1-C: Overlapping mutation started during STOP is rejected, and delayed pre-STOP resume after 503 incomplete_stop is fenced
  let relRes, markRes, relStop, markStop
  const gRes = new Promise(r => { relRes = r }), fRes = new Promise(r => { markRes = r })
  const gStop = new Promise(r => { relStop = r }), fStop = new Promise(r => { markStop = r })
  let resHits = 0, stopHeld = false
  const resHandler = async route => {
    resHits += 1
    markRes()
    await gRes
    await route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({ok: true, single_body: true, active_form: 'tool-desk', tool_form: 'desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 'r5', effect_id: 'e5', revision: 1, text: 'STALE_FAIL_STOP_RES', tool_form: 'desk', active_form: 'tool-desk', state: 'active'}})})
  }
  const stopFailHandler = async route => {
    if (!stopHeld) {
      stopHeld = true
      markStop()
      await gStop
      await route.fulfill({status: 503, contentType: 'application/json', body: JSON.stringify({ok: false, error_code: 'incomplete_stop', detail: 'boom'})})
      return
    }
    await route.continue()
  }
  await p.route('**/api/v4/phone/resume', resHandler)
  await p.route('**/api/v4/phone/stop', stopFailHandler)
  await p.evaluate(() => { void globalThis.phoneGenie.resumeQueue() })
  await fRes
  await p.click('#btn-stop')
  await fStop
  await p.evaluate(async () => { await globalThis.phoneGenie.resumeQueue() })
  assert.equal(resHits, 1, 'overlapping HTTP resume during STOP must be rejected before reaching fetch')
  allowExpected503 = true
  relStop()
  await p.waitForFunction(() => document.getElementById('conn-pill')?.textContent === 'STOPPED · Disconnected', {timeout: 5000})
  allowExpected503 = false
  relRes()
  await p.waitForTimeout(200)
  await p.unroute('**/api/v4/phone/resume', resHandler)
  await p.unroute('**/api/v4/phone/stop', stopFailHandler)
  assert.equal(resHits, 1, 'overlapping resume must not reach network during STOP')
  assert.equal(await p.textContent('#conn-pill'), 'STOPPED · Disconnected', 'delayed resume after 503 incomplete_stop must not restore PC Local')
  assert.notEqual(await p.textContent('#caption'), 'STALE_FAIL_STOP_RES')

  // P2-2 / P2-1: HTTP 200 with ok:false, malformed JSON, missing stop_latched, contradictory or nested error STOP must reject
  for (const [label, body] of [
    ['ok_false', JSON.stringify({ok: false, error: 'bad stop'})],
    ['bad_json', 'not-json{'],
    ['missing_latch', JSON.stringify({ok: true})],
    ['contradictory', JSON.stringify({ok: true, stop_latched: false, disposition: 'stopped', incomplete: true})],
    ['nested_phone_errors', JSON.stringify({ok: true, stop_latched: true, stop_result: {phone_stop: {errors: ['failed']}}})],
    ['nested_ok_false', JSON.stringify({ok: true, stop_latched: true, stop_result: {ok: false}})],
    ['pause_errors_str', JSON.stringify({ok: true, stop_latched: true, stop_result: {pause_errors: 'stuck'}})],
    ['phone_error_obj', JSON.stringify({ok: true, stop_latched: true, stop_result: {phone_stop: {error: {message: 'failed'}}}})],
    ['stop_incomplete_flag', JSON.stringify({ok: true, stop_latched: true, stop_incomplete: true, stop_errors: ['x']})],
    ['stop_result_null', JSON.stringify({ok: true, stop_latched: true, stop_result: null})],
    ['stopped_false', JSON.stringify({ok: true, stop_latched: true, stop_result: {stopped: false}})],
    ['safe_mode_drain_errors', JSON.stringify({ok: true, stop_latched: true, stop_result: {safe_mode: {drain_errors: [{lease_id: 'l1', error: 'boom'}]}}})],
    ['safe_mode_inactive', JSON.stringify({ok: true, stop_latched: true, stop_result: {safe_mode: {active: false}}})],
    ['safe_mode_night_unpaused', JSON.stringify({ok: true, stop_latched: true, stop_result: {safe_mode: {night_jobs_paused: false}}})],
  ]) {
    const badStop = route => route.fulfill({status: 200, contentType: 'application/json', body})
    await p.route('**/api/v4/phone/stop', badStop)
    const badResp = p.waitForResponse(r => r.url().includes('/api/v4/phone/stop') && r.request().method() === 'POST', {timeout: 5000})
    await p.click('#btn-stop')
    await badResp
    await p.waitForFunction(() => /Disconnected/.test(document.getElementById('conn-pill')?.textContent || ''), {timeout: 5000})
    await p.unroute('**/api/v4/phone/stop', badStop)
    assert.notEqual(await p.textContent('#conn-pill'), 'PC Local', `HTTP 200 STOP (${label}) must never report PC Local`)
    assert.match(await p.textContent('#conn-pill'), /Disconnected/, `HTTP 200 STOP (${label}) must show Disconnected`)
  }
  // P1-2: Live poll after failed STOP preserves STOP INCOMPLETE until clean STOP succeeds
  await p.evaluate(async () => { await globalThis.phoneGenie.refresh() })
  assert.equal(await p.textContent('#conn-pill'), 'STOP INCOMPLETE')
  const cleanResp = p.waitForResponse(r => r.url().includes('/api/v4/phone/stop') && r.request().method() === 'POST', {timeout: 5000})
  await p.click('#btn-stop')
  await cleanResp
  await p.waitForFunction(() => document.getElementById('conn-pill')?.textContent === 'STOPPED', {timeout: 5000})
  assert.equal(await p.evaluate(() => globalThis.phoneGenie.incompleteStop), null)
})

test('Live Coordinator /world-lite (1180x740): CPU 2.5D mode loads and empty live tasks clear demo work', async t => {
  const ctx = await browser.newContext({viewport: {width: 1180, height: 740}})
  const p = await ctx.newPage()
  const errors = []
  let allowExpected503 = false
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => {
    if (m.type() !== 'error') return
    if (allowExpected503 && m.text().includes('503 (Service Unavailable)')) return
    errors.push(m.text())
  })

  // Mock empty live /api/tasks to verify demo jobs/bots are cleared rather than retained [M3]
  await p.route('**/api/tasks', route => route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({tasks: []})}))
  await p.setExtraHTTPHeaders({'X-HG-Token': ready.token})
  await p.goto(ready.baseUrl + '/world-lite')
  await p.waitForFunction(() => globalThis.ready === true)
  await p.waitForFunction(() => globalThis.liteDev.jobs.length === 0, {timeout: 5000})
  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'fp25d')
  assert.equal(await p.evaluate(() => globalThis.liteDev.bots.every(b => b.job === null && b.state === 'IDLE')), true, 'empty live /api/tasks must clear demo jobs from bots')
})
