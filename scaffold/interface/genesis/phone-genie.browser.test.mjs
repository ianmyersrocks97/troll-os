// Playwright phone-viewport (390x844) verification for PhoneGenie.local.html offline AND live Coordinator.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {mkdirSync} from 'node:fs'
import {pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const phonePath = resolve(import.meta.dirname, 'PhoneGenie.local.html')
const phoneUrl = pathToFileURL(phonePath).href
const shotsDir = 'D:/outputs/fp25d-phone-1226'
let browser

before(async () => {
  mkdirSync(shotsDir, {recursive: true})
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('PhoneGenie.local.html: single-Genie queue, approval, STOP, 390x844 touch layout offline', async t => {
  const ctx = await browser.newContext({
    offline: true, serviceWorkers: 'block',
    viewport: {width: 390, height: 844},
    hasTouch: true, isMobile: true,
  })
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  await p.route('**/*', r => {
    const u = r.request().url()
    if (u === phoneUrl || /^(blob:|data:)/.test(u)) return r.continue()
    errors.push('Unexpected request: ' + u)
    return r.abort()
  })

  await p.goto(phoneUrl)
  await p.waitForSelector('#app[data-ready="true"]')
  await p.waitForTimeout(250)

  // Check no horizontal overflow (including clipped grid tracks!), canvas centered, non-blank pixels, and touch targets >= 44px
  const layout = await p.evaluate(() => {
    const appRect = document.getElementById('app').getBoundingClientRect()
    const cv = document.getElementById('genie-canvas')
    const cr = cv.getBoundingClientRect()
    const px = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data
    let lit = 0
    for (let i = 3; i < px.length; i += 4) if (px[i] > 20) lit++
    const headerRect = document.querySelector('header').getBoundingClientRect()
    const dockRect = document.getElementById('dock').getBoundingClientRect()
    const btns = [...document.querySelectorAll('header button, #prompt button')].map(b => b.getBoundingClientRect().height)
    return {
      appW: appRect.width,
      headerRight: headerRect.right,
      dockRight: dockRect.right,
      canvasLeft: cr.left,
      canvasRight: cr.right,
      litPixels: lit,
      minBtnH: Math.min(...btns),
    }
  })
  assert.ok(layout.appW <= 390.5, `app wider than 390px: ${layout.appW}`)
  assert.ok(layout.headerRight <= 390.5, `header overflows 390px: ${layout.headerRight}`)
  assert.ok(layout.dockRight <= 390.5, `dock overflows 390px: ${layout.dockRight}`)
  assert.ok(layout.canvasLeft >= 0 && layout.canvasRight <= 390.5, `genie canvas clipped: [${layout.canvasLeft}, ${layout.canvasRight}]`)
  assert.ok(layout.litPixels > 50, `genie canvas appears blank (${layout.litPixels} lit px)`)
  assert.ok(layout.minBtnH >= 44, `touch buttons must be >= 44px, got ${layout.minBtnH}`)
  await p.screenshot({path: `${shotsDir}/phone-idle.png`})

  // Send first task -> becomes active (tool-lens)
  await p.fill('#cmd-input', 'Inspect photo crop')
  await p.click('#btn-send')
  await p.waitForTimeout(250)
  assert.equal(await p.textContent('#form-pill'), 'tool-lens')
  assert.equal(await p.textContent('#queue-pill'), '0 waiting on PC')
  await p.screenshot({path: `${shotsDir}/phone-active-lens.png`})

  // Send second gated task -> queued on PC (single Genie stays on tool-lens)
  await p.fill('#cmd-input', 'Delete old drafts')
  await p.click('#btn-send')
  await p.waitForTimeout(200)
  assert.equal(await p.textContent('#form-pill'), 'tool-lens')
  assert.equal(await p.textContent('#queue-pill'), '1 waiting on PC')

  // Complete first task -> promotes second gated task to Needs Approval (tool-orb)
  await p.click('#card-actions button.primary')
  await p.waitForTimeout(250)
  assert.equal(await p.textContent('#form-pill'), 'tool-orb')
  assert.equal(await p.textContent('#context-title'), 'NEEDS APPROVAL')
  assert.equal(await p.textContent('#queue-pill'), '0 waiting on PC')
  await p.screenshot({path: `${shotsDir}/phone-approval-orb.png`})

  // STOP button latches tool-shield and offline mode shows Clear STOP & Resume button [L2]
  await p.click('#btn-stop')
  await p.waitForTimeout(200)
  assert.equal(await p.textContent('#form-pill'), 'tool-shield')
  assert.equal(await p.textContent('#conn-pill'), 'STOPPED')
  assert.equal(await p.textContent('#context-title'), 'OFFLINE STOP')
  await p.screenshot({path: `${shotsDir}/phone-stopped.png`})
  await p.click('#card-actions button.primary')
  await p.waitForTimeout(150)
  assert.equal(await p.textContent('#conn-pill'), 'Offline Demo', 'offline Clear STOP & Resume must clear STOP')

  // Offline Mic MUST NEVER invoke SpeechRecognition
  const micRes = await p.evaluate(() => {
    let called = false
    globalThis.SpeechRecognition = class { constructor() { called = true; throw new Error('Must not call cloud STT!') } }
    document.getElementById('btn-mic').click()
    return {called, sub: document.getElementById('sub').textContent}
  })
  assert.equal(micRes.called, false, 'offline mode must never instantiate SpeechRecognition')
  assert.match(micRes.sub, /cloud speech disabled/i)

  // Verify split refusal on single-body Genie bus
  const splitRes = await p.evaluate(() => globalThis.phoneGenie.bus.emit({type: 'split', value: 3}, 'device'))
  assert.equal(splitRes.ok, false)
  assert.equal(splitRes.reason, 'One body at this tier.')
})

test('PhoneGenie.local.html: Android async bridge states (Unpaired, Paired, Revoked, Disconnected), no fake progress, stable clock', async t => {
  const ctx = await browser.newContext({
    offline: true, serviceWorkers: 'block',
    viewport: {width: 390, height: 844},
    hasTouch: true, isMobile: true,
  })
  const p = await ctx.newPage()
  const errors = []
  t.after(async () => { await ctx.close(); assert.deepEqual(errors, []) })
  p.on('pageerror', e => errors.push(e.message))
  p.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })

  await p.addInitScript(() => {
    let mode = 'unpaired'
    const held = {}
    globalThis.__setMockMode = m => { mode = m }
    globalThis.__resolveHeld = (key, resp) => {
      const id = held[key]
      if (id) globalThis.__genieBridgeResolve?.(id, JSON.stringify(resp))
    }
    globalThis.GenieAndroid = {
      getConfig: () => JSON.stringify({ok: true, paired: false, device_id: '', hardware_tested: false}),
      callAsync(reqId, op, _payload) {
        if (op === 'getState' && mode === 'hold_poll') { held.poll = reqId; return }
        setTimeout(() => {
          let resp
          if (op === 'unpair') { mode = 'unpaired'; resp = {ok: true, status: 'unpaired', paired: false} }
          else if (op === 'pair' && mode === 'expired') resp = {ok: false, status: 'unpaired', error_code: 'pairing_expired', error: 'pairing_secret expired'}
          else if (mode === 'forbidden') resp = {ok: false, status: 'forbidden', error_code: 'guest_mode', http_code: 403, error: 'guest mode'}
          else if (mode === 'revoked') resp = {ok: false, status: 'revoked', error_code: 'device_revoked', http_code: 403, error: 'device revoked'}
          else if (mode === 'disconnected') resp = {ok: false, status: 'disconnected', error_code: 'network_error', error: 'offline'}
          else if (mode === 'paired') resp = {
            ok: true, single_body: true, active_form: 'tool-desk', tool_form: 'desk', queue_depth: 0, stop_latched: false,
            active_task: {task_id: 't1', effect_id: 'e1', revision: 1, text: 'Draft report', tool_form: 'desk', active_form: 'tool-desk', state: 'active', progress: null},
          }
          else resp = {ok: false, status: 'unpaired', error_code: 'unpaired', error: 'Not paired'}
          globalThis.__genieBridgeResolve?.(reqId, JSON.stringify(resp))
        }, 10)
      },
    }
  })

  await p.goto(phoneUrl)
  await p.waitForSelector('#app[data-ready="true"]')
  await p.waitForTimeout(100)
  assert.equal(await p.textContent('#conn-pill'), 'Unpaired', 'must never claim PC Paired when unpaired')

  // Expired bundle clears textarea
  await p.click('#btn-pair')
  await p.evaluate(() => globalThis.__setMockMode('expired'))
  await p.fill('#pair-input', '{"base_url":"https://192.168.1.10:8843"}')
  await p.click('#btn-pair-go')
  await p.waitForTimeout(100)
  assert.equal(await p.inputValue('#pair-input'), '', 'expired bundle text must be cleared')
  await p.click('#btn-pair-cancel')

  // Pair via UI modal so transport transitions cleanly from Unpaired -> PC Paired
  await p.evaluate(() => globalThis.__setMockMode('paired'))
  await p.click('#btn-pair')
  await p.fill('#pair-input', '{"base_url":"https://192.168.1.10:8843","cert_sha256":"' + 'a'.repeat(64) + '","challenge_id":"c","nonce":"n","pairing_secret":"s"}')
  await p.click('#btn-pair-go')
  await p.waitForTimeout(120)
  await p.click('#btn-pair-cancel')
  assert.equal(await p.textContent('#conn-pill'), 'PC Paired')
  assert.equal(await p.getAttribute('#progress-wrap', 'hidden'), '', 'progress bar must stay hidden when progress is null')
  const starts1 = await p.evaluate(() => globalThis.phoneGenie.clockStarts)
  await p.evaluate(() => globalThis.phoneGenie.refresh())
  await p.waitForTimeout(80)
  assert.equal(await p.evaluate(() => globalThis.phoneGenie.clockStarts), starts1, 'unchanged poll must not restart animation clock')

  // Forbidden (non-revocation 403), Revoked, and Disconnected pills [M3]
  await p.evaluate(() => { globalThis.__setMockMode('forbidden'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Forbidden')
  await p.evaluate(() => { globalThis.__setMockMode('revoked'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Revoked')
  await p.evaluate(() => { globalThis.__setMockMode('disconnected'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Disconnected')

  // Late poll response arriving AFTER unpair() MUST NOT revert Unpaired back to PC Paired [H5]
  await p.evaluate(() => {
    globalThis.__setMockMode('hold_poll')
    globalThis.phoneGenie.refresh()
  })
  await p.click('#btn-pair')
  await p.click('#btn-pair-reset')
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Unpaired')
  await p.evaluate(() => {
    globalThis.__resolveHeld('poll', {ok: true, single_body: true, active_form: 'tool-desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 'old', effect_id: 'e', revision: 1, text: 'STALE', tool_form: 'desk', active_form: 'tool-desk', state: 'active'}})
  })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Unpaired', 'stale poll must never restore PC Paired after unpair')
  assert.notEqual(await p.textContent('#caption'), 'STALE', 'stale poll must never overwrite cleared UI')
})
