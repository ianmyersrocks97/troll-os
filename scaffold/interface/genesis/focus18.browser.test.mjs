import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
import test from 'node:test'
import {liveGenesis} from './live-genesis-helper.mjs'

const base = '/api/f18/professions'
const studio = '#hgProStudio'
const output = '#hgProResult'

test('all 16 professions use actual local requests, scoped results and deliberate file actions', {timeout:240000}, async t => {
  const {page, origin, faults, requests, navigate} = await liveGenesis(t)
  const pick = async key => {
    await page.locator(studio).selectOption(key)
    assert.equal(await page.locator(studio).inputValue(), key)
    assert.equal(await page.locator(output).textContent(), '')
  }
  const run = async (mode = 'do', expected = 200) => {
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url() === origin + base + '/run' && r.request().method() === 'POST'),
      page.locator('#hgProfessions [data-mode="' + mode + '"]').click(),
    ])
    assert.equal(response.status(), expected)
    const data = await response.json()
    if (expected === 200) {
      assert.equal(response.request().postDataJSON().studio, data.studio)
      assert.equal(data.mode, mode)
      await page.locator(output).getByText(data.summary, {exact:true}).waitFor()
      assert.equal(await page.locator(output + ' ol li').count(), data.steps.length)
      assert.equal(await page.locator(output + ' details').count(), (data.studio === 'tutor' ? 1 : 0) + Number(mode === 'teach'))
      assert.equal(await page.locator(output + ' button').count() === 0, data.privacy === 'P0')
    } else {
      await page.locator('#hgProfessions [role="status"]').getByText(/listed choices/).waitFor()
      assert.equal(await page.locator(output).textContent(), '')
    }
    return data
  }
  await navigate('professions')
  await page.locator(studio).waitFor()
  const catalog = await page.locator(studio + ' option').evaluateAll(options => options.map(o => o.value))
  assert.equal(new Set(catalog).size, 16)
  for (const [n,key] of catalog.entries()) {
    await pick(key)
    const report = await run(['do','show','teach'][n % 3])
    assert.equal(report.studio, key)
    if (key === 'brand') {
      await page.locator('#hgPro-name').fill('Salt & <Sea>')
      assert.equal(await page.locator(output).textContent(), '')
      const logo = await run('show')
      await page.locator(output + ' img').evaluate(img => img.decode())
      const [file] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', {name:'Save wordmark'}).click()])
      assert.equal(readFileSync(await file.path(),'utf8'), logo.artifact.svg)
      assert.match(logo.artifact.svg, /Salt &amp; &lt;Sea&gt;/)
      await file.delete()
    }
    if (key === 'video') {
      const original = Buffer.from('local bytes for a fingerprint, never uploaded')
      const [picker] = await Promise.all([page.waitForEvent('filechooser'), page.getByRole('button', {name:/Choose file/}).click()])
      await picker.setFiles({name:'original.mp4', mimeType:'video/mp4', buffer:original})
      const hash = createHash('sha256').update(original).digest('hex')
      await page.waitForFunction(h => document.getElementById('hgPro-source').value === h, hash)
      const video = await run()
      assert.equal(video.artifact.source_sha256, hash)
    }
    if (key === 'data') {
      const ink = await page.locator(output + ' canvas').evaluate(c => c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v => v > 0))
      assert.ok(ink)
    }
    if (key === 'legal') {
      await page.locator('#hgPro-revised').fill('2024-01-01')
      assert.ok((await run('teach')).artifact.change_days < 0)
    }
    if (key === 'health') {
      await page.locator('#hgPro-first').fill('2035-07-12')
      assert.equal((await run('do',400)).detail,'out_of_lane')
    }
  }
  await pick('project')
  await page.locator('#hgPro-tasks').fill('A,2\nB,4,A\nC,3,A')
  const project = await run('teach')
  assert.equal(project.artifact.days,6)
  await page.locator(output + ' summary').click()
  await page.getByText(project.lesson.answer, {exact:true}).waitFor()
  for (const width of [390,320,240]) {
    await page.setViewportSize({width, height:820})
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'overflow ' + width)
    assert.ok(await page.locator('#hgProfessions [data-mode]').evaluateAll(nodes => nodes.every(n => n.getBoundingClientRect().height >= 44)))
    if (width === 390 && process.env.HG_CAPTURE_DIR) {
      await page.locator('#hgProfessions').screenshot({path:join(process.env.HG_CAPTURE_DIR, 'professions-phone.png')})
    }
  }
  await page.setViewportSize({width:1120,height:880})
  if (process.env.HG_CAPTURE_DIR) {
    await page.locator('#hgProfessions').screenshot({path:join(process.env.HG_CAPTURE_DIR, 'professions-desktop.png')})
  }
  const cancel = async action => {
    await pick('research')
    const text = 'A private source only for the scoped preview.'
    await page.locator('#hgPro-source').fill(text)
    await page.locator('#hgPro-quote').fill(text)
    const ready = Promise.withResolvers()
    const release = Promise.withResolvers()
    const done = Promise.withResolvers()
    await page.route('**/api/f18/professions/run', async route => {
      const response = await route.fetch()
      ready.resolve()
      await release.promise
      await route.fulfill({response})
      done.resolve()
    }, {times:1})
    const completed = page.waitForResponse(origin + base + '/run')
    await page.locator('#hgProfessions [data-mode=do]').click()
    await ready.promise
    try {
      if (action === 'other') await pick('marketing')
      if (action === 'home') {
        await page.keyboard.press('Escape')
        await navigate('professions')
        await page.locator(studio).waitFor()
      }
      if (action === 'edit') await page.locator('#hgPro-source').fill('Another source')
      if (action === 'stop') {
        await page.locator('#command').fill('stop')
        await page.locator('#command').press('Enter')
        await page.getByText('Studio cleared.').waitFor()
      }
    } finally { release.resolve() }
    await done.promise
    await (await completed).finished()
    await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))
    assert.ok(!(await page.locator('#hgProfessions').textContent()).includes(text))
    assert.equal(await page.locator(output + ' h3').count(), 0)
    assert.equal(await page.locator('#hgProfessions :is(textarea,input)').evaluateAll((nodes,needle) => nodes.some(n => n.value === needle),text), action === 'edit')
  }
  for (const action of ['other','edit','home']) await cancel(action)
  await page.getByText('Optional roles').click()
  await page.getByRole('button', {name:'Add roles to Pantheon'}).click()
  await page.getByText('16 roles available').waitFor()
  await cancel('stop')
  assert.ok(requests.some(([m,p]) => m === 'GET' && p === base))
  assert.deepEqual(requests.filter(([m,p]) => m !== 'GET' && ![base + '/run','/api/roles/pack','/api/voice/barge-in'].includes(p)), [])
  assert.deepEqual(faults, [])
})
