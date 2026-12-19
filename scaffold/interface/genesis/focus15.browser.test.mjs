// Live Playwright E2E for Focus 15 Genesis UI panels (Photo Studio v2, Video NLE, MediaGen Bridge)
// against the real loopback HIVE Coordinator in Chrome.
import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { cityRequire } from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

// Minimal valid 2x2 PNG
const TINY_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAADklEQVR4nGNgYPjPgAMAAQAAAgABwK3gPgAAAABJRU5ErkJggg==',
  'base64',
)

async function startCoordinator(stateDir, token) {
  mkdirSync(stateDir, { recursive: true })
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, 'ready-focus15.json')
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

let browser
before(async () => {
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('Focus 15 Live Browser E2E: Photo v2, Video NLE & MediaGen Bridge UI roundtrip', async (t) => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus15-e2e-'))
  const stateDir = join(workDir, 'state')
  const ws = join(stateDir, 'f13_workspace')
  mkdirSync(ws, { recursive: true })
  writeFileSync(join(ws, 'sample.png'), TINY_PNG)

  const token = 'f15-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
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
    if (!u.includes('/api/f15/')) return
    const p = new URL(u).pathname
    if (res.status() === 200) okApiPaths.add(p)
    else if (!(p === '/api/f15/video/broadcast' && res.status() === 403)) unexpectedFails.push(`${res.status()} ${p}`)
  })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // Helper to navigate via Genesis #command bar
  const goPlace = async (cmd) => {
    await page.fill('#command', cmd)
    await page.press('#command', 'Enter')
  }

  // 1. Photo Studio v2
  await goPlace('photo2')
  await page.waitForSelector('#hgF15PhotoStatusBtn')
  await page.click('#hgF15PhotoStatusBtn')
  await page.waitForFunction(() => (document.querySelector('#hgF15PhotoStatusOut')?.textContent || '').includes('u2net'))
  await page.fill('#hgF15PhotoSrcInput', 'sample.png')
  await page.fill('#hgF15PhotoDstInput', 'sample-out.png')
  await page.click('#hgF15PhotoInspectBtn')
  await page.waitForFunction(() => (document.querySelector('#hgF15PhotoOut')?.textContent || '').includes('PNG'))
  await page.click('#hgF15PhotoRunBtn')
  await page.waitForFunction(() => (document.querySelector('#hgF15PhotoOut')?.textContent || '').includes('sample-out.png') || (document.querySelector('#hgF15PhotoOut')?.textContent || '').toLowerCase().includes('unchanged'))

  // 2. Video NLE Studio
  await goPlace('nle')
  await page.waitForSelector('#hgF15VideoStatusBtn')
  await page.click('#hgF15VideoStatusBtn')
  await page.waitForFunction(() => (document.querySelector('#hgF15VideoStatusOut')?.textContent || '').includes('BLOCKED'))
  await page.click('#hgF15VideoBroadcastBtn')
  await page.waitForFunction(() => (document.querySelector('#hgF15VideoOut')?.textContent || '').includes('BLOCKED'))

  // 3. MediaGen Bridge
  await goPlace('mediagen')
  await page.waitForSelector('#hgF15GenStatusBtn')
  await page.click('#hgF15GenStatusBtn')
  await page.waitForFunction(() => (document.querySelector('#hgF15GenStatusOut')?.textContent || '').includes('f15_mediagen'))
  await page.click('#hgF15GenBridgeBtn')
  await page.waitForFunction(() => (document.querySelector('#hgF15GenOut')?.textContent || '').includes('hexgenie-mediagen-bridge'))
  await page.fill('#hgF15GenPromptInput', 'geometric abstract sunset horizon')
  await page.fill('#hgF15GenBackendInput', 'offline_svg')
  await page.fill('#hgF15GenOutDirInput', 'gen-out')
  await page.click('#hgF15GenRunBtn')
  try {
    await page.waitForFunction(() => (document.querySelector('#hgF15GenOut')?.textContent || '').includes('offline_svg'), { timeout: 10000 })
  } catch (err) {
    const got = await page.evaluate(() => document.querySelector('#hgF15GenOut')?.textContent || '')
    throw new Error(`${err.message}\nhgF15GenOut=${JSON.stringify(got)}\nunexpectedFails=${JSON.stringify(unexpectedFails)}\npageErrors=${JSON.stringify(pageErrors)}`)
  }

  assert.deepEqual(pageErrors, [], 'Unexpected pageerrors: ' + pageErrors.join('\n'))
  assert.deepEqual(unexpectedFails, [], 'Unexpected HTTP failures: ' + unexpectedFails.join('\n'))
  for (const reqPath of [
    '/api/f15/photo/status',
    '/api/f15/photo/inspect',
    '/api/f15/photo/pipeline',
    '/api/f15/video/status',
    '/api/f15/mediagen/status',
    '/api/f15/mediagen/bridge-spec',
    '/api/f15/mediagen/generate',
  ]) {
    assert.ok(okApiPaths.has(reqPath), 'Expected HTTP 200 on ' + reqPath)
  }
})
