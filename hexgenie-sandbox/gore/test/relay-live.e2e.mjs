import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {randomUUID} from 'node:crypto'
import {access, copyFile, mkdir, readFile, realpath, writeFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {basename, dirname, join, resolve} from 'node:path'
import {chromium} from 'playwright'
import {protectRoom} from '../../../client/test/protect-room.mjs'

const packageRoot = resolve(import.meta.dirname, '..')
const target = new URL('http://127.0.0.1:18876/?sandbox=1#dev')
const descriptor = resolve(packageRoot, '../../artifacts/multiscale-tests/relay-preview/telemetry_session.json')
const editor = process.env.GORE_RELAY_UNITY_EDITOR || 'C:/Users/ianmy/Unity/Hub/Editor/6000.6.8f1/Editor/Unity.exe'
const version = '6000.6.8f1'
const output = join(packageRoot, 'artifacts/relay-live', new Date().toISOString().replace(/[:.]/g, '-'))
const editorProof = join(output, 'editor.json')
const proof = {pass: false, port: 18876, browserErrors: 0, browser: {}, editor: null}
const startedAt = Date.now()

async function isolatedProject() {
  const temp = await realpath(tmpdir())
  const localPackage = (await realpath(join(packageRoot, 'unity'))).replaceAll('\\', '/')
  const existing = process.env.GORE_RELAY_UNITY_PROJECT
  const project = existing ? await realpath(existing) : join(temp, `TrollOS-Gore-${randomUUID().replaceAll('-', '')}`)
  assert.equal(dirname(project), temp)
  assert.match(basename(project), /^TrollOS-Gore-[a-f0-9]{32}$/)
  const manifest = join(project, 'Packages/manifest.json')
  const settings = join(project, 'ProjectSettings/ProjectVersion.txt')
  if (existing) {
    const {dependencies} = JSON.parse(await readFile(manifest, 'utf8'))
    assert.ok(dependencies['com.trollos.gore']?.replaceAll('\\', '/') === `file:${localPackage}`)
    assert.ok((await readFile(settings, 'utf8')).includes(`m_EditorVersion: ${version}`))
  } else {
    await mkdir(dirname(manifest), {recursive: true})
    await mkdir(dirname(settings), {recursive: true})
    await writeFile(manifest, JSON.stringify({dependencies: {
      'com.unity.render-pipelines.universal': '17.6.0',
      'com.trollos.gore': `file:${localPackage}`,
      'com.unity.modules.physics': '1.0.0',
      'com.unity.modules.particlesystem': '1.0.0'
    }}, null, 2))
    await writeFile(settings, `m_EditorVersion: ${version}\n`)
  }
  const fixture = join(project, 'Assets/Editor/LiveGoreRelay.cs')
  await mkdir(dirname(fixture), {recursive: true})
  await copyFile(join(import.meta.dirname, 'unity/LiveGoreRelay.cs'), fixture)
  return project
}

function launchEditor(project) {
  const args = ['-batchmode', '-nographics', '-projectPath', project, '-logFile', join(project, 'relay-editor.log'),
    '-executeMethod', 'TrollOS.Gore.Tests.LiveGoreRelay.Run']
  const child = spawn(editor, args, {
    windowsHide: true,
    stdio: 'ignore',
    env: {...process.env, TROLL_GORE_RELAY_DESCRIPTOR: descriptor, TROLL_GORE_RELAY_EDITOR_PROOF: editorProof}
  })
  const done = new Promise(resolve => {
    child.once('exit', (code, signal) => resolve({code, signal}))
    child.once('error', error => resolve({failureKind: error.name}))
  })
  return {child, done}
}

async function pixels(page, baseline = false) {
  return page.evaluate(baseline => {
    const {stage} = dev
    const gl = stage.renderer.getContext()
    stage.draw()
    const width = gl.drawingBufferWidth
    const height = gl.drawingBufferHeight
    const rgba = new Uint8Array(4 * width * height)
    gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, rgba)
    if (baseline) window.relayBaseline = rgba
    const previous = window.relayBaseline
    const isRed = (r, g, b) => r > 40 && r > g * 1.8 && r > b * 1.55
    let red = 0
    let newRed = 0
    let floorWhite = 0
    for (let i = 0; i < rgba.length; i += 4) {
      const r = rgba[i], g = rgba[i + 1], b = rgba[i + 2]
      if (isRed(r, g, b)) {
        red++
        if (!isRed(previous[i], previous[i + 1], previous[i + 2])) newRed++
      }
      if (i < width * height * 1.44 && Math.min(r, g, b) > 210) floorWhite++
    }
    return {red, newRed, floorWhite, width, height, glError: gl.getError()}
  }, baseline)
}

async function timed(wait, milliseconds) {
  let timer
  try {
    return await Promise.race([wait, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('Fixture timed out')), milliseconds)
    })])
  } finally { clearTimeout(timer) }
}

async function waitForEditor(run) {
  const stop = Date.now() + 180_000
  let stopped = false
  void run.done.then(() => { stopped = true })
  while (Date.now() < stop && !stopped) {
    try {
      await access(join(output, 'editor-ready'))
      return
    } catch { await new Promise(resolve => setTimeout(resolve, 50)) }
  }
  throw new Error('Editor did not reach the subscription barrier')
}

let browser
let editorRun
let phase = 'setup'
await mkdir(output, {recursive: true})
try {
  const project = await isolatedProject()
  phase = 'browser boot'
  browser = await chromium.launch({channel: 'chrome', args: ['--use-angle=d3d11', '--ignore-gpu-blocklist',
    '--disable-background-networking', '--disable-extensions']})
  const page = await browser.newPage({viewport: {width: 1152, height: 720}, reducedMotion: 'reduce'})
  await protectRoom(page, target)
  await page.route('**/*', async route => {
    const request = new URL(route.request().url())
    if (request.origin === target.origin || ['data:', 'blob:'].includes(request.protocol)) await route.continue()
    else await route.abort()
  })
  // Keep proof and process output free of authentication data from browser errors or requests.
  page.on('pageerror', () => { proof.browserErrors++ })
  await page.addInitScript(() => {
    const Socket = window.WebSocket
    window.WebSocket = new Proxy(Socket, {construct(target, args, newTarget) {
      const destination = new URL(args[0], location.href)
      if (destination.origin !== 'ws://127.0.0.1:18876') throw new Error('Socket unavailable to this fixture')
      return Reflect.construct(target, args, newTarget)
    }})
    window.cameraRequests = 0
    if (navigator.mediaDevices) Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {value: async () => {
      cameraRequests++
      throw new Error('Camera unavailable to this fixture')
    }})
  })
  const status = () => page.evaluate(() => {
    const {active, registered, received, emitted, fluidTargets, feedback} = dev.gore.status
    return {active, registered, received, emitted, fluidTargets, feedback, cameraRequests}
  })
  page.setDefaultTimeout(75_000)
  await page.goto(target.href, {waitUntil: 'domcontentloaded', timeout: 180_000})
  await page.waitForFunction(() => window.ready || window.failed, null, {timeout: 150_000})
  await page.waitForFunction(() => window.dev?.level === 'base' && dev.stage.post.look.uWarp.value < .001)
  await page.keyboard.press('F7')
  await page.locator('#fx-panel [data-mode=standard]').click()
  await page.keyboard.press('Escape')

  phase = 'browser subscription'
  proof.browser.cold = await page.evaluate(() => ({active: dev.gore.active, socket: dev.link.gore.readyState}))
  assert.deepEqual(proof.browser.cold, {active: false, socket: 3})

  phase = 'editor subscription'
  proof.browser.editorLaunchedAt = Date.now()
  editorRun = launchEditor(project)
  await waitForEditor(editorRun)

  phase = 'browser subscription'
  await page.evaluate(() => dev.gore.action('spawn'))
  await page.waitForFunction(() => !dev.gore.status.busy && dev.gore.active && dev.gore.status.registered === 1)
  await page.waitForFunction(() => dev.link.gore.readyState === 1)
  proof.browser.subscribedAt = Date.now()
  assert.equal((await status()).received, 0)
  // Keep the real play scene running through a first-impact idle interval.
  await new Promise(resolve => setTimeout(resolve, 10_000))
  proof.browser.idleMs = Date.now() - proof.browser.subscribedAt
  assert.ok(proof.browser.idleMs > 9_000)

  phase = 'editor live send and browser readback'
  await page.evaluate(() => {
    dev.stage.pause()
    dev.stage.camera.updateMatrixWorld(true)
  })
  await page.screenshot({path: join(output, 'before.png')})
  proof.browser.before = await pixels(page, true)
  proof.browser.beforeAt = Date.now()
  proof.browser.baseline = await status()
  assert.equal(proof.browser.baseline.received, 0)
  assert.equal(proof.browser.baseline.emitted, 0)
  await writeFile(join(output, 'browser-ready'), 'captured')
  await Promise.race([
    page.waitForFunction(() => dev.gore.status.received > 0, null, {timeout: 15_000}),
    editorRun.done.then(() => { throw new Error('Editor stopped before Box World received the splatter') })
  ])
  proof.browser.receivedAt = Date.now()
  proof.browser.incoming = await status()
  assert.equal(proof.browser.incoming.received, 1)
  assert.equal(proof.browser.incoming.emitted, 0)
  await page.evaluate(() => { for (let i = 0; i < 6; i++) dev.gore.update(1 / 60) })
  proof.browser.after = await pixels(page)
  await page.screenshot({path: join(output, 'after.png')})
  proof.browser.redPixelIncrease = proof.browser.after.red - proof.browser.before.red

  phase = 'browser send and editor acknowledgment'
  proof.browser.returnRequestedAt = Date.now()
  await page.evaluate(() => dev.gore.action('splatter'))
  await page.waitForFunction(() => dev.gore.status.emitted > 0)
  proof.browser.outgoing = await status()
  assert.equal(proof.browser.outgoing.emitted, 1)
  assert.equal(proof.browser.outgoing.received, 1)
  assert.equal(proof.browser.outgoing.cameraRequests, 0)
  const exit = await timed(editorRun.done, 50_000)
  proof.editor = JSON.parse(await readFile(editorProof, 'utf8'))
  assert.equal(exit.code, 0)
  assert.equal(proof.editor.pass, true)
  assert.equal(proof.editor.subscriptionAck, true)
  assert.equal(proof.editor.echoCount, 0)
  assert.ok(proof.editor.sentBytes > 0)
  assert.equal(proof.editor.receivedSource, 'troll_os')
  assert.equal(proof.editor.receivedType, 'splatter')
  assert.ok(proof.browser.beforeAt <= proof.editor.sentAt && proof.editor.sentAt <= proof.browser.receivedAt)
  assert.ok(proof.browser.returnRequestedAt <= proof.editor.returnedAt)
  proof.browser.editorToBrowserMs = proof.browser.receivedAt - proof.editor.sentAt
  proof.browser.browserToEditorMs = proof.editor.returnedAt - proof.browser.returnRequestedAt

  phase = 'WebGL proof'
  const {after, before} = proof.browser
  assert.equal(before.glError, 0)
  assert.equal(after.glError, 0)
  assert.ok(after.floorWhite < after.width * after.height * .08)
  assert.ok(proof.browser.redPixelIncrease > 100)
  assert.ok(after.newRed > 100)
  proof.pass = true
} catch (failure) {
  proof.failure = {phase, kind: failure.name}
  process.exitCode = 1
} finally {
  if (editorRun && editorRun.child.exitCode === null && editorRun.child.signalCode === null) editorRun.child.kill()
  if (browser) await browser.close()
  if (!proof.editor) {
    try { proof.editor = JSON.parse(await readFile(editorProof, 'utf8')) } catch { /* Editor receipt unavailable. */ }
  }
  proof.totalMs = Date.now() - startedAt
  await writeFile(join(output, 'proof.json'), JSON.stringify(proof, null, 2))
  console.log(proof.pass ? `Unity and Box World live relay passed. Proof: ${output}` :
    `Live relay failed during ${proof.failure?.phase}. Proof: ${output}`)
}
