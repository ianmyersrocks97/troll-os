// Exact 1:1 Unity CardRig.Build + HauntThing.shader WebGL portrait layer stage.
// Renders the real 3D Unity hair meshes (12), refitted Dec 23 hats/helmets (25),
// real 3D head depth occluders (67), and exact head-XX-mask.png painted-hair masks (15)
// onto reusable back/front 2D canvases using the badge viewer's existing WebGLRenderer.

export const HAIR_SLUGS = Object.freeze([
  'hair-short01',
  'hair-short02',
  'hair-short03',
  'hair-short04',
  'hair-afro01',
  'hair-bob01',
  'hair-bob02',
  'hair-ponytail01',
  'hair-braid01',
  'hair-long01',
  'hair-locs',
  'hair-mohawk',
])

const AT = Object.freeze([-0.2, -0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
const SIZE = 768
const MIDDLE_Y = -0.52
const SPAN = 3.9

const THING_VERT = `
uniform mat3 uNormalMat;
varying vec2 vUv;
varying vec3 vWorldPos;
varying vec3 vWorldNormal;
void main() {
  vUv = uv;
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vWorldPos = wp.xyz;
  vWorldNormal = uNormalMat * normal;
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`

const THING_FRAG = `
uniform sampler2D uSkin;
uniform vec4 uTone;
uniform float uCut;
varying vec2 vUv;
varying vec3 vWorldPos;
varying vec3 vWorldNormal;
vec3 recolour(vec3 base, vec3 was, vec3 nowCol) {
  vec3 ratio = base / max(was, vec3(0.02));
  float grey = dot(base, vec3(0.3, 0.59, 0.11)) / max(dot(was, vec3(0.3, 0.59, 0.11)), 0.02);
  return nowCol * pow(max(mix(ratio, vec3(grey), 0.5), vec3(0.001)), vec3(0.85));
}
void main() {
  vec4 paint = texture2D(uSkin, vUv);
  if (paint.a < 0.4 || vWorldPos.y > uCut) discard;
  vec3 base = mix(paint.rgb, recolour(paint.rgb, vec3(0.5), uTone.rgb), uTone.a);
  vec3 view = vec3(0.0, 0.0, 1.0);
  vec3 n = normalize(vWorldNormal);
  if (dot(n, view) < 0.0) n = -n;
  vec3 torch = normalize(vec3(-0.5, 0.6, 1.0));
  float lit = clamp(dot(n, torch), 0.0, 1.0);
  vec3 col = base * (0.42 + 0.78 * lit);
  col += pow(clamp(dot(n, normalize(torch + view)), 0.0, 1.0), 40.0) * 0.12;
  col += pow(1.0 - clamp(dot(n, view), 0.0, 1.0), 4.0) * vec3(0.10, 0.12, 0.15);
  gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}
`

const DEPTH_VERT = `
varying vec3 vWorldPos;
void main() {
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vWorldPos = wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`

const DEPTH_FRAG = `
uniform float uCut;
varying vec3 vWorldPos;
void main() {
  if (vWorldPos.y > uCut) discard;
  gl_FragColor = vec4(0.0);
}
`

const MASK_VERT = `
varying vec2 vUv;
varying vec3 vWorldPos;
void main() {
  vUv = uv;
  vec4 wp = modelMatrix * vec4(position, 1.0);
  vWorldPos = wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`

const MASK_FRAG = `
uniform sampler2D uMask;
uniform float uCut;
varying vec2 vUv;
varying vec3 vWorldPos;
void main() {
  if (vWorldPos.y > uCut) discard;
  float g = texture2D(uMask, vUv).g;
  gl_FragColor = vec4(g, g, g, 1.0);
}
`

function readRow(row, y) {
  if (!Array.isArray(row) || row.length < AT.length) return 0
  let i = 0
  while (i < AT.length - 2 && y > AT[i + 1]) i++
  const a = AT[i], b = AT[i + 1]
  const t = Math.max(0, Math.min(1, (y - a) / (b - a)))
  return row[i] + (row[i + 1] - row[i]) * t
}

function parseHexToSrgbVec(hex, out) {
  const s = String(hex || '#38261c').replace('#', '')
  const n = s.length === 3
    ? parseInt(s[0] + s[0] + s[1] + s[1] + s[2] + s[2], 16)
    : parseInt(s.slice(0, 6), 16)
  if (Number.isNaN(n)) return out.set(0.22, 0.15, 0.11)
  return out.set(((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255)
}

function rgbFloatToHex(rgb) {
  const toByte = v => Math.max(0, Math.min(255, Math.round((Number(v) || 0) * 255))).toString(16).padStart(2, '0')
  return `#${toByte(rgb[0])}${toByte(rgb[1])}${toByte(rgb[2])}`
}

function buildNeckTorsoShieldGeometry(THREE, fit) {
  const positions = []
  const indices = []
  const pushQuad = (a, b, c, d) => { indices.push(a, b, c, a, c, d) }
  const addVert = (x, y, z) => {
    const idx = positions.length / 3
    positions.push(x, y, z)
    return idx
  }
  const w = Number(fit?.w) || 0.575
  const eye = Number(fit?.eye) || 0.19
  const chin = Number(fit?.chin) || -0.17
  const loY = Array.isArray(fit?.lo) ? Number(fit.lo[1]) : -0.5
  const chinY = (chin - eye) / w
  const collarY = Math.max(chin - 0.02 * w, loY + 0.06 * w) / w - eye / w

  const neckTop = Math.max(chinY, AT[0] - 0.04)
  const neckBot = Math.min(neckTop - 0.12, collarY - 0.15)
  const neckR = 0.25
  const nTopRing = []
  const nBotRing = []
  for (let s = 0; s < 16; s++) {
    const a = (s / 16) * Math.PI * 2
    const x = Math.cos(a) * neckR
    const z = -0.04 + Math.sin(a) * 0.20
    nTopRing.push(addVert(x, neckTop, z))
    nBotRing.push(addVert(x, neckBot, z))
  }
  for (let s = 0; s < 16; s++) {
    const s2 = (s + 1) % 16
    pushQuad(nBotRing[s], nBotRing[s2], nTopRing[s2], nTopRing[s])
  }

  const shY0 = collarY
  const shY1 = -2.5
  const xs = [-1.35, -0.55, 0.55, 1.35]
  const zs = [0.08, 0.12, 0.12, 0.08]
  const topRow = xs.map((x, idx) => addVert(x, shY0, zs[idx]))
  const botRow = xs.map((x, idx) => addVert(x, shY1, zs[idx]))
  for (let k = 0; k < xs.length - 1; k++) {
    pushQuad(botRow[k], botRow[k + 1], topRow[k + 1], topRow[k])
  }

  const geo = new THREE.BufferGeometry()
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geo.setIndex(indices)
  return geo
}

function buildFallbackHeadHullGeometry(THREE, fit) {
  const positions = []
  const indices = []
  const pushQuad = (a, b, c, d) => { indices.push(a, b, c, a, c, d) }
  const addVert = (x, y, z) => {
    const idx = positions.length / 3
    positions.push(x, y, z)
    return idx
  }
  const segs = 24
  const w = Number(fit?.w) || 0.575
  const eye = Number(fit?.eye) || 0.19
  const chin = Number(fit?.chin) || -0.17
  const crown = Number(fit?.crown) || 0.533
  const chinY = (chin - eye) / w
  const rings = []
  const sliceAt = (y, rx, fz, bz, inset) => {
    const cz = (fz + bz) * 0.5
    const rz = Math.max(0.05, (fz - bz) * 0.5 * inset)
    const rxEff = Math.max(0.05, rx * inset)
    const ring = []
    for (let s = 0; s < segs; s++) {
      const a = (s / segs) * Math.PI * 2
      ring.push(addVert(Math.cos(a) * rxEff, y, cz + Math.sin(a) * rz))
    }
    return ring
  }
  const w0 = Math.max(0.4, readRow(fit?.wide, -0.2) * 0.5)
  const f0 = readRow(fit?.deepF, -0.2)
  const b0 = readRow(fit?.deepB, -0.2)
  if (chinY < AT[0] - 0.02) rings.push(sliceAt(chinY, w0 * 0.62, f0 * 0.78, b0 * 0.75, 0.97))
  for (let k = 0; k < AT.length; k++) {
    const y = AT[k]
    if (y >= crown) break
    const inset = y > 0.12 ? 0.90 : 0.97
    const halfW = Math.max(0.06, Number(fit?.wide?.[k] ?? 0.7) * 0.5)
    rings.push(sliceAt(y, halfW, Number(fit?.deepF?.[k] ?? 0.45), Number(fit?.deepB?.[k] ?? -0.45), inset))
  }
  const crownCap = addVert(0, crown * 0.94, ((f0 + b0) * 0.5) * 0.5)
  const chinCap = addVert(0, chinY, (f0 + b0) * 0.5)
  for (let r = 0; r < rings.length - 1; r++) {
    for (let s = 0; s < segs; s++) pushQuad(rings[r][s], rings[r][(s + 1) % segs], rings[r + 1][(s + 1) % segs], rings[r + 1][s])
  }
  if (rings.length) {
    const bot = rings[0], top = rings[rings.length - 1]
    for (let s = 0; s < segs; s++) {
      indices.push(chinCap, bot[(s + 1) % segs], bot[s])
      indices.push(crownCap, top[s], top[(s + 1) % segs])
    }
  }
  const geo = new THREE.BufferGeometry()
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geo.setIndex(indices)
  return geo
}

export function createHauntHairRig({THREE, renderer, glbLoader, readTemplateBytes, makeBlobUrl}) {
  let fitData = {hairs: [], heads: [], hats: {}}
  try {
    const raw = readTemplateBytes('haunt-things-fit-json')
    if (raw) fitData = JSON.parse(new TextDecoder().decode(raw))
  } catch { /* ignore */ }

  const stage = new THREE.Scene()
  const half = SPAN * 0.5
  const cam = new THREE.OrthographicCamera(-half, half, half, -half, 0.1, 12)
  cam.position.set(0, MIDDLE_Y, 6)
  cam.lookAt(0, MIDDLE_Y, 0)
  cam.updateMatrixWorld()

  const rt = new THREE.WebGLRenderTarget(SIZE, SIZE, {
    depthBuffer: true,
    stencilBuffer: false,
    minFilter: THREE.LinearFilter,
    magFilter: THREE.LinearFilter,
    format: THREE.RGBAFormat,
  })
  if (rt.texture && THREE.NoColorSpace) rt.texture.colorSpace = THREE.NoColorSpace

  const makeOutCanvas = () => {
    const c = document.createElement('canvas')
    c.width = SIZE
    c.height = SIZE
    return c
  }
  const backCanvas = makeOutCanvas()
  const frontCanvas = makeOutCanvas()
  const backCtx = backCanvas.getContext('2d')
  const frontCtx = frontCanvas.getContext('2d')
  const backImgData = backCtx.createImageData(SIZE, SIZE)
  const frontImgData = frontCtx.createImageData(SIZE, SIZE)
  const rawBuf = new Uint8Array(SIZE * SIZE * 4)

  const depthMat = new THREE.ShaderMaterial({
    vertexShader: DEPTH_VERT,
    fragmentShader: DEPTH_FRAG,
    uniforms: {uCut: {value: 100000}},
    colorWrite: false,
    depthWrite: true,
    depthTest: true,
    side: THREE.DoubleSide,
  })

  const texLoader = new THREE.TextureLoader()
  const hairAssetCache = new Map()
  const hatAssetCache = new Map()
  const headAssetCache = new Map()
  const maskRenderCache = new Map()
  const savedClearColor = new THREE.Color()
  const tmpColorVec = new THREE.Vector3()
  let disposed = false

  function normHeadIdx(headIdx) {
    const list = fitData?.heads
    if (!Array.isArray(list) || !list.length) return 0
    return ((Number.isInteger(headIdx) ? headIdx : 0) % list.length + list.length) % list.length
  }

  function getHeadFit(headIdx) {
    const list = fitData?.heads
    if (!Array.isArray(list) || !list.length) return null
    return list[normHeadIdx(headIdx)] || null
  }

  function hasHatModel(pNum) {
    return Boolean(fitData?.hats?.[pNum])
  }

  function computeHatParams(headIdx, pNum, hasHair) {
    const fit = getHeadFit(headIdx)
    const meta = fitData?.hats?.[pNum]
    if (!fit || !meta) return null
    const isHelmet = Boolean(meta.isHelmet || pNum === 35)
    const w = Number(fit.w) || 0.575
    const mz = ((Number(fit.front) || 0) + (Number(fit.back) || 0)) * 0.5
    const crown = Number(fit.crown) || 0.533
    const line = crown * 0.42
    const wide = readRow(fit.wide, line)
    const deepF = readRow(fit.deepF, line)
    const deepB = readRow(fit.deepB, line)
    const deep = deepF - deepB
    const mid = (deepF + deepB) * 0.5
    const cutY = isHelmet ? 0.42 : (line + 0.05)
    if (isHelmet) {
      const face = ((Number(fit.front) || 0) - mz) / w
      return {isHelmet: true, scale: 1, pos: [0, 0, face + 0.75], cutY}
    }
    const scale = Math.max(wide * 1.1, deep * 0.94) * (hasHair ? 1.05 : 1.0)
    return {isHelmet: false, scale, pos: [0, line, mid + 0.08], cutY}
  }

  function resolveHairColorHex(headIdx, hairColorIndex, hairColors) {
    const idx = ((Number(hairColorIndex) || 0) % hairColors.length + hairColors.length) % hairColors.length
    if (idx > 0 && hairColors[idx]?.hex) return hairColors[idx].hex
    const fit = getHeadFit(headIdx)
    if (Array.isArray(fit?.hairTone) && fit.hairTone.length >= 3) return rgbFloatToHex(fit.hairTone)
    return '#38261c'
  }

  function makeThingMaterial(skin, toneAlpha) {
    return new THREE.ShaderMaterial({
      vertexShader: THING_VERT,
      fragmentShader: THING_FRAG,
      uniforms: {
        uSkin: {value: skin},
        uTone: {value: new THREE.Vector4(0.22, 0.15, 0.11, toneAlpha)},
        uCut: {value: 100000},
        uNormalMat: {value: new THREE.Matrix3()},
      },
      side: THREE.DoubleSide,
      transparent: false,
      depthWrite: true,
      depthTest: true,
    })
  }

  function loadThingAsset(cache, key, glbId, skinId, skinMime, toneAlpha) {
    if (cache.has(key)) return cache.get(key)
    const p = (async () => {
      const glbUrl = makeBlobUrl(glbId, 'model/gltf-binary')
      const skinUrl = makeBlobUrl(skinId, skinMime)
      if (!glbUrl || !skinUrl) return null
      const [gltf, skin] = await Promise.all([
        glbLoader.loadAsync(glbUrl).catch(() => null),
        texLoader.loadAsync(skinUrl).catch(() => null),
      ])
      if (!gltf?.scene || !skin || disposed) {
        skin?.dispose?.()
        return null
      }
      skin.colorSpace = THREE.NoColorSpace
      skin.wrapS = THREE.RepeatWrapping
      skin.wrapT = THREE.RepeatWrapping
      skin.flipY = true
      skin.needsUpdate = true

      const mat = makeThingMaterial(skin, toneAlpha)
      const root = gltf.scene
      const geometries = []
      root.traverse(o => {
        if (!o.isMesh) return
        o.material = mat
        o.renderOrder = 1
        o.frustumCulled = false
        if (o.geometry) geometries.push(o.geometry)
      })
      return {root, mat, skin, geometries}
    })()
    cache.set(key, p)
    return p
  }

  function loadHairAsset(slug) {
    return loadThingAsset(hairAssetCache, slug, `haunt-hair-${slug}-glb`, `haunt-hair-${slug}-skin`, 'image/png', 1)
  }

  function loadHatAsset(pNum) {
    const meta = fitData?.hats?.[pNum]
    if (!meta) return Promise.resolve(null)
    return loadThingAsset(hatAssetCache, pNum, `haunt-hat-${pNum}-glb`, `haunt-hat-${pNum}-skin`, meta.mime || 'image/jpeg', 0)
  }

  function loadHeadAsset(headIdx) {
    const idx = normHeadIdx(headIdx)
    if (headAssetCache.has(idx)) return headAssetCache.get(idx)
    const p = (async () => {
      const fit = getHeadFit(idx)
      const hasHairTone = Boolean(Array.isArray(fit?.hairTone) && fit.hairTone.length >= 3)
      const glbUrl = makeBlobUrl(`haunt-head-${idx}-glb`, 'model/gltf-binary')
      const maskUrl = hasHairTone ? makeBlobUrl(`haunt-head-${idx}-mask`, 'image/png') : null
      const [gltf, maskTex] = await Promise.all([
        glbUrl ? glbLoader.loadAsync(glbUrl).catch(() => null) : Promise.resolve(null),
        maskUrl ? texLoader.loadAsync(maskUrl).catch(() => null) : Promise.resolve(null),
      ])
      if (disposed) {
        maskTex?.dispose?.()
        return null
      }
      if (maskTex) {
        maskTex.colorSpace = THREE.NoColorSpace
        maskTex.wrapS = THREE.ClampToEdgeWrapping
        maskTex.wrapT = THREE.ClampToEdgeWrapping
        maskTex.flipY = true
        maskTex.needsUpdate = true
      }

      const w = Number(fit?.w) || 0.575
      const s = 1 / w
      const mz = ((Number(fit?.front) || 0) + (Number(fit?.back) || 0)) * 0.5
      const eye = Number(fit?.eye) || 0.19

      const group = new THREE.Group()
      const headMeshes = []
      const geometries = []
      if (gltf?.scene) {
        const headRoot = gltf.scene
        headRoot.scale.set(s, s, s)
        headRoot.position.set(0, -eye * s, -mz * s)
        headRoot.traverse(o => {
          if (!o.isMesh) return
          o.material = depthMat
          o.renderOrder = 0
          o.frustumCulled = false
          headMeshes.push(o)
          if (o.geometry) geometries.push(o.geometry)
        })
        group.add(headRoot)
      } else {
        const hullGeo = buildFallbackHeadHullGeometry(THREE, fit)
        geometries.push(hullGeo)
        const hullMesh = new THREE.Mesh(hullGeo, depthMat)
        hullMesh.renderOrder = 0
        hullMesh.frustumCulled = false
        headMeshes.push(hullMesh)
        group.add(hullMesh)
      }

      const shieldGeo = buildNeckTorsoShieldGeometry(THREE, fit)
      geometries.push(shieldGeo)
      const shieldMesh = new THREE.Mesh(shieldGeo, depthMat)
      shieldMesh.renderOrder = 0
      shieldMesh.frustumCulled = false
      group.add(shieldMesh)

      const maskMat = maskTex ? new THREE.ShaderMaterial({
        vertexShader: MASK_VERT,
        fragmentShader: MASK_FRAG,
        uniforms: {uMask: {value: maskTex}, uCut: {value: 100000}},
        side: THREE.DoubleSide,
        depthWrite: true,
        depthTest: true,
      }) : null

      return {group, headMeshes, maskTex, maskMat, geometries}
    })()
    headAssetCache.set(idx, p)
    return p
  }

  function copyFlipToCanvas(targetCtx, targetImgData) {
    const dst = targetImgData.data
    const stride = SIZE * 4
    for (let y = 0; y < SIZE; y++) {
      const srcOff = (SIZE - 1 - y) * stride
      const dstOff = y * stride
      dst.set(rawBuf.subarray(srcOff, srcOff + stride), dstOff)
    }
    targetCtx.putImageData(targetImgData, 0, 0)
  }

  async function renderHeadHairMask({headIdx = 0, cutY = 100000} = {}) {
    if (disposed) return null
    const idx = normHeadIdx(headIdx)
    const cutKey = cutY < 1000 ? cutY.toFixed(3) : 'none'
    const cacheKey = `${idx}:${cutKey}`
    if (maskRenderCache.has(cacheKey)) return maskRenderCache.get(cacheKey)

    const headAsset = await loadHeadAsset(idx)
    if (disposed || !headAsset?.maskMat || !headAsset.headMeshes.length) return null

    headAsset.maskMat.uniforms.uCut.value = cutY < 1000 ? cutY : 100000
    for (const m of headAsset.headMeshes) m.material = headAsset.maskMat

    const prevTarget = renderer.getRenderTarget()
    renderer.getClearColor(savedClearColor)
    const prevClearAlpha = renderer.getClearAlpha()
    const prevAutoClear = renderer.autoClear

    const headRoot = headAsset.headMeshes[0].parent
    stage.clear()
    stage.add(headRoot)
    let out = null
    try {
      renderer.autoClear = true
      renderer.setRenderTarget(rt)
      renderer.setClearColor(0x000000, 0)
      renderer.clear(true, true, false)
      renderer.render(stage, cam)
      renderer.readRenderTargetPixels(rt, 0, 0, SIZE, SIZE, rawBuf)
      const mask = new Uint8Array(SIZE * SIZE)
      for (let y = 0; y < SIZE; y++) {
        const srcRow = (SIZE - 1 - y) * SIZE * 4
        const dstRow = y * SIZE
        for (let x = 0; x < SIZE; x++) {
          mask[dstRow + x] = rawBuf[srcRow + x * 4]
        }
      }
      out = {width: SIZE, height: SIZE, mask}
      maskRenderCache.set(cacheKey, out)
    } finally {
      stage.remove(headRoot)
      headAsset.group.add(headRoot)
      for (const m of headAsset.headMeshes) m.material = depthMat
      renderer.setRenderTarget(prevTarget)
      renderer.setClearColor(savedClearColor, prevClearAlpha)
      renderer.autoClear = prevAutoClear
    }
    return out
  }

  async function renderLayers({hairSlug = null, headIdx = 0, hexColor = '#38261c', hatProfNum = null} = {}) {
    if (disposed) return null
    const validHair = Boolean(hairSlug && HAIR_SLUGS.includes(hairSlug))
    const validHat = Boolean(hatProfNum != null && hasHatModel(hatProfNum))
    if (!validHair && !validHat) return null

    const idx = normHeadIdx(headIdx)
    const hatParams = validHat ? computeHatParams(idx, hatProfNum, validHair) : null
    const cutY = hatParams ? hatParams.cutY : 100000

    const [hairAsset, hatAsset, headAsset] = await Promise.all([
      validHair ? loadHairAsset(hairSlug) : Promise.resolve(null),
      validHat ? loadHatAsset(hatProfNum) : Promise.resolve(null),
      loadHeadAsset(idx),
    ])
    if (disposed || (!hairAsset && !hatAsset)) return null

    const fit = getHeadFit(idx)
    if (hairAsset) {
      const wide02 = readRow(fit?.wide, 0.2) || 0.86
      const deepF01 = readRow(fit?.deepF, 0.1) || 0.54
      const deepB01 = readRow(fit?.deepB, 0.1) || -0.54
      const crown = Number(fit?.crown) || 0.533
      hairAsset.root.scale.set(
        Math.max(0.86, wide02) * 1.03,
        crown / 0.8025,
        ((deepF01 - deepB01) / 1.2817) * 1.04,
      )
      hairAsset.root.position.set(0, 0.02, (deepF01 + deepB01) * 0.5 + 0.04)
      hairAsset.root.rotation.set(0, 0, 0)
      hairAsset.root.updateMatrixWorld(true)
      parseHexToSrgbVec(hexColor, tmpColorVec)
      hairAsset.mat.uniforms.uTone.value.set(tmpColorVec.x, tmpColorVec.y, tmpColorVec.z, 1)
      hairAsset.mat.uniforms.uCut.value = cutY
      hairAsset.mat.uniforms.uNormalMat.value.getNormalMatrix(hairAsset.root.matrixWorld)
    }

    if (hatAsset && hatParams) {
      hatAsset.root.scale.set(hatParams.scale, hatParams.scale, hatParams.scale)
      hatAsset.root.position.set(hatParams.pos[0], hatParams.pos[1], hatParams.pos[2])
      hatAsset.root.rotation.set(0, 0, 0)
      hatAsset.root.updateMatrixWorld(true)
      hatAsset.mat.uniforms.uTone.value.set(0, 0, 0, 0)
      hatAsset.mat.uniforms.uCut.value = 100000
      hatAsset.mat.uniforms.uNormalMat.value.getNormalMatrix(hatAsset.root.matrixWorld)
    }

    depthMat.uniforms.uCut.value = cutY
    stage.clear()
    if (hairAsset) stage.add(hairAsset.root)
    if (hatAsset) stage.add(hatAsset.root)

    const prevTarget = renderer.getRenderTarget()
    renderer.getClearColor(savedClearColor)
    const prevClearAlpha = renderer.getClearAlpha()
    const prevAutoClear = renderer.autoClear

    try {
      renderer.autoClear = true
      renderer.setRenderTarget(rt)
      renderer.setClearColor(0x000000, 0)

      // Pass 1: full hair + hat behind head/neck/chest
      renderer.clear(true, true, false)
      renderer.render(stage, cam)
      renderer.readRenderTargetPixels(rt, 0, 0, SIZE, SIZE, rawBuf)
      copyFlipToCanvas(backCtx, backImgData)

      // Pass 2: exact cut 3D head occluder + neck/chest shield + hair + hat
      if (headAsset?.group) stage.add(headAsset.group)
      renderer.clear(true, true, false)
      renderer.render(stage, cam)
      renderer.readRenderTargetPixels(rt, 0, 0, SIZE, SIZE, rawBuf)
      copyFlipToCanvas(frontCtx, frontImgData)
      if (headAsset?.group) stage.remove(headAsset.group)
    } finally {
      if (hairAsset) stage.remove(hairAsset.root)
      if (hatAsset) stage.remove(hatAsset.root)
      renderer.setRenderTarget(prevTarget)
      renderer.setClearColor(savedClearColor, prevClearAlpha)
      renderer.autoClear = prevAutoClear
    }

    return {backCanvas, frontCanvas, cutY, has3DHat: Boolean(hatAsset)}
  }

  function dispose() {
    if (disposed) return
    disposed = true
    rt.dispose()
    depthMat.dispose()
    maskRenderCache.clear()
    const disposeThingCache = cache => {
      for (const p of cache.values()) {
        p.then(asset => {
          if (!asset) return
          asset.mat?.dispose?.()
          asset.skin?.dispose?.()
          for (const g of asset.geometries || []) g.dispose?.()
        }).catch(() => {})
      }
      cache.clear()
    }
    disposeThingCache(hairAssetCache)
    disposeThingCache(hatAssetCache)
    for (const p of headAssetCache.values()) {
      p.then(asset => {
        if (!asset) return
        asset.maskMat?.dispose?.()
        asset.maskTex?.dispose?.()
        for (const g of asset.geometries || []) g.dispose?.()
      }).catch(() => {})
    }
    headAssetCache.clear()
  }

  return {
    getHeadFit,
    hasHatModel,
    computeHatParams,
    resolveHairColorHex,
    renderHeadHairMask,
    renderLayers,
    dispose,
  }
}
