// Live Playwright E2E integration for Focus 9 Genesis UI panels in real Chrome against
// the loopback HIVE Coordinator: verifies Inspect Layer (B22), Weekly Report (B18),
// User Routing Override + Undo (B11) & Shadow Router (D10), DEC-28 30-Day Holding + Restore,
// Spec v4 §5.1 16 GB VRAM Fit-Trial Model Seats, and zero page/console errors.
// Executed by Wave 2 once server.py, places.mjs, coordinator-client.mjs & HexGenieOS.html are wired.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { cityRequire } from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

async function startCoordinator(stateDir, token, readyName = 'ready-focus9.json') {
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
  await stopCoordinator({ child })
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

test('Focus 9 Live Browser E2E: Inspect (B22/B18/B11), Holding (DEC-28) & Model Seats (§5.1)', async (t) => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus9-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 'f9-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  let srv, browser
  t.after(async () => {
    try {
      await browser?.close()
    } finally {
      await stopCoordinator(srv)
      await rmDirRetry(workDir)
    }
  })
  srv = await startCoordinator(stateDir, token)
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
  const ctx = await browser.newContext({ viewport: { width: 1180, height: 820 } })
  const page = await ctx.newPage()
  page.setDefaultTimeout(35000)
  const pageErrors = []
  page.on('pageerror', (e) => pageErrors.push('pageerror: ' + e.message))
  page.on('console', (m) => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 0. Perform a real /api/v4/route call so B22 inspect has a fresh live routing record
  const routeRes = await fetch(srv.baseUrl + '/api/v4/route', {
    method: 'POST',
    headers: { 'X-HG-Token': token, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      text: 'focus9 inspect smoke query',
      confidence: 0.4,
      action_id: 'f9-e2e-route-1',
    }),
  })
  assert.equal(routeRes.ok, true, `expected /api/v4/route 200, got ${routeRes.status}`)

  // 1. Inspect panel: B22 one-gesture inspect + B18 weekly report + B11 override & undo
  await page.fill('#command', 'inspect')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgInspectToggleBtn')

  const initiallyHidden = await page.$eval('#hgInspectDetail', (el) => el.hidden)
  assert.equal(initiallyHidden, true, 'B22 inspect detail starts collapsed')

  await page.click('#hgInspectToggleBtn')
  await page.waitForFunction(() => {
    const el = document.querySelector('#hgInspectDetail')
    const txt = el?.textContent || ''
    return el && !el.hidden && txt.includes('f9-e2e-route-1') && txt.includes('End of inspect.')
  })
  const inspectText = await page.textContent('#hgInspectDetail')
  assert.ok(inspectText.includes('f9-e2e-route-1'), 'action_id rendered in inspect detail')
  assert.ok(inspectText.includes('Mode:'), 'mode rendered in inspect detail')
  assert.ok(inspectText.includes('$0.00'), 'zero cost rendered in inspect detail')
  assert.ok(inspectText.includes('Why:'), 'why_spoken rendered in inspect detail')
  assert.ok(inspectText.includes('Shadow prediction:'), 'shadow prediction rendered in inspect detail')

  const shadowText = await page.textContent('#hgShadowSummary')
  assert.ok(shadowText.includes('D10'), 'D10 non-auto-promotion note rendered')

  // B18 Weekly report
  await page.click('#hgWeeklyReportBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgWeeklyReportOut')?.textContent || ''
    return txt.includes('Weekly Capability Report (B18)') && txt.includes('End of weekly report.')
  })
  const weeklyText = await page.textContent('#hgWeeklyReportOut')
  assert.ok(weeklyText.includes('Learned:'), 'weekly report shows Learned')
  assert.ok(weeklyText.includes('Now zero-model:'), 'weekly report shows Now zero-model')
  assert.ok(weeklyText.includes('Retired:'), 'weekly report shows Retired')
  assert.ok(weeklyText.includes('under 60s'), 'weekly report confirms <60s budget')

  // B11 Override + Undo round-trip
  await page.fill('#hgOverrideKeyInput', 'f9_e2e_override_key')
  await page.selectOption('#hgOverrideModeSelect', 'decline')
  await page.click('#hgOverrideApplyBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgOverrideStatus')?.textContent || ''
    return txt.includes('f9_e2e_override_key') && txt.includes('decline')
  })

  await page.click('#hgOverrideUndoBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgOverrideStatus')?.textContent || ''
    return txt.includes('Override undo')
  })

  // 2. Holding panel: DEC-28 30-day hold + restore round-trip
  await page.fill('#command', 'holding')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgHoldBtn')

  await page.fill('#hgHoldItemInput', 'f9-e2e-note-1')
  await page.fill('#hgHoldReasonInput', 'superseded e2e draft')
  await page.click('#hgHoldBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgHoldingList')?.textContent || ''
    return txt.includes('f9-e2e-note-1') && txt.includes('P07_HOLDING')
  })

  await page.click('#hgHoldingRefreshBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgHoldingList')?.textContent || ''
    return txt.includes('f9-e2e-note-1') && txt.includes('End of holding list.')
  })

  await page.click('#hgHoldingList button[data-action="restore"][data-item-id="f9-e2e-note-1"]')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgHoldingList')?.textContent || ''
    return txt.includes('f9-e2e-note-1') && txt.includes('RESTORED')
  })

  // Re-fetch from coordinator to confirm persisted RESTORED state
  await page.click('#hgHoldingRefreshBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgHoldingList')?.textContent || ''
    return txt.includes('f9-e2e-note-1') && txt.includes('RESTORED') && txt.includes('End of holding list.')
  })

  // 3. Model Seats panel: Spec v4 §5.1 16 GB VRAM Fit-Trial Seats
  await page.fill('#command', 'models')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgModelSeatsRefreshBtn')

  await page.click('#hgModelSeatsRefreshBtn')
  await page.waitForFunction(() => {
    const txt = document.querySelector('#hgModelSeatsTable')?.textContent || ''
    return txt.includes('End of model seats.') && txt.includes('Model file review pending')
  })
  const seatsText = await page.textContent('#hgModelSeatsTable')
  assert.ok(seatsText.includes('gpt-oss-20b') || seatsText.includes('evicted_on_demand'), 'renders evicted_on_demand seat')
  assert.ok(seatsText.includes('Qwen4-35B-A3B') || seatsText.includes('long_context_video'), 'renders long_context_video seat')
  const held = '#hgModelSeatsTable [data-seat-id="long_context_video"]'
  assert.equal(await page.getAttribute(held, 'data-license-gate'), 'blocked_pending_artifact_review')
  assert.match(await page.textContent(held), /Blocked · Model file review pending/)
  const daily = await page.textContent('#hgModelSeatsTable [data-seat-id="daily_coexistence"]')
  assert.match(daily, /Short run · 16 tokens · 49\.09 tok\/s · 203 ms to first token/)
  const saved = JSON.parse(readFileSync(join(REPO_ROOT, 'scaffold/config/model_fit_table.json'), 'utf8'))
  const tiers = saved.seats.daily_coexistence.measurements
  assert.ok(seatsText.includes('Saved trial results include prompt processing time.'))
  if (['32k', '128k', '512k'].every(size => tiers[size].status === 'NOT_RUN')) {
    assert.match(daily, /32k \/ 128k \/ 512k NOT_RUN/)
  } else {
    for (const [size, limit] of [['32k', 32768], ['128k', 131072], ['512k', 524288]]) {
      const observation = tiers[size]
      if (observation.status === 'NOT_RUN') {
        assert.ok(daily.includes(size + ' NOT_RUN'))
        continue
      }
      assert.equal(observation.status, 'MEASURED')
      assert.equal(observation.prompt_tokens, limit - 16)
      assert.equal(observation.context_tokens, limit)
      const speed = observation.tok_per_s
      const expected = size + ' ' + speed.toFixed(speed < .1 ? 4 : 2) + ' tok/s · '
        + Math.round(observation.ttft_ms) + ' ms to first token'
      assert.ok(daily.includes(expected), expected)
    }
  }
  assert.doesNotMatch(seatsText, /obs_off_only|weight_paths|[A-Za-z]:[\\/]|127\.0\.0\.1/i)
  assert.ok(seatsText.includes('NOT_RUN'), 'renders honest NOT_RUN measurement status')

  const vramText = await page.textContent('#hgModelSeatsVram')
  assert.ok(vramText.includes('VRAM watermark:'), 'renders live VRAM watermark section')

  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Focus 9 session')
})
