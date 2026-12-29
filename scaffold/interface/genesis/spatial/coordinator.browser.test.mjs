// Run with CITY_ROOT set to the pinned City checkout.
// HG_ATLAS_HTML selects a frozen bundle; HG_SPATIAL_TEST_DIR selects a proof directory.
// HG_COORDINATOR_PYTHON can select an existing interpreter with coordinator dependencies.
// node --test scaffold/interface/genesis/spatial/coordinator.browser.test.mjs
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {createHash, randomBytes} from 'node:crypto'
import {closeSync, existsSync, mkdirSync, mkdtempSync, openSync, readFileSync, realpathSync, rmSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {dirname, join, resolve} from 'node:path'
import {setTimeout as delay} from 'node:timers/promises'
import {after, before, test} from 'node:test'
import {offlineWorld, projectWorld, WORLD_EDITIONS, WORLD_THEMES} from './world.mjs'

const repo = resolve(import.meta.dirname, '../../../..')
const bundle = resolve(process.env.HG_ATLAS_HTML || resolve(import.meta.dirname, '../Pantheon.local.html'))
const proof = resolve(process.env.HG_SPATIAL_TEST_DIR || join(tmpdir(), 'hg-spatial-browser'))
const studioPython = 'C:/Users/ianmy/AppData/Local/Programs/Python/Python311/python.exe'
const studioSite = 'D:/Plans/hexGenieOS/runtime/python/Lib/site-packages'
const useStudio = !process.env.HG_COORDINATOR_PYTHON && existsSync(studioPython) && existsSync(studioSite)
const python = process.env.HG_COORDINATOR_PYTHON || (useStudio ? studioPython : 'python')
const site = process.env.HG_COORDINATOR_SITE_PACKAGES || (useStudio ? studioSite : undefined)
const endpoint = '/api/v4/slots/world'
// Cold imports and SQLite fixture setup run before the browser starts.
// Keep any host-specific allowance separate from the UI's four-second timer.
const startupMs = Number(process.env.HG_TEST_SERVER_STARTUP_MS ?? 150_000)
assert.ok(Number.isSafeInteger(startupMs) && startupMs > 0 && startupMs <= 600_000)
const controls = ['stop', 'permissions', 'activity', 'memory', 'data_export', 'limits', 'why_result']
const privateLabel = 'Workshop Test Fixture ' + randomBytes(5).toString('hex')
const privateGoal = 'Private Room Task Fixture ' + randomBytes(5).toString('hex')
const token = 't' + randomBytes(32).toString('base64url')   // never a leading dash: argparse would take it for an option
const reads = new Set(['/api/snapshot', '/api/events', '/api/agui/snapshot', '/api/voice/status',
  '/api/forge/snapshot', '/api/profiles', '/api/play'])   // play: "Your progress" under Profiles & Privacy
const actions = new Set(['/api/voice/barge-in', '/api/profiles/guest/enter'])
let browser, context, child, origin, launchUrl, workDir, stateDir, readyPath, logPath, bundleHash
const seen = []
const unexpected = []
const errors = []
const violations = []
let denyWorld = false
let heldWorld = null

function latch() {
  let resolve
  const promise = new Promise(done => { resolve = done })
  return {promise, resolve}
}

function alive() {
  return child && child.exitCode === null && child.signalCode === null
}

async function bounded(condition, message, max = 12000) {
  const deadline = Date.now() + max
  do {
    if (await condition()) return
    await delay(125)
  } while (Date.now() < deadline)
  assert.fail(message)
}

const auth = {'X-HG-Token': token}
const hashBundle = () => createHash('sha256').update(readFileSync(bundle)).digest('hex')
function worldUrl(theme, edition) {
  return `${origin}${endpoint}?pack=${theme}&edition=edition.${edition}`
}

before(async () => {
  mkdirSync(proof, {recursive: true})
  process.env.TEMP = process.env.TMP = proof
  process.env.TMPDIR = proof
  assert.match(readFileSync(bundle, 'utf8').slice(0, 2048), /Troll OS · Home Room/)
  bundleHash = hashBundle()
  console.log('Live coordinator bundle SHA-256', bundleHash)
  workDir = mkdtempSync(join(proof, 'room-'))
  const starting = Date.now()
  stateDir = join(workDir, 'state')
  mkdirSync(stateDir)
  logPath = join(workDir, 'coordinator.log')
  readyPath = join(workDir, 'ready.json')
  const fd = openSync(logPath, 'w')
  try {
    // Use the virtualenv's base interpreter and its pinned package directory
    // directly so the test owns the actual server process on Windows.
    const runServer = [
      ...(site ? [`import site; site.addsitedir(${JSON.stringify(site)})`] : []),
      'import sys',
      'sys.modules["dbos"] = None',
      'print("Importing coordinator", flush=True)',
      'from scaffold.coordinator.server import main',
      'from pathlib import Path',
      'from scaffold.stage6.pack_and_slots import SlotLabelStore',
      'from scaffold.coordinator.task_store import TaskStore',
      'root, label, goal = sys.argv[1:4]',
      'del sys.argv[1:4]',
      'print("Seeding isolated coordinator fixtures", flush=True)',
      'with SlotLabelStore(Path(root) / "stage6_slot_labels.sqlite") as labels:',
      '    labels.set_label("slot:place:P04", label)',
      'tasks = TaskStore(root)',
      'try:',
      '    tasks.create_task(goal=goal)',
      'finally:',
      '    tasks.close()',
      'print("Starting coordinator", flush=True)',
      'raise SystemExit(main())',
    ].join('\n')
    const runtimeEnv = {...process.env, OPENBLAS_NUM_THREADS: '1', OMP_NUM_THREADS: '1',
      MKL_NUM_THREADS: '1', NUMEXPR_NUM_THREADS: '1'}
    child = spawn(python, [...(site ? ['-S'] : []), '-B', '-u', '-c', runServer, stateDir, privateLabel, privateGoal,
      '--host', '127.0.0.1', '--port', '0', '--state-dir', stateDir, '--ready-file', readyPath,
      '--html', bundle, '--token', token, '--no-dbos'],
      {cwd: repo, env: runtimeEnv, stdio: ['ignore', fd, fd], windowsHide: true})
  } finally {
    closeSync(fd)
  }
  let spawnError
  child.on('error', error => { spawnError = error })
  await bounded(async () => {
    if (spawnError) throw spawnError
    if (!alive()) throw new Error('Coordinator exited early. Examine ' + logPath)
    let data
    try { data = JSON.parse(readFileSync(readyPath, 'utf8')) } catch { return false }
    assert.match(data.baseUrl, /^http:\/\/127\.0\.0\.1:\d+$/)
    const boot = new URL(data.launchUrl)
    assert.equal(boot.origin, data.baseUrl)
    assert.equal(boot.pathname, '/')
    assert.ok(boot.searchParams.get('boot'))
    origin = data.baseUrl
    launchUrl = boot.href
    const response = await fetch(origin + '/api/health', {
      headers: auth, signal: AbortSignal.timeout(2000),
    }).catch(() => null)
    if (!response?.ok) return false
    assert.equal((await response.json()).dbos, false)
    rmSync(readyPath)
    return true
  }, 'Temporary coordinator did not become ready; see ' + logPath, startupMs)
  console.log('Isolated coordinator ready after', Date.now() - starting, 'ms, fixture', workDir.split(/[\\/]/).at(-1))
})

after(async () => {
  heldWorld?.release.resolve()
  try {
    await browser?.close()
  } finally {
    if (alive()) {
      const exited = new Promise(resolve => child.once('exit', resolve))
      child.kill('SIGTERM')
      await Promise.race([exited, delay(3000, undefined, {ref: false})])
      if (alive()) {
        child.kill('SIGKILL')
        await Promise.race([exited, delay(3000, undefined, {ref: false})])
      }
    }
    assert.ok(!alive(), 'Temporary coordinator remained active')
    if (workDir) {
      if (readyPath) rmSync(readyPath, {force: true})
      if (stateDir && existsSync(stateDir)) {
        const state = realpathSync(stateDir)
        assert.equal(dirname(state), realpathSync(workDir), 'Fixture state escaped its temporary directory')
        rmSync(state, {recursive: true, force: true, maxRetries: 3, retryDelay: 100})
      }
      writeFileSync(join(workDir, 'browser-requests.json'),
        JSON.stringify({bundleHash, seen, unexpected, errors, violations}, null, 2) + '\n')
    }
    if (bundleHash) assert.equal(hashBundle(), bundleHash, 'Run live checks against one stable local bundle')
  }
})

function authorized(entry) {
  assert.ok(entry.token, 'coordinator request must authenticate by header')
  assert.ok(!entry.search.includes(token), 'session token appeared in query string')
}

async function openRoom() {
  const {cityRequire} = await import('../../grid05a/build.mjs')
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-background-networking', '--disable-extensions',
      '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  })
  context = await browser.newContext({viewport: {width: 1280, height: 950}, serviceWorkers: 'block', reducedMotion: 'reduce'})
  const page = await context.newPage()
  page.setDefaultTimeout(18000)
  page.on('pageerror', error => errors.push(error.message))
  page.on('websocket', () => unexpected.push('WebSocket'))
  page.on('popup', () => unexpected.push('Popup'))
  await page.exposeFunction('reportRoomCsp', directive => violations.push(directive))
  await context.addInitScript(() => {
    window.addEventListener('securitypolicyviolation', event => void window.reportRoomCsp(event.violatedDirective))
  })
  await context.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.protocol === 'data:' || url.protocol === 'blob:') return route.continue()
    const {pathname: path, search} = url
    const method = request.method()
    const local = url.origin === origin
    const boot = url.href === launchUrl
    const root = local && path === '/' && !search
    if (local && method === 'GET' && request.isNavigationRequest() && (boot || root)) return route.continue()
    const allowed = local && ((method === 'GET' && (
      (path === endpoint && (!search || /^\?pack=(plain|greek|starship)$/.test(search))) ||
      (path === '/api/agui/events' && /^\?last_seq=\d+$/.test(search)) ||
      (reads.has(path) && !search)
    )) || (method === 'POST' && actions.has(path) && !search))
    if (!allowed) {
      unexpected.push(method + ' ' + path)
      return route.abort()
    }
    seen.push({path, search, method, token: request.headers()['x-hg-token'] === token})
    if (path === endpoint && denyWorld) {
      denyWorld = false
      return route.continue({headers: {...request.headers(), 'x-hg-token': 'expired-spatial-test-token'}})
    }
    if (path === endpoint && heldWorld && !heldWorld.started) {
      const current = heldWorld
      current.started = true
      const response = await route.fetch()
      current.reply.resolve(response.status())
      await current.release.promise
      return route.fulfill({response})
    }
    return route.continue()
  })
  const root = await page.goto(launchUrl, {waitUntil: 'domcontentloaded'})
  assert.equal(root.status(), 200)
  assert.equal(root.url(), origin + '/')
  assert.equal((await root.request().redirectedFrom().response()).status(), 303)
  await page.locator('body[data-ready="true"]').waitFor({state: 'attached', timeout: 70000})
  await page.getByRole('button', {name: 'HIVE connected', exact: true}).waitFor()
  return page
}

const isWorld = response => new URL(response.url()).pathname === endpoint && response.request().method() === 'GET'
const room = page => page.locator('#homeRoom')
const navigation = page => room(page).getByRole('navigation', {name: 'Home Room navigation'})
const button = (locator, name) => locator.getByRole('button', {name, exact: true})
async function command(page, value) {
  const input = page.locator('#command')
  await input.fill(value)
  await input.press('Enter')
}

async function expectPlace(page, slot, zoom) {
  await room(page).locator(`[data-slot="${slot}"][data-zoom="${zoom}"]`).waitFor()
}

function ids(world) {
  return [...world.places, ...world.domains].map(slot => slot.id).sort()
}

test('World Mapper requires authentication and all nine edition and theme combinations project real menu membership', async () => {
  const url = worldUrl('plain', 'butler')
  assert.equal((await fetch(url, {signal: AbortSignal.timeout(8000)})).status, 401)
  for (const edition of WORLD_EDITIONS) {
    for (const theme of WORLD_THEMES) {
      const response = await fetch(worldUrl(theme, edition), {headers: auth, signal: AbortSignal.timeout(8000)})
      assert.equal(response.status, 200)
      const raw = await response.json()
      const world = projectWorld(raw)
      const offline = offlineWorld(theme, edition)
      assert.deepEqual(ids(world), ids(offline))
      assert.deepEqual(world.positions.map(item => item.id), offline.positions.map(item => item.id))
      assert.deepEqual(Object.keys(world.controls), controls)
      assert.ok(Object.values(world.controls).every(item => item.reachable))
      assert.equal(world.places.find(place => place.id === 'slot:place:P04').title, privateLabel)
      assert.ok(!JSON.stringify(raw).includes(privateGoal))
    }
  }
})

test('live Home Room reads the authorized map, preserves stable slots through themes and Stop, and fails closed', async () => {
  const page = await openRoom()
  const nav = navigation(page)
  const places = button(nav, 'All places')
  await expectPlace(page, 'slot:place:P01', 'Z2')
  await button(nav, 'World tree').click()
  await room(page).locator('[data-zoom="Z0"]').waitFor()
  await button(nav, 'Home Room').click()
  await expectPlace(page, 'slot:place:P01', 'Z2')
  await places.click()
  const list = page.getByRole('dialog', {name: 'All places', exact: true})
  await list.waitFor()
  assert.deepEqual((await list.locator('[data-slot]').evaluateAll(nodes => nodes.map(node => node.dataset.slot))).sort(),
    ids(offlineWorld('plain', 'butler')))
  assert.deepEqual(await list.locator('[data-control]').evaluateAll(nodes => nodes.map(node => node.dataset.control)), controls)
  assert.ok((await list.locator('[data-slot="slot:place:P04"]').innerText()).includes(privateLabel))
  await list.locator('[data-slot="slot:domain:D03"]').click()
  await expectPlace(page, 'slot:domain:D03', 'Z3')
  assert.equal(await room(page).locator('dialog [data-slot]').count(), 0, 'a closed picker retains no household labels')
  await command(page, 'nav_browser')
  await expectPlace(page, 'slot:domain:D03', 'Z3')

  await button(room(page), 'Display settings').click()
  const display = page.getByRole('dialog', {name: 'Display', exact: true})
  const themed = page.waitForResponse(response => isWorld(response) && new URL(response.url()).search === '?pack=greek')
  const requestedAt = Date.now()
  await display.getByLabel('Map labels').selectOption('greek')
  assert.equal((await themed).status(), 200)
  const elapsed = Date.now() - requestedAt
  try {
    await room(page).locator('.roomStatus[data-truth="HIVE connected"]').waitFor()
  } catch (error) {
    const status = await page.evaluate(() => ({
      state: document.querySelector('.roomStatus')?.dataset.truth,
      paused: document.querySelector('#homeRoom')?.dataset.paused,
      zoom: document.querySelector('.roomComposition')?.dataset.zoom,
      dialogOpen: document.querySelector('.roomDialog')?.open,
    }))
    console.log('Theme refresh diagnostics', {elapsed, ...status})
    throw error
  }
  await button(display, 'Close Display').click()
  await expectPlace(page, 'slot:domain:D03', 'Z3')
  assert.equal(await room(page).locator('.roomLocation h3').innerText(),
    offlineWorld('greek', 'butler').domains.find(item => item.id === 'slot:domain:D03').title)

  const stopped = page.waitForResponse(response => new URL(response.url()).pathname === '/api/voice/barge-in')
  await button(nav, 'Stop').click()
  assert.equal((await stopped).status(), 200)
  await room(page).getByText('Motion stopped', {exact: true}).waitFor()
  await expectPlace(page, 'slot:domain:D03', 'Z3')
  await button(room(page), 'Resume view').click()
  await button(nav, 'HIVE connected').waitFor()

  denyWorld = true
  const forbidden = page.waitForResponse(isWorld)
  await button(nav, 'HIVE connected').click()
  assert.equal((await forbidden).status(), 401)
  await button(nav, 'Map unavailable').waitFor()
  await expectPlace(page, 'slot:place:P01', 'Z2')
  assert.ok(await places.isDisabled())
  assert.ok(await button(nav, 'World tree').isDisabled())
  assert.ok(await button(nav, 'Stop').isEnabled())
  assert.equal(await room(page).getByText(privateLabel, {exact: false}).count(), 0)
  const retry = page.waitForResponse(isWorld)
  await button(nav, 'Map unavailable').click()
  assert.equal((await retry).status(), 200)
  await button(nav, 'HIVE connected').waitFor()
  assert.ok(await places.isEnabled())

  heldWorld = {reply: latch(), release: latch(), started: false}
  try {
    await button(nav, 'HIVE connected').click()
    assert.equal(await Promise.race([heldWorld.reply.promise, delay(8000, -1, {ref: false})]), 200)
    await command(page, 'profiles')
    const enter = async () => {
      const entered = page.waitForResponse(response => new URL(response.url()).pathname === '/api/profiles/guest/enter')
      await button(page, 'Enter guest sandbox').click()
      return (await entered).status()
    }
    // The map can still be read under STOP, but nobody is let in, and the page says why.
    assert.equal(await enter(), 423)
    await page.getByText('STOP is on, so profiles stay as they are. Clear STOP first.', {exact: true}).waitFor()
    assert.equal((await fetch(origin + '/api/system/clear-stop', {method: 'POST', headers: {'X-HG-Token': token}})).status, 200)
    assert.equal(await enter(), 200)
    const guestMap = page.waitForResponse(isWorld)
    await button(page, 'Home Room').click()
    assert.deepEqual((await (await guestMap).json()).custom_labels, {})
    await button(nav, 'HIVE connected').waitFor()
    const lateOwnerMap = page.waitForResponse(isWorld)
    heldWorld.release.resolve()
    assert.equal((await (await lateOwnerMap).json()).custom_labels['slot:place:P04'], privateLabel)
    await places.click()
    await list.waitFor()
    assert.equal(await list.getByText(privateLabel, {exact: false}).count(), 0)
    await list.locator('[data-slot="slot:place:P02"]').click()
    await expectPlace(page, 'slot:place:P02', 'Z3')
    assert.equal(await room(page).getByText(privateGoal, {exact: false}).count(), 0)
    assert.doesNotMatch(await room(page).innerText(), /\b\d+ tasks? · HIVE snapshot\b/)
  } finally {
    heldWorld.release.resolve()
  }

  for (const entry of seen) authorized(entry)
  assert.deepEqual(seen.filter(entry => entry.method !== 'GET').map(entry => entry.path),
    ['/api/voice/barge-in', '/api/profiles/guest/enter', '/api/profiles/guest/enter'])
  assert.deepEqual(unexpected, [], 'browser attempted an unapproved destination or operation')
  assert.deepEqual(violations, [], 'CSP blocked an application resource')
  assert.deepEqual(errors, [], 'browser raised an unhandled error')
  await context.close()
  context = null
})
