// CPU-only First-Person 2.5D raycaster, 2D step-grid layered-plate FP, and enhanced top-down map.
// Zero WebGL dependency; operates directly on the 64x64 room.blocks grid and character-cell sheet.

import {BLOCKS, W, D, inside} from './room.js'
import {normalizeTheme} from './themes.js'
import {getEntitySprite} from './fp25d-sprites.js'
import {drawMinimap, drawSpatialOverlay} from './fp25d-hud.js'

export const VIEW_MODES = Object.freeze(['fp25d', 'fp2d', 'topdown'])
export const VIEW_LABELS = Object.freeze({
  fp25d: '2.5D FP',
  fp2d: '2D Step',
  topdown: 'Top-Down',
})
const RAMP_WALL = ' .:-=+*#%@'
const RAMP_FLOOR = ' .:-~='
const EYE_Y = 5
const HALF_FOV = Math.tan((66 * Math.PI) / 360)
const MAX_RAY_DIST = 48

const THEME_PAL = Object.freeze({
  arcane: Object.freeze({
    fog: 0.085,
    sky: '#28305e',
    horizon: '#4e4880',
    floor: '#2b4036',
    wall: '#6ff0da',
    wallAlt: '#8f6a9c',
    ceiling: '#5d5890',
    hud: '#fbf1e4',
    dim: '#7a72ad',
    minimapWall: '#4fc08a',
  }),
  steampunk: Object.freeze({
    fog: 0.105,
    sky: '#3d2d22',
    horizon: '#7a593d',
    floor: '#3f3226',
    wall: '#e6b86a',
    wallAlt: '#96622f',
    ceiling: '#7a6450',
    hud: '#f7ead4',
    dim: '#9c8266',
    minimapWall: '#cc9048',
  }),
})

export function normalizeViewMode(mode) {
  const m = String(mode ?? '').toLowerCase()
  if (m === 'fp2d' || m === '2d' || m === 'step') return 'fp2d'
  if (m === 'topdown' || m === 'map' || m === 'top') return 'topdown'
  return 'fp25d'
}

export function cycleViewMode(current) {
  const idx = VIEW_MODES.indexOf(normalizeViewMode(current))
  return VIEW_MODES[(idx + 1) % VIEW_MODES.length]
}

export function computeFogFactor(dist, density = 0.085) {
  const d = Math.max(0, Number(dist) || 0)
  return Math.exp(-d * Math.max(0, Number(density) || 0))
}

function blockAt(room, x, y, z) {
  if (!room?.blocks || !inside(x, y, z)) return 0
  return room.blocks[(y * D + z) * W + x] || 0
}

function blockColour(id, fallback) {
  return BLOCKS[id]?.colour || fallback
}

function hexShade(hex, k) {
  const s = String(hex || '').replace('#', '')
  if (s.length !== 6) return hex || '#888888'
  const f = Math.max(0.14, Math.min(1.25, k))
  const r = Math.min(255, Math.round(parseInt(s.slice(0, 2), 16) * f))
  const g = Math.min(255, Math.round(parseInt(s.slice(2, 4), 16) * f))
  const b = Math.min(255, Math.round(parseInt(s.slice(4, 6), 16) * f))
  return '#' + [r, g, b].map(v => v.toString(16).padStart(2, '0')).join('')
}

function rampChar(lum, ramp = RAMP_WALL) {
  const idx = Math.max(0, Math.min(ramp.length - 1, Math.round(Math.max(0, Math.min(1, lum)) * (ramp.length - 1))))
  return ramp[idx]
}

function forwardFromYaw(yaw) {
  const y = Number(yaw) || 0
  return {fx: -Math.sin(y), fz: -Math.cos(y), rx: Math.cos(y), rz: -Math.sin(y)}
}

/**
 * DDA raycast matching player.js coordinate convention.
 * Records optional upper overhang/lintel span so doorways reveal rooms behind them.
 */
export function raycastColumn(room, ox, oz, dirX, dirZ, maxDist = MAX_RAY_DIST) {
  let mx = Math.floor(ox), mz = Math.floor(oz)
  const dx = dirX === 0 ? 1e-9 : dirX
  const dz = dirZ === 0 ? 1e-9 : dirZ
  const deltaX = Math.abs(1 / dx), deltaZ = Math.abs(1 / dz)
  const stepX = dx < 0 ? -1 : 1, stepZ = dz < 0 ? -1 : 1
  let sideX = dx < 0 ? (ox - mx) * deltaX : (mx + 1 - ox) * deltaX
  let sideZ = dz < 0 ? (oz - mz) * deltaZ : (mz + 1 - oz) * deltaZ
  let side = 0, dist = 0, lintel = null

  for (let i = 0; i < 128 && dist < maxDist; i++) {
    if (sideX < sideZ) { sideX += deltaX; mx += stepX; side = 0; dist = sideX - deltaX }
    else { sideZ += deltaZ; mz += stepZ; side = 1; dist = sideZ - deltaZ }
    if (mx < 0 || mx >= W || mz < 0 || mz >= D) {
      return {hit: false, dist: maxDist, side, id: 0, tall: 0, lintel, mx, mz}
    }
    const low = blockAt(room, mx, 4, mz)
    const eye = blockAt(room, mx, EYE_Y, mz)
    const up = blockAt(room, mx, 6, mz)
    const high = blockAt(room, mx, 7, mz) || blockAt(room, mx, 8, mz)
    const solidId = eye || (low && up ? low : 0)
    if (solidId) {
      let tall = 2
      if (up) tall = 3
      if (high) tall = 4
      return {hit: true, dist: Math.max(0.08, dist), side, id: solidId, tall, low, eye, up, lintel, mx, mz}
    }
    if ((up || high) && !lintel) {
      lintel = {dist: Math.max(0.08, dist), side, id: up || high, high: Boolean(high)}
    }
  }
  return {hit: false, dist: maxDist, side, id: 0, tall: 0, lintel, mx, mz}
}

/**
 * Collect normalized drawable world entities for billboards, spatial UI, and interaction picks.
 */
export function collectBaseEntities(snap) {
  const out = []
  const lists = snap?.room?.lists
  for (const t of lists?.temples ?? []) {
    out.push({kind: 'temple', id: 'temple-' + t.god, god: t.god, name: t.god, x: t.x, z: t.z, yaw: 0, h: 3.1, w: 2.2, colour: '#c9a2ff'})
  }
  for (const t of lists?.things ?? []) {
    out.push({kind: 'thing', id: t.id, item: t.item, name: t.item, x: t.x, z: t.z, yaw: t.yaw || 0, h: 1.5, w: 1.1, colour: '#ffc27a'})
  }
  for (const p of lists?.pins ?? []) {
    out.push({kind: 'pin', id: p.id, widget: p.widget, name: p.title || p.source || 'pin', x: p.x, z: p.z, yaw: p.yaw || 0, h: 1.5, w: 1.0, colour: '#8fe6ff'})
  }
  for (const b of snap?.bots ?? []) {
    const pos = b.root?.position ?? b
    if (!Number.isFinite(pos?.x) || !Number.isFinite(pos?.z)) continue
    const progress = b.job ? Math.max(0, Math.min(1, Number(b.job.progress) || 0)) : null
    out.push({
      kind: 'bot',
      id: 'bot-' + b.id,
      name: b.job?.title || `Worker ${b.id}`,
      state: b.state || 'IDLE',
      moving: Boolean(b.moving),
      progress,
      x: pos.x,
      z: pos.z,
      yaw: b.root?.rotation?.y ?? b.yaw ?? 0,
      h: 1.8,
      w: 0.9,
      colour: b.state === 'BLOCKED' ? '#ff5d7c' : '#6ff0da',
    })
  }
  for (const f of snap?.foes ?? []) {
    const fx = f.x ?? f.spot?.x, fz = f.z ?? f.spot?.z
    if (!Number.isFinite(fx) || !Number.isFinite(fz)) continue
    const isBoss = Boolean(f.isBoss || f.spot)
    out.push({
      kind: 'foe',
      id: f.id || (isBoss ? 'kraken' : 'glitch'),
      name: isBoss ? 'Socket Kraken' : 'Glitch',
      isBoss,
      hp: Number.isFinite(f.hp) ? f.hp : isBoss ? 12 : 3,
      maxHp: Number.isFinite(f.maxHp) ? f.maxHp : isBoss ? 12 : 3,
      x: fx,
      z: fz,
      yaw: 0,
      h: isBoss ? 3.5 : 1.7,
      w: isBoss ? 2.6 : 1.2,
      colour: isBoss ? '#ff8a9c' : '#ff5d7c',
    })
  }
  return out
}

/**
 * Decoupled 2D horizontal-plane (X, Z) center-target query shared by fp25d, fp2d, and topdown.
 */
export function pickCenterEntity(snap, {maxDist = 12, minDot = 0.72} = {}) {
  const player = snap?.player
  if (!player) return null
  const {fx, fz} = forwardFromYaw(snap.yaw)
  let best = null
  for (const ent of collectBaseEntities(snap)) {
    const dx = ent.x - player.x, dz = ent.z - player.z
    const dist = Math.hypot(dx, dz)
    if (dist < 0.25 || dist > maxDist) continue
    const dot = (dx * fx + dz * fz) / dist
    if (dot >= minDot && (!best || dist < best.dist)) best = {...ent, dist, dot}
  }
  return best
}

/**
 * Discrete step-grid movement/turning for 2D Step-Grid First-Person mode.
 * Validates against room.solid() on the horizontal plane so walls never clip.
 */
export function stepGridMove(room, player, yaw, dir, {fineTurn = false} = {}) {
  const turnStep = fineTurn ? Math.PI / 4 : Math.PI / 2
  let ny = Number(yaw) || 0
  let nx = Number(player?.x ?? 32), nz = Number(player?.z ?? 45)
  let moved = false, blocked = false
  if (dir === 'turnLeft') { ny += turnStep; return {x: nx, z: nz, yaw: ny, moved: true, blocked: false} }
  if (dir === 'turnRight') { ny -= turnStep; return {x: nx, z: nz, yaw: ny, moved: true, blocked: false} }

  const snapped = Math.round(ny / (Math.PI / 4)) * (Math.PI / 4)
  const {fx, fz, rx, rz} = forwardFromYaw(snapped)
  let sx = 0, sz = 0
  if (dir === 'forward') { sx = Math.round(fx); sz = Math.round(fz) }
  else if (dir === 'back') { sx = -Math.round(fx); sz = -Math.round(fz) }
  else if (dir === 'left') { sx = -Math.round(rx); sz = -Math.round(rz) }
  else if (dir === 'right') { sx = Math.round(rx); sz = Math.round(rz) }
  else return {x: nx, z: nz, yaw: ny, moved: false, blocked: false}

  const tx = Math.max(1, Math.min(W - 2, Math.floor(nx) + sx + 0.5))
  const tz = Math.max(1, Math.min(D - 2, Math.floor(nz) + sz + 0.5))
  const cx = Math.floor(tx), cz = Math.floor(tz)
  const solid = room?.solid && (room.solid(cx, 4, cz) || room.solid(cx, 5, cz))
  if (solid) { blocked = true } else { nx = tx; nz = tz; moved = true }
  return {x: nx, z: nz, yaw: ny, moved, blocked}
}

export function renderFp25D(sheet, snap, state) {
  const {cols, rows} = sheet
  const pal = THEME_PAL[normalizeTheme(snap.theme)]
  const room = snap.room, p = snap.player ?? {x: 32, z: 45}
  const {fx, fz, rx, rz} = forwardFromYaw(snap.yaw)
  const pitchRows = Math.round(Math.max(-0.45, Math.min(0.45, Number(snap.pitch) || 0)) * rows * 0.45)
  const horizon = Math.max(3, Math.min(rows - 4, (rows >> 1) + pitchRows))
  const zBuf = new Float32Array(cols).fill(MAX_RAY_DIST)
  const topRow = 2

  // 1) Sky / horizon / perspective floor bands with exponential fog
  for (let r = topRow; r < rows; r++) {
    if (r < horizon) {
      const alt = (horizon - r) / Math.max(1, horizon - topRow)
      for (let c = 0; c < cols; c++) {
        const star = alt > 0.35 && ((c * 37 + r * 91) % 197 === 0)
        if (star) sheet.put(c, r, snap.isNight === false ? '.' : '*', pal.hud)
        else if (r === horizon - 1) sheet.put(c, r, '-', pal.horizon)
      }
    } else {
      const rowDist = (rows * 0.45) / Math.max(0.5, r - horizon + 0.5)
      const fog = computeFogFactor(rowDist, pal.fog * 0.9)
      const ch = rampChar(fog * 0.85, RAMP_FLOOR)
      const ink = hexShade(pal.floor, 0.35 + fog * 0.85)
      for (let c = 0; c < cols; c++) {
        sheet.put(c, r, ch === ' ' ? ' ' : ((c + r) % 3 === 0 ? ch : ' '), ink)
      }
    }
  }

  // 2) Raycast wall columns + upper lintels (doorway/window sightlines)
  for (let c = 0; c < cols; c++) {
    const camX = (c / Math.max(1, cols - 1)) * 2 - 1
    const ray = raycastColumn(room, p.x, p.z, fx + rx * camX * HALF_FOV, fz + rz * camX * HALF_FOV)
    zBuf[c] = ray.hit ? ray.dist : MAX_RAY_DIST
    if (ray.hit) {
      const wallH = Math.max(1, Math.round((rows * (0.72 + (ray.tall - 2) * 0.18)) / Math.max(0.2, ray.dist)))
      const y0 = Math.max(topRow, horizon - (wallH >> 1) - Math.round((ray.tall - 2) * rows * 0.08 / Math.max(0.6, ray.dist)))
      const y1 = Math.min(rows - 1, horizon + (wallH >> 1))
      const fog = computeFogFactor(ray.dist, pal.fog)
      const sideShade = ray.side === 1 ? 0.78 : 1.0
      const glow = ray.id === 10 || ray.id === 11 ? 0.3 : 0
      const lum = Math.max(0.08, Math.min(1, (fog * sideShade) + glow))
      const ch = ray.id === 10 ? '*' : ray.id === 11 ? '+' : rampChar(lum, RAMP_WALL)
      const ink = hexShade(blockColour(ray.id, ray.side ? pal.wallAlt : pal.wall), 0.25 + lum * 0.95)
      for (let r = y0; r <= y1; r++) {
        const edge = r === y0 || r === y1
        sheet.put(c, r, edge ? (ray.dist < 10 ? '=' : '-') : ch, ink)
      }
    }
    if (ray.lintel && ray.lintel.dist < zBuf[c]) {
      const l = ray.lintel
      const lFog = computeFogFactor(l.dist, pal.fog)
      const ly1 = Math.max(topRow, horizon - Math.round((rows * 0.26) / Math.max(0.35, l.dist)))
      const ly0 = Math.max(topRow, ly1 - Math.max(1, Math.round((rows * 0.22) / Math.max(0.35, l.dist))))
      const ink = hexShade(blockColour(l.id, pal.ceiling), 0.25 + lFog * 0.8)
      const ch = rampChar(lFog * 0.75, RAMP_WALL)
      for (let r = ly0; r <= ly1; r++) sheet.put(c, r, r === ly1 ? '_' : ch, ink)
    }
  }

  // 3) Back-to-front cylindrical alpha-cutout billboards clipped against zBuf
  const entities = collectBaseEntities(snap)
  const visible = []
  for (const ent of entities) {
    const dx = ent.x - p.x, dz = ent.z - p.z
    const camZ = dx * fx + dz * fz
    const camX = dx * rx + dz * rz
    if (camZ <= 0.35 || camZ > 36 || Math.abs(camX) > camZ * HALF_FOV * 1.45) continue
    visible.push({ent, camZ, camX, dist: Math.hypot(dx, dz)})
  }
  visible.sort((a, b) => b.camZ - a.camZ)

  let drawnCount = 0
  for (const v of visible) {
    const sp = getEntitySprite(v.ent, {timeSec: state.timeSec, camX: p.x, camZ: p.z, reduced: state.reduced})
    const fog = computeFogFactor(v.camZ, pal.fog * 0.8)
    const screenC = Math.round(((v.camX / (v.camZ * HALF_FOV)) * 0.5 + 0.5) * (cols - 1))
    const scale = Math.min(2.6, Math.max(0.35, 3.8 / v.camZ))
    const spH = Math.max(2, Math.min(rows - 4, Math.round(sp.rows.length * scale * (v.ent.h / 2))))
    const spW = Math.max(2, Math.min(cols >> 1, Math.round(sp.rows[0].length * scale)))
    const cStart = screenC - (spW >> 1), rEnd = Math.min(rows - 2, horizon + Math.round((rows * 0.44) / Math.max(0.45, v.camZ)))
    const rStart = Math.max(topRow, rEnd - spH + 1)
    let anyUnoccluded = false
    const ink = hexShade(sp.ink, 0.3 + fog * 0.9)
    for (let sc = 0; sc < spW; sc++) {
      const col = cStart + sc
      if (col < 0 || col >= cols || v.camZ >= zBuf[col]) continue
      const srcC = Math.floor(sc / spW * sp.rows[0].length)
      for (let sr = 0; sr < spH; sr++) {
        const row = rStart + sr
        if (row < topRow || row >= rows) continue
        const srcR = Math.floor(sr / spH * sp.rows.length)
        const ch = sp.rows[srcR][srcC]
        if (ch && ch !== ' ') { sheet.put(col, row, ch, ink); anyUnoccluded = true }
      }
    }
    if (!anyUnoccluded) continue
    drawnCount++
    // First-person spatial HP / progress bar above unoccluded entity
    if (v.camZ < 20 && rStart > topRow + 1) {
      const barFrac = v.ent.kind === 'foe' ? (v.ent.hp / Math.max(1, v.ent.maxHp)) : v.ent.progress
      const tag = barFrac != null
        ? `[${'#'.repeat(Math.round(barFrac * 4)).padEnd(4, '.')}]`
        : String(v.ent.name).slice(0, 10)
      sheet.write(Math.max(0, screenC - (tag.length >> 1)), rStart - 1, tag, v.ent.colour)
    }
  }

  const target = pickCenterEntity(snap)
  drawMinimap(sheet, snap, pal, cols, rows, forwardFromYaw)
  drawSpatialOverlay(sheet, {cols, rows, pal, action: state.action, actionTimer: state.actionTimer, timeSec: state.timeSec, reduced: state.reduced, target, entities, zBuf, px: p.x, pz: p.z, fx, fz, rx, rz, halfFov: HALF_FOV})
  return {viewMode: 'fp25d', visibleEntities: drawnCount, targetEntity: target, zBufCols: cols}
}

export function renderFp2D(sheet, snap, state) {
  const {cols, rows} = sheet
  const pal = THEME_PAL[normalizeTheme(snap.theme)]
  const room = snap.room, p = snap.player ?? {x: 32, z: 45}
  const snapped = Math.round((Number(snap.yaw) || 0) / (Math.PI / 4)) * (Math.PI / 4)
  const {fx, fz, rx, rz} = forwardFromYaw(snapped)
  const sfx = Math.round(fx), sfz = Math.round(fz), srx = Math.round(rx), srz = Math.round(rz)
  const bx = Math.floor(p.x), bz = Math.floor(p.z)
  const midC = cols >> 1, midR = rows >> 1
  const layers = [
    {d: 10, w: 0.08, h: 0.06},
    {d: 9, w: 0.10, h: 0.08},
    {d: 8, w: 0.13, h: 0.11},
    {d: 7, w: 0.17, h: 0.15},
    {d: 6, w: 0.22, h: 0.20},
    {d: 5, w: 0.28, h: 0.26},
    {d: 4, w: 0.36, h: 0.34},
    {d: 3, w: 0.46, h: 0.44},
    {d: 2, w: 0.60, h: 0.56},
    {d: 1, w: 0.78, h: 0.70},
  ]
  const solidAt = (wx, wz) => wx < 0 || wx >= W || wz < 0 || wz >= D ? 3 : (blockAt(room, wx, 4, wz) || blockAt(room, wx, EYE_Y, wz))
  // Perspective ground/horizon lines so open courtyards still read in depth
  for (let r = midR + 1; r < rows - 2; r++) {
    const ch = (r - midR) % 2 === 0 ? '.' : ' '
    if (ch !== ' ') for (let c = 0; c < cols; c += 2) sheet.put(c, r, ch, pal.floor)
  }
  for (let c = 0; c < cols; c++) sheet.put(c, midR, '-', pal.dim)
  for (const L of layers) {
    const cx = bx + sfx * L.d, cz = bz + sfz * L.d
    const fog = computeFogFactor(L.d, pal.fog * 0.95)
    const ch = rampChar(fog, RAMP_WALL)
    const halfW = Math.max(4, Math.floor(cols * L.w * 0.5))
    const halfH = Math.max(2, Math.floor(rows * L.h * 0.5))
    const cL = Math.max(0, midC - halfW), cR = Math.min(cols - 1, midC + halfW)
    const rT = Math.max(3, midR - halfH), rB = Math.min(rows - 2, midR + halfH)
    const leftId = solidAt(cx - srx, cz - srz)
    const rightId = solidAt(cx + srx, cz + srz)
    const centerId = solidAt(cx, cz)
    if (leftId) {
      const ink = hexShade(blockColour(leftId, pal.wallAlt), 0.3 + fog * 0.85)
      for (let r = rT; r <= rB; r++) for (let c = Math.max(0, cL - Math.max(2, Math.round(8 / L.d) + 1)); c <= cL; c++) sheet.put(c, r, c === cL ? '|' : ch, ink)
    }
    if (rightId) {
      const ink = hexShade(blockColour(rightId, pal.wallAlt), 0.3 + fog * 0.85)
      for (let r = rT; r <= rB; r++) for (let c = cR; c <= Math.min(cols - 1, cR + Math.max(2, Math.round(8 / L.d) + 1)); c++) sheet.put(c, r, c === cR ? '|' : ch, ink)
    }
    if (centerId) {
      const ink = hexShade(blockColour(centerId, pal.wall), 0.35 + fog * 0.9)
      for (let r = rT; r <= rB; r++) for (let c = cL; c <= cR; c++) {
        sheet.put(c, r, r === rT || r === rB ? '=' : (c === cL || c === cR ? '|' : ch), ink)
      }
    }
  }
  // Draw discrete depth-plate entities in front of the player
  const entities = collectBaseEntities(snap)
  let drawn = 0
  for (const ent of entities) {
    const dx = ent.x - p.x, dz = ent.z - p.z
    const dist = dx * fx + dz * fz
    const lat = dx * rx + dz * rz
    if (dist < 0.6 || dist > 14 || Math.abs(lat) > dist * 0.9) continue
    const sp = getEntitySprite(ent, {timeSec: state.timeSec, camX: p.x, camZ: p.z, reduced: state.reduced})
    const fog = computeFogFactor(dist, pal.fog * 1.1)
    const ink = hexShade(sp.ink, 0.3 + fog * 0.9)
    const sc = Math.round(midC + (lat / dist) * (cols * 0.42))
    const sr = Math.min(rows - 4, Math.max(4, midR - (sp.rows.length >> 1)))
    for (let r = 0; r < sp.rows.length; r++) {
      const line = sp.rows[r], c0 = sc - (line.length >> 1)
      for (let c = 0; c < line.length; c++) if (line[c] !== ' ') sheet.put(c0 + c, sr + r, line[c], ink)
    }
    drawn++
  }
  const target = pickCenterEntity(snap)
  drawMinimap(sheet, snap, pal, cols, rows, forwardFromYaw)
  drawSpatialOverlay(sheet, {cols, rows, pal, action: state.action, actionTimer: state.actionTimer, timeSec: state.timeSec, reduced: state.reduced, target, entities, zBuf: null, px: p.x, pz: p.z, fx, fz, rx, rz, halfFov: HALF_FOV})
  return {viewMode: 'fp2d', visibleEntities: drawn, targetEntity: target, zBufCols: 0}
}

export function renderTopDown(sheet, snap, {cols, rows, width, height, cw, ch}) {
  const pal = THEME_PAL[normalizeTheme(snap.theme)]
  const side = Math.max(128, Math.min(width - 48, height - 160, 560))
  const w = Math.floor(side / cw), h = Math.floor(side / ch)
  const c0 = Math.round((cols - w) / 2), r0 = Math.max(5, Math.round((rows - h) / 2) - 1)
  const blocks = snap.room?.blocks
  sheet.stars(rows, pal.dim)
  const mapC = x => c0 + Math.floor(Math.max(0, Math.min(63.9, x)) / 64 * w)
  const mapR = z => r0 + Math.floor(Math.max(0, Math.min(63.9, z)) / 64 * h)
  for (let i = 0; i < h; i++) for (let k = 0; k < w; k++) {
    let wall = false
    if (blocks?.length >= 64 * 64 * 5) {
      for (let z = Math.floor(i / h * 64); z < (i + 1) / h * 64 && !wall; z++) {
        for (let x = Math.floor(k / w * 64); x < (k + 1) / w * 64; x++) {
          if (blocks[(4 * 64 + z) * 64 + x]) { wall = true; break }
        }
      }
    }
    sheet.put(c0 + k, r0 + i, wall ? '#' : (i + k) % 2 ? ' ' : '.', wall ? pal.minimapWall : pal.dim)
  }
  const entities = collectBaseEntities(snap)
  for (const ent of entities) {
    const chEnt = ent.kind === 'temple' ? 'O' : ent.kind === 'bot' ? 'B' : ent.kind === 'foe' ? '!' : ent.kind === 'pin' ? 'P' : '&'
    sheet.put(mapC(ent.x), mapR(ent.z), chEnt, ent.colour)
  }
  if (snap.player) {
    const {fx, fz} = forwardFromYaw(snap.yaw)
    const pc = mapC(snap.player.x), pr = mapR(snap.player.z)
    sheet.put(pc, pr, '@', '#6ff0da')
    sheet.put(pc + Math.round(fx), pr + Math.round(fz), Math.abs(fx) > Math.abs(fz) ? (fx > 0 ? '>' : '<') : (fz > 0 ? 'v' : '^'), '#6ff0da')
  }
  sheet.write(Math.max(1, c0), r0 - 1, '@ you  # wall  & thing  O temple  B bot  ! foe  P pin'.slice(0, cols - 2), pal.hud)
  return {viewMode: 'topdown', visibleEntities: entities.length, targetEntity: pickCenterEntity(snap), zBufCols: 0}
}
