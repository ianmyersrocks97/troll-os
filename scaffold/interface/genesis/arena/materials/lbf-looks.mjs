// Little Boyfriend APK v0.16.0 Material Looks runtime + registry for HexGenieOS WebGL2 post-processing.
// Runs all 24 LB multi-pass GLSL looks + Clean 3D ('original') alongside native HexGenieOS 'ascii' and 'engraved' modes.
import {LBF_MANIFEST, LBF_SHADERS, LBF_TEXTURES} from './lbf-shader-pack.mjs'

export const DEFAULT_LOOK_ID = 'ascii'
export const LOOK_STORAGE_KEY = 'hexgenie-worldtree-look'
export const LOOK_AMT_DEFAULT = 1
export const LOOK_AMT_MIN = 0
export const LOOK_AMT_MAX = 2
export const LOOK_SIZE_DEFAULT = 1
export const LOOK_SIZE_MIN = 0.25
export const LOOK_SIZE_MAX = 4

export const LOOK_GROUPS = Object.freeze([
  {id: 'native', label: 'ASCII & Clean'},
  {id: 'ink',    label: 'Illustration & Ink'},
  {id: 'paint',  label: 'Paint & Sculpt'},
  {id: 'craft',  label: 'Textiles & Craft'},
])

const GROUP_BY_ID = Object.freeze({
  ascii: 'native',
  engraved: 'native',
  original: 'native',
  ascii_mosaic: 'native',
  anime_cel: 'ink',
  printed_comic: 'ink',
  graphite: 'ink',
  crosshatch_ink: 'ink',
  linocut: 'ink',
  wax_crayon: 'ink',
  gouache: 'paint',
  watercolor: 'paint',
  kuwahara_oil: 'paint',
  clay: 'paint',
  paper_cutout: 'paint',
  stained_glass: 'paint',
  mosaic_tiles: 'paint',
  felt: 'craft',
  knit: 'craft',
  cross_stitch: 'craft',
  burlap: 'craft',
  corduroy: 'craft',
  embroidery: 'craft',
  crochet: 'craft',
  cardboard: 'craft',
  toy_bricks: 'craft',
  soft_pixel: 'craft',
})

const HINT_BY_ID = Object.freeze({
  ascii: 'Six alphabets with 300 directional material patterns',
  engraved: '95-glyph engraved press',
  original: 'Pure 3D PBR + bloom',
  ascii_mosaic: 'LB 8×12 glyph mosaic',
  anime_cel: 'Cel bands + ink lines',
  printed_comic: 'Halftone comic print',
  graphite: 'Cross-hatched pencil',
  crosshatch_ink: 'Pen & ink hatching',
  linocut: 'Carved block print',
  wax_crayon: 'Crayon on paper tooth',
  gouache: 'Brush-stroke gouache',
  watercolor: 'Pooled pigment wash',
  kuwahara_oil: 'Oil Kuwahara strokes',
  clay: 'Sculpted plasticine',
  paper_cutout: 'Layered craft paper',
  stained_glass: 'Leaded Voronoi glass',
  mosaic_tiles: 'Grouted ceramic tiles',
  felt: 'Wool felt fibers',
  knit: 'Chunky yarn knit',
  cross_stitch: 'Aida cloth X-stitch',
  burlap: 'Woven jute threads',
  corduroy: 'Ribbed corduroy wale',
  embroidery: 'Satin-stitch thread',
  crochet: 'Looped crochet yarn',
  cardboard: 'Corrugated kraft board',
  toy_bricks: 'Studded toy bricks',
  soft_pixel: 'Soft retro pixels',
})

const DEFAULT_SIZE_BY_ID = Object.freeze({
  cardboard: 0.5,
  corduroy: 0.5,
})

export const NATIVE_LOOKS = Object.freeze([
  Object.freeze({id: 'ascii', name: 'Symbols', group: 'native', hint: HINT_BY_ID.ascii, kind: 'native-ascii', status: 'ship', defaultSize: LOOK_SIZE_DEFAULT, passes: [], textures: [], cell: null, surface: null}),
  Object.freeze({id: 'engraved', name: 'Engraved', group: 'native', hint: HINT_BY_ID.engraved, kind: 'native-engraved', status: 'ship', defaultSize: LOOK_SIZE_DEFAULT, passes: [], textures: [], cell: null, surface: null}),
  Object.freeze({id: 'original', name: 'Clean 3D', group: 'native', hint: HINT_BY_ID.original, kind: 'clean-3d', status: 'ship', defaultSize: LOOK_SIZE_DEFAULT, passes: [], textures: [], cell: null, surface: null}),
])

export const LBF_LOOKS = Object.freeze(
  LBF_MANIFEST.materials
    .filter(m => m.id !== 'original' && Array.isArray(m.passes) && m.passes.length > 0)
    .map(m => Object.freeze({
      id: m.id,
      name: m.name || m.id,
      group: GROUP_BY_ID[m.id] || 'craft',
      hint: HINT_BY_ID[m.id] || (m.status === 'candidate' ? 'LB lab filter' : 'LB filter'),
      kind: 'lbf',
      status: m.status || 'ship',
      defaultSize: DEFAULT_SIZE_BY_ID[m.id] ?? LOOK_SIZE_DEFAULT,
      passes: Object.freeze(m.passes.map(p => Object.freeze({
        frag: p.frag,
        scale: Math.max(0.125, Math.min(1, Number(p.scale) || 1)),
        grid: Boolean(p.grid),
        surf: Boolean(p.surf),
      }))),
      textures: Object.freeze([...(m.textures || [])]),
      cell: Array.isArray(m.cell) && m.cell.length === 2 ? Object.freeze([m.cell[0], m.cell[1]]) : null,
      surface: m.surface || null,
    }))
)

export const GAME_LOOKS = Object.freeze([...NATIVE_LOOKS, ...LBF_LOOKS])
export const LOOK_IDS = Object.freeze(GAME_LOOKS.map(l => l.id))
export const LOOK_BY_ID = Object.freeze(Object.fromEntries(GAME_LOOKS.map(l => [l.id, l])))

export function normalizeLookId(id) {
  return typeof id === 'string' && id in LOOK_BY_ID ? id : DEFAULT_LOOK_ID
}

export function getLook(id) {
  return LOOK_BY_ID[normalizeLookId(id)]
}

export function isNativeAsciiLook(id) {
  const clean = normalizeLookId(id)
  return clean === 'ascii' || clean === 'engraved'
}

export function nextLookId(id, delta = 1) {
  const idx = LOOK_IDS.indexOf(normalizeLookId(id))
  const step = delta >= 0 ? 1 : -1
  return LOOK_IDS[(idx + step + LOOK_IDS.length) % LOOK_IDS.length]
}

export function clampLookAmt(v) {
  const n = Number(v)
  return Number.isFinite(n) ? Math.min(LOOK_AMT_MAX, Math.max(LOOK_AMT_MIN, n)) : LOOK_AMT_DEFAULT
}

export function clampLookSize(v) {
  const n = Number(v)
  return Number.isFinite(n) ? Math.min(LOOK_SIZE_MAX, Math.max(LOOK_SIZE_MIN, n)) : LOOK_SIZE_DEFAULT
}

export function defaultLookSize(id) {
  return getLook(id).defaultSize ?? LOOK_SIZE_DEFAULT
}

export function readSavedLook(storage) {
  try {
    const raw = storage?.getItem?.(LOOK_STORAGE_KEY)
    if (!raw) return {id: DEFAULT_LOOK_ID, amt: LOOK_AMT_DEFAULT, size: LOOK_SIZE_DEFAULT}
    const parsed = raw.startsWith('{') ? JSON.parse(raw) : {id: raw}
    const id = normalizeLookId(parsed?.id)
    return {
      id,
      amt: clampLookAmt(parsed?.amt),
      size: parsed?.size !== undefined ? clampLookSize(parsed.size) : defaultLookSize(id),
    }
  } catch {
    return {id: DEFAULT_LOOK_ID, amt: LOOK_AMT_DEFAULT, size: LOOK_SIZE_DEFAULT}
  }
}

export function saveLook(storage, {id, amt = LOOK_AMT_DEFAULT, size = LOOK_SIZE_DEFAULT}) {
  try {
    storage?.setItem?.(LOOK_STORAGE_KEY, JSON.stringify({
      id: normalizeLookId(id),
      amt: +clampLookAmt(amt).toFixed(3),
      size: +clampLookSize(size).toFixed(3),
    }))
    return true
  } catch {
    return false
  }
}

/** Exact port of LB MaterialGrid.cellPx / count (MaterialRegistry.kt). */
export function materialCellPx(cell, shortEdge, size = 1) {
  const base = Math.max(4, Math.round(cell * shortEdge / 1080))
  const s = clampLookSize(size)
  if (s === 1) return base
  const cap = Math.max(4, Math.round(shortEdge * 2 / 15))
  return Math.max(4, Math.min(Math.round(cell * shortEdge / 1080 * s), cap))
}

export function materialGridCount(px, cellPx) {
  return Math.ceil(px / Math.max(1, cellPx))
}

export function isAtlasTexture(path) {
  const base = String(path || '').split('/').pop() || ''
  return base.startsWith('atlas_')
}

export function passDeclaresAmt(fragSrc) {
  return /\buniform\s+float\s+uAmt\b/.test(String(fragSrc || ''))
}

export function passDeclaresMatSize(fragSrc) {
  return /\buniform\s+float\s+uMatSize\b/.test(String(fragSrc || ''))
}

const RAW_VERT = /* glsl */`
precision highp float;
attribute vec3 position;
attribute vec2 uv;
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`

const COPY_FRAG = /* glsl */`
precision mediump float;
uniform sampler2D uSrc;
varying vec2 vUv;
void main() {
  gl_FragColor = vec4(texture2D(uSrc, vUv).rgb, 1.0);
}
`

const MIX_FRAG = /* glsl */`
precision mediump float;
uniform sampler2D uSrc;
uniform sampler2D uMat;
uniform float uAmt;
varying vec2 vUv;
void main() {
  vec4 m = texture2D(uMat, vUv);
  gl_FragColor = vec4(clamp(mix(texture2D(uSrc, vUv).rgb, m.rgb, uAmt), 0.0, 1.0), 1.0);
}
`

/** Assembles a GLSL ES 1.00 fragment shader matching LB MaterialShaderSource byte-for-byte. */
export function assembleLookFragment(passSpec, {highp = true} = {}) {
  const common = LBF_SHADERS['common.glsl'] || ''
  const raw = LBF_SHADERS[passSpec.frag]
  if (!raw) throw Error('Unknown LB shader pass: ' + passSpec.frag)
  const passBody = highp ? raw : raw.replaceAll('precision highp float;', 'precision mediump float;')
  if (passSpec.surf) {
    const rawLib = LBF_SHADERS['surface.glsl'] || ''
    const lib = highp ? rawLib : rawLib.replaceAll('precision highp float;', 'precision mediump float;')
    const main = LBF_SHADERS['surface_main.glsl'] || ''
    return 'precision mediump float;\n#define LBF_SURFACE 0\n' + common + '\n' + lib + '\n' + passBody + '\n' + main
  }
  return 'precision mediump float;\n' + common + '\n' + passBody
}

function makePlaceholderTexture(THREE, atlas) {
  const data = new Uint8Array(atlas ? [0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 0, 0, 255] : [128, 128, 128, 255, 128, 128, 128, 255, 128, 128, 128, 255, 128, 128, 128, 255])
  const t = new THREE.DataTexture(data, 2, 2, THREE.RGBAFormat)
  t.colorSpace = THREE.NoColorSpace
  t.flipY = false
  t.generateMipmaps = !atlas
  t.minFilter = atlas ? THREE.LinearFilter : THREE.LinearMipmapLinearFilter
  t.magFilter = THREE.LinearFilter
  t.wrapS = t.wrapT = atlas ? THREE.ClampToEdgeWrapping : THREE.RepeatWrapping
  t.needsUpdate = true
  return t
}

/**
 * WebGL2 multi-pass runner for Clean 3D + all 24 Little Boyfriend APK v0.16.0 material looks.
 * Compiles each look lazily on first selection and shares loaded PNG textures across looks.
 */
export function createMaterialLookRunner(THREE, renderer) {
  const quadGeo = new THREE.PlaneGeometry(2, 2)
  const quadMesh = new THREE.Mesh(quadGeo, null)
  quadMesh.frustumCulled = false
  const quadScene = new THREE.Scene()
  quadScene.add(quadMesh)
  const quadCam = new THREE.Camera()

  const copyMat = new THREE.RawShaderMaterial({
    vertexShader: RAW_VERT,
    fragmentShader: COPY_FRAG,
    uniforms: {uSrc: {value: null}},
    depthTest: false,
    depthWrite: false,
  })
  const mixMat = new THREE.RawShaderMaterial({
    vertexShader: RAW_VERT,
    fragmentShader: MIX_FRAG,
    uniforms: {uSrc: {value: null}, uMat: {value: null}, uAmt: {value: 1}},
    depthTest: false,
    depthWrite: false,
  })

  const gl = renderer?.getContext?.()
  const highp = gl ? (() => {
    try {
      const f = gl.getShaderPrecisionFormat(gl.FRAGMENT_SHADER, gl.HIGH_FLOAT)
      return !f || f.precision > 0 || f.rangeMax > 0
    } catch { return true }
  })() : true

  const texCache = new Map()
  const compiled = new Map()
  const ownedPlaceholders = []

  function loadMaterialTexture(relPath) {
    if (texCache.has(relPath)) return texCache.get(relPath)
    const atlas = isAtlasTexture(relPath)
    const placeholder = makePlaceholderTexture(THREE, atlas)
    ownedPlaceholders.push(placeholder)
    const entry = {texture: placeholder, ready: false, loaded: null}
    texCache.set(relPath, entry)

    const meta = LBF_TEXTURES[relPath]
    const tpl = typeof document !== 'undefined' && meta ? document.getElementById(meta.id) : null
    const b64 = tpl?.innerHTML?.trim()
    if (b64 && typeof Image !== 'undefined') {
      const img = new Image()
      img.onload = () => {
        const tex = new THREE.Texture(img)
        tex.colorSpace = THREE.NoColorSpace
        // Match Android GLUtils.texImage2D top-down row upload (critical for atlas_ascii.png & hatch/brush tiles)
        tex.flipY = false
        tex.generateMipmaps = !atlas
        tex.minFilter = atlas ? THREE.LinearFilter : THREE.LinearMipmapLinearFilter
        tex.magFilter = THREE.LinearFilter
        tex.wrapS = tex.wrapT = atlas ? THREE.ClampToEdgeWrapping : THREE.RepeatWrapping
        tex.needsUpdate = true
        entry.loaded = tex
        entry.texture = tex
        entry.ready = true
      }
      img.src = 'data:image/png;base64,' + b64
    }
    return entry
  }

  function makeTarget(w, h) {
    const rt = new THREE.WebGLRenderTarget(Math.max(1, w), Math.max(1, h), {
      type: THREE.UnsignedByteType,
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      depthBuffer: false,
      stencilBuffer: false,
    })
    rt.texture.colorSpace = THREE.NoColorSpace
    rt.texture.wrapS = rt.texture.wrapT = THREE.ClampToEdgeWrapping
    return rt
  }

  function ensureLook(id) {
    const look = getLook(id)
    if (look.kind !== 'lbf') return null
    if (compiled.has(look.id)) return compiled.get(look.id)

    const texEntries = look.textures.map(loadMaterialTexture)
    const passes = look.passes.map((p, idx) => {
      const frag = assembleLookFragment(p, {highp})
      const uniforms = {
        uSrc: {value: null},
        uTexel: {value: new THREE.Vector2(1, 1)},
        uSize: {value: new THREE.Vector2(1, 1)},
        uRef: {value: 1},
        uSeed: {value: 0.6180339},
        uMatSize: {value: 1},
        uAmt: {value: 1},
        uCell: {value: new THREE.Vector2(8, 12)},
        uGrid: {value: new THREE.Vector2(1, 1)},
      }
      for (let k = 0; k < Math.min(idx, 4); k++) uniforms['uPass' + k] = {value: null}
      for (let k = 0; k < Math.min(texEntries.length, 4); k++) uniforms['uTex' + k] = {value: texEntries[k].texture}
      const material = new THREE.RawShaderMaterial({
        vertexShader: RAW_VERT,
        fragmentShader: frag,
        uniforms,
        depthTest: false,
        depthWrite: false,
      })
      return {
        spec: p,
        material,
        hasAmt: passDeclaresAmt(LBF_SHADERS[p.frag]),
        target: null,
        w: 0,
        h: 0,
      }
    })
    const rec = {look, passes, texEntries}
    compiled.set(look.id, rec)
    return rec
  }

  function ensureSize(pass, w, h) {
    const tw = Math.max(1, w), th = Math.max(1, h)
    if (pass.target && pass.w === tw && pass.h === th) return
    pass.target?.dispose()
    pass.target = makeTarget(tw, th)
    pass.w = tw
    pass.h = th
  }

  function blit(mat, into) {
    quadMesh.material = mat
    renderer.setRenderTarget(into)
    renderer.render(quadScene, quadCam)
  }

  let tick = 0
  return {
    /** Preload/compile a look on selection so its textures start decoding immediately. */
    prepare(id) {
      try { ensureLook(id) } catch (e) { console.warn('[lbf-looks] prepare failed for', id, e) }
    },
    render({id, srcTexture, width, height, amt = 1, size = 1, into = null}) {
      const look = getLook(id)
      const w = Math.max(2, Math.round(width)), h = Math.max(2, Math.round(height))
      if (look.kind === 'clean-3d') {
        copyMat.uniforms.uSrc.value = srcTexture
        blit(copyMat, into)
        return true
      }
      const rec = ensureLook(look.id)
      if (!rec) {
        copyMat.uniforms.uSrc.value = srcTexture
        blit(copyMat, into)
        return false
      }
      tick = (tick + 1) % 997
      const seed = tick * 0.6180339
      const effAmt = clampLookAmt(amt)
      const effSize = clampLookSize(size)
      const shortEdge = Math.min(w, h)
      const cell = rec.look.cell
        ? [materialCellPx(rec.look.cell[0], shortEdge, effSize), materialCellPx(rec.look.cell[1], shortEdge, effSize)]
        : null
      const gridW = cell ? materialGridCount(w, cell[0]) : 0
      const gridH = cell ? materialGridCount(h, cell[1]) : 0

      const lastPass = rec.passes[rec.passes.length - 1]
      const needsMix = !lastPass.hasAmt && Math.abs(effAmt - 1) > 1e-3

      for (let i = 0; i < rec.passes.length; i++) {
        const p = rec.passes[i]
        const isLast = i === rec.passes.length - 1
        const pw = cell && p.spec.grid ? gridW : Math.max(1, Math.floor(w * p.spec.scale))
        const ph = cell && p.spec.grid ? gridH : Math.max(1, Math.floor(h * p.spec.scale))
        const dest = isLast && !needsMix ? into : (ensureSize(p, pw, ph), p.target)
        const u = p.material.uniforms
        u.uSrc.value = srcTexture
        for (let k = 0; k < Math.min(i, 4); k++) u['uPass' + k].value = rec.passes[k].target.texture
        for (let k = 0; k < Math.min(rec.texEntries.length, 4); k++) u['uTex' + k].value = rec.texEntries[k].texture
        u.uTexel.value.set(1 / w, 1 / h)
        u.uSize.value.set(pw, ph)
        u.uRef.value = Math.min(pw, ph) / 1080
        u.uSeed.value = seed
        u.uMatSize.value = effSize
        u.uAmt.value = effAmt
        if (cell) {
          u.uCell.value.set(cell[0], cell[1])
          u.uGrid.value.set(gridW, gridH)
        }
        blit(p.material, dest)
      }

      if (needsMix) {
        mixMat.uniforms.uSrc.value = srcTexture
        mixMat.uniforms.uMat.value = lastPass.target.texture
        mixMat.uniforms.uAmt.value = effAmt
        blit(mixMat, into)
      }
      return true
    },
    dispose() {
      for (const rec of compiled.values()) {
        for (const p of rec.passes) { p.material.dispose(); p.target?.dispose() }
      }
      compiled.clear()
      for (const e of texCache.values()) e.loaded?.dispose()
      texCache.clear()
      for (const t of ownedPlaceholders) t.dispose()
      ownedPlaceholders.length = 0
      copyMat.dispose()
      mixMat.dispose()
      quadGeo.dispose()
    },
  }
}
