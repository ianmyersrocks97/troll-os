// Live Playwright E2E integration for Focus 10 Genesis UI panels in real Chrome against
// the loopback HIVE Coordinator: verifies Interactive 12-Act Onboarding + Pack/Edition persistence (T06, T55),
// Needs-You Return Digest, Quiet Hours & Sensor Privacy Contract + Kill Switch (B4, B15, DEC-31),
// Public Projection & Verifier Calibration (T54, DEC-15), and zero page/console errors.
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

async function startCoordinator(stateDir, token, readyName = 'ready-focus10.json') {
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

test('Focus 10 Live Browser E2E: Onboarding (T06/T55), Sensors & Digest (B4/B15/DEC-31) & Projection (T54/DEC-15)', async (t) => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus10-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 'f10-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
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
  page.on('pageerror', (e) => pageErrors.push('pageerror: ' + e.message))
  page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Onboarding panel: refresh, complete act 1, switch pack to greek & edition to edition.pantheon, confirm completion preserved
  await page.fill('#command', 'onboarding')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgOnboardRefreshBtn')

  await page.click('#hgOnboardRefreshBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgOnboardProgress')?.textContent || ''
    return txt.includes('of 12 acts.') && txt.includes('End of onboarding acts.')
  })

  await page.click('#hgOnboardCompleteBtn')
  await page.waitForFunction(() => {
    const prog = document.querySelector('#hgOnboardProgress')?.textContent || ''
    const intro = document.querySelector('#hgOnboardActList [data-act-id="intro"]')?.textContent || ''
    return prog.includes('Completed 1 of 12 acts.') && intro.includes('done')
  })

  await page.selectOption('#hgOnboardPackSelect', 'greek')
  await page.waitForFunction(() => {
    const prog = document.querySelector('#hgOnboardProgress')?.textContent || ''
    return prog.includes('Pack: greek') && prog.includes('Completed 1 of 12 acts.')
  })

  await page.selectOption('#hgOnboardEditionSelect', 'edition.pantheon')
  await page.waitForFunction(() => {
    const prog = document.querySelector('#hgOnboardProgress')?.textContent || ''
    return prog.includes('Edition: edition.pantheon') && prog.includes('Completed 1 of 12 acts.')
  })

  // Re-fetch from coordinator to confirm completion, pack, and edition persisted
  await page.click('#hgOnboardRefreshBtn')
  await page.waitForFunction(() => {
    const prog = document.querySelector('#hgOnboardProgress')?.textContent || ''
    const intro = document.querySelector('#hgOnboardActList [data-act-id="intro"]')?.textContent || ''
    return (
      prog.includes('Completed 1 of 12 acts.')
      && prog.includes('Pack: greek')
      && prog.includes('Edition: edition.pantheon')
      && intro.includes('done')
    )
  })

  // 2. Sensors & Needs-You panel: set quiet hours, toggle microphone on, kill switch, refresh digest
  await page.fill('#command', 'sensors')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgSensorKillBtn')

  await page.fill('#hgQuietStartInput', '21')
  await page.fill('#hgQuietEndInput', '6')
  await page.click('#hgQuietSaveBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgQuietStatus')?.textContent || ''
    return txt.includes('21:00') && txt.includes('06:00')
  })

  await page.click('#hgSensorList button[data-action="toggle-sensor"][data-sensor="microphone"]')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgSensorIndicator')?.textContent || ''
    return txt.includes('Sensor active')
  })

  await page.click('#hgSensorKillBtn')
  await page.waitForFunction(() => {
    const ind = document.querySelector('#hgSensorIndicator')?.textContent || ''
    const audit = document.querySelector('#hgSensorAuditOut')?.textContent || ''
    return ind.includes('Sensors off') && audit.includes('pass: true')
  })

  const enabledStates = await page.$$eval(
    '#hgSensorList [data-sensor][data-enabled]',
    (nodes) => nodes.map((n) => [n.getAttribute('data-sensor'), n.getAttribute('data-enabled')])
  )
  assert.deepEqual(
    enabledStates,
    [
      ['camera', 'false'],
      ['microphone', 'false'],
      ['hand_pose', 'false'],
      ['room_sensor', 'false'],
    ],
    'all 4 sensors off after kill switch'
  )

  await page.click('#hgDigestRefreshBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgDigestList')?.textContent || ''
    return txt.includes('End of return digest.')
  })

  // 3. Projection & Calibration panel: refresh and assert schema, Valid, End of projection.
  await page.fill('#command', 'projection')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgProjRefreshBtn')

  await page.click('#hgProjRefreshBtn')
  await page.waitForFunction(() => {
    const sum = document.querySelector('#hgProjSummary')?.textContent || ''
    const val = document.querySelector('#hgProjValidation')?.textContent || ''
    return (
      sum.includes('hive-public-projection-v1')
      && sum.includes('End of projection.')
      && val.includes('Valid')
    )
  })
  const projSummaryText = await page.textContent('#hgProjSummary')
  assert.ok(projSummaryText.includes('hive-public-projection-v1'), 'renders projection schema')
  assert.ok(projSummaryText.includes('End of projection.'), 'renders end of projection marker')
  const projValidationText = await page.textContent('#hgProjValidation')
  assert.ok(projValidationText.includes('Valid'), 'renders Valid projection status')

  const calibText = await page.textContent('#hgCalibSummary')
  assert.ok(calibText.includes('End of calibration.'), 'renders calibration summary')

  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Focus 10 session')
})
