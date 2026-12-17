// node --test pantheon.test.mjs. Unit tests are pure; the browser block serves the real modules
// from a fake origin to an offline page and skips itself if Chrome is not available.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync, mkdirSync} from 'node:fs'
import {glyphMaps, tileText, sceneryText, readNames, candidates, clashes, changes} from './pantheon.mjs'
import {themes, makeLook, characteristics, roles} from './world.mjs'

const here = import.meta.dirname
const THEMES = Object.keys(themes)
const PLACES = Object.keys(characteristics.places)
const shots = process.env.PAN_SHOTS || ''

test('five themes carry distinct glyph art for every place', () => {
  assert.deepEqual(Object.keys(glyphMaps), THEMES)
  const tiles = new Set(), scenes = new Set()
  for (const t of THEMES) {
    const m = glyphMaps[t]
    assert.deepEqual(Object.keys(m.tiles), PLACES)
    assert.deepEqual(m.layout.flat().sort(), [...PLACES].sort(), 'every place is on the map once')
    for (const place of PLACES) {
      const text = tileText(t, place)
      assert.equal(text.split('\n').length, 3)
      assert.ok(text.split('\n').every(l => l.length === 9), 'tile is 9 columns')
      tiles.add(text)
    }
    for (const band of ['top', 0, 1, 2]) {
      const text = sceneryText(t, band)
      assert.ok(text.split('\n').every(l => l.length <= 30), 'scenery fits 30 columns')
      scenes.add(text)
    }
    assert.match(m.aura.join(''), /\S/)
    assert.notEqual(m.aura[0], m.aura[1])
    const art = JSON.stringify([m.top, m.bands, m.tiles, m.aura])
    assert.ok(/^[\x20-\x7e]*$/.test(art.replaceAll('\\\\', '/')), 'ASCII only so every monospace font aligns')
  }
  assert.equal(tiles.size, 25, 'no two tiles are alike')
  assert.equal(scenes.size, 20, 'no two scenery bands are alike')
})

test('readNames accepts a round trip and rejects anything else', () => {
  const look = makeLook('roman')
  const good = JSON.stringify({names: look.names, places: look.places})
  assert.deepEqual(readNames(good, look), {names: look.names, places: look.places})
  const bad = [
    '', 'nope', '[]', 'null', '{}', '"x"',
    JSON.stringify({names: look.names}),
    JSON.stringify({names: look.names, places: look.places, extra: 1}),
    JSON.stringify({names: {...look.names, head: '<b>x</b>'}, places: look.places}),
    JSON.stringify({names: {...look.names, head: ''}, places: look.places}),
    JSON.stringify({names: {...look.names, head: 'x'.repeat(33)}, places: look.places}),
    JSON.stringify({names: {...look.names, head: 'a\u0007b'}, places: look.places}),
    JSON.stringify({names: {...look.names, head: 7}, places: look.places}),
    JSON.stringify({names: {...look.names, extra: 'x'}, places: look.places}),
    JSON.stringify({names: [], places: look.places}),
    '{"names":' + good + ',"places":{}}',
    '{"__proto__":{"names":1},"names":{},"places":{}}',
    good.replace('"head"', '"__proto__"'),
    ' '.repeat(5000) + good,
  ]
  for (const text of bad) assert.throws(() => readNames(text, look), Error, text.slice(0, 40))
  assert.throws(() => readNames(null, look))
  assert.equal(Object.getPrototypeOf(readNames(good, look).names), Object.prototype)
})

test('candidates start with the current name and add story and theme alternatives once', () => {
  const look = makeLook()
  const list = candidates(look, 'names', 'head', ['Athena', 'Zeus', 'Ra'])
  assert.equal(list[0], 'Zeus')
  assert.equal(new Set(list).size, list.length)
  assert.deepEqual(list.slice(0, 3), ['Zeus', 'Athena', 'Ra'])
  for (const name of ['Jupiter', 'Jade Emperor', 'Indra']) assert.ok(list.includes(name))
  assert.ok(candidates(look, 'places', 'forge').includes('The Celestial Smithy'))
  assert.throws(() => candidates(look, 'names', 'nobody'))
  assert.throws(() => candidates(look, 'secrets', 'head'))
})

test('preview lists only real differences and repeats are flagged', () => {
  const look = makeLook()
  const same = {names: {...look.names}, places: {...look.places}}
  assert.deepEqual(changes(look, same), [])
  assert.deepEqual(clashes(same), [])
  const draft = {names: {...look.names, head: 'Ra', overseer: 'Ra'}, places: {...look.places, clock: 'Mount Olympus'}}
  assert.deepEqual(changes(look, draft).map(c => [c.label, c.from, c.to]),
    [['Head', 'Zeus', 'Ra'], ['Overseer', 'Kronos', 'Ra'], ['Clock place', 'The Hourglass Shore', 'Mount Olympus']])
  assert.deepEqual(clashes(draft), ['Ra', 'Mount Olympus'])
})

// ---------- browser ----------
let browser, pw
before(async () => {
  try {
    const {cityRequire} = await import('../grid05a/build.mjs')
    pw = cityRequire('playwright')
    browser = await pw.chromium.launch({channel: 'chrome', args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions']})
  } catch (e) { console.log('Browser block skipped:', e.message.slice(0, 120)) }
})
after(async () => { await browser?.close() })

const ORIGIN = 'http://pan.test'
const files = {
  '/pantheon.mjs': 'text/javascript', '/controls.mjs': 'text/javascript', '/world.mjs': 'text/javascript',
  '/surface.css': 'text/css', '/pantheon.css': 'text/css',
}
const page = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="/surface.css"><link rel="stylesheet" href="/pantheon.css"></head>
<body class="open"><main><div id="figure"></div><section id="surface"><div class="panelTitle"><h2 id="title">World map</h2></div>
<div id="content"></div><div id="notice" role="status"></div></section></main>
<script type="module" src="/app.mjs"></script></body></html>`
const app = `import {createMap} from './pantheon.mjs'
import {makeLook,readLook} from './world.mjs'
const state={look:makeLook(),motion:'auto',contrast:false,size:1}
const log=[],back=[]
const change=(next,record=true)=>{const look=readLook(JSON.stringify(next));if(record)back.push(state.look);state.look=look}
const api={state,refresh(){},navigate:k=>log.push(k),signal(){},home(){},engine:{}}
const map=createMap(api,change,()=>{})
document.getElementById('content').replaceChildren(...map())
window.h={state,log,back,remap:()=>document.getElementById('content').replaceChildren(...map())}
document.body.dataset.ready='true'`

function desk(name, run, {width = 1180, height = 800, reducedMotion = 'no-preference'} = {}) {
  test(name, async t => {
    if (!browser) return t.skip('Chrome is not available')
    const p = await browser.newPage({viewport: {width, height}, reducedMotion, offline: true, serviceWorkers: 'block'})
    const errors = []
    t.after(async () => { await p.context().close(); assert.deepEqual(errors, [], 'No page errors or outbound requests') })
    p.setDefaultTimeout(5000)
    p.on('pageerror', e => errors.push(e.message))
    p.on('console', m => { if (m.type() === 'error') errors.push(m.text().slice(0, 160)) })
    await p.context().route('**/*', r => {
      const path = new URL(r.request().url()).pathname
      if (!r.request().url().startsWith(ORIGIN)) { errors.push('Unexpected request'); return r.abort() }
      if (path === '/') return r.fulfill({contentType: 'text/html', body: page})
      if (path === '/app.mjs') return r.fulfill({contentType: 'text/javascript', body: app})
      if (files[path]) return r.fulfill({contentType: files[path], body: readFileSync(here + path, 'utf8').replace(/@font-face\{[^}]*\}/, '')})
      errors.push('Unexpected path ' + path); return r.abort()
    })
    await p.goto(ORIGIN + '/')
    await p.waitForSelector('body[data-ready=true]')
    await run(p)
  })
}
const field = (p, name) => p.getByLabel(name, {exact: true})
const click = (p, name) => p.getByRole('button', {name, exact: true}).click()
const look = p => p.evaluate(() => JSON.parse(JSON.stringify(window.h.state.look)))
const names = async p => (await look(p)).names
const mapper = async p => { if (!await p.locator('.pan details').evaluate(n => n.open)) await p.locator('summary', {hasText: 'Map a new story'}).click() }
const notice = p => p.textContent('#notice')
async function fits(p, label) {
  const bad = await p.evaluate(() => {
    const out = []
    const w = innerWidth
    if (Math.max(document.body.scrollWidth, document.documentElement.scrollWidth) > w) out.push('page scrolls sideways')
    for (const n of document.querySelectorAll('.pan *')) {
      const r = n.getBoundingClientRect()
      if (r.width && (r.left < -0.5 || r.right > w + 0.5)) out.push((n.className || n.tagName) + ' ' + Math.round(r.left) + '..' + Math.round(r.right))
      if (n.matches('button:not([hidden]),input:not([hidden]):not([type=file]),select,textarea') && r.width && r.height < 43.5) out.push('small target ' + (n.getAttribute('aria-label') || n.textContent.slice(0, 20)))
      if (n.matches('.panName,.panTraits li,p,h3,label') && n.scrollWidth > n.clientWidth + 1) out.push('clipped ' + n.textContent.slice(0, 24))
    }
    return out
  })
  assert.deepEqual(bad, [], label)
}

desk('landmarks are real buttons, the selected one is animated and cards use the real characteristics', async p => {
  const l = await look(p)
  const sites = p.locator('.panSite')
  assert.equal(await sites.count(), 5)
  assert.deepEqual(await sites.evaluateAll(n => n.map(x => x.querySelector('.panName').textContent).sort()), Object.values(l.places).sort())
  assert.equal(await p.locator('.panSite[aria-current=true]').count(), 1)
  assert.equal(await p.locator('.panSite[aria-current=true] .panName').textContent(), 'Mount Olympus')
  assert.equal(await p.locator('.pan :is(img,svg,canvas,video,iframe)').count(), 0)
  assert.equal(await p.locator('.panArt,.panTile,.panAura').evaluateAll(n => n.every(x => x.getAttribute('aria-hidden') === 'true' || x.closest('[aria-hidden=true]'))), true)
  const anim = await p.locator('.panSite[aria-current=true] .panAura .b').evaluate(n => getComputedStyle(n).animationName)
  assert.equal(anim, 'panFlipB', 'selected landmark animates when motion is allowed')
  assert.equal(await p.locator('.panSite:not([aria-current]) .panAura').first().evaluate(n => getComputedStyle(n).visibility), 'hidden')
  for (const place of PLACES) {
    await p.locator(`.panSite[data-place=${place}]`).click()
    assert.equal(await p.locator('.panSite[aria-current=true]').getAttribute('data-place'), place)
    const text = await p.textContent('.pan')
    assert.ok(text.includes(characteristics.places[place].join(' · ')))
    const role = {settings: 'head', clock: 'overseer', phone: 'cleanup', messages: 'messenger', forge: 'craft'}[place]
    assert.equal(await field(p, 'Position').inputValue(), role)
    assert.ok(text.includes(roles[role]))
    for (const trait of characteristics.roles[role]) assert.ok(await p.locator('.panTraits li', {hasText: trait}).count() >= 1)
    assert.ok(text.includes('No model assigned or active.'))
    assert.ok(!/active model|online|is working/i.test(text.replace('No model assigned or active.', '')))
    assert.equal(await p.evaluate(() => document.activeElement.dataset.place), place, 'focus stays on the landmark')
  }
  await click(p, 'Enter Forge')
  assert.deepEqual(await p.evaluate(() => window.h.log), ['forge'])
  await click(p, 'Packs')
  assert.deepEqual(await p.evaluate(() => window.h.log), ['forge', 'packs'])
})

desk('sub-areas speak the theme and say they are labels', async p => {
  await p.locator('.panSite[data-place=forge]').click()
  for (const [theme, expect] of [['greek', 'The Forge: Library'], ['egyptian', 'The Memphis Workshop: House of Scrolls'], ['hindu', 'Vishwakarma Hall: Yajna Fire']]) {
    await field(p, 'World').selectOption(theme)
    assert.equal(await p.locator('.pan button[aria-pressed]', {hasText: expect}).count(), 1)
  }
  await p.getByRole('button', {name: 'Vishwakarma Hall: Vidya Grove'}).click()
  assert.match(await p.textContent('.pan'), /Research: Read and look things up\. A label for now/)
  assert.equal(await p.getByRole('button', {name: 'Vishwakarma Hall: Vidya Grove'}).getAttribute('aria-pressed'), 'true')
})

desk('each world draws its own map', async p => {
  const seen = new Set()
  for (const theme of THEMES) {
    await field(p, 'World').selectOption(theme)
    assert.equal(await p.locator('.pan').getAttribute('data-theme'), theme)
    assert.match(await p.locator('.panMap').getAttribute('aria-label'), new RegExp(theme, 'i'))
    seen.add(await p.locator('.panMap').evaluate(n => n.innerText))
    assert.equal(await p.locator('.panSite .panName').first().textContent(), themes[theme].places.settings)
    if (shots) { mkdirSync(shots, {recursive: true}); await p.locator('.panMap').screenshot({path: shots + '/map-' + theme + '.png'}) }
  }
  assert.equal(seen.size, 5)
})

desk('names edit in place, reject bad text and roll back', async p => {
  await field(p, 'Place name').fill('Sky Tower'); await field(p, 'Place name').press('Tab')
  await field(p, 'Display name').fill('Ada'); await field(p, 'Display name').press('Tab')
  let l = await look(p)
  assert.equal(l.places.settings, 'Sky Tower'); assert.equal(l.names.head, 'Ada')
  assert.equal(await p.locator('.panSite[data-place=settings] .panName').textContent(), 'Sky Tower')
  await field(p, 'Display name').fill('<b>bad</b>'); await field(p, 'Display name').press('Tab')
  assert.equal(await field(p, 'Display name').inputValue(), 'Ada')
  assert.match(await notice(p), /Bad names\.head/)
  assert.equal((await look(p)).names.head, 'Ada')
  const undo = p.getByRole('button', {name: /^Roll back last change/})
  assert.match(await undo.textContent(), /\(2\)/)
  await undo.click()
  assert.equal((await look(p)).names.head, 'Zeus'); assert.equal((await look(p)).places.settings, 'Sky Tower')
  await p.getByRole('button', {name: /^Roll back last change/}).click()
  l = await look(p)
  assert.equal(l.places.settings, 'Mount Olympus')
  assert.equal(await p.getByRole('button', {name: /^Roll back last change/}).isDisabled(), true)
})

desk('rolling back keeps the look chosen elsewhere', async p => {
  await field(p, 'World').selectOption('roman')
  await p.evaluate(() => { window.h.state.look = {...window.h.state.look, mood: 'city', material: 'cloth'} })
  await click(p, 'Roll back last change (1)')
  const l = await look(p)
  assert.equal(l.theme, 'greek'); assert.equal(l.names.head, 'Zeus')
  assert.equal(l.mood, 'city'); assert.equal(l.material, 'cloth')
})

desk('candidate names show a preview and change nothing until Apply', async p => {
  await mapper(p)
  await field(p, 'World description').fill('Athena met Apollo in Rivendell. Athena and Apollo sailed on.')
  await click(p, 'Suggest names')
  assert.match(await notice(p) + await p.textContent('.pan'), /3 names found|names found/)
  assert.equal((await names(p)).head, 'Zeus')
  assert.equal(await p.getByRole('button', {name: 'Apply names'}).isDisabled(), true, 'nothing to apply yet')
  const options = await field(p, 'Head').locator('option').allTextContents()
  assert.deepEqual(options.slice(0, 3), ['Zeus', 'Athena', 'Apollo'])
  assert.ok(options.includes('Ra') && options.includes('Jupiter'))
  await field(p, 'Head').selectOption('Athena')
  await field(p, 'Overseer').selectOption('Apollo')
  assert.deepEqual(await p.locator('.panPreview li').allTextContents(), ['Head: Zeus → Athena', 'Overseer: Kronos → Apollo'])
  assert.equal((await names(p)).head, 'Zeus', 'preview does not apply')
  await field(p, 'Settings place').selectOption('The Solar Barque')
  assert.equal(await p.locator('.panPreview li').count(), 3)
  await click(p, 'Discard')
  assert.equal(await p.locator('.panPreview').count(), 0)
  await click(p, 'Suggest names')
  await field(p, 'Head').selectOption('Athena'); await field(p, 'Overseer').selectOption('Athena')
  assert.match(await p.textContent('.panWarn'), /Repeated names: Athena/)
  assert.equal(await p.getByRole('button', {name: 'Apply names'}).isDisabled(), true)
  await field(p, 'Overseer').selectOption('Apollo')
  await click(p, 'Apply names')
  const l = await look(p)
  assert.equal(l.names.head, 'Athena'); assert.equal(l.names.overseer, 'Apollo'); assert.equal(l.places.settings, 'Mount Olympus')
  assert.equal(await p.locator('.panPreview').count(), 0)
  await click(p, 'Roll back last change (1)')
  assert.equal((await names(p)).head, 'Zeus')
})

desk('import validates strictly and previews before it applies', async p => {
  await mapper(p)
  const send = async body => {
    const [chooser] = await Promise.all([p.waitForEvent('filechooser'), click(p, 'Import names')])
    await chooser.setFiles({name: 'names.json', mimeType: 'application/json', buffer: Buffer.from(body)})
  }
  const roman = makeLook('roman')
  for (const bad of ['{"names":1}', 'not json', JSON.stringify({names: {...roman.names, head: '<i>'}, places: roman.places}), JSON.stringify({names: roman.names, places: roman.places, x: 1})]) {
    await send(bad)
    await p.waitForFunction(() => document.getElementById('notice').textContent.length > 0)
    assert.equal(await p.locator('.panPreview').count(), 0)
    assert.equal((await names(p)).head, 'Zeus')
    await p.evaluate(() => { document.getElementById('notice').textContent = '' })
  }
  await send(JSON.stringify({names: roman.names, places: roman.places}))
  await p.waitForSelector('.panPreview')
  assert.equal(await p.locator('.panPreview li').count(), 10)
  assert.equal((await names(p)).head, 'Zeus')
  await click(p, 'Apply names')
  assert.equal((await names(p)).head, 'Jupiter')
  assert.equal((await look(p)).theme, 'greek', 'names import never changes the world, mood or material')
})

desk('motion stops under reduced motion and the selection stays visible', async p => {
  await p.evaluate(() => document.documentElement.setAttribute('data-hg-motion', 'reduce'))
  const style = await p.locator('.panSite[aria-current=true]').evaluate(n => {
    const a = getComputedStyle(n.querySelector('.panAura .a')), b = getComputedStyle(n.querySelector('.panAura .b')), t = getComputedStyle(n.querySelector('.panTile'))
    return {a: a.animationName, b: b.display, t: t.animationName, border: getComputedStyle(n).borderTopStyle, mark: getComputedStyle(n.querySelector('.panName'), '::before').content}
  })
  assert.deepEqual(style, {a: 'none', b: 'none', t: 'none', border: 'double', mark: '"> "'})
}, {reducedMotion: 'reduce'})

desk('system reduced motion alone also stops the animation', async p => {
  assert.equal(await p.locator('.panSite[aria-current=true] .panTile').evaluate(n => getComputedStyle(n).animationName), 'none')
}, {reducedMotion: 'reduce'})

desk('high contrast keeps art and selection readable', async p => {
  await p.evaluate(() => document.documentElement.setAttribute('data-hg-contrast', 'high'))
  const c = await p.evaluate(() => ({art: getComputedStyle(document.querySelector('.panArt')).opacity, pa: getComputedStyle(document.querySelector('.pan')).getPropertyValue('--pa').trim(), border: getComputedStyle(document.querySelector('.panSite[aria-current=true]')).borderTopColor}))
  assert.equal(c.art, '1'); assert.equal(c.pa, '#fff')
  assert.equal(c.border, 'rgb(255, 255, 255)')
})

for (const [label, width, height] of [['phone 390', 390, 844], ['narrow 320', 320, 640], ['watch 240', 240, 240], ['watch 200', 200, 220], ['desktop', 1180, 800]]) {
  desk('every world fits without overflow or small targets at ' + label, async p => {
    for (const size of [1, 1.3]) {
      await p.evaluate(s => { document.documentElement.style.setProperty('--size', s) }, size)
      for (const theme of THEMES) {
        await field(p, 'World').selectOption(theme)
        for (const place of PLACES) { await p.locator(`.panSite[data-place=${place}]`).click(); await fits(p, `${theme}/${place}/${size} at ${label}`) }
        await mapper(p)
        await click(p, 'Suggest names')
        await fits(p, `${theme} mapper at ${label}`)
        await click(p, 'Discard')
      }
    }
    if (shots) { mkdirSync(shots, {recursive: true}); await p.screenshot({path: `${shots}/page-${width}.png`, fullPage: true}) }
  }, {width, height})
}
