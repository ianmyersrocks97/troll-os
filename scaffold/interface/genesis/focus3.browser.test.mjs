// Live Playwright E2E integration for Focus 3 + HV4 in real Chrome against the loopback HIVE Coordinator:
// verifies Calm mode toggle, Offline Switch toggle, T2 Graceful Exit phrase gate + export, Rank label (no digits),
// Memory save -> search -> forget zero-hit confirmation, and Docs compare -> date correction -> checklist -> 5-slide deck.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {closeSync, existsSync, mkdirSync, mkdtempSync, openSync, readdirSync, readFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

async function startCoordinator(stateDir, token, readyName = 'ready-focus3.json') {
  mkdirSync(stateDir, {recursive: true})
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, readyName)
  try { rmSync(readyFile, {force: true}) } catch {}
  const logFd = openSync(logPath, 'a')
  const child = spawn(
    DBOS_PYTHON,
    ['-B', '-m', 'scaffold.coordinator.server', '--state-dir', stateDir, '--host', '127.0.0.1', '--port', '0', '--token', token, '--ready-file', readyFile, '--no-dbos'],
    {cwd: REPO_ROOT, env: {...process.env}, stdio: ['ignore', logFd, logFd]},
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
        const res = await fetch(info.baseUrl + '/api/health', {headers: {'X-HG-Token': token}})
        if (res.ok) return {child, baseUrl: info.baseUrl, launchUrl: info.launchUrl, token}
      }
    } catch {}
    await new Promise(r => setTimeout(r, 120))
  }
  child.kill('SIGKILL')
  throw Error('Coordinator timed out waiting for ready-file:\n' + readFileSync(logPath, 'utf8'))
}

async function stopCoordinator(srv) {
  if (!srv?.child) return
  if (srv.child.exitCode === null) {
    await new Promise(resolveExit => {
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
    try { rmSync(dir, {recursive: true, force: true}); return } catch { await new Promise(r => setTimeout(r, 150)) }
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

test('Focus 3 + HV4 Live Browser E2E: Controls, Memory Vault, Docs/Deck Workflow', async t => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus3-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 'f3-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  const srv = await startCoordinator(stateDir, token)
  t.after(async () => {
    await stopCoordinator(srv)
    await rmDirRetry(workDir)
  })

  const ctx = await browser.newContext({viewport: {width: 1180, height: 820}})
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(20000)
  const pageErrors = []
  page.on('pageerror', e => pageErrors.push('pageerror: ' + e.message))
  page.on('console', m => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Controls panel: Calm mode, Offline Switch, Rank (label-only), T2 Graceful Exit
  await page.fill('#command', 'controls')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgCalmMode')

  await page.click('#hgCalmMode')
  await page.waitForFunction(() => document.querySelector('#hgCalmMode')?.textContent?.includes('On'))
  const accessSaved = await page.evaluate(() => JSON.parse(localStorage.getItem('hexgenie.v1.access') || '{}'))
  assert.equal(accessSaved.calm, true, 'Calm mode persisted')
  await page.click('#hgCalmMode')
  await page.waitForFunction(() => document.querySelector('#hgCalmMode')?.textContent?.includes('Off'))

  await page.click('#hgOfflineSwitch')
  await page.waitForFunction(() => document.querySelector('#hgOfflineSwitch')?.textContent?.includes('On'))
  let snap = await (await fetch(srv.baseUrl + '/api/snapshot', {headers: {'X-HG-Token': token}})).json()
  assert.equal(snap.control_state.offline_switch, true)
  await page.click('#hgOfflineSwitch')
  await page.waitForFunction(() => document.querySelector('#hgOfflineSwitch')?.textContent?.includes('Off'))

  const rankText = await page.textContent('#hgRank')
  assert.match(rankText, /^Rank:\s*(Initiate|Apprentice|Journeyman|Master)$/)
  assert.equal(/\d/.test(rankText), false, 'Rank label must contain zero digits')

  assert.equal(await page.isDisabled('#hgGracefulExit'), true, 'Graceful Exit disabled without phrase')
  await page.fill('input[aria-label="Graceful exit confirmation"]', 'export my data')
  assert.equal(await page.isDisabled('#hgGracefulExit'), false, 'Graceful Exit enabled after read-back phrase')
  await page.click('#hgGracefulExit')
  await page.waitForFunction(() => document.querySelector('#hgExitOut')?.textContent?.includes('Graceful Exit exported'))
  const exportDirs = readdirSync(join(stateDir, 'exports'))
  assert.ok(exportDirs.length >= 1, 'Graceful Exit folder created on disk')
  const expDir = join(stateDir, 'exports', exportDirs[0])
  assert.ok(existsSync(join(expDir, 'harmonia_export.sqlite')))
  assert.ok(existsSync(join(expDir, 'hive_memory_export.sqlite')))
  assert.ok(existsSync(join(expDir, 'manifest.json')))

  // 2. Memory panel: Save -> Search -> Forget (zero hits) -> Search zero hits
  await page.fill('#command', 'memory')
  await page.press('#command', 'Enter')
  await page.waitForSelector('input[aria-label="Memory key"]')

  await page.fill('input[aria-label="Project"]', 'proj-browser')
  await page.fill('input[aria-label="Memory key"]', 'pref/browser-theme')
  await page.selectOption('select[aria-label="Data class"]', 'P1')
  await page.fill('textarea[aria-label="Memory content"]', 'Solar dusk palette works well for evening reading')
  await page.click('#content button:has-text("Save memory")')
  await page.waitForFunction(() => document.querySelector('#memSaveOut')?.textContent?.includes('Memory saved'))

  await page.fill('input[aria-label="Memory search"]', 'evening reading')
  await page.click('#content button:has-text("Search memory")')
  await page.waitForFunction(() => document.querySelector('#memSearchOut')?.textContent?.includes('pref/browser-theme'))

  await page.fill('input[aria-label="Forget key"]', 'pref/browser-theme')
  await page.click('#content button:has-text("Forget memory")')
  await page.waitForFunction(() => document.querySelector('#memForgetOut')?.textContent?.includes('zero hits confirmed'))

  await page.click('#content button:has-text("Search memory")')
  await page.waitForFunction(() => document.querySelector('#memSearchOut')?.textContent?.includes('Zero hits. Nothing matches.'))

  // 3. Docs panel: Compare -> Date overlay keeping blockquote -> Checklist -> 5-slide deck
  await page.fill('#command', 'docs')
  await page.press('#command', 'Enter')
  await page.waitForSelector('textarea[aria-label="Document A"]')

  await page.fill('textarea[aria-label="Document A"]', 'Launch deadline: 2027-04-01\nLead: Alice\n')
  await page.fill('textarea[aria-label="Document B"]', 'Launch deadline: 2027-05-15\nLead: Bob\n')
  await page.click('#content button:has-text("Compare documents")')
  await page.waitForFunction(() => document.querySelector('#docsOut')?.textContent?.includes('Compared (2 claims)'))

  await page.fill('input[aria-label="Original quote"]', 'Launch deadline: 2027-05-15')
  await page.fill('input[aria-label="Corrected date"]', '2027-06-20')
  await page.click('#content button:has-text("Correct date inline")')
  await page.waitForSelector('#docsDateOut blockquote')
  assert.ok((await page.textContent('#docsDateOut blockquote')).includes('2027-05-15'), 'frozen original quote stays visible')
  assert.ok((await page.textContent('#docsDateOut p')).includes('2027-06-20'), 'corrected date displayed')

  await page.click('#content button:has-text("Derive checklist")')
  await page.waitForFunction(() => document.querySelector('#docsChecklistOut')?.textContent?.includes('Checklist derived (2 items)'))

  await page.click('#content button:has-text("Preview 5-slide offline deck")')
  await page.waitForFunction(() => document.querySelectorAll('#docsDeckOut .deck-slide').length === 5)
  assert.equal(await page.locator('#docsDeckOut .deck-slide').count(), 5)
  const deckText = await page.textContent('#docsDeckOut')
  assert.ok(deckText.includes('2027-05-15') && deckText.includes('2027-06-20'), 'deck preserves original and corrected dates')

  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Focus 3 session')
})
