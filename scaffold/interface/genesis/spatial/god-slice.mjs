// H1b vertical slice: one god (Poseidon) from bounded base64 chunks to a real, textured face.
// Exactly one render path is active at a time: 'webgl2' or 'canvas2d'. The 2D path is the fallback
// for a missing/rejected pack, no WebGL2, and the interval while a lost context waits for restore.
import {reassembleChunks} from './chunks.mjs'
import {admitOrFallback} from './admit.mjs'
import {loadGuidePack, GUIDE_FACE_NAME} from './pack.mjs'
import {probeWebGPU} from './webgpu-probe.mjs'
import {bindContextRecovery} from '../powervr-agui-adapter.mjs'

export async function createGodSlice({THREE, GLTFLoader, source, host, size = [320, 240], log = () => {}, fallbackLabel = 'pack unavailable'}) {
  const [W, H] = size
  const gpu = probeWebGPU(globalThis.navigator, log)
  const glCanvas = document.createElement('canvas')
  const flat = document.createElement('canvas')
  glCanvas.width = flat.width = W
  glCanvas.height = flat.height = H
  glCanvas.dataset.path = 'webgl2'
  flat.dataset.path = 'canvas2d'

  const loaded = await admitOrFallback(
    reassembleChunks(source),
    bytes => loadGuidePack(THREE, GLTFLoader, bytes),
    () => null)
  const actor = loaded.asset
  const face = actor?.root.getObjectByName(GUIDE_FACE_NAME) ?? null
  let renderer = null, active = null, lost = false, frames = 0, disposed = false
  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(22, W / H, 0.1, 100)
  if (actor) {
    scene.add(actor.root)
    scene.add(new THREE.HemisphereLight(0xffffff, 0x445566, 2.2))
    const sun = new THREE.DirectionalLight(0xffffff, 1.6)
    sun.position.set(2, 4, 5)
    scene.add(sun)
    actor.root.updateWorldMatrix(true, true)
    const head = new THREE.Vector3()
    face.getWorldPosition(head)
    camera.position.set(head.x, head.y + 0.1, head.z + 5.2)
    camera.lookAt(head)
  }
  try {
    const gl = glCanvas.getContext('webgl2', {alpha: false, antialias: false, preserveDrawingBuffer: false, powerPreference: 'low-power'})
    if (gl) {
      renderer = new THREE.WebGLRenderer({canvas: glCanvas, context: gl, antialias: false})
      renderer.setSize(W, H, false)
      renderer.setClearColor(0x102030, 1)
    }
  } catch { renderer = null }

  function activate(path) {
    if (active === path) return
    active = path
    const next = path === 'webgl2' ? glCanvas : flat
    const prev = path === 'webgl2' ? flat : glCanvas
    prev.remove()
    if (!next.isConnected) host.append(next)
    host.dataset.path = path
  }
  function drawFlat() {
    const c = flat.getContext('2d')
    c.fillStyle = '#102030'
    c.fillRect(0, 0, W, H)
    const image = face?.material?.map?.image
    if (image) {
      const s = Math.min(W, H) * 0.9
      c.drawImage(image, (W - s) / 2, (H - s) / 2, s, s)
    } else {
      c.fillStyle = '#c8d8e8'
      c.font = '14px sans-serif'
      c.fillText(fallbackLabel, 12, 24)
    }
  }
  function render() {
    if (disposed) return
    frames++
    if (actor && renderer && !lost && !renderer.getContext().isContextLost()) {
      activate('webgl2')
      actor?.pose(0, 0)
      renderer.render(scene, camera)
    } else {
      activate('canvas2d')
      drawFlat()
    }
  }
  const unbind = bindContextRecovery(glCanvas, {
    onLost() { lost = true; log('webgl context lost: canvas2d fallback'); render() },
    onRestored() { lost = false; log('webgl context restored'); render() },
  })

  // Reads RGBA straight from the GL framebuffer for the face map drawn 1:1 on a flat quad. Used by tests
  // to prove the GPU holds the real texture, not just that a JS object exists.
  function readFaceTexels(points) {
    const map = face?.material?.map
    if (!renderer || lost || !map?.image) return null
    const n = map.image.naturalWidth
    const quad = new THREE.Scene()
    const material = new THREE.MeshBasicMaterial({map})
    const filters = [map.minFilter, map.magFilter]
    map.minFilter = map.magFilter = THREE.NearestFilter
    map.needsUpdate = true
    quad.add(new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material))
    renderer.setSize(n, n, false)
    renderer.render(quad, new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1))
    const gl = renderer.getContext()
    const out = points.map(([x, y]) => {
      const px = new Uint8Array(4)
      gl.readPixels(x, n - 1 - y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px)   // image row y is v-flipped on screen
      return Array.from(px)
    })
    quad.children[0].geometry.dispose()
    material.dispose()
    ;[map.minFilter, map.magFilter] = filters
    map.needsUpdate = true
    renderer.setSize(W, H, false)
    render()
    return out
  }

  render()
  return {
    render, readFaceTexels, gpu,
    get path() { return active },
    get source() { return loaded.source },
    get reason() { return loaded.reason ?? '' },
    get frames() { return frames },
    get face() { return face },
    get glCanvas() { return glCanvas },
    get renderer() { return renderer },
    dispose() {
      if (disposed) return
      disposed = true
      unbind(); actor?.dispose()
      // dispose() frees three's resources but leaves the WebGL context alive until GC; lose it now so replacements cannot pile up.
      try { renderer?.dispose(); if (!renderer?.getContext().isContextLost()) renderer?.forceContextLoss() } catch {}
      renderer = null
      glCanvas.remove(); flat.remove()
    },
  }
}
