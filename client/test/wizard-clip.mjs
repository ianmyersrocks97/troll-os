import {open, readFile, stat} from 'node:fs/promises'
import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {createRequire} from 'node:module'
import {join, resolve} from 'node:path'

const [, , input, cropArg = '.43', fpsArg = '30'] = process.argv
if (!input) throw new Error('Usage: node client/test/wizard-clip.mjs <video> [top crop fraction] [sample fps]')
const crop = Number(cropArg), fps = Number(fpsArg)
if (!(crop > .1 && crop <= 1) || !(fps >= 10 && fps <= 60)) throw new Error('Invalid crop fraction or frame rate')
const city = process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3'
const vendor = process.env.WIZARD_MEDIAPIPE_ROOT || 'C:/myr5-work/r119/vendor/mediapipe/0.10.14'
const require = createRequire(resolve(city, 'package.json'))
const clip = resolve(input)
const videoBytes = (await stat(clip)).size
const src = resolve(import.meta.dirname, '../src')
const browser = await require('playwright').chromium.launch({
  channel: 'chrome', args: ['--disable-background-networking', '--disable-extensions'],
})
try {
  const context = await browser.newContext({offline: true, serviceWorkers: 'block'})
  const page = await context.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    if (url.hostname !== 'wizard.invalid') return route.abort()
    if (url.pathname === '/') return route.fulfill({contentType: 'text/html', body: '<!doctype html><title>Offline gesture evaluation</title>'})
    if (url.pathname === '/clip.mp4') {
      const range = /^bytes=(\d+)-(\d*)$/.exec(route.request().headers().range || '')
      if (!range) return route.fulfill({contentType: 'video/mp4', body: await readFile(clip)})
      const start = Number(range[1]), end = Math.min(videoBytes - 1, Number(range[2] || videoBytes - 1))
      if (start >= videoBytes || end < start) return route.fulfill({status: 416})
      const fd = await open(clip)
      try {
        const body = Buffer.alloc(end - start + 1)
        await fd.read(body, 0, body.length, start)
        return route.fulfill({status: 206, contentType: 'video/mp4', headers: {
          'accept-ranges': 'bytes', 'content-range': `bytes ${start}-${end}/${videoBytes}`,
        }, body})
      } finally {
        await fd.close()
      }
    }
    const modelFile = /^\/vendor\/(vision_bundle\.mjs|hand_landmarker\.task|wasm\/vision_wasm_(?:internal|nosimd_internal)\.(?:js|wasm))$/.exec(url.pathname)
    if (modelFile) {
      const file = modelFile[1]
      const contentType = file.endsWith('.wasm') ? 'application/wasm' : file.endsWith('.task') ? 'application/octet-stream' : 'text/javascript'
      return route.fulfill({contentType, body: await readFile(join(vendor, file))})
    }
    const code = /^\/src\/(world\/suite\/wizard\/gestures\.js|input\/handSigns\.js)$/.exec(url.pathname)
    if (code) return route.fulfill({contentType: 'text/javascript', body: await readFile(join(src, code[1]))})
    return route.abort()
  })
  await page.goto('https://wizard.invalid/')
  const replay=process.env.WIZARD_ROCK==='1'
  const metrics = await page.evaluate(async ({crop, fps, replay}) => {
    const [{HandLandmarker, FilesetResolver}, {readWizardHand, createWizardGestures}] = await Promise.all([
      import('/vendor/vision_bundle.mjs'), import('/src/world/suite/wizard/gestures.js'),
    ])
    const detector = await HandLandmarker.createFromOptions(await FilesetResolver.forVisionTasks('/vendor/wasm'), {
      baseOptions: {modelAssetPath: '/vendor/hand_landmarker.task', delegate: 'CPU'},
      runningMode: 'VIDEO', numHands: 1,
      minHandDetectionConfidence: .5, minHandPresenceConfidence: .5, minTrackingConfidence: .5,
    })
    const video = document.createElement('video')
    video.muted = true
    video.preload = 'auto'
    const ready = event => new Promise((done, reject) => {
      video.addEventListener(event, done, {once: true})
      video.addEventListener('error', () => reject(new Error('Unable to decode video')), {once: true})
    })
    const loaded = ready('loadeddata')
    video.src = '/clip.mp4'
    await loaded
    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth
    canvas.height = Math.round(video.videoHeight * crop)
    const ctx = canvas.getContext('2d')
    const counts = {frames: 0, detected: 0, accepted: 0, summonPose: 0, pinchPose: 0, indexPinch: 0, middlePinch: 0}
    const longest = {detected: 0, summon: 0, pinch: 0, loss: 0}
    const run = Object.fromEntries(Object.keys(longest).map(key => [key, 0]))
    const events = [], times = [], ratios = [], samples = []
    let timestamp = 0
    const event = type => events.push({type, seconds: Number((timestamp / 1000).toFixed(3))})
    const recognizer = createWizardGestures({onSummon: () => event('summon'), onCharge: () => event('charge'),
      onFlick: () => event('flick'), onCancel: () => event('tracking-loss-cancel')})
    for (let i = 0; i / fps < video.duration - .012; i++) {
      const seconds = i / fps
      if (Math.abs(video.currentTime - seconds) > .001) {
        const seek = new Promise(done => video.addEventListener('seeked', done, {once: true}))
        video.currentTime = seconds
        await seek
      }
      timestamp = Math.round(seconds * 1000)
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height, 0, 0, canvas.width, canvas.height)
      const before = performance.now()
      const result = detector.detectForVideo(canvas, timestamp)
      times.push(performance.now() - before)
      const points = result.landmarks[0]
      if(replay)samples.push([timestamp,points ?? null])
      const hand = readWizardHand(points)
      const isPinch = hand?.pinch < .23
      counts.frames++
      if (points) counts.detected++
      if (hand) {
        counts.accepted++
        ratios.push(hand.pinch)
        if (hand.summon) counts.summonPose++
        if (isPinch) {
          counts.pinchPose++
          counts[hand.pinchTip === 8 ? 'indexPinch' : 'middlePinch']++
        }
      }
      for (const [key, active] of Object.entries({detected: Boolean(hand), summon: hand?.summon, pinch: isPinch, loss: !hand})) {
        run[key] = active ? run[key] + 1 : 0
        longest[key] = Math.max(longest[key], run[key])
      }
      recognizer.sample(hand, timestamp)
    }
    detector.close()
    function percentile(array, p) {
      if (!array.length) return null
      return Number(array.sort((a, b) => a - b)[Math.floor((array.length - 1) * p)].toFixed(3))
    }
    return {crop, fps, samples, duration: video.duration, dimensions: [video.videoWidth, video.videoHeight],
      counts, longest, events, pinchRatio: {min: percentile(ratios, 0), p25: percentile(ratios, .25), median: percentile(ratios, .5)},
      inferenceMs: {median: percentile(times, .5), p95: percentile(times, .95)}}
  }, {crop, fps, replay})
  const {samples}=metrics
  delete metrics.samples
  if(replay){
    // A short pose can fall between live camera callbacks on a busy machine.
    // Feed every decoded sample including tracking losses into the built game
    // at its original timestamp. No saved hand data or synthetic gestures.
    const game=await context.newPage()
    game.on('pageerror',error=>errors.push(error.message))
    await game.goto(pathToFileURL(resolve(import.meta.dirname,'../Spellcraft.local.html')).href+'#dev')
    await game.waitForFunction(()=>window.spellcraft?.suite?.wizard && document.querySelector('#notice').hidden)
    metrics.replay=await game.evaluate(frames=>{
      const {suite}=spellcraft
      const {wizard}=suite
      suite.configure({spells:true})
      const changes=[]
      let last=0
      for(const [ms,points] of frames){
        const before=wizard.getState()
        wizard.update((ms-last)/1000)
        last=ms
        suite.landmarks(points,ms)
        const {rocks,charging,projectiles}=wizard.getState()
        if(before.rocks!==rocks || before.charging!==charging || before.projectiles!==projectiles)
          changes.push({ms,rocks,charging,projectiles})
      }
      return changes
    },samples)
    const summoned=metrics.replay.find(s=>s.rocks>0)
    const charged=metrics.replay.find(s=>s.ms>summoned?.ms && s.rocks===summoned.rocks && s.charging)
    const fired=metrics.replay.find(s=>s.ms>charged?.ms && s.rocks===charged.rocks-1 && !s.charging && s.projectiles>0)
    assert.ok(fired,'Missing summon, charge or fired rock in '+JSON.stringify(metrics.replay))
  }
  console.log(JSON.stringify(metrics, null, 2))
  if (errors.length) throw new Error(errors.join('\n'))
} finally {
  await browser.close()
}
