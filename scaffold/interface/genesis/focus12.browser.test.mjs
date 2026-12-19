// Live Playwright E2E integration for Focus 12 Genesis UI panels in real Chrome against
// the loopback HIVE Coordinator: verifies Adapter Foundry & Compounding Harness (W13, W08a MS3, D10),
// Full 26-Cap / 11-Sys Coverage & Sanitized Projection Publisher (W12, W07c),
// Isolated Side-Tasks, Offline Local Mail Drafts & Calm Milestones (W10, R2),
// live HTTP 200 panel rendering, and zero page/console errors.
// Runs live against scaffold/coordinator/server.py and the built HexGenieOS.html bundle in headless Chrome via Playwright.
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

async function startCoordinator(stateDir, token, readyName = 'ready-focus12.json') {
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

test('Focus 12 Live Browser E2E: Foundry (W13/W08a), Publish (W12/W07c) & Side-Task + Milestones (W10/R2)', async (t) => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus12-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 'f12-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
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

  // 1. Foundry place: W13 Adapter Foundry + W08a MS3 Compounding Harness
  await page.fill('#command', 'foundry')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgFoundryRefreshBtn')

  const hwNoticeText = await page.textContent('#hgFoundryHwNotice')
  assert.ok(
    hwNoticeText.includes('Hardware status: W13 contract & Ed25519 gated-serving verified (live LoRA weight training deferred)'),
    'renders W13 hardware status banner'
  )
  const grantNoticeText = await page.textContent('#hgFoundryGrantNotice')
  assert.ok(
    grantNoticeText.includes('Adapter & compounding promotions require an explicit user-signed Ed25519 grant — HIVE never auto-promotes.'),
    'renders D10 Ed25519 grant banner'
  )

  await page.click('#hgFoundryRefreshBtn')
  await page.waitForFunction(() => {
    const ad = document.querySelector('#hgFoundryAdaptersOut')?.textContent || ''
    const comp = document.querySelector('#hgCompoundingOut')?.textContent || ''
    return (
      ad.includes('End of adapter foundry.')
      && ad.includes('hardware_live_trained:')
      && comp.includes('End of compounding trials.')
    )
  })

  await page.click('#hgCompoundingRunBtn')
  await page.waitForFunction(() => {
    const st = document.querySelector('#hgFoundryStatus')?.textContent || ''
    const comp = document.querySelector('#hgCompoundingOut')?.textContent || ''
    return st.includes('Compounding evaluation cycle completed') && comp.includes('End of compounding trials.')
  })

  // 2. Publish place: W12 Full 26-Cap/11-Sys Coverage + W07c Sanitized Projection Publisher
  await page.fill('#command', 'publish')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgPublishRefreshBtn')

  const noDeployText = await page.textContent('#hgPublishNoDeployNotice')
  assert.ok(
    noDeployText.includes('Local staging preview only — HIVE never pushes or deploys to public websites automatically.'),
    'renders local staging boundary notice'
  )

  await page.click('#hgPublishRefreshBtn')
  await page.waitForFunction(() => {
    const w12 = document.querySelector('#hgW12Out')?.textContent || ''
    const pub = document.querySelector('#hgPublishOut')?.textContent || ''
    return (
      w12.includes('model_calls: 0')
      && w12.includes('End of W12 coverage.')
      && pub.includes('export_rules_ok:')
      && pub.includes('End of publication preview.')
    )
  })

  await page.click('#hgW12RunBtn')
  await page.waitForFunction(() => {
    const st = document.querySelector('#hgPublishStatus')?.textContent || ''
    const w12 = document.querySelector('#hgW12Out')?.textContent || ''
    return st.includes('model_calls: 0') && w12.includes('End of W12 coverage.')
  })

  await page.click('#hgPublishStageBtn')
  await page.waitForFunction(() => {
    const st = document.querySelector('#hgPublishStatus')?.textContent || ''
    const pub = document.querySelector('#hgPublishOut')?.textContent || ''
    return st.includes('Local publication bundle staged') && pub.includes('End of publication preview.')
  })

  // 3. SideTask place: W10 Isolated Side-Task + Rank 24 Offline Local Mail Drafts + Rank 16 Calm Milestones
  await page.fill('#command', 'sidetask')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgSideTaskRefreshBtn')

  const mailNoticeText = await page.textContent('#hgMailOfflineNotice')
  assert.ok(
    mailNoticeText.includes('Email accounts are off by default (R2) — local draft grouping only; nothing is sent.'),
    'renders R2 offline mail notice'
  )

  await page.click('#hgSideTaskRefreshBtn')
  await page.waitForFunction(() => {
    const st = document.querySelector('#hgSideTaskOut')?.textContent || ''
    const ms = document.querySelector('#hgMilestonesOut')?.textContent || ''
    return (
      st.includes('mail_offline_default: true')
      && st.includes('End of side tasks.')
      && ms.includes('End of milestones.')
    )
  })

  await page.fill('#hgSideTaskQueryInput', 'focus12 e2e local draft check')
  await page.click('#hgSideTaskRunBtn')
  await page.waitForFunction(() => {
    const st = document.querySelector('#hgSideTaskOut')?.textContent || ''
    return (st.includes('focus12 e2e local draft check') || st.includes('word_count')) && st.includes('End of side tasks.')
  })

  await page.fill('#hgMilestoneTitleInput', 'Verified Focus 12 calm milestones')
  await page.fill('#hgMilestoneDomainInput', 'code')
  await page.click('#hgMilestoneSaveBtn')
  await page.waitForFunction(() => {
    const ms = document.querySelector('#hgMilestonesOut')?.textContent || ''
    return ms.includes('Verified Focus 12 calm milestones') && ms.includes('End of milestones.')
  })

  assert.deepEqual(failedApiResponses, [], 'all Focus 12 API requests returned HTTP 200')
  assert.ok(okApiPaths.has('/api/v4/foundry/adapters'), 'observed HTTP 200 /api/v4/foundry/adapters')
  assert.ok(okApiPaths.has('/api/v4/compounding/status'), 'observed HTTP 200 /api/v4/compounding/status')
  assert.ok(okApiPaths.has('/api/v4/coverage/w12'), 'observed HTTP 200 /api/v4/coverage/w12')
  assert.ok(okApiPaths.has('/api/v4/publish/preview'), 'observed HTTP 200 /api/v4/publish/preview')
  assert.ok(okApiPaths.has('/api/v4/sidetasks/status'), 'observed HTTP 200 /api/v4/sidetasks/status')
  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Focus 12 session')
})
