// Charter: 1A-5B, M1-M7 (HANDSFREE_LEVEL = H0).
// Full Playwright E2E integration against real loopback FastAPI HIVE Coordinator + DBOS 3.7.0:
// verifies auth/origin gates, 4-mode canonical TaskRecord, Forge Tile save & re-run,
// mid-batch kill + DBOS restart recovery (0 duplicates) + grid05a snapshot parity,
// all 6 coach-app touch boards on Hold, extensible 7th Pantheon role, and Harmonia Why?/Stop.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {deflateSync} from 'node:zlib'
import {cityRequire} from '../grid05a/build.mjs'
import {snapshotFromCoordinator} from '../grid05a/forge.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'
const HTML_PATH = join(import.meta.dirname, 'HexGenieOS.html')

function crc32(buf) {
  let c = 0xffffffff
  for (let i = 0; i < buf.length; i++) {
    c ^= buf[i]
    for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0)
  }
  return (c ^ 0xffffffff) >>> 0
}

function pngChunk(tag, data) {
  const tagBuf = Buffer.from(tag, 'ascii')
  const len = Buffer.alloc(4)
  len.writeUInt32BE(data.length, 0)
  const crcBuf = Buffer.alloc(4)
  crcBuf.writeUInt32BE(crc32(Buffer.concat([tagBuf, data])), 0)
  return Buffer.concat([len, tagBuf, data, crcBuf])
}

// Synthetic unseen RGB PNG generator (never uses fixtures/)
function makePng(width, height, rgb = [48, 130, 196]) {
  const row = Buffer.alloc(1 + width * 3)
  row[0] = 0
  for (let x = 0; x < width; x++) {
    row[1 + x * 3] = rgb[0]
    row[2 + x * 3] = rgb[1]
    row[3 + x * 3] = rgb[2]
  }
  const raw = Buffer.concat(Array.from({length: height}, () => row))
  const ihdr = Buffer.alloc(13)
  ihdr.writeUInt32BE(width, 0)
  ihdr.writeUInt32BE(height, 4)
  ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', deflateSync(raw)),
    pngChunk('IEND', Buffer.alloc(0)),
  ])
}

function pngDimensions(buf) {
  assert.equal(buf.subarray(0, 8).toString('hex'), '89504e470d0a1a0a', 'valid PNG header')
  return {width: buf.readUInt32BE(16), height: buf.readUInt32BE(20)}
}

async function startCoordinator(stateDir, token, {itemDelayMs = 0, readyName = 'ready.json'} = {}) {
  mkdirSync(stateDir, {recursive: true})
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, readyName)
  try { rmSync(readyFile, {force: true}) } catch {}
  const logFd = openSync(logPath, 'a')
  const env = {...process.env, HIVE_TEST_ITEM_DELAY_MS: String(itemDelayMs)}
  const child = spawn(
    DBOS_PYTHON,
    ['-B', '-m', 'scaffold.coordinator.server', '--state-dir', stateDir, '--host', '127.0.0.1', '--port', '0', '--token', token, '--ready-file', readyFile],
    {cwd: REPO_ROOT, env, stdio: ['ignore', logFd, logFd]},
  )
  closeSync(logFd)

  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      const log = readFileSync(logPath, 'utf8')
      throw Error(`Coordinator exited early (${child.exitCode}):\n${log}`)
    }
    try {
      const info = JSON.parse(readFileSync(readyFile, 'utf8'))
      if (info.baseUrl) {
        const res = await fetch(info.baseUrl + '/api/health', {headers: {'X-HG-Token': token}})
        if (res.ok) return {child, baseUrl: info.baseUrl, launchUrl: info.launchUrl, token, logPath}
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

test('Focus 2 + Step H1 E2E: Coordinator auth, 4 modes, Forge tile, 6 touch boards, 7th role, Harmonia Why/Stop, and DBOS kill+resume', async t => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus2-e2e-'))
  const stateDir = join(workDir, 'state')
  const token = 'e2e-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  let srv = await startCoordinator(stateDir, token, {itemDelayMs: 0, readyName: 'ready1.json'})
  t.after(async () => {
    await stopCoordinator(srv)
    await rmDirRetry(workDir)
  })

  // 1. Verify token/Origin gates and that on-disk HexGenieOS.html stays token-free
  const onDiskHtml = readFileSync(HTML_PATH, 'utf8')
  assert.equal(onDiskHtml.includes(token), false, 'built HTML on disk never holds session token')
  assert.equal(onDiskHtml.includes('<meta name="hg-coordinator"'), false)

  const unauthHome = await fetch(srv.baseUrl + '/')
  assert.equal(unauthHome.status, 401, 'unauthenticated GET / must refuse without exposing token')
  assert.equal((await unauthHome.text()).includes(token), false)

  const unauth = await fetch(srv.baseUrl + '/api/health')
  assert.equal(unauth.status, 401)
  const evilOrigin = await fetch(srv.baseUrl + '/api/health', {headers: {'X-HG-Token': token, Origin: 'http://evil.example'}})
  assert.equal(evilOrigin.status, 403)
  const health = await (await fetch(srv.baseUrl + '/api/health', {headers: {'X-HG-Token': token}})).json()
  assert.equal(health.ok, true)
  assert.equal(health.dbos, true)

  // 2. Open live Genesis UI over loopback HTTP using single-use ?boot= -> HttpOnly cookie redirect
  const ctx = await browser.newContext({viewport: {width: 1180, height: 820}, acceptDownloads: true})
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(20000)
  const pageErrors = []
  page.on('pageerror', e => pageErrors.push('pageerror: ' + e.message))
  page.on('console', m => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')
  assert.match(await page.textContent('#offline'), /HIVE Coordinator/)
  const replayBoot = await fetch(srv.launchUrl, {redirect: 'manual'})
  assert.equal(replayBoot.status, 401, 'single-use launchUrl must reject replay after bootstrap')

  // 3. Navigate to Photo, upload unseen PNG #1, switch across all 4 modes on one canonical TaskRecord
  await page.fill('#command', 'photo')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#photoMode')

  const unseen1 = makePng(420, 210, [30, 140, 200])
  await page.locator('input[type="file"][aria-label="Choose a photo"]').setInputFiles({
    name: 'unseen1.png',
    mimeType: 'image/png',
    buffer: unseen1,
  })
  await page.waitForFunction(() => document.querySelector('#photoBefore')?.textContent?.includes('unseen1.png'))

  for (const mode of ['do', 'show', 'teach', 'reuse']) {
    await page.click(`[aria-label="Mode"] button[data-mode="${mode}"]`)
  }
  // Poll until coordinator has mirrored all updates and unseen1.png
  let photoTask = null
  for (let i = 0; i < 40; i++) {
    const tasksRes = await (await fetch(srv.baseUrl + '/api/tasks', {headers: {'X-HG-Token': token}})).json()
    photoTask = tasksRes.tasks.find(x => x.kind === 'photo' && x.inputs?.files?.some(f => f.name === 'unseen1.png'))
    if (photoTask && photoTask.mode === 'reuse') break
    await new Promise(r => setTimeout(r, 100))
  }
  assert.ok(photoTask, 'canonical photo TaskRecord created in HIVE Store')
  assert.equal(photoTask.mode, 'reuse')
  assert.ok(Array.isArray(photoTask.teach_steps) && photoTask.teach_steps.length >= 4)

  // Save a Forge Tile and re-run it on unseen PNG #2 from UI
  await page.click('[aria-label="Mode"] button[data-mode="show"]')
  // Hold the old JPEG mirror until Save has been clicked. The tile must wait for the PNG edit.
  let releaseMirror
  const pendingMirror = new Promise(resolve => { releaseMirror = resolve })
  t.after(() => releaseMirror())
  const isOldMirror = req => req.method() === 'PATCH' && req.url().endsWith('/api/tasks/' + photoTask.id)
    && req.postDataJSON()?.params?.size === 120 && req.postDataJSON()?.params?.format === 'jpeg'
  await page.route('**/api/tasks/*', async route => {
    if (isOldMirror(route.request())) await pendingMirror
    await route.continue()
  })
  const oldMirror = page.waitForRequest(isOldMirror)
  await page.fill('#photoMode input[aria-label="Size"]', '120')
  await page.press('#photoMode input[aria-label="Size"]', 'Tab')
  await oldMirror
  await page.waitForFunction(() => window.geniePhoto?.task?.params?.size === 120)
  await page.selectOption('#photoMode select[aria-label="Format"]', 'png')
  await page.waitForFunction(() => window.geniePhoto?.task?.params?.size === 120 && window.geniePhoto?.task?.params?.format === 'png')
  await page.click('[aria-label="Mode"] button[data-mode="reuse"]')
  await page.fill('#photoMode input[aria-label="Tool name"]', 'E2E Thumb 120')
  await page.click('#photoMode button:has-text("Save tool")')
  releaseMirror()
  await page.waitForFunction(() => document.querySelector('#notice')?.textContent?.includes('HIVE Forge tile'))
  await page.waitForSelector('#hiveForgeTiles [data-tile-id]')

  const tilesRes = await (await fetch(srv.baseUrl + '/api/tiles', {headers: {'X-HG-Token': token}})).json()
  const savedTile = tilesRes.tiles.find(tl => tl.name === 'E2E Thumb 120')
  assert.equal(savedTile.source_task_id, photoTask.id)
  assert.equal(savedTile.params.size, 120)
  assert.equal(savedTile.params.format, 'png')
  assert.equal(await page.locator('#photoMode .photo-tool').count(), 1, 'one card for the local and Coordinator copies')
  assert.match(await page.locator('[data-tile-status]').textContent(), /No completed export/)

  const unseen2 = makePng(200, 400, [210, 60, 120])
  await page.locator('#hiveForgeTiles [data-tile-id] input[type="file"]').first().setInputFiles({
    name: 'unseen2.png',
    mimeType: 'image/png',
    buffer: unseen2,
  })
  let tileTask = null
  for (let i = 0; i < 60; i++) {
    const tasksRes = await (await fetch(srv.baseUrl + '/api/tasks', {headers: {'X-HG-Token': token}})).json()
    tileTask = tasksRes.tasks.find(x => x.kind === 'batch' && x.run?.state === 'done' && x.inputs?.files?.some(f => f.name === 'unseen2.png'))
    if (tileTask) break
    await new Promise(r => setTimeout(r, 150))
  }
  assert.ok(tileTask, 'Forge tile batch completed via DBOS Coordinator')
  const outRes = await fetch(srv.baseUrl + `/api/tasks/${tileTask.id}/outputs/${tileTask.outputs[0].id}`, {headers: {'X-HG-Token': token}})
  const outBytes = Buffer.from(await outRes.arrayBuffer())
  assert.deepEqual(pngDimensions(outBytes), {width: 60, height: 120})
  assert.equal(tileTask.tile_id, savedTile.id)
  assert.equal(createHash('sha256').update(outBytes).digest('hex'), tileTask.outputs[0].sha256)

  // Newest tile deliberately has the same label, with every input locked. A reload must preserve
  // the original ID, its editable controls and the exact preview, even when editing after file choice.
  const duplicate = await (await fetch(srv.baseUrl + '/api/tasks/' + photoTask.id + '/tile', {
    method: 'POST', headers: {'X-HG-Token': token, 'Content-Type': 'application/json'},
    body: JSON.stringify({name: savedTile.name, editable: []}),
  })).json()
  assert.notEqual(duplicate.tile.id, savedTile.id)
  await page.reload()
  await page.waitForSelector('body[data-ready="true"]')
  await page.fill('#command', 'photo')
  await page.press('#command', 'Enter')
  await page.click('[aria-label="Mode"] button[data-mode="reuse"]')
  const card = page.locator(`[data-list="tools"] [data-tile-id="${savedTile.id}"]`)
  await card.waitFor()
  assert.equal(await page.locator('#photoMode .photo-tool').count(), 2, 'a duplicate label preserves both tools')
  assert.equal(await page.locator(`[data-tile-id="${duplicate.tile.id}"] .photo-tool-edit`).count(), 0)
  assert.match(await card.locator('[data-tile-status]').textContent(), /Exported with these saved settings/)
  await card.locator('.photo-tool-edit summary').click()
  const third = makePng(1200, 900, [71, 160, 70])
  await card.locator('[aria-label="Choose photos for E2E Thumb 120"]').setInputFiles({
    name: 'unseen3.png', mimeType: 'image/png', buffer: third,
  })
  assert.match(await card.locator('.photo-lines').textContent(), /120 × 90/)
  await card.locator('[aria-label="Size"]').fill('320')
  await card.locator('[aria-label="Size"]').press('Tab')
  assert.match(await card.locator('.photo-lines').textContent(), /320 × 240/)
  const started = page.waitForResponse(res => res.url().endsWith('/api/tiles/' + savedTile.id + '/run'))
  await card.getByRole('button', {name: 'Start batch (1)'}).click()
  const launched = await (await started).json()
  const fetchTask = async id => (await (await fetch(srv.baseUrl + '/api/tasks/' + id, {headers: {'X-HG-Token': token}})).json()).task
  let edited = launched.task
  for (let i = 0; i < 100 && edited.run?.state !== 'done'; i++) {
    await new Promise(r => setTimeout(r, 100))
    edited = await fetchTask(edited.id)
  }
  assert.equal(edited.run.state, 'done')
  assert.equal(edited.tile_id, savedTile.id)
  assert.equal(edited.inputs.files[0].sha256, createHash('sha256').update(third).digest('hex'))
  assert.deepEqual(edited.run.params, {...savedTile.params, size: 320})
  const editedResponse = await fetch(srv.baseUrl + `/api/tasks/${edited.id}/outputs/${edited.outputs[0].id}`, {headers: {'X-HG-Token': token}})
  const editedBytes = Buffer.from(await editedResponse.arrayBuffer())
  assert.deepEqual(pngDimensions(editedBytes), {width: 320, height: 240})
  assert.equal(createHash('sha256').update(editedBytes).digest('hex'), edited.outputs[0].sha256)
  assert.deepEqual((await fetchTask(photoTask.id)).inputs.params, savedTile.params, 'running a variation leaves the original unchanged')

  // 4. All 6 coach-app w/r118-recovered touch physics boards work on Hold with zero LLMs
  await page.fill('#command', 'hold')
  await page.press('#command', 'Enter')
  await page.waitForSelector('select[aria-label="Physics board"]')
  for (const mat of ['jelly', 'water', 'paper', 'cloth', 'fire', 'crystal']) {
    await page.selectOption('select[aria-label="Physics board"]', mat)
    const box = await page.locator('#stage canvas').boundingBox()
    assert.ok(box, 'stage canvas present')
    await page.mouse.move(box.x + box.width * 0.45, box.y + box.height * 0.45)
    await page.mouse.down()
    await page.mouse.move(box.x + box.width * 0.6, box.y + box.height * 0.55, {steps: 4})
    await page.mouse.up()
  }

  // 5. Extensible 7th+ Pantheon role via Skills workspace
  await page.fill('#command', 'skills')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#addForgeRole')
  await page.fill('#addForgeRole input[aria-label="New role id"]', 'audio-lab')
  await page.fill('#addForgeRole input[aria-label="New role display name"]', 'Orpheus')
  await page.fill('#addForgeRole input[aria-label="New role title"]', 'Stem Mastering')
  await page.click('#addForgeRole button:has-text("Add Forge role")')
  await page.waitForSelector('[data-role="audio-lab"]')
  const rolesJson = await (await fetch(srv.baseUrl + '/api/roles', {headers: {'X-HG-Token': token}})).json()
  assert.equal(rolesJson.roles.length, 7)

  // 6. Harmonia Controls + Why? provenance + Manual lock + M4 Stop
  await page.fill('#command', 'controls')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#harmoniaWhy')
  await page.fill('#content input[aria-label="Current intent"]', 'Finish batch export')
  await page.fill('#content input[aria-label="Done condition"]', '3 resized photos verified')
  await page.click('#harmoniaPinIntent')
  await page.waitForFunction(() => document.querySelector('#harmoniaIntentStatus')?.textContent?.includes('Finish batch export'))
  await page.click('#harmoniaWhy')
  await page.waitForFunction(() => document.querySelector('#harmoniaWhyList')?.textContent?.includes('hive.photo.'))
  await page.click('#harmoniaManual')
  await page.waitForFunction(() => document.querySelector('#harmoniaBio')?.textContent?.includes('Manual lock: on'))

  await page.fill('#command', 'stop')
  await page.press('#command', 'Enter')
  await page.waitForFunction(() => document.querySelector('#response')?.textContent?.includes('Stopped immediately'))
  assert.deepEqual(pageErrors, [], 'zero page/console errors during live UI session')

  // 7. DBOS 3.7.0 mid-batch kill + restart recovery with zero duplicate exports + grid05a snapshot parity
  await stopCoordinator(srv)
  srv = await startCoordinator(stateDir, token, {itemDelayMs: 450, readyName: 'ready2.json'})
  const clearRes = await fetch(srv.baseUrl + '/api/system/clear-stop', {method: 'POST', headers: {'X-HG-Token': token}})
  assert.equal(clearRes.ok, true)
  const clearData = await clearRes.json()
  assert.equal(clearData.stop_latched, false, 'user clears M4 Stop latch before new batch')
  const batchCreated = await (await fetch(srv.baseUrl + '/api/tasks', {
    method: 'POST',
    headers: {'X-HG-Token': token, 'Content-Type': 'application/json'},
    body: JSON.stringify({
      goal: 'Crash resume 3-photo batch',
      mode: 'reuse',
      role_id: 'craft',
      kind: 'batch',
      params: {fit: 'long', size: 80, format: 'png', quality: 0.9, enlarge: false, crop: null},
    }),
  })).json()
  const bid = batchCreated.task.id
  for (const [idx, col] of [[1, [10, 200, 30]], [2, [200, 10, 30]], [3, [30, 10, 200]]]) {
    await fetch(srv.baseUrl + `/api/tasks/${bid}/files`, {
      method: 'POST',
      headers: {'X-HG-Token': token, 'Content-Type': 'application/json'},
      body: JSON.stringify({name: `crash${idx}.png`, data_b64: makePng(160, 160, col).toString('base64')}),
    })
  }
  await fetch(srv.baseUrl + `/api/tasks/${bid}/batch/start`, {method: 'POST', headers: {'X-HG-Token': token}})

  // Wait until item 1 finishes (while items 2 & 3 are still running/queued), then kill process mid-batch
  let midTask = null
  for (let i = 0; i < 60; i++) {
    midTask = (await (await fetch(srv.baseUrl + `/api/tasks/${bid}`, {headers: {'X-HG-Token': token}})).json()).task
    const doneN = midTask.run.items.filter(x => x.status === 'done').length
    if (doneN >= 1 && doneN < 3) break
    await new Promise(r => setTimeout(r, 80))
  }
  const doneBeforeKill = midTask.run.items.filter(x => x.status === 'done').length
  assert.ok(doneBeforeKill >= 1 && doneBeforeKill < 3, `expected mid-batch kill at 1 or 2 done, got ${doneBeforeKill}`)
  if (srv.child.exitCode === null) srv.child.kill('SIGKILL')
  await new Promise(r => srv.child.once('exit', r))

  // Restart DBOS Coordinator on same stateDir (0ms delay), let DBOS recover / resume remaining items
  srv = await startCoordinator(stateDir, token, {itemDelayMs: 0, readyName: 'ready3.json'})
  let afterResume = (await (await fetch(srv.baseUrl + `/api/tasks/${bid}`, {headers: {'X-HG-Token': token}})).json()).task
  if (afterResume.run.state !== 'done') {
    await fetch(srv.baseUrl + `/api/tasks/${bid}/batch/resume`, {method: 'POST', headers: {'X-HG-Token': token}})
  }
  for (let i = 0; i < 80; i++) {
    afterResume = (await (await fetch(srv.baseUrl + `/api/tasks/${bid}`, {headers: {'X-HG-Token': token}})).json()).task
    if (afterResume.run.state === 'done') break
    await new Promise(r => setTimeout(r, 100))
  }
  assert.equal(afterResume.run.state, 'done')
  assert.equal(afterResume.outputs.length, 3, 'all 3 items exported')
  assert.equal(new Set(afterResume.outputs.map(o => o.inputId)).size, 3, 'zero duplicate exports across DBOS crash-resume')

  // Verify live Forge/Poseidon snapshot parity with grid05a/forge.mjs validator
  const forgeSnap = await snapshotFromCoordinator(srv.baseUrl, token)
  assert.ok(forgeSnap)
  assert.equal(forgeSnap.state, 'done')
  assert.equal(forgeSnap.progress.done, 3)
  assert.equal(forgeSnap.progress.total, 3)
})
