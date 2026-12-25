// Reusable CharacterDiorama component: mounts a pre-generated 2D character scene background
// as a subtly curved 2.5D matte-painting backplate framed behind a foreground 3D prop socket.
// Reads strictly from embedded <template id="relief-<god>-scenes"> data URLs (zero network).
import {GUIDES} from '../../../scaffold/interface/genesis/spatial/boards.mjs'

const GUIDE_BY_ID = new Map(GUIDES.map(g => [g.id, g]))
const imageCache = new Map()

export function getScenePanelSpec(godId, sceneIndex = 4) {
  const guide = GUIDE_BY_ID.get(godId)
  if (!guide) return null
  const total = guide.frames.length
  const clamped = Math.max(1, Math.min(total, Math.round(Number(sceneIndex) || guide.first || 1)))
  const frame = guide.frames[clamped - 1]
  return {
    godId: guide.id,
    name: guide.name,
    index: clamped,
    total,
    title: frame.title,
    uv: [...frame.uv],
    id: frame.id,
  }
}

export function loadSceneBoardImage(godId) {
  if (imageCache.has(godId)) return imageCache.get(godId)
  if (typeof document === 'undefined' || typeof Image === 'undefined') {
    const miss = Promise.resolve(null)
    imageCache.set(godId, miss)
    return miss
  }
  const el = document.getElementById(`relief-${godId}-scenes`)
  const b64 = el?.content?.textContent ?? el?.innerHTML ?? ''
  if (!b64 || b64.length > 1_100_000) {
    const miss = Promise.resolve(null)
    imageCache.set(godId, miss)
    return miss
  }
  const promise = new Promise(resolve => {
    const img = new Image()
    img.onload = () => {
      if (img.naturalWidth === 1280 && img.naturalHeight === 720) resolve(img)
      else resolve(null)
    }
    img.onerror = () => resolve(null)
    img.src = 'data:image/jpeg;base64,' + b64.trim()
  })
  imageCache.set(godId, promise)
  return promise
}

export function computeAspectCrop(uv, targetAspect) {
  const [sx, sy, sw, sh] = uv
  if (!Number.isFinite(targetAspect) || targetAspect <= 0 || sw <= 0 || sh <= 0) return [sx, sy, sw, sh]
  const srcAspect = sw / sh
  if (srcAspect > targetAspect) {
    const cropW = sh * targetAspect
    return [sx + (sw - cropW) / 2, sy, cropW, sh]
  }
  if (srcAspect < targetAspect) {
    const cropH = sw / targetAspect
    return [sx, sy + (sh - cropH) / 2, sw, cropH]
  }
  return [sx, sy, sw, sh]
}

export function paintDioramaCanvas(canvas, img, spec, {accent = '#8cf4ff', title = '', subtitle = '', targetAspect = null} = {}) {
  const g = canvas?.getContext?.('2d')
  if (!g) return false
  const w = canvas.width, h = canvas.height
  g.save()
  g.fillStyle = '#0d091f'
  g.fillRect(0, 0, w, h)

  if (img && spec?.uv?.length === 4) {
    const aspect = Number.isFinite(targetAspect) && targetAspect > 0 ? targetAspect : w / Math.max(1, h)
    const [sx, sy, sw, sh] = computeAspectCrop(spec.uv, aspect)
    g.drawImage(img, sx, sy, sw, sh, 0, 0, w, h)
  } else {
    // Stylized matte-painting placeholder before decode finishes or in headless unit tests.
    const sky = g.createLinearGradient(0, 0, 0, h)
    sky.addColorStop(0, '#131032')
    sky.addColorStop(0.58, '#2f225a')
    sky.addColorStop(1, '#120d22')
    g.fillStyle = sky
    g.fillRect(0, 0, w, h)
    g.fillStyle = accent
    g.globalAlpha = 0.16
    g.beginPath()
    g.arc(w * 0.5, h * 0.42, h * 0.28, 0, Math.PI * 2)
    g.fill()
    g.globalAlpha = 0.45
    g.fillStyle = '#0a0716'
    g.beginPath()
    g.moveTo(0, h)
    g.lineTo(0, h * 0.66)
    g.lineTo(w * 0.18, h * 0.54)
    g.lineTo(w * 0.36, h * 0.68)
    g.lineTo(w * 0.52, h * 0.48)
    g.lineTo(w * 0.68, h * 0.66)
    g.lineTo(w * 0.85, h * 0.52)
    g.lineTo(w, h * 0.64)
    g.lineTo(w, h)
    g.closePath()
    g.fill()
    g.globalAlpha = 0.88
    const heading = title || spec?.title || spec?.name || ''
    if (heading) {
      g.fillStyle = '#fbf1e4'
      g.font = `700 ${Math.round(h * 0.095)}px Glyph, monospace`
      g.textAlign = 'center'
      g.textBaseline = 'middle'
      g.fillText(String(heading).slice(0, 32), w / 2, h * 0.46)
    }
    if (subtitle) {
      g.fillStyle = accent
      g.font = `600 ${Math.round(h * 0.055)}px Glyph, monospace`
      g.fillText(String(subtitle).slice(0, 40), w / 2, h * 0.58)
    }
    g.globalAlpha = 1
  }

  // Soft theme-color wash & vignette so 2D backgrounds harmonize with 3D geometry.
  const tint = g.createLinearGradient(0, 0, 0, h)
  tint.addColorStop(0, accent)
  tint.addColorStop(1, '#090612')
  g.globalAlpha = 0.16
  g.fillStyle = tint
  g.fillRect(0, 0, w, h)
  g.globalAlpha = 1

  const vig = g.createRadialGradient(w * 0.5, h * 0.48, Math.min(w, h) * 0.28, w * 0.5, h * 0.5, Math.max(w, h) * 0.66)
  vig.addColorStop(0, 'rgba(0,0,0,0)')
  vig.addColorStop(1, 'rgba(6,4,14,0.6)')
  g.fillStyle = vig
  g.fillRect(0, 0, w, h)
  g.restore()
  return true
}

function makeCurvedBackplateGeometry(THREE, radius, height, arc, segments) {
  const geo = new THREE.CylinderGeometry(radius, radius, height, segments, 1, true, Math.PI - arc / 2, arc)
  const uv = geo.attributes.uv
  if (uv) {
    // Flip horizontal U so text and artwork read left-to-right when viewed from +Z toward -Z.
    for (let i = 0; i < uv.count; i++) uv.setX(i, 1 - uv.getX(i))
    uv.needsUpdate = true
  }
  return geo
}

function makeFrameArcGeometry(THREE, radius, tube, arc, segments, yOffset) {
  const points = []
  for (let i = 0; i <= segments; i++) {
    const a = Math.PI - arc / 2 + (i / segments) * arc
    points.push(new THREE.Vector3(Math.sin(a) * radius, yOffset, Math.cos(a) * radius))
  }
  return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points), segments, tube, 6, false)
}

function createCanvas(w, h) {
  if (typeof document !== 'undefined' && document.createElement) {
    const c = document.createElement('canvas')
    c.width = w
    c.height = h
    return c
  }
  return {width: w, height: h, getContext: () => null}
}

export function createCharacterDiorama(THREE, {
  godId = 'genie',
  sceneIndex = 4,
  radius = 2.9,
  height = 1.95,
  arc = Math.PI * 0.58,
  accent = '#8cf4ff',
  frameMaterial = null,
  lean = false,
  includeLight = false,
  title = '',
  subtitle = '',
} = {}) {
  const group = new THREE.Group()
  group.name = `diorama-${godId}`

  const foreground = new THREE.Group()
  foreground.name = `diorama-foreground-${godId}`
  group.add(foreground)

  const wallAspect = (radius * arc) / Math.max(0.001, height)
  const cw = lean ? 384 : 640
  const ch = Math.max(128, Math.round(cw / Math.min(4.2, Math.max(1.4, wallAspect))))
  const canvas = createCanvas(cw, ch)
  const texture = new THREE.CanvasTexture(canvas)
  if ('SRGBColorSpace' in THREE) texture.colorSpace = THREE.SRGBColorSpace
  texture.minFilter = THREE.LinearFilter

  const backplateMat = new THREE.MeshStandardMaterial({
    map: texture,
    emissive: new THREE.Color('#ffffff'),
    emissiveMap: texture,
    emissiveIntensity: 0.48,
    roughness: 0.82,
    metalness: 0.04,
    side: THREE.BackSide,
  })
  const segs = lean ? 12 : 22
  const backplateGeo = makeCurvedBackplateGeometry(THREE, radius, height, arc, segs)
  const backplate = new THREE.Mesh(backplateGeo, backplateMat)
  backplate.name = `diorama-backplate-${godId}`
  group.add(backplate)

  const ownsFrameMat = !frameMaterial
  const frameMat = frameMaterial ?? new THREE.MeshStandardMaterial({
    color: '#6e5038',
    roughness: 0.46,
    metalness: 0.52,
  })
  const topArcGeo = makeFrameArcGeometry(THREE, radius + 0.02, 0.06, arc + 0.04, segs, height / 2)
  const botArcGeo = makeFrameArcGeometry(THREE, radius + 0.02, 0.07, arc + 0.04, segs, -height / 2)
  const postGeo = new THREE.CylinderGeometry(0.065, 0.085, height + 0.16, 8)
  const aLeft = Math.PI + arc / 2
  const aRight = Math.PI - arc / 2
  const topArc = new THREE.Mesh(topArcGeo, frameMat)
  const botArc = new THREE.Mesh(botArcGeo, frameMat)
  const leftPost = new THREE.Mesh(postGeo, frameMat)
  leftPost.position.set(Math.sin(aLeft) * radius, 0, Math.cos(aLeft) * radius)
  const rightPost = new THREE.Mesh(postGeo, frameMat)
  rightPost.position.set(Math.sin(aRight) * radius, 0, Math.cos(aRight) * radius)
  group.add(topArc, botArc, leftPost, rightPost)

  let light = null
  if (includeLight) {
    light = new THREE.PointLight(accent, 5.5, radius * 2.8)
    light.position.set(0, height * 0.2, -radius * 0.55)
    group.add(light)
  }

  let currentGod = godId
  let currentAccent = accent
  let currentTitle = title
  let currentSubtitle = subtitle
  let spec = getScenePanelSpec(currentGod, sceneIndex) ?? {
    godId: currentGod, name: currentGod, index: 1, total: 1, title: currentTitle || currentGod, uv: [0, 0, 1280, 720],
  }
  let currentImage = null
  let requestSeq = 0
  let disposed = false

  function repaint() {
    if (disposed) return
    paintDioramaCanvas(canvas, currentImage, spec, {
      accent: currentAccent,
      title: currentTitle,
      subtitle: currentSubtitle,
      targetAspect: wallAspect,
    })
    texture.needsUpdate = true
  }

  function refreshImage() {
    const seq = ++requestSeq
    currentImage = null
    repaint()
    loadSceneBoardImage(currentGod).then(img => {
      if (disposed || seq !== requestSeq || !img) return
      currentImage = img
      repaint()
    })
  }

  refreshImage()

  return {
    group,
    foreground,
    backplate,
    light,
    setScene(index) {
      if (disposed) return spec
      const next = getScenePanelSpec(currentGod, index)
      if (next) spec = next
      repaint()
      return spec
    },
    setGod(nextGodId, index = spec.index) {
      if (disposed) return spec
      const changed = nextGodId !== currentGod
      currentGod = nextGodId
      group.name = `diorama-${currentGod}`
      const next = getScenePanelSpec(currentGod, index)
      if (next) spec = next
      if (changed) refreshImage()
      else repaint()
      return spec
    },
    setAccent(colorHex) {
      if (disposed || !colorHex) return
      currentAccent = colorHex
      if (light) light.color.set(colorHex)
      repaint()
    },
    setTitle(nextTitle, nextSubtitle = '') {
      if (disposed) return
      currentTitle = String(nextTitle ?? '')
      currentSubtitle = String(nextSubtitle ?? '')
      repaint()
    },
    getInfo() {
      return {
        godId: currentGod,
        sceneIndex: spec.index,
        total: spec.total,
        title: spec.title,
        displayTitle: currentTitle,
        loaded: Boolean(currentImage),
        accent: currentAccent,
      }
    },
    dispose() {
      if (disposed) return
      disposed = true
      requestSeq++
      backplateGeo.dispose()
      topArcGeo.dispose()
      botArcGeo.dispose()
      postGeo.dispose()
      texture.dispose()
      backplateMat.dispose()
      if (ownsFrameMat) frameMat.dispose()
    },
  }
}
