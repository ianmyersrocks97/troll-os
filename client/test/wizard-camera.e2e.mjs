import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {createRequire} from 'node:module'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'

const [, , input, html = 'client/Spellcraft.local.html'] = process.argv
if (!input) throw new Error('Usage: node client/test/wizard-camera.e2e.mjs <10151.mp4> [Spellcraft.local.html]')
const require = createRequire(resolve(process.env.CITY_ROOT || 'D:/hive-work/city-pin-b42edd3','package.json'))
const url = pathToFileURL(resolve(html))
url.hash = 'dev'
const clip = (await readFile(resolve(input))).toString('base64')
const {chromium} = require('playwright')
const browser = await chromium.launch({channel:'chrome',args:['--disable-background-networking','--disable-extensions',
  ...(process.env.CPU_GL ? ['--use-angle=swiftshader','--enable-unsafe-swiftshader'] : ['--use-angle=d3d11','--enable-gpu','--ignore-gpu-blocklist'])
]})

try {
  const context = await browser.newContext({offline:true,serviceWorkers:'block',viewport:{width:920,height:620}})
  const requests = [], errors = []
  context.on('request',request => { if (/^https?:/.test(request.url())) requests.push(request.url()) })
  await context.route(/^https?:/,route => route.abort())
  await context.addInitScript(() => {
    const originalCreate = URL.createObjectURL.bind(URL), originalRevoke = URL.revokeObjectURL.bind(URL)
    const originalBase64 = Uint8Array.fromBase64?.bind(Uint8Array)
    const originalAtob = atob.bind(globalThis)
    const links = new Map(), workers = new Set()
    const cameraTypes = new Set(['text/javascript','application/wasm','application/octet-stream'])
    const streams = []
    const canvas = document.createElement('canvas')
    const video = Object.assign(document.createElement('video'),{muted:true,playsInline:true,preload:'auto'})
    const pencil = canvas.getContext('2d')
    const metrics = {requested:0,nativeDecodes:0,fallbackDecodes:0,maxFallbackChunk:0,samples:0,accepted:0,seen:0,events:[],workerStates:[]}
    let mode = 'deny', clipUrl, frameQueue, videoEnded = false, stallStartup = false, startupStalled = false

    URL.createObjectURL = blob => {
      const link = originalCreate(blob)
      if (cameraTypes.has(blob.type)) links.set(link,blob.type)
      return link
    }
    URL.revokeObjectURL = link => {
      links.delete(link)
      return originalRevoke(link)
    }
    if (originalBase64) Uint8Array.fromBase64 = (...args) => { metrics.nativeDecodes++;return originalBase64(...args) }
    globalThis.atob = (argument) => {
      metrics.fallbackDecodes++
      metrics.maxFallbackChunk = Math.max(metrics.maxFallbackChunk,argument.length)
      return originalAtob(argument)
    }
    globalThis.Worker = class extends Worker {
      constructor(...args) {
        super(...args);workers.add(this)
        this.addEventListener('message',({data})=>{
          if (Array.isArray(data?.ready)) metrics.workerStates.push(data.ready)
          else if (data?.error) metrics.workerStates.push(data.error)
        })
        this.addEventListener('error',error=>metrics.workerStates.push(error.message))
      }
      terminate() { workers.delete(this);return super.terminate() }
      postMessage(data,...rest) {
        if (stallStartup && data?.files) { startupStalled=true;return }
        return super.postMessage(data,...rest)
      }
    }
    const drawFrame = () => {
      if (video.readyState < 2) return
      pencil.drawImage(video,0,0,video.videoWidth,canvas.height,0,0,canvas.width,canvas.height)
    }
    const media = navigator.mediaDevices ?? {}
    if (!navigator.mediaDevices) Object.defineProperty(navigator,'mediaDevices',{value:media})
    Object.defineProperty(media,'getUserMedia',{configurable:true,value:async options => {
      metrics.requested++
      if (options?.audio !== false) throw new Error('Camera UI requested audio')
      if (mode !== 'stream') throw new DOMException(mode === 'deny' ? 'Virtual permission denied' : 'Virtual device absent',
        mode === 'deny' ? 'NotAllowedError' : 'NotFoundError')
      drawFrame()
      const media = canvas.captureStream(30)
      streams.push(...media.getVideoTracks())
      return media
    }})

    globalThis.virtualCamera = {
      async load(encoded) {
        const bytes = originalBase64 ? originalBase64(encoded) : Uint8Array.from(originalAtob(encoded),c=>c.charCodeAt(0))
        const loaded = new Promise((done,fail) => {
          video.addEventListener('loadeddata',done,{once:true})
          video.addEventListener('error',()=>fail(new Error('Reference video decode failed')),{once:true})
        })
        clipUrl = originalCreate(new Blob([bytes],{type:'video/mp4'}))
        video.src = clipUrl
        await loaded
        canvas.width = video.videoWidth
        canvas.height = Math.round(video.videoHeight*.43)
        frameQueue = setInterval(drawFrame,32)
        video.addEventListener('ended',()=>{videoEnded=true})
      },
      async seek(seconds) {
        video.pause()
        if (Math.abs(video.currentTime-seconds)>.005) {
          const seeked = new Promise(done=>video.addEventListener('seeked',done,{once:true}))
          video.currentTime=seconds
          await seeked
        }
        drawFrame()
      },
      async play(rate) { video.playbackRate=rate;await video.play() },
      pause() { video.pause() },
      mode(next) { mode=next },
      stall(on) { stallStartup=on;startupStalled=false },
      endTrack() {
        const track = streams.at(-1)
        track.stop()
        // MediaStreamTrack.stop() does not dispatch ended. Simulate an unplug on the virtual track.
        track.dispatchEvent(new Event('ended'))
      },
      observe() {
        const {suite} = globalThis.spellcraft
        const landmarks = suite.landmarks
        suite.landmarks = (...args) => {
          const accepted = landmarks.call(suite,...args)
          metrics.samples++
          if (args[0]) metrics.seen++
          if (accepted) metrics.accepted++
          return accepted
        }
        const toast = document.querySelector('#spellcraft').shadowRoot.querySelector('.toast[role=status]')
        new MutationObserver(() => {
          const text = toast.textContent
          if (text && metrics.events.at(-1)?.text!==text) metrics.events.push({text,second:Number(video.currentTime.toFixed(3))})
        }).observe(toast,{childList:true,subtree:true})
      },
      useDecoderFallback() {
        Uint8Array.fromBase64 = undefined
        metrics.fallbackDecodes = metrics.maxFallbackChunk = 0
      },
      snapshot() {
        return {...metrics,events:[...metrics.events],clock:video.currentTime,videoEnded,startupStalled,
          cameraBlobs:links.size,cameraBlobTypes:[...links.values()].sort(),workers:workers.size,
          tracks:streams.map(track=>track.readyState),
          spellcraft:globalThis.spellcraft?.suite.state.wizard ?? null}
      },
      close() {
        clearInterval(frameQueue)
        video.pause()
        video.src = ''
        for (const track of streams) track.stop()
        if (clipUrl) originalRevoke(clipUrl)
      }
    }
  })
  const page = await context.newPage()
  page.on('pageerror',error => errors.push(error.message))
  page.on('console',message => {
    const text = message.text().trim()
    // TensorFlow Lite writes its CPU delegate's informational announcement to stderr.
    if (message.type()==='error' && text!=='INFO: Created TensorFlow Lite XNNPACK delegate for CPU.') errors.push(text)
  })
  await page.goto(url.href,{waitUntil:'load'})
  await page.waitForFunction(()=>Boolean(globalThis.spellcraft?.suite && document.querySelector('#spellcraft')?.shadowRoot),{},{timeout:15000})
  const camera = page.locator('#spellcraft').locator('[data-action=camera]')
  const snap = () => page.evaluate(()=>virtualCamera.snapshot())
  async function ui(text) {
    try {
      await page.waitForFunction(expected => {
        const button = document.querySelector('#spellcraft').shadowRoot.querySelector('[data-action=camera]')
        return button.querySelector('span').textContent === expected && button.getAttribute('aria-pressed') === String(expected === 'Camera on')
      }, text, {timeout:14000})
    } catch (error) {
      throw new Error('Camera button did not show '+text+': '+JSON.stringify({state:await snap(),errors}),{cause:error})
    }
  }
  const message = text => page.waitForFunction(expected => {
    const toast = document.querySelector('#spellcraft').shadowRoot.querySelector('.toast[role=status]')
    return !toast.hidden && toast.textContent.includes(expected)
  },text,{timeout:10000})
  const noMedia = async () => {
    const state = await snap()
    assert.equal(state.cameraBlobs,0)
    assert.equal(state.workers,0)
    assert.ok(state.tracks.every(track=>track==='ended'))
    assert.notEqual(state.spellcraft?.tracking,true)
  }

  await ui('Track hand')
  await noMedia()
  assert.equal((await snap()).requested,0)
  await page.evaluate(async clip => { virtualCamera.observe();await virtualCamera.load(clip) },clip)
  const beforePermission = (await snap()).nativeDecodes
  await camera.click()
  await message('Camera access denied')
  await ui('Track hand')
  await noMedia()
  await page.evaluate(()=>virtualCamera.mode('missing'))
  await camera.click()
  await message('No camera found')
  await ui('Track hand')
  await noMedia()
  assert.equal((await snap()).requested,2)
  assert.equal((await snap()).nativeDecodes,beforePermission)

  await page.evaluate(async()=>{virtualCamera.mode('stream');await virtualCamera.seek(2.8)})
  await camera.click()
  await ui('Camera on')
  const started = await snap()
  assert.equal(started.workers,1)
  assert.equal(started.cameraBlobs,0)
  assert.ok(started.workerStates.some(state=>Array.isArray(state) && state.includes('hand')))
  assert.equal(started.nativeDecodes-beforePermission,4)
  try {
    await page.evaluate(()=>virtualCamera.play(.90))
    await page.waitForFunction(()=> {
      const samples = virtualCamera.snapshot()
      // Let the short summon interval play even if the earlier pinch already cast.
      return samples.clock>8.65 && samples.events.some(item=>/^(Arcane bolt|Boulder) launched$/.test(item.text))
    },{},{timeout:20500})
  } catch (error) {
    throw new Error('Recorded gesture route did not complete: '+JSON.stringify(await snap()),{cause:error})
  }
  await page.evaluate(()=>virtualCamera.pause())
  const first = await snap()
  assert.ok(first.seen>10 && first.accepted>10)
  assert.ok(first.events.some(item=>item.text==='Charge held · flick to cast'))
  await camera.click()
  await ui('Track hand')
  await noMedia()

  await page.evaluate(async()=>{await virtualCamera.seek(15.1);virtualCamera.useDecoderFallback()})
  await camera.click()
  await ui('Camera on')
  const restart = await snap()
  assert.equal(restart.workers,1)
  assert.deepEqual(restart.tracks,['ended','live'])
  assert.ok(restart.fallbackDecodes>100)
  assert.ok(restart.maxFallbackChunk>0 && restart.maxFallbackChunk<=65536)
  await page.evaluate(()=>virtualCamera.play(.90))
  await page.waitForFunction(previous=>virtualCamera.snapshot().accepted>previous+6,restart.accepted,{timeout:10000})
  await page.evaluate(()=>{virtualCamera.pause();virtualCamera.endTrack()})
  await message('camera was unplugged')
  await ui('Track hand')
  await noMedia()

  await page.evaluate(()=>virtualCamera.stall(true))
  await camera.click()
  await page.waitForFunction(()=>virtualCamera.snapshot().startupStalled)
  assert.equal((await snap()).workers,1)
  await page.evaluate(()=>{virtualCamera.endTrack();virtualCamera.stall(false)})
  await message('camera was unplugged')
  await ui('Track hand')
  await noMedia()

  await page.evaluate(()=>virtualCamera.seek(8.05))
  await camera.click()
  await ui('Camera on')
  const secondRestart = await snap()
  assert.equal(secondRestart.workers,1)
  assert.equal(secondRestart.tracks.at(-1),'live')
  await camera.click()
  await ui('Track hand')
  await noMedia()
  const last = await snap()
  await page.evaluate(()=>virtualCamera.close())
  assert.deepEqual(requests,[])
  assert.deepEqual(errors,[])
  assert.equal(last.requested,6)
  console.log(JSON.stringify({samples:first.samples,detectedFrames:first.seen,acceptedFrames:first.accepted,events:first.events.filter(item=>/summoned|charge held|launched/i.test(item.text)),
    decoder:{nativeCalls:first.nativeDecodes,fallbackCalls:restart.fallbackDecodes,maxFallbackChunk:restart.maxFallbackChunk},
    starts:last.requested,finalWorkers:last.workers,finalCameraBlobs:last.cameraBlobs,tracks:last.tracks,externalRequests:requests.length},null,2))
} finally {
  await browser.close()
}
