// Live browser verification for Hybrid Performance Governor, STOP chord under pause, lean 3D, and corrupt layout recovery.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {cityRequire} from '../../scaffold/interface/grid05a/build.mjs'

const fullPath = resolve(import.meta.dirname, '..', 'WorldTree.local.html')
const fullUrl = pathToFileURL(fullPath).href
let gpuBrowser = null
let swBrowser = null

before(async () => {
  const {chromium} = cityRequire('playwright')
  gpuBrowser = await chromium.launch({
    channel: 'chrome',
    args: ['--disable-background-networking', '--disable-extensions', '--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'],
  })
  swBrowser = await chromium.launch({
    channel: 'chrome',
    args: ['--disable-background-networking', '--disable-extensions', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  })
})

after(async () => {
  await gpuBrowser?.close()
  await swBrowser?.close()
})

async function openWorld(browser, query = '?sandbox=1#dev', {initScript = null} = {}) {
  const ctx = await browser.newContext({offline: true, serviceWorkers: 'block', viewport: {width: 1280, height: 720}})
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  await page.route('**/*', r => {
    const u = r.request().url()
    if (u.startsWith(fullUrl) || /^(blob:|data:)/.test(u)) return r.continue()
    errors.push('Unexpected request: ' + u)
    return r.abort()
  })
  if (initScript) await page.addInitScript(initScript)
  await page.goto(fullUrl + query, {waitUntil: 'domcontentloaded', timeout: 180000})
  await page.waitForFunction(() => globalThis.ready === true || globalThis.failed === true, null, {timeout: 150000})
  const failed = await page.evaluate(() => Boolean(globalThis.failed))
  assert.equal(failed, false, 'WorldTree failed to boot for ' + query)
  return {ctx, page, errors}
}

test('B1: D3D11 stays in 3D for 20s after settle in sandbox and tree, then drops and recovers cleanly', {timeout: 180000}, async t => {
  for (const query of ['?sandbox=1#dev', '#dev']) {
    const {ctx, page, errors} = await openWorld(gpuBrowser, query)
    t.after(async () => { await ctx.close() })
    await page.waitForFunction(() => globalThis.dev?.stage?.settled === true, null, {timeout: 60000})
    await page.waitForTimeout(20000)

    const steady = await page.evaluate(() => ({
      activeTier: globalThis.dev.perfGovernor.getState().activeTier,
      hardwareCeiling: globalThis.dev.perfGovernor.getState().hardwareCeiling,
      fps: globalThis.dev.perfGovernor.getState().fps,
      avgFrameMs: globalThis.dev.perfGovernor.getState().avgFrameMs,
      ratio: globalThis.dev.stage.ratio,
      running: globalThis.dev.stage.running,
      overlayHidden: document.getElementById('sandbox-surface').hidden,
    }))
    assert.equal(steady.activeTier, 2, `${query} dropped out of 3D: ${JSON.stringify(steady)}`)
    assert.equal(steady.running, true, `${query} stage stopped running: ${JSON.stringify(steady)}`)
    assert.equal(steady.overlayHidden, true, `${query} overlay covered 3D: ${JSON.stringify(steady)}`)

    if (query === '?sandbox=1#dev') {
      const dropped = await page.evaluate(() => {
        const gov = globalThis.dev.perfGovernor
        const t0 = performance.now()
        // Feed sustained 55ms frames until the 5s window flushes and step-down commits to TIER_2D.
        let dropAt = t0
        for (let i = 0; i <= 120; i++) {
          dropAt = t0 + i * 100
          if (gov.recordFrame(55, dropAt).activeTier === 0) break
        }
        const s = gov.getState()
        return {
          dropAt,
          activeTier: s.activeTier,
          hardwareCeiling: s.hardwareCeiling,
          fps: s.fps,
          running: globalThis.dev.stage.running,
          overlayHidden: document.getElementById('sandbox-surface').hidden,
          dataTier: document.getElementById('sandbox-surface').getAttribute('data-tier'),
        }
      })
      assert.equal(dropped.activeTier, 0)
      assert.equal(dropped.running, false)
      assert.equal(dropped.overlayHidden, false)
      assert.equal(dropped.dataTier, '2d')
      assert.equal(dropped.fps, null)

      const recovered = await page.evaluate(startTs => {
        const gov = globalThis.dev.perfGovernor
        const t1 = startTs + 500
        gov.tick(t1 + 100)
        gov.tick(t1 + 30200)
        const mid = gov.getState().activeTier
        gov.tick(t1 + 30300)
        gov.tick(t1 + 60400)
        const end = gov.getState()
        return {
          mid,
          activeTier: end.activeTier,
          running: globalThis.dev.stage.running,
          overlayHidden: document.getElementById('sandbox-surface').hidden,
        }
      }, dropped.dropAt)
      assert.equal(recovered.mid, 1)
      assert.equal(recovered.activeTier, 2)
      assert.equal(recovered.running, true)
      assert.equal(recovered.overlayHidden, true)
    }

    assert.deepEqual(errors, [])
    await ctx.close()
  }
})

test('H1: STOP chord (F13+F16) fires when stage is paused in ?cpu=1 and headless WebGL2', {timeout: 180000}, async t => {
  const cpu = await openWorld(gpuBrowser, '?cpu=1#dev')
  t.after(async () => { await cpu.ctx.close() })
  await cpu.page.evaluate(() => {
    globalThis._stopCalls = 0
    const orig = globalThis.dev.act.stopAll
    globalThis.dev.act.stopAll = () => { globalThis._stopCalls++; return orig() }
    globalThis.dispatchEvent(new KeyboardEvent('keydown', {code: 'F13', key: 'F13', bubbles: true, cancelable: true}))
    globalThis.dispatchEvent(new KeyboardEvent('keydown', {code: 'F16', key: 'F16', bubbles: true, cancelable: true}))
  })
  await cpu.page.waitForTimeout(1600)
  await cpu.page.evaluate(() => {
    globalThis.dispatchEvent(new KeyboardEvent('keyup', {code: 'F16', key: 'F16', bubbles: true, cancelable: true}))
    globalThis.dispatchEvent(new KeyboardEvent('keyup', {code: 'F13', key: 'F13', bubbles: true, cancelable: true}))
  })
  const cpuRes = await cpu.page.evaluate(() => ({calls: globalThis._stopCalls, stopped: globalThis.dev.unifiedInput.isStopped()}))
  assert.ok(cpuRes.calls >= 1, `expected STOP call in ?cpu=1, got ${JSON.stringify(cpuRes)}`)
  assert.equal(cpuRes.stopped, true)
  assert.deepEqual(cpu.errors, [])
  await cpu.ctx.close()

  const gl = await openWorld(gpuBrowser, '?sandbox=1#dev')
  t.after(async () => { await gl.ctx.close() })
  await gl.page.evaluate(async () => {
    globalThis._stopCalls = 0
    const orig = globalThis.dev.act.stopAll
    globalThis.dev.act.stopAll = () => { globalThis._stopCalls++; return orig() }
    await globalThis.dev.act.computeTier('headless')
  })
  const runningBefore = await gl.page.evaluate(() => globalThis.dev.stage.running)
  assert.equal(runningBefore, false)
  await gl.page.evaluate(() => {
    globalThis.dispatchEvent(new KeyboardEvent('keydown', {code: 'F13', key: 'F13', bubbles: true, cancelable: true}))
    globalThis.dispatchEvent(new KeyboardEvent('keydown', {code: 'F16', key: 'F16', bubbles: true, cancelable: true}))
  })
  await gl.page.waitForTimeout(1600)
  await gl.page.evaluate(() => {
    globalThis.dispatchEvent(new KeyboardEvent('keyup', {code: 'F16', key: 'F16', bubbles: true, cancelable: true}))
    globalThis.dispatchEvent(new KeyboardEvent('keyup', {code: 'F13', key: 'F13', bubbles: true, cancelable: true}))
  })
  const glRes = await gl.page.evaluate(() => ({calls: globalThis._stopCalls, stopped: globalThis.dev.unifiedInput.isStopped()}))
  assert.ok(glRes.calls >= 1, `expected STOP call while paused/headless, got ${JSON.stringify(glRes)}`)
  assert.equal(glRes.stopped, true)
  assert.deepEqual(gl.errors, [])
  await gl.ctx.close()
})

test('H2: SwiftShader lean mode stays allowed in 3D at boot', {timeout: 180000}, async t => {
  const {ctx, page, errors} = await openWorld(swBrowser, '?sandbox=1#dev')
  t.after(async () => { await ctx.close() })
  const st = await page.evaluate(() => ({
    lean: globalThis.dev.stage.lean,
    is2D: globalThis.dev.stage.is2D,
    staticCeiling: globalThis.dev.perfGovernor.getState().staticCeiling,
    activeTier: globalThis.dev.perfGovernor.getState().activeTier,
    running: globalThis.dev.stage.running,
  }))
  assert.equal(st.is2D, false)
  assert.equal(st.lean, true)
  assert.equal(st.staticCeiling, 2)
  assert.equal(st.activeTier, 2)
  assert.equal(st.running, true)
  assert.deepEqual(errors, [])
})

test('M1 + L2: corrupt saved layout recovers cleanly and Full 3D respects governor cap', {timeout: 180000}, async t => {
  const {ctx, page, errors} = await openWorld(gpuBrowser, '?sandbox=1#dev', {
    initScript: () => {
      localStorage.setItem('troll-os-sector-layout-v1', JSON.stringify({
        activeSector: 'living_hub',
        sectors: {
          living_hub: {
            sector_id: 'constructor',
            theme: 'arcane',
            slots: [{slot_index: 7, tool_id: 'family_calendar', archetype_id: 'wall_board', accent_color: '#4A90E2', custom_label: 'Bad'}],
          },
        },
      }))
    },
  })
  t.after(async () => { await ctx.close() })
  const boot = await page.evaluate(() => ({
    ready: globalThis.ready,
    sector: globalThis.dev.sectorLayout.getState().sector_id,
    allInBounds: globalThis.dev.sectorLayout.getState().slots.every(s => s.slot_index < 6),
  }))
  assert.equal(boot.ready, true)
  assert.equal(boot.sector, 'living_hub')
  assert.equal(boot.allInBounds, true)

  const capped = await page.evaluate(async () => {
    const gov = globalThis.dev.perfGovernor
    const t0 = performance.now()
    for (let i = 0; i <= 45; i++) gov.recordFrame(55, t0 + i * 100)
    await globalThis.dev.act.computeTier('full')
    return {
      activeTier: gov.getState().activeTier,
      running: globalThis.dev.stage.running,
      overlayHidden: document.getElementById('sandbox-surface').hidden,
    }
  })
  assert.equal(capped.activeTier, 0)
  assert.equal(capped.running, false)
  assert.equal(capped.overlayHidden, false)
  assert.deepEqual(errors, [])
})

test('N1 + N3 + N4: headless recovery ticks, paused stick ignored, companion rebinds on sector switch and swap', {timeout: 180000}, async t => {
  const {ctx, page, errors} = await openWorld(gpuBrowser, '?sandbox=1#dev')
  t.after(async () => { await ctx.close() })

  // N1: drop to 2.5D, release GPU (headless), confirm REAL govTimer starts pending recovery, then Full 3D succeeds.
  const preHeadless = await page.evaluate(async () => {
    const gov = globalThis.dev.perfGovernor
    const t0 = performance.now()
    let dropAt = t0
    for (let i = 0; i <= 120; i++) {
      dropAt = t0 + i * 100
      if (gov.recordFrame(31, dropAt).hardwareCeiling === 1) break
    }
    await globalThis.dev.act.computeTier('headless')
    return {
      dropAt,
      ceiling: gov.getState().hardwareCeiling,
      running: globalThis.dev.stage.running,
      overlayHidden: document.getElementById('sandbox-surface').hidden,
    }
  })
  assert.equal(preHeadless.ceiling, 1)
  assert.equal(preHeadless.running, false)
  assert.equal(preHeadless.overlayHidden, false)

  await page.waitForTimeout(1600)
  const pendingCheck = await page.evaluate(() => globalThis.dev.perfGovernor.getState().pendingTransition)
  assert.equal(pendingCheck?.direction, 'up', 'govTimer must tick recovery while manualHeadless is true')

  const n1Mid = await page.evaluate(() => {
    const gov = globalThis.dev.perfGovernor
    const start = gov.getState().pendingTransition?.since ?? performance.now()
    gov.tick(start + 31000)
    return {
      ceilingAfter: gov.getState().hardwareCeiling,
      activeTier: gov.getState().activeTier,
      running: globalThis.dev.stage.running,
      overlayHidden: document.getElementById('sandbox-surface').hidden,
    }
  })
  assert.equal(n1Mid.ceilingAfter, 2)
  assert.equal(n1Mid.activeTier, 2)
  assert.equal(n1Mid.running, false)
  assert.equal(n1Mid.overlayHidden, false, 'M1: cards must stay visible after headless recovery')

  const n1After = await page.evaluate(async () => {
    await globalThis.dev.act.computeTier('full')
    return {
      activeTier: globalThis.dev.perfGovernor.getState().activeTier,
      running: globalThis.dev.stage.running,
      overlayHidden: document.getElementById('sandbox-surface').hidden,
    }
  })
  assert.equal(n1After.activeTier, 2)
  assert.equal(n1After.running, true)
  assert.equal(n1After.overlayHidden, true)

  // M1: going headless straight from 3D must show cards, and Full 3D must hide them again.
  const directHeadless = await page.evaluate(async () => {
    await globalThis.dev.act.computeTier('headless')
    const during = {running: globalThis.dev.stage.running, overlayHidden: document.getElementById('sandbox-surface').hidden}
    await globalThis.dev.act.computeTier('full')
    const after = {running: globalThis.dev.stage.running, overlayHidden: document.getElementById('sandbox-surface').hidden}
    return {during, after}
  })
  assert.equal(directHeadless.during.running, false)
  assert.equal(directHeadless.during.overlayHidden, false)
  assert.equal(directHeadless.after.running, true)
  assert.equal(directHeadless.after.overlayHidden, true)

  // N3: right stick deflection while paused must not turn hidden 3D camera.
  const n3 = await page.evaluate(() => {
    globalThis.dev.perfGovernor.setUserPreference(0)
    const beforeRunning = globalThis.dev.stage.running
    const beforeYaw = globalThis.dev.player.yaw
    const gp = {id: 'pad', index: 0, connected: true, buttons: Array.from({length: 20}, () => ({pressed: false, value: 0})), axes: [0, 0, 0.9, 0]}
    for (let i = 0; i < 10; i++) globalThis.dev.unifiedInput.pollGamepad(gp, 50)
    const afterYaw = globalThis.dev.player.yaw
    globalThis.dev.perfGovernor.setUserPreference('AUTO')
    return {beforeRunning, beforeYaw, afterYaw}
  })
  assert.equal(n3.beforeRunning, false)
  assert.equal(n3.afterYaw, n3.beforeYaw)

  // N4: companion rebinds to new slot & anchor when switching sector or swapping slots.
  const n4 = await page.evaluate(() => {
    const a0 = globalThis.dev.propStage.getAnchorWorldPos(0)
    globalThis.dev.diegeticChar.bindJob({toolId: 'family_calendar', slotIndex: 0, anchor: a0, status: 'RUNNING'})
    globalThis.dev.sectorLayout.selectSector('finance_hub')
    const afterSwitch = globalThis.dev.diegeticChar.getState()
    const finAnchor2 = globalThis.dev.propStage.getAnchorWorldPos(2)
    globalThis.dev.sectorLayout.swapSlots(2, 3)
    const afterSwap = globalThis.dev.diegeticChar.getState()
    const finAnchor3 = globalThis.dev.propStage.getAnchorWorldPos(3)
    return {afterSwitch, finAnchor2, afterSwap, finAnchor3}
  })
  assert.equal(n4.afterSwitch.activeSlotIndex, 2)
  assert.equal(n4.afterSwitch.lookAnchor.x, n4.finAnchor2.x)
  assert.equal(n4.afterSwitch.lookAnchor.z, n4.finAnchor2.z)
  assert.equal(n4.afterSwap.activeSlotIndex, 3)
  assert.equal(n4.afterSwap.lookAnchor.x, n4.finAnchor3.x)
  assert.equal(n4.afterSwap.lookAnchor.z, n4.finAnchor3.z)

  assert.deepEqual(errors, [])
})
