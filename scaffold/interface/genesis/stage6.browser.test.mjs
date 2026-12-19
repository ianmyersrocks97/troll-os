// Live Playwright E2E integration for Stage 6 Wave 1 + V4 AG-UI hook in real Chrome against
// the loopback HIVE Coordinator: verifies Profiles & Guest Sandbox (Rank 1), Declarative
// Community Covers M61 (Rank 40), Offline Planning (Ranks 19-22: meals + swap, daily .ics,
// project DAG, fail-closed MOM Inc catalog), and window.genieAgUi state invariants.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
const ORB_STATES = new Set(['idle', 'listening', 'thinking', 'working', 'needs-you', 'blocked', 'terminal'])

async function startCoordinator(stateDir, token, readyName = 'ready-stage6.json') {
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

test('Stage 6 Live Browser E2E: Profiles, Covers (M61), Planning & AG-UI hook', async t => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-stage6-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 's6-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  const srv = await startCoordinator(stateDir, token)
  t.after(async () => {
    await stopCoordinator(srv)
    await rmDirRetry(workDir)
  })

  const ctx = await browser.newContext({viewport: {width: 1180, height: 820}})
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(35000)
  const pageErrors = []
  page.on('pageerror', e => pageErrors.push('pageerror: ' + e.message))
  page.on('console', m => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Profiles & Privacy panel (Rank 1)
  await page.fill('#command', 'profiles')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgProfilesRefreshBtn')
  await page.click('#hgProfilesRefreshBtn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgProfilesOut')?.textContent?.trimEnd() || ''
    return t.includes('Default') && t.endsWith('End of profiles.')
  })
  const profText = await page.textContent('#hgProfilesOut')
  assert.ok(profText.includes('Default'), `default profile card rendered, got: ${JSON.stringify(profText)}`)

  await page.fill('#hgProfileRuleInput', 'short answers at work')
  await page.click('#hgProfileRuleSaveBtn')
  await page.waitForFunction(() => document.querySelector('#hgProfileRulesOut')?.textContent?.includes('short answers at work'))

  await page.click('#hgGuestToggleBtn')
  await page.waitForFunction(() => document.querySelector('#hgGuestBadge')?.textContent?.includes('Guest sandbox: active'))
  const guestRulesText = await page.textContent('#hgProfileRulesOut')
  const guestProfilesText = await page.textContent('#hgProfilesOut')
  assert.ok(!guestRulesText.includes('short answers at work'), 'boundary rules scrubbed on guest enter')
  assert.ok(!guestProfilesText.includes('Default'), 'household profiles scrubbed on guest enter')
  await page.click('#hgGuestToggleBtn')
  await page.waitForFunction(() => document.querySelector('#hgGuestBadge')?.textContent?.includes('Guest sandbox: off'))

  // 2. Declarative Community Covers M61 panel (Rank 40)
  await page.fill('#command', 'covers')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgCoversListBtn')
  await page.click('#hgCoversListBtn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgCoversOut')?.textContent?.trimEnd() || ''
    return document.querySelectorAll('#hgCoverSelect option').length >= 2 && t.endsWith('End of covers.')
  })
  const coverCount = await page.$$eval('#hgCoverSelect option', opts => opts.length)
  assert.ok(coverCount >= 2, `expected >= 2 builtin covers, got ${coverCount}`)

  await page.click('#hgCoverApplyBtn')
  await page.waitForFunction(() => document.querySelector('#hgCoverActionOut')?.textContent?.includes('Cover applied:'))

  await page.fill('#hgCoverRemixNameInput', 'Quiet Pine Desk')
  await page.fill('#hgCoverRemixAuthorInput', 'Ian')
  await page.click('#hgCoverRemixBtn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgCoverActionOut')?.textContent || ''
    return t.includes('Remixed cover: Quiet Pine Desk') && t.includes('Ian')
  })

  await page.click('#hgCoverExportBtn')
  await page.waitForFunction(() => document.querySelector('#hgCoverActionOut')?.textContent?.includes('Export-clean check: clean'))

  // 3. Offline Planning panel (Ranks 19-22)
  await page.fill('#command', 'planning')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgMealPlanBtn')

  await page.fill('#hgMealHouseholdInput', '3')
  await page.fill('#hgMealBudgetInput', '140')
  await page.fill('#hgMealMaxPrepInput', '45')
  await page.fill('#hgMealDietInput', 'peanuts')
  await page.fill('#hgMealPantryInput', 'oats, rice')
  await page.click('#hgMealPlanBtn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgMealOut')?.textContent || ''
    return t.includes('Offline Meal Plan') && t.includes('Total:') && t.includes('Shopping:')
  })
  await page.click('#hgMealSwapBtn')
  await page.waitForFunction(() => document.querySelector('#hgMealOut')?.textContent?.includes('Swapped Meal'))

  await page.fill('#hgDailyIcsInput', [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'BEGIN:VEVENT',
    'UID:f8-e2e-1@hexgenie.local',
    'DTSTART:20261218T100000',
    'DTEND:20261218T110000',
    'SUMMARY:Design Sync',
    'END:VEVENT',
    'END:VCALENDAR',
  ].join('\r\n'))
  await page.fill('#hgDailyTasksInput', 'Walk dog, Check backups')
  await page.click('#hgDailyPlanBtn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgDailyOut')?.textContent || ''
    return t.includes('BEGIN:VCALENDAR') && t.includes('Design Sync')
  })

  await page.fill('#hgProjectGoalInput', 'Build solar shed')
  await page.click('#hgProjectPlanBtn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgProjectOut')?.textContent || ''
    return t.includes('Project DAG · Build solar shed') && t.includes('Next actions')
  })
  await page.fill('#hgProjectMilestoneInput', 'Foundation')
  await page.click('#hgProjectAddMilestoneBtn')
  await page.waitForFunction(() => document.querySelector('#hgProjectOut')?.textContent?.includes('Foundation'))
  await page.fill('#hgProjectTaskTitleInput', 'Pour concrete pad')
  await page.fill('#hgProjectTaskDeliverableInput', 'pad-spec.pdf')
  await page.click('#hgProjectAddTaskBtn')
  await page.waitForFunction(() => document.querySelector('#hgProjectOut')?.textContent?.includes('Pour concrete pad'))
  await page.click('#hgProjectZoomBtn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgProjectZoomOut')?.textContent || ''
    return t.includes('Pour concrete pad') && t.includes('Foundation') && t.includes('pad-spec.pdf')
  })

  await page.click('#hgMomStatusBtn')
  await page.waitForFunction(() => document.querySelector('#hgMomOut')?.textContent?.includes('Blocked: MOM Inc resource catalog not attached.'))
  const planEndText = await page.textContent('#hgPlanEnd')
  assert.equal(planEndText.trim(), 'End of plan.')

  // 4. AG-UI 1.0 client state hook invariant + C2 live SSE seq advance
  const seqBefore = await page.evaluate(() => window.genieAgUi?.state?.seq ?? -1)
  assert.ok(seqBefore >= 0, `unexpected initial genieAgUi seq: ${seqBefore}`)
  await page.evaluate(async ({baseUrl, token}) => {
    await fetch(baseUrl + '/api/harmonia/state', {
      method: 'POST',
      headers: {'X-HG-Token': token, 'Content-Type': 'application/json'},
      body: JSON.stringify({manual_lock: false}),
    })
  }, {baseUrl: srv.baseUrl, token})
  await page.waitForFunction(prev => (window.genieAgUi?.state?.seq ?? -1) > prev, seqBefore)
  const agui = await page.evaluate(() => window.genieAgUi?.state ?? null)
  assert.ok(agui && agui.protocol === 'ag-ui/1.0', `unexpected genieAgUi state: ${JSON.stringify(agui)}`)
  assert.ok(ORB_STATES.has(agui.orbState), `invalid orbState: ${agui.orbState}`)
  assert.ok(agui.seq > seqBefore, `expected AG-UI SSE seq to advance past ${seqBefore}, got ${agui.seq}`)

  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Stage 6 session')
})
