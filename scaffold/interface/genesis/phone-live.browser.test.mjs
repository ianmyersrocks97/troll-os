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

async function waitReady(readyPath, timeoutMs = 60000) {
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

  await p.goto(ready.launchUrl)
  await p.goto(ready.baseUrl + '/phone')
  await p.waitForSelector('#app[data-ready="true"]')
  await p.waitForTimeout(250)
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
})

test('Live Coordinator /world-lite (1180x740): CPU 2.5D mode loads with zero errors', async t => {
  const ctx = await browser.newContext({viewport: {width: 1180, height: 740}})
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })

  // Set session cookie via fresh token? Use X-HG-Token header on initial navigation to /world-lite
  await p.setExtraHTTPHeaders({'X-HG-Token': ready.token})
  await p.goto(ready.baseUrl + '/world-lite')
  await p.waitForFunction(() => globalThis.ready === true)
  await p.waitForTimeout(250)
  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'fp25d')
})
