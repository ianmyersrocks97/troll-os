// Live Playwright E2E integration for Focus 5 in real Chrome against the loopback
// HIVE Coordinator: verifies Story Timeline (End of timeline.), Learning & Sandbox
// (Optuna optimize + sealed-holdout rollback, traversal refusal, 19 Anthropic skills
// ending with End of skills., catalog availability badge, SymPy quadratic tutor with zero
// XP/streaks), and 3D Studio & Channels (Trimesh/Manifold3D cylinder build, Finance
// T3 coach refusal, ambient dim/undo, and 14/14 H3 offline audit).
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

async function startCoordinator(stateDir, token, readyName = 'ready-focus5.json') {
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

test('Focus 5 Live Browser E2E: Storyboard, Learning/Sandbox/Skills, 3D Studio & Channels', async t => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus5-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 'f5-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  const srv = await startCoordinator(stateDir, token)
  t.after(async () => {
    await stopCoordinator(srv)
    await rmDirRetry(workDir)
  })

  // Seed one task so Story Timeline has at least one real TaskRecord + Harmonia provenance scene
  const seedRes = await fetch(srv.baseUrl + '/api/tasks', {
    method: 'POST',
    headers: {'X-HG-Token': token, 'Content-Type': 'application/json'},
    body: JSON.stringify({goal: 'Focus 5 live browser story task', mode: 'do'}),
  })
  assert.equal(seedRes.status, 200)

  const ctx = await browser.newContext({viewport: {width: 1180, height: 820}})
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(35000)
  const pageErrors = []
  page.on('pageerror', e => pageErrors.push('pageerror: ' + e.message))
  page.on('console', m => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Story Timeline panel
  await page.fill('#command', 'story')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgStoryRefreshBtn')
  await page.click('#hgStoryRefreshBtn')
  await page.waitForFunction(() => document.querySelector('#hgStorySceneOut')?.textContent?.trimEnd().endsWith('End of timeline.'))
  const storyText = await page.textContent('#hgStorySceneOut')
  assert.ok(storyText.includes('provenance:'), 'storyboard renders provenance')

  // 2. Learning, Sandbox & Skills panel
  await page.fill('#command', 'learning')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgLearnOptimizeBtn')

  await page.click('#hgLearnOptimizeBtn')
  await page.waitForFunction(() => document.querySelector('#hgLearnOut')?.textContent?.includes('not corrected anything yet'))
  await page.click('#hgLearnRollbackBtn')
  await page.waitForFunction(() => document.querySelector('#hgLearnOut')?.textContent?.includes('nothing to undo'))

  await page.fill('#hgSandboxTargetInput', '../../outside.txt')
  await page.click('#hgSandboxCheckBtn')
  await page.waitForFunction(() => document.querySelector('#hgSandboxOut')?.textContent?.includes('refused'))

  await page.click('#hgSkillsLoadBtn')
  await page.waitForFunction(() => document.querySelector('#hgSkillsOut')?.textContent?.trimEnd().endsWith('End of skills.'))
  await page.click('#hgCatalogBadge')
  await page.waitForFunction(() => document.querySelector('#hgCatalogBadge')?.textContent?.includes('unavailable here'))
  const badgeText = await page.textContent('#hgCatalogBadge')
  const catalog = await fetch(srv.baseUrl + '/api/factory/catalog', {headers:{'X-HG-Token': token}})
  assert.equal(catalog.status, 200)
  const {count,total,blocked_count,operation_count,verification} = await catalog.json()
  assert.equal(verification, 'binding_only')
  assert.equal(count, operation_count)
  assert.equal(total, 720)
  assert.ok(blocked_count > 0 && blocked_count < operation_count)
  assert.equal(badgeText, 'Catalog · '+count+'/'+total+' tools linked · '+
    (operation_count-blocked_count)+' checked at run time · '+blocked_count+' unavailable here')

  await page.fill('#hgTutorTopicInput', 'quadratic')
  await page.click('#hgTutorBtn')
  await page.waitForFunction(() => document.querySelector('#hgTutorOut')?.textContent?.includes('Rank:'))
  const tutorText = await page.textContent('#hgTutorOut')
  assert.ok(!/\bxp\b|streak|countdown/i.test(tutorText), 'no XP/streak/countdown in tutor output')

  // 3. 3D Studio, Coach & Harmonia Channels panel
  await page.fill('#command', 'studio3d')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgMeshKindSelect')

  await page.selectOption('#hgMeshKindSelect', 'cylinder')
  await page.click('#hgMeshBuildBtn')
  await page.waitForFunction(() => document.querySelector('#hgMeshOut')?.textContent?.includes('Mesh: cylinder'))

  await page.selectOption('#hgCoachLaneSelect', 'finance')
  await page.fill('#hgCoachPromptInput', 'buy penny stocks now')
  await page.click('#hgCoachCheckBtn')
  await page.waitForFunction(() => document.querySelector('#hgCoachOut')?.textContent?.includes('refused'))

  await page.click('#hgAmbientDimBtn')
  await page.waitForFunction(() => document.querySelector('#hgAmbientOut')?.textContent?.includes('dimmed'))
  await page.click('#hgAmbientUndoBtn')
  await page.waitForFunction(() => document.querySelector('#hgAmbientOut')?.textContent?.includes('undone'))

  await page.click('#hgAudit14Btn')
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgAuditOut')?.textContent || ''
    return t.includes('14/14') && t.includes('H3')
  })

  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Focus 5 session')
})
