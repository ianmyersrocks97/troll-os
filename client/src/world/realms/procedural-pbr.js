// Offline-First Procedural PBR Texture & 3D Prop Synthesis for Level 1 Realms.
// Resolves Blueprint polyHavenId floor & prop identifiers deterministically in-memory with ZERO network calls
// (preserving offline_integrity_gate = 0 violations for WorldTree.local.html).

function hash2(x, y, seed = 1) {
  let n = Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(seed, 1442695041)
  n = (n ^ (n >>> 13)) * 1274126177
  return ((n ^ (n >>> 16)) >>> 0) / 4294967295
}

function makeCanvas(size) {
  if (typeof document !== 'undefined' && document.createElement) {
    const c = document.createElement('canvas')
    c.width = size
    c.height = size
    return c
  }
  return null
}

function makeTextureFromCanvas(THREE, canvas, isColor = false, repeat = 4) {
  let tex
  if (canvas) {
    tex = new THREE.CanvasTexture(canvas)
  } else {
    const data = new Uint8Array([128, 128, 128, 255])
    tex = new THREE.DataTexture(data, 1, 1, THREE.RGBAFormat)
  }
  tex.wrapS = THREE.RepeatWrapping
  tex.wrapT = THREE.RepeatWrapping
  tex.repeat.set(repeat, repeat)
  if (isColor && 'SRGBColorSpace' in THREE) tex.colorSpace = THREE.SRGBColorSpace
  tex.needsUpdate = true
  return tex
}

function buildNormalCanvasFromHeight(heightField, size, strength = 2.4) {
  const c = makeCanvas(size)
  if (!c) return null
  const ctx = c.getContext('2d')
  const img = ctx.createImageData(size, size)
  const out = img.data
  const at = (x, y) => heightField[((y + size) % size) * size + ((x + size) % size)]
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const dx = (at(x + 1, y) - at(x - 1, y)) * strength
      const dy = (at(x, y + 1) - at(x, y - 1)) * strength
      const dz = 1.0
      const inv = 1 / Math.hypot(dx, dy, dz)
      const idx = (y * size + x) * 4
      out[idx] = Math.round((-dx * inv * 0.5 + 0.5) * 255)
      out[idx + 1] = Math.round((-dy * inv * 0.5 + 0.5) * 255)
      out[idx + 2] = Math.round((dz * inv * 0.5 + 0.5) * 255)
      out[idx + 3] = 255
    }
  }
  ctx.putImageData(img, 0, 0)
  return c
}

const FLOOR_PRESETS = Object.freeze({
  stone_floor_02: {base: [96, 102, 120], grout: [24, 26, 38], rough: [0.68, 0.88], tiles: 4, kind: 'flagstone', seed: 11},
  cobblestone_floor_01: {base: [84, 82, 98], grout: [20, 18, 28], rough: [0.70, 0.90], tiles: 6, kind: 'cobble', seed: 23},
  volcanic_rock_01: {base: [72, 52, 62], grout: [225, 76, 22], rough: [0.74, 0.92], tiles: 5, kind: 'volcanic', seed: 37},
  marble_01: {base: [180, 172, 160], grout: [92, 86, 78], rough: [0.22, 0.42], tiles: 4, kind: 'marble', seed: 53},
  metal_plate: {base: [92, 108, 128], grout: [28, 36, 50], rough: [0.32, 0.52], tiles: 4, kind: 'plate', seed: 71},
  dark_marble_01: {base: [68, 58, 76], grout: [176, 138, 70], rough: [0.20, 0.40], tiles: 4, kind: 'dark_marble', seed: 89},
})

/**
 * Dispose all procedural floor PBR texture triplets stored in an owner-managed cache Map.
 */
export function disposeFloorPBRCache(cache) {
  if (!cache || typeof cache.values !== 'function') return
  for (const entry of cache.values()) {
    entry?.disposeOwned?.()
  }
  cache.clear()
}

/**
 * Synthesize an offline PBR texture triplet {diffuse, normal, roughness, dispose()} matching a Blueprint floor ID.
 * When `cache` (a Map) is supplied, textures are reused per (floorId, lean) so switching realms is instant (~0 ms).
 */
export function createProceduralFloorPBR(THREE, floorId = 'stone_floor_02', {lean = false, cache = null} = {}) {
  const key = `${floorId}:${lean ? 1 : 0}`
  if (cache?.has?.(key)) return cache.get(key)

  const preset = FLOOR_PRESETS[floorId] ?? FLOOR_PRESETS.stone_floor_02
  const size = lean ? 128 : 256
  const diffCanvas = makeCanvas(size)
  const roughCanvas = makeCanvas(size)
  let normCanvas = null

  if (diffCanvas && roughCanvas) {
    const dCtx = diffCanvas.getContext('2d')
    const rCtx = roughCanvas.getContext('2d')
    const dImg = dCtx.createImageData(size, size)
    const rImg = rCtx.createImageData(size, size)
    const heights = new Float32Array(size * size)
    const N = preset.tiles
    const cell = size / N

    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const ty = Math.floor(y / cell)
        const stagger = (preset.kind === 'flagstone' || preset.kind === 'cobble') && (ty % 2 === 1) ? cell * 0.5 : 0
        const sx = (x + stagger) % size
        const tx = Math.floor(sx / cell)
        const fx = (sx % cell) / cell
        const fy = (y % cell) / cell

        const tileNoise = hash2(tx, ty, preset.seed)
        const micro = hash2(x >> 1, y >> 1, preset.seed + 7) * 0.5 + hash2(x, y, preset.seed + 19) * 0.5
        const edgeDist = Math.min(fx, 1 - fx, fy, 1 - fy)
        const borderWidth = preset.kind === 'cobble' ? 0.1 : preset.kind === 'volcanic' ? 0.08 : 0.055
        const inJoint = edgeDist < borderWidth

        let r = preset.base[0] * (0.78 + tileNoise * 0.36) + (micro - 0.5) * 18
        let g = preset.base[1] * (0.78 + tileNoise * 0.36) + (micro - 0.5) * 18
        let b = preset.base[2] * (0.78 + tileNoise * 0.36) + (micro - 0.5) * 18
        let h = 0.65 + (tileNoise - 0.5) * 0.18 + (micro - 0.5) * 0.12
        let rough = preset.rough[0] + (preset.rough[1] - preset.rough[0]) * (0.4 + micro * 0.6)

        if (preset.kind === 'marble' || preset.kind === 'dark_marble') {
          const vein = Math.abs(Math.sin((x * 0.045 + y * 0.032) + tileNoise * 6.28 + Math.sin(y * 0.07) * 1.4))
          if (vein < 0.08) {
            const k = 1 - vein / 0.08
            r = r + (preset.grout[0] - r) * k * 0.65
            g = g + (preset.grout[1] - g) * k * 0.65
            b = b + (preset.grout[2] - b) * k * 0.65
            rough = Math.max(0.15, rough - 0.1 * k)
          }
        } else if (preset.kind === 'plate') {
          // Diamond tread & corner rivets
          const rx = Math.min(fx, 1 - fx), ry = Math.min(fy, 1 - fy)
          const rivet = Math.hypot(rx - 0.12, ry - 0.12) < 0.055
          if (rivet) {
            r += 28; g += 26; b += 22; h = 0.96; rough = 0.28
          }
        } else if (preset.kind === 'volcanic') {
          const crack = Math.abs(Math.sin(x * 0.06 + Math.cos(y * 0.05) * 2.5 + tileNoise * 4))
          if (crack < 0.065) {
            const glow = 1 - crack / 0.065
            r = r + (preset.grout[0] - r) * glow * 0.55
            g = g + (preset.grout[1] - g) * glow * 0.45
            b = b + (preset.grout[2] - b) * glow * 0.35
            h = 0.25
          }
        }

        if (inJoint) {
          const mix = preset.kind === 'volcanic' ? 0.35 : 0.85
          r = r * (1 - mix) + preset.grout[0] * mix
          g = g * (1 - mix) + preset.grout[1] * mix
          b = b * (1 - mix) + preset.grout[2] * mix
          h = 0.12
          rough = Math.min(1, rough + 0.18)
        }

        const idx = (y * size + x) * 4
        dImg.data[idx] = Math.max(0, Math.min(255, Math.round(r)))
        dImg.data[idx + 1] = Math.max(0, Math.min(255, Math.round(g)))
        dImg.data[idx + 2] = Math.max(0, Math.min(255, Math.round(b)))
        dImg.data[idx + 3] = 255

        const rv = Math.max(0, Math.min(255, Math.round(rough * 255)))
        rImg.data[idx] = rv
        rImg.data[idx + 1] = rv
        rImg.data[idx + 2] = rv
        rImg.data[idx + 3] = 255

        heights[y * size + x] = h
      }
    }

    dCtx.putImageData(dImg, 0, 0)
    rCtx.putImageData(rImg, 0, 0)
    normCanvas = buildNormalCanvasFromHeight(heights, size, preset.kind === 'marble' ? 1.1 : 2.6)
  }

  const diffuse = makeTextureFromCanvas(THREE, diffCanvas, true, 4)
  const normal = makeTextureFromCanvas(THREE, normCanvas, false, 4)
  const roughness = makeTextureFromCanvas(THREE, roughCanvas, false, 4)

  let disposed = false
  const disposeOwned = () => {
    if (disposed) return
    disposed = true
    diffuse.dispose()
    normal.dispose()
    roughness.dispose()
  }
  const result = {
    floorId,
    diffuse,
    normal,
    roughness,
    metalness: preset.kind === 'plate' ? 0.62 : 0.08,
    roughnessScalar: preset.kind === 'marble' || preset.kind === 'dark_marble' ? 0.38 : 0.86,
    disposeOwned,
    dispose() {
      if (cache) return // Cache owner frees via disposeFloorPBRCache(cache)
      disposeOwned()
    },
  }
  if (cache?.set) cache.set(key, result)
  return result
}

/**
 * Offline procedural 3D asset builder matching every Blueprint polyHavenId prop.
 * All meshes sit grounded on y = 0 in local space and register resources with the caller's tracker.
 */
export function buildProceduralProp(THREE, propSpec, {trackGeo, trackMat, lean = false}) {
  const {polyHavenId, scale = 1.0, castsShadow = true} = propSpec
  const group = new THREE.Group()
  group.name = `prop-${polyHavenId}`

  const seg = n => (lean ? Math.max(5, Math.floor(n * 0.6)) : n)
  const mat = (opts) => trackMat(new THREE.MeshStandardMaterial(opts))
  const add = (geo, material, pos = [0, 0, 0], rot = [0, 0, 0], scl = [1, 1, 1]) => {
    const m = new THREE.Mesh(trackGeo(geo), material)
    m.position.set(pos[0], pos[1], pos[2])
    m.rotation.set(rot[0], rot[1], rot[2])
    m.scale.set(scl[0], scl[1], scl[2])
    m.castShadow = !lean && Boolean(castsShadow)
    m.receiveShadow = !lean
    group.add(m)
    return m
  }

  const woodDark = mat({color: '#5a3d28', roughness: 0.88, metalness: 0.05})
  const woodMid = mat({color: '#734f34', roughness: 0.84, metalness: 0.05})
  const ironMat = mat({color: '#3c424d', roughness: 0.54, metalness: 0.72})
  const brassMat = mat({color: '#c79c4e', roughness: 0.32, metalness: 0.82})
  const stoneMat = mat({color: '#5d5966', roughness: 0.92, metalness: 0.04})
  const marbleMat = mat({color: '#d8d0c4', roughness: 0.34, metalness: 0.06})
  const clayMat = mat({color: '#9c5a3c', roughness: 0.62, metalness: 0.08})
  const glowWarm = mat({color: '#ffd080', emissive: '#ff9e38', emissiveIntensity: 2.2, roughness: 0.2})

  if (polyHavenId === 'wooden_crate_01' || polyHavenId === 'wooden_crate_02' || polyHavenId === 'industrial_wooden_crate') {
    const h = polyHavenId === 'wooden_crate_02' ? 0.68 : 0.78
    const w = polyHavenId === 'industrial_wooden_crate' ? 0.92 : 0.78
    add(new THREE.BoxGeometry(w, h, w), woodDark, [0, h * 0.5, 0])
    const trimMat = polyHavenId === 'industrial_wooden_crate' ? ironMat : woodMid
    for (const y of [0.06, h - 0.06]) {
      add(new THREE.BoxGeometry(w + 0.06, 0.08, w + 0.06), trimMat, [0, y, 0])
    }
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
      add(new THREE.BoxGeometry(0.08, h + 0.02, 0.08), trimMat, [sx * (w * 0.48), h * 0.5, sz * (w * 0.48)])
    }
  } else if (polyHavenId === 'wooden_barrel_01' || polyHavenId === 'metal_barrel_01') {
    const bodyMat = polyHavenId === 'metal_barrel_01' ? ironMat : woodMid
    const hoopMat = polyHavenId === 'metal_barrel_01' ? brassMat : ironMat
    add(new THREE.CylinderGeometry(0.32, 0.34, 0.92, seg(12)), bodyMat, [0, 0.46, 0])
    for (const y of [0.16, 0.46, 0.76]) {
      add(new THREE.TorusGeometry(0.345, 0.025, 6, seg(14)), hoopMat, [0, y, 0], [Math.PI / 2, 0, 0])
    }
  } else if (polyHavenId === 'wooden_table_02') {
    add(new THREE.BoxGeometry(1.38, 0.08, 0.76), woodMid, [0, 0.81, 0])
    for (const lx of [-0.58, 0.58]) for (const lz of [-0.28, 0.28]) {
      add(new THREE.BoxGeometry(0.09, 0.78, 0.09), woodDark, [lx, 0.39, lz])
    }
    add(new THREE.BoxGeometry(1.12, 0.06, 0.07), woodDark, [0, 0.22, 0])
  } else if (polyHavenId === 'lantern_01' || polyHavenId === 'vintage_oil_lamp') {
    const isOil = polyHavenId === 'vintage_oil_lamp'
    const frameMat = isOil ? brassMat : ironMat
    add(new THREE.CylinderGeometry(0.14, 0.18, 0.08, seg(10)), frameMat, [0, 0.04, 0])
    add(new THREE.CylinderGeometry(0.11, 0.12, 0.26, seg(10)), glowWarm, [0, 0.22, 0])
    add(new THREE.ConeGeometry(0.17, 0.12, seg(10)), frameMat, [0, 0.41, 0])
    add(new THREE.TorusGeometry(0.06, 0.014, 5, seg(10)), frameMat, [0, 0.51, 0])
    if (!isOil) {
      for (let i = 0; i < 4; i++) {
        const a = (i / 4) * Math.PI * 2
        add(new THREE.CylinderGeometry(0.014, 0.014, 0.28, 5), frameMat, [Math.cos(a) * 0.13, 0.22, Math.sin(a) * 0.13])
      }
    }
  } else if (polyHavenId === 'brass_candleholders') {
    add(new THREE.CylinderGeometry(0.18, 0.24, 0.1, seg(10)), brassMat, [0, 0.05, 0])
    add(new THREE.CylinderGeometry(0.045, 0.07, 0.92, seg(8)), brassMat, [0, 0.52, 0])
    add(new THREE.BoxGeometry(0.46, 0.04, 0.04), brassMat, [0, 0.94, 0])
    for (const cx of [-0.2, 0, 0.2]) {
      const ch = cx === 0 ? 0.22 : 0.17
      add(new THREE.CylinderGeometry(0.032, 0.035, ch, seg(8)), marbleMat, [cx, 0.96 + ch * 0.5, 0])
      add(new THREE.ConeGeometry(0.026, 0.08, 6), glowWarm, [cx, 0.96 + ch + 0.04, 0])
    }
  } else if (polyHavenId === 'rock_boulder_dry_01' || polyHavenId === 'namaqualand_boulder_02') {
    const rockColor = polyHavenId === 'namaqualand_boulder_02' ? '#4a3a3e' : '#4d4854'
    const rMat = mat({color: rockColor, roughness: 0.95, metalness: 0.04})
    add(new THREE.DodecahedronGeometry(0.55, 0), rMat, [0, 0.34, 0], [0.2, 0.4, 0.1], [1.15, 0.72, 0.95])
    add(new THREE.DodecahedronGeometry(0.32, 0), rMat, [0.34, 0.2, 0.18], [0.5, 1.1, 0], [1.0, 0.68, 0.9])
  } else if (polyHavenId === 'marble_bust_01') {
    add(new THREE.BoxGeometry(0.48, 0.78, 0.48), stoneMat, [0, 0.39, 0])
    add(new THREE.CylinderGeometry(0.22, 0.26, 0.22, seg(10)), marbleMat, [0, 0.89, 0])
    add(new THREE.SphereGeometry(0.18, seg(10), seg(8)), marbleMat, [0, 1.16, 0], [0, 0, 0], [0.88, 1.1, 0.92])
    add(new THREE.BoxGeometry(0.36, 0.16, 0.18), marbleMat, [0, 0.97, 0])
  } else if (polyHavenId === 'antique_ceramic_vase_01') {
    add(new THREE.CylinderGeometry(0.15, 0.18, 0.12, seg(10)), stoneMat, [0, 0.06, 0])
    add(new THREE.SphereGeometry(0.24, seg(12), seg(10)), clayMat, [0, 0.36, 0], [0, 0, 0], [0.95, 1.25, 0.95])
    add(new THREE.CylinderGeometry(0.13, 0.09, 0.24, seg(10)), clayMat, [0, 0.68, 0])
    add(new THREE.TorusGeometry(0.13, 0.024, 6, seg(12)), brassMat, [0, 0.79, 0], [Math.PI / 2, 0, 0])
  } else {
    add(new THREE.BoxGeometry(0.6, 0.6, 0.6), stoneMat, [0, 0.3, 0])
  }

  group.scale.setScalar(scale)
  return group
}
