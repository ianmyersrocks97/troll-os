// Live desktop journey against the rebuilt Genesis page and two isolated local profiles.
// Requires the project's pinned Playwright, Chrome and Python runtime.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn, spawnSync} from 'node:child_process'
import {createHash, randomBytes} from 'node:crypto'
import {once} from 'node:events'
import {mkdtempSync, readFileSync, rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {setTimeout as delay} from 'node:timers/promises'
import {cityRequire} from '../grid05a/build.mjs'

const project = resolve(import.meta.dirname, '../../..')
const python = process.env.HG_TEST_PYTHON || 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

// The venv executable on Windows is a launcher. Let the actual server exit on stdin close.
const launch = [
  'import threading,sys,_thread',
  'from scaffold.coordinator.server import main',
  'threading.Thread(target=lambda: (sys.stdin.readline(), _thread.interrupt_main()),daemon=True).start()',
  'raise SystemExit(main())'
].join('\n')

async function journey(t, scenario) {
  const dir = mkdtempSync(join(tmpdir(), 'hg-circles-'))
  const token = randomBytes(24).toString('hex')
  const ready = join(dir, 'ready.json')
  const child = spawn(python, ['-B', '-c', launch, '--state-dir', join(dir, 'state'), '--no-dbos',
    '--port', '0', '--token', token, '--ready-file', ready], {
    cwd: project, env: {...process.env, TEMP: dir, TMP: dir}, stdio: ['pipe', 'ignore', 'pipe'], windowsHide: true
  })
  let log = '', browser, page
  child.stderr.on('data', chunk => { log = (log + String(chunk)).slice(-3000) })
  t.after(async () => {
    await browser?.close()
    if (child.exitCode === null) {
      const done = once(child, 'exit')
      child.stdin.end()
      await Promise.race([done, delay(12000, null, {ref: false})])
      if (child.exitCode === null && !child.signalCode) child.kill()
    }
    rmSync(dir, {recursive: true, force: true, maxRetries: 3})
  })
  let info
  for (let n = 0; n < 1200 && child.exitCode === null && !info; n++) {
    try { info = JSON.parse(readFileSync(ready, 'utf8')) } catch { await delay(200) }
  }
  assert.ok(info, 'Local coordinator did not start. ' + log)
  const api = async (path, data) => {
    const reply = await fetch(info.baseUrl + '/api/' + path, {method: data ? 'POST' : 'GET',
      headers: {'X-HG-Token': token, 'Content-Type': 'application/json'}, body: data && JSON.stringify(data)})
    assert.ok(reply.ok, path + ' failed with HTTP ' + reply.status)
    return reply.json()
  }

  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome', args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions']
  })
  const ctx = await browser.newContext({viewport: {width: 1200, height: 900}})
  const unexpected = []
  await ctx.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin === info.baseUrl || ['data:', 'blob:'].includes(url.protocol)) return route.continue()
    unexpected.push(url.protocol + ' external request')
    return route.abort()
  })
  page = await ctx.newPage()
  page.setDefaultTimeout(90000)
  page.on('pageerror', err => unexpected.push(err.message))
  const circles = page.locator('#hgCircles')
  const click = name => circles.getByRole('button', {name, exact: true}).first().click()
  const command = async text => {
    await page.locator('body[data-ready="true"]').waitFor({timeout: 60000})
    const input = page.locator('#command')
    await input.fill(text)
    await input.press('Enter')
  }
  const open = async () => {
    await page.locator('body[data-ready="true"]').waitFor({timeout: 60000})
    await page.getByRole('button', {name: 'Circles', exact: true}).first().click()
    await circles.getByText('On this device', {exact: true}).waitFor()
  }
  async function confirm(expectedSku = '', keep = false) {
    const [response] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/comp/intent/confirm'),
      page.locator('#genieConfirm').click()
    ])
    if (!response.ok()) assert.fail('Confirm failed with HTTP ' + response.status() + ' ' + await response.text())
    const {task_id} = await response.json()
    const box = page.locator('#genieResult')
    await box.getByRole('button', {name: 'Dismiss', exact: true}).waitFor({timeout: 180000})
    assert.match(await box.innerText(), expectedSku ? /Save [^\n]+\.xlsx/ : /Save [^\n]+\.png/)
    const {task} = await api('comp/intent/jobs/' + task_id)
    const output = await fetch(info.baseUrl + '/api/comp/intent/jobs/' + task_id + '/output',
      {headers: {'X-HG-Token': token}})
    assert.equal(output.status, 200)
    const bytes = Buffer.from(await output.arrayBuffer())
    assert.equal(createHash('sha256').update(bytes).digest('hex'), task.outputs[0].sha256)
    if (expectedSku) {
      const verified = spawnSync(python, ['-B', '-c', [
        'import io,sys,zipfile,xml.etree.ElementTree as ET',
        'with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as book:',
        '  root=ET.fromstring(book.read("xl/worksheets/sheet1.xml"))',
        '  assert not root.findall(".//{*}f")',
        '  print("".join(root.find(".//{*}c[@r=\'A2\']").itertext()))'
      ].join('\n')], {cwd: dir, input: bytes, encoding: 'utf8', windowsHide: true, timeout: 30000})
      assert.equal(verified.status, 0, verified.stderr)
      assert.equal(verified.stdout.trim(), expectedSku)
      t.diagnostic('Fresh approved XLSX verified by cell value, ' + bytes.length + ' bytes.')
    } else {
      assert.equal(bytes.toString('hex', 0, 8), '89504e470d0a1a0a')
      const width = bytes.readUInt32BE(16), height = bytes.readUInt32BE(20)
      assert.ok(width > 100 && height > 100)
      t.diagnostic('Fresh approved PNG verified at ' + width + ' × ' + height + ', ' + bytes.length + ' bytes.')
    }
    if (keep) {
      if (!expectedSku) await box.getByRole('button', {name: 'Versions', exact: true}).click()
      const [kept] = await Promise.all([
        page.waitForResponse(r => new URL(r.url()).pathname === '/api/circles' && r.request().method() === 'POST'),
        box.getByRole('button', {name: 'Keep as tool', exact: true}).click()
      ])
      const reply = await kept.json()
      assert.equal(kept.status(), 200)
      assert.deepEqual(kept.request().postDataJSON(), {action: 'keep', task_id: task.id, profile: task.profile_id,
        profile_generation: reply.profile_generation})
      await circles.getByText('Saved privately. Only this profile can use this draft.', {exact: true}).waitFor()
      assert.equal(await circles.getByRole('button', {name: 'My tools', exact: true}).getAttribute('aria-pressed'), 'true')
      assert.equal(await page.locator(':focus').getAttribute('data-circle-draft'), reply.draft_id)
      const data = await api('circles')
      assert.deepEqual(data.drafts.map(row => row.item_id), [reply.draft_id])
      assert.deepEqual([data.circles, data.items], [[], []])
      assert.deepEqual(data.progress, {tool: 0, cosmetic: 0})
    } else {
      if (task.circle_use_id) assert.equal(await box.getByRole('button', {name: 'Keep as tool'}).count(), 0)
      await box.getByRole('button', {name: 'Dismiss', exact: true}).click()
    }
    return task
  }

  try {
    await page.goto(info.launchUrl, {waitUntil: 'domcontentloaded'})
    const owner = (await api('circles')).profile
    await scenario({api, owner, command, circles, open, click, confirm, page, home: info.baseUrl})
    assert.deepEqual(unexpected, [])
  } catch (err) {
    t.diagnostic('Trollie ' + (await page.locator('#genieResult').textContent({timeout: 1000}).catch(() => 'absent')))
    t.diagnostic('Circles ' + (await circles.locator('[role="status"]').innerText({timeout: 1000}).catch(() => 'absent')))
    t.diagnostic('Page errors ' + JSON.stringify(unexpected))
    throw err
  }
}

test('a private badge persists, a one-time invite works across local profiles and a member can leave',
  {timeout: 420000}, t => journey(t, async ({api, circles, open, click, page, home}) => {
    await open()
    await circles.getByLabel('New circle name').fill('Animate')
    await click('Create circle')
    await circles.getByText('Design a circle badge', {exact: true}).click()
    await click('Share badge')
    await circles.getByText('Badge shared.').waitFor()
    await click('My creations')
    await click('Add to Set Style')
    await circles.getByText('Set Style draft', {exact: true}).waitFor()
    assert.ok((await api('circles')).items[0].in_set)
    await click('Remove from Set Style')
    await circles.getByText('Set Style draft', {exact: true}).waitFor({state: 'detached'})
    assert.equal((await api('circles')).items[0].in_set, false)
    await click('Circles')
    await circles.getByText('Manage members', {exact: true}).click()
    await click('Invite a member')
    const code = await circles.getByLabel('Single-use invite').inputValue()
    const person = (await api('profiles', {name: 'Test member'})).profile.id
    await api('profiles/switch', {profile_id: person})
    await page.goto(home, {waitUntil: 'domcontentloaded'})
    await open()
    assert.doesNotMatch(await circles.innerText(), /Animate|Wear badge/)
    await circles.getByLabel('One-time code').fill(code)
    await click('Join circle')
    await click('Wear badge')
    await circles.getByText('Badge equipped for this profile.').waitFor()
    await page.goto(home, {waitUntil: 'domcontentloaded'})
    await open()
    assert.ok(await circles.getByRole('button', {name: 'Remove badge'}).count())
    page.once('dialog', dialog => dialog.accept())
    await click('Leave circle')
    await circles.getByText('You left the circle.').waitFor()
    assert.equal((await api('circles')).equipped, null)
    assert.doesNotMatch(await circles.innerText(), /Animate|Remove badge/)
  }))

test('a local circle shares approved settings, then a second profile runs a fresh illustration job',
  {timeout: 480000}, t => journey(t, async ({api, owner, command, circles, open, click, confirm, page, home}) => {
    await command('Draw a 2D red rose with 14 petals')
    const first = await confirm()
    assert.equal(first.profile_id, owner)
    assert.deepEqual(first.recipe, {version: 1, action: 'illustration', params: {petal_count: 14, petal_color: '#C81D25'}})
    await open()
    await circles.getByLabel('New circle name').fill('Glasshouse')
    await click('Create circle')
    await circles.getByText('Share a tool', {exact: true}).click()
    await click('Share settings')
    await circles.getByText('Members can now review and run this tool.').waitFor()
    await circles.getByText('Design a circle badge', {exact: true}).click()
    await click('Share badge')
    await circles.getByText('Badge shared.').waitFor()
    await circles.getByText('Manage members', {exact: true}).click()
    await click('Invite a member')
    const code = await circles.getByLabel('Single-use invite').inputValue()
    const person = (await api('profiles', {name: 'Member'})).profile.id
    await api('profiles/switch', {profile_id: person})
    await page.goto(home, {waitUntil: 'domcontentloaded'})
    await open()
    assert.doesNotMatch(await circles.innerText(), /Glasshouse|14 petals/)
    await circles.getByLabel('One-time code').fill(code)
    await click('Join circle')
    await circles.getByText('You joined this circle.').waitFor()
    await click('Wear badge')
    await circles.getByText('Badge equipped for this profile.').waitFor()
    await click('Review and run')
    await page.locator('#genieConfirm').waitFor()
    const pending = await api('circles')
    assert.equal(pending.shareable.length, 0)
    assert.ok(pending.equipped)
    assert.match(await page.locator('#genieResult').innerText(), /Review before running/)
    // Give the approval screen one real minimum session. Fast clicks alone do not earn credit.
    await delay(pending.minimum_ms)
    const second = await confirm()
    assert.equal(second.profile_id, person)
    assert.notEqual(second.id, first.id)
    assert.deepEqual(second.recipe, first.recipe)
    assert.ok(second.circle_use_id)
    await circles.getByText('Completed. Your output stays in your profile.').waitFor()
    await click('Free tracks')
    await circles.getByText('Community Utility Track', {exact: true}).waitFor()
    await circles.getByText('Your season · 1 tool tried · 1 badge worn', {exact: true}).waitFor()
    await api('profiles/switch', {profile_id: owner})
    await page.goto(home, {waitUntil: 'domcontentloaded'})
    await open()
    await click('My creations')
    const result = await api('circles')
    assert.deepEqual(result.progress, {tool: 0, cosmetic: 0})
    assert.equal(result.items.length, 2)
    assert.deepEqual(result.items.map(i => [i.metrics.circle_adoptions, i.tier]), [[1, 'circle'], [1, 'circle']])
    assert.equal(result.items[0].creator_id, result.actor)
    await click('Pause everywhere')
    await circles.getByText('Paused by the creator.').waitFor()
  }))

test('a shared CSV tool accepts only the current member’s own file and requires a new approval',
  {timeout: 480000}, t => journey(t, async ({api, owner, command, circles, open, click, confirm, page, home}) => {
    const csv = (name, sku) => ({name, mimeType: 'text/csv', buffer: Buffer.from('SKU,Qty\n' + sku + ',5\n')})
    const firstFile = csv('owner.csv', '00011')
    await page.locator('body[data-ready="true"]').waitFor({timeout: 60000})
    await page.getByLabel('Choose local input files', {exact: true}).setInputFiles(firstFile)
    await command('TEE, convert this CSV to Excel.')
    const original = await confirm('00011')
    assert.equal(original.profile_id, owner)
    assert.equal(original.circle_recipe.params.key, 'HIVE-070')
    await open()
    await circles.getByLabel('New circle name').fill('Supplies')
    await click('Create circle')
    await circles.getByText('Share a tool', {exact: true}).click()
    await click('Share settings')
    await circles.getByText('Members can now review and run this tool.').waitFor()
    await circles.getByText('Manage members', {exact: true}).click()
    await click('Invite a member')
    const code = await circles.getByLabel('Single-use invite').inputValue()
    const person = (await api('profiles', {name: 'Second member'})).profile.id
    await api('profiles/switch', {profile_id: person})
    await page.goto(home, {waitUntil: 'domcontentloaded'})
    await open()
    await circles.getByLabel('One-time code').fill(code)
    await click('Join circle')
    await circles.getByText('You joined this circle.').waitFor()
    assert.doesNotMatch(await circles.innerText(), /owner\.csv|00011/)
    await circles.getByText('Choose your files', {exact: true}).click()
    const pick = circles.getByLabel('Your files for this tool')
    const review = circles.getByRole('button', {name: 'Review with my files'})
    assert.equal(await pick.getAttribute('accept'), '.csv')
    assert.ok(await review.isDisabled())
    await pick.setInputFiles(csv('wrong.txt', '00123'))
    await circles.getByText(/Use distinct, nonempty files/).waitFor()
    assert.ok(await review.isDisabled())
    const memberFile = csv('member.csv', '00721')
    await pick.setInputFiles(memberFile)
    assert.ok(await review.isEnabled())
    await click('Remove file')
    assert.ok(await review.isDisabled())
    await pick.setInputFiles(memberFile)
    const [grant, plan] = await Promise.all([
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/circles' && r.request().method() === 'POST'),
      page.waitForResponse(r => new URL(r.url()).pathname === '/api/comp/intent/compose'),
      review.click()
    ])
    const payload = plan.request().postDataJSON()
    assert.deepEqual(payload.input_files, [{name: 'member.csv', b64: memberFile.buffer.toString('base64')}])
    assert.deepEqual(payload.recipe, original.circle_recipe)
    assert.equal(payload.circle_use_id, (await grant.json()).use_id)
    assert.doesNotMatch(grant.request().postData(), /member\.csv|owner\.csv|input_files|b64/)
    assert.doesNotMatch(await plan.text(), /owner\.csv|member\.csv|00011|00721/)
    await page.locator('#genieConfirm').waitFor()
    assert.match(await page.locator('#genieResult').innerText(), /member\.csv/)
    const replay = await confirm('00721')
    assert.equal(replay.profile_id, person)
    assert.equal(replay.circle_use_id, payload.circle_use_id)
    assert.notEqual(replay.id, original.id)
    await circles.getByText('Completed. Your output stays in your profile.').waitFor()
    assert.equal((await api('circles')).shareable.length, 0)
    await circles.getByText('Share a tool', {exact: true}).click()
    assert.equal(await circles.getByRole('button', {name: 'Share settings'}).count(), 0)
  }))

test('Keep as tool from Versions focuses one private draft, records a solo trial and preserves the original',
  {timeout: 600000}, t => journey(t, async ({api, circles, open, click, command, confirm, page, home}) => {
    await command('Draw a 2D red rose with 14 petals')
    const original = await confirm('', true)
    assert.equal(original.recipe.action, 'illustration')
    assert.match(await circles.innerText(), /14 petals/)
    await circles.getByText('Design a private badge', {exact: true}).click()
    await circles.getByLabel('Badge shape').selectOption('diamond')
    await circles.getByLabel('Badge color').fill('#b22255')
    await click('Keep badge')
    await circles.getByText('Badge saved privately. Wear it during a run to mark it worn.').waitFor()
    const initial = await api('circles')
    assert.equal(initial.private_badges.length, 1)
    assert.deepEqual([initial.circles, initial.items], [[], []])
    assert.equal(initial.private_badges[0].accent, '#B22255')
    assert.equal(initial.equipped, null)
    await click('Wear badge')
    await circles.getByText('Private badge equipped.').waitFor()
    assert.deepEqual((await api('circles')).progress, {tool: 0, cosmetic: 0})
    await click('Review and run')
    await page.locator('#genieConfirm').waitFor()
    const fresh = await confirm()
    assert.notEqual(fresh.id, original.id)
    assert.ok(fresh.circle_use_id)
    assert.deepEqual(fresh.recipe, original.recipe)
    await circles.getByText('Completed. Your output stays in your profile.').waitFor()
    await click('Free tracks')
    await circles.getByText('Your season · 1 tool tried · 1 badge worn', {exact: true}).waitFor()
    assert.deepEqual((await api('circles')).tracks, {tool: [], cosmetic: []})
    await page.goto(home, {waitUntil: 'domcontentloaded'})
    await open()
    assert.equal(await circles.locator('[data-circle-draft]').count(), 0)
    await click('My tools')
    await circles.getByText('Private draft · Tried this season', {exact: true}).waitFor()
    await circles.getByText('Worn this season', {exact: true}).waitFor()
    await click('Remove badge')
    await circles.getByRole('button', {name: 'Wear badge', exact: true}).waitFor()
    assert.equal((await api('circles')).equipped, null)
    page.once('dialog', dialog => dialog.accept())
    await click('Delete private badge')
    await circles.getByText('Private badge removed.').waitFor()
    assert.deepEqual((await api('circles')).private_badges, [])
    page.once('dialog', dialog => dialog.accept())
    await click('Remove draft')
    await circles.getByText('Private draft removed.').waitFor()
    assert.deepEqual((await api('circles')).drafts, [])
    assert.equal((await api('comp/intent/jobs/' + original.id)).task.state, 'done')
  }))

test('Keep as tool from a CSV result needs new inputs, another approval and never publishes a group',
  {timeout: 600000}, t => journey(t, async ({api, circles, click, command, confirm, page}) => {
    const source = sku => ({name: 'source.csv', mimeType: 'text/csv', buffer: Buffer.from('SKU,Qty\n' + sku + ',2\n')})
    await page.locator('body[data-ready="true"]').waitFor({timeout: 90000})
    await page.getByLabel('Choose local input files', {exact: true}).setInputFiles(source('00014'))
    await command('Convert this CSV to Excel')
    const original = await confirm('00014', true)
    assert.equal(original.circle_recipe.params.key, 'HIVE-070')
    assert.doesNotMatch(await circles.innerText(), /00014|source\.csv/)
    await circles.getByText('Choose your files', {exact: true}).click()
    assert.ok(await circles.getByRole('button', {name: 'Review with my files'}).isDisabled())
    await circles.getByLabel('Your files for this tool').setInputFiles(source('00345'))
    await click('Review with my files')
    await page.locator('#genieConfirm').waitFor()
    assert.deepEqual((await api('circles')).progress, {tool: 0, cosmetic: 0})
    const replay = await confirm('00345')
    assert.ok(replay.circle_use_id)
    assert.notEqual(replay.id, original.id)
    await circles.getByText('Completed. Your output stays in your profile.').waitFor()
    const view = await api('circles')
    assert.deepEqual(view.progress, {tool: 1, cosmetic: 0})
    assert.deepEqual([view.circles, view.items], [[], []])
    assert.deepEqual(view.shareable.map(row => row.task_id), [original.id])
    assert.doesNotMatch(JSON.stringify(view), /source\.csv|"b64"|"input_files"/)
  }))
