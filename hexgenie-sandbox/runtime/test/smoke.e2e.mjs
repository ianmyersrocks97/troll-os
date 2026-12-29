/**
 * Real headless Chromium WebGL2 smoke, state-isolation pixel proof, half-res
 * brightness parity check, Grimoire & 26-spell pressure test, and live Spellcraft
 * controls in Vite dev and built static subpath hosting.
 */
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, readFileSync, statSync } from 'node:fs'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { extname, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { glyphLimits } from '../../../scaffold/interface/genesis/arena/ascii/profiles.mjs'

const runtimeRoot = resolve(import.meta.dirname, '..')
const distRoot = resolve(runtimeRoot, 'dist')
const cityRoot = resolve(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3')
const cityReq = createRequire(resolve(cityRoot, 'package.json'))

const vite = await import(pathToFileURL(cityReq.resolve('vite')).href)
const playwright = cityReq('playwright-core')

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.glsl': 'text/plain; charset=utf-8',
  '.glb': 'model/gltf-binary',
  '.png': 'image/png',
  '.css': 'text/css; charset=utf-8',
}

function startDistSubpathServer(subpath = '/sub/path') {
  return new Promise((resolvePromise, reject) => {
    const httpServer = createServer((req, res) => {
      const clean = String(req.url || '/').split('?')[0]
      if (!clean.startsWith(subpath)) {
        res.statusCode = 404
        res.end('Not Found')
        return
      }
      let rel = clean.slice(subpath.length)
      if (!rel || rel === '/') rel = '/index.html'
      const target = resolve(distRoot, rel.replace(/^\//, ''))
      if (!target.startsWith(distRoot) || !existsSync(target) || !statSync(target).isFile()) {
        res.statusCode = 404
        res.end('Not Found')
        return
      }
      res.statusCode = 200
      res.setHeader('Content-Type', MIME[extname(target).toLowerCase()] || 'application/octet-stream')
      res.end(readFileSync(target))
    })
    httpServer.on('error', reject)
    httpServer.listen(0, '127.0.0.1', () => {
      const { port } = httpServer.address()
      resolvePromise({ server: httpServer, url: `http://127.0.0.1:${port}${subpath}/` })
    })
  })
}

const proofDir = process.env.ABILITY_PROOF ? resolve(process.env.ABILITY_PROOF) : null
if (proofDir) mkdirSync(proofDir,{recursive:true})

async function verifyAbilitySuite(page, label) {
  const host = page.locator('#spellcraft')
  const menu = host.locator('[data-action=tune]')
  const panel = host.locator('[aria-label="Spellcraft controls"]')
  const action = name => panel.locator(`[data-action="${name}"]`)
  const toggle = name => panel.locator(`input[data-switch="${name}"]`)
  const toast = host.locator('.toast[role=status]')
  const dimensions = page.viewportSize()
  const controls = ['build','spells','impact','flash','clouds']
  const legacyFlags = [...controls,'paper','ascii']
  const modes = ['standard','ascii','paper','pixel','hybrid']
  const options = () => page.evaluate(()=>window.__HEXGENIE_ABILITIES__.suite.enabled)
  const readSuite = () => page.evaluate(()=>window.__HEXGENIE_ABILITIES__.suite.state)

  async function reachable(locator, target) {
    await locator.scrollIntoViewIfNeeded()
    const hit = await locator.evaluate(element => {
      const root = element.getRootNode()
      const {left,top,width,height} = element.getBoundingClientRect()
      const x = left + width * .5, y = top + height * .5
      const topTarget = document.elementFromPoint(x,y)
      const innerTarget = root.elementFromPoint(x,y)
      return {
        clickable: (topTarget === root.host || topTarget === element || element.contains(topTarget)) &&
          (innerTarget === element || element.contains(innerTarget)),
        target:topTarget?.id || topTarget?.tagName || null,
        innerTarget:innerTarget?.getAttribute('data-action') || innerTarget?.tagName || null,
        center:[x,y],
      }
    })
    assert.ok(hit.clickable,`${label} ${target} is occluded: ${JSON.stringify(hit)}`)
    await locator.click({trial:true,timeout:5000})
  }

  async function open() {
    await reachable(menu,'Spellcraft menu')
    await menu.click({timeout:5000})
    assert.equal(await menu.getAttribute('aria-expanded'),'true')
    await panel.waitFor({state:'visible'})
  }

  async function close() {
    await page.keyboard.press('Escape')
    await panel.waitFor({state:'hidden'})
    assert.equal(await menu.getAttribute('aria-expanded'),'false')
  }
  async function selectMode(mode) {
    const choice=panel.locator(`[data-mode=${mode}]`)
    await choice.click({timeout:20000})
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))))
    assert.equal((await readSuite()).mode,mode,label+' renderer')
    assert.deepEqual(await panel.locator('[data-mode][aria-pressed=true]').evaluateAll(nodes=>nodes.map(n=>n.dataset.mode)),[mode])
    const {ascii,paper} = await options()
    assert.deepEqual({ascii,paper},{ascii:mode==='ascii',paper:mode==='paper'})
  }

  assert.deepEqual(await options(),Object.fromEntries(legacyFlags.map(name=>[name,false])))
  assert.equal(await host.evaluate(el=>Boolean(el.shadowRoot)),true)
  assert.equal(await panel.isVisible(),false)
  await reachable(page.locator('#cast-phrase-btn'),'legacy Compile & Cast button')

  await page.setViewportSize({width:390,height:700})
  const mobileStats = page.locator('#telemetry-toggle')
  await reachable(mobileStats,'mobile spell controls')
  await mobileStats.click()
  await reachable(page.locator('#cast-phrase-btn'),'mobile compile and cast')
  assert.ok(await page.locator('#perf-panel').isVisible())
  await mobileStats.click()
  const slots = page.locator('#hotbar .ability-btn')
  assert.equal(await slots.count(),4)
  for (let i=0;i<4;i++) {
    const box = await slots.nth(i).boundingBox()
    assert.ok(box.x>=0 && box.x+box.width<=390 && box.y+box.height<=700, 'hotbar fits phone')
    await reachable(slots.nth(i),'mobile tier '+(i+1))
  }
  if(proofDir) await page.screenshot({path:resolve(proofDir,`ability-${label}-hotbar.png`)})
  await open()
  const bounds = await panel.boundingBox()
  assert.ok(bounds && bounds.x>=0 && bounds.y>=0 && bounds.x+bounds.width<=391 && bounds.y+bounds.height<=701,
    `${label} narrow Spellcraft panel clips the viewport: ${JSON.stringify(bounds)}`)
  await reachable(action('reset'),'narrow All off button')
  await reachable(panel.locator('[data-mode=pixel]'),'narrow Pixel style')
  await selectMode('pixel')
  assert.equal(await panel.locator('[data-setting=celBands]').inputValue(),'3')
  await selectMode('standard')
  if (proofDir) await page.screenshot({path:resolve(proofDir,`ability-${label}-mobile.png`)})
  await close()
  await page.setViewportSize(dimensions)

  await open()
  assert.deepEqual((await panel.locator('[data-switch]').evaluateAll(nodes=>nodes.map(n=>n.dataset.switch))).sort(),[...controls].sort())
  for(const mode of modes) {
    await selectMode(mode)
    const flags = await options()
    assert.ok(controls.every(key=>!flags[key]),'Changing styles must preserve the disabled gameplay switches')
  }
  for (const name of controls) {
    assert.equal(await toggle(name).isChecked(),false)
    await toggle(name).check({timeout:5000})
    assert.equal((await options())[name],true,`${label} ${name} did not turn on`)
  }
  await selectMode('ascii')
  const gameplay = await options()
  assert.ok(controls.every(key=>gameplay[key]),'Changing styles must preserve enabled gameplay switches')
  const cell = panel.locator('[data-setting=cell]')
  assert.equal(Number(await cell.getAttribute('min')),5)
  assert.equal(Number(await cell.getAttribute('max')),9)
  await cell.fill('9')
  assert.equal((await readSuite()).cell,9)
  const mix = panel.locator('[data-setting=structuralMix]')
  for (const amount of [0,.45,1]) {
    await mix.fill(String(amount))
    assert.equal((await readSuite()).structuralMix,amount)
    assert.equal((await options()).ascii,true,'The original alphabet still needs the Symbols pass')
  }
  await panel.locator('[data-material-tuning] summary').click()
  await panel.locator('[data-material-search]').fill('#1')
  assert.equal(await panel.locator('[data-material-row]').inputValue(),'0')
  const limits = glyphLimits(0), scale = panel.locator('[data-glyph=scale]'), density = panel.locator('[data-glyph=density]')
  assert.equal(Number(await scale.getAttribute('min')),limits.min)
  assert.equal(Number(await scale.getAttribute('max')),limits.max)
  assert.equal(Number(await scale.getAttribute('step')),.001)
  assert.equal(Number(await density.getAttribute('min')),limits.minDensity)
  await scale.fill('.241')
  await density.fill('.94')
  assert.deepEqual((await readSuite()).glyphOverrides[0],{scale:.241,density:.94})
  await action('reset-glyph').click()
  assert.equal((await readSuite()).glyphOverrides[0],undefined)
  for (const tool of ['palm','wand','hammer']) {
    await action(tool).click({timeout:5000})
    assert.equal((await readSuite()).wizard.tool,tool)
    assert.equal(await action(tool).getAttribute('aria-pressed'),'true')
  }
  await panel.locator('[data-setting=piece]').selectOption('table')
  assert.equal((await readSuite()).wizard.piece,'table')

  await action('charge').click({timeout:5000})
  assert.equal((await readSuite()).wizard.charging,true)
  assert.equal(await action('charge').getAttribute('aria-label'),'Flick')
  await action('charge').click({timeout:5000})
  // The render loop may stall the browser past the transient toast's visible lifetime.
  assert.match(await toast.textContent(),/Arcane bolt launched/)
  assert.equal((await readSuite()).wizard.charging,false)
  assert.equal(await action('charge').getAttribute('aria-label'),'Charge')

  // SwiftShader compiles the direction and afterimage passes on first use.
  // Use the same first-compile allowance as switching a rendering mode.
  await action('flash').click({timeout:20000})
  assert.equal(await toast.textContent(),'Flash-step')
  const origin = (await readSuite()).origin
  assert.ok(origin && Math.hypot(...origin.to.map((n,i)=>n-origin.from[i]))>1,`${label} Flash-step did not move`)
  if (proofDir) await page.screenshot({path:resolve(proofDir,`ability-${label}-active.png`)})

  await action('reset').click({timeout:5000})
  assert.equal((await readSuite()).mode,'standard')
  assert.ok(Object.values(await options()).every(flag=>!flag))
  assert.equal(await page.evaluate(()=>window.__HEXGENIE_ABILITIES__.suite.effects.active),false)
  const reset = (await readSuite()).wizard
  assert.ok(reset && !reset.build && !reset.spells && !reset.charging && reset.projectiles===0)
  for(const name of controls) assert.equal(await toggle(name).isChecked(),false)
  await close()
  await reachable(page.locator('#cast-phrase-btn'),'legacy Compile & Cast after All off')
  const legacy = page.locator('#hotbar .ability-btn').first()
  await reachable(legacy,'first legacy tier after All off')
  const abilityId = await legacy.getAttribute('data-ability-id')
  await page.waitForFunction(id=>window.__HEXGENIE_ABILITIES__.abilityManager.getRemainingCooldownMs(id)===0,
    abilityId,{timeout:8000})
  const before = await page.evaluate(()=>window.__HEXGENIE_ABILITIES__.getTelemetry().triggerHistory.at(-1)?.atMs ?? 0)
  await legacy.click({timeout:5000})
  await page.waitForFunction(({abilityId, before})=>{
    const last = window.__HEXGENIE_ABILITIES__.getTelemetry().triggerHistory.at(-1)
    return last?.abilityId===abilityId && last.atMs>before
  },{abilityId,before},{timeout:5000})
  assert.ok(Object.values(await options()).every(flag=>!flag))
  return {switches:controls.length, modes, tools:3, cast:true, flash:true, reset:true, legacyCastAfterReset:abilityId, narrowViewport:[390,700]}
}

const server = await vite.createServer({
  configFile: resolve(runtimeRoot, 'vite.config.js'),
  server: { host: '127.0.0.1', port: 0 },
  logLevel: 'error',
})
await server.listen()
const address = server.httpServer.address()
const devUrl = `http://127.0.0.1:${address.port}/`

let distHost = null
let browser = null
try {
  const executablePath = playwright.chromium.executablePath()
  if (!existsSync(executablePath)) {
    throw new Error(`Playwright Chromium executable missing: ${executablePath}`)
  }

  browser = await playwright.chromium.launch({
    headless: true,
    executablePath,
    args: [
      '--use-gl=angle',
      ...(process.env.NATIVE_GL ? ['--use-angle=d3d11','--enable-gpu'] :
        ['--use-angle=swiftshader','--enable-unsafe-swiftshader']),
      '--enable-webgl',
      '--ignore-gpu-blocklist',
    ],
  })

  // --- PART A: Live Vite Dev Server Verification ---
  const consoleErrors = []
  const pageErrors = []
  const failedRequests = []
  const httpErrors = []

  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } })
  page.on('console', msg => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })
  page.on('pageerror', err => pageErrors.push(String(err)))
  page.on('requestfailed', req => failedRequests.push(`${req.url()} (${req.failure()?.errorText || 'failed'})`))
  page.on('response', res => {
    if (res.status() >= 400) httpErrors.push(`${res.status()} ${res.url()}`)
  })

  await page.goto(devUrl, { waitUntil: 'networkidle', timeout: 25000 })
  await page.waitForFunction(() => Boolean(window.__HEXGENIE_ABILITIES__), null, { timeout: 15000 })

  const initial = await page.evaluate(() => ({
    threeRevision: window.__HEXGENIE_ABILITIES__.threeRevision,
    abilityCount: window.__HEXGENIE_ABILITIES__.manifest.abilities.length,
    stateIsolation: window.__HEXGENIE_ABILITIES__.verifyStateIsolation(),
    telemetry: window.__HEXGENIE_ABILITIES__.getTelemetry(),
  }))

  if (initial.threeRevision !== '187') throw new Error(`Expected Three.js r187, got r${initial.threeRevision}`)
  if (initial.abilityCount !== 4) throw new Error(`Expected 4 starter abilities, got ${initial.abilityCount}`)
  if (!initial.stateIsolation.ok || !initial.stateIsolation.pixelVerified) {
    throw new Error(`Pixel WebGL2 state isolation check failed: ${JSON.stringify(initial.stateIsolation)}`)
  }

  // Verify half-res vs full-res shader brightness parity in real WebGL2 pixels
  const parityCheck = await page.evaluate(() => {
    const api = window.__HEXGENIE_ABILITIES__
    const renderer = api.shaderRegistry.renderer
    const gl = renderer.getContext()
    const w = gl.drawingBufferWidth
    const h = gl.drawingBufferHeight
    const ab = api.manifest.abilities[0]

    function avgBrightness(halfRes) {
      renderer.setRenderTarget(null)
      renderer.setClearColor(0x000000, 1)
      renderer.clear(true, true, true)
      api.shaderRegistry._activePasses.length = 0
      const pass = api.shaderRegistry.trigger(ab)
      pass.halfRes = halfRes
      pass.scale = halfRes ? 0.5 : 1.0
      pass.elapsed = pass.duration * 0.35
      api.shaderRegistry.render(w, h)
      const buf = new Uint8Array(w * h * 4)
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, buf)
      let sum = 0
      for (let i = 0; i < buf.length; i += 4) sum += buf[i] + buf[i + 1] + buf[i + 2]
      api.shaderRegistry._activePasses.length = 0
      return sum / (w * h * 3)
    }

    const fullAvg = avgBrightness(false)
    const halfAvg = avgBrightness(true)
    const ratio = fullAvg > 0 ? halfAvg / fullAvg : 0
    return { fullAvg: Number(fullAvg.toFixed(2)), halfAvg: Number(halfAvg.toFixed(2)), ratio: Number(ratio.toFixed(3)) }
  })
  if (!(parityCheck.fullAvg > 1 && parityCheck.ratio >= 0.88 && parityCheck.ratio <= 1.12)) {
    throw new Error(`Half-res shader brightness parity failed: ${JSON.stringify(parityCheck)}`)
  }

  // Verify live rhythmBuffer.tick() fizzles a stalled pose sign in real time
  await page.evaluate(() => {
    window.__HEXGENIE_ABILITIES__.pushPoseSign('OPEN_PALM_UP', performance.now(), 0.95)
  })
  await page.waitForTimeout(820)
  const liveFizzleCount = await page.evaluate(() => window.__HEXGENIE_ABILITIES__.getTelemetry().liveFizzleCount)
  if (liveFizzleCount < 1) {
    throw new Error(`Expected live rhythmBuffer.tick() to fizzle stalled sign, got liveFizzleCount=${liveFizzleCount}`)
  }

  // Trigger all 4 tiers via keyboard keys 1..4
  for (const key of ['1', '2', '3', '4']) {
    await page.keyboard.press(key)
    await page.waitForTimeout(220)
  }

  // Trigger GestureRouter, Grimoire voice phrases, all 16 Grimoire spells, and 26-spell pressure test
  const gestureRes = await page.evaluate(() => {
    const api = window.__HEXGENIE_ABILITIES__
    const direct = api.triggerAbility('street_shockwave_slam', { bypassCooldown: true })
    const gesture = api.ingestMediaPipeFrame({ pose: 'PALM' })
    const spoken = api.castSpokenPhrase('freeze breath')
    const grimoireSpells = api.grimoire?.spells || []
    const grimoireResults = grimoireSpells.map(s => ({
      id: s.spell_id,
      ok: Boolean(api.castGrimoireSpell(s.spell_id)?.result?.ok),
    }))
    // Verify R2-3: pending live pose sign must NOT leak into castSpokenPhrase()
    api.rhythmBuffer.reset()
    api.pushPoseSign('OPEN_PALM_UP', performance.now(), 0.95)
    const isolatedSpoken = api.castSpokenPhrase('glacis orb')
    api.rhythmBuffer.reset()

    const pressure = api.runPressureTest(2)
    const pressurePassUi = document.getElementById('status-line')?.textContent || ''

    // Verify live forgeFromPrompt in Chromium WebGL2 (3-stage sakura blade storm + overlapping cast cap + 1-stage beam)
    const forgedA = api.forgeFromPrompt(
      'I want a power that summons pedals around me and then becomes large standing Katana blades. that then turn into millions of cherry blossom petals that are razor sharp and slice everything to pieces and in the direct front of me.',
    )
    api.forgeFromPrompt(
      'I want a power that summons pedals around me and then becomes large standing Katana blades. that then turn into millions of cherry blossom petals that are razor sharp and slice everything to pieces and in the direct front of me.',
    )
    const overlapInstances = api.choreographyRenderer.activeInstanceCount
    const s2Info = api.seekChoreography(0.45)
    const s3Info = api.seekChoreography(0.76)

    const forgedBeam = api.forgeFromPrompt('Fire a giant laser beam forward')
    const beamInfo = api.seekChoreography(0.5)
    api.choreographyRenderer.dispose()

    // Verify R2-2: forced pressure test failure MUST report FAIL in both report and HUD status-line
    const origTrigger = api.abilityManager.triggerCompiledSpell.bind(api.abilityManager)
    let forcedFailReport = null
    let forcedFailUi = ''
    try {
      api.abilityManager.triggerCompiledSpell = () => ({ ok: false, reason: 'forced_test_failure' })
      forcedFailReport = api.runPressureTest(1)
      forcedFailUi = document.getElementById('status-line')?.textContent || ''
    } finally {
      api.abilityManager.triggerCompiledSpell = origTrigger
    }

    return {
      directOk: direct.ok,
      gestureMatched: gesture.matched,
      gestureAbility: gesture.abilityId,
      spokenStatus: spoken?.status,
      spokenCompound: spoken?.spell?.composition?.compound_state,
      isolatedSpokenElements: isolatedSpoken?.spell?.composition?.elements || [],
      grimoireCount: grimoireSpells.length,
      grimoireAllOk: grimoireResults.length === 16 && grimoireResults.every(r => r.ok),
      pressure,
      pressurePassUi,
      forcedFailStatus: forcedFailReport?.status,
      forcedFailViolations: forcedFailReport?.violations?.length ?? 0,
      forcedFailUi,
      forgePromptCheck: {
        stageCount: forgedA.compiled.choreography.stages.length,
        hasSpuriousIce: forgedA.compiled.grammar_tokens.includes('ICE'),
        overlapInstances,
        stage2Constructs: s2Info?.visibleConstructs ?? 0,
        stage3Constructs: s3Info?.visibleConstructs ?? -1,
        stage3Slice: s3Info?.sliceStrength ?? 0,
        beamStageKind: forgedBeam.compiled.choreography.stages[0]?.kind,
        beamSlashWeight: beamInfo?.weights?.slash ?? -1,
      },
    }
  })

  await page.waitForTimeout(250)

  const finalTelemetry = await page.evaluate(() => ({
    telemetry: window.__HEXGENIE_ABILITIES__.getTelemetry(),
    postIsolation: window.__HEXGENIE_ABILITIES__.verifyStateIsolation(),
  }))

  const { telemetry, postIsolation } = finalTelemetry
  const nonGlb = Object.entries(telemetry.clipSources || {}).filter(([, src]) => src !== 'glb')
  if (nonGlb.length > 0) throw new Error(`Expected all .glb clips loaded, got: ${JSON.stringify(telemetry.clipSources)}`)
  if (telemetry.loadedAtlases < 2) throw new Error(`Expected >= 2 atlases, got ${telemetry.loadedAtlases}`)
  if (telemetry.glError !== 0) throw new Error(`Non-zero WebGL error: ${telemetry.glError}`)
  if (telemetry.resetStateCount < 4) throw new Error(`Expected resetStateCount >= 4, got ${telemetry.resetStateCount}`)
  if (telemetry.manifestCount !== 4 || telemetry.hudCooldownEntries !== 4) {
    throw new Error(`Manifest/HUD polluted: manifest=${telemetry.manifestCount} hud=${telemetry.hudCooldownEntries}`)
  }
  if (telemetry.cachedClipCount > 22) {
    throw new Error(`MotionController clip cache leaked: cachedClipCount=${telemetry.cachedClipCount}`)
  }
  if (telemetry.triggerHistory.length > 100 || telemetry.voxelHistory.length > 100) {
    throw new Error(`Histories unbounded: triggers=${telemetry.triggerHistory.length} voxels=${telemetry.voxelHistory.length}`)
  }
  if (!postIsolation.ok || !postIsolation.pixelVerified) {
    throw new Error(`Post-trigger pixel state isolation failed: ${JSON.stringify(postIsolation)}`)
  }
  if (!gestureRes.directOk || !gestureRes.gestureMatched || gestureRes.gestureAbility !== 'elemental_fireball') {
    throw new Error(`GestureRouter hook failed: ${JSON.stringify(gestureRes)}`)
  }
  if (gestureRes.spokenStatus !== 'CAST_READY' || gestureRes.spokenCompound !== 'COLD_AIR') {
    throw new Error(`Grimoire voice phrase ("freeze breath") failed: ${JSON.stringify(gestureRes)}`)
  }
  if (JSON.stringify(gestureRes.isolatedSpokenElements) !== JSON.stringify(['ICE'])) {
    throw new Error(`Pending pose sign leaked into spoken phrase: ${JSON.stringify(gestureRes.isolatedSpokenElements)}`)
  }
  if (!gestureRes.grimoireAllOk || gestureRes.grimoireCount !== 16) {
    throw new Error(`Starter Grimoire load/cast failed: count=${gestureRes.grimoireCount}`)
  }
  if (gestureRes.pressure?.status !== 'PASS' || gestureRes.pressure.totalSpellsCompiled < 52) {
    throw new Error(`Modular spell pressure test failed: ${JSON.stringify(gestureRes.pressure)}`)
  }
  if (
    gestureRes.forcedFailStatus !== 'FAIL' ||
    gestureRes.forcedFailViolations < 26 ||
    !gestureRes.forcedFailUi.includes('Pressure Test FAIL') ||
    gestureRes.forcedFailUi.includes('Pressure Test PASS')
  ) {
    throw new Error(`Forced pressure test failure UI check failed: ${JSON.stringify({ status: gestureRes.forcedFailStatus, ui: gestureRes.forcedFailUi })}`)
  }
  const fpc = gestureRes.forgePromptCheck
  if (
    !fpc ||
    fpc.stageCount !== 3 ||
    fpc.hasSpuriousIce ||
    fpc.overlapInstances > 400 ||
    fpc.stage2Constructs < 8 ||
    fpc.stage3Constructs !== 0 ||
    fpc.stage3Slice <= 0.5 ||
    fpc.beamStageKind !== 'BEAM_CHANNEL' ||
    fpc.beamSlashWeight !== 0
  ) {
    throw new Error(`Live forgeFromPrompt WebGL2 check failed: ${JSON.stringify(fpc)}`)
  }
  const devSuite = await verifyAbilitySuite(page,'dev')
  if (consoleErrors.length > 0 || pageErrors.length > 0 || failedRequests.length > 0 || httpErrors.length > 0) {
    throw new Error(
      `Dev browser errors: console=${JSON.stringify(consoleErrors)} page=${JSON.stringify(pageErrors)} net=${JSON.stringify(failedRequests)} http=${JSON.stringify(httpErrors)}`,
    )
  }

  // --- PART B: Built static dist/ served from /sub/path/ (mandatory — never silently skip) ---
  if (!existsSync(resolve(distRoot, 'index.html'))) {
    throw new Error(`Built static dist/index.html missing at ${distRoot}; run 'npm run build' first`)
  }
  distHost = await startDistSubpathServer('/sub/path')
  const distErrors = []
  const distPage = await browser.newPage({ viewport: { width: 1280, height: 720 } })
  distPage.on('console', msg => {
    if (msg.type() === 'error') distErrors.push(`console:${msg.text()}`)
  })
  distPage.on('pageerror', err => distErrors.push(`page:${err}`))
  distPage.on('response', res => {
    if (res.status() >= 400) distErrors.push(`http:${res.status()} ${res.url()}`)
  })
  await distPage.goto(distHost.url, { waitUntil: 'networkidle', timeout: 25000 })
  await distPage.waitForFunction(() => Boolean(window.__HEXGENIE_ABILITIES__), null, { timeout: 15000 })
  const distSuite = await verifyAbilitySuite(distPage,'dist')
  const distState = await distPage.evaluate(() => ({
    threeRevision: window.__HEXGENIE_ABILITIES__.threeRevision,
    grimoireCount: window.__HEXGENIE_ABILITIES__.grimoire?.spells?.length ?? 0,
    telemetry: window.__HEXGENIE_ABILITIES__.getTelemetry(),
  }))
  if (distErrors.length > 0) throw new Error(`dist/ subpath errors: ${JSON.stringify(distErrors)}`)
  if (distState.grimoireCount !== 16 || distState.telemetry.loadedAtlases < 2) {
    throw new Error(`dist/ subpath missing assets: ${JSON.stringify(distState)}`)
  }
  const distSummary = {
    tested: true,
    url: distHost.url,
    threeRevision: distState.threeRevision,
    grimoireCount: distState.grimoireCount,
    loadedAtlases: distState.telemetry.loadedAtlases,
    clipSources: distState.telemetry.clipSources,
  }
  await distPage.close()

  console.log(
    JSON.stringify(
      {
        status: 'PASS',
        devUrl,
        threeRevision: initial.threeRevision,
        stateIsolation: {
          initial: initial.stateIsolation,
          post: postIsolation,
        },
        halfResParity: parityCheck,
        liveFizzleCount,
        grimoireSpellsExecuted: gestureRes.grimoireCount,
        clipSources: telemetry.clipSources,
        loadedAtlases: telemetry.loadedAtlases,
        manifestCount: telemetry.manifestCount,
        hudCooldownEntries: telemetry.hudCooldownEntries,
        resetStateCount: telemetry.resetStateCount,
        totalHits: telemetry.totalHits,
        glError: telemetry.glError,
        governor: telemetry.governor,
        pressureTest: {
          status: gestureRes.pressure.status,
          totalSpellsCompiled: gestureRes.pressure.totalSpellsCompiled,
          uniqueCompoundsCount: gestureRes.pressure.uniqueCompounds.length,
          tiersExercised: gestureRes.pressure.tiersExercised,
          voxelOpsExercised: gestureRes.pressure.voxelOpsExercised,
          fizzlesVerified: gestureRes.pressure.fizzlesVerified,
          maxActiveParticles: gestureRes.pressure.maxActiveParticles,
          particleCapRespected: gestureRes.pressure.particleCapRespected,
        },
        distSubpathCheck: distSummary,
        abilitySuite: { dev:devSuite, dist:distSuite },
      },
      null,
      2,
    ),
  )
} finally {
  if (distHost?.server) distHost.server.close()
  if (browser) await browser.close()
  await server.close()
}
