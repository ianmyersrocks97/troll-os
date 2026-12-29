// The camera page with a made-up camera in Chrome: pictures of a rendered hand and a rendered face, never a real camera.
// HX_SENSES_DIR=<folder from senses_files.py> CITY_ROOT=<city pin> [HX_ROOM_HTML=<Home Room build>] node --test senses.browser.test.mjs
import assert from 'node:assert/strict'
import {readFileSync, writeFileSync, mkdtempSync, rmSync, existsSync} from 'node:fs'
import {createServer} from 'node:http'
import {tmpdir} from 'node:os'
import {extname, join} from 'node:path'
import {after, before, test} from 'node:test'
import {pathToFileURL} from 'node:url'
import {cityRequire} from '../../../../scaffold/interface/grid05a/build.mjs'

const {chromium} = cityRequire('playwright')
const dir = process.env.HX_SENSES_DIR, here = import.meta.dirname, room = process.env.HX_ROOM_HTML
const KIND = {'.html': 'text/html', '.mjs': 'text/javascript', '.js': 'text/javascript', '.wasm': 'application/wasm'}
let server, base, films
before(async () => {
  films = mkdtempSync(join(tmpdir(), 'hx-senses-'))
  server = createServer((q, r) => {
    const f = join(dir, q.url.slice(1))
    if (!/^\/[\w.-]+$/.test(q.url) || !existsSync(f)) return r.writeHead(404).end()
    r.writeHead(200, {'content-type': KIND[extname(f)] ?? 'application/octet-stream'}).end(readFileSync(f))
  }).listen(0, '127.0.0.1')
  await new Promise(done => server.on('listening', done))
  base = `http://127.0.0.1:${server.address().port}/index.html`
})
after(() => { server.close(); rmSync(films, {recursive: true, force: true}) })

async function open(t, film, {count = 1} = {}) {
  const file = join(films, film.map(([n, k]) => n + k).join('-') + '.mjpeg')
  writeFileSync(file, Buffer.concat(film.flatMap(([name, n]) => Array(n).fill(readFileSync(join(here, name === 'palm' ? '../proof/usr/libexec/hexgenie/test/palm.jpg' : name + '.jpg'))))))
  const browser = await chromium.launch({channel: 'chrome', args: [`--use-fake-device-for-media-stream=device-count=${count},fps=20`,
    '--use-fake-ui-for-media-stream', ...(count === 1 ? ['--use-file-for-fake-video-capture=' + file] : []), // Chrome gives a film to one camera only
    '--disable-background-networking', '--disable-extensions']})
  t.after(() => browser.close())
  const page = await (await browser.newContext({viewport: {width: 240, height: 180}})).newPage()
  const wrong = [], asked = []
  page.on('pageerror', e => wrong.push(e.message))
  page.on('request', q => asked.push(q.url()))
  await page.addInitScript(() => { window.said = []; window.webkit = {messageHandlers: {senses: {postMessage: s => window.said.push(JSON.parse(s))}}} })
  await page.goto(base)
  await page.waitForFunction(() => window.said.some(s => s.ready))
  const until = (test, ms = 30_000) => page.waitForFunction(test, null, {timeout: ms, polling: 50})
  return {page, until, wrong, asked, said: () => page.evaluate(() => window.said), start: o => page.evaluate(o => { window.senses.start(o) }, o)}
}

test('the page opens no camera until it is told to', {timeout: 60_000}, async t => {
  const s = await open(t, [['palm', 1]])
  await s.page.waitForTimeout(500)
  assert.deepEqual(await s.said(), [{ready: true}])
  assert.equal(await s.page.evaluate(() => document.querySelector('video').srcObject), null)
  assert.ok(s.asked.every(u => !/wasm|task/.test(u)), 'nothing heavy is read before it is wanted')
})

test('a real tracker finds the open hand in the picture: Stop, once; off lets the camera go', {timeout: 90_000}, async t => {
  const s = await open(t, [['palm', 1]])
  await s.start({id: null, hands: true, face: false})
  await s.until(() => window.said.some(r => r.on))
  await s.until(() => window.said.some(r => r.act === 'stop'))
  await s.page.waitForTimeout(1500)
  const said = await s.said()
  assert.equal(said.filter(r => r.act === 'stop').length, 1)
  assert.equal(said.find(r => r.on).cameras.length, 1)
  const track = await s.page.evaluateHandle(() => document.querySelector('video').srcObject.getTracks()[0])
  assert.equal(await s.page.evaluate(() => document.querySelector('video').srcObject.getAudioTracks().length), 0)
  await s.page.evaluate(() => window.senses.stop())
  assert.equal(await track.evaluate(x => x.readyState), 'ended')
  const n = (await s.said()).length
  await s.page.waitForTimeout(500)
  assert.equal((await s.said()).length, n, 'nothing is said after off')
  assert.ok(s.asked.every(u => new URL(u).host === new URL(base).host), 'only its own local files')
  assert.deepEqual(s.wrong, [])
})

test('a real tracker follows the face: a turned head moves the dot', {timeout: 90_000}, async t => {
  const s = await open(t, [['ahead', 120], ['turned', 60]])
  await s.start({id: null, hands: false, face: true})
  await s.until(() => window.said.some(r => r.act === 'move'))
  await s.until(() => { const x = window.said.filter(r => r.act === 'move').map(r => r.x); return Math.max(...x) - Math.min(...x) > .3 })
  assert.deepEqual(s.wrong, [])
})

test('several cameras: the first time it closes again and asks, then it opens exactly the chosen one', {timeout: 90_000}, async t => {
  const s = await open(t, [['ahead', 1]], {count: 2})
  await s.start({id: null, hands: true, face: false})
  await s.until(() => window.said.some(r => r.cameras))
  const {cameras, on} = (await s.said()).find(r => r.cameras)
  assert.equal(on, undefined)
  assert.equal(cameras.length, 2)
  assert.ok(cameras.every(c => c.id && c.label) && cameras[0].label !== cameras[1].label)
  assert.equal(await s.page.evaluate(() => document.querySelector('video').srcObject), null, 'closed while it asks')
  await s.start({id: cameras[1].id, hands: true, face: false})
  await s.until(() => window.said.some(r => r.on))
  assert.equal((await s.said()).find(r => r.on).id, cameras[1].id)
  await s.start({id: 'gone', hands: true, face: false})
  await s.until(() => window.said.some(r => r.problem))
  assert.equal((await s.said()).at(-1).problem, 'chosen_gone')
})

test('no camera, a busy one, a frozen one and an unplugged one each say which', {timeout: 120_000}, async t => {
  const s = await open(t, [['ahead', 1]])
  for (const [name, word] of [['NotFoundError', 'none'], ['NotReadableError', 'busy'], ['NotAllowedError', 'refused']]) {
    await s.page.evaluate(name => { window.said = []; window.real ??= navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
      navigator.mediaDevices.getUserMedia = async () => { throw new DOMException('x', name) } }, name)
    await s.start({id: null, hands: true, face: false})
    await s.until(() => window.said.length)
    assert.deepEqual(await s.said(), [{problem: word}])
  }
  // A camera that opens but never gives a picture (what a second app gets from a taken camera).
  await s.page.evaluate(() => { window.said = []; navigator.mediaDevices.getUserMedia = async () => document.createElement('canvas').captureStream(0) })
  await s.start({id: null, hands: true, face: false})
  await s.until(() => window.said.some(r => r.problem), 25_000)
  assert.equal((await s.said()).at(-1).problem, 'busy')
  await s.page.evaluate(() => { window.said = []; navigator.mediaDevices.getUserMedia = window.real })
  await s.start({id: null, hands: true, face: false})
  await s.until(() => window.said.some(r => r.on))
  await s.page.evaluate(() => { const track = document.querySelector('video').srcObject.getTracks()[0]; track.stop(); track.dispatchEvent(new Event('ended')) })
  await s.until(() => window.said.some(r => r.problem))
  assert.equal((await s.said()).at(-1).problem, 'gone')
})

const DOT = readFileSync(join(here, '../overlay/usr/libexec/hexgenie/troll_dot.js'), 'utf8')
const step = (page, act, x, y, dy = 0) => page.evaluate(([code, a]) => new Function('x', 'y', 'dy', 'act', code)(a.x, a.y, a.dy, a.act), [DOT, {act, x, y, dy}])
test('the dot presses, scrolls, stays above dialogs, and its presses are never a person\'s own', {timeout: 60_000}, async t => {
  const s = await open(t, [['ahead', 1]])
  await s.page.setViewportSize({width: 800, height: 600})
  await s.page.goto('about:blank') // the camera page's own rules refuse a test script
  await s.page.setContent(`<body style="margin:0"><button style="position:fixed;left:100px;top:100px;width:100px;height:50px">b</button>
    <div style="position:fixed;left:400px;top:0;width:200px;height:200px;overflow-y:auto"><p style="height:2000px"></p></div><dialog>d</dialog>
    <script>window.hits=[];document.querySelector('button').onclick=e=>hits.push([e.isTrusted,e.clientX]);onkeydown=e=>hits.push(e.key)</script>`)
  await step(s.page, 'move', .1875, .2)
  await step(s.page, 'click', .1875, .2)
  await step(s.page, 'scroll', .6, .1, .5)
  for (const act of ['zoom_in', 'zoom_out', 'stop']) await step(s.page, act, .9, .9)
  assert.deepEqual(await s.page.evaluate(() => window.hits), [[false, 150], '+', '-', 'Pause'])
  assert.equal(await s.page.evaluate(() => document.querySelector('div').scrollTop), 300)
  await s.page.evaluate(() => document.querySelector('dialog').showModal())
  await step(s.page, 'move', .5, .5)
  const look = () => s.page.screenshot({clip: {x: 380, y: 280, width: 40, height: 40}})
  const over = await look() // what is behind a dialog cannot be hit, so look at the picture
  await s.page.evaluate(() => { document.getElementById('troll-dot').style.visibility = 'hidden' })
  assert.equal(over.equals(await look()), false, 'drawn above the dialog')
  await step(s.page, 'hide', 0, 0)
  assert.equal(await s.page.evaluate(() => document.getElementById('troll-dot')), null)
})

test('on the real Home Room: the dot opens a list, zooms out, and Stop stops', {timeout: 180_000, skip: !room && 'HX_ROOM_HTML is not set'}, async t => {
  const s = await open(t, [['ahead', 1]])
  await s.page.setViewportSize({width: 1280, height: 800})
  await s.page.goto(pathToFileURL(room).href)
  await s.page.waitForSelector('body[data-ready="true"]', {timeout: 120_000})
  await s.page.waitForSelector('#homeRoom')
  const middle = async sel => { const b = await s.page.locator(sel).first().boundingBox(); return [(b.x + b.width / 2) / 1280, (b.y + b.height / 2) / 800] }
  await step(s.page, 'click', ...await middle('#homeRoom .roomName'))
  assert.equal(await s.page.evaluate(() => document.querySelector('.roomDialog').open), true)
  await s.page.keyboard.press('Escape')
  const zone = () => s.page.evaluate(() => document.querySelector('#homeRoom .roomNav').textContent)
  const was = await zone()
  await step(s.page, 'zoom_out', .5, .5)
  await s.page.waitForTimeout(500)
  assert.notEqual(await zone(), was)
  await step(s.page, 'stop', .5, .5)
  assert.equal(await s.page.locator('#homeRoom .roomResume').isVisible(), true)
})
