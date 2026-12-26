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
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })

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
  await p.evaluate(() => {
    void globalThis.phoneGenie.refresh()
    void globalThis.phoneGenie.sendText('STOP')
  })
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
      await p.waitForFunction(() => document.getElementById('context-title')?.textContent === 'NEEDS APPROVAL', {timeout: 5000})
      await p.unroute('**/api/v4/phone/state', seedHandler)
    }
    await p.route(pattern, handler)
    await p.evaluate(trigger)
    await inFlight
    await p.click('#btn-stop')
    await p.waitForFunction(() => document.getElementById('conn-pill')?.textContent === 'STOPPED', {timeout: 5000})
    release()
    await p.waitForTimeout(200)
    await p.unroute(pattern, handler)
    assert.equal(await p.textContent('#conn-pill'), 'STOPPED', `delayed HTTP ${pattern} must not revert STOPPED`)
    assert.equal(held, true, `expected ${pattern} request to have been intercepted`)
    assert.notEqual(await p.textContent('#caption'), label)
  }
})

test('Live Coordinator /world-lite (1180x740): CPU 2.5D mode loads and empty live tasks clear demo work', async t => {
  const ctx = await browser.newContext({viewport: {width: 1180, height: 740}})
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })

  // Mock empty live /api/tasks to verify demo jobs/bots are cleared rather than retained [M3]
  await p.route('**/api/tasks', route => route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify({tasks: []})}))
  await p.setExtraHTTPHeaders({'X-HG-Token': ready.token})
  await p.goto(ready.baseUrl + '/world-lite')
  await p.waitForFunction(() => globalThis.ready === true)
  await p.waitForFunction(() => globalThis.liteDev.jobs.length === 0, {timeout: 5000})
  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'fp25d')
  assert.equal(await p.evaluate(() => globalThis.liteDev.bots.every(b => b.job === null && b.state === 'IDLE')), true, 'empty live /api/tasks must clear demo jobs from bots')
})
