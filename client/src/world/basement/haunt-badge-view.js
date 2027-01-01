// Exact 3D Hanging ID Card Viewer ported 1:1 from D:/Repos/haunt-badge/site/badge.js
// and Unity BadgePrint.cs layout/coordinates/fonts/masks/ring/pagination.
// Uses bundled Three.js r187, GLTFLoader, and gods.js bytesOf() (zero network fetches).

import {THREE} from '../stage.js'
import {GLTFLoader} from 'spatial-loader'
import {bytesOf} from '../gods.js'

// Exact constants from D:/Repos/haunt-badge/site/badge.js (1 unit = 100 card pixels, 1500 x 2200)
const W = 15
const H = 22
const HOLE_Y = 2.9
const HOLE = 0.56
const THICK = 0.17
const SCALE = 1.6 / 100
const WIRE = 0.105
const CORD = 0.13
const WINDOW = [212, 530, 1076, 764]
const LOOP = 1.9
const DROP = 0.62
const ROW_TOP = 606
const ROW_TALL = 274
const ITEMS_PER_PAGE = 4
const TOTAL_HEADS = 67

// Exact 12 hair colors from Unity PlayerCard.cs:95-100
export const HAIR_COLORS = Object.freeze([
  {name: 'Natural', hex: null},
  {name: 'Black', hex: '#1c191a'},
  {name: 'Dark brown', hex: '#38261c'},
  {name: 'Brown', hex: '#62412a'},
  {name: 'Auburn', hex: '#76341e'},
  {name: 'Ginger', hex: '#bc5c24'},
  {name: 'Blonde', hex: '#cea868'},
  {name: 'Platinum', hex: '#e8dec8'},
  {name: 'Grey', hex: '#969698'},
  {name: 'Blue', hex: '#2652be'},
  {name: 'Pink', hex: '#e05c9c'},
  {name: 'Green', hex: '#3a9e50'},
])
// Exact 7 skin tones from Unity PlayerCard.cs:101 + BadgePrint.cs:19
export const SKIN_TONES = Object.freeze([
  {name: 'Porcelain', hex: '#e8c0a8'},
  {name: 'Fair', hex: '#deb294'},
  {name: 'Light Medium', hex: '#ce9a76'},
  {name: 'Warm Medium', hex: '#b8805c'},
  {name: 'Tan', hex: '#8e5c3e'},
  {name: 'Brown', hex: '#643f2b'},
  {name: 'Deep', hex: '#3e281e'},
])
// Exact 13 hair styles from Unity Resources/Things/things.json
export const HAIR_STYLES = Object.freeze([
  'As painted', 'Short', 'Side part', 'Swept back', 'Crop', 'Afro',
  'Bob', 'Fringe bob', 'Ponytail', 'Braid', 'Long', 'Uncut', 'Mohawk',
])

function drawItemEmblem(g, item, cx, cy, r = 46) {
  const txt = `${item?.title || ''} ${item?.does || ''} ${item?.text || ''}`.toLowerCase()
  g.save()
  g.translate(cx, cy)
  g.strokeStyle = '#1b2742'
  g.fillStyle = '#8c6b33'
  g.lineWidth = 5
  g.lineCap = 'round'
  g.lineJoin = 'round'
  if (/crucifix|cross|rosary/.test(txt)) {
    g.fillStyle = '#6f4e27'
    g.fillRect(-7, -r * 0.72, 14, r * 1.44)
    g.fillRect(-r * 0.46, -r * 0.34, r * 0.92, 14)
    g.strokeRect(-7, -r * 0.72, 14, r * 1.44)
    g.strokeRect(-r * 0.46, -r * 0.34, r * 0.92, 14)
  } else if (/water|holy|flask|vial|potion|oil|bottle/.test(txt)) {
    g.fillStyle = '#5da9d6'
    g.beginPath()
    g.moveTo(-10, -r * 0.58); g.lineTo(10, -r * 0.58)
    g.lineTo(10, -r * 0.25); g.quadraticCurveTo(r * 0.55, r * 0.15, r * 0.38, r * 0.62)
    g.lineTo(-r * 0.38, r * 0.62); g.quadraticCurveTo(-r * 0.55, r * 0.15, -10, -r * 0.25)
    g.closePath(); g.fill(); g.stroke()
    g.fillStyle = '#d9f2ff'; g.fillRect(-8, -r * 0.66, 16, 10)
  } else if (/candle|flame|match|torch|flare|lantern|lamp/.test(txt)) {
    g.fillStyle = '#f5ebd1'; g.fillRect(-13, -r * 0.12, 26, r * 0.78); g.strokeRect(-13, -r * 0.12, 26, r * 0.78)
    g.fillStyle = '#f59e0b'
    g.beginPath(); g.moveTo(0, -r * 0.74); g.quadraticCurveTo(18, -r * 0.25, 0, -r * 0.12); g.quadraticCurveTo(-18, -r * 0.25, 0, -r * 0.74); g.fill(); g.stroke()
  } else if (/knife|dagger|blade|kirpan|sword|spear|iron|shiv/.test(txt)) {
    g.fillStyle = '#cbd5e1'
    g.beginPath(); g.moveTo(0, -r * 0.75); g.lineTo(12, r * 0.16); g.lineTo(-12, r * 0.16); g.closePath(); g.fill(); g.stroke()
    g.fillStyle = '#8c6b33'; g.fillRect(-20, r * 0.14, 40, 10); g.strokeRect(-20, r * 0.14, 40, 10)
    g.fillStyle = '#5a3a22'; g.fillRect(-6, r * 0.24, 12, r * 0.42)
  } else if (/book|bible|scroll|scripture|page|charter|text|letter|card/.test(txt)) {
    g.fillStyle = '#472d5e'; g.fillRect(-r * 0.48, -r * 0.58, r * 0.96, r * 1.16); g.strokeRect(-r * 0.48, -r * 0.58, r * 0.96, r * 1.16)
    g.fillStyle = '#d4af37'; g.fillRect(-r * 0.28, -r * 0.22, r * 0.56, 7); g.fillRect(-r * 0.28, 0, r * 0.56, 7)
  } else if (/mirror|glass|lens/.test(txt)) {
    g.fillStyle = '#bae6fd'; g.beginPath(); g.ellipse(0, -r * 0.12, r * 0.4, r * 0.52, 0, 0, Math.PI * 2); g.fill(); g.stroke()
    g.strokeStyle = '#8c6b33'; g.lineWidth = 8; g.beginPath(); g.moveTo(0, r * 0.4); g.lineTo(0, r * 0.75); g.stroke()
  } else if (/bell|chime|gong/.test(txt)) {
    g.fillStyle = '#d4af37'
    g.beginPath(); g.arc(0, -r * 0.2, r * 0.34, Math.PI, 0); g.lineTo(r * 0.52, r * 0.44); g.lineTo(-r * 0.52, r * 0.44); g.closePath(); g.fill(); g.stroke()
    g.beginPath(); g.arc(0, r * 0.54, 9, 0, Math.PI * 2); g.fill(); g.stroke()
  } else if (/ring|coin|token|seal|medallion|amulet|pendant|charm/.test(txt)) {
    g.fillStyle = '#d4af37'; g.beginPath(); g.arc(0, 0, r * 0.5, 0, Math.PI * 2); g.fill(); g.stroke()
    g.strokeStyle = '#1b2742'; g.lineWidth = 3; g.beginPath(); g.arc(0, 0, r * 0.28, 0, Math.PI * 2); g.stroke()
  } else if (/salt|garlic|herb|sage|incense|ash|powder/.test(txt)) {
    g.fillStyle = '#65a30d'
    for (const [dx, dy, ang] of [[-12, 12, -0.5], [12, 8, 0.5], [0, -8, 0]]) {
      g.save(); g.translate(dx, dy); g.rotate(ang); g.beginPath(); g.ellipse(0, 0, 10, 24, 0, 0, Math.PI * 2); g.fill(); g.stroke(); g.restore()
    }
  } else if (/cup|chalice|bowl|goblet/.test(txt)) {
    g.fillStyle = '#d4af37'
    g.beginPath(); g.arc(0, -r * 0.22, r * 0.4, 0, Math.PI); g.closePath(); g.fill(); g.stroke()
    g.fillRect(-6, r * 0.18, 12, r * 0.34); g.fillRect(-20, r * 0.5, 40, 10)
  } else if (/key/.test(txt)) {
    g.fillStyle = '#d4af37'; g.beginPath(); g.arc(-14, 0, 16, 0, Math.PI * 2); g.stroke()
    g.beginPath(); g.moveTo(2, 0); g.lineTo(r * 0.62, 0); g.lineTo(r * 0.62, 16); g.moveTo(r * 0.4, 0); g.lineTo(r * 0.4, 14); g.stroke()
  } else if (/shield|ward|plate/.test(txt)) {
    g.fillStyle = '#475569'
    g.beginPath(); g.moveTo(0, -r * 0.65); g.lineTo(r * 0.48, -r * 0.38); g.lineTo(r * 0.36, r * 0.22); g.lineTo(0, r * 0.68); g.lineTo(-r * 0.36, r * 0.22); g.lineTo(-r * 0.48, -r * 0.38); g.closePath(); g.fill(); g.stroke()
  } else {
    g.fillStyle = '#b45309'
    g.beginPath(); g.moveTo(0, -r * 0.62); g.lineTo(r * 0.46, 0); g.lineTo(0, r * 0.62); g.lineTo(-r * 0.46, 0); g.closePath(); g.fill(); g.stroke()
  }
  g.restore()
}

function readTemplateBytes(id) {
  try {
    return new Uint8Array(bytesOf(id))
  } catch {
    return null
  }
}

function wrapTextLines(ctx, text, maxW, maxLines = 3) {
  const words = String(text || '').split(/\s+/).filter(Boolean)
  const lines = []
  let cur = ''
  for (const word of words) {
    const test = cur ? `${cur} ${word}` : word
    if (ctx.measureText(test).width > maxW && cur) {
      lines.push(cur)
      cur = word
      if (lines.length >= maxLines) return lines
    } else {
      cur = test
    }
  }
  if (cur && lines.length < maxLines) lines.push(cur)
  return lines
}

function drawTintedMask(img, hex, w, h) {
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  const q = c.getContext('2d')
  q.drawImage(img, 0, 0, w, h)
  q.globalCompositeOperation = 'source-in'
  q.fillStyle = hex
  q.fillRect(0, 0, w, h)
  q.globalCompositeOperation = 'source-over'
  return c
}

function makeCanvasTex(w, h, draw, sharp) {
  const c = document.createElement('canvas')
  c.width = w
  c.height = h
  draw(c.getContext('2d'), w, h)
  const t = new THREE.CanvasTexture(c)
  t.colorSpace = THREE.SRGBColorSpace
  t.anisotropy = sharp
  return t
}

export function badgeItemsForBelief(imports, beliefId) {
  const all = imports?.badgeItems || []
  const bagItems = imports?.bagItems || {}
  if (!beliefId) return all
  return all.filter(it => bagItems[it.id]?.belief === beliefId)
}

export function rowAtCardPixel(px, py) {
  const row = Math.floor((py - ROW_TOP + 10) / ROW_TALL)
  return px > 160 && px < 1340 && row >= 0 && row < ITEMS_PER_PAGE ? row : -1
}

const headBoundsCache = new Map()
let hairScratchCanvas = null
let hairTintCanvas = null

function getHairScratch() {
  if (!hairScratchCanvas) {
    hairScratchCanvas = document.createElement('canvas')
    hairScratchCanvas.width = 192
    hairScratchCanvas.height = 192
  }
  return hairScratchCanvas
}

function getHairTintCanvas() {
  if (!hairTintCanvas) {
    hairTintCanvas = document.createElement('canvas')
    hairTintCanvas.width = 192
    hairTintCanvas.height = 192
  }
  return hairTintCanvas
}

function measureHeadBounds(beliefSheet, sx, sy, cellW, cellH, cacheKey) {
  if (cacheKey && headBoundsCache.has(cacheKey)) return headBoundsCache.get(cacheKey)
  const fallback = {topY: 0.22, neckY: 0.55, headH: 0.33, cx: 0.5, rx: 0.125, earRx: 0.145}
  try {
    const c = getHairScratch()
    const w = c.width, h = c.height
    const q = c.getContext('2d', {willReadFrequently: true})
    q.clearRect(0, 0, w, h)
    q.drawImage(beliefSheet, sx, sy, cellW, cellH, 0, 0, w, h)
    const data = q.getImageData(0, 0, w, h).data
    let topY = -1
    const rows = []
    for (let y = 0; y < h; y++) {
      let minX = w, maxX = -1
      const rowOff = y * w * 4
      for (let x = 0; x < w; x++) {
        if (data[rowOff + x * 4 + 3] > 40) {
          if (x < minX) minX = x
          if (x > maxX) maxX = x
        }
      }
      if (maxX >= minX) {
        if (topY < 0) topY = y
        rows.push({y, w: maxX - minX + 1, cx: (minX + maxX) * 0.5})
      }
    }
    if (topY < 0 || !rows.length) return fallback
    const neckMinY = topY + h * 0.14
    const neckMaxY = topY + h * 0.44
    let neck = null
    for (const r of rows) {
      if (r.y >= neckMinY && r.y <= neckMaxY && (!neck || r.w < neck.w)) neck = r
    }
    const rawNeckY = neck ? neck.y : Math.round(topY + h * 0.32)
    const headHPx = Math.max(h * 0.18, Math.min(h * 0.46, rawNeckY - topY))
    const sampleRow = frac => {
      const target = Math.round(topY + headHPx * frac)
      let best = null
      for (const r of rows) {
        if (!best || Math.abs(r.y - target) < Math.abs(best.y - target)) best = r
      }
      return best
    }
    const temple = sampleRow(0.28)
    const ear = sampleRow(0.50)
    let upperMaxW = temple ? temple.w : w * 0.25
    const upperMinY = topY + headHPx * 0.14
    const upperMaxY = topY + headHPx * 0.34
    for (const r of rows) {
      if (r.y >= upperMinY && r.y <= upperMaxY && r.w > upperMaxW) upperMaxW = r.w
    }
    const rx = Math.max(0.08, Math.min(0.21, (upperMaxW * 0.5) / w))
    const earRx = Math.max(rx * 1.04, Math.min(0.23, (ear ? ear.w * 0.5 : w * 0.145) / w))
    const bounds = {
      topY: topY / h,
      neckY: (topY + headHPx) / h,
      headH: headHPx / h,
      cx: (temple ? temple.cx : w * 0.5) / w,
      rx,
      earRx,
    }
    if (cacheKey) headBoundsCache.set(cacheKey, bounds)
    return bounds
  } catch {
    return fallback
  }
}

// Exact 25 hat/helmet professions where Unity PlayerCard.cs:152-155 cuts head/hair inside headgear
const HAT_CUT_PROFS = new Set([11, 18, 19, 21, 28, 33, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 54, 55, 73, 84, 87, 93, 97, 104])
const hatBandCache = new Map()

function measureHatBand(profLayer, pNum) {
  if (hatBandCache.has(pNum)) return hatBandCache.get(pNum)
  try {
    const c = getHairScratch()
    const w = c.width, h = c.height
    const q = c.getContext('2d', {willReadFrequently: true})
    q.clearRect(0, 0, w, h)
    q.drawImage(profLayer, 0, 0, w, h)
    const data = q.getImageData(0, 0, w, h).data
    const x0 = Math.round(w * 0.36)
    const x1 = Math.round(w * 0.64)
    const stripW = Math.max(1, x1 - x0 + 1)
    const maxScanY = Math.round(h * 0.45)
    let topRow = -1
    let brimRow = -1
    for (let y = 0; y <= maxScanY; y++) {
      const rowOff = y * w * 4
      let solid = 0
      for (let x = x0; x <= x1; x++) {
        if (data[rowOff + x * 4 + 3] > 120) solid++
      }
      if (solid >= stripW * 0.35) {
        if (topRow < 0) topRow = y
        if (y <= Math.min(maxScanY, topRow + Math.round(h * 0.30))) brimRow = y
      }
    }
    const res = topRow >= 0 ? {topY: topRow / h, brimY: brimRow / h} : null
    hatBandCache.set(pNum, res)
    return res
  } catch {
    return null
  }
}

function clipHairline(ctx, x0, y0, size, b) {
  const hcx = x0 + b.cx * size
  const hTop = y0 + b.topY * size
  const hH = b.headH * size
  const hEarRx = b.earRx * size
  const hBrowY = hTop + hH * 0.21
  const hTempleY = hTop + hH * 0.36
  ctx.beginPath()
  ctx.moveTo(x0, y0)
  ctx.lineTo(x0 + size, y0)
  ctx.lineTo(x0 + size, hTempleY)
  ctx.lineTo(hcx + hEarRx * 1.12, hTempleY)
  ctx.quadraticCurveTo(hcx, hBrowY + hH * 0.02, hcx - hEarRx * 1.12, hTempleY)
  ctx.lineTo(x0, hTempleY)
  ctx.closePath()
  ctx.clip()
}

function drawHairStyleOverlay(g, styleName, hexColor, dx, dy, drawSize, bounds, beliefSheet, sx, sy, cellW, cellH, hatCutY = null) {
  if (!styleName || (styleName === 'As painted' && !hexColor)) return
  const b = bounds || {topY: 0.22, neckY: 0.55, headH: 0.33, cx: 0.5, rx: 0.125, earRx: 0.145}
  const fill = hexColor || '#38261c'
  const cx = dx + b.cx * drawSize
  const topPx = dy + b.topY * drawSize
  const headH = b.headH * drawSize
  const rx = b.rx * drawSize
  const earRx = b.earRx * drawSize
  const sideRx = Math.max(rx * 1.10, earRx * 1.04)
  const browY = topPx + headH * 0.27
  const templeY = topPx + headH * 0.42
  const chinY = dy + b.neckY * drawSize

  g.save()
  if (styleName === 'As painted') {
    if (beliefSheet && beliefSheet.naturalWidth) {
      // Tint only real opaque scalp/hair pixels inside the measured upper hairline curve (zero body/background bleed)
      const tc = getHairTintCanvas()
      const tw = tc.width, th = tc.height
      const q = tc.getContext('2d')
      q.clearRect(0, 0, tw, th)
      q.globalCompositeOperation = 'source-over'
      q.globalAlpha = 1
      q.drawImage(beliefSheet, sx, sy, cellW, cellH, 0, 0, tw, th)
      q.save()
      clipHairline(q, 0, 0, tw, b)
      q.globalCompositeOperation = 'color'
      q.globalAlpha = 0.85
      q.fillStyle = fill
      q.fillRect(0, 0, tw, th)
      q.globalCompositeOperation = 'soft-light'
      q.globalAlpha = 0.35
      q.fillStyle = fill
      q.fillRect(0, 0, tw, th)
      q.restore()
      // Mask strictly to the original cell alpha so zero background pixels are ever tinted
      q.globalCompositeOperation = 'destination-in'
      q.globalAlpha = 1
      q.drawImage(beliefSheet, sx, sy, cellW, cellH, 0, 0, tw, th)
      q.globalCompositeOperation = 'source-over'
      // Clip final blit to the exact hairline region so pixels below templeY (body & profession layer) are never overwritten
      g.save()
      clipHairline(g, dx, dy, drawSize, b)
      g.drawImage(tc, dx, dy, drawSize, drawSize)
      g.restore()
    }
    g.restore()
    return
  }

  if (Number.isFinite(hatCutY)) {
    g.beginPath()
    g.rect(dx, hatCutY, drawSize, Math.max(0, dy + drawSize - hatCutY))
    g.clip()
  }

  g.fillStyle = fill
  g.strokeStyle = 'rgba(18, 12, 16, 0.72)'
  g.lineWidth = Math.max(2.5, drawSize * 0.007)
  g.lineJoin = 'round'
  const drawShape = fn => { g.beginPath(); fn(); g.closePath(); g.fill(); g.stroke() }
  const traceFullCrownCap = (crownLift, sideLift = 0.07, asym = 0) => {
    const crownY = topPx - headH * crownLift
    const shY = topPx - headH * sideLift
    g.moveTo(cx - sideRx, templeY)
    g.bezierCurveTo(cx - sideRx * 1.06, shY, cx - rx * 0.90, crownY, cx, crownY - headH * asym * 0.25)
    g.bezierCurveTo(cx + rx * 0.90, crownY - headH * asym, cx + sideRx * 1.06, shY, cx + sideRx, templeY)
  }

  switch (styleName) {
    case 'Short':
      drawShape(() => {
        traceFullCrownCap(0.13, 0.07)
        g.quadraticCurveTo(cx + rx * 0.55, browY - headH * 0.02, cx, browY)
        g.quadraticCurveTo(cx - rx * 0.55, browY - headH * 0.02, cx - sideRx, templeY)
      })
      break
    case 'Side part':
      drawShape(() => {
        traceFullCrownCap(0.16, 0.08, 0.04)
        g.quadraticCurveTo(cx + rx * 0.35, browY + headH * 0.04, cx - rx * 0.30, browY - headH * 0.02)
        g.quadraticCurveTo(cx - rx * 0.78, browY + headH * 0.02, cx - sideRx, templeY)
      })
      break
    case 'Swept back':
      drawShape(() => {
        traceFullCrownCap(0.21, 0.10)
        g.quadraticCurveTo(cx + rx * 0.65, browY - headH * 0.04, cx, browY - headH * 0.05)
        g.quadraticCurveTo(cx - rx * 0.65, browY - headH * 0.04, cx - sideRx, templeY)
      })
      break
    case 'Crop':
      drawShape(() => {
        traceFullCrownCap(0.10, 0.06)
        g.lineTo(cx + rx * 0.72, browY - headH * 0.01)
        g.lineTo(cx + rx * 0.36, browY + headH * 0.03)
        g.lineTo(cx, browY - headH * 0.03)
        g.lineTo(cx - rx * 0.36, browY + headH * 0.03)
        g.lineTo(cx - rx * 0.72, browY - headH * 0.01)
      })
      break
    case 'Afro': {
      const underHat = Number.isFinite(hatCutY)
      const afroR = underHat ? Math.max(rx * 1.16, headH * 0.40) : Math.max(rx * 1.52, headH * 0.54)
      const afroY = underHat ? Math.max(hatCutY + headH * 0.05, topPx + headH * 0.24) : topPx + headH * 0.20
      drawShape(() => {
        g.arc(cx, afroY, afroR, Math.PI * 0.74, Math.PI * 2.26)
        g.quadraticCurveTo(cx + rx * 1.04, templeY + headH * 0.08, cx + rx * 0.94, templeY)
        g.quadraticCurveTo(cx, browY - headH * 0.01, cx - rx * 0.94, templeY)
        g.quadraticCurveTo(cx - rx * 1.04, templeY + headH * 0.08, cx + Math.cos(Math.PI * 0.74) * afroR, afroY + Math.sin(Math.PI * 0.74) * afroR)
      })
      break
    }
    case 'Bob':
      drawShape(() => {
        g.moveTo(cx - earRx * 1.10, chinY + headH * 0.08)
        g.bezierCurveTo(cx - earRx * 1.28, templeY - headH * 0.04, cx - rx * 1.18, topPx - headH * 0.16, cx, topPx - headH * 0.18)
        g.bezierCurveTo(cx + rx * 1.18, topPx - headH * 0.16, cx + earRx * 1.28, templeY - headH * 0.04, cx + earRx * 1.10, chinY + headH * 0.08)
        g.quadraticCurveTo(cx + rx * 0.96, chinY + headH * 0.16, cx + rx * 0.88, chinY + headH * 0.02)
        g.quadraticCurveTo(cx + rx * 0.98, templeY + headH * 0.06, cx + rx * 0.90, browY + headH * 0.03)
        g.quadraticCurveTo(cx, browY - headH * 0.03, cx - rx * 0.90, browY + headH * 0.03)
        g.quadraticCurveTo(cx - rx * 0.98, templeY + headH * 0.06, cx - rx * 0.88, chinY + headH * 0.02)
        g.quadraticCurveTo(cx - rx * 0.96, chinY + headH * 0.16, cx - earRx * 1.10, chinY + headH * 0.08)
      })
      break
    case 'Fringe bob':
      drawShape(() => {
        g.moveTo(cx - earRx * 1.10, chinY + headH * 0.10)
        g.bezierCurveTo(cx - earRx * 1.28, templeY - headH * 0.04, cx - rx * 1.18, topPx - headH * 0.16, cx, topPx - headH * 0.18)
        g.bezierCurveTo(cx + rx * 1.18, topPx - headH * 0.16, cx + earRx * 1.28, templeY - headH * 0.04, cx + earRx * 1.10, chinY + headH * 0.10)
        g.quadraticCurveTo(cx + rx * 0.96, chinY + headH * 0.18, cx + rx * 0.88, chinY + headH * 0.04)
        g.quadraticCurveTo(cx + rx * 0.98, templeY + headH * 0.06, cx + rx * 0.90, browY + headH * 0.04)
        g.lineTo(cx - rx * 0.90, browY + headH * 0.04)
        g.quadraticCurveTo(cx - rx * 0.98, templeY + headH * 0.06, cx - rx * 0.88, chinY + headH * 0.04)
        g.quadraticCurveTo(cx - rx * 0.96, chinY + headH * 0.18, cx - earRx * 1.10, chinY + headH * 0.10)
      })
      break
    case 'Ponytail':
      drawShape(() => {
        const px = cx + rx * 0.88
        const py = topPx + headH * 0.30
        g.moveTo(px, py - headH * 0.08)
        g.bezierCurveTo(px + rx * 0.72, py - headH * 0.04, px + rx * 0.82, chinY - headH * 0.05, px + rx * 0.56, chinY + headH * 0.18)
        g.quadraticCurveTo(px + rx * 0.24, chinY - headH * 0.02, px + rx * 0.12, py + headH * 0.16)
      })
      drawShape(() => {
        traceFullCrownCap(0.13, 0.07)
        g.quadraticCurveTo(cx + rx * 0.55, browY - headH * 0.02, cx, browY)
        g.quadraticCurveTo(cx - rx * 0.55, browY - headH * 0.02, cx - sideRx, templeY)
      })
      break
    case 'Braid':
      drawShape(() => {
        traceFullCrownCap(0.13, 0.07)
        g.quadraticCurveTo(cx + rx * 0.55, browY - headH * 0.02, cx, browY)
        g.quadraticCurveTo(cx - rx * 0.55, browY - headH * 0.02, cx - sideRx, templeY)
      })
      for (let bi = 0; bi < 4; bi++) {
        const stepY = templeY + (chinY + headH * 0.28 - templeY) * ((bi + 0.35) / 4)
        drawShape(() => {
          g.ellipse(cx + rx * 0.94, stepY, rx * 0.23, headH * 0.13, bi % 2 ? 0.30 : -0.30, 0, Math.PI * 2)
        })
      }
      break
    case 'Long':
    case 'Uncut': {
      const dropY = chinY + headH * (styleName === 'Uncut' ? 0.78 : 0.48)
      drawShape(() => {
        g.moveTo(cx - earRx * 1.18, dropY)
        g.bezierCurveTo(cx - earRx * 1.38, templeY - headH * 0.04, cx - rx * 1.20, topPx - headH * 0.17, cx, topPx - headH * 0.19)
        g.bezierCurveTo(cx + rx * 1.20, topPx - headH * 0.17, cx + earRx * 1.38, templeY - headH * 0.04, cx + earRx * 1.18, dropY)
        g.quadraticCurveTo(cx + rx * 1.0, dropY + headH * 0.08, cx + rx * 0.88, dropY - headH * 0.08)
        g.quadraticCurveTo(cx + rx * 1.02, templeY + headH * 0.18, cx + rx * 0.92, browY + headH * 0.03)
        g.quadraticCurveTo(cx, browY - headH * 0.03, cx - rx * 0.92, browY + headH * 0.03)
        g.quadraticCurveTo(cx - rx * 1.02, templeY + headH * 0.18, cx - rx * 0.88, dropY - headH * 0.08)
        g.quadraticCurveTo(cx - rx * 1.0, dropY + headH * 0.08, cx - earRx * 1.18, dropY)
      })
      break
    }
    case 'Mohawk':
      drawShape(() => {
        const baseY = browY - headH * 0.02
        g.moveTo(cx - rx * 0.34, baseY)
        g.lineTo(cx - rx * 0.40, topPx - headH * 0.24)
        g.lineTo(cx - rx * 0.14, topPx - headH * 0.04)
        g.lineTo(cx, topPx - headH * 0.34)
        g.lineTo(cx + rx * 0.14, topPx - headH * 0.04)
        g.lineTo(cx + rx * 0.40, topPx - headH * 0.24)
        g.lineTo(cx + rx * 0.34, baseY)
      })
      break
    default:
      break
  }

  // Subtle sheen arc seated right on the upper crown
  if (styleName !== 'Mohawk') {
    g.globalAlpha = 0.22
    g.fillStyle = '#ffffff'
    g.beginPath()
    g.ellipse(cx - rx * 0.16, topPx + headH * 0.02, rx * 0.45, headH * 0.04, -0.16, 0, Math.PI * 2)
    g.fill()
  }
  g.restore()
}

export function createHauntBadgeViewer({
  container,
  imports,
  card = null,
  showControls = true,
  onCardChange = null,
} = {}) {
  const clips = imports?.badgeClips || []
  const swayLib = imports?.badgeSway || {
    chain: () => ({at: [0, 0, 0], speed: [0, 0, 0], step() {}}),
    isSwipe: (dx, dy, ms) => ms < 380 && Math.abs(dx) > 45 && Math.abs(dx) > 1.5 * Math.abs(dy),
    clamp: (v, m) => Math.max(-m, Math.min(m, v)),
  }
  const {chain, isSwipe, clamp} = swayLib
  const calm = Boolean(globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches)

  const blobUrls = []
  const makeBlobUrl = (id, mime) => {
    const bytes = readTemplateBytes(id)
    if (!bytes || !bytes.byteLength) return null
    const url = URL.createObjectURL(new Blob([bytes], {type: mime}))
    blobUrls.push(url)
    return url
  }

  let currentCard = card ? {...card} : {
    headIndex: 0,
    number: 'ID-001',
    name: 'Hunter',
    beliefId: 'belief-1',
    professionId: 'profession-1',
    starterItemId: null,
    clipN: 14,
    photoId: 'character',
    hairColorIndex: 0,
    skinIndex: 3,
    faceStyle: 0,
    cardBackPage: 0,
  }
  let pageNumber = Math.max(0, Number(currentCard.cardBackPage) || 0)

  const root = document.createElement('div')
  root.className = 'hh-badge-wrap'
  const canvas = document.createElement('canvas')
  canvas.className = 'hh-badge-stage'
  canvas.tabIndex = 0
  canvas.setAttribute('role', 'img')
  canvas.setAttribute('aria-label', 'Horror Haunt Official Hanging ID Card. Drag to swing, swipe or press Space to flip.')
  const noteEl = document.createElement('div')
  noteEl.className = 'hh-badge-note'
  noteEl.setAttribute('aria-live', 'polite')
  root.append(canvas, noteEl)
  container.append(root)

  let noteTimer = 0
  const note = (text, ms = 2600) => {
    noteEl.textContent = text
    clearTimeout(noteTimer)
    if (ms > 0) noteTimer = setTimeout(() => { noteEl.textContent = '' }, ms)
  }

  let renderer = null
  let contextLost = false
  let paused = false
  try {
    renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true})
  } catch {
    note('3D ID card preview unavailable (WebGL failed). Card details remain active.', 0)
    return {
      root,
      canvas,
      setCard(next) { currentCard = {...currentCard, ...next} },
      setClip() {},
      setPhoto() {},
      setPaused(on) { paused = Boolean(on) },
      nextPage() {},
      flip() {},
      getSide: () => 0,
      getLoadStatus: () => ({frontOk: false, backOk: false, clipOk: false}),
      resize() {},
      dispose() { root.remove() },
    }
  }

  const onContextLost = e => {
    e.preventDefault()
    contextLost = true
    note('ID card graphics paused. Recovering...', 0)
  }
  const onContextRestored = () => {
    contextLost = false
    note('')
    layout()
  }
  canvas.addEventListener('webglcontextlost', onContextLost)
  canvas.addEventListener('webglcontextrestored', onContextRestored)

  renderer.setPixelRatio(Math.min(globalThis.devicePixelRatio || 1, 2.25))
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFShadowMap
  renderer.toneMapping = THREE.NoToneMapping

  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(26, 1, 10, 400)
  const sharp = renderer.capabilities.getMaxAnisotropy()
  const disposables = []
  const track = obj => { if (obj) disposables.push(obj); return obj }

  // Studio strip lighting matching D:/Repos/haunt-badge/site/badge.js
  {
    const room = new THREE.Scene()
    room.background = new THREE.Color(0x1b1c20)
    const strip = (x, y, z, w, h, power) => {
      const m = new THREE.Mesh(
        new THREE.PlaneGeometry(w, h),
        new THREE.MeshBasicMaterial({color: new THREE.Color(power, power, power * 0.97), side: THREE.DoubleSide})
      )
      m.position.set(x, y, z)
      m.lookAt(0, 0, 0)
      room.add(m)
    }
    strip(-6, 5, 7, 2.2, 9, 7)
    strip(7, 3, 5, 1.2, 9, 5)
    strip(0, 9, 1, 12, 3, 4)
    strip(1.5, -8, 5, 10, 1.5, 1.6)
    strip(-9, 0, -3, 3, 8, 3)
    strip(9, 0, -4, 3, 8, 3)
    const pmrem = new THREE.PMREMGenerator(renderer)
    const envRT = pmrem.fromScene(room, 0.015)
    scene.environment = track(envRT).texture
    scene.environmentIntensity = 0.62
    pmrem.dispose()
    room.traverse(o => { if (o.isMesh) { o.geometry.dispose(); o.material.dispose() } })
  }

  scene.add(new THREE.HemisphereLight(0xffffff, 0xd8d6cc, 1.15))
  const sun = new THREE.DirectionalLight(0xfffaf0, 1.9)
  sun.castShadow = true
  sun.shadow.mapSize.set(1024, 1024)
  sun.shadow.radius = 5
  sun.shadow.bias = -0.0004
  sun.shadow.normalBias = 0.03
  scene.add(sun, sun.target)

  // Drafting board behind the card
  const wallTex = track(makeCanvasTex(1024, 1024, (g, w) => {
    g.fillStyle = '#e9eae5'
    g.fillRect(0, 0, w, w)
    g.strokeStyle = '#b9bbb3'
    g.lineWidth = 1
    g.beginPath()
    for (let i = 0; i <= 18; i++) {
      const p = Math.round((i * w) / 18) + 0.5
      g.globalAlpha = 0.33
      g.moveTo(p, 0); g.lineTo(p, w)
      g.moveTo(0, p); g.lineTo(w, p)
    }
    g.stroke()
  }, sharp))
  const wallGeo = track(new THREE.PlaneGeometry(90, 90))
  const wallMat = track(new THREE.MeshLambertMaterial({map: wallTex, color: 0xffffff}))
  wallMat.color.setScalar(1.22)
  const wall = new THREE.Mesh(wallGeo, wallMat)
  wall.receiveShadow = true
  scene.add(wall)

  // Soft contact shade
  const shadeTex = track(makeCanvasTex(256, 384, (g, w, h) => {
    g.shadowColor = '#10182a'
    g.shadowBlur = 44
    g.shadowOffsetX = w * 2
    g.fillRect(w / 6 - w * 2, h * 0.132, w / 1.5, h * 0.736)
  }, sharp))
  const shade = new THREE.Mesh(
    track(new THREE.PlaneGeometry(W * 1.5, H * 1.36)),
    track(new THREE.MeshBasicMaterial({transparent: true, depthWrite: false, opacity: 0.4, map: shadeTex}))
  )
  scene.add(shade)

  // Hanging chain nodes
  const makeNode = parent => { const g = new THREE.Group(); parent.add(g); return g }
  const solid = (geo, mat, parent) => { const m = new THREE.Mesh(geo, mat); m.castShadow = m.receiveShadow = true; parent.add(m); return m }

  const cordNode = makeNode(scene)
  const clipNode = makeNode(cordNode)
  const clipTurn = makeNode(clipNode)
  const cardNode = makeNode(clipNode)
  const cardTurn = makeNode(cardNode)

  const steel = track(new THREE.MeshStandardMaterial({color: 0x9a9791, metalness: 0.7, roughness: 0.34, envMapIntensity: 1.8}))
  const brass = track(new THREE.MeshStandardMaterial({color: 0xcfae6a, metalness: 0.9, roughness: 0.3}))

  // Braided cord
  const weave = track(makeCanvasTex(64, 64, (g, w) => {
    g.fillStyle = '#1b3157'
    g.fillRect(0, 0, w, w)
    g.lineWidth = 9
    g.strokeStyle = '#0f1f3b'
    for (let i = -64; i < 128; i += 32) {
      g.beginPath(); g.moveTo(i, 0); g.lineTo(i + 64, 64); g.stroke()
    }
    g.lineWidth = 5
    g.strokeStyle = '#c2a05c'
    g.beginPath(); g.moveTo(64, 0); g.lineTo(0, 64); g.stroke()
  }, sharp))
  weave.wrapS = weave.wrapT = THREE.RepeatWrapping
  const rope = (rx, ry = 2) => {
    const t = track(weave.clone())
    t.needsUpdate = true
    t.repeat.set(rx, ry)
    return track(new THREE.MeshStandardMaterial({map: t, roughness: 0.85}))
  }

  const cordTwist = makeNode(cordNode)
  {
    const pts = [[LOOP, 0.1], [LOOP - 0.5, 0.26], [LOOP - 0.95, 0.44], [0.6, 0.44], [0.2, 0.36], [0, 0]]
      .map(([y, z]) => new THREE.Vector3(0, y, z))
    const path = new THREE.CatmullRomCurve3([...pts, ...pts.slice(0, -1).reverse().map(p => new THREE.Vector3(0, p.y, -p.z))])
    solid(track(new THREE.TubeGeometry(path, 90, CORD, 10)), rope(22, 2), cordTwist).position.y = -CORD
    solid(track(new THREE.CylinderGeometry(0.33, 0.33, 0.75, 28)), brass, cordTwist).position.y = LOOP + 0.1
    solid(track(new THREE.CylinderGeometry(0.17, 0.17, 60, 12)), rope(2, 75), cordTwist).position.y = LOOP + 30
  }

  // Welded steel link
  const linkTop = WIRE
  const linkLow = -DROP - (HOLE_Y - HOLE) - WIRE
  {
    const z = 0.4, r = 0.4, pts = []
    for (let i = 0; i <= 12; i++) {
      const a = (Math.PI * i) / 12
      pts.push(new THREE.Vector3(0, linkTop - r + Math.sin(a) * r, Math.cos(a) * z))
    }
    for (let i = 0; i <= 12; i++) {
      const a = Math.PI + (Math.PI * i) / 12
      pts.push(new THREE.Vector3(0, linkLow + r + Math.sin(a) * r, Math.cos(a) * z))
    }
    const link = solid(track(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts, true, 'centripetal'), 120, WIRE, 14, true)), steel, cardTurn)
    link.rotation.y = 0.42
    link.name = 'link'
  }

  // Card geometry, faces, laminated edge & grommet
  const cardGroup = makeNode(cardTurn)
  cardGroup.position.y = -DROP
  const frontMat = track(new THREE.MeshPhysicalMaterial({color: 0xffffff, metalness: 0.36, roughness: 0.9, specularIntensity: 0.4, clearcoat: 0.4, clearcoatRoughness: 0.16, envMapIntensity: 1.3}))
  const backMat = track(new THREE.MeshPhysicalMaterial({color: 0xffffff, metalness: 0.36, roughness: 0.9, specularIntensity: 0.4, clearcoat: 0.4, clearcoatRoughness: 0.16, envMapIntensity: 1.3}))

  const loader = new THREE.TextureLoader()
  const glbLoader = new GLTFLoader()
  const loadEmbeddedTex = (id, isSRGB = false) => {
    const url = makeBlobUrl(id, 'image/jpeg')
    if (!url) return null
    const tex = track(loader.load(url))
    tex.colorSpace = isSRGB ? THREE.SRGBColorSpace : THREE.NoColorSpace
    tex.anisotropy = sharp
    return tex
  }

  const frontFoil = loadEmbeddedTex('haunt-badge-front-foil-jpg', false)
  const backFoil = loadEmbeddedTex('haunt-badge-back-foil-jpg', false)
  if (frontFoil) frontMat.metalnessMap = frontMat.roughnessMap = frontFoil
  if (backFoil) backMat.metalnessMap = backMat.roughnessMap = backFoil

  let backFaceMesh = null
  {
    const r = 0.62, x = W / 2, s = new THREE.Shape()
    s.moveTo(-x + r, 0); s.lineTo(x - r, 0)
    s.absarc(x - r, -r, r, Math.PI / 2, 0, true)
    s.lineTo(x, -H + r)
    s.absarc(x - r, -H + r, r, 0, -Math.PI / 2, true)
    s.lineTo(-x + r, -H)
    s.absarc(-x + r, -H + r, r, -Math.PI / 2, -Math.PI, true)
    s.lineTo(-x, -r)
    s.absarc(-x + r, -r, r, Math.PI, Math.PI / 2, true)
    s.holes.push(new THREE.Path().absarc(0, -HOLE_Y, HOLE + 0.04, 0, Math.PI * 2, false))

    const addFace = (mat, flip) => {
      const g = track(new THREE.ShapeGeometry(s, 24))
      const p = g.attributes.position, uv = g.attributes.uv
      for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i) / W + 0.5, 1 + p.getY(i) / H)
      const m = solid(g, mat, cardGroup)
      m.position.z = flip ? -THICK / 2 : THICK / 2
      if (flip) m.rotation.y = Math.PI
      return m
    }
    addFace(frontMat, false)
    backFaceMesh = addFace(backMat, true)

    // Laminated edge: navy, gold core, navy
    const none = track(new THREE.MeshBasicMaterial({visible: false}))
    const lamLayers = [[0x14294a, 0.36], [0xc9a65e, 0.28], [0x14294a, 0.36]]
    lamLayers.reduce((z, [c, part]) => {
      const d = THICK * part
      const edgeMat = track(new THREE.MeshStandardMaterial({color: c, roughness: 0.4, metalness: c > 0x800000 ? 0.8 : 0.1}))
      const m = solid(track(new THREE.ExtrudeGeometry(s, {depth: d, bevelEnabled: false, curveSegments: 24})), [none, edgeMat], cardGroup)
      m.position.z = z
      m.castShadow = false
      return z + d
    }, -THICK / 2)

    // Brass grommet rolled over both faces
    const prof = [[HOLE, -0.13], [HOLE + 0.05, -0.17], [HOLE + 0.17, -0.175], [HOLE + 0.29, -0.13], [HOLE + 0.33, -0.085],
      [HOLE + 0.33, 0.085], [HOLE + 0.29, 0.13], [HOLE + 0.17, 0.175], [HOLE + 0.05, 0.17], [HOLE, 0.13], [HOLE, -0.13]]
      .map(p => new THREE.Vector2(...p))
    const grommet = solid(track(new THREE.LatheGeometry(prof, 64)), brass, cardGroup)
    grommet.rotation.x = Math.PI / 2
    grommet.position.y = -HOLE_Y

    const ringTex = track(makeCanvasTex(256, 256, (c, w) => {
      const q = c.createRadialGradient(w / 2, w / 2, w * 0.26, w / 2, w / 2, w * 0.5)
      q.addColorStop(0, '#040a16cc')
      q.addColorStop(1, '#040a1600')
      c.fillStyle = q
      c.fillRect(0, 0, w, w)
    }, sharp))
    const ringGeo = track(new THREE.RingGeometry(HOLE + 0.1, 1.5, 48))
    const ringMat = track(new THREE.MeshBasicMaterial({map: ringTex, transparent: true, depthWrite: false}))
    for (const f of [1, -1]) {
      const m = new THREE.Mesh(ringGeo, ringMat)
      m.position.set(0, -HOLE_Y, f * (THICK / 2 + 0.004))
      if (f < 0) m.rotation.y = Math.PI
      cardGroup.add(m)
    }
  }

  // Load official fonts (Roboto 400/700 + Handwriting) and images from embedded <template> nodes
  let disposed = false
  let robotoReady = false
  let handReady = false
  const loadStatus = {frontOk: false, backOk: false, clipOk: false, maskOk: false}

  const loadFont = async (family, id, descriptors = {}) => {
    const raw = readTemplateBytes(id)
    if (!raw || typeof FontFace !== 'function') return false
    try {
      // Pass raw ArrayBufferView directly to satisfy strict CSP font-src data: (no blob: URL).
      const ff = new FontFace(family, raw, descriptors)
      const loaded = await ff.load()
      if (!disposed) document.fonts.add(loaded)
      return true
    } catch {
      return false
    }
  }
  const loadImg = (id, mime = 'image/jpeg') => {
    const url = makeBlobUrl(id, mime)
    const img = new Image()
    if (!url) return Promise.resolve(img)
    return new Promise(resolve => {
      img.onload = () => resolve(img)
      img.onerror = () => resolve(img)
      img.src = url
    })
  }

  const assetsPromise = Promise.all([
    loadImg('haunt-badge-front-jpg', 'image/jpeg'),
    loadImg('haunt-badge-back-jpg', 'image/jpeg'),
    loadImg('haunt-badge-mask-hair', 'image/png'),
    loadImg('haunt-badge-mask-skin', 'image/png'),
    loadImg('haunt-badge-mask-head', 'image/png'),
    loadImg('haunt-badge-form-ring', 'image/png'),
    loadFont('HauntRoboto', 'haunt-badge-roboto-regular', {weight: '400'}),
    loadFont('HauntRoboto', 'haunt-badge-roboto-bold', {weight: '700'}),
    loadFont('HauntHandwriting', 'haunt-badge-form-handwriting', {weight: '400'}),
  ]).then(([frontArt, backArt, maskHair, maskSkin, maskHead, formRing, r400, r700, hw]) => {
    robotoReady = Boolean(r400 && r700)
    handReady = Boolean(hw)
    loadStatus.frontOk = frontArt.naturalWidth > 0
    loadStatus.backOk = backArt.naturalWidth > 0
    loadStatus.maskOk = maskHair.naturalWidth > 0 && maskSkin.naturalWidth > 0 && maskHead.naturalWidth > 0
    return {frontArt, backArt, maskHair, maskSkin, maskHead, formRing}
  })

  const photoUrls = {
    portrait: makeBlobUrl('haunt-badge-portrait-jpg', 'image/jpeg'),
    character: makeBlobUrl('haunt-badge-character-jpg', 'image/jpeg'),
  }
  const layerCache = new Map()
  let cardFitData = {rise: [], hangs: []}
  try {
    const fitBytes = readTemplateBytes('haunt-cards-fit-json')
    if (fitBytes) cardFitData = JSON.parse(new TextDecoder().decode(fitBytes))
  } catch { /* ignore */ }
  const loadCardLayer = id => {
    if (layerCache.has(id)) return layerCache.get(id)
    const url = makeBlobUrl(id, 'image/webp')
    const p = new Promise(resolve => {
      if (!url) return resolve(null)
      const img = new Image()
      img.onload = () => resolve(img)
      img.onerror = () => resolve(null)
      img.src = url
    })
    layerCache.set(id, p)
    return p
  }
  const frontSheet = document.createElement('canvas'); frontSheet.width = 1500; frontSheet.height = 2200
  const backSheet = document.createElement('canvas'); backSheet.width = 1500; backSheet.height = 2200
  const frontPrintTex = track(new THREE.CanvasTexture(frontSheet))
  frontPrintTex.colorSpace = THREE.SRGBColorSpace
  frontPrintTex.anisotropy = sharp
  const backPrintTex = track(new THREE.CanvasTexture(backSheet))
  backPrintTex.colorSpace = THREE.SRGBColorSpace
  backPrintTex.anisotropy = sharp

  frontMat.map = frontPrintTex
  backMat.map = backPrintTex

  const rFont = (weight, size) => `${weight} ${size}px ${robotoReady ? 'HauntRoboto, sans-serif' : 'sans-serif'}`
  const hFont = size => `${size}px ${handReady ? 'HauntHandwriting, cursive' : 'cursive'}`

  function headMeta() {
    const rawIdx = Number.isInteger(currentCard.headIndex) ? currentCard.headIndex : 0
    const idx = ((rawIdx % TOTAL_HEADS) + TOTAL_HEADS) % TOTAL_HEADS
    const num = idx + 1
    return {num, padded: String(num).padStart(3, '0')}
  }

  function drawPair(g, titleText, valueText, y, maxW = 1130, baseSize = 52) {
    const val = String(valueText || '').toUpperCase()
    let size = baseSize
    g.font = rFont(400, size)
    const wTitle0 = g.measureText(titleText).width
    g.font = rFont(700, size)
    const wVal0 = g.measureText(val).width
    const total0 = wTitle0 + wVal0
    if (total0 > maxW && total0 > 0) size = Math.max(22, Math.floor((baseSize * maxW) / total0))
    g.font = rFont(400, size)
    const wTitle = g.measureText(titleText).width
    g.font = rFont(700, size)
    const wVal = g.measureText(val).width
    const startX = 750 - (wTitle + wVal) / 2
    g.textAlign = 'left'
    g.textBaseline = 'middle'
    g.fillStyle = '#07090d'
    g.font = rFont(400, size)
    g.fillText(titleText, startX, y)
    g.font = rFont(700, size)
    g.fillText(val, startX + wTitle, y)
  }

  async function paintFront(photoId = currentCard.photoId) {
    const {frontArt, maskHair, maskSkin, maskHead} = await assetsPromise
    if (disposed) return
    const g = frontSheet.getContext('2d')
    g.fillStyle = '#14294a'
    g.fillRect(0, 0, 1500, 2200)
    if (frontArt.naturalWidth) g.drawImage(frontArt, 0, 0)

    let drewLayer = false
    if (photoId !== 'portrait') {
      const bNum = Math.max(1, Math.min(26, parseInt(String(currentCard.beliefId || 'belief-1').replace(/\D+/g, ''), 10) || 1))
      const pNum = Math.max(1, Math.min(105, parseInt(String(currentCard.professionId || 'profession-1').replace(/\D+/g, ''), 10) || 1))
      const [beliefSheet, profLayer] = await Promise.all([
        loadCardLayer(`haunt-card-belief-${bNum}`),
        loadCardLayer(`haunt-card-prof-${pNum}`),
      ])
      if (!disposed && beliefSheet?.naturalWidth) {
        const [x, y, w, h] = WINDOW
        const headIdx = ((Number.isInteger(currentCard.headIndex) ? currentCard.headIndex : 0) % TOTAL_HEADS + TOTAL_HEADS) % TOTAL_HEADS
        const cellW = beliefSheet.naturalWidth / 10
        const cellH = beliefSheet.naturalHeight / 7
        const sx = (headIdx % 10) * cellW
        const sy = Math.floor(headIdx / 10) * cellH
        const drawSize = h
        const dx = x + (w - drawSize) / 2
        const dy = y
        g.save()
        g.beginPath(); g.rect(x, y, w, h); g.clip()
        g.fillStyle = '#e8e6de'; g.fillRect(x, y, w, h)
        g.drawImage(beliefSheet, sx, sy, cellW, cellH, dx, dy, drawSize, drawSize)
        // Apply selected hair style & color anchored to measured per-head bounds BEFORE profLayer so headgear always stays in front (Unity PlayerCard.cs:152-155)
        const hairOverride = HAIR_COLORS[(currentCard.hairColorIndex ?? 0) % HAIR_COLORS.length]
        const styleOverride = HAIR_STYLES[(currentCard.faceStyle ?? 0) % HAIR_STYLES.length] || 'As painted'
        const bounds = measureHeadBounds(beliefSheet, sx, sy, cellW, cellH, `${bNum}:${headIdx}`)
        const hangs = profLayer?.naturalWidth ? (cardFitData?.hangs?.[pNum - 1] === 1) : false
        const rise = hangs ? (cardFitData?.rise?.[headIdx] ?? 0) : 0
        let hatCutY = null
        if (profLayer?.naturalWidth && HAT_CUT_PROFS.has(pNum)) {
          const hb = measureHatBand(profLayer, pNum)
          if (hb) {
            const topPx = dy + bounds.topY * drawSize
            const headH = bounds.headH * drawSize
            const hatTopPx = dy + (hb.topY - rise) * drawSize
            const hatBrimPx = dy + (hb.brimY - rise) * drawSize
            hatCutY = Math.max(hatTopPx + headH * 0.08, Math.min(hatBrimPx - headH * 0.02, topPx + headH * 0.30))
          }
        }
        drawHairStyleOverlay(g, styleOverride, hairOverride?.hex || null, dx, dy, drawSize, bounds, beliefSheet, sx, sy, cellW, cellH, hatCutY)
        if (profLayer?.naturalWidth) {
          g.drawImage(profLayer, dx, dy - rise * drawSize, drawSize, drawSize)
        }
        g.restore()
        g.strokeStyle = '#0003'; g.lineWidth = 2; g.strokeRect(x, y, w, h)
        drewLayer = true
      }
    }
    if (!drewLayer) {
      const pUrl = photoUrls[photoId] || photoUrls.portrait
      if (pUrl) {
        const img = new Image()
        await new Promise(r => { img.onload = r; img.onerror = r; img.src = pUrl })
        if (!disposed && img.naturalWidth) {
          const [x, y, w, h] = WINDOW, iw = img.naturalWidth, ih = img.naturalHeight
          g.save()
          g.beginPath(); g.rect(x, y, w, h); g.clip()
          const fit = (k, src = img) => {
            g.drawImage(src, x + (w - iw * k) / 2, y + (h - ih * k) / 2, iw * k, ih * k)
          }
          const near = Math.min(w / iw, h / ih), over = Math.max(w / iw, h / ih)
          if (over / near > 1.03) {
            let soft = img
            for (const px of [96, 24, 7]) {
              const c = document.createElement('canvas')
              c.width = px; c.height = Math.max(2, Math.round((px * ih) / iw))
              const q = c.getContext('2d')
              q.imageSmoothingQuality = 'high'
              q.drawImage(soft, 0, 0, c.width, c.height)
              soft = c
            }
            g.fillStyle = '#d5d5d2'; g.fillRect(x, y, w, h)
            g.imageSmoothingQuality = 'high'
            fit(over * 1.15, soft)
          }
          fit(over / near > 1.03 ? near : over)
          g.restore()
          g.strokeStyle = '#0003'; g.lineWidth = 2; g.strokeRect(x, y, w, h)
        }
      }
    }

    const hair = HAIR_COLORS[(currentCard.hairColorIndex ?? 0) % HAIR_COLORS.length] || HAIR_COLORS[0]
    const skin = SKIN_TONES[(currentCard.skinIndex ?? 3) % SKIN_TONES.length] || SKIN_TONES[3]
    const hairStyle = HAIR_STYLES[(currentCard.faceStyle ?? 0) % HAIR_STYLES.length] || HAIR_STYLES[0]
    const {num, padded} = headMeta()

    // Exact BadgePrint.cs mask swatches: hair (270,1595,92,110), skin (566,1610,79,57), head (850,1600,90,100)
    if (maskHair.naturalWidth) g.drawImage(drawTintedMask(maskHair, hair.hex || '#38261c', 92, 110), 270, 1595)
    if (maskSkin.naturalWidth) g.drawImage(drawTintedMask(maskSkin, skin.hex, 79, 57), 566, 1610)
    if (maskHead.naturalWidth) g.drawImage(drawTintedMask(maskHead, skin.hex, 90, 100), 850, 1600)

    const beliefName = imports?.rosterMeta?.beliefs?.find(b => b.id === currentCard.beliefId)?.name || currentCard.beliefId || ''
    const profName = imports?.rosterMeta?.professions?.find(p => p.id === currentCard.professionId)?.name || currentCard.professionId || ''

    g.save()
    g.fillStyle = '#07090d'
    g.textAlign = 'center'
    g.textBaseline = 'middle'
    const idText = `ID NO. #${padded} / HEAD ${num} OF ${TOTAL_HEADS}`
    let idSize = 60
    g.font = rFont(700, idSize)
    const idW = g.measureText(idText).width
    if (idW > 1130) { idSize = Math.max(28, Math.floor((60 * 1130) / idW)); g.font = rFont(700, idSize) }
    g.fillText(idText, 750, 1381)

    drawPair(g, 'PROFESSION: ', profName, 1454, 1130, 52)
    drawPair(g, 'BELIEF: ', beliefName, 1528, 1130, 52)

    // 4 tile values at exact BadgePrint.cs positions (209/498/787/1076 + 108 = 317/606/895/1184, y=1766)
    g.textAlign = 'center'
    g.textBaseline = 'middle'
    g.fillStyle = '#07090d'
    const tileXs = [317, 606, 895, 1184]
    const tileVals = [hair.name, skin.name, `${num} of ${TOTAL_HEADS}`, hairStyle]
    for (let i = 0; i < 4; i++) {
      let sz = 31
      g.font = rFont(400, sz)
      const w = g.measureText(tileVals[i]).width
      if (w > 210) { sz = Math.max(18, Math.floor((31 * 210) / w)); g.font = rFont(400, sz) }
      g.fillText(tileVals[i], tileXs[i], 1766)
    }
    g.restore()

    frontPrintTex.needsUpdate = true
  }

  function currentPageItems() {
    const all = badgeItemsForBelief(imports, currentCard.beliefId)
    const pages = Math.max(1, Math.ceil(all.length / ITEMS_PER_PAGE))
    pageNumber = ((pageNumber % pages) + pages) % pages
    currentCard.cardBackPage = pageNumber
    const start = pageNumber * ITEMS_PER_PAGE
    return {items: all.slice(start, start + ITEMS_PER_PAGE), pages, total: all.length}
  }

  async function paintBack() {
    const {backArt, formRing} = await assetsPromise
    if (disposed) return
    const g = backSheet.getContext('2d')
    g.fillStyle = '#14294a'
    g.fillRect(0, 0, 1500, 2200)
    if (backArt.naturalWidth) g.drawImage(backArt, 0, 0)

    const {items: shown, pages} = currentPageItems()
    const activeStarter = currentCard.starterItemId || (Array.isArray(currentCard.starterItemIds) ? currentCard.starterItemIds[0] : null)
    const {padded} = headMeta()

    g.save()
    if (shown.length === 0) {
      g.fillStyle = '#07090d'
      g.font = rFont(400, 34)
      g.textAlign = 'left'
      g.textBaseline = 'top'
      g.fillText('Nothing to declare.', 344, ROW_TOP + 133)
    } else {
      for (let i = 0; i < shown.length; i++) {
        const it = shown[i]
        const y = ROW_TOP + i * ROW_TALL
        const isStarter = Boolean(activeStarter && it.id === activeStarter)

        // Item medallion emblem matching BadgePrint.cs (180, y - 2, 140, 140)
        g.save()
        g.beginPath()
        g.arc(250, y + 68, 60, 0, Math.PI * 2)
        g.fillStyle = '#f2ede0'
        g.fill()
        g.strokeStyle = '#8c6b33'
        g.lineWidth = 4
        g.stroke()
        g.restore()
        drawItemEmblem(g, it, 250, y + 68, 46)

        // Starting-item blue pen ring & handwriting label (BadgePrint.cs Pen #122170, CCW 4 deg = -4 deg in 2D canvas)
        if (isStarter) {
          if (formRing.naturalWidth) {
            g.drawImage(drawTintedMask(formRing, '#122170', 188, 188), 156, y - 26)
          } else {
            g.save()
            g.strokeStyle = '#122170'
            g.lineWidth = 7
            g.beginPath()
            g.arc(250, y + 68, 76, 0, Math.PI * 2)
            g.stroke()
            g.restore()
          }
          g.save()
          g.translate(242, y + 200)
          g.rotate((-4 * Math.PI) / 180)
          g.fillStyle = '#122170'
          g.font = hFont(42)
          g.textAlign = 'center'
          g.textBaseline = 'middle'
          g.fillText('STARTING', 0, -18)
          g.fillText('ITEM', 0, 18)
          g.restore()
        }

        // Exact BadgePrint.cs text column (x=344, maxW=970)
        g.textAlign = 'left'
        g.textBaseline = 'top'
        g.fillStyle = '#07090d'
        const nameText = String(it.title || imports?.bagItems?.[it.id]?.name || it.id).toUpperCase()
        let nameSize = 38
        g.font = rFont(700, nameSize)
        const nw = g.measureText(nameText).width
        if (nw > 970) { nameSize = Math.max(22, Math.floor((38 * 970) / nw)); g.font = rFont(700, nameSize) }
        g.fillText(nameText, 344, y)

        g.fillStyle = '#7f1210'
        g.font = rFont(700, 33)
        const doesLines = wrapTextLines(g, `IN GAME:  ${it.does || ''}`, 970, 2)
        doesLines.forEach((line, li) => g.fillText(line, 344, y + 50 + li * 39))

        const textTop = y + 50 + Math.min(doesLines.length * 39, 78) + 8
        g.fillStyle = '#07090d'
        g.font = rFont(400, 32)
        const descLines = wrapTextLines(g, it.text || '', 970, 3)
        descLines.forEach((line, li) => g.fillText(line, 344, textTop + li * 36))
      }
    }

    // Exact BadgePrint.cs page footer & auth code
    const footer = (shown.length > 0 ? 'TAP AN ITEM TO START WITH IT' : '')
      + (pages > 1 ? `  \u25AA  PAGE ${pageNumber + 1} OF ${pages}: TAP HERE TO TURN` : '')
    if (footer) {
      g.fillStyle = '#8c6b33'
      g.textAlign = 'center'
      g.textBaseline = 'middle'
      let fsz = 27
      g.font = rFont(700, fsz)
      const fw = g.measureText(footer).width
      if (fw > 1040) { fsz = Math.max(18, Math.floor((27 * 1040) / fw)); g.font = rFont(700, fsz) }
      g.fillText(footer, 750, 1718)
    }

    g.fillStyle = '#07090d'
    g.font = rFont(400, 27)
    g.textAlign = 'center'
    g.textBaseline = 'middle'
    g.fillText(`AUTH CODE: ${padded}-${TOTAL_HEADS}-HAUNT`, 377, 2034)
    g.restore()

    backPrintTex.needsUpdate = true
  }

  // Carabiners (30 clips embedded as base64 JPG + binary GLB via bytesOf)
  const clipCache = {}
  const clipParts = makeNode(clipTurn)
  const lowTurn = makeNode(clipNode)
  let currentClip = currentCard.clipN || 14
  let wantedClip = currentClip

  const loadClipParts = n => clipCache[n] ??= (async () => {
    const c = clips[n - 1]
    if (!c) throw Error(`Missing clip metadata #${n}`)
    const id = String(n).padStart(2, '0')
    const jpgUrl = makeBlobUrl(`haunt-badge-clip-${id}-jpg`, 'image/jpeg')
    const suffixes = c.split != null ? ['a', 'b'] : ['']
    const glbPromises = suffixes.map(s => {
      const bytes = readTemplateBytes(`haunt-badge-clip-${id}${s}-glb`)
      if (!bytes) throw Error(`Missing clip GLB ${id}${s}`)
      return glbLoader.parseAsync(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength), '')
    })
    const [detail, ...parts] = await Promise.all([
      jpgUrl ? loader.loadAsync(jpgUrl) : Promise.resolve(null),
      ...glbPromises,
    ])
    // If disposed during async load, free immediately without leaking GPU resources.
    if (disposed) {
      detail?.dispose?.()
      for (const p of parts) {
        p.scene.traverse(o => { if (o.isMesh) { o.geometry?.dispose?.(); o.material?.dispose?.() } })
      }
      return []
    }
    if (detail) {
      detail.colorSpace = THREE.SRGBColorSpace
      detail.anisotropy = sharp
    }
    const relief = detail ? detail.clone() : null
    if (relief) { relief.needsUpdate = true; relief.colorSpace = THREE.NoColorSpace }
    const mat = track(new THREE.MeshStandardMaterial({
      color: 0xd8d3ca,
      map: detail || undefined,
      bumpMap: relief || undefined,
      bumpScale: 1.6,
      metalness: 0.42,
      roughness: 0.4,
      envMapIntensity: 2.2,
    }))
    if (detail) track(detail)
    if (relief) track(relief)
    return parts.map(p => {
      let g
      p.scene.traverse(o => { if (o.isMesh && !g) g = o.geometry })
      const v = g.attributes.position
      const uv = new Float32Array(v.count * 2)
      for (let i = 0; i < v.count; i++) {
        uv[i * 2] = v.getX(i) / 330 + 0.5
        uv[i * 2 + 1] = 1 - (0.5 - v.getY(i) / 370)
      }
      g.setAttribute('uv', new THREE.BufferAttribute(uv, 2))
      if (detail) detail.flipY = true
      if (relief) relief.flipY = true
      g.translate(-c.top[0], -c.top[1], 0)
      g.rotateZ(c.turn)
      g.scale(SCALE, SCALE, SCALE)
      track(g)
      const m = new THREE.Mesh(g, mat)
      m.castShadow = m.receiveShadow = true
      return m
    })
  })()

  async function setClip(n, touch = false) {
    if (!clips[n - 1]) return
    wantedClip = n
    let parts
    try {
      parts = await loadClipParts(n)
    } catch {
      delete clipCache[n]
      if (!disposed) note('That carabiner clip could not load.')
      return
    }
    if (disposed || wantedClip !== n || !parts.length) return
    loadStatus.clipOk = true
    clipParts.clear()
    lowTurn.clear()
    clipParts.add(parts[0])
    if (parts[1]) lowTurn.add(parts[1])
    const c = clips[n - 1]
    const len = Math.hypot(c.eye[0] - c.top[0], c.eye[1] - c.top[1]) * SCALE
    cardNode.position.y = -len
    currentClip = n
    currentCard.clipN = n
    layout()
    if (touch) {
      sway.x.speed[1] += 2.4
      sway.z.speed[1] += 1.6
      sway.z.speed[2] += 0.35
      onCardChange?.({...currentCard})
    }
  }

  // Layout framed tightly to the stage canvas so card front/back text is large and legible even at 1280x720
  let top = 0, cordLen = 4
  function layout() {
    if (disposed || !renderer) return
    const rect = canvas.getBoundingClientRect()
    const w = Math.max(240, Math.round(rect.width || root.clientWidth || 420))
    const h = Math.max(240, Math.round(rect.height || (root.clientHeight - (showControls ? 48 : 0)) || 360))
    const clipLen = Math.max(0, -cardNode.position.y)
    const visibleClip = Math.min(clipLen, 2.8)
    const hang = visibleClip + DROP + H
    renderer.setSize(w, h, false)
    camera.aspect = w / h
    const unit = Math.min((w * 0.94) / W, h / (hang + 0.7))
    const tall = h / unit
    camera.position.set(0, 0, tall / 2 / Math.tan((camera.fov * Math.PI) / 360))
    camera.far = camera.position.z + 60
    camera.near = Math.max(1, camera.position.z - 40)
    camera.updateProjectionMatrix()
    top = tall / 2
    cordLen = Math.max(0.2, (tall - hang) * 0.35 - (clipLen - visibleClip))
    cordNode.position.y = top
    cordTwist.position.y = clipNode.position.y = -cordLen
    sun.position.set(-11, top + 13, 34)
    sun.target.position.set(0, -1, -2)
    Object.assign(sun.shadow.camera, {left: -17, right: 17, top: 22, bottom: -22, near: 5, far: 90})
    sun.shadow.camera.updateProjectionMatrix()
  }

  // Physics & pointer/keyboard controls + back-side raycast tap
  const sway = {x: chain(), z: chain()}
  const pull = {x: 0, z: 0}, tiltPull = {x: 0, z: 0}, hand = {x: 0, z: 0, on: false}
  let yaw = 0, yawSpeed = 0, side = 0, grab = null
  const shadePos = new THREE.Vector3()
  const raycaster = new THREE.Raycaster()
  const pointerNdc = new THREE.Vector2()

  function flip(dir = 1) {
    side += dir
    if (!paused) {
      sway.x.speed[2] += 0.5
      sway.z.speed[2] -= dir * 0.5
    }
    canvas.setAttribute('aria-label', Math.abs(side) % 2 ? 'ID card back showing authorized starting items.' : 'ID card front showing photo, role, and belief.')
  }

  function nextPage() {
    pageNumber += 1
    currentCard.cardBackPage = pageNumber
    paintBack()
    onCardChange?.({...currentCard})
  }

  function handleBackTap(e) {
    if (!backFaceMesh || Math.abs(side) % 2 !== 1) return
    const rect = canvas.getBoundingClientRect()
    if (rect.width <= 0 || rect.height <= 0) return
    pointerNdc.set(((e.clientX - rect.left) / rect.width) * 2 - 1, 1 - ((e.clientY - rect.top) / rect.height) * 2)
    raycaster.setFromCamera(pointerNdc, camera)
    const hit = raycaster.intersectObject(backFaceMesh, false)[0]
    if (!hit?.uv) return
    const px = hit.uv.x * 1500
    const py = (1 - hit.uv.y) * 2200
    if (py >= 1675 && py <= 1765) {
      nextPage()
      return
    }
    const row = rowAtCardPixel(px, py)
    if (row >= 0) {
      const {items: shown} = currentPageItems()
      const chosen = shown[row]
      if (chosen) {
        currentCard.starterItemId = chosen.id
        currentCard.starterItemIds = [chosen.id]
        paintBack()
        onCardChange?.({...currentCard})
      }
    }
  }

  const onDown = e => {
    if (grab) return
    canvas.setPointerCapture?.(e.pointerId)
    grab = {id: e.pointerId, x: e.clientX, y: e.clientY, t: e.timeStamp}
    hand.on = true; hand.x = hand.z = 0
  }
  const onMove = e => {
    if (paused) return
    const h = Math.max(200, root.clientHeight || 500)
    const w = Math.max(200, root.clientWidth || 400)
    if (grab?.id === e.pointerId) {
      hand.z = clamp(((e.clientX - grab.x) / h) * 1.5, 0.6)
      hand.x = clamp(((grab.y - e.clientY) / h) * 1.7, 0.6)
    } else if (e.pointerType === 'mouse') {
      const r = root.getBoundingClientRect()
      tiltPull.z = ((e.clientX - r.left) / w - 0.5) * 0.16
      tiltPull.x = (0.5 - (e.clientY - r.top) / h) * 0.2
    }
  }
  const onUp = e => {
    if (grab?.id !== e.pointerId) return
    const dx = e.clientX - grab.x, dy = e.clientY - grab.y
    const dtMs = e.timeStamp - grab.t
    if (e.type === 'pointerup') {
      if (isSwipe(dx, dy, dtMs)) flip(Math.sign(dx))
      else if (Math.hypot(dx, dy) < 10) handleBackTap(e)
    }
    grab = null; hand.on = false
  }
  const onKey = e => {
    if (e.key === 'ArrowLeft') flip(-1)
    else if (e.key === 'ArrowRight' || e.key === ' ') { e.preventDefault(); flip(1) }
  }
  canvas.addEventListener('pointerdown', onDown)
  canvas.addEventListener('pointermove', onMove)
  canvas.addEventListener('pointerup', onUp)
  canvas.addEventListener('pointercancel', onUp)
  canvas.addEventListener('keydown', onKey)

  if (showControls) {
    const bar = document.createElement('div')
    bar.className = 'hh-badge-bar'
    const flipBtn = document.createElement('button')
    flipBtn.type = 'button'; flipBtn.textContent = 'Flip Card'; flipBtn.onclick = () => flip(1)
    const pageBtn = document.createElement('button')
    pageBtn.type = 'button'; pageBtn.textContent = 'Next Page'; pageBtn.onclick = () => nextPage()
    const photoBtn = document.createElement('button')
    photoBtn.type = 'button'; photoBtn.textContent = currentCard.photoId === 'character' ? 'Photo: Character' : 'Photo: Portrait'
    photoBtn.onclick = () => {
      const next = currentCard.photoId === 'character' ? 'portrait' : 'character'
      currentCard.photoId = next
      photoBtn.textContent = next === 'character' ? 'Photo: Character' : 'Photo: Portrait'
      paintFront(next)
      onCardChange?.({...currentCard})
    }
    const clipSel = document.createElement('select')
    clipSel.setAttribute('aria-label', 'Carabiner clip')
    for (const c of clips) {
      const opt = document.createElement('option')
      opt.value = String(c.n)
      opt.textContent = `${c.n}. ${c.name}`
      opt.selected = c.n === currentClip
      clipSel.append(opt)
    }
    clipSel.onchange = () => { setClip(Number(clipSel.value), true); clipSel.blur() }
    bar.append(flipBtn, pageBtn, photoBtn, clipSel)
    root.append(bar)
  }

  let last = performance.now(), raf = 0
  function pose(dt, t) {
    const idle = calm || hand.on ? 0 : 1
    for (const a of ['x', 'z']) {
      const goal = hand.on ? hand[a] : tiltPull[a]
      pull[a] += (goal - pull[a]) * Math.min(1, dt * 14)
    }
    sway.x.step(dt, pull.x + idle * 0.012 * Math.sin(t * 0.83))
    sway.z.step(dt, pull.z + idle * 0.014 * Math.sin(t * 0.61 + 1))
    const [x0, x1, x2] = sway.x.at, [z0, z1, z2] = sway.z.at
    cordNode.rotation.set(x0, 0, z0)
    clipNode.rotation.set(x1 - x0, 0, z1 - z0)
    cardNode.rotation.set(x2 - x1, 0, z2 - z1)
    const goal = side * Math.PI
    for (let i = 0; i < 4; i++) {
      const h = dt / 4
      yawSpeed += ((goal - yaw) * 46 - yawSpeed * (calm ? 14 : 9.6)) * h
      yaw += yawSpeed * h
    }
    const lean = z2 * 0.35
    cardTurn.rotation.y = yaw + lean
    const swivel = clips[currentClip - 1]?.split != null
    lowTurn.rotation.y = yaw + lean
    clipTurn.rotation.y = swivel ? lean * 0.3 : yaw + lean
    cordTwist.rotation.y = 0.5 + (swivel ? 0 : yaw)
    if (scene.environmentRotation) scene.environmentRotation.set(x2 * 1.5, yaw * 0.12 + z2 * 2.4, z2 * 0.7)
    wall.position.z = -3.2 - Math.abs(Math.sin(yaw + lean)) * 7.6 - Math.max(0, Math.sin(x2)) * 27
    cardGroup.updateWorldMatrix(true, false)
    const c = cardGroup.localToWorld(shadePos.set(0, -H / 2, 0))
    const far = clamp((c.z - wall.position.z - 3) / 14, 1)
    shade.position.set(c.x + 0.5 + far * 0.5, c.y - 0.8 - far, wall.position.z + 0.02)
    shade.rotation.z = z2
    shade.scale.x = Math.max(0.12, Math.abs(Math.cos(yaw + lean)))
    shade.material.opacity = 0.42 - far * 0.16
  }

  function tick(now) {
    if (disposed) return
    raf = requestAnimationFrame(tick)
    if (contextLost) return
    const dt = Math.min(0.05, Math.max(0.001, (now - last) / 1000))
    last = now
    if (!paused) pose(dt, now / 1000)
    renderer.render(scene, camera)
  }

  layout()
  if (!calm) { sway.z.speed[2] = 1.1; sway.x.speed[2] = 0.5 }
  Promise.all([setClip(currentClip), paintFront(currentCard.photoId), paintBack()]).catch(() => {})
  const onResize = () => layout()
  addEventListener('resize', onResize)
  raf = requestAnimationFrame(tick)

  return {
    root,
    canvas,
    frontCanvas: frontSheet,
    setCard(next) {
      currentCard = {...currentCard, ...next}
      if (Number.isInteger(next?.cardBackPage)) pageNumber = next.cardBackPage
      paintFront(currentCard.photoId)
      paintBack()
      if (next?.clipN && next.clipN !== currentClip) setClip(next.clipN)
    },
    setClip: n => setClip(n, true),
    setPhoto: id => { currentCard.photoId = id; return paintFront(id) },
    setPaused(on) { paused = Boolean(on) },
    nextPage,
    flip,
    getSide: () => Math.abs(side) % 2,
    getLoadStatus: () => ({...loadStatus}),
    resize: layout,
    dispose() {
      disposed = true
      cancelAnimationFrame(raf)
      clearTimeout(noteTimer)
      removeEventListener('resize', onResize)
      canvas.removeEventListener('webglcontextlost', onContextLost)
      canvas.removeEventListener('webglcontextrestored', onContextRestored)
      canvas.removeEventListener('pointerdown', onDown)
      canvas.removeEventListener('pointermove', onMove)
      canvas.removeEventListener('pointerup', onUp)
      canvas.removeEventListener('pointercancel', onUp)
      canvas.removeEventListener('keydown', onKey)
      for (const d of disposables) {
        try { d.dispose?.() } catch { /* ignore */ }
      }
      renderer.forceContextLoss?.()
      renderer.dispose()
      for (const url of blobUrls) {
        try { URL.revokeObjectURL(url) } catch { /* ignore */ }
      }
      blobUrls.length = 0
      root.remove()
    },
  }
}
