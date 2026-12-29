// Real browser Playwright verification (--disable-gpu CPU-only) for WorldTree.lite.html AND WorldTree.local.html?cpu=1#dev.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdirSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {cityRequire} from '../../scaffold/interface/grid05a/build.mjs'

const litePath = resolve(import.meta.dirname, '..', 'WorldTree.lite.html')
const fullPath = resolve(import.meta.dirname, '..', 'WorldTree.local.html')
const liteUrl = pathToFileURL(litePath).href
const fullUrl = pathToFileURL(fullPath).href
const shotsDir = process.env.FP25D_PROOF || 'D:/outputs/fp25d-phone-1226'
let browser

before(async () => {
  mkdirSync(shotsDir, {recursive: true})
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('WorldTree.lite.html: zero-WebGL CPU 2.5D FP, Space build, 2D Step-Grid, Top-Down, Tree & Realm', async t => {
  const ctx = await browser.newContext({offline: true, serviceWorkers: 'block', viewport: {width: 1180, height: 740}})
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => { if(!errors.length)console.error(e.stack); errors.push(e.message) })
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  await p.route('**/*', r => {
    const u = r.request().url()
    if (u === liteUrl || /^(blob:|data:)/.test(u)) return r.continue()
    errors.push('Unexpected request: ' + u)
    return r.abort()
  })

  await p.goto(liteUrl)
  await p.waitForFunction(() => globalThis.ready === true)
  await p.waitForTimeout(200)

  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'fp25d')
  await p.screenshot({path: `${shotsDir}/lite-fp25d.png`})

  // Space in Build Mode must toggle a gold block at y=4
  await p.keyboard.press('KeyB')
  const beforeGold = await p.evaluate(() => globalThis.liteDev.room.blocks.filter(b => b === 9).length)
  await p.keyboard.press('Space')
  await p.waitForTimeout(150)
  const afterGold = await p.evaluate(() => globalThis.liteDev.room.blocks.filter(b => b === 9).length)
  assert.equal(afterGold, beforeGold + 1, 'Space in build mode should place a gold block')
  await p.keyboard.press('KeyU')
  await p.keyboard.press('KeyB')

  await p.keyboard.press('KeyQ')
  await p.waitForTimeout(150)
  await p.keyboard.press('KeyO')
  await p.waitForTimeout(200)
  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'fp2d')
  await p.evaluate(() => { globalThis.liteDev.player.x = 31.5; globalThis.liteDev.player.z = 42.5; globalThis.liteDev.setYaw((20 * Math.PI) / 180) })
  await p.keyboard.press('KeyB')
  await p.keyboard.press('Space')
  await p.waitForTimeout(150)
  assert.equal(await p.evaluate(() => globalThis.liteDev.room.blocks[(4 * 64 + 40) * 64 + 31]), 9, 'FP2D build at yaw 20° must place at snapped north cell (31,40)')
  assert.notEqual(await p.evaluate(() => globalThis.liteDev.room.blocks[(4 * 64 + 40) * 64 + 30]), 9, 'FP2D build must not place at raw-yaw cell (30,40)')
  // P2-3 (Round 8): Elevated wall at (31,6,41) must be cleared rather than placing gold behind it at (31,5,40)
  const liteWallBuild = await p.evaluate(() => {
    const r = globalThis.liteDev.room
    r.run({cmd: 'block.set', x: 31, y: 6, z: 41, block: 'stone'})
    r.run({cmd: 'block.set', x: 31, y: 5, z: 40, block: null})
    globalThis.liteDev.player.x = 31.5; globalThis.liteDev.player.y = 5; globalThis.liteDev.player.z = 42.5
    globalThis.liteDev.setYaw(0)
    globalThis.liteDev.doAction('build')
    const out = {wallAt41: r.blocks[(6 * 64 + 41) * 64 + 31], behindAt40: r.blocks[(5 * 64 + 40) * 64 + 31]}
    globalThis.liteDev.player.y = 4
    return out
  })
  assert.equal(liteWallBuild.wallAt41, 0, 'Lite FP2D build must clear obstructing wall (31,6,41)')
  assert.equal(liteWallBuild.behindAt40, 0, 'Lite FP2D build must NOT place gold behind wall at (31,5,40)')
  await p.keyboard.press('KeyB')
  await p.keyboard.press('ArrowUp')
  await p.waitForTimeout(150)
  await p.screenshot({path: `${shotsDir}/lite-fp2d.png`})

  await p.keyboard.press('KeyO')
  await p.waitForTimeout(200)
  assert.equal(await p.evaluate(() => globalThis.liteDev.stage.viewMode), 'topdown')
  await p.screenshot({path: `${shotsDir}/lite-topdown.png`})

  await p.keyboard.press('KeyT')
  await p.waitForTimeout(150)
  assert.equal(await p.evaluate(() => globalThis.liteDev.level), 'tree')
  await p.keyboard.press('KeyN')
  await p.waitForTimeout(150)
  assert.equal(await p.evaluate(() => globalThis.liteDev.level), 'realm')

  const hasWebgl = await p.evaluate(() => Boolean(document.getElementById('view').getContext('webgl2')))
  assert.equal(hasWebgl, false, 'lite canvas must remain pure 2D context')
})

test('WorldTree.local.html?cpu=1#dev: full world CPU mode, button-specific mouse controls, view cycling', async t => {
  const ctx = await browser.newContext({offline: true, serviceWorkers: 'block', viewport: {width: 1180, height: 740}})
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => { if(!errors.length)console.error(e.stack); errors.push(e.message) })
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  await p.route('**/*', r => {
    const u = r.request().url()
    if (u.startsWith(fullUrl) || /^(blob:|data:)/.test(u)) return r.continue()
    return r.abort()
  })

  await p.goto(fullUrl + '?cpu=1#dev')
  await p.waitForFunction(() => globalThis.dev?.stage?.is2D === true, {timeout: 20000})
  await p.keyboard.press('KeyH')
  await p.waitForTimeout(300)
  assert.equal(await p.evaluate(() => globalThis.dev.stage.viewMode), 'fp25d')
  assert.equal(await p.evaluate(() => globalThis.dev.suite == null && !document.querySelector('#spellcraft')), true,
    'the CPU fallback must not instantiate WebGL modules or their controls')
  await p.screenshot({path: `${shotsDir}/full-cpu-fp25d.png`})

  // Cycle view mode with KeyO
  await p.keyboard.press('KeyO')
  await p.waitForTimeout(200)
  assert.equal(await p.evaluate(() => globalThis.dev.stage.viewMode), 'fp2d')

  // Left-click and right-click in base mode must not throw and must respect button semantics
  await p.mouse.click(590, 370, {button: 'left'})
  await p.waitForTimeout(100)
  await p.mouse.click(590, 370, {button: 'right'})
  await p.waitForTimeout(100)

  // Step forward in fp2d
  const beforeZ = await p.evaluate(() => globalThis.dev.player.p.z)
  await p.keyboard.press('ArrowUp')
  await p.waitForTimeout(150)
  const afterZ = await p.evaluate(() => globalThis.dev.player.p.z)
  assert.ok(afterZ < beforeZ, `expected ArrowUp step forward in fp2d: ${beforeZ} -> ${afterZ}`)

  // P2-D & P2-3: Full WorldTree FP2D aim/build uses snapped yaw AND horizontal pitch (0) matching the displayed plate
  const aimHits = await p.evaluate(() => {
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 5, z: 40, block: 'stone'})
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 5, z: 41, block: null})
    globalThis.dev.setBuildMode(true)
    const out = {}
    for (const pitch of [0, 0.45, -0.9]) {
      globalThis.dev.player.put({x: 31.5, y: 4, z: 42.5, yaw: (20 * Math.PI) / 180, pitch})
      const hit = globalThis.dev.aimBlock(6)
      out[String(pitch)] = hit ? {x: hit.x, y: hit.y, z: hit.z, bx: hit.before.x, by: hit.before.y, bz: hit.before.z} : null
    }
    return out
  })
  for (const pitch of ['0', '0.45', '-0.9']) {
    assert.deepEqual(aimHits[pitch], {x: 31, y: 5, z: 40, bx: 31, by: 5, bz: 41}, `fp2d aimBlock at pitch ${pitch} must hit displayed center cell (31,5,40)`)
  }
  // P2-3 diagonal + elevation parity in live full WorldTree fp2d
  const parityCheck = await p.evaluate(() => {
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 5, z: 41, block: 'stone'})
    globalThis.dev.room.run({cmd: 'block.set', x: 30, y: 5, z: 41, block: 'stone'})
    globalThis.dev.player.put({x: 31.5, y: 4, z: 42.5, yaw: Math.PI / 4, pitch: 0})
    const diag = globalThis.dev.aimBlock(6)
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 5, z: 41, block: null})
    globalThis.dev.room.run({cmd: 'block.set', x: 30, y: 5, z: 41, block: null})
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 6, z: 38, block: 'stone'})
    globalThis.dev.player.put({x: 31.5, y: 5, z: 42.5, yaw: (20 * Math.PI) / 180, pitch: 0})
    const elev = globalThis.dev.aimBlock(6)
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 6, z: 38, block: null})
    globalThis.dev.player.put({x: 31.5, y: 4, z: 42.5, yaw: (20 * Math.PI) / 180, pitch: 0})
    return {diag: diag ? [diag.x, diag.y, diag.z] : null, elev: elev ? [elev.x, elev.y, elev.z] : null}
  })
  assert.deepEqual(parityCheck.diag, [30, 5, 41], 'fp2d diagonal aim must match rendered center block (30,5,41)')
  assert.deepEqual(parityCheck.elev, [31, 5, 40], 'fp2d elevated aim must match rendered center block (31,5,40)')
  await p.mouse.click(590, 370, {button: 'right'})
  await p.waitForTimeout(100)
  assert.ok((await p.evaluate(() => globalThis.dev.room.blocks[(5 * 64 + 41) * 64 + 31])) > 0, 'right-click build in fp2d must place adjacent at snapped cell (31,5,41)')
  await p.evaluate(() => {
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 5, z: 40, block: null})
    globalThis.dev.room.run({cmd: 'block.set', x: 31, y: 5, z: 41, block: null})
    globalThis.dev.setBuildMode(false)
  })

  await p.keyboard.press('KeyO')
  await p.waitForTimeout(150)
  assert.equal(await p.evaluate(() => globalThis.dev.stage.viewMode), 'topdown')
})

// Simulate a WebGL2 driver which can draw RGB but cannot render to RGBA16F.
// Verify the replacement canvas receives the usual keyboard and pointer path.
test('Without float attachments the normal sandbox stays playable', async t => {
  const ctx = await browser.newContext({offline:true,viewport:{width:980,height:700}})
  const p = await ctx.newPage()
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  t.after(async()=>{await ctx.close();assert.deepEqual(errors,[])})
  await p.addInitScript(()=>{
    const original=HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext=function(name,...args) {
      if(this.id!=='view' || name!=='webgl2')return original.call(this,name,...args)
      window.originalView=this
      return {getExtension(){return null}}
    }
  })
  await p.goto(fullUrl+'?sandbox=1#dev',{waitUntil:'domcontentloaded',timeout:180000})
  await p.waitForFunction(()=>window.ready||window.failed,null,{timeout:150000})
  assert.deepEqual(await p.evaluate(()=>[!!window.ready,window.dev?.level,!!window.dev?.stage.is2D,
    originalView.isConnected,!!document.getElementById('view').getContext('2d')]),[true,'base',true,false,true])
  await p.keyboard.press('o')
  assert.equal(await p.evaluate(()=>dev.stage.viewMode),'fp2d')
  assert.equal(await p.locator('#spellcraft').count(),0)
})
