// Launch the real local shell with an empty, per-run state directory and no model daemon.
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdtempSync, readFileSync, realpathSync } from 'node:fs'
import { rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { basename, join, resolve } from 'node:path'
import { setTimeout as delay } from 'node:timers/promises'
import { cityRequire } from '../grid05a/build.mjs'

export async function liveGenesis(t, viewport = {width:1120, height:880}) {
  const root = resolve(import.meta.dirname, '../../..')
  const python = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
  const dir = mkdtempSync(join(tmpdir(), 'hg-genesis-'))
  const ready = join(dir, 'ready.json')
  const token = randomBytes(24).toString('hex')
  const server = spawn(python, ['-B','-m','scaffold.coordinator.server','--state-dir',dir,
    '--host','127.0.0.1','--port','0','--token',token,'--ready-file',ready,'--no-dbos'],
    {cwd:root, windowsHide:true, stdio:'ignore'})
  let browser, launchUrl, baseUrl, startupError
  server.on('error', err => { startupError = err })
  const closed = new Promise(resolveExit => server.once('close', resolveExit))
  t.after(async () => {
    try { await browser?.close() } finally {
      if (server.exitCode === null) server.kill()
      await closed
      if (realpathSync(dir) !== join(realpathSync(tmpdir()), basename(dir))) {
        throw Error('Unexpected coordinator scratch path')
      }
      // On Windows, venv launcher exit can precede release of the last SQLite handles.
      for (let retry = 0; ; retry++) {
        try { await rm(dir, {recursive:true, force:true}); break }
        catch (error) {
          if (retry >= 12 || !['EBUSY', 'EPERM', 'ENOTEMPTY'].includes(error.code)) throw error
          await delay(150 * (retry + 1))
        }
      }
    }
  })
  const until = Date.now() + 90000
  while (Date.now() < until && server.exitCode === null && !startupError) {
    try {
      const info = JSON.parse(readFileSync(ready,'utf8'))
      const res = await fetch(info.baseUrl + '/api/health', {headers:{'X-HG-Token':token}, signal:AbortSignal.timeout(3000)})
      if (res.ok) { ({launchUrl, baseUrl} = info); break }
    } catch { /* wait for atomic ready file and HTTP readiness */ }
    await delay(120)
  }
  if (!launchUrl) throw startupError || Error('Local coordinator failed to start')
  browser = await cityRequire('playwright').chromium.launch({
    channel:'chrome', args:['--disable-gpu','--disable-background-networking','--disable-extensions'],
  })
  const context = await browser.newContext({viewport, acceptDownloads:true})
  const page = await context.newPage()
  page.setDefaultTimeout(30000)
  const origin = new URL(baseUrl).origin
  const faults = [], requests = []
  page.on('pageerror', e => faults.push(e.message))
  await context.route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin !== origin) {
      faults.push('External request to ' + url.origin)
      return route.abort()
    }
    requests.push([request.method(), url.pathname])
    return route.continue()
  })
  await page.goto(launchUrl, {waitUntil:'domcontentloaded'})
  await page.locator('body[data-ready="true"]').waitFor()
  async function navigate(name) {
    const input = page.locator('#command')
    await input.fill(name)
    await input.press('Enter')
    await page.locator('body[data-page="' + name + '"]').waitFor()
  }
  return {page, context, navigate, faults, requests, origin}
}
