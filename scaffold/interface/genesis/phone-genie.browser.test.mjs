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

  // STOP button latches tool-shield and offline mode shows Clear STOP & Resume button [L2/M4]
  await p.fill('#cmd-input', 'Draft summary note')
  await p.click('#btn-send')
  await p.waitForTimeout(150)
  await p.click('#btn-stop')
  await p.waitForTimeout(200)
  assert.equal(await p.textContent('#form-pill'), 'tool-shield')
  assert.equal(await p.textContent('#conn-pill'), 'STOPPED')
  assert.equal(await p.textContent('#context-title'), 'OFFLINE STOP')
  await p.screenshot({path: `${shotsDir}/phone-stopped.png`})
  await p.click('#card-actions button.primary')
  await p.waitForTimeout(150)
  assert.equal(await p.textContent('#conn-pill'), 'Offline Demo', 'offline Clear STOP & Resume must clear STOP')
  const resumed = await p.evaluate(() => ({active: globalThis.phoneGenie.state?.active_task?.text, q: globalThis.phoneGenie.state?.queue_depth}))
  assert.equal(resumed.active, 'Draft summary note', 'offline resume() must return post-promotion active task immediately')
  assert.equal(resumed.q, 0, 'offline resume() must decrement queue_depth immediately')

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
    const heldByOp = {pair: [], unpair: [], stop: [], sendCommand: [], approve: [], resume: [], getState: []}
    globalThis.__setMockMode = m => { mode = m }
    globalThis.__heldByOp = heldByOp
    globalThis.__resolveId = (id, resp) => globalThis.__genieBridgeResolve?.(id, JSON.stringify(resp))
    globalThis.__resolveHeld = (key, resp) => {
      const id = held[key]
      if (id) globalThis.__genieBridgeResolve?.(id, JSON.stringify(resp))
    }
    globalThis.GenieAndroid = {
      getConfig: () => JSON.stringify({ok: true, paired: false, device_id: '', hardware_tested: false}),
      callAsync(reqId, op, _payload) {
        if (mode === 'manual') { (heldByOp[op] ||= []).push(reqId); return }
        if (op === 'getState' && mode === 'hold_poll') { held.poll = reqId; return }
        setTimeout(() => {
          let resp
          if (op === 'unpair') { mode = 'unpaired'; resp = {ok: true, status: 'unpaired', paired: false} }
          else if (op === 'pair' && mode === 'expired') resp = {ok: false, status: 'unpaired', error_code: 'pairing_expired', error: 'pairing_secret expired'}
          else if (mode === 'forbidden') resp = {ok: false, status: 'forbidden', error_code: 'unknown_policy', http_code: 403, error: 'forbidden'}
          else if (mode === 'logical_409') resp = {ok: false, status: 'paired', error_code: 'stale_revision', http_code: 409, error: 'stale revision'}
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

  // Forbidden (unrecognized 403), logical 409 (stays PC Paired), Revoked, and Disconnected pills [M3/M5]
  await p.evaluate(() => { globalThis.__setMockMode('forbidden'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Forbidden')
  await p.evaluate(() => { globalThis.__setMockMode('paired'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  await p.evaluate(() => { globalThis.__setMockMode('logical_409'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'PC Paired', 'logical 409 must not report Disconnected')
  await p.evaluate(() => { globalThis.__setMockMode('revoked'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Revoked')
  await p.evaluate(() => { globalThis.__setMockMode('disconnected'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'Disconnected')

  // Overlapping STOP + poll AND typed STOP + poll fencing [H5]
  await p.evaluate(() => { globalThis.__setMockMode('paired'); return globalThis.phoneGenie.refresh() })
  await p.waitForTimeout(80)
  await p.evaluate(() => {
    globalThis.__setMockMode('manual')
    globalThis.__heldByOp.stop = []
    globalThis.__heldByOp.getState = []
    globalThis.__heldByOp.sendCommand = []
  })
  await p.click('#btn-stop')
  await p.evaluate(() => { globalThis.phoneGenie.refresh() }) // skipped while STOP in flight
  await p.evaluate(() => {
    const sid = globalThis.__heldByOp.stop.shift()
    globalThis.__resolveId(sid, {ok: true, single_body: true, active_form: 'tool-shield', queue_depth: 0, stop_latched: true, active_task: null})
  })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'STOPPED')
  assert.equal(await p.textContent('#form-pill'), 'tool-shield')

  // Typed STOP supersedes in-flight pre-STOP poll [H5]
  await p.evaluate(() => {
    globalThis.__heldByOp.getState = []
    globalThis.__heldByOp.sendCommand = []
    globalThis.phoneGenie.refresh()
    globalThis.phoneGenie.sendText('STOP')
  })
  await p.evaluate(() => {
    const cmdId = globalThis.__heldByOp.sendCommand.shift()
    globalThis.__resolveId(cmdId, {ok: true, single_body: true, disposition: 'stopped', active_form: 'tool-shield', queue_depth: 0, stop_latched: true, active_task: null})
    const stalePollId = globalThis.__heldByOp.getState.shift()
    if (stalePollId) globalThis.__resolveId(stalePollId, {ok: true, single_body: true, active_form: 'tool-desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 'old', effect_id: 'e', revision: 1, text: 'STALE_POLL', tool_form: 'desk', active_form: 'tool-desk', state: 'active'}})
  })
  await p.waitForTimeout(80)
  assert.equal(await p.textContent('#conn-pill'), 'STOPPED', 'old poll must never overwrite typed STOP')
  assert.notEqual(await p.textContent('#caption'), 'STALE_POLL')

  // Delayed mutations (sendCommand, approve, resume) started BEFORE STOP must ALL be rejected as stale [P1-1]
  const mutChecks = await p.evaluate(async () => {
    const staleResp = label => ({ok: true, single_body: true, active_form: 'tool-desk', tool_form: 'desk', queue_depth: 0, stop_latched: false, active_task: {task_id: label, effect_id: 'e', revision: 1, text: label, tool_form: 'desk', active_form: 'tool-desk', state: 'active'}})
    const results = {}
    for (const op of ['sendCommand', 'resume', 'approve']) {
      globalThis.__heldByOp[op] = []
      globalThis.__heldByOp.stop = []
      globalThis.__heldByOp.getState = []
      if (op === 'sendCommand') {
        globalThis.phoneGenie.sendText('Draft after stop')
      } else if (op === 'resume') {
        globalThis.phoneGenie.resumeQueue()
      } else {
        const pr = globalThis.phoneGenie.refresh()
        globalThis.__resolveId(globalThis.__heldByOp.getState.shift(), {ok: true, single_body: true, active_form: 'tool-orb', tool_form: 'desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 't-dom', effect_id: 'e1', revision: 1, text: 'Approve me', tool_form: 'desk', active_form: 'tool-orb', state: 'waiting_approval'}})
        await pr
        document.querySelector('#card-actions button.primary').click()
      }
      const oldId = globalThis.__heldByOp[op].shift()
      document.getElementById('btn-stop').click()
      const stopId = globalThis.__heldByOp.stop.shift()
      globalThis.__resolveId(stopId, {ok: true, single_body: true, disposition: 'stopped', active_form: 'tool-shield', queue_depth: 0, stop_latched: true, active_task: null})
      const label = 'STALE_' + op.toUpperCase()
      if (oldId) globalThis.__resolveId(oldId, staleResp(label))
      await new Promise(r => setTimeout(r, 25))
      results[op] = {
        pill: document.getElementById('conn-pill').textContent,
        form: document.getElementById('form-pill').textContent,
        cap: document.getElementById('caption').textContent,
        hadOldId: Boolean(oldId),
      }
    }
    return results
  })
  for (const op of ['sendCommand', 'resume', 'approve']) {
    assert.equal(mutChecks[op].hadOldId, true, `${op} must have been issued`)
    assert.equal(mutChecks[op].pill, 'STOPPED', `delayed ${op} must never overwrite STOPPED`)
    assert.equal(mutChecks[op].form, 'tool-shield', `delayed ${op} must keep tool-shield`)
    assert.notEqual(mutChecks[op].cap, 'STALE_' + op.toUpperCase())
  }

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

  // Concurrent pair() + pair()-then-unpair() fencing [H6]
  const pairRace = await p.evaluate(async () => {
    globalThis.__setMockMode('manual')
    globalThis.__heldByOp.pair = []
    globalThis.__heldByOp.unpair = []
    const b1 = '{"base_url":"https://192.168.1.10:8843","cert_sha256":"' + 'b'.repeat(64) + '","challenge_id":"c1","nonce":"n1","pairing_secret":"s1"}'
    const b2 = '{"base_url":"https://192.168.1.10:8843","cert_sha256":"' + 'b'.repeat(64) + '","challenge_id":"c2","nonce":"n2","pairing_secret":"s2"}'
    document.getElementById('pair-input').value = b1
    document.getElementById('btn-pair-go').click()
    document.getElementById('pair-input').value = b2
    document.getElementById('btn-pair-go').click()
    const [p1, p2] = globalThis.__heldByOp.pair
    globalThis.__resolveId(p2, {ok: true, status: 'paired', device: {device_id: 'new-dev'}})
    globalThis.__resolveId(p1, {ok: true, status: 'paired', device: {device_id: 'old-dev'}})
    await new Promise(r => setTimeout(r, 40))
    const afterConcurrent = globalThis.phoneGenie.connStatus

    // Now start pair() then immediately unpair(); late pair() resolution must stay Unpaired
    globalThis.__heldByOp.pair = []
    document.getElementById('pair-input').value = '{"base_url":"https://192.168.1.10:8843","cert_sha256":"' + 'b'.repeat(64) + '","challenge_id":"c3","nonce":"n3","pairing_secret":"s3"}'
    document.getElementById('btn-pair-go').click()
    document.getElementById('btn-pair-reset').click()
    const uId = globalThis.__heldByOp.unpair.shift()
    const latePairId = globalThis.__heldByOp.pair.shift()
    globalThis.__resolveId(uId, {ok: true, status: 'unpaired', paired: false})
    globalThis.__resolveId(latePairId, {ok: true, status: 'paired', device: {device_id: 'zombie-dev'}})
    await new Promise(r => setTimeout(r, 40))
    return {afterConcurrent, afterUnpair: globalThis.phoneGenie.connStatus}
  })
  assert.equal(pairRace.afterConcurrent, 'paired')
  assert.equal(pairRace.afterUnpair, 'unpaired', 'in-flight pair completing after unpair must never restore PC Paired')

  // P1-C: Overlapping mutation during STOP is rejected, and delayed pre-STOP resume after 503 incomplete_stop is fenced
  const failStopFence = await p.evaluate(async () => {
    globalThis.__setMockMode('manual')
    globalThis.__heldByOp.pair = []
    globalThis.__heldByOp.resume = []
    globalThis.__heldByOp.sendCommand = []
    globalThis.__heldByOp.stop = []
    document.getElementById('pair-input').value = '{"base_url":"https://192.168.1.10:8843","cert_sha256":"' + 'c'.repeat(64) + '","challenge_id":"c4","nonce":"n4","pairing_secret":"s4"}'
    document.getElementById('btn-pair-go').click()
    globalThis.__resolveId(globalThis.__heldByOp.pair.shift(), {ok: true, status: 'paired', device: {device_id: 'dev-c'}})
    await new Promise(r => setTimeout(r, 20))
    // 1) Start resume BEFORE STOP, then start STOP, attempt overlapping resume & sendCommand, settle STOP with 503
    globalThis.phoneGenie.resumeQueue()
    const preStopResId = globalThis.__heldByOp.resume.shift()
    document.getElementById('btn-stop').click()
    const stopId = globalThis.__heldByOp.stop.shift()
    globalThis.phoneGenie.resumeQueue()
    globalThis.phoneGenie.sendText('Overlap during stop')
    const overlapResCount = globalThis.__heldByOp.resume.length
    const overlapCmdCount = globalThis.__heldByOp.sendCommand.length
    globalThis.__resolveId(stopId, {ok: false, status: 'disconnected', error_code: 'incomplete_stop', http_code: 503, error: 'incomplete stop'})
    if (preStopResId) globalThis.__resolveId(preStopResId, {ok: true, single_body: true, active_form: 'tool-desk', tool_form: 'desk', queue_depth: 0, stop_latched: false, active_task: {task_id: 'r5a', effect_id: 'e5a', revision: 1, text: 'STALE_ANDROID_FAIL_STOP', tool_form: 'desk', active_form: 'tool-desk', state: 'active'}})
    await new Promise(r => setTimeout(r, 40))
    return {
      overlapResCount,
      overlapCmdCount,
      pill: document.getElementById('conn-pill').textContent,
      cap: document.getElementById('caption').textContent,
    }
  })
  assert.equal(failStopFence.overlapResCount, 0, 'overlapping resume during STOP must be rejected before bridge call')
  assert.equal(failStopFence.overlapCmdCount, 0, 'overlapping sendCommand during STOP must be rejected before bridge call')
  assert.equal(failStopFence.pill, 'Disconnected', 'delayed resume after 503 incomplete_stop must not restore PC Paired')
  assert.notEqual(failStopFence.cap, 'STALE_ANDROID_FAIL_STOP')

  // P1-4: JS Android transport must NOT forward ordinary commands while pair() is unresolved
  const pairInFlightCheck = await p.evaluate(async () => {
    globalThis.__heldByOp.pair = []
    globalThis.__heldByOp.sendCommand = []
    document.getElementById('pair-input').value = '{"base_url":"https://192.168.1.10:8843","cert_sha256":"' + 'd'.repeat(64) + '","challenge_id":"c5","nonce":"n5","pairing_secret":"s5"}'
    document.getElementById('btn-pair-go').click()
    await globalThis.phoneGenie.sendText('Blocked during pair')
    const sentDuringPair = globalThis.__heldByOp.sendCommand.length
    globalThis.__resolveId(globalThis.__heldByOp.pair.shift(), {ok: true, status: 'paired', device: {device_id: 'dev-d'}})
    await new Promise(r => setTimeout(r, 20))
    return {sentDuringPair}
  })
  assert.equal(pairInFlightCheck.sentDuringPair, 0, 'command during unresolved pair must not reach native bridge')

  // P2-1: Async & contradictory/nested STOP payloads + {ok:false} without status must reject and set Disconnected
  const badStopChecks = await p.evaluate(async () => {
    const tryBadStop = async payload => {
      globalThis.__heldByOp.stop = []
      document.getElementById('btn-stop').click()
      globalThis.__resolveId(globalThis.__heldByOp.stop.shift(), payload)
      await new Promise(r => setTimeout(r, 20))
      return globalThis.phoneGenie.connStatus
    }
    const afterContradictory = await tryBadStop({ok: true, stop_latched: false, disposition: 'stopped', incomplete: true})
    const afterNestedErr = await tryBadStop({ok: true, stop_latched: true, stop_result: {phone_stop: {errors: ['failed']}}})
    const afterNestedOkFalse = await tryBadStop({ok: true, stop_latched: true, stop_result: {ok: false}})
    const afterPauseErrStr = await tryBadStop({ok: true, stop_latched: true, stop_result: {pause_errors: 'stuck'}})
    const afterErrObj = await tryBadStop({ok: true, stop_latched: true, stop_result: {phone_stop: {error: {message: 'failed'}}}})
    const afterStopIncomplete = await tryBadStop({ok: true, stop_latched: true, stop_incomplete: true, stop_errors: ['x']})
    const afterNullResult = await tryBadStop({ok: true, stop_latched: true, stop_result: null})
    const afterStoppedFalse = await tryBadStop({ok: true, stop_latched: true, stop_result: {stopped: false}})
    const afterDrainErr = await tryBadStop({ok: true, stop_latched: true, stop_result: {safe_mode: {drain_errors: [{lease_id: 'l1', error: 'boom'}]}}})
    const afterSmInactive = await tryBadStop({ok: true, stop_latched: true, stop_result: {safe_mode: {active: false}}})
    const afterSmNight = await tryBadStop({ok: true, stop_latched: true, stop_result: {safe_mode: {night_jobs_paused: false}}})

    // Re-poll healthy then return {ok:false} without status -> must become disconnected (never stay paired)
    globalThis.__heldByOp.getState = []
    const pr = globalThis.phoneGenie.refresh()
    globalThis.__resolveId(globalThis.__heldByOp.getState.shift(), {ok: true, single_body: true, active_form: 'breathe', queue_depth: 0, stop_latched: false, active_task: null})
    await pr
    const pr2 = globalThis.phoneGenie.refresh()
    globalThis.__resolveId(globalThis.__heldByOp.getState.shift(), {ok: false, error: 'no status'})
    await pr2
    return {afterContradictory, afterNestedErr, afterNestedOkFalse, afterPauseErrStr, afterErrObj, afterStopIncomplete, afterNullResult, afterStoppedFalse, afterDrainErr, afterSmInactive, afterSmNight, afterNoStatusFail: globalThis.phoneGenie.connStatus}
  })
  assert.equal(badStopChecks.afterContradictory, 'disconnected', 'contradictory Android STOP must set disconnected')
  assert.equal(badStopChecks.afterNestedErr, 'disconnected', 'nested phone_stop.errors must set disconnected')
  assert.equal(badStopChecks.afterNestedOkFalse, 'disconnected', 'nested stop_result.ok:false must set disconnected')
  for (const k of ['afterPauseErrStr', 'afterErrObj', 'afterStopIncomplete', 'afterNullResult', 'afterStoppedFalse', 'afterDrainErr', 'afterSmInactive', 'afterSmNight']) {
    assert.equal(badStopChecks[k], 'disconnected', `${k} must set disconnected`)
  }
  assert.equal(badStopChecks.afterNoStatusFail, 'disconnected', 'Android {ok:false} without status must set disconnected')

  // P1-2: Incomplete shutdown warning survives passive state poll until STOP succeeds
  const incPersist = await p.evaluate(async () => {
    globalThis.__heldByOp.stop = []
    globalThis.__heldByOp.getState = []
    document.getElementById('btn-stop').click()
    globalThis.__resolveId(globalThis.__heldByOp.stop.shift(), {ok: false, status: 'disconnected', error_code: 'incomplete_stop', http_code: 503, error: 'Vault lock failed'})
    await new Promise(r => setTimeout(r, 20))
    const pr = globalThis.phoneGenie.refresh()
    globalThis.__resolveId(globalThis.__heldByOp.getState.shift(), {ok: true, single_body: true, stop_latched: true, active_form: 'tool-shield', queue_depth: 0, active_task: null})
    await pr
    const duringWarn = {
      pill: document.getElementById('conn-pill').textContent,
      cap: document.getElementById('caption').textContent,
      sub: document.getElementById('sub').textContent,
      cardHidden: document.getElementById('context-card').hidden,
      cardTitle: document.getElementById('context-title').textContent,
    }
    document.getElementById('btn-stop').click()
    globalThis.__resolveId(globalThis.__heldByOp.stop.shift(), {ok: true, single_body: true, stop_latched: true, active_form: 'tool-shield', queue_depth: 0, active_task: null})
    await new Promise(r => setTimeout(r, 25))
    return {duringWarn, afterCleanPill: document.getElementById('conn-pill').textContent, afterCleanWarn: globalThis.phoneGenie.incompleteStop}
  })
  assert.equal(incPersist.duringWarn.pill, 'STOP INCOMPLETE', 'poll after failed STOP must keep STOP INCOMPLETE')
  assert.match(incPersist.duringWarn.cap, /Vault lock failed/)
  assert.doesNotMatch(incPersist.duringWarn.sub, /Single body halted/)
  assert.equal(incPersist.duringWarn.cardHidden, false)
  assert.equal(incPersist.duringWarn.cardTitle, 'INCOMPLETE SHUTDOWN')
  assert.equal(incPersist.afterCleanPill, 'STOPPED')
  assert.equal(incPersist.afterCleanWarn, null)
})
