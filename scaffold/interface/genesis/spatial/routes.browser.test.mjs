// Run against the built local room with the pinned City checkout in CITY_ROOT.
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {after, before, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../grid05a/build.mjs'
import {STYLES} from './boards.mjs'
import {offlineWorld} from './world.mjs'

const html = process.env.HG_ATLAS_HTML
  ? pathToFileURL(process.env.HG_ATLAS_HTML)
  : new URL('../Pantheon.local.html', import.meta.url)
const world = offlineWorld('plain', 'pantheon')
const place = n => 'slot:place:P' + String(n).padStart(2, '0')
const domain = n => 'slot:domain:D' + String(n).padStart(2, '0')
const allIds = [...Array.from({length: 14}, (_, i) => place(i + 1)),
  ...Array.from({length: 9}, (_, i) => domain(i + 1))]
const controlIds = ['stop', 'permissions', 'activity', 'memory', 'data_export', 'limits', 'why_result']
const {chromium} = cityRequire('playwright')
const digest = () => createHash('sha256').update(readFileSync(html)).digest('hex')
let browser, built

before(async () => {
  built = digest()
  console.log('Offline routing bundle SHA-256', built)
  browser = await chromium.launch({channel: 'chrome', args: [
    '--disable-background-networking', '--disable-extensions', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
  ]})
})

after(async () => {
  await browser?.close()
  assert.equal(digest(), built, 'Run the route checks against one stable local build')
})

async function openRoom(t) {
  const context = await browser.newContext({
    offline: true, serviceWorkers: 'block', reducedMotion: 'reduce', viewport: {width: 1360, height: 1020},
  })
  const page = await context.newPage()
  page.setDefaultTimeout(10_000)
  const unexpected = []
  page.on('request', request => {
    if (/^(https?|wss?):/i.test(request.url())) unexpected.push('Attempted external request')
  })
  page.on('websocket', () => unexpected.push('Opened a WebSocket'))
  page.on('popup', () => unexpected.push('Opened a popup'))
  page.on('download', () => unexpected.push('Started a download'))
  page.on('pageerror', error => unexpected.push(error.message))
  page.on('console', message => {
    if (message.type() === 'error') unexpected.push(message.text().slice(0, 180))
  })
  await context.route(/^(https?|wss?):/i, route => route.abort())
  t.after(async () => {
    await context.close()
    assert.deepEqual(unexpected, [], 'The local route journey only opens built-in views')
  })
  await page.goto(html.href)
  await page.waitForSelector('body[data-ready="true"]')
  await page.evaluate(() => document.fonts.ready)
  assert.equal(await page.evaluate(() => navigator.onLine), false)
  const room = page.getByRole('region', {name: 'Pantheon'})
  await room.waitFor()
  return {
    page, room, panel: room.locator('.roomComposition'),
    openPlaces: room.getByRole('button', {name: 'All places', exact: true}),
    places: page.getByRole('dialog', {name: 'All places', exact: true}),
  }
}

async function atSlot(fixture, id) {
  assert.equal(await fixture.panel.getAttribute('data-slot'), id)
  assert.equal(await fixture.panel.getAttribute('data-zoom'), id === place(1) ? 'Z2' : 'Z3')
  assert.equal(fixture.page.url(), html.href)
}

async function openIndex(fixture, keyboard = false) {
  if (keyboard) await fixture.openPlaces.press('Enter')
  else await fixture.openPlaces.click()
  await fixture.places.waitFor()
}

async function checkIndex(fixture) {
  const menu = await fixture.places.getByRole('button').evaluateAll(buttons => buttons
    .filter(button => button.hasAttribute('data-slot') || button.hasAttribute('data-control'))
    .map(button => ({
      slot: button.dataset.slot,
      control: button.dataset.control,
      available: !button.matches(':disabled, [aria-disabled="true"]') &&
        button.getClientRects().length > 0 && Boolean(button.textContent.trim()),
    })))
  assert.deepEqual(menu.filter(item => item.slot).map(item => item.slot).sort(), [...allIds].sort())
  assert.deepEqual(menu.filter(item => item.control).map(item => item.control).sort(), [...controlIds].sort())
  assert.ok(menu.every(item => item.available), 'Every indexed destination and control is available')
}

async function chooseIndex(fixture, id, keyboard = false) {
  const target = fixture.places.getByRole('button').and(fixture.places.locator(`button[data-slot="${id}"]`))
  if (keyboard) await target.press('Enter')
  else await target.click()
  await fixture.places.waitFor({state: 'hidden'})
  await atSlot(fixture, id)
}

async function scoreSeats(fixture, parentId, scored) {
  const expected = world.positions.filter(seat => seat.parent === parentId)
  const details = fixture.room.locator('.roomLocation details').filter({
    has: fixture.page.getByText(/^Positions · \d+$/),
  })
  assert.equal(await details.count(), expected.length ? 1 : 0, `Positions section for ${parentId}`)
  if (!expected.length) return
  await details.locator('summary').click()
  assert.equal(await details.getAttribute('open'), '')
  const rows = await details.locator('.roomSeat').evaluateAll(items => items.map(item => ({
    title: item.querySelector('strong').textContent,
    job: item.children[1].textContent,
    lock: item.children[2].textContent,
  })))
  assert.deepEqual(rows, expected.map(seat => ({
    title: seat.title,
    job: seat.job,
    lock: seat.lock + (seat.advanced ? ' · advanced' : ''),
  })), `Seat titles, jobs and access states for ${parentId}`)
  for (const seat of expected) scored.add(seat.id)
}

test('every canonical slot can reach every offered destination in two inputs under all view styles', {timeout: 180_000}, async t => {
  const fixture = await openRoom(t)
  const {page, room} = fixture
  const view = room.getByRole('group', {name: 'View', exact: true})
  const scored = new Set()
  const cycle = [...allIds.slice(1), allIds[0]]
  for (const mode of STYLES) {
    const choice = view.getByRole('button', {name: mode, exact: true})
    await choice.click()
    assert.equal(await choice.getAttribute('aria-pressed'), 'true')
    await page.waitForFunction(mode => document.getElementById('homeRoom')?.dataset.mode === mode &&
      window.genieRoom?.idle, mode, {timeout: 15_000})
    let start = place(1)
    for (const id of cycle) {
      await atSlot(fixture, start)
      // One physical traversal from each start and the full option set inspected
      // at every start, without rerendering all 529 possible routes per style.
      await openIndex(fixture)
      await checkIndex(fixture)
      await chooseIndex(fixture, id)
      if (mode === STYLES[0]) {
        if (id.startsWith('slot:place:') && id !== place(1)) await scoreSeats(fixture, id, scored)
        if (id === domain(9)) await scoreSeats(fixture, place(1), scored)
      }
      start = id
    }
    assert.equal(await choice.getAttribute('aria-pressed'), 'true')
    console.log(`${mode}: 23 two-input routes, 529 available start/destination pairs, 7 controls per start`)
  }
  assert.deepEqual([...scored].sort(), world.positions.map(seat => seat.id).sort())
  assert.equal(scored.size, 21)
})

test('keyboard dismiss, each region, and the legacy commands keep accessible safe navigation', {timeout: 90_000}, async t => {
  const fixture = await openRoom(t)
  const {room, page, panel} = fixture
  await openIndex(fixture, true)
  await page.keyboard.press('Escape')
  await fixture.places.waitFor({state: 'hidden'})
  assert.equal(await fixture.openPlaces.evaluate(button => button === document.activeElement), true)
  await atSlot(fixture, place(1))
  await openIndex(fixture, true)
  await chooseIndex(fixture, place(1), true)

  for (const [branch, title, description, target, slot] of [
    ['above', 'Crown', 'Home and results', 'Results', place(6)],
    ['center', 'Trunk', 'Work and memory', 'Workshop', place(4)],
    ['below', 'Roots', 'Storage and resources', 'Resources', place(12)],
    ['edge', 'Boundary', 'Permissions', 'Permission request', place(11)],
  ]) {
    await room.getByRole('button', {name: 'World tree', exact: true}).click()
    assert.equal(await panel.getAttribute('data-zoom'), 'Z0')
    const byAnchor = (id, name) => room.getByRole('button', {name, exact: true}).and(
      room.locator(`.roomAnchors button[data-anchor="${id}"]`))
    await byAnchor(branch, title + ' · ' + description).click()
    assert.equal(await panel.getAttribute('data-zoom'), 'Z1')
    assert.equal(await room.getByRole('heading', {name: title, exact: true}).count(), 1)
    await byAnchor(slot, target).click()
    await atSlot(fixture, slot)
    await room.getByRole('button', {name: 'Home Room', exact: true}).click()
    await atSlot(fixture, place(1))
  }

  await room.getByRole('button', {name: 'World tree', exact: true}).click()
  await openIndex(fixture)
  await checkIndex(fixture)
  await chooseIndex(fixture, place(6))
  await room.getByRole('button', {name: '← Crown', exact: true}).click()
  assert.equal(await panel.getAttribute('data-zoom'), 'Z1')
  await openIndex(fixture)
  await checkIndex(fixture)
  await chooseIndex(fixture, domain(8))

  const command = page.getByRole('textbox', {name: 'Type a sentence or a command', exact: true})
  const jump = async input => {
    await command.fill(input)
    await command.press('Enter')
  }
  for (const [alias, id] of [
    ['hive_core', place(1)], ['creative_studio', place(4)], ['nav_browser', domain(3)],
    ['notes_archive', place(5)], ['system_telemetry', place(12)], ['file_trunk', place(5)],
    ['security_vault', place(10)], ['arcade_games', place(4)], ['sound_audio', domain(1)],
    ['comms_harbor', domain(9)], ['terminal_forge', domain(5)],
  ]) {
    await jump(alias)
    await atSlot(fixture, id)
  }
  const frames = () => page.evaluate(() => window.genieRoom.frames)
  for (const alias of ['backup_history', 'kernel_drivers']) {
    await jump(alias)
    await atSlot(fixture, domain(5))
    const status = room.locator('.roomAlert [role=status]')
    // The answer is written by the command itself, not by a later frame: it is there at once ...
    assert.equal(await status.textContent(), 'Destination unavailable in this view.')
    // ... and it survives the frames that follow. Every frame rewrites the status line from the render state,
    // so a notice kept only in the DOM was wiped by whichever frame came next (the intermittent failure).
    const drawn = await frames()
    await page.setViewportSize({width: 1300 + drawn % 7, height: 1000}) // a resize always asks for a frame
    await page.waitForFunction(n => window.genieRoom.frames > n, drawn)
    assert.equal(await status.textContent(), 'Destination unavailable in this view.', alias + ' after a frame')
  }
  // The next command or view replaces the notice.
  await jump('hive_core')
  await atSlot(fixture, place(1))
  await page.waitForFunction(() => document.querySelector('.roomAlert [role=status]').textContent === '') // the frame it asked for
  console.log('All four region branches, 11 alias routes and two fail-closed legacy commands verified')
})
