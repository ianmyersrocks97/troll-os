// HUD overlay helpers (minimap, crosshair, clamped VFX, foreground hands, acoustic cues)
// for the CPU-only First-Person 2.5D & 2D Step-Grid renderer.

import {W, H, D, inside} from './room.js'
import {getHandFrame, getSpellRingFrame, getAcousticCue} from './fp25d-sprites.js'

function blockAt(room, x, y, z) {
  if (!room?.blocks || !inside(x, y, z)) return 0
  return room.blocks[(y * D + z) * W + x] || 0
}

export function drawMinimap(sheet, snap, pal, cols, rows, forwardFromYaw) {
  const mw = Math.min(18, Math.max(11, Math.floor(cols * 0.16)))
  const mh = Math.min(9, Math.max(6, Math.floor(rows * 0.24)))
  const c0 = cols - mw - 2, r0 = 4
  if (c0 < 10 || rows < mh + 8) return null
  const p = snap.player ?? {x: 32, z: 45}
  const by = Math.max(0, Math.min(H - 1, Math.floor(Number.isFinite(p?.y) ? p.y : 4)))
  const {fx, fz} = forwardFromYaw(snap.yaw)
  sheet.write(c0, r0 - 1, '+' + '-'.repeat(mw) + '+', pal.dim)
  for (let i = 0; i < mh; i++) {
    sheet.put(c0, r0 + i, '|', pal.dim)
    sheet.put(c0 + mw + 1, r0 + i, '|', pal.dim)
    const wz = Math.floor(p.z + (i - Math.floor(mh / 2)))
    for (let k = 0; k < mw; k++) {
      const wx = Math.floor(p.x + (k - Math.floor(mw / 2)))
      let ch = ' ', ink = pal.dim
      if (wx >= 0 && wx < W && wz >= 0 && wz < D) {
        const wall = blockAt(snap.room, wx, by, wz) || blockAt(snap.room, wx, by + 1, wz)
        if (wall) { ch = '#'; ink = pal.minimapWall }
        else if ((wx + wz) % 2 === 0) ch = '.'
      }
      sheet.put(c0 + 1 + k, r0 + i, ch, ink)
    }
  }
  sheet.write(c0, r0 + mh, '+' + '-'.repeat(mw) + '+', pal.dim)
  const midC = c0 + 1 + Math.floor(mw / 2), midR = r0 + Math.floor(mh / 2)
  const dirCh = Math.abs(fx) > Math.abs(fz) ? (fx > 0 ? '>' : '<') : (fz > 0 ? 'v' : '^')
  sheet.put(midC, midR, dirCh, '#6ff0da')
  return {x: c0, y: r0 - 1, w: mw + 2, h: mh + 2}
}

export function drawSpatialOverlay(sheet, {cols, rows, pal, action, actionTimer, timeSec, reduced, target, entities, zBuf, px, pz, fx, fz, rx, rz, halfFov}) {
  const midC = cols >> 1, midR = rows >> 1
  sheet.put(midC, midR, '+', target ? '#ff8a9c' : '#6ff0da')
  if (action === 'cast' || (action === 'punch' && actionTimer > 0.12)) {
    const vfx = getSpellRingFrame(timeSec, reduced)
    const vr0 = midR - (vfx.rows.length >> 1)
    for (let r = 0; r < vfx.rows.length; r++) {
      const line = vfx.rows[r], vc0 = midC - (line.length >> 1)
      for (let c = 0; c < line.length; c++) {
        if (line[c] !== ' ') sheet.put(vc0 + c, vr0 + r, line[c], action === 'cast' ? '#6ff0da' : '#ffc27a')
      }
    }
  }
  // Stop-motion foreground hands anchored above bottom #world-bar
  const hand = getHandFrame(action, timeSec, reduced)
  for (const h of hand.hands) {
    const hc0 = midC + h.dx, hr0 = rows + h.dy - 5
    for (let r = 0; r < h.rows.length; r++) {
      const line = h.rows[r]
      for (let c = 0; c < line.length; c++) {
        if (line[c] !== ' ') sheet.put(hc0 + c, hr0 + r, line[c], action === 'guard' ? '#8fe6ff' : '#fbf1e4')
      }
    }
  }
  // Floating acoustic cues for nearby active entities
  for (const ent of entities) {
    const dx = ent.x - px, dz = ent.z - pz
    const cue = getAcousticCue(ent, Math.hypot(dx, dz))
    if (!cue) continue
    const camZ = dx * fx + dz * fz
    const camX = dx * rx + dz * rz
    if (camZ <= 0.5 || camZ > 16) continue
    const col = Math.round(midC + (camX / (camZ * halfFov)) * midC)
    if (col < 2 || col >= cols - cue.length - 1) continue
    const occluded = zBuf && camZ >= zBuf[Math.min(zBuf.length - 1, Math.max(0, col))]
    const row = Math.max(3, Math.min(rows - 7, midR - Math.round(rows * 0.25 / Math.max(1, camZ)) - 1))
    sheet.write(col - (cue.length >> 1), row, cue, occluded ? pal.dim : ent.colour)
  }
  if (target) {
    const prompt = `[E] ${target.name} (${target.dist.toFixed(1)}m)`
    sheet.write(Math.max(1, midC - (prompt.length >> 1)), Math.max(3, rows - 6), prompt, pal.hud)
  }
}
