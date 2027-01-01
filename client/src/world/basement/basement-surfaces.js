// Steps 2 & 3 of 16: Displaced environmental surfaces (crumbling brick + peeling plaster walls,
// cracked concrete floor, rotting wood wainscoting & joists, 3 shattered casement window openings)
// plus anisotropic brushed-metal reflections with a procedural directional PMREM environment map.
// Zero network fetches; all maps synthesized on-canvas in memory.

import {THREE} from '../stage.js'

const TWO_PI = Math.PI * 2

function hash2(x, y, seed = 1) {
  let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1442695041)
  n = (n ^ (n >>> 13)) * 1274126177
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295
}

function vnoise(x, y, seed = 1, period = 32) {
  const xi = Math.floor(x), yi = Math.floor(y)
  const fx = x - xi, fy = y - yi
  const u = fx * fx * (3 - 2 * fx), v = fy * fy * (3 - 2 * fy)
  const x0 = ((xi % period) + period) % period
  const y0 = ((yi % period) + period) % period
  const x1 = (x0 + 1) % period, y1 = (y0 + 1) % period
  const a = hash2(x0, y0, seed), b = hash2(x1, y0, seed)
  const c = hash2(x0, y1, seed), d = hash2(x1, y1, seed)
  return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + d * u) * v
}

function fbm(x, y, seed = 1, period = 32, octaves = 4) {
  let sum = 0, amp = 0.5, freq = 1, norm = 0
  for (let i = 0; i < octaves; i++) {
    sum += vnoise(x * freq, y * freq, seed + i * 17, period * freq) * amp
    norm += amp
    amp *= 0.5
    freq *= 2
  }
  return sum / norm
}

function makeCanvas(w, h) {
  if (typeof document === 'undefined' || !document.createElement) return null
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  return c
}

function makeNormalFromHeight(heights, size, strength, track) {
  const c = makeCanvas(size, size)
  if (!c) return null
  const ctx = c.getContext('2d')
  const img = ctx.createImageData(size, size)
  const out = img.data
  const at = (x, y) => heights[((y + size) % size) * size + ((x + size) % size)]
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const dx = (at(x + 1, y) - at(x - 1, y)) * strength
      const dy = (at(x, y + 1) - at(x, y - 1)) * strength
      const inv = 1 / Math.hypot(dx, dy, 1.0)
      const idx = (y * size + x) * 4
      out[idx] = Math.round((-dx * inv * 0.5 + 0.5) * 255)
      out[idx + 1] = Math.round((-dy * inv * 0.5 + 0.5) * 255)
      out[idx + 2] = Math.round((inv * 0.5 + 0.5) * 255)
      out[idx + 3] = 255
    }
  }
  ctx.putImageData(img, 0, 0)
  const tex = track(new THREE.CanvasTexture(c))
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  return tex
}

function makeGrayTex(data, size, track) {
  const c = makeCanvas(size, size)
  if (!c) return null
  const ctx = c.getContext('2d')
  const img = ctx.createImageData(size, size)
  for (let i = 0; i < size * size; i++) {
    const v = Math.max(0, Math.min(255, Math.round(data[i] * 255)))
    const p = i * 4
    img.data[p] = v; img.data[p + 1] = v; img.data[p + 2] = v; img.data[p + 3] = 255
  }
  ctx.putImageData(img, 0, 0)
  const tex = track(new THREE.CanvasTexture(c))
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping
  return tex
}

function buildBrickPlasterMaps(size, track) {
  const c = makeCanvas(size, size)
  if (!c) return null
  const ctx = c.getContext('2d')
  const img = ctx.createImageData(size, size)
  const heights = new Float32Array(size * size)
  const rough = new Float32Array(size * size)

  const rows = 10, cols = 5
  for (let y = 0; y < size; y++) {
    const v = y / size
    const row = Math.floor(v * rows)
    const fy = v * rows - row
    const stagger = (row % 2) * 0.5
    for (let x = 0; x < size; x++) {
      const u = x / size
      const colF = u * cols + stagger
      const col = Math.floor(colF) % cols
      const fx = colF - Math.floor(colF)

      const brickSeed = hash2(col, row, 19)
      const nMacro = fbm(u * 4, v * 4, 7, 4, 4)
      const nFine = fbm(u * 16, v * 16, 31, 16, 3)

      // Mortar joints with crumbling chips
      const mortarW = 0.055 + 0.025 * (nFine - 0.5)
      const mortarH = 0.085 + 0.03 * (nMacro - 0.5)
      const edgeX = Math.min(fx, 1 - fx)
      const edgeY = Math.min(fy, 1 - fy)
      const inMortar = edgeX < mortarW || edgeY < mortarH
      const missingBrick = brickSeed > 0.94

      // Brick surface base color (aged brown/grey cellar masonry)
      let r = (92 + brickSeed * 36) * (0.85 + 0.3 * nFine)
      let g = (76 + brickSeed * 24) * (0.84 + 0.28 * nFine)
      let b = (66 + brickSeed * 18) * (0.84 + 0.26 * nFine)
      let h = 0.58 + (brickSeed - 0.5) * 0.14 + (nFine - 0.5) * 0.14
      let rg = 0.86 + (nFine - 0.5) * 0.18

      if (inMortar) {
        r = 58 + nFine * 18; g = 55 + nFine * 16; b = 50 + nFine * 14
        h = 0.18 + nFine * 0.08
        rg = 0.95
      } else if (missingBrick) {
        r *= 0.45; g *= 0.42; b *= 0.40
        h = 0.08 + nFine * 0.06
        rg = 0.97
      } else {
        // Beveled brick lip
        const bevel = Math.min(1, Math.min(edgeX - mortarW, edgeY - mortarH) / 0.08)
        h = h * (0.72 + 0.28 * bevel)
      }

      // Peeling plaster patches sitting proud of the brick!
      const plasterField = fbm(u * 3.0 + 0.4, v * 3.0 + 0.7, 97, 3, 4)
      if (plasterField > 0.56) {
        const edge = Math.min(1, (plasterField - 0.56) / 0.045)
        const curl = plasterField < 0.60 ? 0.12 : 0.0
        const pr = 148 + (nFine - 0.5) * 26
        const pg = 140 + (nFine - 0.5) * 24
        const pb = 124 + (nFine - 0.5) * 22
        r = r * (1 - edge) + pr * edge
        g = g * (1 - edge) + pg * edge
        b = b * (1 - edge) + pb * edge
        h = h * (1 - edge) + (0.86 + curl + (nFine - 0.5) * 0.06) * edge
        rg = rg * (1 - edge) + (0.90 - curl * 0.5) * edge
      }

      // Damp vertical water streak darkening near crevices
      const damp = Math.max(0, fbm(u * 6, v * 2, 131, 6, 3) - 0.52) * 1.6
      if (damp > 0) {
        const k = Math.min(0.45, damp * 0.55)
        r *= 1 - k * 0.5; g *= 1 - k * 0.48; b *= 1 - k * 0.42
        rg = Math.max(0.42, rg - k * 0.65)
      }

      const p = (y * size + x) * 4
      img.data[p] = Math.max(0, Math.min(255, Math.round(r)))
      img.data[p + 1] = Math.max(0, Math.min(255, Math.round(g)))
      img.data[p + 2] = Math.max(0, Math.min(255, Math.round(b)))
      img.data[p + 3] = 255
      heights[y * size + x] = Math.max(0, Math.min(1, h))
      rough[y * size + x] = Math.max(0.3, Math.min(1, rg))
    }
  }
  ctx.putImageData(img, 0, 0)
  const map = track(new THREE.CanvasTexture(c))
  map.colorSpace = THREE.SRGBColorSpace
  map.wrapS = map.wrapT = THREE.RepeatWrapping
  return {
    map,
    normalMap: makeNormalFromHeight(heights, size, 4.2, track),
    roughnessMap: makeGrayTex(rough, size, track),
    displacementMap: makeGrayTex(heights, size, track),
  }
}

function buildCrackedConcreteMaps(size, track) {
  const c = makeCanvas(size, size)
  if (!c) return null
  const ctx = c.getContext('2d')
  const img = ctx.createImageData(size, size)
  const heights = new Float32Array(size * size)
  const rough = new Float32Array(size * size)

  for (let y = 0; y < size; y++) {
    const v = y / size
    for (let x = 0; x < size; x++) {
      const u = x / size
      const n1 = fbm(u * 4, v * 4, 41, 4, 4)
      const n2 = fbm(u * 12, v * 12, 73, 12, 3)

      // Expansion slab joints
      const gx = Math.min((u * 2) % 1, 1 - ((u * 2) % 1))
      const gy = Math.min((v * 2) % 1, 1 - ((v * 2) % 1))
      const joint = Math.min(gx, gy) < 0.014

      // Organic branching cracks via ridged noise
      const ridgeA = Math.abs(fbm(u * 3 + 0.15, v * 3 + 0.3, 113, 3, 4) - 0.5)
      const ridgeB = Math.abs(fbm(u * 5 + 0.6, v * 5 + 0.1, 149, 5, 3) - 0.5)
      const crack = ridgeA < 0.016 || (ridgeB < 0.011 && n1 > 0.42)

      let r = 84 + (n1 - 0.5) * 28 + (n2 - 0.5) * 22
      let g = 88 + (n1 - 0.5) * 26 + (n2 - 0.5) * 20
      let b = 96 + (n1 - 0.5) * 26 + (n2 - 0.5) * 20
      let h = 0.68 + (n1 - 0.5) * 0.18 + (n2 - 0.5) * 0.14
      let rg = 0.80 + (n2 - 0.5) * 0.24

      // Damp patches with darker albedo + lower roughness
      if (n1 < 0.40) {
        const wet = (0.40 - n1) / 0.40
        r *= 1 - wet * 0.34; g *= 1 - wet * 0.32; b *= 1 - wet * 0.26
        rg = Math.max(0.28, rg - wet * 0.55)
      }
      if (joint) {
        r *= 0.48; g *= 0.48; b *= 0.50; h = 0.20; rg = 0.94
      }
      if (crack) {
        r *= 0.32; g *= 0.32; b *= 0.35; h = 0.06; rg = 0.96
      }

      const p = (y * size + x) * 4
      img.data[p] = Math.max(0, Math.min(255, Math.round(r)))
      img.data[p + 1] = Math.max(0, Math.min(255, Math.round(g)))
      img.data[p + 2] = Math.max(0, Math.min(255, Math.round(b)))
      img.data[p + 3] = 255
      heights[y * size + x] = Math.max(0, Math.min(1, h))
      rough[y * size + x] = Math.max(0.2, Math.min(1, rg))
    }
  }
  ctx.putImageData(img, 0, 0)
  const map = track(new THREE.CanvasTexture(c))
  map.colorSpace = THREE.SRGBColorSpace
  map.wrapS = map.wrapT = THREE.RepeatWrapping
  return {
    map,
    normalMap: makeNormalFromHeight(heights, size, 3.8, track),
    roughnessMap: makeGrayTex(rough, size, track),
    displacementMap: makeGrayTex(heights, size, track),
  }
}

function buildRottingWoodMaps(size, track) {
  const c = makeCanvas(size, size)
  if (!c) return null
  const ctx = c.getContext('2d')
  const img = ctx.createImageData(size, size)
  const heights = new Float32Array(size * size)
  const rough = new Float32Array(size * size)

  for (let y = 0; y < size; y++) {
    const v = y / size
    const plank = Math.floor(v * 6)
    const fy = v * 6 - plank
    for (let x = 0; x < size; x++) {
      const u = x / size
      const warp = fbm(u * 4, v * 8, 59, 4, 3) * 0.25
      const grain = 0.5 + 0.5 * Math.sin((u * 18 + warp * 12) * TWO_PI * 0.5 + plank * 1.9)
      const rot = Math.max(0, fbm(u * 3, v * 3, 83, 3, 4) - 0.56) * 2.2
      const seam = fy < 0.04 || fy > 0.96

      let r = 98 - grain * 24 - rot * 42
      let g = 70 - grain * 18 - rot * 28
      let b = 48 - grain * 14 - rot * 22
      let h = 0.62 - grain * 0.24 - rot * 0.22
      let rg = 0.86 + grain * 0.12
      if (seam) { r *= 0.35; g *= 0.35; b *= 0.35; h = 0.10; rg = 0.98 }

      const p = (y * size + x) * 4
      img.data[p] = Math.max(0, Math.min(255, Math.round(r)))
      img.data[p + 1] = Math.max(0, Math.min(255, Math.round(g)))
      img.data[p + 2] = Math.max(0, Math.min(255, Math.round(b)))
      img.data[p + 3] = 255
      heights[y * size + x] = Math.max(0, Math.min(1, h))
      rough[y * size + x] = Math.max(0.4, Math.min(1, rg))
    }
  }
  ctx.putImageData(img, 0, 0)
  const map = track(new THREE.CanvasTexture(c))
  map.colorSpace = THREE.SRGBColorSpace
  map.wrapS = map.wrapT = THREE.RepeatWrapping
  return {
    map,
    normalMap: makeNormalFromHeight(heights, size, 3.2, track),
    roughnessMap: makeGrayTex(rough, size, track),
    displacementMap: makeGrayTex(heights, size, track),
  }
}

function buildBrushedAnisoMaps(size, track) {
  const anisoC = makeCanvas(size, size)
  const roughData = new Float32Array(size * size)
  const heights = new Float32Array(size * size)
  if (!anisoC) return {anisotropyMap: null, roughnessMap: null, normalMap: null}
  const aCtx = anisoC.getContext('2d')
  const aImg = aCtx.createImageData(size, size)
  for (let y = 0; y < size; y++) {
    const rowStreak = hash2(0, y, 211)
    for (let x = 0; x < size; x++) {
      const micro = fbm((x / size) * 2, (y / size) * 24, 227, 24, 3)
      const scratch = rowStreak * 0.65 + micro * 0.35
      // Horizontal tangent flow (angle = 0 -> dir = (1, 0) encoded as (255, 128)) with slight scuff jitter
      const jitter = (micro - 0.5) * 0.28
      const dirX = Math.cos(jitter) * 0.5 + 0.5
      const dirY = Math.sin(jitter) * 0.5 + 0.5
      const p = (y * size + x) * 4
      aImg.data[p] = Math.round(dirX * 255)
      aImg.data[p + 1] = Math.round(dirY * 255)
      aImg.data[p + 2] = Math.round((0.72 + 0.28 * scratch) * 255)
      aImg.data[p + 3] = 255
      roughData[y * size + x] = 0.20 + scratch * 0.32
      heights[y * size + x] = 0.4 + scratch * 0.35
    }
  }
  aCtx.putImageData(aImg, 0, 0)
  const anisotropyMap = track(new THREE.CanvasTexture(anisoC))
  anisotropyMap.wrapS = anisotropyMap.wrapT = THREE.RepeatWrapping
  anisotropyMap.repeat.set(2, 2)
  const roughnessMap = makeGrayTex(roughData, size, track)
  if (roughnessMap) roughnessMap.repeat.set(2, 2)
  const normalMap = makeNormalFromHeight(heights, size, 1.4, track)
  if (normalMap) normalMap.repeat.set(2, 2)
  return {anisotropyMap, roughnessMap, normalMap}
}

function bakeDirectionalBasementEnv(renderer, track) {
  if (!renderer || !THREE.PMREMGenerator) return null
  const pmrem = new THREE.PMREMGenerator(renderer)
  const envScene = new THREE.Scene()
  envScene.background = new THREE.Color('#0c111a')

  const addPanel = (w, h, x, y, z, rx, ry, color, intensity) => {
    const m = new THREE.Mesh(
      new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({color: new THREE.Color(color).multiplyScalar(intensity), side: THREE.DoubleSide})
    )
    m.position.set(x, y, z)
    m.rotation.set(rx, ry, 0)
    envScene.add(m)
  }
  // Overhead warm pendant strip hotspot (creates crisp anisotropic bands across pipes/cabinets)
  addPanel(3.5, 1.6, 0, 6, 0, Math.PI * 0.5, 0, '#ffe3ad', 5.2)
  // Moonlight window strips (cool blue directional highlights)
  addPanel(4.0, 2.0, 3.8, 4.2, 8.5, 0, Math.PI, '#78a8ff', 4.6)
  addPanel(4.0, 2.0, 2.6, 4.2, -8.5, 0, 0, '#78a8ff', 4.4)
  addPanel(2.0, 4.0, 9.0, 4.2, 4.4, 0, -Math.PI * 0.5, '#6898ee', 3.8)
  // Subtle green CRT & warm furnace rim accents (kept restrained to avoid neon pipe glare)
  addPanel(2.4, 1.6, 8.0, 1.8, 2.4, 0, -Math.PI * 0.5, '#4dff9a', 0.85)
  addPanel(2.4, 2.0, 8.0, 1.6, -6.0, 0, -Math.PI * 0.5, '#ff6c28', 1.4)
  // Floor bounce
  addPanel(16, 16, 0, -5, 0, -Math.PI * 0.5, 0, '#1e2430', 1.2)

  const target = pmrem.fromScene(envScene, 0.035)
  envScene.traverse(o => {
    if (o.isMesh) { o.geometry.dispose(); o.material.dispose() }
  })
  pmrem.dispose()
  track(target)
  return target
}

// 3 Shattered High Casement Window openings (clear of furnace, cabinets, workbench, exit, south shelf)
export const WINDOW_ANCHORS = Object.freeze([
  Object.freeze({id: 'south-east', pos: [3.85, 2.64, 7.0], normal: [0, 0, -1], dirIn: [-0.30, -0.58, -0.76], width: 1.72, height: 0.76, axis: 'x'}),
  Object.freeze({id: 'north-east', pos: [2.65, 2.64, -7.0], normal: [0, 0, 1], dirIn: [-0.28, -0.58, 0.76], width: 1.72, height: 0.76, axis: 'x'}),
  Object.freeze({id: 'east-south', pos: [8.0, 2.64, 4.65], normal: [-1, 0, 0], dirIn: [-0.78, -0.55, -0.28], width: 1.72, height: 0.76, axis: 'z'}),
])

export function createBasementSurfaces({scene, renderer, lean = false, greebles = null} = {}) {
  const disposables = []
  const track = x => { if (x) disposables.push(x); return x }

  const texSize = lean ? 256 : 512
  const brickMaps = buildBrickPlasterMaps(texSize, track)
  const floorMaps = buildCrackedConcreteMaps(texSize, track)
  const woodMaps = buildRottingWoodMaps(lean ? 128 : 256, track)
  const anisoMaps = buildBrushedAnisoMaps(lean ? 128 : 256, track)
  const baseEnvTarget = bakeDirectionalBasementEnv(renderer, track)

  const displacedShellGroup = new THREE.Group()
  displacedShellGroup.name = 'displaced-room-shell'
  scene.add(displacedShellGroup)

  const wallMat = track(new THREE.MeshStandardMaterial({
    map: brickMaps?.map || null,
    normalMap: brickMaps?.normalMap || null,
    normalScale: new THREE.Vector2(1.4, 1.4),
    roughnessMap: brickMaps?.roughnessMap || null,
    displacementMap: brickMaps?.displacementMap || null,
    displacementScale: 0.085,
    displacementBias: -0.042,
    roughness: 0.92,
    metalness: 0.04,
  }))
  const floorMat = track(new THREE.MeshStandardMaterial({
    map: floorMaps?.map || null,
    normalMap: floorMaps?.normalMap || null,
    normalScale: new THREE.Vector2(1.3, 1.3),
    roughnessMap: floorMaps?.roughnessMap || null,
    displacementMap: floorMaps?.displacementMap || null,
    displacementScale: 0.042,
    displacementBias: -0.021,
    roughness: 0.88,
    metalness: 0.06,
  }))
  const ceilMat = track(new THREE.MeshStandardMaterial({
    map: brickMaps?.map || null,
    normalMap: brickMaps?.normalMap || null,
    roughnessMap: brickMaps?.roughnessMap || null,
    color: '#4f4c4a',
    roughness: 0.96,
    metalness: 0.02,
  }))
  const woodMat = track(new THREE.MeshStandardMaterial({
    map: woodMaps?.map || null,
    normalMap: woodMaps?.normalMap || null,
    normalScale: new THREE.Vector2(1.25, 1.25),
    roughnessMap: woodMaps?.roughnessMap || null,
    displacementMap: woodMaps?.displacementMap || null,
    displacementScale: 0.024,
    displacementBias: -0.012,
    roughness: 0.90,
    metalness: 0.03,
  }))
  const windowBarMat = track(new THREE.MeshPhysicalMaterial({
    color: '#5a4336', roughness: 0.52, metalness: 0.72,
    anisotropy: 0, clearcoat: 0, envMapIntensity: 0.25,
  }))
  const concreteTrimMat = track(new THREE.MeshStandardMaterial({
    map: floorMaps?.map || null,
    normalMap: floorMaps?.normalMap || null,
    color: '#73706a', roughness: 0.92, metalness: 0.04,
  }))

  // Displaced floor (tracked separately so Step 13 planar reflections can hide it during mirror pass)
  const floorGeo = track(new THREE.PlaneGeometry(16.0, 14.0, lean ? 44 : 80, lean ? 38 : 70))
  const fUv = floorGeo.attributes.uv
  for (let i = 0; i < fUv.count; i++) fUv.setXY(i, fUv.getX(i) * 4.0, fUv.getY(i) * 3.5)
  floorGeo.rotateX(-Math.PI * 0.5)
  const displacedFloor = new THREE.Mesh(floorGeo, floorMat)
  displacedFloor.receiveShadow = true
  displacedFloor.name = 'displaced-floor'
  displacedShellGroup.add(displacedFloor)

  // Displaced ceiling
  const ceilGeo = track(new THREE.PlaneGeometry(16.0, 14.0, lean ? 24 : 40, lean ? 20 : 36))
  const cUv = ceilGeo.attributes.uv
  for (let i = 0; i < cUv.count; i++) cUv.setXY(i, cUv.getX(i) * 4.0, cUv.getY(i) * 3.5)
  ceilGeo.rotateX(Math.PI * 0.5)
  ceilGeo.translate(0, 3.4, 0)
  const ceilMesh = new THREE.Mesh(ceilGeo, ceilMat)
  ceilMesh.receiveShadow = true
  displacedShellGroup.add(ceilMesh)

  // Helper: build subdivided wall panel with seamless world-space brick UVs
  const tileW = 2.65, tileH = 1.95
  const segPerM = lean ? 3.5 : 6.0
  const addWallPanel = (u0, u1, v0, v1, makePos) => {
    const w = u1 - u0, h = v1 - v0
    if (w <= 0.01 || h <= 0.01) return
    const su = Math.max(2, Math.round(w * segPerM))
    const sv = Math.max(2, Math.round(h * segPerM))
    const geo = track(new THREE.PlaneGeometry(w, h, su, sv))
    const pos = geo.attributes.position
    const uv = geo.attributes.uv
    for (let i = 0; i < pos.count; i++) {
      const lu = u0 + (pos.getX(i) + w * 0.5)
      const lv = v0 + (pos.getY(i) + h * 0.5)
      const wp = makePos(lu, lv)
      pos.setXYZ(i, wp[0], wp[1], wp[2])
      uv.setXY(i, lu / tileW, lv / tileH)
    }
    geo.computeVertexNormals()
    const m = new THREE.Mesh(geo, wallMat)
    m.receiveShadow = true
    displacedShellGroup.add(m)
  }

  // Build wall with optional array of non-overlapping rectangular openings [{u0, u1, v0, v1}]
  const buildWallWithOpenings = (uMin, uMax, height, openings, makePos) => {
    const list = (Array.isArray(openings) ? openings : openings ? [openings] : [])
      .slice()
      .sort((a, b) => a.u0 - b.u0)
    let cursor = uMin
    for (const op of list) {
      if (op.u0 > cursor + 0.01) addWallPanel(cursor, op.u0, 0, height, makePos)
      if (op.v0 > 0.01) addWallPanel(op.u0, op.u1, 0, op.v0, makePos)
      if (op.v1 < height - 0.01) addWallPanel(op.u0, op.u1, op.v1, height, makePos)
      cursor = op.u1
    }
    if (cursor < uMax - 0.01) addWallPanel(cursor, uMax, 0, height, makePos)
  }

  const boxGeo = track(new THREE.BoxGeometry(1, 1, 1))
  const addWindowFrame = (anchor) => {
    const fg = new THREE.Group()
    fg.position.set(anchor.pos[0], anchor.pos[1], anchor.pos[2])
    const ry = anchor.axis === 'x' ? (anchor.normal[2] > 0 ? 0 : Math.PI) : (anchor.normal[0] > 0 ? Math.PI * 0.5 : -Math.PI * 0.5)
    fg.rotation.y = ry
    const w = anchor.width, h = anchor.height
    const addBox = (mat, bw, bh, bd, x, y, z, rz = 0) => {
      const m = new THREE.Mesh(boxGeo, mat)
      m.scale.set(bw, bh, bd)
      m.position.set(x, y, z)
      if (rz) m.rotation.z = rz
      m.receiveShadow = true
      fg.add(m)
      return m
    }
    // Concrete recessed sill, lintel, jambs
    addBox(concreteTrimMat, w + 0.16, 0.08, 0.28, 0, -h * 0.5 - 0.02, 0.04)
    addBox(concreteTrimMat, w + 0.16, 0.09, 0.24, 0, h * 0.5 + 0.02, 0.02)
    addBox(concreteTrimMat, 0.09, h + 0.08, 0.22, -w * 0.5 - 0.02, 0, 0.02)
    addBox(concreteTrimMat, 0.09, h + 0.08, 0.22, w * 0.5 + 0.02, 0, 0.02)
    // Rotting wooden sash mullions (center broken cross-piece)
    addBox(woodMat, 0.055, h, 0.05, -0.32, 0, 0.04)
    addBox(woodMat, 0.055, h, 0.05, 0.32, 0, 0.04)
    addBox(woodMat, w, 0.045, 0.045, 0, 0.08, 0.04, 0.02)
    // Bent rusted security bars outside pane
    for (let i = -3; i <= 3; i++) {
      const bar = new THREE.Mesh(boxGeo, windowBarMat)
      bar.scale.set(0.022, h + 0.02, 0.022)
      bar.position.set(i * 0.22, 0, -0.06)
      if (i === 1) bar.rotation.z = 0.09
      fg.add(bar)
    }
    displacedShellGroup.add(fg)
  }

  // North wall (z = -7.0, faces +Z inward -> u increases +X): N doorway + NE window
  buildWallWithOpenings(-8.0, 8.0, 3.4, [
    {u0: -1.05, u1: 1.05, v0: 0, v1: 2.32},
    {u0: 2.65 - 0.86, u1: 2.65 + 0.86, v0: 2.26, v1: 3.02},
  ], (u, v) => [u, v, -7.0])
  // South wall (z = +7.0, faces -Z inward -> u increases -X): SE window + S doorway
  buildWallWithOpenings(-8.0, 8.0, 3.4, [
    {u0: -3.85 - 0.86, u1: -3.85 + 0.86, v0: 2.26, v1: 3.02},
    {u0: -1.05, u1: 1.05, v0: 0, v1: 2.32},
  ], (u, v) => [-u, v, 7.0])
  // West wall (x = -8.0, faces +X inward -> u increases -Z): W doorway
  buildWallWithOpenings(-7.0, 7.0, 3.4, [
    {u0: -1.05, u1: 1.05, v0: 0, v1: 2.32},
  ], (u, v) => [-8.0, v, -u])
  // East wall (x = +8.0, faces -X inward -> u increases +Z): E doorway + ES window
  buildWallWithOpenings(-7.0, 7.0, 3.4, [
    {u0: -1.05, u1: 1.05, v0: 0, v1: 2.32},
    {u0: 4.65 - 0.86, u1: 4.65 + 0.86, v0: 2.26, v1: 3.02},
  ], (u, v) => [8.0, v, u])

  for (const wa of WINDOW_ANCHORS) addWindowFrame(wa)

  // Displaced rotting timber ceiling joists
  const joistGeo = track(new THREE.BoxGeometry(16.0, 0.22, 0.24, lean ? 20 : 36, 2, 2))
  for (let z = -5.5; z <= 5.5; z += 2.2) {
    const jm = new THREE.Mesh(joistGeo, woodMat)
    jm.position.set(0, 3.28, z)
    jm.receiveShadow = true
    jm.castShadow = !lean
    displacedShellGroup.add(jm)
  }

  // Rotting lower wood wainscoting strips along unobstructed perimeter walls (y = 0..0.82)
  const addWainscot = (w, x, z, ry) => {
    const g = track(new THREE.PlaneGeometry(w, 0.82, Math.max(4, Math.round(w * (lean ? 2 : 4))), lean ? 3 : 6))
    const m = new THREE.Mesh(g, woodMat)
    m.position.set(x, 0.41, z)
    m.rotation.y = ry
    m.receiveShadow = true
    displacedShellGroup.add(m)
  }
  addWainscot(4.6, -3.55, -6.92, 0)           // North-west clear section
  addWainscot(3.8, 3.15, -6.92, 0)            // North-east clear section
  addWainscot(6.0, 4.35, 6.92, Math.PI)       // South-east clear section
  addWainscot(5.8, -4.35, 6.92, Math.PI)      // South-west clear section
  addWainscot(4.2, -7.92, -3.45, Math.PI * 0.5) // West-north clear section
  addWainscot(4.2, -7.92, 3.45, Math.PI * 0.5)  // West-south clear section

  // Collect all metal materials for Step 3 anisotropic toggling
  const metalMats = [windowBarMat, ...(greebles?.getMetalMaterials?.() || [])]
  let displacementEnabled = true
  let anisotropicEnabled = false
  let skyboxEnvOverride = null

  function setDisplacementEnabled(on) {
    displacementEnabled = Boolean(on)
    displacedShellGroup.visible = displacementEnabled
  }

  function applyAnisotropic(on) {
    anisotropicEnabled = Boolean(on)
    for (const mat of metalMats) {
      if (!mat || !('anisotropy' in mat)) continue
      if (anisotropicEnabled) {
        mat.anisotropy = 0.85
        mat.anisotropyRotation = mat.userData.greebleRole === 'metal-pipe' ? Math.PI * 0.5 : 0.15
        if (anisoMaps.anisotropyMap) mat.anisotropyMap = anisoMaps.anisotropyMap
        if (anisoMaps.normalMap && !mat.normalMap) {
          mat.normalMap = anisoMaps.normalMap
          mat.normalScale?.set(0.55, 0.55)
        }
        mat.clearcoat = 0.08
        mat.clearcoatRoughness = 0.36
        mat.envMapIntensity = 0.55
      } else {
        mat.anisotropy = 0.0
        mat.anisotropyMap = null
        mat.clearcoat = 0.0
        mat.envMapIntensity = 0.20
      }
      mat.needsUpdate = true
    }
    syncSceneEnv()
  }

  function syncSceneEnv() {
    if (skyboxEnvOverride) {
      scene.environment = skyboxEnvOverride
    } else if (anisotropicEnabled && baseEnvTarget?.texture) {
      scene.environment = baseEnvTarget.texture
    } else {
      scene.environment = null
    }
  }

  function setSkyboxEnv(envTex) {
    skyboxEnvOverride = envTex || null
    syncSceneEnv()
  }

  function setWallMutationStyle({wallTint, displacementBoost = 1.0} = {}) {
    if (wallTint) wallMat.color.set(wallTint)
    wallMat.displacementScale = 0.085 * displacementBoost
    wallMat.displacementBias = -0.042 * displacementBoost
    floorMat.displacementScale = 0.042 * Math.min(1.4, displacementBoost)
    floorMat.displacementBias = -0.021 * Math.min(1.4, displacementBoost)
  }

  function getStats() {
    return {displacementEnabled, anisotropicEnabled, windowCount: WINDOW_ANCHORS.length, metalMaterialCount: metalMats.length}
  }

  setDisplacementEnabled(true)
  applyAnisotropic(false)

  return {
    displacedShellGroup,
    displacedFloor,
    windowAnchors: WINDOW_ANCHORS,
    setDisplacementEnabled,
    setAnisotropicEnabled: applyAnisotropic,
    setSkyboxEnv,
    setWallMutationStyle,
    getStats,
    dispose() {
      scene.environment = null
      displacedShellGroup.removeFromParent()
      for (const d of disposables) {
        try { d.dispose?.() } catch { /* ignore */ }
      }
      disposables.length = 0
    },
  }
}
