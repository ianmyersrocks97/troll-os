// Run after building WorldTree.local.html. WORLD_URL can point at a served release.
import {protectRoom} from './protect-room.mjs'
import assert from 'node:assert/strict'
import {access, mkdir, writeFile} from 'node:fs/promises'
import {join, resolve} from 'node:path'
import {fileURLToPath, pathToFileURL} from 'node:url'
import {cityRequire, pinned} from '../../scaffold/interface/grid05a/build.mjs'
import {glyphLimits} from '../../scaffold/interface/genesis/arena/ascii/profiles.mjs'

const target = new URL(process.env.WORLD_URL || pathToFileURL(resolve(import.meta.dirname, '../WorldTree.local.html')))
assert.ok(['file:', 'http:', 'https:'].includes(target.protocol), 'WORLD_URL must be a file, HTTP, or HTTPS URL')
if (target.protocol === 'file:') await access(fileURLToPath(target))
target.hash = 'dev'
const output = resolve(process.env.SUITE_PROOF || resolve(import.meta.dirname, '../../artifacts/visual-suite/effects-modes'))
const cases = {
  desktop: {viewport: {width: 1220, height: 795}},
  mobile: {viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true, deviceScaleFactor: 2}
}
const names = process.env.EFFECTS_PART ? [process.env.EFFECTS_PART] : Object.keys(cases)
assert.ok(names.every(name => Object.hasOwn(cases, name)), 'EFFECTS_PART must be desktop or mobile')
const modes = [
  ['standard', 'Standard'], ['ascii', 'ASCII Multi-Scale'], ['paper', 'Ripped Paper'],
  ['pixel', '3D Pixel Art'], ['hybrid', 'Hybrid Mask']
]
const gameplaySwitches = ['build', 'spells', 'impact', 'flash', 'clouds']

pinned('package-lock.json')
const {chromium} = cityRequire('playwright')
const browser = await chromium.launch({channel: 'chrome', args: [
  '--disable-background-networking', '--disable-extensions',
  ...(process.env.CPU_GL ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] :
    ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'])
]})

async function frame(page) {
  return page.evaluate(() => {
    const {stage, base, level} = window.dev
    const {camera, renderer} = stage
    stage.draw()
    const gl = renderer.getContext(), width = gl.drawingBufferWidth, height = gl.drawingBufferHeight
    const pixels = new Uint8Array(width * height * 4)
    gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, pixels)
    const colors = new Set()
    let hash = 2166136261
    for (let y = 2; y < height; y += Math.max(1, Math.floor(height / 100))) {
      for (let x = 2; x < width; x += Math.max(1, Math.floor(width / 150))) {
        const index = 4 * (y * width + x)
        const rgb = (pixels[index] << 16) | (pixels[index + 1] << 8) | pixels[index + 2]
        colors.add(rgb)
        hash = Math.imul(hash ^ rgb, 16777619)
      }
    }
    return {level, width, height, glError: gl.getError(), colors: colors.size, hash: hash >>> 0,
      scene: base.scene.uuid, camera: camera.uuid, pose: [...camera.position.toArray(), ...camera.quaternion.toArray(), camera.fov]}
  })
}

async function exercise(name, result) {
  const touch = name === 'mobile'
  const page = await browser.newPage({...cases[name], offline: target.protocol === 'file:', reducedMotion: 'reduce'})
  await protectRoom(page,target)
  page.setDefaultTimeout(30_000)
  result.errors = []
  result.frames = {}
  result.screenshots = []
  page.on('pageerror', error => result.errors.push(error.message))
  page.on('console', message => {
    if (/WebGL:\s*(?:INVALID_|CONTEXT_LOST)|WebGLProgram: Shader Error|THREE\.WebGLProgram.*VALIDATE_STATUS/i.test(message.text())) {
      result.errors.push(message.text().slice(0, 2000))
    }
  })
  await page.addInitScript(() => {
    // A pre-grid installation saved 100% even if only type size changed.
    localStorage.setItem('hexgenie-worldtree-symbols', JSON.stringify({structuralMix:1,glyphWidth:9}))
    window.effectsCameraRequests = 0
    if (navigator.mediaDevices) Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {value: async () => {
      window.effectsCameraRequests++
      throw new DOMException('Camera disabled by Effects browser test', 'NotAllowedError')
    }})
  })
  const panel = page.locator('#fx-panel'), launcher = page.locator('.top [data-action=tune]')
  const activate = locator => touch ? locator.tap() : locator.click()
  const modeButton = mode => panel.locator(`[data-mode=${mode}]`)
  const setting = key => panel.locator(`[data-setting=${key}]`)
  const action = key => panel.locator(`[data-action=${key}]`)
  const state = () => page.evaluate(() => window.dev.suite.state)
  const enabled = () => page.evaluate(() => window.dev.suite.enabled)
  const snap = async label => {
    const filename = `${name}-${label}.png`
    await page.screenshot({path: join(output, filename), timeout: 60_000})
    result.screenshots.push(filename)
  }
  const selectMode = async mode => {
    await activate(modeButton(mode))
    assert.equal((await state()).mode, mode, `${name} selected ${mode} in the renderer`)
    const {ascii, paper} = await enabled()
    assert.deepEqual({ascii, paper}, {ascii: mode === 'ascii', paper: mode === 'paper'})
    assert.equal(await modeButton(mode).getAttribute('aria-pressed'), 'true')
    assert.equal(await panel.locator('[data-mode][aria-pressed=true]').count(), 1)
  }
  const show = async () => {
    if (touch) await activate(launcher)
    else await page.keyboard.press('F7')
    await panel.waitFor({state: 'visible'})
  }
  const close = async () => {
    if (touch) await activate(action('close'))
    else await page.keyboard.press('Escape')
    await panel.waitFor({state: 'hidden'})
  }
  const enterBox = async () => {
    await page.waitForFunction(() => window.ready || window.failed, undefined, {timeout: 120_000})
    await page.locator('#cover').waitFor({state: 'hidden'})
    if (await page.evaluate(() => window.dev.level) !== 'base') {
      if (touch) {
        for (const id of ['genie', 'do-here', 'do-travel', 'do-base']) await activate(page.locator('#' + id))
      } else await page.keyboard.press('h')
    }
    await page.waitForFunction(() => window.dev.level === 'base')
    await page.evaluate(() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))))
    await page.waitForFunction(() => window.dev.stage.post.look.uWarp.value < .001)
    await page.evaluate(() => window.dev.stage.pause())
  }
  try {
    const response = await page.goto(target.href, {waitUntil: 'domcontentloaded', timeout: 180_000})
    if (response) assert.ok(response.ok(), `World Tree returned HTTP ${response.status()}`)
    await page.waitForFunction(() => window.ready || window.failed, undefined, {timeout: 120_000})
    const boot = await page.evaluate(() => ({ready: !!window.ready, detail: document.querySelector('#cover-line')?.textContent,
      debug: !!window.dev, webgl: !!window.dev?.stage.renderer, level: window.dev?.level}))
    assert.ok(boot.ready && boot.debug && boot.webgl, `Expected the Effects-enabled World Tree build. ${JSON.stringify(boot)}`)
    assert.equal(boot.level, 'tree')
    assert.equal(await launcher.isVisible(), false)
    await enterBox()
    await show()
    assert.deepEqual(await panel.locator('[data-mode]').allTextContents(), modes.map(([, label]) => label))
    assert.deepEqual((await panel.locator('[data-switch]').evaluateAll(nodes => nodes.map(n => n.dataset.switch))).sort(), [...gameplaySwitches].sort())
    assert.deepEqual(Object.keys(await enabled()).sort(), [...gameplaySwitches, 'ascii', 'paper'].sort())
    await page.evaluate(() => window.dev.suiteControls.configure({mode: 'ascii'}))
    assert.equal((await state()).mode, 'ascii')
    assert.equal(await modeButton('ascii').getAttribute('aria-pressed'), 'true')
    assert.equal((await state()).structuralMix,0)
    assert.equal((await state()).cell,6)
    const unchanged = ({build, spells, flash, impact, clouds}) => ({build, spells, flash, impact, clouds})
    const gameplay = unchanged(await state())

    for (const [mode] of modes) {
      await selectMode(mode)
      assert.deepEqual(unchanged(await state()), gameplay, `${mode} preserves gameplay and overlay switches`)
      await close()
      const image = result.frames[mode] = await frame(page)
      const base = result.frames.standard
      assert.equal(image.level, 'base')
      assert.equal(image.glError, 0)
      const selected=await page.evaluate(()=>({
        type:dev.stage.post.getRealmAscii().surfaceProjection,genie:dev.genie.symbolsEnabled,
        mode:dev.suite.effects.mode
      }))
      const print=mode==='ascii'||mode==='hybrid'
      assert.deepEqual(selected,{type:false,genie:print,mode},'Default Symbols uses the screen grid in both ASCII and Hybrid')
      assert.ok(image.colors > 16, `${mode} rendered a varied frame`)
      assert.deepEqual([image.scene, image.camera, image.pose], [base.scene, base.camera, base.pose], `${mode} keeps the same scene and camera`)
      await snap(mode)
      await show()
    }
    assert.notEqual(result.frames.standard.hash, result.frames.pixel.hash, '3D Pixel Art changes the fixed world frame')

    // Opt into surface patterns, then return to both non-text looks at
    // exactly the original pose and time. Their drawing buffers must agree.
    await selectMode('ascii')
    const fineSwitch=setting('fineSymbols')
    assert.equal(await fineSwitch.isChecked(),true)
    await activate(fineSwitch.locator('..'))
    const classic=await frame(page)
    assert.notEqual(classic.hash,result.frames.ascii.hash)
    assert.equal(await page.evaluate(()=>dev.stage.post.getRealmAscii().fineSymbols),false)
    await activate(fineSwitch.locator('..'))
    assert.equal((await frame(page)).hash,result.frames.ascii.hash,'Fine symbols round trip exactly')
    await setting('structuralMix').fill('1')
    assert.equal(await fineSwitch.isDisabled(),true)
    const projected=await frame(page)
    assert.notEqual(projected.hash,result.frames.ascii.hash)
    assert.equal(await page.evaluate(()=>dev.stage.post.getRealmAscii().surfaceProjection),true)
    await snap('patterns')
    await setting('structuralMix').fill('0')
    assert.equal((await frame(page)).hash,result.frames.ascii.hash,'Zero restores the exact same screen-grid image')
    for(const mode of ['paper','pixel']){
      await selectMode(mode)
      const again=await frame(page)
      assert.equal(again.hash,result.frames[mode].hash,'No retained Symbols data in '+mode)
    }
    await selectMode('ascii')
    assert.equal((await state()).structuralMix,0,'Switching looks retains the original Symbols endpoint')
    assert.equal(Number(await setting('cell').getAttribute('min')), 5)
    assert.equal(Number(await setting('cell').getAttribute('max')), 9)
    await setting('cell').fill('9')
    await setting('structuralMix').fill('0')
    assert.equal(await setting('structuralMix').isVisible(), true, 'The six-family endpoint retains tuning')
    assert.equal((await state()).structuralMix, 0)
    assert.equal((await enabled()).ascii, true)
    assert.deepEqual(await page.evaluate(() => {
      const {enabled, structuralActive} = window.dev.stage.post.getRealmAscii()
      return {enabled, structuralActive}
    }), {enabled: true, structuralActive: false})
    await setting('structuralMix').fill('.55')
    assert.equal((await state()).structuralMix, .55)
    assert.equal((await state()).cell, 9)
    await activate(panel.locator('[data-material-tuning] summary'))
    const search = panel.locator('[data-material-search]'), picker = panel.locator('[data-material-row]')
    assert.equal(await picker.locator('option').count(), 300)
    await search.fill('shingles')
    assert.match(await picker.locator('option').first().textContent(), /shingles/i)
    await search.fill('')
    await search.press('t')
    assert.equal(await search.inputValue(), 't')
    assert.equal(await page.evaluate(() => window.dev.level), 'base', 'Typing T does not leave Box World')
    if (!touch) {
      await close()
      assert.equal(await launcher.evaluate(button => button.getRootNode().activeElement === button), true, 'Escape returns focus from search')
      await show()
    }
    await search.fill('#300')
    assert.equal(await picker.inputValue(), '299')
    const scale = panel.locator('[data-glyph=scale]'), density = panel.locator('[data-glyph=density]')
    const boundsFor = async row => {
      const limits = glyphLimits(row)
      assert.equal(Number(await scale.getAttribute('min')), limits.min)
      assert.equal(Number(await scale.getAttribute('max')), limits.max)
      assert.equal(Number(await scale.getAttribute('step')), .001)
      assert.equal(Number(await density.getAttribute('min')), limits.minDensity)
      assert.equal(Number(await density.getAttribute('max')), 1)
    }
    const edit = async (row, change) => {
      await search.fill('#' + (row + 1))
      assert.equal(Number(await picker.inputValue()), row)
      await boundsFor(row)
      await scale.fill(String(change.scale))
      await density.fill(String(change.density))
      assert.deepEqual((await state()).glyphOverrides[row], change)
      assert.deepEqual([Number(await scale.inputValue()), Number(await density.inputValue())], [change.scale, change.density])
    }
    await boundsFor(299)
    const defaults = [await scale.inputValue(), await density.inputValue()]
    const broad = {scale: .253, density: .95}
    await edit(299, broad)
    await snap('material')
    await activate(action('reset-glyph'))
    assert.equal((await state()).glyphOverrides[299], undefined)
    assert.deepEqual([await scale.inputValue(), await density.inputValue()], defaults)
    await edit(299, broad)
    const fine = {scale: .136, density: .94}
    await edit(61, fine)
    await search.fill('No matching material anywhere in this catalog')
    assert.equal(await picker.isDisabled(), true)
    await activate(action('reset-glyphs'))
    assert.deepEqual((await state()).glyphOverrides, {})
    const variable = {scale: .25, density: .45}
    await edit(299, broad)
    await edit(80, variable)

    await selectMode('hybrid')
    await search.fill('#42')
    const layer = panel.locator('[data-hybrid-layer]')
    await layer.selectOption('paper')
    assert.equal((await state()).hybridLayers[41], 'paper')
    await layer.selectOption('auto')
    assert.equal((await state()).hybridLayers[41] ?? 'auto', 'auto')
    await selectMode('pixel')
    await setting('pixelHeight').selectOption('360')
    await setting('supersample').selectOption('4')
    await setting('featureStrength').fill('.61')
    await setting('texels').fill('32')
    assert.equal(await setting('celBands').inputValue(), '3')
    await setting('celBands').selectOption('4')
    await setting('pixelPalette').selectOption('64')
    await setting('dither').check()
    const {pixelHeight, supersample, featureStrength, texels, celBands, pixelPalette, dither} = await state()
    result.pixelSettings = {pixelHeight, supersample, featureStrength, texels, celBands, pixelPalette, dither}
    assert.deepEqual(result.pixelSettings, {pixelHeight: 360, supersample: 4, featureStrength: .61, texels: 32, celBands: 4, pixelPalette: '64', dither: true})
    assert.equal((await frame(page)).glError, 0)
    await snap('pixel-tuning')
    const bounds = await panel.evaluate(el => {
      const {left, top, right, bottom} = el.getBoundingClientRect()
      return {left, top, right, bottom, width: innerWidth, height: innerHeight, overflowX: el.scrollWidth - el.clientWidth}
    })
    assert.ok(bounds.left >= 0 && bounds.top >= 0 && bounds.right <= bounds.width && bounds.bottom <= bounds.height && bounds.overflowX <= 1, JSON.stringify(bounds))
    for (const key of gameplaySwitches) await panel.locator(`[data-switch=${key}]`).check()
    await page.reload({waitUntil: 'domcontentloaded', timeout: 180_000})
    await enterBox()
    await show()
    const restored = await state()
    assert.equal(restored.mode, 'pixel')
    assert.equal(await modeButton('pixel').getAttribute('aria-pressed'), 'true')
    for (const [key, value] of Object.entries(result.pixelSettings)) assert.equal(restored[key], value, `${key} survives reload`)
    assert.deepEqual(restored.glyphOverrides, {80: variable, 299: broad})
    assert.equal(restored.structuralMix, .55)
    assert.equal(restored.cell, 9)
    const restoredFlags = await enabled()
    assert.ok(gameplaySwitches.every(key => !restoredFlags[key]), 'Reload only restores rendering preferences')
    await selectMode('ascii')
    if (await panel.locator('[data-material-tuning]').getAttribute('open') === null) await activate(panel.locator('[data-material-tuning] summary'))
    for (const [row, expected] of [[80, variable], [299, broad]]) {
      await search.fill('#' + (row + 1))
      await boundsFor(row)
      assert.deepEqual([Number(await scale.inputValue()), Number(await density.inputValue())], [expected.scale, expected.density])
    }
    await snap('after-reload')
    await activate(action('reset'))
    assert.equal((await state()).mode, 'standard')
    assert.ok(Object.values(await page.evaluate(() => window.dev.suite.enabled)).every(value => !value))
    await close()
    assert.equal(await page.evaluate(() => window.effectsCameraRequests), 0)
    assert.deepEqual(result.errors, [])
    result.status = 'PASS'
  } catch (error) {
    result.status = 'FAIL'
    result.failure = error.message
    await snap('failure').catch(() => {})
    throw error
  } finally {
    await page.close()
  }
}

const report = {url: target.href, cases: {}}
const failures = []
try {
  await mkdir(output, {recursive: true})
  for (const name of names) {
    const result = report.cases[name] = {}
    await exercise(name, result).catch(error => failures.push(new Error(`${name}: ${error.message}`, {cause: error})))
    console.log(`${name}: ${result.status || 'FAIL'}`)
  }
  await writeFile(join(output, 'effects-modes.json'), JSON.stringify(report, null, 2) + '\n')
  if (failures.length) throw new AggregateError(failures, `Effects browser checks failed. Evidence: ${output}`)
  console.log(`Effects evidence: ${output}`)
} finally {
  await browser.close()
}
