// Live Playwright E2E for the Focus 17 Genesis UI panels (Motion & Gestures, Speaking Avatar, Teaching Studio)
// against the real loopback HIVE Coordinator in Chrome. Runs in Wave 2, after the shell and client wiring exist.
// Run: node --test scaffold/interface/genesis/focus17.browser.test.mjs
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
const CONTRACT = JSON.parse(readFileSync(resolve(import.meta.dirname, 'fixtures/focus17-contract.json'), 'utf8'))

const shellReads = new Set(['/api/snapshot', '/api/events', '/api/voice/status', '/api/agui/snapshot'])
function allowed(method, { pathname, search }) {
  if (method === 'POST' && pathname === '/api/voice/barge-in') return !search
  if (method === 'GET' && pathname === '/api/agui/events') return /^\?last_seq=\d+$/.test(search)
  if (method === 'GET' && shellReads.has(pathname)) return !search
  const path = pathname.replace(/^\/api\/f17\/teach\/courses\/(python-first-steps|lines-and-slopes)$/, '/api/f17/teach/courses/{course_id}')
  if (!Object.hasOwn(CONTRACT.routes, method + ' ' + path)) return false
  return search === (path === '/api/f17/teach/cards/due' ? '?deck=maths' : '')
}

async function startCoordinator(stateDir, token) {
  mkdirSync(stateDir, { recursive: true })
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, 'ready-focus17.json')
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

// ---------------------------------------------------------------- shared state for the journey page
let browser
let srv
let workDir
let ctx
let page
let origin
let apiLog = [] // every API request in order: {n, method, path, search, body}
const pageErrors = []
const consoleProblems = []
const unexpected = []
const holds = [] // {match(entry) -> bool, gate, entry}
let requestCounter = 0

const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r }); return { promise, resolve } }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

before(async () => {
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
  workDir = mkdtempSync(join(tmpdir(), 'hg-focus17-e2e-'))
  const token = 'f17-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  srv = await startCoordinator(join(workDir, 'state'), token)
  origin = new URL(srv.baseUrl).origin
})
after(async () => {
  try { await ctx?.close() } catch {}
  await browser?.close()
  await stopCoordinator(srv)
  try { rmSync(workDir, { recursive: true, force: true }) } catch {}
})

// ---------------------------------------------------------------- the journey page and its guards
async function openJourney() {
  ctx = await browser.newContext({ viewport: { width: 1180, height: 900 } })
  page = await ctx.newPage()
  page.setDefaultTimeout(35000)
  // all four are registered before the first navigation
  page.on('pageerror', (e) => pageErrors.push('pageerror: ' + e.message))
  page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') consoleProblems.push(m.type() + ': ' + m.text()) })
  await ctx.addInitScript(() => {
    window.__f17Csp = []
    document.addEventListener('securitypolicyviolation', (e) => window.__f17Csp.push(e.violatedDirective + ' ' + e.blockedURI))
  })
  let bootSeen = 0
  await page.route('**/*', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const sameOrigin = url.origin === origin
    const method = req.method()
    const isBoot = sameOrigin && method === 'GET' && url.pathname === '/' && url.search === '?boot=' + new URL(srv.launchUrl).searchParams.get('boot')
    const isRoot = sameOrigin && method === 'GET' && url.pathname === '/' && url.search === ''
    if (isBoot && bootSeen === 0 && req.isNavigationRequest()) { bootSeen += 1; return route.continue() }
    if (isRoot && req.redirectedFrom()?.url() === srv.launchUrl) return route.continue()
    if (!(sameOrigin && allowed(method, url))) {
      unexpected.push(method + ' ' + url.pathname)
      return route.abort()
    }
    const entry = { request: req, n: ++requestCounter, method, path: url.pathname, search: url.search, body: req.postData() ?? null }
    apiLog.push(entry)
    const hold = holds.find((h) => !h.entry && h.match(entry))
    if (!hold) return route.continue()
    hold.entry = entry
    const response = await route.fetch()
    await hold.gate.promise
    return route.fulfill({ response })
  })
  const root = await page.goto(srv.launchUrl, { waitUntil: 'domcontentloaded' })
  const boot = root.request().redirectedFrom()
  assert.equal(bootSeen, 1)
  assert.ok(boot && boot.url() === srv.launchUrl && !boot.redirectedFrom())
  assert.equal((await boot.response()).status(), 303)
  assert.equal(root.status(), 200)
  assert.equal(root.url(), origin + '/')
  await page.waitForSelector('body[data-ready="true"]')
}

async function navigate(cmd) {
  const input = page.locator('#command')
  await input.fill(cmd)
  await input.press('Enter')
  await page.locator('[data-f17-panel="' + cmd + '"]').waitFor({ state: 'visible' })
}

// A click is paired with its own request: the first API entry after the click whose path and body match.
async function clickPaired(selector, { path, bodyIs = null, node, hold = null, query = false }) {
  const seq0 = Number(await page.locator(node).getAttribute('data-seq'))
  const mark = apiLog.length
  if (hold) holds.push(hold)
  await page.locator(selector).click()
  const method = bodyIs === null ? 'GET' : 'POST'
  let entry = null
  const deadline = Date.now() + 15000
  while (!entry && Date.now() < deadline) {
    entry = apiLog.slice(mark).find(r => r.path === path && r.method === method && r.search === (query || '') && r.body === bodyIs)
    if (!entry) await sleep(50)
  }
  assert.ok(entry, 'request for ' + path + ' after the click')
  return { entry, seq0, expectSeq: seq0 + 1, selector: node }
}
const settled = (node, seq) => `${node}[data-seq="${seq}"][data-state="done"], ${node}[data-seq="${seq}"][data-state="error"]`
async function finished(entry) {
  const response = await entry.request.response()
  assert.ok(response, entry.path)
  assert.equal(await response.finished(), null)
  return response
}
async function waitSettled(paired) {
  const response = await finished(paired.entry)
  assert.equal(response.status(), 200)
  await page.waitForSelector(settled(paired.selector, paired.expectSeq))
  assert.equal(await page.locator(paired.selector).getAttribute('data-state'), 'done')
}
const painted = () => page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r()))))

// Wire formats for recorded files come from the contract.
const poseBuffer = Buffer.from(JSON.stringify(CONTRACT.examples_wire.pose_file))
const handBuffer = Buffer.from(JSON.stringify(CONTRACT.examples_wire.hand_file))
async function chooseFile(rowSelector, name, buffer, { path, node }) {
  const seq0 = Number(await page.locator(node).getAttribute('data-seq'))
  const mark = apiLog.length
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.locator(rowSelector + ' button').click()])
  await chooser.setFiles({ name, mimeType: 'application/json', buffer })
  await page.waitForSelector(settled(node, seq0 + 1))
  const calls = apiLog.slice(mark).filter(e => e.path === path)
  const expected = JSON.parse(buffer.toString())
  for (const call of calls) {
    assert.equal(call.method, 'POST')
    assert.equal(call.search, '')
    assert.deepEqual(JSON.parse(call.body), path.endsWith('/reps/count') ? { mode: 'curl', frames: expected.frames } : { frames: expected.frames })
    await finished(call)
  }
  return { seq0, calls }
}

// Canvas sampling: an in-page rAF loop hashes getImageData until told to stop.
async function startSampling(canvasSel) {
  await page.evaluate((sel) => {
    const canvas = document.querySelector(sel)
    const ctx2d = canvas.getContext('2d')
    window.__f17Hashes = []
    window.__f17Sampling = true
    const hash = () => {
      const d = ctx2d.getImageData(0, 0, canvas.width, canvas.height).data
      let h = 2166136261
      for (let i = 0; i < d.length; i += 4) { h ^= d[i] ^ (d[i + 1] << 1) ^ (d[i + 2] << 2) ^ (d[i + 3] << 3); h = Math.imul(h, 16777619) >>> 0 }
      return h
    }
    const loop = () => { if (!window.__f17Sampling) return; window.__f17Hashes.push(hash()); requestAnimationFrame(loop) }
    loop()
  }, canvasSel)
}
const sampled = () => page.evaluate(() => window.__f17Hashes.slice())
const stopSampling = () => page.evaluate(() => { window.__f17Sampling = false; return window.__f17Hashes.slice() })
let restHash = null

// ================================================================= 1
test('boot_redirect_allowed_unexpected_blocked', async () => {
  await openJourney()
  assert.deepEqual(unexpected, [], 'the boot and its follow-up were the only non-API requests')
  for (const [method, path] of [['GET', '/api/unknown'], ['POST', '/api/snapshot'], ['GET', '/api/f17/teach/plot'],
    ['GET', '/api/f17/teach/cards/due?deck=maths&extra=1'], ['GET', '/api/events?unknown=true']]) {
    assert.equal(allowed(method, new URL(path, origin)), false)
  }
  // the deliberate block runs on a separate control page in its own context
  const controlCtx = await browser.newContext()
  try {
    const control = await controlCtx.newPage()
    await controlCtx.addInitScript(() => {
      window.__f17Csp = []
      document.addEventListener('securitypolicyviolation', (e) => window.__f17Csp.push(e.violatedDirective))
    })
    const reached = []
    control.on('request', (r) => { if (r.url().startsWith('https://example.invalid')) reached.push(r.url()) })
    // W2: the boot token is single-use (server.py serve_genesis_ui), so the control page reuses the journey's session cookie.
    await controlCtx.addCookies(await ctx.cookies(origin))
    await control.goto(origin + '/', { waitUntil: 'domcontentloaded' })
    await control.evaluate(() => fetch('https://example.invalid').catch(() => 'blocked'))
    // W2: the live page carries the same policy twice (the CSP header and the meta tag, server.py serve_genesis_ui),
    // and Chrome reports one violation per policy: one blocked fetch gives exactly two connect-src events.
    await control.waitForFunction(() => window.__f17Csp.length >= 2)
    await sleep(200)
    const csp = await control.evaluate(() => window.__f17Csp)
    assert.equal(csp.length, 2, JSON.stringify(csp))
    for (const v of csp) assert.match(v, /connect-src/)
    assert.deepEqual(reached, [], 'the blocked request reached no network')
  } finally { await controlCtx.close() }
  assert.deepEqual(await page.evaluate(() => window.__f17Csp), [], 'the journey page saw no violation')
})

// ================================================================= 2
test('motion_status_and_kill', async () => {
  await navigate('motionstudio')
  await page.waitForSelector('#hgF17MotionStatus[data-state="done"]')
  let status = await page.locator('#hgF17MotionStatus').innerText()
  assert.match(status, /NOT_RUN/)
  assert.match(status, /Analysis is closed/)
  assert.match(status, /Gesture approval is not available in this build/)

  const on = await clickPaired('#hgF17MotionCameraOnBtn', { path: '/api/v4/sensors/toggle', node: '#hgF17MotionToggle', bodyIs: JSON.stringify({ kind: 'camera', enabled: true }) })
  await waitSettled(on)
  const reps = await chooseFile('#hgF17MotionPoseFile', 'pose.json', poseBuffer, { path: '/api/f17/motion/reps/count', node: '#hgF17MotionReps' })
  assert.equal(reps.calls.length, 1)
  assert.equal(await page.locator('#hgF17MotionReps').getAttribute('data-state'), 'done')
  assert.match(await page.locator('#hgF17MotionReps').innerText(), /Reps counted: \d+/)

  const statusSeq = Number(await page.locator('#hgF17MotionStatus').getAttribute('data-seq'))
  const kill = await clickPaired('#hgF17MotionKillBtn', { path: '/api/v4/sensors/kill', node: '#hgF17MotionKill', bodyIs: JSON.stringify({ reason: 'user_kill_switch' }) })
  await waitSettled(kill)
  await page.waitForSelector(settled('#hgF17MotionStatus', statusSeq + 1))
  status = await page.locator('#hgF17MotionStatus').innerText()
  assert.match(status, /Analysis is closed/)
})

// ================================================================= 3
test('kill_then_count_shows_409', async () => {
  const reps = await chooseFile('#hgF17MotionPoseFile', 'pose.json', poseBuffer, { path: '/api/f17/motion/reps/count', node: '#hgF17MotionReps' })
  assert.equal(reps.calls.length, 1)
  assert.equal(await page.locator('#hgF17MotionReps').getAttribute('data-state'), 'error')
  assert.match(await page.locator('#hgF17MotionReps').innerText(), /Camera is off or was stopped\./)
})

// ================================================================= 4
test('teach_python_course_not_run_and_lines_plot', async () => {
  await navigate('teachstudio')
  await page.waitForSelector('#hgF17TeachStatus[data-state="done"]')
  const reason = (await page.locator('#hgF17TeachStatus .hold-frame p').nth(1).innerText()).trim()
  assert.ok(reason.length > 0)
  const open = await clickPaired('#hgF17TeachOpen-python-first-steps', { path: '/api/f17/teach/courses/python-first-steps', node: '#hgF17TeachCourse' })
  await waitSettled(open)
  const codeSteps = page.locator('#hgF17TeachCourse .f17-step', { hasText: 'Running code' })
  assert.ok((await codeSteps.count()) >= 1)
  for (let i = 0; i < (await codeSteps.count()); i++) {
    const t = await codeSteps.nth(i).innerText()
    assert.match(t, /NOT_RUN/)
    assert.ok(t.includes(reason), 'the reason shows on each code step')
  }
  assert.equal(await page.locator('#hgF17TeachCourse button', { hasText: /\brun\b/i }).count(), 0)

  const lines = await clickPaired('#hgF17TeachOpen-lines-and-slopes', { path: '/api/f17/teach/courses/lines-and-slopes', node: '#hgF17TeachCourse' })
  await waitSettled(lines)
  await page.locator('#hgF17TeachPlotExpr').fill('2*x+1')
  const plot = await clickPaired('#hgF17TeachPlotBtn', { path: '/api/f17/teach/plot', node: '#hgF17TeachPlot', bodyIs: JSON.stringify({ expr: '2*x+1' }) })
  await waitSettled(plot)
  const inked = await page.evaluate(() => {
    const c = document.querySelector('#hgF17TeachPlot canvas')
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data
    for (let i = 3; i < d.length; i += 4) if (d[i] !== 0) return true
    return false
  })
  assert.equal(inked, true, 'the plot canvas has non-transparent pixels')
  assert.ok((await page.locator('#hgF17TeachPlot table tbody tr').count()) > 0, 'the table has rows')

  // the lesson step plot, scoped to its own canvas
  const stepPlot = await clickPaired('#hgF17Step-lines-and-slopes-graph-plotBtn', { path: '/api/f17/teach/plot', bodyIs: JSON.stringify({ expr: '2*x+1', x_min: -5, x_max: 5 }), node: '#hgF17Step-lines-and-slopes-graph-plot' })
  await waitSettled(stepPlot)
  const step = page.locator('#hgF17Step-lines-and-slopes-graph-plot')
  assert.equal(await step.locator('#stage canvas').evaluate(c => {
    const pixels = c.getContext('2d').getImageData(0, 0, c.width, c.height).data
    for (let i = 0; i < pixels.length; i += 4) if (pixels[i + 2] > pixels[i] + 30 && pixels[i + 3]) return true
    return false
  }), true, 'ink from the graph itself, not just its axes')
  assert.ok(await step.locator('tbody tr').count() > 1)
  assert.deepEqual(await step.locator('tbody tr').first().locator('td').allTextContents(), ['-5', '-9'])
})

// ================================================================= 5
test('cards_add_review_export_download', async () => {
  const front = 'slope of 2*x+1'
  await page.locator('#hgF17TeachDeck').fill('maths')
  await page.locator('#hgF17TeachCardFront').fill(front)
  await page.locator('#hgF17TeachCardBack').fill('2')
  await page.locator('#hgF17TeachCardTags').fill('lines')
  const add = await clickPaired('#hgF17TeachCardAddBtn', { path: '/api/f17/teach/cards/add', node: '#hgF17TeachCardAdd', bodyIs: JSON.stringify({ deck: 'maths', front, back: '2', tags: ['lines'] }) })
  await waitSettled(add)
  assert.equal(await page.locator('#hgF17TeachCardAdd').getAttribute('data-state'), 'done')

  const due = await clickPaired('#hgF17TeachDueBtn', { path: '/api/f17/teach/cards/due', node: '#hgF17TeachCardsDue', query: '?deck=maths' })
  await waitSettled(due)
  assert.match(await page.locator('#hgF17TeachCardsDue').innerText(), /Ready to review/)
  assert.ok((await page.locator('#hgF17TeachCardsDue').innerText()).includes(front))
  const grade = page.locator('#hgF17TeachCardsDue [id^="hgF17TeachGrade-"][id$="-5"]')
  assert.equal(await grade.count(), 1)
  const card_id = (await (await add.entry.request.response()).json()).card.id
  const review = await clickPaired('#hgF17TeachCardsDue [id^="hgF17TeachGrade-"][id$="-5"]', { path: '/api/f17/teach/cards/review', node: '#hgF17TeachCardReview', bodyIs: JSON.stringify({ card_id, grade: 5 }) })
  await waitSettled(review)
  assert.equal((await page.locator('#hgF17TeachCardsDue').innerText()).includes(front), false, 'the graded card left the list')

  const exp = await clickPaired('#hgF17TeachExportBtn', { path: '/api/f17/teach/cards/export', node: '#hgF17TeachExport', bodyIs: JSON.stringify({ deck: 'maths' }) })
  await waitSettled(exp)
  const [download] = await Promise.all([page.waitForEvent('download'), page.locator('#hgF17TeachExportSave').click()])
  const saved = readFileSync(await download.path(), 'utf8')
  assert.equal(saved, '#separator:tab\n#html:false\n#notetype:Basic\n#deck:maths\n#tags column:3\n' + front + '\t2\tlines\n')
})

// ================================================================= 6
test('avatar_speak_changes_then_rests', async () => {
  await navigate('avatarstudio')
  await page.waitForSelector('#hgF17AvatarStatus[data-state="done"]')
  await startSampling('#hgF17AvatarCanvas')
  await sleep(200)
  restHash = (await sampled())[0]
  assert.ok(restHash !== undefined)
  await page.locator('#hgF17AvatarText').fill('hello world')
  const speak = await clickPaired('#hgF17AvatarSpeakBtn', { path: '/api/f17/avatar/lipsync', node: '#hgF17AvatarSpeak', bodyIs: JSON.stringify({ text: 'hello world' }) })
  await waitSettled(speak)
  const timeline = await (await speak.entry.request.response()).json()
  const end = Math.max(...timeline.frames.map(f => f.t1))
  assert.ok(end > 0)
  const afterEnd = await page.evaluate(ms => performance.now() + ms, end * 1000)
  await page.waitForFunction(({ rest, afterEnd }) => {
    const h = window.__f17Hashes
    return performance.now() > afterEnd && h.some(x => x !== rest) && h.at(-1) === rest
  }, { rest: restHash, afterEnd }, { timeout: 20000 })
  const hashes = await stopSampling()
  assert.ok(hashes.some((x) => x !== restHash), 'a changed frame was sampled')
  assert.equal(hashes[hashes.length - 1], restHash, 'the final frame is the rest snapshot')
})

// ================================================================= 7
test('delayed_speak_then_stop_stays_at_rest', async () => {
  await page.locator('#hgF17AvatarText').fill('this response arrives after stop')
  const gate = deferred()
  const hold = { gate, match: (e) => e.path === '/api/f17/avatar/lipsync', entry: null }
  const speak = await clickPaired('#hgF17AvatarSpeakBtn', { path: '/api/f17/avatar/lipsync', node: '#hgF17AvatarSpeak', hold, bodyIs: JSON.stringify({ text: 'this response arrives after stop' }) })
  await page.locator('#hgF17AvatarStopBtn').click()
  gate.resolve()
  await finished(speak.entry)
  await startSampling('#hgF17AvatarCanvas')
  await sleep(1000)
  const hashes = await stopSampling()
  assert.ok(hashes.length > 5)
  assert.ok(hashes.every((x) => x === restHash), 'the canvas stayed at rest')
  assert.notEqual(await page.locator('#hgF17AvatarSpeak').getAttribute('data-state'), 'busy')
  assert.equal(speak.expectSeq, Number(await page.locator('#hgF17AvatarSpeak').getAttribute('data-seq')))
})

// ================================================================= 8
test('navigate_during_playback_tears_down', async () => {
  const errorsBefore = pageErrors.length
  await page.locator('#hgF17AvatarText').fill('a long sentence that keeps the mouth moving for a little while, so we can leave in the middle of it')
  const speak = await clickPaired('#hgF17AvatarSpeakBtn', { path: '/api/f17/avatar/lipsync', node: '#hgF17AvatarSpeak', bodyIs: JSON.stringify({ text: await page.locator('#hgF17AvatarText').inputValue() }) })
  await waitSettled(speak)
  await navigate('teachstudio')
  await sleep(300)
  await navigate('avatarstudio')
  await page.waitForSelector('#hgF17AvatarCanvas')
  await startSampling('#hgF17AvatarCanvas')
  await sleep(800)
  const hashes = await stopSampling()
  assert.equal(pageErrors.length, errorsBefore, 'no page error')
  assert.ok(hashes.every((x) => x === restHash), 'the canvas is at rest')
})

// ================================================================= 9
test('overlapping_plots_render_newest_only', async () => {
  await navigate('teachstudio')
  const first = deferred()
  const hold = { gate: first, match: (e) => e.path === '/api/f17/teach/plot' && e.body === JSON.stringify({ expr: 'x^2' }), entry: null }
  await page.locator('#hgF17TeachPlotExpr').fill('x^2')
  const p1 = await clickPaired('#hgF17TeachPlotBtn', { path: '/api/f17/teach/plot', node: '#hgF17TeachPlot', hold, bodyIs: JSON.stringify({ expr: 'x^2' }) })
  await page.locator('#hgF17TeachPlotExpr').fill('x+1')
  const p2 = await clickPaired('#hgF17TeachPlotBtn', { path: '/api/f17/teach/plot', node: '#hgF17TeachPlot', bodyIs: JSON.stringify({ expr: 'x+1' }) })
  assert.equal(p2.expectSeq, p1.expectSeq + 1)
  await waitSettled(p2)
  const second = await page.locator('#hgF17TeachPlot').innerHTML()
  first.resolve()
  await finished(p1.entry)
  await painted()
  assert.equal(await page.locator('#hgF17TeachPlot').innerHTML(), second, 'the older response did not replace the newer one')
  assert.equal(await page.locator('#hgF17TeachPlot').getAttribute('data-seq'), String(p2.expectSeq))
})

// ================================================================= 11
test('test_identical_request_pairing_and_clean_csp', async () => {
  const body = JSON.stringify({ expr: '3*x-2' })
  await page.locator('#hgF17TeachPlotExpr').fill('3*x-2')
  const gates = [deferred(), deferred()]
  const holdA = { gate: gates[0], match: (e) => e.path === '/api/f17/teach/plot' && e.body === body, entry: null }
  const a = await clickPaired('#hgF17TeachPlotBtn', { path: '/api/f17/teach/plot', node: '#hgF17TeachPlot', bodyIs: body, hold: holdA })
  const holdB = { gate: gates[1], match: (e) => e.path === '/api/f17/teach/plot' && e.body === body, entry: null }
  const b = await clickPaired('#hgF17TeachPlotBtn', { path: '/api/f17/teach/plot', node: '#hgF17TeachPlot', bodyIs: body, hold: holdB })
  assert.ok(a.entry.n < b.entry.n, 'two distinct request objects, in click order')
  assert.equal(a.entry.body, b.entry.body, 'identical bodies')
  assert.equal(b.expectSeq, a.expectSeq + 1)
  // release in reverse order: the newest renders, then the older one is dropped
  gates[1].resolve()
  await waitSettled(b)
  assert.notEqual(a.entry.request, b.entry.request)
  const result = page.locator('#hgF17TeachPlot')
  // A re-render with identical HTML is still an observable replacement.
  await result.evaluate(n => {
    window.__changes = 0
    window.__observer = new MutationObserver(() => window.__changes++)
    window.__observer.observe(n, { attributes: true, childList: true, subtree: true, characterData: true })
  })
  gates[0].resolve()
  await finished(a.entry)
  await painted()
  assert.equal(await page.evaluate(() => window.__changes), 0)
  await result.evaluate(n => n.replaceChildren(...n.childNodes))
  await painted()
  assert.ok(await page.evaluate(() => { window.__observer.disconnect(); return window.__changes }) > 0)
  assert.equal(await page.locator('#hgF17TeachPlot').getAttribute('data-seq'), String(b.expectSeq))
  assert.deepEqual(await page.evaluate(() => window.__f17Csp), [], 'the journey page recorded no CSP event')
})

test('Home, Return, Escape and menu dispose pending uploads and playback on same-studio reentry', async () => {
  const leave = async action => {
    if (action.startsWith('#')) await page.locator(action).click()
    else await page.keyboard.press(action)
    await page.waitForSelector('body[data-page=""]')
    if (action === 'F2') await page.keyboard.press('Escape')
  }
  for (const action of ['#close', '#return', 'Escape', 'F2']) {
    await navigate('motionstudio')
    await page.evaluate(() => {
      window.__previousText = File.prototype.text
      File.prototype.text = function () {
        window.__readPending = new Promise(resolve => { window.__deliverRead = resolve })
        return window.__readPending
      }
    })
    const mark = apiLog.length
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.locator('#hgF17MotionHandsFile button').click()])
    await chooser.setFiles({ name: 'hands.json', mimeType: 'application/json', buffer: handBuffer })
    await page.waitForFunction(() => !!window.__deliverRead)
    await leave(action)
    await navigate('motionstudio')
    await page.evaluate(text => {
      File.prototype.text = window.__previousText
      window.__deliverRead(text)
      delete window.__deliverRead
    }, handBuffer.toString())
    await painted()
    assert.equal(apiLog.slice(mark).filter(e => e.path.endsWith('/gestures/detect')).length, 0, action)
    await navigate('avatarstudio')
    const text = 'this should never start after leaving ' + action
    await page.locator('#hgF17AvatarText').fill(text)
    const gate = deferred()
    const hold = { gate, match: e => e.path === '/api/f17/avatar/lipsync', entry: null }
    const call = await clickPaired('#hgF17AvatarSpeakBtn', { path: '/api/f17/avatar/lipsync', node: '#hgF17AvatarSpeak', bodyIs: JSON.stringify({ text }), hold })
    await leave(action)
    await navigate('avatarstudio')
    await startSampling('#hgF17AvatarCanvas')
    gate.resolve()
    await finished(call.entry)
    await painted()
    assert.equal(await page.locator('#hgF17AvatarText').inputValue(), '')
    assert.equal(await page.locator('#hgF17AvatarSpeak').getAttribute('data-state'), 'idle')
    const samples = await stopSampling()
    assert.ok(samples.length && samples.every(x => x === restHash))
  }
})

test('typed global Stop interrupts a delayed avatar before the response returns', async () => {
  const text = 'a response pending during a global stop'
  await page.locator('#hgF17AvatarText').fill(text)
  const gate = deferred()
  const hold = { gate, match: e => e.path === '/api/f17/avatar/lipsync', entry: null }
  const call = await clickPaired('#hgF17AvatarSpeakBtn', { path: '/api/f17/avatar/lipsync',
    node: '#hgF17AvatarSpeak', bodyIs: JSON.stringify({ text }), hold })
  const input = page.locator('#command')
  await input.fill('stop')
  const [stop] = await Promise.all([page.waitForResponse(r => r.url() === origin + '/api/voice/barge-in'), input.press('Enter')])
  assert.equal(stop.status(), 200)
  assert.equal(await page.locator('#hgF17AvatarText').inputValue(), '')
  gate.resolve()
  await finished(call.entry)
  await painted()
  assert.equal(await page.locator('#hgF17AvatarSpeak').getAttribute('data-state'), 'idle')
})

// ================================================================= 10
test('zero page errors, zero CSP violations, zero unexpected requests', async () => {
  assert.deepEqual(pageErrors, [])
  // W2: two messages are made by this file itself, not by the page: Chrome logs the 409 that kill_then_count_shows_409
  // asks for, and warns about startSampling's own getImageData readbacks. Exactly those are allowed; anything else fails.
  const own = [
    'error: Failed to load resource: the server responded with a status of 409 (Conflict)',
    'warning: Canvas2D: Multiple readback operations using getImageData are faster with the willReadFrequently attribute set to true. See: https://html.spec.whatwg.org/multipage/canvas.html#concept-canvas-will-read-frequently',
  ]
  assert.ok(consoleProblems.filter((m) => m === own[0]).length <= 1, 'at most the one intended 409')
  assert.deepEqual(consoleProblems.filter((m) => !own.includes(m)), [])
  assert.deepEqual(unexpected, [])
  assert.deepEqual(await page.evaluate(() => window.__f17Csp), [])
})
