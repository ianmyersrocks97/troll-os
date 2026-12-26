// The picture machine: one WebGL2 context that can really be given back, one clock that can run slow, and a size that keeps up.
import * as THREE from 'spatial-three'
import {createWorld} from './world.mjs'
import {createPost, glyphAtlas} from './post.mjs'

/** Phones and PowerVR get no shadow maps, no MSAA, less grass and fewer bloom steps. */
export function isLean(gl, wanted) {
  if (wanted !== null) return wanted
  const info = gl.getExtension('WEBGL_debug_renderer_info'), name = String(info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : '')
  return /powervr|mali|adreno|swiftshader|llvmpipe|basic render/i.test(name) || matchMedia('(pointer: coarse)').matches && innerWidth < 1000
}
export async function createStage({canvas, seed, lean: wanted = null, onFrame, onLost}) {
  const gl = canvas.getContext('webgl2', {antialias: false, alpha: false, powerPreference: 'high-performance'})
  if (!gl) throw Error('This browser has no WebGL2')
  const lean = isLean(gl, wanted)
  const renderer = new THREE.WebGLRenderer({canvas, context: gl})
  renderer.autoClear = false
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace                // post.mjs does tone and sRGB itself
  renderer.shadowMap.enabled = !lean; renderer.shadowMap.type = THREE.PCFShadowMap
  const shared = {uTime: {value: 0}, uDomain: {value: 0}, uDomainColor: {value: new THREE.Color('#9f7bff')}}
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(50, 1, .15, 900)
  const atlas = await glyphAtlas(), world = createWorld({lean, shared}), post = createPost(renderer, {lean, atlas, shared})
  post.setRealmAscii({enabled: true, cellWidth: 6, cellHeight: 9, blackThreshold: 0.048, contrast: 1.30, colorQuantize: 14, shadowTint: '#060710'})
  scene.add(world.group); scene.fog = world.fog
  let env = null, running = false, handle = 0, last = 0, ratio = Math.min(devicePixelRatio || 1, lean ? 1.25 : 1.5), slowFrames = 0, fps = 60, titans = null, wake = null, wantOff = false, back = null, given = false, gone = Promise.resolve(), stale = false
  const clock = {time: 0, scale: 1, want: 1, still: false}, monsters = {scene: new THREE.Scene()}
  function light() {                                                   // the sky itself lights metal and glass
    env?.dispose()
    const pm = new THREE.PMREMGenerator(renderer), copy = new THREE.Scene(), sky = world.group.children[0].clone()
    copy.add(sky)
    env = pm.fromScene(copy, 0, .1, 900)
    pm.dispose()
    scene.environment = env.texture; scene.environmentIntensity = .55
  }
  function resize() {
    const w = Math.max(2, Math.round(innerWidth * ratio)), h = Math.max(2, Math.round(innerHeight * ratio))
    renderer.setSize(w, h, false)
    camera.aspect = w / h; camera.updateProjectionMatrix()
    post.resize(w, h, ratio); titans?.resize(w, h)
  }
  function draw(into = null) { post.render(scene, titans?.scene ?? monsters.scene, camera, into) }
  function frame(now) {
    handle = requestAnimationFrame(frame)
    const real = Math.min(.1, Math.max(.001, (now - last) / 1000))
    last = now
    fps += (1 / real - fps) * .05
    // Too slow for two seconds: fewer pixels, never fewer things.
    slowFrames = real > 1 / 42 && !document.hidden ? slowFrames + real : Math.max(0, slowFrames - real * 2)
    if (slowFrames > 2 && ratio > .7) { ratio = Math.max(.7, ratio * .85); slowFrames = 0; resize() }
    clock.scale += (clock.want - clock.scale) * (1 - Math.exp(-real * 9))
    const dt = clock.still ? 0 : Math.min(real, .05) * clock.scale
    clock.time += dt; shared.uTime.value = clock.time
    post.look.uSlow.value = 1 - clock.scale
    onFrame(dt, clock.still ? 0 : Math.min(real, .05))
    draw()
  }
  const api = {
    THREE, renderer, scene, camera, world, post, atlas, shared, clock, lean, resize, draw,
    set titans(t) { titans = t; resize() },
    get fps() { return fps }, get ratio() { return ratio }, get running() { return running },
    dawn(next) { world.dawn(next); light() },
    start() { if (!running) { running = true; last = performance.now(); handle = requestAnimationFrame(frame) } },
    pause() { running = false; cancelAnimationFrame(handle) },
    /** Hand every byte of graphics memory back, for as long as a real job needs it. */
    yield() {
      wantOff = true; api.pause()
      if (gl.isContextLost()) return
      env?.dispose(); env = null; scene.environment = null
      given = true; gone = new Promise(done => canvas.addEventListener('webglcontextlost', () => setTimeout(done), {once: true}))   // asking back is allowed once the event is over
      renderer.forceContextLoss()
    },
    /** Everyone who asks waits for the same return. False: the card is still away, or was given away again meanwhile. */
    resume() {
      wantOff = false
      return back ??= (async () => {
        if (gl.isContextLost()) {
          await gone                                               // a context can only be asked back after its loss was heard
          if (gl.isContextLost()) await Promise.race([new Promise(done => { wake = done; if (given) renderer.forceContextRestore() }), new Promise(done => setTimeout(done, 8000))])
          wake = null
          if (gl.isContextLost()) return false                     // a driver may take longer: 'restored' below starts the picture then
        }
        given = false
        if (wantOff) { stale = true; api.yield(); return false }
        if (stale) { light(); renderer.shadowMap.needsUpdate = true; stale = false }
        resize(); api.start()
        return true
      })().finally(() => { back = null })
    },
    get back() { return back ?? Promise.resolve(running) },
    /** This moment as a small picture file. */
    async still(width = 1280, type = 'image/webp') {
      draw()
      const c = document.createElement('canvas')
      c.width = width; c.height = Math.round(width * canvas.height / canvas.width)
      c.getContext('2d').drawImage(canvas, 0, 0, c.width, c.height)
      return new Promise((done, fail) => c.toBlob(b => b ? done(b) : fail(Error('No picture')), type, .82))
    },
    memory: () => ({...renderer.info.memory, calls: renderer.info.render.calls, triangles: renderer.info.render.triangles}),
  }
  canvas.addEventListener('webglcontextlost', e => { e.preventDefault(); stale = true; env = null; if (running) { api.pause(); onLost?.() } })
  canvas.addEventListener('webglcontextrestored', () => { if (wake) { wake(); wake = null } else if (!wantOff) api.resume() })
  addEventListener('resize', () => { if (!gl.isContextLost()) resize() })
  api.dawn(seed); resize()
  return api
}
