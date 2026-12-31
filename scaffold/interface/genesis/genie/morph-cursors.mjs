// The 13 Trollie Morph Cursor Systems — 2D & true 3D WebGL2 PBR material cursors tied to Troll OS styles & filters.
// Zero external dependencies: works identically across Home Room, World Tree, Sandbox, Arcane Arena, and Node tests.
// Liquid, jelly, clay, ink, paint, and cord styles feature 6-node spring-drag physics so they physically stretch and drag as you move.

import {isWebGL3DStyle, renderMorph3D} from './morph-3d-gl.mjs'

const TAU = Math.PI * 2
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v))
const lerp = (a, b, t) => a + (b - a) * t
const fract = v => v - Math.floor(v)
const hash = v => fract(Math.sin(v * 127.1 + 311.7) * 43758.5453123)
const BAYER4 = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5]
const CIPHER = '0123456789ABCDEF@#$%&*+='

// ---------------------------------------------------------------- 13 Cursor Manifests
const styleByKey = new Map()
function cursorSpec(index, id, name, material, dimension, palette, accent, aliases) {
  const spec = Object.freeze({
    index,
    id,
    name,
    material,
    dimension, // '2D' | '2.5D' | '3D'
    palette: Object.freeze(palette.split(' ').map(c => '#' + c)),
    accent: '#' + accent,
  })
  styleByKey.set(id, spec)
  for (const alias of aliases.split(' ')) {
    if (alias) styleByKey.set(alias, spec)
  }
  return spec
}

export const MORPH_CURSORS = Object.freeze([
  cursorSpec(
    0, 'magnetic_ferrofluid', 'Magnetic Ferrofluid', 'Ink Blob Mag-Fluid', '3D',
    '05050a 161822 4c5268 c8d0e4 ffffff', 'ff625c',
    'cre_cel_ferrofluid CRE cel_ink_outline cel_ink neobrutalism anime_cel printed_comic linocut cre_ink indigo',
  ),
  cursorSpec(
    1, 'oscilloscope_mercury', 'Oscilloscope Mercury', 'CRT Phosphor', '2D',
    '021a14 079976 2ef5b8 8bffdf f0fffa', '43e8ff',
    'aud_crt_mercury AUD crt_phosphor crt_scan orbit_radial aud_crt',
  ),
  cursorSpec(
    2, 'encrypted_ascii_swarm', 'Encrypted ASCII Swarm', 'Bayer Halftone', '2D',
    '041a0b 0f7a38 30e870 aeff88 f2ffea', '5dff86',
    'sec_bayer_ascii SEC bayer_halftone bayer_dots dos_tui sec_bayer lime',
  ),
  cursorSpec(
    3, 'origami_folder', 'Origami Paper Crane', 'Origami Folder', '3D',
    '5a3820 b37943 d9c6ae f2ebe1 ffffff', 'f3ce91',
    'bkp_torn_origami BKP torn_paper origami_fold system_classic paper_cutout cardboard paper bkp_origami',
  ),
  cursorSpec(
    4, 'low_poly_glitch_blob', 'Low-Poly Glitch Blob', 'PS1 / PSX Retro 3D', '3D',
    '211039 6d4ce0 5be7ff ef73ce ffd671', 'ef73ce',
    'arc_ps1_glitch ARC ps1_psx ps1_poly nes_8bit arc_ps1',
  ),
  // Generic chamfered matte nursery/voxel blocks — no studs, no brand hexes.
  cursorSpec(
    5, 'snapping_block_swarm', 'Snapping Block Swarm', 'Toy Block Voxel', '3D',
    '362625 5c928c 8fae9a ca805a eac280', 'fff1d6',
    'ops_toy_blocks OPS toy_block_voxel toy_blocks win98 toy_bricks mosaic_tiles stained_glass ops_blocks',
  ),
  cursorSpec(
    6, 'stepped_clay', 'Stepped Clay', 'Stop-Motion Miniature', '3D',
    '4a2119 9d4232 c95e43 e58e6c ffd6ba', 'efb486',
    'fab_stopmotion_clay FAB stopmotion_miniature clay_sculpt blueprint_tech clay felt fab_clay',
  ),
  cursorSpec(
    7, 'chroma_key_gel', 'Chroma Key Gel', 'Depth Pixelization', '3D',
    '0d3614 2c9e24 72eb34 c6ff6b f3ffd6', '40eff9',
    'vid_depth_pixel VID depth_pixelization depth_pixel broadcast_tally soft_pixel pixel vid_pixel',
  ),
  cursorSpec(
    8, 'cursor_wireframe', 'Cursor Wireframe', 'ASCII Matrix / CAD', '3D',
    '081822 17627a 28cce8 8ef2ff ffffff', '62ffff',
    'dev_ascii_wireframe DEV ascii_matrix ascii swiss_mono engraved ascii_mosaic hybrid default ocean dev_ascii',
  ),
  cursorSpec(
    9, 'bleeding_ink_wash', 'Bleeding Ink Wash', 'Watercolor / Sumi-e', '3D',
    '12192c 2c4166 5c78a8 9eb4d6 f5efe6', '687ca3',
    'doc_watercolor_ink DOC watercolor watercolor_wash tufte_print wax_crayon doc_watercolor berry',
  ),
  cursorSpec(
    10, 'graphite_dust', 'Graphite Dust', 'Ink Crosshatch / Sketch', '2D',
    '18181b 3d3e42 6b6c70 a8a8ad f5f4ee', 'c8c6bc',
    'fin_ink_graphite FIN ink_crosshatch ink_hatch aero_ledger crosshatch_ink graphite fin_hatch',
  ),
  cursorSpec(
    11, 'living_paint_dab', 'Living Paint Dab', 'Gouache & Oil / Impasto', '3D',
    '54151e 9c232f d63b33 f27e3d ffcd69', 'ffcd69',
    'lor_gouache_paint LOR gouache_oil gouache_dab eink_parchment gouache kuwahara_oil lor_gouache peach',
  ),
  cursorSpec(
    12, 'braided_cord', 'Braided Cord', 'Multi-Gauge Knit / Textile', '3D',
    '3d251d 7c523c b5815c d9b086 f5e2c4', 'f4c38a',
    'fld_knit_cord FLD multi_gauge_knit knit_yarn highvis_industrial knit cross_stitch burlap corduroy embroidery crochet fld_knit',
  ),
])

/** Resolves any Pantheon Room, Track A filter, Track B skin, Morph Entity, World Tree look, or Box mode to its Cursor spec. */
export function cursorStyleFor(input) {
  if (!input) return MORPH_CURSORS[8] // cursor_wireframe default
  if (typeof input === 'string') return styleByKey.get(input) ?? MORPH_CURSORS[8]
  if (typeof input === 'object') {
    for (const key of [input.morphEntity, input.entityId, input.presetId, input.trackA, input.shaderId, input.lookId, input.trackB, input.skinId, input.motif, input.id]) {
      if (typeof key === 'string' && key !== 'default' && key !== 'mixed' && styleByKey.has(key)) {
        return styleByKey.get(key)
      }
    }
  }
  return MORPH_CURSORS[8]
}

// ---------------------------------------------------------------- Pure State & Liquid/Jelly Stretch-Drag Physics
// Material-tuned spring physics for the 6-node volumetric stretch & drag spine.
const DRAG_PHYSICS = Object.freeze({
  chroma_key_gel:       {stiffness: 165, damping: 12.5, maxStretch: 42}, // super stretchy elastic jelly with bouncy overshoot
  magnetic_ferrofluid:  {stiffness: 225, damping: 15.5, maxStretch: 36}, // sleek taut liquid metal bridge
  living_paint_dab:     {stiffness: 112, damping: 16.5, maxStretch: 40}, // heavy syrupy impasto paint smear
  stepped_clay:         {stiffness: 128, damping: 18.0, maxStretch: 32}, // malleable stop-motion clay drag
  bleeding_ink_wash:    {stiffness: 140, damping: 13.5, maxStretch: 44}, // flowing fluid sumi-e pigment tail
  snapping_block_swarm: {stiffness: 260, damping: 18.0, maxStretch: 22}, // inertial voxel lag
  braided_cord:         {stiffness: 180, damping: 16.0, maxStretch: 44}, // braided rope drape
  default:              {stiffness: 190, damping: 15.0, maxStretch: 32},
})

export function createMorphCursorState({style = 'cursor_wireframe', maxTrail = 20, maxParticles = 32} = {}) {
  const rope = Array.from({length: 10}, (_, i) => ({x: 0, y: i * 4}))
  const dragNodes = Array.from({length: 6}, () => ({x: 0, y: 0, vx: 0, vy: 0}))
  const trail = []
  const particles = []
  const s = {
    style: cursorStyleFor(style),
    x: 0,
    y: 0,
    vx: 0,
    vy: 0,
    speed: 0,
    angle: -Math.PI * 0.72,
    shake: 0,
    stretch: 0, // current elastic stretch magnitude in pixels
    down: false,
    hoverInteractive: false,
    clickBurst: 0,
    clickAge: 9,
    clickX: 0,
    clickY: 0,
    time: 0,
    active: false,
    trail,
    particles,
    rope,
    dragNodes,
    _lastVx: 0,
    _lastVy: 0,
    _trailAcc: 0,
    setStyle(next) {
      const resolved = cursorStyleFor(next)
      if (resolved.id !== s.style.id) {
        s.style = resolved
        s.trail.length = 0
        s.particles.length = 0
        for (const n of dragNodes) { n.x = s.x; n.y = s.y; n.vx = 0; n.vy = 0 }
      }
      return s.style
    },
    move(x, y, dt = 1 / 60, {interactive = false} = {}) {
      const step = Math.max(0.004, Math.min(0.1, dt))
      if (!s.active) {
        s.x = x; s.y = y; s.active = true
        for (let i = 0; i < rope.length; i++) { rope[i].x = x + i * 2.5; rope[i].y = y + i * 3.5 }
        for (const n of dragNodes) { n.x = x; n.y = y; n.vx = 0; n.vy = 0 }
      }
      const dx = x - s.x, dy = y - s.y
      const nvx = dx / step, nvy = dy / step
      const nspd = Math.hypot(nvx, nvy)
      // Detect sharp direction reversals ("shake") for ferrofluid dispersion & clay/dust scatter.
      const dot = nvx * s._lastVx + nvy * s._lastVy
      if (dot < -25000 && nspd > 260) {
        s.shake = clamp(s.shake + 0.42, 0, 1.4)
      } else if (nspd > 780) {
        s.shake = clamp(s.shake + step * 2.2, 0, 1.2)
      }
      s.vx = lerp(s.vx, nvx, 0.55)
      s.vy = lerp(s.vy, nvy, 0.55)
      s.speed = Math.hypot(s.vx, s.vy)
      if (s.speed > 35) s.angle = Math.atan2(s.vy, s.vx)
      s._lastVx = nvx; s._lastVy = nvy
      s.x = x; s.y = y
      s.hoverInteractive = Boolean(interactive)
      s._trailAcc += Math.hypot(dx, dy)
      if (s._trailAcc >= 5) {
        s._trailAcc = 0
        trail.push({
          x, y, vx: s.vx, vy: s.vy, age: 0, life: 0.28,
          glyph: CIPHER[Math.floor(hash(s.time * 91 + x + y) * CIPHER.length)],
          rot: s.angle + (hash(x * 0.13 + y * 0.29) - 0.5) * 1.4,
          size: 3 + hash(x * 0.37 + s.time) * 5,
        })
        if (trail.length > maxTrail) trail.shift()
      }
      // Emit motion micro-particles for dusty/gel/shard/ferrofluid materials.
      if (s.speed > 180 && particles.length < maxParticles && hash(s.time * 123 + x) > 0.42) {
        const a = s.angle + Math.PI + (hash(s.time * 47 + y) - 0.5) * 1.6
        const spd = 24 + hash(x + y * 1.7) * 90
        particles.push({
          x: x + (hash(y) - 0.5) * 10,
          y: y + (hash(x) - 0.5) * 10,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd,
          age: 0,
          life: 0.22 + hash(x * 0.7) * 0.24,
          size: 1.8 + hash(y * 0.3) * 3.8,
          rot: hash(x + s.time) * TAU,
          vrot: (hash(y + s.time) - 0.5) * 10,
          kind: 'motion',
          glyph: CIPHER[Math.floor(hash(x * 0.19 + y) * CIPHER.length)],
          colorIndex: Math.floor(hash(x * 3.1 + y) * 5),
        })
      }
    },
    press(x = s.x, y = s.y) {
      s.x = x; s.y = y; s.down = true
      s.clickBurst = 1
      s.clickAge = 0
      s.clickX = x; s.clickY = y
      s.shake = Math.max(0, s.shake * 0.25) // ferrofluid snaps back together on click!
      const count = 12
      for (let i = 0; i < count; i++) {
        if (particles.length >= maxParticles) particles.shift()
        const a = (i / count) * TAU + (hash(i + s.time * 17) - 0.5) * 0.35
        const spd = 55 + hash(i * 11.3 + s.time) * 135
        particles.push({
          x, y,
          vx: Math.cos(a) * spd,
          vy: Math.sin(a) * spd,
          age: 0,
          life: 0.26 + hash(i * 7.1) * 0.22,
          size: 2.2 + hash(i * 5.3) * 4.2,
          rot: a,
          vrot: (hash(i * 19.7) - 0.5) * 14,
          kind: 'click',
          glyph: CIPHER[Math.floor(hash(i * 23.1 + s.time * 13) * CIPHER.length)],
          colorIndex: i % 5,
        })
      }
    },
    release() {
      s.down = false
    },
    step(dt, {calm = false} = {}) {
      const d = Math.max(0, Math.min(0.05, dt))
      if (calm) {
        s.vx = s.vy = s.speed = s.shake = s.stretch = 0
        s.clickBurst = Math.max(0, s.clickBurst - d * 6)
        s.trail.length = 0
        s.particles.length = 0
        for (let i = 0; i < rope.length; i++) { rope[i].x = s.x + i * 2.5; rope[i].y = s.y + i * 3.5 }
        for (const n of dragNodes) { n.x = s.x; n.y = s.y; n.vx = 0; n.vy = 0 }
        return
      }
      s.time += d
      s.clickAge += d
      s.clickBurst = Math.max(0, s.clickBurst - d * 3.4)
      s.shake = Math.max(0, s.shake - d * 2.1)
      const decay = Math.exp(-d * 11)
      s.vx *= decay
      s.vy *= decay
      s.speed = Math.hypot(s.vx, s.vy)

      // 6-node damped spring-chain stretch & drag physics for all liquid, jelly, paint, clay, and ink styles!
      const cfg = DRAG_PHYSICS[s.style.id] ?? DRAG_PHYSICS.default
      dragNodes[0].x = s.x; dragNodes[0].y = s.y; dragNodes[0].vx = s.vx; dragNodes[0].vy = s.vy
      for (let i = 1; i < dragNodes.length; i++) {
        const prev = dragNodes[i - 1], cur = dragNodes[i]
        const stiff = cfg.stiffness * (1 - i * 0.08)
        const ax = (prev.x - cur.x) * stiff - cur.vx * cfg.damping
        const ay = (prev.y - cur.y) * stiff - cur.vy * cfg.damping
        cur.vx += ax * d
        cur.vy += ay * d
        cur.x += cur.vx * d
        cur.y += cur.vy * d
        // Clamp max elastic tether from head so volume stays crisp inside the 3D field
        const rx = cur.x - s.x, ry = cur.y - s.y
        const dist = Math.hypot(rx, ry)
        if (dist > cfg.maxStretch) {
          const k = cfg.maxStretch / dist
          cur.x = s.x + rx * k
          cur.y = s.y + ry * k
        }
      }
      s.stretch = Math.hypot(dragNodes[5].x - s.x, dragNodes[5].y - s.y)

      for (let i = trail.length - 1; i >= 0; i--) {
        trail[i].age += d
        if (trail[i].age >= trail[i].life) trail.splice(i, 1)
      }
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i]
        p.age += d
        if (p.age >= p.life) { particles.splice(i, 1); continue }
        p.x += p.vx * d
        p.y += p.vy * d
        p.vx *= Math.exp(-d * 5.2)
        p.vy *= Math.exp(-d * 5.2)
        p.rot += p.vrot * d
      }
      // Verlet-style rope relaxation for Braided Cord (style 13).
      rope[0].x = s.x; rope[0].y = s.y
      const seg = s.down ? 3.2 : 4.4
      for (let i = 1; i < rope.length; i++) {
        const prev = rope[i - 1], cur = rope[i]
        cur.y += 18 * d // gentle gravity drape
        const dx = cur.x - prev.x, dy = cur.y - prev.y
        const dist = Math.hypot(dx, dy) || 0.001
        cur.x = prev.x + (dx / dist) * seg
        cur.y = prev.y + (dy / dist) * seg
      }
    },
  }
  return s
}

// ---------------------------------------------------------------- Tiny 3D Math Helpers (Origami, PS1, Voxel, CAD Wireframe)
function rot3([x, y, z], rx, ry, rz) {
  const cy = Math.cos(ry), sy = Math.sin(ry)
  const x1 = x * cy + z * sy, z1 = -x * sy + z * cy
  const cx = Math.cos(rx), sx = Math.sin(rx)
  const y2 = y * cx - z1 * sx, z2 = y * sx + z1 * cx
  const cz = Math.cos(rz), sz = Math.sin(rz)
  return [x1 * cz - y2 * sz, x1 * sz + y2 * cz, z2]
}
function proj3([x, y, z], ox, oy, scale = 1, fov = 150, snap = 0) {
  const k = fov / Math.max(25, fov - z)
  let px = ox + x * scale * k, py = oy + y * scale * k
  if (snap > 0) {
    px = Math.round(px / snap) * snap
    py = Math.round(py / snap) * snap
  }
  return [px, py, z]
}
function faceNormal(a, b, c) {
  const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2]
  const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2]
  const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx
  const len = Math.hypot(nx, ny, nz) || 1
  return [nx / len, ny / len, nz / len]
}
function shadeHex(hex, factor) {
  const n = parseInt(hex.slice(1), 16)
  const r = clamp(Math.round(((n >> 16) & 255) * factor), 0, 255)
  const g = clamp(Math.round(((n >> 8) & 255) * factor), 0, 255)
  const b = clamp(Math.round((n & 255) * factor), 0, 255)
  return `rgb(${r},${g},${b})`
}

function drawIsoBlock(ctx, cx, cy, sz, topCol, leftCol, rightCol, outline = '#261b18') {
  const w = sz * 0.866, h = sz * 0.5
  // Top diamond
  ctx.beginPath()
  ctx.moveTo(cx, cy - sz)
  ctx.lineTo(cx + w, cy - h)
  ctx.lineTo(cx, cy)
  ctx.lineTo(cx - w, cy - h)
  ctx.closePath()
  ctx.fillStyle = topCol; ctx.fill()
  ctx.strokeStyle = outline; ctx.lineWidth = 0.8; ctx.stroke()
  // Left face
  ctx.beginPath()
  ctx.moveTo(cx - w, cy - h)
  ctx.lineTo(cx, cy)
  ctx.lineTo(cx, cy + sz)
  ctx.lineTo(cx - w, cy + h)
  ctx.closePath()
  ctx.fillStyle = leftCol; ctx.fill(); ctx.stroke()
  // Right face
  ctx.beginPath()
  ctx.moveTo(cx + w, cy - h)
  ctx.lineTo(cx, cy)
  ctx.lineTo(cx, cy + sz)
  ctx.lineTo(cx + w, cy + h)
  ctx.closePath()
  ctx.fillStyle = rightCol; ctx.fill(); ctx.stroke()
}

// ---------------------------------------------------------------- The 13 Material Cursor Painters
export function paintMorphCursor(ctx, state, {calm = false, scale = 1} = {}) {
  if (!ctx || !state?.active) return
  const {style, x, y, time, clickBurst, down, shake, speed, trail, particles} = state
  const p = style.palette
  const burst = calm ? 0 : clickBurst
  const t = calm ? 0 : time
  const sc = scale * (state.hoverInteractive ? 1.08 : 1)

  ctx.save()
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'

  // True 3D WebGL2 SDF PBR rendering path for all volumetric 3D materials (Ferrofluid, Clay, Gel, Paint, Cord, Voxels, Sumi-e Brush)
  if (isWebGL3DStyle(style.id)) {
    const BOX = 112 * sc
    const HALF = BOX * 0.5
    // Map the 6 spring-drag nodes (or braided Verlet rope nodes) into GL [-1, 1] space (Y-up)
    const srcNodes = style.id === 'braided_cord'
      ? [0, 2, 4, 6, 8, 9].map(idx => state.rope[idx] ?? {x, y})
      : state.dragNodes
    const glNodes = srcNodes.map(n => ({
      x: (n.x - x) / (HALF * 0.85),
      y: -(n.y - y) / (HALF * 0.85),
    }))
    const glCanvas = renderMorph3D({
      mode: 'cursor',
      styleId: style.id,
      time: t,
      burst,
      expand: clamp(shake * 0.9 + (speed > 420 ? (speed - 420) / 850 : 0), 0, 1.2),
      speed: clamp(speed / 650, 0, 1.5),
      calm,
      nodes: glNodes,
    })
    if (glCanvas) {
      // Subtle ambient particles (water drops, gel beads, voxel sparks, fuzzy fibers) around the 3D render
      for (const pt of particles) {
        const a = 1 - pt.age / pt.life
        ctx.beginPath(); ctx.arc(pt.x, pt.y, pt.size * a * 0.65 * sc, 0, TAU)
        ctx.fillStyle = style.id === 'chroma_key_gel' ? `rgba(170,255,90,${(a * 0.8).toFixed(2)})`
          : style.id === 'magnetic_ferrofluid' ? `rgba(18,22,34,${(a * 0.85).toFixed(2)})`
          : style.id === 'living_paint_dab' ? `rgba(214,59,51,${(a * 0.8).toFixed(2)})`
          : style.id === 'snapping_block_swarm' ? `rgba(255,241,214,${(a * 0.85).toFixed(2)})`
          : `rgba(180,195,220,${(a * 0.55).toFixed(2)})`
        ctx.fill()
      }
      ctx.drawImage(glCanvas, x - HALF, y - HALF, BOX, BOX)
      ctx.restore()
      return
    }
  }

  switch (style.id) {
    // -------------------------------- 01. MAGNETIC FERROFLUID (2.5D)
    case 'magnetic_ferrofluid': {
      const disp = calm ? 0 : clamp(shake * 0.9 + (speed > 450 ? (speed - 450) / 900 : 0), 0, 1) * (1 - burst)
      // Trail micro-droplets
      for (const tr of trail) {
        const a = 1 - tr.age / tr.life
        ctx.fillStyle = `rgba(10,12,20,${(a * 0.65).toFixed(2)})`
        ctx.beginPath(); ctx.arc(tr.x, tr.y, 2.5 * a * sc, 0, TAU); ctx.fill()
      }
      if (burst > 0.05) {
        // Click: razor-sharp magnetic ferrofluid needle striking hotspot with flared base & radial spikes
        const h = (24 + burst * 12) * sc
        const baseR = (11 + burst * 4) * sc
        ctx.save(); ctx.translate(x, y)
        // Radial liquid spikes bursting around impact point
        for (let i = 0; i < 10; i++) {
          const ang = (i / 10) * TAU + t * 2
          const len = (7 + burst * 12 * (0.65 + 0.35 * hash(i))) * sc
          ctx.beginPath()
          ctx.moveTo(Math.cos(ang) * 3 * sc, Math.sin(ang) * 3 * sc)
          ctx.lineTo(Math.cos(ang) * len, Math.sin(ang) * len * 0.65)
          ctx.strokeStyle = p[0]; ctx.lineWidth = 2.6 * sc; ctx.stroke()
          ctx.strokeStyle = 'rgba(200,208,228,0.55)'; ctx.lineWidth = 0.8 * sc; ctx.stroke()
        }
        const g = ctx.createLinearGradient(-baseR, 0, baseR, h)
        g.addColorStop(0, p[4]); g.addColorStop(0.25, p[2]); g.addColorStop(0.62, p[0]); g.addColorStop(1, p[1])
        ctx.beginPath()
        ctx.moveTo(0, 0) // razor needle tip at exact hotspot
        ctx.quadraticCurveTo(baseR * 0.22, h * 0.55, baseR, h)
        ctx.quadraticCurveTo(0, h * 0.86, -baseR, h)
        ctx.quadraticCurveTo(-baseR * 0.22, h * 0.55, 0, 0)
        ctx.closePath()
        ctx.fillStyle = g; ctx.fill()
        ctx.strokeStyle = p[3]; ctx.lineWidth = 1.15 * sc; ctx.stroke()
        ctx.restore()
      } else if (disp > 0.28) {
        // Shake/movement: violent dispersion into floating glossy magnetic droplets
        const count = 14
        for (let i = 0; i < count; i++) {
          const a = (i / count) * TAU + t * (2.6 + (i % 3))
          const rad = (5 + disp * (10 + hash(i * 5.1) * 18)) * sc
          const dx = Math.cos(a) * rad, dy = Math.sin(a) * rad
          const r = (2.1 + hash(i * 9.3) * 3.4) * sc
          ctx.beginPath(); ctx.arc(x + dx, y + dy, r, 0, TAU)
          ctx.fillStyle = p[0]; ctx.fill()
          ctx.beginPath(); ctx.arc(x + dx - r * 0.3, y + dy - r * 0.32, r * 0.32, 0, TAU)
          ctx.fillStyle = p[4]; ctx.fill()
        }
        // Central core droplet
        ctx.beginPath(); ctx.arc(x, y, 5.5 * sc, 0, TAU); ctx.fillStyle = p[0]; ctx.fill()
      } else {
        // Idle: glossy viscous teardrop with ferro-spikes at base and tip anchored at (x, y)
        ctx.save(); ctx.translate(x, y); ctx.rotate(0.42)
        const r = 10.5 * sc
        ctx.beginPath()
        ctx.moveTo(0, 0)
        for (let i = 0; i <= 24; i++) {
          const u = i / 24
          const ang = -Math.PI * 0.5 + u * TAU
          const spike = i > 4 && i < 20 ? Math.max(0, Math.sin(i * 2.7 + t * 5.2)) * 3.2 * sc : 0
          const bx = Math.cos(ang) * (r * 0.85 + spike)
          const by = 14 * sc + Math.sin(ang) * (r + spike)
          if (i === 0) ctx.moveTo(0, 0)
          else if (i === 1) ctx.quadraticCurveTo(r * 0.5, 5 * sc, bx, by)
          else ctx.lineTo(bx, by)
        }
        ctx.closePath()
        const g = ctx.createRadialGradient(-3 * sc, 11 * sc, 1 * sc, 0, 14 * sc, 14 * sc)
        g.addColorStop(0, p[4]); g.addColorStop(0.24, p[2]); g.addColorStop(0.65, p[0]); g.addColorStop(1, p[1])
        ctx.fillStyle = g; ctx.fill()
        ctx.strokeStyle = 'rgba(220,232,255,0.55)'; ctx.lineWidth = 1 * sc; ctx.stroke()
        // Glossy chrome specular crescent
        ctx.beginPath(); ctx.ellipse(-3.2 * sc, 11 * sc, 2.2 * sc, 4.4 * sc, -0.35, 0, TAU)
        ctx.fillStyle = 'rgba(255,255,255,0.75)'; ctx.fill()
        ctx.restore()
      }
      break
    }

    // -------------------------------- 02. OSCILLOSCOPE MERCURY (2D)
    case 'oscilloscope_mercury': {
      // Dynamic sine-wave phosphor trail with exponential decay
      if (trail.length > 1) {
        ctx.beginPath()
        for (let i = 0; i < trail.length; i++) {
          const tr = trail[i], u = i / trail.length
          const nx = -Math.sin(tr.rot), ny = Math.cos(tr.rot)
          const wave = Math.sin(u * 14 - t * 18) * 6 * u * sc
          const px = tr.x + nx * wave, py = tr.y + ny * wave
          i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)
        }
        ctx.strokeStyle = 'rgba(46,245,184,0.32)'; ctx.lineWidth = 5 * sc; ctx.stroke()
        ctx.strokeStyle = p[3]; ctx.lineWidth = 1.6 * sc; ctx.stroke()
      }
      ctx.save(); ctx.translate(x, y)
      if (burst > 0.05) {
        // Click: high-frequency Lissajous harmonic burst + expanding resonance ring
        const rr = (12 + (1 - burst) * 26) * sc
        ctx.beginPath(); ctx.arc(0, 0, rr, 0, TAU)
        ctx.strokeStyle = `rgba(67,232,255,${(burst * 0.75).toFixed(2)})`; ctx.lineWidth = 1.8 * sc; ctx.stroke()
        ctx.beginPath()
        const amp = (10 + burst * 8) * sc
        for (let i = 0; i <= 48; i++) {
          const a = (i / 48) * TAU
          const lx = Math.sin(a * 3 + t * 16) * amp
          const ly = Math.sin(a * 4) * amp * 0.85
          i === 0 ? ctx.moveTo(lx, ly) : ctx.lineTo(lx, ly)
        }
        ctx.strokeStyle = 'rgba(46,245,184,0.35)'; ctx.lineWidth = 4.5 * sc; ctx.stroke()
        ctx.strokeStyle = p[4]; ctx.lineWidth = 1.5 * sc; ctx.stroke()
      }
      // Phosphor CRT oscilloscope arrow waveform anchored at (0, 0)
      const jitter = calm ? 0 : Math.sin(t * 28) * 0.9 * sc
      ctx.beginPath()
      ctx.moveTo(0, 0)
      ctx.lineTo(1 * sc, 21 * sc)
      ctx.lineTo(6.5 * sc, 15.5 * sc)
      ctx.lineTo(11 * sc, 24 * sc)
      ctx.lineTo(14 * sc, 22.2 * sc)
      ctx.lineTo(9.5 * sc, 14 * sc)
      ctx.lineTo(17 * sc + jitter, 13.5 * sc)
      ctx.closePath()
      ctx.fillStyle = 'rgba(7,153,118,0.22)'; ctx.fill()
      ctx.strokeStyle = 'rgba(46,245,184,0.45)'; ctx.lineWidth = 4.5 * sc; ctx.stroke()
      ctx.strokeStyle = p[4]; ctx.lineWidth = 1.6 * sc; ctx.stroke()
      // Subtle scanlines inside pointer
      ctx.strokeStyle = 'rgba(2,26,20,0.45)'; ctx.lineWidth = 1
      for (let sy = 3 * sc; sy < 21 * sc; sy += 3 * sc) {
        ctx.beginPath(); ctx.moveTo(0, sy); ctx.lineTo(15 * sc, sy); ctx.stroke()
      }
      ctx.restore()
      break
    }

    // -------------------------------- 03. ENCRYPTED ASCII SWARM (2D + 4x4 Bayer)
    case 'encrypted_ascii_swarm': {
      ctx.font = `800 ${Math.round(9 * sc)}px ui-monospace, Consolas, monospace`
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
      // Streaming tail of tumbling cipher tokens
      for (const tr of trail) {
        const a = 1 - tr.age / tr.life
        ctx.fillStyle = `rgba(48,232,112,${(a * 0.85).toFixed(2)})`
        ctx.fillText(tr.glyph, tr.x + 8 * sc, tr.y + 10 * sc)
      }
      for (const pt of particles) {
        const a = 1 - pt.age / pt.life
        ctx.fillStyle = `rgba(174,255,136,${(a * 0.9).toFixed(2)})`
        ctx.fillText(pt.glyph, pt.x, pt.y)
      }
      ctx.save(); ctx.translate(x, y)
      if (burst > 0.08) {
        // Click: hyper-compressed flashing hexadecimal collision point
        const r = (5 + (1 - burst) * 18) * sc
        ctx.fillStyle = `rgba(4,26,11,${(burst * 0.85).toFixed(2)})`
        ctx.fillRect(-14 * sc, -8 * sc, 28 * sc, 16 * sc)
        ctx.strokeStyle = p[3]; ctx.lineWidth = 1.4 * sc
        ctx.strokeRect(-14 * sc, -8 * sc, 28 * sc, 16 * sc)
        ctx.fillStyle = p[4]
        ctx.fillText('0xFF', 0, 0)
        // Bayer scatter ring
        for (let i = 0; i < 8; i++) {
          const ang = (i / 8) * TAU + t * 5
          ctx.fillStyle = i % 2 ? p[2] : p[3]
          ctx.fillRect(Math.cos(ang) * r - 1.5, Math.sin(ang) * r - 1.5, 3 * sc, 3 * sc)
        }
      } else {
        // Arrow outline formed from glowing ASCII glyphs + 4x4 Bayer halftone dots
        const pts = [
          [0, 0], [0, 6], [0, 12], [0, 18], [5, 14], [10, 19],
          [11, 12], [15, 12], [10, 8], [5, 4], [4, 9],
        ]
        const step = Math.floor(t * 10)
        for (let i = 0; i < pts.length; i++) {
          const [gx, gy] = pts[i]
          const bayerVal = BAYER4[(i * 3) & 15] / 16
          if (!calm && bayerVal > 0.82 && (step + i) % 3 === 0) continue
          const ch = CIPHER[(i * 5 + step) % CIPHER.length]
          ctx.fillStyle = p[0]
          ctx.fillText(ch, gx * sc + 1, gy * sc + 1)
          ctx.fillStyle = i === 0 ? p[4] : i % 3 === 0 ? p[3] : p[2]
          ctx.fillText(ch, gx * sc, gy * sc)
        }
      }
      ctx.restore()
      break
    }

    // -------------------------------- 04. ORIGAMI PAPER CRANE (3D)
    case 'origami_folder': {
      // Folded paper air-trail gliders
      for (let i = 0; i < trail.length; i += 2) {
        const tr = trail[i], a = 1 - tr.age / tr.life
        ctx.save(); ctx.translate(tr.x + 10 * sc, tr.y + 10 * sc); ctx.rotate(tr.rot)
        ctx.beginPath(); ctx.moveTo(-6 * sc, 0); ctx.lineTo(5 * sc, -3 * sc); ctx.lineTo(2 * sc, 3 * sc); ctx.closePath()
        ctx.fillStyle = `rgba(242,235,225,${(a * 0.55).toFixed(2)})`; ctx.fill()
        ctx.restore()
      }
      if (burst > 0.05) {
        // Paper crease polygonal shock ripple at target
        ctx.save(); ctx.translate(x, y)
        const r = (6 + (1 - burst) * 20) * sc
        ctx.beginPath()
        for (let i = 0; i < 6; i++) {
          const a = (i / 6) * TAU + 0.3
          i === 0 ? ctx.moveTo(Math.cos(a) * r, Math.sin(a) * r) : ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r)
        }
        ctx.closePath()
        ctx.strokeStyle = `rgba(255,245,219,${(burst * 0.85).toFixed(2)})`; ctx.lineWidth = 1.6 * sc; ctx.stroke()
        ctx.restore()
      }
      // 3D articulated origami crane mesh — crisp white folded paper, beak tip anchored at (x, y)
      const qTime = calm ? 0 : Math.floor(t * 16) / 16
      const flap = burst > 0.05 ? -0.85 * burst : Math.sin(qTime * 11 + clamp(speed / 120, 0, 5)) * 0.55
      const pitch = burst > 0.05 ? 0.42 * burst : -0.14
      const roll = clamp(state.vx * 0.0005, -0.35, 0.35)
      const verts = [
        [0, 0, 0],                                               // 0 beak tip
        [6, -4, 2],                                              // 1 head crown
        [8, 6, 0],                                               // 2 chest/neck base
        [15, 10, 0],                                             // 3 body center
        [25, 2, -2],                                             // 4 tail tip
        [10, -4 - Math.sin(flap) * 11, -14 * Math.cos(flap)],    // 5 left wing tip
        [15, 1 - Math.sin(flap) * 10, 14 * Math.cos(flap)],      // 6 right wing tip
        [18, 13, 0],                                             // 7 lower body keel
      ]
      const tris = [
        [0, 1, 2, '#ffffff'],
        [2, 3, 5, '#ffffff'],
        [3, 7, 5, '#ebe4d8'],
        [2, 3, 6, '#f5efe6'],
        [3, 7, 6, '#d9cebe'],
        [3, 4, 7, '#e6ded0'],
      ]
      const transformed = verts.map(v => rot3(v, pitch, 0.28 + roll, 0.08))
      const [bx, by] = proj3(transformed[0], x, y, sc)
      const dx = x - bx, dy = y - by
      const projected = transformed.map(v => {
        const [px, py, pz] = proj3(v, x, y, sc)
        return [px + dx, py + dy, pz]
      })
      const faces = tris.map(([i0, i1, i2, col]) => {
        const a = transformed[i0], b = transformed[i1], c = transformed[i2]
        const n = faceNormal(a, b, c)
        const light = clamp(0.8 + (n[0] * -0.3 + n[1] * -0.5 + n[2] * 0.4) * 0.28, 0.72, 1.06)
        const depth = (projected[i0][2] + projected[i1][2] + projected[i2][2]) / 3
        return {pts: [projected[i0], projected[i1], projected[i2]], depth, fill: shadeHex(col, light)}
      }).sort((a, b) => a.depth - b.depth)

      for (const f of faces) {
        ctx.beginPath()
        ctx.moveTo(f.pts[0][0], f.pts[0][1])
        ctx.lineTo(f.pts[1][0], f.pts[1][1])
        ctx.lineTo(f.pts[2][0], f.pts[2][1])
        ctx.closePath()
        ctx.fillStyle = f.fill; ctx.fill()
        ctx.strokeStyle = '#6f5a46'; ctx.lineWidth = 0.9 * sc; ctx.stroke()
      }
      break
    }

    // -------------------------------- 05. LOW-POLY GLITCH BLOB (3D PS1/PSX)
    case 'low_poly_glitch_blob': {
      const snap = calm ? 0 : 2.5 * sc // authentic PS1 vertex snapping!
      const qT = calm ? 0 : Math.floor(t * 15) / 15 // 15 fps retro cadence
      // Floating trailing polygon shards
      for (const tr of trail) {
        const a = 1 - tr.age / tr.life
        ctx.save(); ctx.translate(Math.round(tr.x / 3) * 3, Math.round(tr.y / 3) * 3); ctx.rotate(tr.rot)
        const sz = tr.size * a * sc
        ctx.beginPath(); ctx.moveTo(0, -sz); ctx.lineTo(sz, sz); ctx.lineTo(-sz, sz * 0.6); ctx.closePath()
        ctx.fillStyle = p[Math.floor(tr.size) % 4 + 1]
        ctx.globalAlpha = a * 0.72; ctx.fill(); ctx.restore()
      }
      // 3D low-poly faceted cursor pyramid/arrow
      const explode = burst * 16
      const baseVerts = [
        [0, 0, 4],       // 0 tip
        [2, 20, 2],      // 1 bottom-left
        [8, 14, 7],      // 2 raised ridge
        [17, 13, -2],    // 3 right wing
        [12, 22, -3],    // 4 tail
      ]
      const tris = [
        [0, 1, 2, p[2]],
        [0, 2, 3, p[3]],
        [2, 1, 4, p[1]],
        [2, 4, 3, p[4]],
      ]
      const rx = Math.sin(qT * 3.1) * 0.25, ry = Math.cos(qT * 2.4) * 0.35
      for (let ti = 0; ti < tris.length; ti++) {
        const [i0, i1, i2, col] = tris[ti]
        const ex = explode > 0 ? Math.cos(ti * 1.6 + qT * 9) * explode : 0
        const ey = explode > 0 ? Math.sin(ti * 1.6 + qT * 9) * explode : 0
        const pts = [i0, i1, i2].map(idx => {
          const rv = rot3(baseVerts[idx], rx, ry, 0)
          return proj3([rv[0] + ex, rv[1] + ey, rv[2]], x, y, sc, 140, snap)
        })
        // Chromatic RGB split echo on click/glitch
        if (burst > 0.05) {
          ctx.beginPath()
          ctx.moveTo(pts[0][0] - 2.5 * sc, pts[0][1]); ctx.lineTo(pts[1][0] - 2.5 * sc, pts[1][1]); ctx.lineTo(pts[2][0] - 2.5 * sc, pts[2][1]); ctx.closePath()
          ctx.fillStyle = 'rgba(91,231,255,0.55)'; ctx.fill()
        }
        ctx.beginPath()
        ctx.moveTo(pts[0][0], pts[0][1]); ctx.lineTo(pts[1][0], pts[1][1]); ctx.lineTo(pts[2][0], pts[2][1]); ctx.closePath()
        ctx.fillStyle = col; ctx.fill()
        ctx.strokeStyle = p[0]; ctx.lineWidth = 1 * sc; ctx.stroke()
      }
      break
    }

    // -------------------------------- 06. SNAPPING BLOCK SWARM (3D Isometric Voxels)
    case 'snapping_block_swarm': {
      // Chamfered matte voxel cluster forming an isometric pointer — rattles on move, slams tight on click!
      const rattle = calm ? 0 : clamp(speed / 500 + shake * 0.5, 0, 1) * (1 - burst)
      const slam = burst * 3.2
      const blocks = [
        {ox: 0, oy: 4, c: [p[4], p[3], p[0]]},     // tip block
        {ox: 0, oy: 12, c: [p[2], p[1], p[0]]},
        {ox: 7, oy: 9, c: [p[3], p[0], p[1]]},
        {ox: 0, oy: 20, c: [p[1], p[0], p[2]]},
        {ox: 13, oy: 13, c: [p[2], p[1], p[0]]},
        {ox: 7, oy: 17, c: [p[4], p[3], p[0]]},
      ]
      // Mechanical impact sparks on click
      if (burst > 0.08) {
        for (const pt of particles) {
          if (pt.kind !== 'click') continue
          const a = 1 - pt.age / pt.life
          ctx.fillStyle = `rgba(255,241,214,${a.toFixed(2)})`
          ctx.fillRect(pt.x - 1.5, pt.y - 1.5, 3 * sc, 3 * sc)
        }
      }
      for (let i = blocks.length - 1; i >= 0; i--) {
        const b = blocks[i]
        const jx = rattle ? Math.sin(t * 24 + i * 2.1) * rattle * 5.5 * sc : 0
        const jy = rattle ? Math.cos(t * 21 + i * 3.3) * rattle * 5.5 * sc : 0
        const pull = 1 - burst * 0.22
        drawIsoBlock(
          ctx,
          x + b.ox * pull * sc + jx,
          y + (b.oy * pull + slam) * sc + jy,
          4.6 * sc,
          b.c[0], b.c[1], b.c[2], p[0],
        )
      }
      break
    }

    // -------------------------------- 07. STEPPED CLAY (2.5D 12fps Stop-Motion)
    case 'stepped_clay': {
      const stepT = calm ? 0 : Math.floor(t * 12) / 12 // authentic 12fps claymation cadence
      // Clay bit smear trail
      for (const tr of trail) {
        const a = 1 - tr.age / tr.life
        ctx.beginPath()
        ctx.ellipse(tr.x + 8 * sc, tr.y + 8 * sc, 4 * a * sc, 2.4 * a * sc, tr.rot, 0, TAU)
        ctx.fillStyle = `rgba(184,90,64,${(a * 0.55).toFixed(2)})`; ctx.fill()
      }
      ctx.save(); ctx.translate(x + 9 * sc, y + 9 * sc)
      const wobble = calm ? 0 : (hash(stepT * 19.3) - 0.5) * 0.14
      const moveStretch = clamp(speed / 950, 0, 0.35)
      const squashX = burst > 0.05 ? 1 + burst * 0.65 : 1 + moveStretch + wobble
      const squashY = burst > 0.05 ? 1 - burst * 0.32 : 1 - moveStretch * 0.45 - wobble
      if (moveStretch > 0.04 && burst <= 0.05) ctx.rotate(state.angle)
      ctx.scale(squashX, squashY)
      const r = 10.5 * sc
      // Contact shadow
      ctx.beginPath(); ctx.ellipse(1.5 * sc, 3 * sc, r * 0.95, r * 0.85, 0, 0, TAU)
      ctx.fillStyle = 'rgba(42,16,12,0.35)'; ctx.fill()
      // Hand-pinched irregular plasticine outline
      ctx.beginPath()
      for (let i = 0; i <= 20; i++) {
        const a = (i / 20) * TAU
        const bump = 1 + (hash(i * 4.7 + stepT * 7) - 0.5) * 0.11
        const px = Math.cos(a) * r * bump, py = Math.sin(a) * r * bump
        i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)
      }
      ctx.closePath()
      const g = ctx.createRadialGradient(-3.5 * sc, -3.5 * sc, 1 * sc, 0, 0, r * 1.15)
      g.addColorStop(0, p[4]); g.addColorStop(0.45, p[2]); g.addColorStop(0.85, p[1]); g.addColorStop(1, p[0])
      ctx.fillStyle = g; ctx.fill()
      ctx.strokeStyle = p[0]; ctx.lineWidth = 1 * sc; ctx.stroke()
      if (burst > 0.08) {
        // Click: stamped concave thumb indentation in squashed disc
        ctx.beginPath(); ctx.ellipse(0, 0, r * 0.52, r * 0.38, -0.2, 0, TAU)
        ctx.fillStyle = 'rgba(74,33,25,0.45)'; ctx.fill()
        ctx.strokeStyle = p[3]; ctx.lineWidth = 1.2 * sc; ctx.stroke()
      } else {
        // Visible concentric thumbprint ridges
        ctx.strokeStyle = 'rgba(74,33,25,0.32)'; ctx.lineWidth = 0.85 * sc
        for (let k = 2.5; k <= 7.5; k += 2.3) {
          ctx.beginPath(); ctx.arc(1 * sc, 1 * sc, k * sc, 0.2, 2.5); ctx.stroke()
        }
      }
      // Pointer tip indicator at actual hotspot (-9, -9 relative to ball center)
      ctx.restore()
      ctx.beginPath(); ctx.arc(x, y, 2.4 * sc, 0, TAU); ctx.fillStyle = p[4]; ctx.fill()
      ctx.strokeStyle = p[0]; ctx.lineWidth = 1; ctx.stroke()
      break
    }

    // -------------------------------- 08. CHROMA KEY GEL (2.5D Translucent Fluid)
    case 'chroma_key_gel': {
      // Elastic viscous droplets trail
      for (const tr of trail) {
        const a = 1 - tr.age / tr.life
        ctx.beginPath(); ctx.arc(tr.x + 8 * sc, tr.y + 8 * sc, 3.6 * a * sc, 0, TAU)
        ctx.fillStyle = `rgba(114,235,52,${(a * 0.58).toFixed(2)})`; ctx.fill()
      }
      for (const pt of particles) {
        const a = 1 - pt.age / pt.life
        ctx.beginPath(); ctx.arc(pt.x, pt.y, pt.size * a * 0.9 * sc, 0, TAU)
        ctx.fillStyle = `rgba(198,255,107,${(a * 0.85).toFixed(2)})`; ctx.fill()
      }
      ctx.save(); ctx.translate(x + 8 * sc, y + 8 * sc)
      if (burst > 0.08) {
        // Click: gooey gelatinous star splatter
        const lobes = 9, baseR = (10 + burst * 6) * sc
        ctx.beginPath()
        for (let i = 0; i <= lobes * 4; i++) {
          const a = (i / (lobes * 4)) * TAU
          const r = baseR * (0.62 + 0.55 * Math.pow(Math.sin(a * lobes * 0.5), 2))
          const px = Math.cos(a) * r, py = Math.sin(a) * r
          i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)
        }
        ctx.closePath()
        const g = ctx.createRadialGradient(-2 * sc, -2 * sc, 1, 0, 0, baseR * 1.2)
        g.addColorStop(0, p[4]); g.addColorStop(0.55, p[2]); g.addColorStop(1, p[1])
        ctx.fillStyle = g; ctx.fill()
        ctx.strokeStyle = 'rgba(64,239,249,0.65)'; ctx.lineWidth = 1.2 * sc; ctx.stroke()
      } else {
        // Idle / Motion: elastic subsurface translucent gel blob
        const stretch = clamp(speed / 700, 0, 0.7)
        if (stretch > 0.06) ctx.rotate(state.angle)
        ctx.scale(1 + stretch, 1 / (1 + stretch * 0.45))
        const r = 10 * sc
        ctx.beginPath()
        for (let i = 0; i <= 24; i++) {
          const a = (i / 24) * TAU
          const w = 1 + (calm ? 0 : Math.sin(a * 3 + t * 5) * 0.08)
          const px = Math.cos(a) * r * w, py = Math.sin(a) * r * w
          i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)
        }
        ctx.closePath()
        const g = ctx.createRadialGradient(-3 * sc, -3 * sc, 1, 0, 0, r * 1.1)
        g.addColorStop(0, 'rgba(243,255,214,0.95)'); g.addColorStop(0.35, 'rgba(114,235,52,0.85)')
        g.addColorStop(0.85, 'rgba(44,158,36,0.75)'); g.addColorStop(1, 'rgba(64,239,249,0.55)')
        ctx.fillStyle = g; ctx.fill()
        // Glossy gel refraction bubble highlight
        ctx.beginPath(); ctx.ellipse(-3.5 * sc, -3.5 * sc, 3.2 * sc, 1.8 * sc, -0.5, 0, TAU)
        ctx.fillStyle = 'rgba(255,255,255,0.85)'; ctx.fill()
      }
      ctx.restore()
      // Crisp hotspot bead
      ctx.beginPath(); ctx.arc(x, y, 2.2 * sc, 0, TAU); ctx.fillStyle = p[4]; ctx.fill()
      break
    }

    // -------------------------------- 09. CURSOR WIREFRAME (3D CAD)
    case 'cursor_wireframe': {
      // Trailing vector ghost silhouettes
      for (let i = 0; i < trail.length; i += 3) {
        const tr = trail[i], a = (1 - tr.age / tr.life) * 0.42
        ctx.beginPath()
        ctx.moveTo(tr.x, tr.y); ctx.lineTo(tr.x, tr.y + 16 * sc); ctx.lineTo(tr.x + 12 * sc, tr.y + 10 * sc); ctx.closePath()
        ctx.strokeStyle = `rgba(40,204,232,${a.toFixed(2)})`; ctx.lineWidth = 0.9 * sc; ctx.stroke()
      }
      ctx.save()
      if (burst > 0.05) {
        // Click: collapses inward to exact XYZ coordinate intersection + pulsing vector rings
        for (let k = 0; k < 2; k++) {
          const rr = (7 + (1 - burst) * (20 + k * 12)) * sc
          ctx.beginPath(); ctx.arc(x, y, rr, 0, TAU)
          ctx.strokeStyle = `rgba(142,242,255,${(burst * (0.85 - k * 0.3)).toFixed(2)})`; ctx.lineWidth = 1.3 * sc; ctx.stroke()
        }
        ctx.strokeStyle = p[4]; ctx.lineWidth = 1.4 * sc
        ctx.beginPath(); ctx.moveTo(x - 10 * sc, y); ctx.lineTo(x + 10 * sc, y); ctx.moveTo(x, y - 10 * sc); ctx.lineTo(x, y + 10 * sc); ctx.stroke()
      }
      // 3D wireframe CAD arrow mesh
      const shrink = 1 - burst * 0.38
      const ry = calm ? 0.25 : Math.sin(t * 2.1) * 0.42
      const rx = calm ? -0.15 : Math.cos(t * 1.6) * 0.2
      const rawVerts = [
        [0, 0, 0],        // 0 apex
        [0, 21, 3],       // 1 left base front
        [0, 21, -3],      // 2 left base back
        [7, 15, 4],       // 3 inner notch front
        [7, 15, -4],      // 4 inner notch back
        [15, 14, 2],      // 5 right wing front
        [15, 14, -2],     // 6 right wing back
      ]
      const edges = [
        [0, 1], [0, 2], [0, 5], [0, 6], [1, 2], [5, 6],
        [1, 3], [2, 4], [3, 4], [3, 5], [4, 6], [0, 3], [0, 4],
      ]
      const pv = rawVerts.map(v => proj3(rot3([v[0] * shrink, v[1] * shrink, v[2] * shrink], rx, ry, 0), x, y, sc))
      ctx.strokeStyle = 'rgba(40,204,232,0.4)'; ctx.lineWidth = 2.6 * sc
      ctx.beginPath()
      for (const [a, b] of edges) { ctx.moveTo(pv[a][0], pv[a][1]); ctx.lineTo(pv[b][0], pv[b][1]) }
      ctx.stroke()
      ctx.strokeStyle = p[3]; ctx.lineWidth = 1.1 * sc; ctx.stroke()
      // Vertex nodes
      ctx.fillStyle = p[4]
      for (const [vx, vy] of pv) ctx.fillRect(vx - 1.2, vy - 1.2, 2.4, 2.4)
      // Live XYZ coordinate readout during motion
      if (speed > 40 && !calm) {
        ctx.font = `700 ${Math.round(8.5 * sc)}px ui-monospace, monospace`
        ctx.fillStyle = p[3]
        ctx.fillText(`X:${Math.round(x)} Y:${Math.round(y)}`, x + 16 * sc, y + 8 * sc)
      }
      ctx.restore()
      break
    }

    // -------------------------------- 10. BLEEDING INK WASH (2.5D Watercolor / Sumi-e)
    case 'bleeding_ink_wash': {
      // Translucent wet watercolor sweeping tail
      for (let i = 1; i < trail.length; i++) {
        const a = 1 - trail[i].age / trail[i].life
        ctx.beginPath(); ctx.moveTo(trail[i - 1].x, trail[i - 1].y); ctx.lineTo(trail[i].x, trail[i].y)
        ctx.strokeStyle = `rgba(44,65,102,${(a * 0.28).toFixed(2)})`; ctx.lineWidth = (4 + (1 - a) * 10) * sc; ctx.stroke()
        ctx.strokeStyle = `rgba(18,25,44,${(a * 0.42).toFixed(2)})`; ctx.lineWidth = (2 + a * 3.5) * sc; ctx.stroke()
      }
      ctx.save(); ctx.translate(x, y)
      if (burst > 0.05) {
        // Click: wet ink splash blossoming with feathered bleeds
        const rr = (10 + (1 - burst) * 18) * sc
        for (let layer = 0; layer < 2; layer++) {
          ctx.beginPath()
          for (let i = 0; i <= 28; i++) {
            const ang = (i / 28) * TAU
            const r = rr * (layer === 0 ? 1.15 : 0.72) * (0.72 + 0.38 * Math.sin(ang * 5 + layer * 2) + 0.18 * Math.cos(ang * 9))
            i === 0 ? ctx.moveTo(Math.cos(ang) * r, Math.sin(ang) * r) : ctx.lineTo(Math.cos(ang) * r, Math.sin(ang) * r)
          }
          ctx.closePath()
          ctx.fillStyle = layer === 0 ? `rgba(92,120,168,${(burst * 0.38).toFixed(2)})` : `rgba(18,25,44,${(burst * 0.72).toFixed(2)})`
          ctx.fill()
        }
      }
      // Wet sumi-e brush tip + bamboo ferrule anchored so bristle tip touches (0, 0)
      ctx.rotate(-0.65 - burst * 0.25)
      // Wet halo bloom beneath tip
      const bloom = ctx.createRadialGradient(0, 0, 0.5, 0, 0, (7 + burst * 6) * sc)
      bloom.addColorStop(0, 'rgba(18,25,44,0.65)'); bloom.addColorStop(0.6, 'rgba(92,120,168,0.28)'); bloom.addColorStop(1, 'rgba(92,120,168,0)')
      ctx.fillStyle = bloom; ctx.beginPath(); ctx.arc(0, 0, (7 + burst * 6) * sc, 0, TAU); ctx.fill()
      // Bristle tuft
      ctx.beginPath()
      ctx.moveTo(0, 0)
      ctx.quadraticCurveTo(4.5 * sc, -6 * sc, 3.2 * sc, -13 * sc)
      ctx.lineTo(-3.2 * sc, -13 * sc)
      ctx.quadraticCurveTo(-4.5 * sc, -6 * sc, 0, 0)
      ctx.closePath()
      const bg = ctx.createLinearGradient(0, 0, 0, -13 * sc)
      bg.addColorStop(0, p[0]); bg.addColorStop(0.55, p[1]); bg.addColorStop(1, p[4])
      ctx.fillStyle = bg; ctx.fill()
      // Brush handle/ferrule
      ctx.fillStyle = '#363b47'; ctx.fillRect(-2.6 * sc, -18 * sc, 5.2 * sc, 5.5 * sc)
      ctx.fillStyle = '#75665a'; ctx.fillRect(-2.2 * sc, -28 * sc, 4.4 * sc, 10 * sc)
      ctx.restore()
      break
    }

    // -------------------------------- 11. GRAPHITE DUST (2D Hand-Sketched Crosshatch)
    case 'graphite_dust': {
      // Trailing dry-pencil scratch lines & airborne graphite dust
      for (let i = 1; i < trail.length; i++) {
        const a = 1 - trail[i].age / trail[i].life
        ctx.strokeStyle = `rgba(61,62,66,${(a * 0.5).toFixed(2)})`; ctx.lineWidth = 1 * sc
        ctx.beginPath()
        ctx.moveTo(trail[i - 1].x, trail[i - 1].y); ctx.lineTo(trail[i].x, trail[i].y)
        ctx.moveTo(trail[i - 1].x + 2, trail[i - 1].y - 2); ctx.lineTo(trail[i].x + 2, trail[i].y - 2)
        ctx.stroke()
      }
      for (const pt of particles) {
        const a = 1 - pt.age / pt.life
        ctx.fillStyle = `rgba(40,40,44,${(a * 0.75).toFixed(2)})`
        ctx.fillRect(pt.x, pt.y, 1.8 * sc, 1.8 * sc)
      }
      ctx.save(); ctx.translate(x, y)
      const qT = calm ? 0 : Math.floor(t * 14)
      const jab = burst * 4 * sc
      // Click: heavy crosshatch jab burst with bright sketch halo for dark & light surfaces
      if (burst > 0.06) {
        for (let i = 0; i < 8; i++) {
          const ang = (i / 8) * TAU + 0.35
          ctx.beginPath()
          ctx.moveTo(Math.cos(ang) * 3 * sc, Math.sin(ang) * 3 * sc)
          ctx.lineTo(Math.cos(ang) * (10 + burst * 10) * sc, Math.sin(ang) * (10 + burst * 10) * sc)
          ctx.strokeStyle = `rgba(245,244,238,${(burst * 0.72).toFixed(2)})`; ctx.lineWidth = 3.2 * sc; ctx.stroke()
          ctx.strokeStyle = `rgba(24,24,27,${(burst * 0.92).toFixed(2)})`; ctx.lineWidth = 1.4 * sc; ctx.stroke()
        }
      }
      const traceArrow = () => {
        ctx.beginPath()
        ctx.moveTo(0, jab); ctx.lineTo(0, 21 * sc + jab); ctx.lineTo(5.8 * sc, 15.5 * sc + jab)
        ctx.lineTo(10.5 * sc, 23 * sc + jab); ctx.lineTo(13.2 * sc, 21.2 * sc + jab); ctx.lineTo(8.8 * sc, 14 * sc + jab); ctx.lineTo(16.2 * sc, 14 * sc + jab); ctx.closePath()
      }
      // Paper-bright backing silhouette so crosshatch reads crisply on dark AND light backgrounds
      traceArrow()
      ctx.fillStyle = 'rgba(245,244,238,0.94)'; ctx.fill()
      // Dense diagonal graphite crosshatching clipped strictly inside the arrow silhouette
      ctx.save(); traceArrow(); ctx.clip()
      ctx.strokeStyle = p[1]; ctx.lineWidth = 1.05 * sc
      ctx.beginPath()
      for (let d = -8; d < 28; d += 3.2) {
        const j = (hash(d + qT * 3.1) - 0.5) * 1.1
        ctx.moveTo(d * sc + j, jab); ctx.lineTo((d - 12) * sc + j, 25 * sc + jab)
        ctx.moveTo(d * sc, jab); ctx.lineTo((d + 10) * sc, 25 * sc + jab)
      }
      ctx.stroke(); ctx.restore()
      // Crisp sketch contour + pale outer rim for dark-surface contrast
      traceArrow()
      ctx.strokeStyle = 'rgba(245,244,238,0.8)'; ctx.lineWidth = 2.2 * sc; ctx.stroke()
      ctx.strokeStyle = p[0]; ctx.lineWidth = 1.3 * sc; ctx.stroke()
      ctx.restore()
      break
    }

    // -------------------------------- 12. LIVING PAINT DAB (2.5D Impasto Oil/Gouache)
    case 'living_paint_dab': {
      // Thick wet trail of layered paint ridges
      for (let i = 1; i < trail.length; i++) {
        const a = 1 - trail[i].age / trail[i].life
        ctx.beginPath(); ctx.moveTo(trail[i - 1].x + 6 * sc, trail[i - 1].y + 6 * sc); ctx.lineTo(trail[i].x + 6 * sc, trail[i].y + 6 * sc)
        ctx.strokeStyle = `rgba(156,35,47,${(a * 0.72).toFixed(2)})`; ctx.lineWidth = (7 * a + 2) * sc; ctx.stroke()
        ctx.strokeStyle = `rgba(242,126,61,${(a * 0.55).toFixed(2)})`; ctx.lineWidth = (3.5 * a) * sc; ctx.stroke()
      }
      ctx.save(); ctx.translate(x + 8 * sc, y + 8 * sc)
      const spread = 1 + burst * 0.55
      const r = 10.5 * sc * spread
      ctx.rotate(speed > 60 ? state.angle : -0.45)
      // Drop shadow for thick dimensional impasto lift
      ctx.beginPath(); ctx.ellipse(2 * sc, 3 * sc, r * 1.1, r * 0.82, 0, 0, TAU)
      ctx.fillStyle = 'rgba(42,12,16,0.38)'; ctx.fill()
      // Base heavy crimson oil dab
      ctx.beginPath()
      for (let i = 0; i <= 24; i++) {
        const a = (i / 24) * TAU
        const rad = r * (0.85 + 0.18 * Math.sin(a * 3 + 0.5) + 0.08 * Math.cos(a * 7))
        i === 0 ? ctx.moveTo(Math.cos(a) * rad * 1.15, Math.sin(a) * rad * 0.82) : ctx.lineTo(Math.cos(a) * rad * 1.15, Math.sin(a) * rad * 0.82)
      }
      ctx.closePath()
      const g = ctx.createLinearGradient(-r, -r, r, r)
      g.addColorStop(0, p[3]); g.addColorStop(0.45, p[2]); g.addColorStop(1, p[0])
      ctx.fillStyle = g; ctx.fill()
      // Raised bristle striations & palette-knife swirling ridges
      ctx.strokeStyle = p[4]; ctx.lineWidth = 1.6 * sc
      for (let k = -3; k <= 3; k += 2.4) {
        ctx.beginPath()
        ctx.arc(0, k * sc, r * 0.55, -0.8, 1.4)
        ctx.stroke()
      }
      // Glistening oily sheen peak
      ctx.beginPath(); ctx.ellipse(-3 * sc, -3.2 * sc, 3.6 * sc, 1.5 * sc, -0.35, 0, TAU)
      ctx.fillStyle = 'rgba(255,245,220,0.78)'; ctx.fill()
      ctx.restore()
      // Exact tip dab at (x, y)
      ctx.beginPath(); ctx.arc(x, y, 2.3 * sc, 0, TAU); ctx.fillStyle = p[4]; ctx.fill()
      ctx.strokeStyle = p[0]; ctx.lineWidth = 1; ctx.stroke()
      break
    }

    // -------------------------------- 13. BRAIDED CORD (2.5D Woven Textile + Verlet Rope)
    case 'braided_cord': {
      const rope = state.rope
      // Draw sinuous Verlet braided yarn tail
      if (rope.length > 1) {
        // Dark core shadow
        ctx.beginPath()
        ctx.moveTo(rope[0].x, rope[0].y)
        for (let i = 1; i < rope.length; i++) ctx.lineTo(rope[i].x, rope[i].y)
        ctx.strokeStyle = p[0]; ctx.lineWidth = 6.5 * sc; ctx.stroke()
        // Braided multi-gauge yarn segments (alternating warm twists + protruding fuzzy fibers)
        for (let i = 1; i < rope.length; i++) {
          const a = rope[i - 1], b = rope[i]
          const ang = Math.atan2(b.y - a.y, b.x - a.x)
          const mx = (a.x + b.x) * 0.5, my = (a.y + b.y) * 0.5
          ctx.save(); ctx.translate(mx, my); ctx.rotate(ang)
          ctx.beginPath(); ctx.ellipse(0, 0, 3.4 * sc, 2.2 * sc, i % 2 ? 0.45 : -0.45, 0, TAU)
          ctx.fillStyle = i % 2 ? p[3] : p[2]; ctx.fill()
          ctx.strokeStyle = p[1]; ctx.lineWidth = 0.8 * sc; ctx.stroke()
          // Fuzzy fiber wisps
          ctx.beginPath()
          ctx.moveTo(0, -2 * sc); ctx.lineTo(1.5 * sc, -4.5 * sc)
          ctx.moveTo(0, 2 * sc); ctx.lineTo(-1.5 * sc, 4.3 * sc)
          ctx.strokeStyle = 'rgba(245,226,196,0.55)'; ctx.lineWidth = 0.7 * sc; ctx.stroke()
          ctx.restore()
        }
      }
      // Coiled knot tip at exact hotspot (x, y) — cinches tight on click!
      ctx.save(); ctx.translate(x, y)
      const cinch = 1 - burst * 0.32
      if (burst > 0.08) {
        // Elastic tension rays when tightened
        ctx.strokeStyle = `rgba(244,195,138,${(burst * 0.85).toFixed(2)})`; ctx.lineWidth = 1.4 * sc
        for (let i = 0; i < 6; i++) {
          const ang = (i / 6) * TAU
          ctx.beginPath(); ctx.moveTo(Math.cos(ang) * 5 * sc, Math.sin(ang) * 5 * sc)
          ctx.lineTo(Math.cos(ang) * (11 + burst * 6) * sc, Math.sin(ang) * (11 + burst * 6) * sc); ctx.stroke()
        }
      }
      ctx.beginPath(); ctx.arc(0, 0, 5.2 * cinch * sc, 0, TAU)
      ctx.fillStyle = p[3]; ctx.fill()
      ctx.strokeStyle = p[0]; ctx.lineWidth = 1.6 * sc; ctx.stroke()
      ctx.beginPath(); ctx.moveTo(-3 * cinch * sc, -2 * cinch * sc); ctx.lineTo(3 * cinch * sc, 2 * cinch * sc)
      ctx.moveTo(3 * cinch * sc, -2 * cinch * sc); ctx.lineTo(-3 * cinch * sc, 2 * cinch * sc)
      ctx.strokeStyle = p[1]; ctx.lineWidth = 1.4 * sc; ctx.stroke()
      ctx.restore()
      break
    }
  }

  ctx.restore()
}

// ---------------------------------------------------------------- Live DOM Overlay Controller
const INTERACTIVE_SEL = 'a,button,input,select,textarea,label,[role=button],[role=menuitem],[tabindex]'
const TEXT_INPUT_SEL = 'input:not([type=button]):not([type=submit]):not([type=reset]):not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]),textarea,[contenteditable=true]'

export function createMorphCursorOverlay({doc = globalThis.document, win = globalThis.window, style = 'cursor_wireframe', enabled = true, calm = () => false} = {}) {
  const state = createMorphCursorState({style})
  let on = Boolean(enabled), disposed = false, raf = 0, last = 0, overText = false
  if (!doc?.createElement || !doc.body) {
    return {
      state,
      setStyle: s => state.setStyle(s),
      setEnabled(v) { on = Boolean(v) },
      get enabled() { return on },
      get style() { return state.style },
      dispose() { disposed = true },
    }
  }

  const isCoarse = () => Boolean(win?.matchMedia?.('(pointer: coarse)')?.matches)
  const canvas = doc.createElement('canvas')
  canvas.id = 'trollie-morph-cursor'
  canvas.setAttribute('aria-hidden', 'true')
  canvas.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;pointer-events:none;z-index:9999'
  doc.body.append(canvas)
  const ctx = canvas.getContext?.('2d')
  let w = 0, h = 0, dpr = 1

  function resize() {
    dpr = Math.min(2, win?.devicePixelRatio || 1)
    w = win?.innerWidth || 1280
    h = win?.innerHeight || 720
    canvas.width = Math.max(1, Math.round(w * dpr))
    canvas.height = Math.max(1, Math.round(h * dpr))
  }
  function syncRootAttr() {
    const root = doc.documentElement
    if (!root) return
    const locked = Boolean(doc.pointerLockElement)
    const show = !disposed && on && state.active && !locked && !overText && !isCoarse()
    if (show) root.setAttribute('data-morph-cursor', state.style.id)
    else root.removeAttribute('data-morph-cursor')
    canvas.style.display = show ? 'block' : 'none'
  }

  function onMove(e) {
    if (disposed || !on || e.pointerType === 'touch' || doc.pointerLockElement) return
    const now = performance.now()
    const dt = last ? Math.max(0.004, (now - last) / 1000) : 1 / 60
    overText = Boolean(e.target?.closest?.(TEXT_INPUT_SEL))
    const interactive = Boolean(e.target?.closest?.(INTERACTIVE_SEL))
    state.move(e.clientX, e.clientY, dt, {interactive})
    syncRootAttr()
    wake()
  }
  function onDown(e) {
    if (disposed || !on || e.pointerType === 'touch' || doc.pointerLockElement) return
    state.press(e.clientX, e.clientY)
    syncRootAttr()
    wake()
  }
  function onUp() { state.release() }
  function onLeave() { state.active = false; syncRootAttr(); ctx?.clearRect(0, 0, canvas.width, canvas.height) }
  function onLockChange() {
    if (doc.pointerLockElement) state.active = false
    syncRootAttr()
    if (doc.pointerLockElement) ctx?.clearRect(0, 0, canvas.width, canvas.height)
  }

  function tick(now) {
    raf = 0
    if (disposed) return
    const dt = last ? Math.min(0.05, Math.max(0.001, (now - last) / 1000)) : 1 / 60
    last = now
    const isCalm = Boolean(calm?.())
    state.step(dt, {calm: isCalm})
    syncRootAttr()
    if (ctx && on && state.active && !doc.pointerLockElement && !overText && !isCoarse()) {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, w, h)
      paintMorphCursor(ctx, state, {calm: isCalm})
      // Keep animating while active (or stop after click settles in calm mode)
      if (!isCalm || state.clickBurst > 0) raf = win.requestAnimationFrame(tick)
    } else if (ctx) {
      ctx.clearRect(0, 0, canvas.width, canvas.height)
    }
  }
  function wake() {
    if (!raf && !disposed && win?.requestAnimationFrame) {
      last = performance.now()
      raf = win.requestAnimationFrame(tick)
    }
  }

  resize()
  win?.addEventListener?.('resize', resize, {passive: true})
  win?.addEventListener?.('pointermove', onMove, {passive: true})
  win?.addEventListener?.('pointerdown', onDown, {passive: true})
  win?.addEventListener?.('pointerup', onUp, {passive: true})
  doc.addEventListener?.('pointerleave', onLeave, {passive: true})
  win?.addEventListener?.('blur', onLeave, {passive: true})
  doc.addEventListener?.('pointerlockchange', onLockChange, {passive: true})

  return {
    state,
    canvas,
    setStyle(next) {
      const resolved = state.setStyle(next)
      syncRootAttr()
      wake()
      return resolved
    },
    setEnabled(next) {
      on = Boolean(next)
      syncRootAttr()
      if (on) wake()
      else ctx?.clearRect(0, 0, canvas.width, canvas.height)
    },
    get enabled() { return on },
    get style() { return state.style },
    dispose() {
      disposed = true
      if (raf) win?.cancelAnimationFrame?.(raf)
      win?.removeEventListener?.('resize', resize)
      win?.removeEventListener?.('pointermove', onMove)
      win?.removeEventListener?.('pointerdown', onDown)
      win?.removeEventListener?.('pointerup', onUp)
      doc.removeEventListener?.('pointerleave', onLeave)
      win?.removeEventListener?.('blur', onLeave)
      doc.removeEventListener?.('pointerlockchange', onLockChange)
      doc.documentElement?.removeAttribute?.('data-morph-cursor')
      if (typeof canvas.remove === 'function') canvas.remove()
      else canvas.parentNode?.removeChild?.(canvas)
    },
  }
}
