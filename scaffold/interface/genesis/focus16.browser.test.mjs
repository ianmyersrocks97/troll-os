// Live Playwright E2E for Focus 16 Genesis UI panels (Game Forge & 3D/4D Pipeline)
// against the real loopback HIVE Coordinator in Chrome, plus offline verification of the exported HTML game.
import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { closeSync, existsSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { cityRequire } from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

async function startCoordinator(stateDir, token) {
  mkdirSync(stateDir, { recursive: true })
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, 'ready-focus16.json')
  try { rmSync(readyFile, { force: true }) } catch {}
  const logFd = openSync(logPath, 'a')
  const child = spawn(
    DBOS_PYTHON,
    ['-B', '-m', 'scaffold.coordinator.server', '--state-dir', stateDir, '--host', '127.0.0.1', '--port', '0', '--token', token, '--ready-file', readyFile, '--no-dbos'],
    { cwd: REPO_ROOT, env: { ...process.env }, stdio: ['ignore', logFd, logFd] },
  )
  closeSync(logFd)
  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw Error(`Coordinator exited early (${child.exitCode}):\n${readFileSync(logPath, 'utf8')}`)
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
  throw Error('Coordinator timed out:\n' + readFileSync(logPath, 'utf8'))
}

async function stopCoordinator(srv) {
  if (!srv?.child || srv.child.exitCode !== null) return
  await new Promise((resolveExit) => {
    srv.child.once('exit', () => resolveExit())
    srv.child.kill('SIGTERM')
    setTimeout(() => { if (srv.child.exitCode === null) srv.child.kill('SIGKILL'); resolveExit() }, 4000)
  })
}

async function navigate(page, cmd) {
  const input = page.locator('#command')
  await input.fill(cmd)
  await input.press('Enter')
}

let browser
before(async () => {
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('Focus 16 Live Browser E2E: Game Forge, exported HTML game offline play, & 3D/4D Pipeline', async (t) => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus16-e2e-'))
  const stateDir = join(workDir, 'state')
  const ws = join(stateDir, 'f13_workspace')
  mkdirSync(ws, { recursive: true })

  // Generate a real watertight STL cube in ws via Python trimesh
  const cubePath = join(ws, 'cube.stl')
  await new Promise((resolvePy, rejectPy) => {
    const py = spawn(DBOS_PYTHON, ['-c', `import trimesh; trimesh.creation.box(extents=[2,2,2]).export(r'${cubePath}')`])
    py.once('exit', (code) => (code === 0 ? resolvePy() : rejectPy(Error(`trimesh cube failed: ${code}`))))
  })
  assert.ok(existsSync(cubePath))

  const token = 'f16-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  const srv = await startCoordinator(stateDir, token)
  t.after(async () => {
    await stopCoordinator(srv)
    try { rmSync(workDir, { recursive: true, force: true }) } catch {}
  })

  const ctx = await browser.newContext({ viewport: { width: 1180, height: 820 } })
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(35000)

  const pageErrors = []
  const okApiPaths = new Set()
  const unexpectedFails = []
  page.on('pageerror', (e) => pageErrors.push('pageerror: ' + e.message))
  page.on('response', (res) => {
    const u = res.url()
    if (!u.includes('/api/f16/')) return
    const p = new URL(u).pathname
    if (res.status() === 200) okApiPaths.add(p)
    else if (p === '/api/f16/3d/4danyone/run' && res.status() === 403) okApiPaths.add(p + ':403')
    else unexpectedFails.push(`${res.status()} ${p}`)
  })

  await page.goto(srv.launchUrl, { waitUntil: 'domcontentloaded' })
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Game Forge panel
  await navigate(page, 'gameforge')
  const gf = page.locator('[data-f16-panel="gameforge"]')
  await gf.waitFor({ state: 'visible' })
  await gf.getByRole('button', { name: 'Refresh Status' }).click()
  await page.waitForFunction(() => document.querySelector('#hgF16GameStatusOut')?.textContent?.includes('f16_game'))
  await page.locator('#hgF16GameTitleInput').fill('Harbor Run')
  await gf.getByRole('button', { name: 'Run Playtest (HIVE-398)' }).click()
  await page.waitForFunction(() => document.querySelector('#hgF16GameOut')?.textContent?.includes('Playtest (HIVE-398) · passed'))
  await gf.getByRole('button', { name: 'Export HTML/PWA' }).click()
  await page.waitForFunction(() => document.querySelector('#hgF16GameOut')?.textContent?.includes('HTML/PWA Export'))
  await gf.getByRole('button', { name: 'Export Engine Project' }).click()
  await page.waitForFunction(() => {
    const out = document.querySelector('#hgF16GameOut')
    return Boolean(out?.textContent?.includes('Engine Project Export') && document.querySelector('#hgF16GameOut [data-binary-files-emitted="0"]') !== null)
  })

  // Verify the exported HTML game opens cleanly offline with zero page errors and zero external requests
  const exportedHtml = join(ws, 'game_out', 'index.html')
  assert.ok(existsSync(exportedHtml), `Expected exported HTML game at ${exportedHtml}`)
  assert.ok(readFileSync(exportedHtml, 'utf8').includes('Harbor Run'), 'Expected exported HTML game to include custom title Harbor Run')
  const gamePage = await ctx.newPage()
  const gameErrors = []
  const externalReqs = []
  gamePage.on('pageerror', (e) => gameErrors.push(e.message))
  gamePage.on('request', (req) => {
    const u = req.url()
    if (!u.startsWith('file://') && !u.startsWith('data:')) externalReqs.push(u)
  })
  await gamePage.goto(pathToFileURL(exportedHtml).href, { waitUntil: 'domcontentloaded' })
  await gamePage.waitForSelector('canvas')
  await gamePage.keyboard.press('ArrowRight')
  await gamePage.close()
  assert.deepEqual(gameErrors, [], `Exported game errors: ${gameErrors.join('; ')}`)
  assert.deepEqual(externalReqs, [], `Exported game made external requests: ${externalReqs.join('; ')}`)

  // 2. 3D / 4D Pipeline panel
  await navigate(page, 'pipeline3d')
  const p3 = page.locator('[data-f16-panel="pipeline3d"]')
  await p3.waitFor({ state: 'visible' })
  await p3.getByRole('button', { name: 'Refresh Status' }).click()
  await page.waitForFunction(() => document.querySelector('#hgF163dStatusOut')?.textContent?.includes('f16_3d'))
  const meshInput = page.locator('#hgF163dMeshPathInput')
  await meshInput.fill('cube.stl')
  await p3.getByRole('button', { name: 'Validate Watertight' }).click()
  await page.waitForFunction(() => document.querySelector('#hgF163dOut')?.textContent?.includes('Watertight Check · passed'))
  await p3.getByRole('button', { name: 'Run 4DAnyone' }).click()
  await page.waitForFunction(() => document.querySelector('#hgF163dOut [data-license-blocked="true"]') !== null)

  assert.deepEqual(pageErrors, [], `Page errors: ${pageErrors.join('; ')}`)
  assert.deepEqual(unexpectedFails, [], `Unexpected API fails: ${unexpectedFails.join('; ')}`)
  for (const needed of ['/api/f16/game/status', '/api/f16/game/playtest', '/api/f16/game/export/html', '/api/f16/game/export/engine', '/api/f16/3d/status', '/api/f16/3d/validate-mesh', '/api/f16/3d/4danyone/run:403']) {
    assert.ok(okApiPaths.has(needed), `Missing expected API call ${needed}; saw ${[...okApiPaths]}`)
  }
})
