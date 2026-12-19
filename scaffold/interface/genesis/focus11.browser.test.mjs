// Live Playwright E2E integration for Focus 11 Genesis UI panels in real Chrome against
// the loopback HIVE Coordinator: verifies Capability Coverage & Schedule/Recipe Gates (W09c, U07, U04),
// Bounded Reforge Proposals, R3 Grants & 1-Step Rollback (W15),
// Device Mesh RT-X02/RT-X04 & Cosmetic Slot Editor (W14, W07a, D-PHONE),
// live HTTP 200 panel rendering, and zero page/console errors.
// Executed by Wave 2 once server.py, places.mjs, coordinator-client.mjs & HexGenieOS.html are wired.
import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { cityRequire } from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

async function startCoordinator(stateDir, token, readyName = 'ready-focus11.json') {
  mkdirSync(stateDir, { recursive: true })
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, readyName)
  try { rmSync(readyFile, { force: true }) } catch {}
  const logFd = openSync(logPath, 'a')
  const child = spawn(
    DBOS_PYTHON,
    [
      '-B', '-m', 'scaffold.coordinator.server',
      '--state-dir', stateDir,
      '--host', '127.0.0.1',
      '--port', '0',
      '--token', token,
      '--ready-file', readyFile,
      '--no-dbos',
    ],
    { cwd: REPO_ROOT, env: { ...process.env }, stdio: ['ignore', logFd, logFd] },
  )
  closeSync(logFd)

  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw Error(`Coordinator exited early (${child.exitCode}):\n${readFileSync(logPath, 'utf8')}`)
    }
    try {
      const info = JSON.parse(readFileSync(readyFile, 'utf8'))
      if (info.baseUrl) {
        const res = await fetch(info.baseUrl + '/api/health', { headers: { 'X-HG-Token': token } })
        if (res.ok) return { child, baseUrl: info.baseUrl, launchUrl: info.launchUrl, token }
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 120))
  }
  child.kill('SIGKILL')
  throw Error('Coordinator timed out waiting for ready-file:\n' + readFileSync(logPath, 'utf8'))
}

async function stopCoordinator(srv) {
  if (!srv?.child) return
  if (srv.child.exitCode === null) {
    await new Promise((resolveExit) => {
      srv.child.once('exit', () => resolveExit())
      srv.child.kill('SIGTERM')
      setTimeout(() => {
        if (srv.child.exitCode === null) srv.child.kill('SIGKILL')
        resolveExit()
      }, 4000)
    })
  }
}

async function rmDirRetry(dir) {
  for (let i = 0; i < 8; i++) {
    try { rmSync(dir, { recursive: true, force: true }); return } catch { await new Promise((r) => setTimeout(r, 150)) }
  }
}

let browser
before(async () => {
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('Focus 11 Live Browser E2E: Coverage (W09c/U07/U04), Reforge (W15) & Device Mesh + Cosmetic Slots (W14/W07a)', async (t) => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus11-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 'f11-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  const srv = await startCoordinator(stateDir, token)
  t.after(async () => {
    await stopCoordinator(srv)
    await rmDirRetry(workDir)
  })

  const ctx = await browser.newContext({ viewport: { width: 1180, height: 820 } })
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(35000)

  const pageErrors = []
  const failedApiResponses = []
  const okApiPaths = new Set()

  page.on('pageerror', (e) => pageErrors.push('pageerror: ' + e.message))
  page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })
  page.on('response', (res) => {
    const url = res.url()
    if (!url.includes('/api/v4/')) return
    const path = new URL(url).pathname
    if (res.status() === 200) okApiPaths.add(path)
    else failedApiResponses.push(`${res.status()} ${path}`)
  })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Coverage place: W09c 6-capability smoke + U07 schedule dependency gate + U04 recipe graph
  await page.fill('#command', 'coverage')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgCovRefreshBtn')

  await page.click('#hgCovRefreshBtn')
  await page.waitForFunction(() => {
    const smoke = document.querySelector('#hgCovSmokeOut')?.textContent || ''
    const sched = document.querySelector('#hgCovScheduleOut')?.textContent || ''
    const rcp = document.querySelector('#hgCovRecipesOut')?.textContent || ''
    return (
      smoke.includes('End of capability coverage.')
      && smoke.includes('model_calls: 0')
      && sched.includes('End of schedule gate.')
      && rcp.includes('End of recipe graph.')
    )
  })

  await page.click('#hgCovRunSmokeBtn')
  await page.waitForFunction(() => {
    const smoke = document.querySelector('#hgCovSmokeOut')?.textContent || ''
    return (
      smoke.includes('C02')
      && smoke.includes('C03')
      && smoke.includes('C07')
      && smoke.includes('C08')
      && smoke.includes('C09')
      && smoke.includes('C20')
      && smoke.includes('model_calls: 0')
    )
  })

  const schedText = await page.textContent('#hgCovScheduleOut')
  assert.ok(schedText.includes('X01') && schedText.includes('X02') && schedText.includes('X03'), 'renders U07 invariants')
  const rcpText = await page.textContent('#hgCovRecipesOut')
  assert.ok(rcpText.includes('stale_count:'), 'renders U04 stale_count')

  // 2. Reforge place: W15 forbidden zones, R3 grant notice, proposals list
  await page.fill('#command', 'reforge')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgReforgeRefreshBtn')

  const grantNoticeText = await page.textContent('#hgReforgeGrantNotice')
  assert.ok(
    grantNoticeText.includes('R3 Reforge code changes require an explicit user-signed Ed25519 grant — HIVE never auto-grants'),
    'renders explicit R3 Ed25519 grant notice'
  )

  await page.click('#hgReforgeRefreshBtn')
  await page.waitForFunction(() => {
    const zones = document.querySelector('#hgReforgeZonesOut')?.textContent || ''
    const props = document.querySelector('#hgReforgeProposalsOut')?.textContent || ''
    return zones.includes('Immutable Forbidden Zones') && props.includes('End of reforge proposals.')
  })

  // 3. Mesh place: W14 device mesh (D-PHONE software-verified banner, pairing challenge) + W07a cosmetic slot editor
  await page.fill('#command', 'mesh')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgMeshRefreshBtn')

  const hwText = await page.textContent('#hgMeshHardwareStatus')
  assert.ok(
    hwText.includes('Hardware status: software-verified (physical Pixel 10 deferred per D-PHONE)'),
    'renders software-verified D-PHONE notice'
  )

  await page.click('#hgMeshRefreshBtn')
  await page.waitForFunction(() => {
    const leases = document.querySelector('#hgMeshLeasesOut')?.textContent || ''
    const world = document.querySelector('#hgSlotsWorldOut')?.textContent || ''
    return leases.includes('End of device mesh.') && world.includes('End of slot catalog.')
  })

  await page.fill('#hgMeshDeviceNameInput', 'focus11-e2e-peer')
  await page.click('#hgMeshChallengeBtn')
  await page.waitForFunction(() => {
    const ch = document.querySelector('#hgMeshChallengeOut')?.textContent || ''
    return ch.includes('Pairing challenge')
  })

  await page.fill('#hgSlotIdInput', 'slot:position:S01')
  await page.fill('#hgSlotLabelInput', 'Navigator')
  await page.click('#hgSlotSaveBtn')
  await page.waitForFunction(() => {
    const st = document.querySelector('#hgSlotStatus')?.textContent || ''
    return st.includes('Navigator') && st.includes('Cosmetic display label only')
  })

  assert.deepEqual(failedApiResponses, [], 'all Focus 11 API requests returned HTTP 200')
  assert.ok(okApiPaths.has('/api/v4/coverage/smoke'), 'observed HTTP 200 /api/v4/coverage/smoke')
  assert.ok(okApiPaths.has('/api/v4/schedule/gate'), 'observed HTTP 200 /api/v4/schedule/gate')
  assert.ok(okApiPaths.has('/api/v4/recipes/graph'), 'observed HTTP 200 /api/v4/recipes/graph')
  assert.ok(okApiPaths.has('/api/v4/reforge/proposals'), 'observed HTTP 200 /api/v4/reforge/proposals')
  assert.ok(okApiPaths.has('/api/v4/mesh/status'), 'observed HTTP 200 /api/v4/mesh/status')
  assert.ok(okApiPaths.has('/api/v4/slots/world'), 'observed HTTP 200 /api/v4/slots/world')
  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Focus 11 session')
})
