// Live Playwright E2E integration for Focus 4 + Charter H2-H5 + HV4-05 in real Chrome
// against the loopback HIVE Coordinator: verifies Voice & Session panel (status badges,
// intent anchor + readback, closed-grammar command, barge-in preserving selection across
// voice <-> text, wind-down -> CONSOLIDATING, finite End of digest), Audio Studio panel
// (WAV upload -> End of queue, reversible EDL trim -> undo -> trim -> render, hum-to-note,
// narration clean/level/caption), and Calm Mode 0-frame idle stillness.
import {after, before, test} from 'node:test'
import assert from 'node:assert/strict'
import {spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {closeSync, mkdirSync, mkdtempSync, openSync, readFileSync, rmSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join, resolve} from 'node:path'
import {cityRequire} from '../grid05a/build.mjs'

const REPO_ROOT = resolve(import.meta.dirname, '../../..')
const DBOS_PYTHON = 'D:/Plans/hexGenieOS/runtime/python/Scripts/python.exe'

function makeMelodyWavBuffer(freqs = [261.63, 329.63, 392.0], durEach = 0.4, sr = 22050) {
  const gapSamples = Math.floor(sr * 0.04)
  const noteSamples = Math.floor(sr * durEach)
  const totalSamples = freqs.length * (noteSamples + gapSamples)
  const pcm = new Int16Array(totalSamples)
  let off = 0
  for (const f of freqs) {
    const fade = Math.max(1, Math.min(Math.floor(sr * 0.015), Math.floor(noteSamples / 4)))
    for (let i = 0; i < noteSamples; i++) {
      const t = i / sr
      let env = 1.0
      if (i < fade) env = i / fade
      else if (i >= noteSamples - fade) env = (noteSamples - 1 - i) / fade
      const sample = (0.7 * Math.sin(2 * Math.PI * f * t) + 0.2 * Math.sin(4 * Math.PI * f * t)) * env
      pcm[off++] = Math.max(-32767, Math.min(32767, Math.round(sample * 32767)))
    }
    off += gapSamples
  }
  const header = Buffer.alloc(44)
  const dataBytes = pcm.byteLength
  header.write('RIFF', 0)
  header.writeUInt32LE(36 + dataBytes, 4)
  header.write('WAVE', 8)
  header.write('fmt ', 12)
  header.writeUInt32LE(16, 16)
  header.writeUInt16LE(1, 20)
  header.writeUInt16LE(1, 22)
  header.writeUInt32LE(sr, 24)
  header.writeUInt32LE(sr * 2, 28)
  header.writeUInt16LE(2, 32)
  header.writeUInt16LE(16, 34)
  header.write('data', 36)
  header.writeUInt32LE(dataBytes, 40)
  return Buffer.concat([header, Buffer.from(pcm.buffer)])
}

async function startCoordinator(stateDir, token, readyName = 'ready-focus4.json') {
  mkdirSync(stateDir, {recursive: true})
  const logPath = join(stateDir, 'coordinator.log')
  const readyFile = join(stateDir, readyName)
  try { rmSync(readyFile, {force: true}) } catch {}
  const logFd = openSync(logPath, 'a')
  const child = spawn(
    DBOS_PYTHON,
    ['-B', '-m', 'scaffold.coordinator.server', '--state-dir', stateDir, '--host', '127.0.0.1', '--port', '0', '--token', token, '--ready-file', readyFile, '--no-dbos'],
    {cwd: REPO_ROOT, env: {...process.env}, stdio: ['ignore', logFd, logFd]},
  )
  closeSync(logFd)

  const deadline = Date.now() + 60000
  while (Date.now() < deadline) {
    if (child.exitCode !== null) {
      throw Error(`Coordinator exited early (${child.exitCode}):\n${readFileSync(logPath, 'utf8')}`)
    }
    try {
      const info = JSON.parse(readFileSync(readyFile, 'utf8'))
      if (info.baseUrl) {
        const res = await fetch(info.baseUrl + '/api/health', {headers: {'X-HG-Token': token}})
        if (res.ok) return {child, baseUrl: info.baseUrl, launchUrl: info.launchUrl, token}
      }
    } catch {}
    await new Promise(r => setTimeout(r, 120))
  }
  child.kill('SIGKILL')
  throw Error('Coordinator timed out waiting for ready-file:\n' + readFileSync(logPath, 'utf8'))
}

async function stopCoordinator(srv) {
  if (!srv?.child) return
  if (srv.child.exitCode === null) {
    await new Promise(resolveExit => {
      srv.child.once('exit', () => resolveExit())
      srv.child.kill('SIGTERM')
      setTimeout(() => {
        if (srv.child.exitCode === null) srv.child.kill('SIGKILL')
        resolveExit()
      }, 4000)
    })
  }
}

async function rmDirRetry(dir) {
  for (let i = 0; i < 8; i++) {
    try { rmSync(dir, {recursive: true, force: true}); return } catch { await new Promise(r => setTimeout(r, 150)) }
  }
}

let browser
before(async () => {
  browser = await cityRequire('playwright').chromium.launch({
    channel: 'chrome',
    args: ['--disable-gpu', '--disable-background-networking', '--disable-extensions'],
  })
})
after(async () => { await browser?.close() })

test('Focus 4 + Charter H2-H5 Live Browser E2E: Voice Panel, Audio Studio, Calm Stillness', async t => {
  const workDir = mkdtempSync(join(tmpdir(), 'hg-focus4-e2e-'))
  const stateDir = join(workDir, 'state')
  const melodyFile = join(workDir, 'browser-melody.wav')
  writeFileSync(melodyFile, makeMelodyWavBuffer())
  const token = 'f4-secret-' + createHash('sha256').update(workDir).digest('hex').slice(0, 16)
  const srv = await startCoordinator(stateDir, token)
  t.after(async () => {
    await stopCoordinator(srv)
    await rmDirRetry(workDir)
  })

  const ctx = await browser.newContext({viewport: {width: 1180, height: 820}})
  t.after(async () => { await ctx.close() })
  const page = await ctx.newPage()
  page.setDefaultTimeout(25000)
  const pageErrors = []
  page.on('pageerror', e => pageErrors.push('pageerror: ' + e.message))
  page.on('console', m => { if (m.type() === 'error') pageErrors.push('console: ' + m.text()) })

  await page.goto(srv.launchUrl)
  await page.waitForSelector('body[data-ready="true"]')

  // 1. Voice & Session panel: status, intent anchor + readback, closed grammar, barge-in preserving selection
  await page.fill('#command', 'voice')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgVoiceStateBadge')
  await page.waitForFunction(() => document.querySelector('#hgRotationBadge')?.textContent === 'ACTIVE')
  assert.ok(['morning', 'day', 'evening', 'night'].includes((await page.textContent('#hgSolarBadge')).trim()))
  assert.equal((await page.textContent('#hgVoiceSelectionNote')).trim(), 'Voice & Session')

  await page.fill('#hgVoiceIntentInput', 'Finish Focus 4 browser pass')
  await page.fill('#hgVoiceDoneWhenInput', 'All Focus 4 checks green')
  await page.click('#hgVoiceIntentStart')
  await page.waitForFunction(() => document.querySelector('#hgVoiceOut')?.textContent?.includes('Finish Focus 4 browser pass'))

  await page.click('#hgVoiceIntentReadback')
  await page.waitForFunction(() => document.querySelector('#hgVoiceOut')?.textContent?.includes('Finish Focus 4 browser pass'))

  await page.fill('#hgVoiceCmdInput', 'why')
  await page.click('#hgVoiceCmdBtn')
  await page.waitForFunction(() => document.querySelector('#notice')?.textContent?.includes('Voice command run: why'))

  await page.click('#hgVoiceStopBtn')
  await page.waitForFunction(() => document.querySelector('#notice')?.textContent?.includes('Voice & Session'))
  assert.equal((await page.textContent('#hgVoiceSelectionNote')).trim(), 'Voice & Session')

  // Clear stop so writes proceed, then wind down -> CONSOLIDATING and load finite morning digest
  await page.fill('#command', 'controls')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgClearStop')
  await page.click('#hgClearStop')
  await page.waitForFunction(() => document.querySelector('#notice')?.textContent?.includes('Stop latch cleared'))

  await page.fill('#command', 'voice')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgVoiceWindDownBtn')
  await page.click('#hgVoiceWindDownBtn')
  await page.waitForFunction(() => document.querySelector('#hgRotationBadge')?.textContent === 'CONSOLIDATING')

  await page.click('#hgVoiceDigestBtn')
  await page.waitForFunction(() => document.querySelector('#hgVoiceDigestOut')?.textContent?.trimEnd().endsWith('End of digest.'))

  // 2. Audio Studio panel: upload WAV -> finite queue -> EDL trim/undo/render -> hum-to-note -> narration
  await page.fill('#command', 'audio')
  await page.press('#command', 'Enter')
  await page.waitForSelector('#hgAudioFileInput')
  await page.setInputFiles('#hgAudioFileInput', melodyFile)
  await page.waitForFunction(() => {
    const t = document.querySelector('#hgAudioQueueOut')?.textContent || ''
    return t.includes('browser-melody.wav') && t.trimEnd().endsWith('End of queue.')
  })

  await page.fill('#hgAudioEdlStart', '0')
  await page.fill('#hgAudioEdlEnd', '0.8')
  await page.fill('#hgAudioEdlGain', '0.9')
  await page.click('#hgAudioTrimBtn')
  await page.waitForFunction(() => document.querySelector('#hgAudioEdlOut')?.textContent?.includes('1 reversible EDL op'))
  await page.click('#hgAudioUndoBtn')
  await page.waitForFunction(() => document.querySelector('#hgAudioEdlOut')?.textContent?.includes('No EDL ops yet'))
  // Undo must restore the complete recording even when the edit also changed gain.
  await page.click('#hgAudioRenderBtn')
  await page.waitForSelector('#hgAudioResultOut a[download]')
  await page.waitForFunction(() => document.querySelector('#hgAudioPlayer')?.duration > 1.15)
  const fullCopy = await page.getAttribute('#hgAudioResultOut a','href')
  await page.click('#hgAudioTrimBtn')
  await page.waitForFunction(() => !document.querySelector('#hgAudioResultOut a'))
  assert.notEqual(fullCopy, await page.getAttribute('#hgAudioPlayer','src'))
  assert.ok(!(await page.textContent('#hgAudioEdlOut')).includes('Rendered working copy'))
  await page.click('#hgAudioRenderBtn')
  await page.waitForFunction(() => document.querySelector('#hgAudioEdlOut')?.textContent?.includes('Rendered working copy'))
  await page.waitForSelector('#hgAudioResultOut a[download]')
  const edited = await page.getAttribute('#hgAudioResultOut a', 'href')
  assert.match(edited, /^blob:/)
  assert.equal(edited, await page.getAttribute('#hgAudioPlayer','src'))
  await page.waitForFunction(() => Math.abs(document.querySelector('#hgAudioPlayer')?.duration - .8) < .03)

  await page.click('#hgAudioHumBtn')
  await page.waitForFunction(() => document.querySelector('#hgAudioHumOut')?.textContent?.includes('Hum analysis complete'))
  const humText = await page.textContent('#hgAudioHumOut')
  assert.ok(humText.includes('C4') && humText.includes('E4'), 'hum analysis detected melody notes')

  await page.click('#hgAudioNarrationBtn')
  await page.waitForFunction(() => document.querySelector('#hgAudioNarrationOut')?.textContent?.includes('Cleaned: yes'))
  assert.ok((await page.textContent('#hgAudioNarrationOut')).includes('EBU R128'))
  const cleaned = await page.getAttribute('#hgAudioResultOut a', 'href')
  assert.match(cleaned, /^blob:/)
  assert.notEqual(cleaned, edited)

  // 3. Calm mode zero-frame idle stillness (HV4-09 regression guard)
  await page.fill('#command', 'settings')
  await page.press('#command', 'Enter')
  await page.waitForSelector('label:has-text("Calm mode") input')
  const settingsText = await page.textContent('#content')
  assert.ok(
    settingsText.includes('No external accounts, background scans or persistent voice uploads. Voice stays local & opt-in; only files you open are read.'),
    'Settings shows accurate local voice privacy copy',
  )
  assert.ok(!settingsText.includes('No external accounts, microphone'), 'stale microphone copy absent')
  await page.click('label:has-text("Calm mode") input')
  await page.fill('#command', 'home')
  await page.press('#command', 'Enter')
  await page.waitForTimeout(300)
  const f1 = await page.evaluate(() => window.genieStats.frames)
  await page.waitForTimeout(1200)
  const f2 = await page.evaluate(() => window.genieStats.frames)
  assert.equal(f2, f1, 'Calm mode draws zero idle frames when home is idle')

  assert.deepEqual(pageErrors, [], 'zero page/console errors during live Focus 4 session')
})

test('Offline Controls and Barge-in stop detached private playback without an event stream',async t=>{
  const {pathToFileURL}=await import('node:url')
  const ctx=await browser.newContext({offline:true})
  t.after(async()=>{await ctx.close()})
  const page=await ctx.newPage()
  await page.goto(pathToFileURL(join(import.meta.dirname,'HexGenieOS.html')).href)
  await page.waitForSelector('body[data-ready="true"]')
  const open=async word=>{await page.fill('#command',word);await page.press('#command','Enter')}
  for(const [where,selector] of [['controls','#harmoniaStop'],['voice','#hgVoiceStopBtn']]){
    await open('audio')
    await page.setInputFiles('#hgAudioFileInput',{name:'personal.wav',mimeType:'audio/wav',buffer:makeMelodyWavBuffer()})
    await page.waitForFunction(()=>document.querySelector('#hgAudioQueueOut')?.textContent?.includes('personal.wav'))
    const player=await page.locator('#hgAudioPlayer').elementHandle()
    const before=await player.getAttribute('src')
    assert.match(before,/^blob:/)
    await open(where)
    await page.click(selector)
    assert.equal(await player.getAttribute('src'),null)
    assert.ok(await player.evaluate(el=>el.paused))
    await open('audio')
    assert.doesNotMatch(await page.textContent('#hgAudioQueueOut'),/personal\.wav/)
    await player.dispose()
  }
})
