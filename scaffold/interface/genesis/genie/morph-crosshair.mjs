// The 13 Paired Sandbox Morph Crosshairs — visually paired 1-to-1 with the 13 Trollie Morph Cursors (2D / 2.5D / 3D).
// States:
//   - IDLE: material-authentic open-center reticle tied to the active Troll OS style / filter
//   - MOTION / AIM SWAY: subtle kinetic lead/trail compensation when sweeping aim
//   - LOCKED: subtle bracket convergence when aimed at a target
//   - SHOOT: gentle outward spring-damped expansion on firing / casting / punching
//   - HIT / KILL: morphs into its alternate hit-confirm form AND shifts color on target impact

import {MORPH_CURSORS, cursorStyleFor} from './morph-cursors.mjs'
import {isWebGL3DStyle, renderMorph3D} from './morph-3d-gl.mjs'

const TAU = Math.PI * 2
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v))
const lerp = (a, b, t) => a + (b - a) * t
const fract = v => v - Math.floor(v)
const hash = v => fract(Math.sin(v * 127.1 + 311.7) * 43758.5453123)
const CIPHER = '0123456789ABCDEF<>+='

/** Hit-confirm color shift & alternate form metadata for each of the 13 paired crosshairs. */
export const CROSSHAIR_STYLES = Object.freeze(MORPH_CURSORS.map(c => {
  const meta = {
    magnetic_ferrofluid:   {hitColor: '#ff4d5a', hitGlow: '#ffd1d5', altForm: '4-needle piercing ferro X'},
    oscilloscope_mercury:  {hitColor: '#ff52b8', hitGlow: '#ffd66b', altForm: 'Concentric harmonic resonance'},
    encrypted_ascii_swarm: {hitColor: '#62ffff', hitGlow: '#ffffff', altForm: 'Compressed hex diamond [×]'},
    origami_folder:        {hitColor: '#e85d3f', hitGlow: '#ffe099', altForm: '4 pecking cranes shock-star'},
    low_poly_glitch_blob:  {hitColor: '#ffd671', hitGlow: '#ff5ca8', altForm: 'Chromatic snapping diamond lock'},
    snapping_block_swarm:  {hitColor: '#ca805a', hitGlow: '#fff1d6', altForm: 'Slammed interlocking voxel diamond'},
    stepped_clay:          {hitColor: '#ff6b4a', hitGlow: '#ffe4b8', altForm: 'Stamped flat clay cross'},
    chroma_key_gel:        {hitColor: '#ff4fd8', hitGlow: '#5cf4ff', altForm: 'Centripetal refractive gel splat'},
    cursor_wireframe:      {hitColor: '#ffbf47', hitGlow: '#ffffff', altForm: 'Collapsed XYZ target rings'},
    bleeding_ink_wash:     {hitColor: '#d93b3b', hitGlow: '#ffd9cf', altForm: 'Blooming vermilion ink splash'},
    graphite_dust:         {hitColor: '#d93636', hitGlow: '#fff4ec', altForm: 'Heavy crosshatch crimson jab'},
    living_paint_dab:      {hitColor: '#ffd04d', hitGlow: '#ff5733', altForm: 'Radial impasto paint starburst'},
    braided_cord:          {hitColor: '#ffcb47', hitGlow: '#ff5c5c', altForm: 'Cinched taut braided X-knot'},
  }[c.id]
  return Object.freeze({...c, ...meta})
}))

const crosshairById = new Map(CROSSHAIR_STYLES.map(c => [c.id, c]))
export function crosshairStyleFor(input) {
  const base = cursorStyleFor(input)
  return crosshairById.get(base.id) ?? CROSSHAIR_STYLES[8]
}

// ---------------------------------------------------------------- Pure State Machine
export function createMorphCrosshairState({style = 'cursor_wireframe'} = {}) {
  const s = {
    style: crosshairStyleFor(style),
    time: 0,
    locked: false,
    lockBlend: 0,
    // Gentle spring-damped outward expansion on shoot/fire (0..1.5)
    expand: 0,
    expandVel: 0,
    shootFlash: 0,
    // Subtle aim motion sway for trail/dynamics feel
    swayX: 0,
    swayY: 0,
    motionMag: 0,
    // Target hit confirmation: morphs into alternate form + shifts color (0..1)
    hitBlend: 0,
    hitTimer: 0,
    hitHeavy: false,
    hitKill: false,
    get alternateFormActive() { return s.hitBlend > 0.08 },
    get currentColor() { return s.hitBlend > 0.08 ? s.style.hitColor : s.style.accent },
    setStyle(next) {
      s.style = crosshairStyleFor(next)
      return s.style
    },
    setLocked(on) {
      s.locked = Boolean(on)
    },
    /** Subtle aim movement input (delta pixels or radians) for lead/trail dynamics. */
    sway(dx, dy) {
      s.swayX = clamp(s.swayX + dx * 0.14, -10, 10)
      s.swayY = clamp(s.swayY + dy * 0.14, -10, 10)
      s.motionMag = clamp(s.motionMag + Math.hypot(dx, dy) * 0.015, 0, 1)
    },
    /** Gently expands the crosshair outward when shooting / casting / punching. */
    shoot(strength = 1) {
      const k = clamp(Number(strength) || 1, 0.25, 1.8)
      s.expand = clamp(s.expand + 0.56 * k, 0, 1.45)
      s.expandVel = Math.max(s.expandVel, 2.3 * k)
      s.shootFlash = clamp(s.shootFlash + 0.78 * k, 0, 1)
    },
    /** Morphs the crosshair into its alternate form and shifts its color when a target is hit. */
    hit({heavy = false, kill = false} = {}) {
      s.hitHeavy = Boolean(heavy || kill)
      s.hitKill = Boolean(kill)
      s.hitTimer = kill ? 0.54 : heavy ? 0.38 : 0.28
      s.hitBlend = 1
      s.expand = clamp(s.expand + (kill ? 0.34 : 0.18), 0, 1.45)
    },
    step(dt, {calm = false} = {}) {
      const d = Math.max(0, Math.min(0.05, dt))
      if (!calm) s.time += d
      s.lockBlend = lerp(s.lockBlend, s.locked ? 1 : 0, 1 - Math.exp(-d * 14))
      const swayDecay = Math.exp(-d * 12)
      s.swayX *= swayDecay
      s.swayY *= swayDecay
      s.motionMag = Math.max(0, s.motionMag - d * 3.5)
      if (calm) {
        s.swayX = s.swayY = s.motionMag = 0
        s.expand = Math.max(0, s.expand - d * 3.8)
        s.expandVel = 0
        s.shootFlash = Math.max(0, s.shootFlash - d * 4.5)
      } else {
        const accel = -s.expand * 86 - s.expandVel * 13.5
        s.expandVel += accel * d
        s.expand = clamp(s.expand + s.expandVel * d, 0, 1.5)
        if (s.expand < 0.002 && Math.abs(s.expandVel) < 0.01) { s.expand = 0; s.expandVel = 0 }
        s.shootFlash = Math.max(0, s.shootFlash - d * 5.0)
      }
      if (s.hitTimer > 0) {
        s.hitTimer = Math.max(0, s.hitTimer - d)
        s.hitBlend = clamp(s.hitTimer / (s.hitKill ? 0.34 : 0.22), 0, 1)
      } else {
        s.hitBlend = Math.max(0, s.hitBlend - d * 6)
        if (s.hitBlend <= 0.001) { s.hitBlend = 0; s.hitHeavy = false; s.hitKill = false }
      }
    },
  }
  return s
}

// ---------------------------------------------------------------- Tiny 3D / Iso Helpers
function drawIsoVoxel(ctx, cx, cy, sz, topCol, leftCol, rightCol, stroke = '#261b18') {
  const w = sz * 0.866, h = sz * 0.5
  ctx.beginPath()
  ctx.moveTo(cx, cy - sz); ctx.lineTo(cx + w, cy - h); ctx.lineTo(cx, cy); ctx.lineTo(cx - w, cy - h); ctx.closePath()
  ctx.fillStyle = topCol; ctx.fill(); ctx.strokeStyle = stroke; ctx.lineWidth = 0.85; ctx.stroke()
  ctx.beginPath()
  ctx.moveTo(cx - w, cy - h); ctx.lineTo(cx, cy); ctx.lineTo(cx, cy + sz); ctx.lineTo(cx - w, cy + h); ctx.closePath()
  ctx.fillStyle = leftCol; ctx.fill(); ctx.stroke()
  ctx.beginPath()
  ctx.moveTo(cx + w, cy - h); ctx.lineTo(cx, cy); ctx.lineTo(cx, cy + sz); ctx.lineTo(cx + w, cy + h); ctx.closePath()
  ctx.fillStyle = rightCol; ctx.fill(); ctx.stroke()
}

function drawMiniOrigamiCrane(ctx, dist, sc, flap, fillLit, fillShade, edgeCol) {
  // Single folded 3D origami paper crane oriented with beak pointing inward toward (0, 0) along +Y
  const wingSpan = (8.4 + Math.cos(flap) * 1.6) * sc
  const wingLift = Math.sin(flap) * 2.4 * sc
  // Body & beak pointing down toward origin
  ctx.beginPath()
  ctx.moveTo(0, -dist)
  ctx.lineTo(3.2 * sc, -(dist + 6.2 * sc))
  ctx.lineTo(0, -(dist + 11 * sc))
  ctx.closePath()
  ctx.fillStyle = fillLit; ctx.fill(); ctx.strokeStyle = edgeCol; ctx.lineWidth = 0.8 * sc; ctx.stroke()

  ctx.beginPath()
  ctx.moveTo(0, -dist)
  ctx.lineTo(-3.2 * sc, -(dist + 6.2 * sc))
  ctx.lineTo(0, -(dist + 11 * sc))
  ctx.closePath()
  ctx.fillStyle = fillShade; ctx.fill(); ctx.stroke()

  // Wide folded wings
  ctx.beginPath()
  ctx.moveTo(0, -(dist + 3.5 * sc))
  ctx.lineTo(wingSpan, -(dist + 7.2 * sc + wingLift))
  ctx.lineTo(2.4 * sc, -(dist + 9.5 * sc))
  ctx.closePath()
  ctx.fillStyle = fillLit; ctx.fill(); ctx.stroke()

  ctx.beginPath()
  ctx.moveTo(0, -(dist + 3.5 * sc))
  ctx.lineTo(-wingSpan, -(dist + 7.2 * sc + wingLift))
  ctx.lineTo(-2.4 * sc, -(dist + 9.5 * sc))
  ctx.closePath()
  ctx.fillStyle = fillShade; ctx.fill(); ctx.stroke()
}

// ---------------------------------------------------------------- The 13 Paired Crosshair Painters
export function paintMorphCrosshair(ctx, state, cx, cy, {calm = false, scale = 1} = {}) {
  if (!ctx || !state) return
  const {style, time, expand, lockBlend, hitBlend, hitHeavy, hitKill, shootFlash, swayX, swayY, motionMag} = state
  const p = style.palette
  const t = calm ? 0 : time
  const sc = scale
  const gap = (10 - lockBlend * 2.2 + expand * 10.5) * sc
  const alt = hitBlend
  const hitCol = style.hitColor
  const hitGlow = style.hitGlow

  ctx.save()
  ctx.translate(cx + swayX * 0.25 * sc, cy + swayY * 0.25 * sc)
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'

  // Optional crisp heavy/kill outer shockwave ring
  if (alt > 0.08 && (hitHeavy || hitKill)) {
    const shockR = (15 + (1 - alt) * (hitKill ? 24 : 15)) * sc
    ctx.beginPath(); ctx.arc(0, 0, shockR, 0, TAU)
    ctx.strokeStyle = hitGlow
    ctx.globalAlpha = alt * 0.65
    ctx.lineWidth = (hitKill ? 2.2 : 1.5) * sc
    ctx.stroke()
    ctx.globalAlpha = 1
  }

  // True 3D WebGL2 SDF PBR rendering path for all volumetric 3D crosshairs
  if (isWebGL3DStyle(style.id)) {
    const BOX = 86 * sc
    const glCanvas = renderMorph3D({
      mode: 'crosshair',
      styleId: style.id,
      time: t,
      burst: alt,
      expand,
      lock: lockBlend,
      speed: motionMag,
      calm,
    })
    if (glCanvas) {
      ctx.drawImage(glCanvas, -BOX * 0.5, -BOX * 0.5, BOX, BOX)
      ctx.restore()
      return
    }
  }

  switch (style.id) {
    // -------------------------------- 01. MAGNETIC FERROFLUID (2.5D)
    // Idle: glossy black circular ferro-ring around void with 4 spiked cardinal tips
    // Shoot: disperses outward into floating magnetic droplets & micro-spikes
    // Hit: snaps sharply into 4 hyper-sharp piercing X-needles pinching center point (crimson rim)
    case 'magnetic_ferrofluid': {
      if (alt > 0.14) {
        // Alternate Hit Form: 4 razor-sharp piercing ferro-needles pinching the center in X-formation
        ctx.rotate(Math.PI * 0.25)
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate((i * Math.PI) / 2)
          const inner = Math.max(2 * sc, 5.5 * (1 - alt) * sc)
          const outer = (18 + alt * 5) * sc
          ctx.beginPath()
          ctx.moveTo(0, -inner)
          ctx.lineTo(3.2 * sc, -(inner + 6 * sc))
          ctx.lineTo(0, -outer)
          ctx.lineTo(-3.2 * sc, -(inner + 6 * sc))
          ctx.closePath()
          ctx.fillStyle = p[0]; ctx.fill()
          ctx.strokeStyle = hitCol; ctx.lineWidth = 1.5 * sc; ctx.stroke()
          // Chrome edge highlight
          ctx.beginPath(); ctx.moveTo(0, -inner - 1); ctx.lineTo(1.2 * sc, -(inner + 6 * sc))
          ctx.strokeStyle = hitGlow; ctx.lineWidth = 0.8 * sc; ctx.stroke()
          ctx.restore()
        }
        ctx.beginPath(); ctx.arc(0, 0, 2.2 * sc, 0, TAU); ctx.fillStyle = hitCol; ctx.fill()
      } else {
        // Idle / Shoot: glossy ferrofluid ring + cardinal ferro-spikes; expands & sheds droplets on shoot!
        const r = (9.5 + expand * 7.5 - lockBlend * 1.8) * sc
        // Spiky glossy ferro-ring
        ctx.beginPath()
        for (let i = 0; i <= 40; i++) {
          const a = (i / 40) * TAU
          const card = Math.pow(Math.max(0, Math.cos(a * 4)), 6)
          const spike = card * (5.5 + expand * 4.5 + Math.sin(t * 7 + a * 2) * 1) * sc
          const rad = r + spike
          i === 0 ? ctx.moveTo(Math.cos(a) * rad, Math.sin(a) * rad) : ctx.lineTo(Math.cos(a) * rad, Math.sin(a) * rad)
        }
        ctx.closePath()
        ctx.strokeStyle = p[0]; ctx.lineWidth = (4.2 - expand * 1.2) * sc; ctx.stroke()
        ctx.strokeStyle = 'rgba(200,208,228,0.72)'; ctx.lineWidth = 1.1 * sc; ctx.stroke()
        // Disperse floating magnetic micro-droplets outward when shooting or sweeping aim fast
        const disperse = clamp(expand * 0.9 + motionMag * 0.6, 0, 1)
        if (disperse > 0.12) {
          for (let i = 0; i < 8; i++) {
            const ang = (i / 8) * TAU + t * 2.2
            const dr = r + (4 + disperse * (7 + hash(i * 3.1) * 7)) * sc
            const bx = Math.cos(ang) * dr, by = Math.sin(ang) * dr
            ctx.beginPath(); ctx.arc(bx, by, (1.6 + hash(i * 7.3) * 1.8) * sc, 0, TAU)
            ctx.fillStyle = p[0]; ctx.fill()
            ctx.beginPath(); ctx.arc(bx - 0.6, by - 0.6, 0.7 * sc, 0, TAU)
            ctx.fillStyle = p[4]; ctx.fill()
          }
        }
        ctx.beginPath(); ctx.arc(0, 0, 1.8 * sc, 0, TAU); ctx.fillStyle = p[4]; ctx.fill()
      }
      break
    }

    // -------------------------------- 02. OSCILLOSCOPE MERCURY (2D CRT Phosphor)
    // Idle: glowing phosphor green CRT target circle + crosshair axes + cardinal wave ticks
    // Shoot: expanding phosphor sine wave lines & persistent scanlines
    // Hit: concentric oscillating resonance shockwaves + spiked central harmonic dot (magenta/gold)
    case 'oscilloscope_mercury': {
      const col = alt > 0.12 ? hitCol : p[2]
      const core = alt > 0.12 ? hitGlow : p[4]
      if (alt > 0.12) {
        // Alternate Hit Form: concentric oscillating resonance shockwave rings + central spike
        for (let k = 0; k < 3; k++) {
          const rr = (6 + k * 5.2 + (1 - alt) * 6) * sc
          ctx.beginPath()
          for (let i = 0; i <= 40; i++) {
            const a = (i / 40) * TAU
            const w = Math.sin(a * (4 + k * 2) + t * 18) * 1.1 * alt * sc
            const px = Math.cos(a) * (rr + w), py = Math.sin(a) * (rr + w)
            i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)
          }
          ctx.closePath()
          ctx.strokeStyle = col; ctx.lineWidth = 2.8 * sc; ctx.globalAlpha = 0.4; ctx.stroke()
          ctx.globalAlpha = 1; ctx.strokeStyle = core; ctx.lineWidth = 1.2 * sc; ctx.stroke()
        }
        // Central harmonic spike diamond
        ctx.beginPath()
        ctx.moveTo(0, -6 * sc); ctx.lineTo(6 * sc, 0); ctx.lineTo(0, 6 * sc); ctx.lineTo(-6 * sc, 0); ctx.closePath()
        ctx.fillStyle = core; ctx.fill()
      } else {
        // Idle / Shoot: circular CRT oscilloscope ring + crosshair axes + gentle sine-wave ripple on fire
        const r = gap + 4 * sc
        ctx.beginPath()
        for (let i = 0; i <= 44; i++) {
          const a = (i / 44) * TAU
          const w = (expand > 0.04 ? Math.sin(a * 6 - t * 16) * expand * 2.8 : Math.sin(a * 4 + t * 6) * 0.45) * sc
          const px = Math.cos(a) * (r + w), py = Math.sin(a) * (r + w)
          i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py)
        }
        ctx.closePath()
        ctx.strokeStyle = col; ctx.lineWidth = 3.2 * sc; ctx.globalAlpha = 0.35; ctx.stroke()
        ctx.globalAlpha = 1; ctx.strokeStyle = core; ctx.lineWidth = 1.3 * sc; ctx.stroke()
        // Crosshair cardinal axes with small tick hash marks
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate((i * Math.PI) / 2)
          ctx.beginPath(); ctx.moveTo(0, -4 * sc); ctx.lineTo(0, -(r + 5 * sc))
          ctx.strokeStyle = col; ctx.lineWidth = 1.1 * sc; ctx.globalAlpha = 0.85; ctx.stroke()
          ctx.beginPath(); ctx.moveTo(-2.5 * sc, -(r * 0.65)); ctx.lineTo(2.5 * sc, -(r * 0.65))
          ctx.strokeStyle = core; ctx.lineWidth = 1 * sc; ctx.stroke()
          ctx.restore()
        }
        ctx.beginPath(); ctx.arc(0, 0, 1.8 * sc, 0, TAU); ctx.fillStyle = core; ctx.fill()
      }
      break
    }

    // -------------------------------- 03. ENCRYPTED ASCII SWARM (2D Bayer Halftone)
    // Idle: glowing cyan-green ASCII `[<+>]` + surrounding matrix glyphs & halftone dots
    // Shoot: brackets expand outward with streaming tumbling cipher symbols
    // Hit: compresses inward into dense flashing hex diamond `[×]` with binary scatter (cyan-white)
    case 'encrypted_ascii_swarm': {
      ctx.font = `800 ${Math.round(10 * sc)}px ui-monospace, Consolas, monospace`
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
      const col = alt > 0.12 ? hitCol : p[2]
      const hi = alt > 0.12 ? hitGlow : p[4]
      const spread = (alt > 0.12 ? Math.max(7 * sc, gap * 0.72) : gap + 3 * sc)
      const step = Math.floor(t * 10)

      if (alt > 0.12) {
        // Alternate Hit Form: dense compressed cyan-white diamond + `[×]` + Bayer scatter
        ctx.beginPath()
        ctx.moveTo(0, -(spread + 5 * sc)); ctx.lineTo(spread + 5 * sc, 0)
        ctx.lineTo(0, spread + 5 * sc); ctx.lineTo(-(spread + 5 * sc), 0); ctx.closePath()
        ctx.fillStyle = 'rgba(4,26,11,0.72)'; ctx.fill()
        ctx.strokeStyle = col; ctx.lineWidth = 1.6 * sc; ctx.stroke()
        ctx.fillStyle = hi; ctx.fillText('×', 0, 0)
        ctx.fillStyle = col
        ctx.fillText('[', -spread, 0); ctx.fillText(']', spread, 0)
        for (let i = 0; i < 8; i++) {
          const a = (i / 8) * TAU + t * 4
          const rr = spread + (7 + alt * 5) * sc
          ctx.fillStyle = i % 2 ? hi : col
          ctx.fillRect(Math.cos(a) * rr - 1.3, Math.sin(a) * rr - 1.3, 2.6 * sc, 2.6 * sc)
        }
      } else {
        // Idle / Shoot: `[< + >]` formation that opens outward cleanly on fire
        ctx.fillStyle = 'rgba(4,26,11,0.72)'; ctx.fillText('+', 1, 1)
        ctx.fillStyle = hi; ctx.fillText('+', 0, 0)
        ctx.fillStyle = col
        ctx.fillText('<', -spread * 0.62, 0); ctx.fillText('>', spread * 0.62, 0)
        ctx.fillText('[', -spread * 1.15, 0); ctx.fillText(']', spread * 1.15, 0)
        // Subtle top/bottom matrix tokens
        ctx.font = `700 ${Math.round(8 * sc)}px ui-monospace, Consolas, monospace`
        ctx.fillStyle = p[3]
        ctx.fillText(CIPHER[(step + 1) % CIPHER.length], 0, -spread)
        ctx.fillText(CIPHER[(step + 5) % CIPHER.length], 0, spread)
        // Corner Bayer halftone micro-dots
        const dr = spread * 0.85
        for (let i = 0; i < 4; i++) {
          const a = Math.PI * 0.25 + (i * Math.PI) / 2
          ctx.fillStyle = i % 2 ? hi : col
          ctx.fillRect(Math.cos(a) * dr - 1.2, Math.sin(a) * dr - 1.2, 2.4 * sc, 2.4 * sc)
        }
      }
      break
    }

    // -------------------------------- 04. ORIGAMI PAPER CRANE (3D Folded Paper)
    // Idle: 4 folded white 3D origami paper cranes arranged at cardinal points facing inward
    // Shoot: cranes flutter outward in stop-motion flight
    // Hit: cranes extend necks & peck sharply inward at the focal point + paper crease shock ripple (vermilion-gold)
    case 'origami_folder': {
      const qT = calm ? 0 : Math.floor(t * 15) / 15
      const flap = alt > 0.12 ? -0.85 * alt : Math.sin(qT * 10 + expand * 5) * 0.65
      const dist = alt > 0.12 ? Math.max(2.5 * sc, gap * (1 - alt * 0.72)) : gap + 1.5 * sc
      const lit = alt > 0.12 ? hitCol : p[4]
      const shade = alt > 0.12 ? hitGlow : p[2]
      // Paper-crease polygonal shock ripple on hit
      if (alt > 0.12) {
        const rr = (9 + (1 - alt) * 16) * sc
        ctx.beginPath()
        for (let i = 0; i < 8; i++) {
          const a = (i / 8) * TAU + Math.PI / 8
          i === 0 ? ctx.moveTo(Math.cos(a) * rr, Math.sin(a) * rr) : ctx.lineTo(Math.cos(a) * rr, Math.sin(a) * rr)
        }
        ctx.closePath()
        ctx.strokeStyle = hitGlow; ctx.lineWidth = 1.4 * sc; ctx.globalAlpha = alt * 0.85; ctx.stroke(); ctx.globalAlpha = 1
      }
      ctx.rotate(alt > 0.12 ? Math.PI * 0.25 : 0)
      for (let i = 0; i < 4; i++) {
        ctx.save(); ctx.rotate((i * Math.PI) / 2)
        drawMiniOrigamiCrane(ctx, dist, sc, flap, lit, shade, p[0])
        ctx.restore()
      }
      ctx.beginPath(); ctx.arc(0, 0, 1.7 * sc, 0, TAU); ctx.fillStyle = alt > 0.12 ? hitCol : p[4]; ctx.fill()
      break
    }

    // -------------------------------- 05. LOW-POLY GLITCH BLOB (3D PS1/PSX)
    // Idle: chunky flat-shaded low-poly reticle with corner brackets + central faceted crystal & vertex jitter
    // Shoot: brackets & polygon shards expand outward with RGB split
    // Hit: snapping geometric diamond lock inside corner brackets with chromatic gold/pink burst
    case 'low_poly_glitch_blob': {
      const qT = calm ? 0 : Math.floor(t * 15) / 15
      const snap = calm ? 0 : 2 * sc
      const q = v => snap ? Math.round(v / snap) * snap : v
      const box = q(gap + 5 * sc)
      const arm = q(6.5 * sc)
      const brCol = alt > 0.12 ? hitCol : p[3]
      // 4 PS1 corner targeting brackets
      for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
        if (shootFlash > 0.08 || alt > 0.12) {
          ctx.strokeStyle = 'rgba(91,231,255,0.6)'; ctx.lineWidth = 1.8 * sc
          ctx.beginPath()
          ctx.moveTo(sx * box - 2 * sc, sy * (box - arm)); ctx.lineTo(sx * box - 2 * sc, sy * box); ctx.lineTo(sx * (box - arm) - 2 * sc, sy * box); ctx.stroke()
        }
        ctx.strokeStyle = brCol; ctx.lineWidth = 2.1 * sc
        ctx.beginPath()
        ctx.moveTo(sx * box, sy * (box - arm)); ctx.lineTo(sx * box, sy * box); ctx.lineTo(sx * (box - arm), sy * box); ctx.stroke()
      }
      if (alt > 0.12) {
        // Alternate Hit Form: snapping geometric diamond lock + chromatic triangle shards
        const dr = q((9 + alt * 4) * sc)
        ctx.beginPath(); ctx.moveTo(0, -dr); ctx.lineTo(dr, 0); ctx.lineTo(0, dr); ctx.lineTo(-dr, 0); ctx.closePath()
        ctx.fillStyle = 'rgba(255,92,168,0.28)'; ctx.fill()
        ctx.strokeStyle = hitGlow; ctx.lineWidth = 2 * sc; ctx.stroke()
        // 4 inward glitch shards
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate(Math.PI * 0.25 + (i * Math.PI) / 2)
          ctx.beginPath(); ctx.moveTo(0, -5 * sc); ctx.lineTo(3.2 * sc, -11 * sc); ctx.lineTo(-3.2 * sc, -11 * sc); ctx.closePath()
          ctx.fillStyle = i % 2 ? hitCol : hitGlow; ctx.fill()
          ctx.restore()
        }
      } else {
        // Central faceted low-poly octahedron crystal (subtle rotation at 15fps)
        const r = q(4.5 * sc), jx = q(Math.sin(qT * 7) * 1.1 * sc)
        ctx.beginPath(); ctx.moveTo(jx, -r); ctx.lineTo(r, 0); ctx.lineTo(0, r); ctx.lineTo(-r, 0); ctx.closePath()
        ctx.fillStyle = p[2]; ctx.fill()
        ctx.beginPath(); ctx.moveTo(jx, -r); ctx.lineTo(r, 0); ctx.lineTo(0, 0); ctx.closePath()
        ctx.fillStyle = p[4]; ctx.fill()
        ctx.strokeStyle = p[0]; ctx.lineWidth = 1 * sc; ctx.stroke()
      }
      break
    }

    // -------------------------------- 06. SNAPPING BLOCK SWARM (3D Isometric Chamfered Voxels)
    // Idle: 4 cardinal chamfered matte voxel blocks around a central voxel cube (Troll OS matte palette, NO brand hexes/studs!)
    // Shoot: blocks rattle and expand outward with momentum
    // Hit: blocks slam tightly inward into a locked interlocking chamfered diamond with mechanical sparks
    case 'snapping_block_swarm': {
      const dist = alt > 0.12 ? Math.max(6.2 * sc, gap * 0.62) : gap + 3.5 * sc
      const rattle = calm ? 0 : (expand * 2.2 + motionMag * 1.8) * (1 - alt)
      const blocks = [
        [0, -dist, alt > 0.12 ? hitGlow : p[4], alt > 0.12 ? hitCol : p[3], p[1]],
        [dist, 0, alt > 0.12 ? hitGlow : p[2], alt > 0.12 ? hitCol : p[1], p[0]],
        [0, dist, alt > 0.12 ? hitGlow : p[3], alt > 0.12 ? hitCol : p[1], p[0]],
        [-dist, 0, alt > 0.12 ? hitGlow : p[4], alt > 0.12 ? hitCol : p[2], p[1]],
      ]
      // Mechanical impact sparks on hit
      if (alt > 0.12) {
        ctx.strokeStyle = hitGlow; ctx.lineWidth = 1.4 * sc
        for (let i = 0; i < 8; i++) {
          const a = (i / 8) * TAU + Math.PI / 8
          ctx.beginPath()
          ctx.moveTo(Math.cos(a) * (dist + 3 * sc), Math.sin(a) * (dist + 3 * sc))
          ctx.lineTo(Math.cos(a) * (dist + (8 + alt * 5) * sc), Math.sin(a) * (dist + (8 + alt * 5) * sc))
          ctx.stroke()
        }
      }
      for (let i = 0; i < blocks.length; i++) {
        const [bx, by, cTop, cLeft, cRight] = blocks[i]
        const jx = rattle ? Math.sin(t * 24 + i * 2.1) * rattle * sc : 0
        const jy = rattle ? Math.cos(t * 20 + i * 3.4) * rattle * sc : 0
        drawIsoVoxel(ctx, bx + jx, by + jy, (4.7 + alt * 0.8) * sc, cTop, cLeft, cRight, p[0])
      }
      // Center interlocking chamfered voxel cube
      drawIsoVoxel(ctx, 0, 0, (3.2 + alt * 0.6) * sc, alt > 0.12 ? hitGlow : p[4], alt > 0.12 ? hitCol : p[2], p[1], p[0])
      break
    }

    // -------------------------------- 07. STEPPED CLAY (2.5D 12fps Stop-Motion Miniature)
    // Idle: 4 hand-pinched terracotta clay wedges + center clay bead (12fps)
    // Shoot: wedges deform & squish outward leaving clay crumbs
    // Hit: wedges smash inward, squashing flat into a stamped clay cross with ochre-crimson rim
    case 'stepped_clay': {
      const stepT = calm ? 0 : Math.floor(t * 12) / 12
      if (alt > 0.12) {
        // Alternate Hit Form: squashed stamped clay cross + concave center dimple
        ctx.rotate(Math.PI * 0.25)
        const arm = (13 + alt * 3) * sc, thick = 4.6 * sc
        ctx.fillStyle = hitCol
        ctx.strokeStyle = p[0]; ctx.lineWidth = 1.3 * sc
        ctx.beginPath()
        ctx.roundRect?.(-thick * 0.5, -arm, thick, arm * 2, 2.5 * sc)
        if (!ctx.roundRect) ctx.rect(-thick * 0.5, -arm, thick, arm * 2)
        ctx.fill(); ctx.stroke()
        ctx.beginPath()
        ctx.roundRect?.(-arm, -thick * 0.5, arm * 2, thick, 2.5 * sc)
        if (!ctx.roundRect) ctx.rect(-arm, -thick * 0.5, arm * 2, thick)
        ctx.fill(); ctx.stroke()
        // Center thumbprint stamp indentation
        ctx.beginPath(); ctx.arc(0, 0, 3.6 * sc, 0, TAU)
        ctx.fillStyle = hitGlow; ctx.fill(); ctx.strokeStyle = p[0]; ctx.lineWidth = 1 * sc; ctx.stroke()
      } else {
        // Idle / Shoot: 4 sculpted clay ring wedges around center clay dot
        const r = gap + 3.5 * sc
        for (let i = 0; i < 4; i++) {
          const j = calm ? 0 : (hash(stepT * 11 + i * 3.7) - 0.5) * 0.08
          const a0 = (i * Math.PI) / 2 + 0.34 + j, a1 = ((i + 1) * Math.PI) / 2 - 0.34 + j
          ctx.beginPath(); ctx.arc(0, 0, r, a0, a1)
          ctx.strokeStyle = p[0]; ctx.lineWidth = 6.2 * sc; ctx.stroke()
          ctx.strokeStyle = p[2]; ctx.lineWidth = 4.4 * sc; ctx.stroke()
          ctx.strokeStyle = p[4]; ctx.lineWidth = 1.2 * sc; ctx.stroke()
        }
        ctx.beginPath(); ctx.arc(0, 0, 2.4 * sc, 0, TAU)
        ctx.fillStyle = p[2]; ctx.fill(); ctx.strokeStyle = p[0]; ctx.lineWidth = 1 * sc; ctx.stroke()
      }
      break
    }

    // -------------------------------- 08. CHROMA KEY GEL (2.5D Translucent Gel)
    // Idle: translucent neon green-yellow circular gel ring with 4 floating jelly pointer nubs
    // Shoot: stretches elastically outward with viscous droplets
    // Hit: centripetal gel splat inward with radiating hot-magenta-cyan droplets
    case 'chroma_key_gel': {
      const col = alt > 0.12 ? hitCol : p[2]
      const rim = alt > 0.12 ? hitGlow : style.accent
      if (alt > 0.12) {
        // Alternate Hit Form: centripetal glowing refractive splat with bouncy droplets
        const lobes = 8, baseR = (10 + alt * 5) * sc
        ctx.beginPath()
        for (let i = 0; i <= lobes * 4; i++) {
          const a = (i / (lobes * 4)) * TAU
          const r = baseR * (0.55 + 0.6 * Math.pow(Math.sin(a * lobes * 0.5), 2))
          i === 0 ? ctx.moveTo(Math.cos(a) * r, Math.sin(a) * r) : ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r)
        }
        ctx.closePath()
        ctx.fillStyle = 'rgba(255,79,216,0.42)'; ctx.fill()
        ctx.strokeStyle = col; ctx.lineWidth = 2.2 * sc; ctx.stroke()
        ctx.strokeStyle = rim; ctx.lineWidth = 1 * sc; ctx.stroke()
        // Tiny radiating splash droplets
        for (let i = 0; i < 6; i++) {
          const a = (i / 6) * TAU + t * 3
          const dr = baseR + (5 + alt * 6) * sc
          ctx.beginPath(); ctx.arc(Math.cos(a) * dr, Math.sin(a) * dr, 1.9 * sc, 0, TAU)
          ctx.fillStyle = i % 2 ? col : rim; ctx.fill()
        }
      } else {
        // Idle / Shoot: luminous translucent gel ring + 4 floating jelly nubs
        const r = gap + 3.5 * sc
        ctx.beginPath(); ctx.arc(0, 0, r, 0, TAU)
        ctx.strokeStyle = 'rgba(114,235,52,0.55)'; ctx.lineWidth = 5 * sc; ctx.stroke()
        ctx.strokeStyle = p[3]; ctx.lineWidth = 2 * sc; ctx.stroke()
        ctx.strokeStyle = 'rgba(255,255,255,0.65)'; ctx.lineWidth = 0.8 * sc; ctx.stroke()
        for (let i = 0; i < 4; i++) {
          const a = (i * Math.PI) / 2
          const nr = r + (4.5 + expand * 3.5) * sc
          ctx.beginPath(); ctx.arc(Math.cos(a) * nr, Math.sin(a) * nr, 2.3 * sc, 0, TAU)
          ctx.fillStyle = p[2]; ctx.fill()
          ctx.strokeStyle = rim; ctx.lineWidth = 0.9 * sc; ctx.stroke()
        }
      }
      ctx.beginPath(); ctx.arc(0, 0, 2 * sc, 0, TAU); ctx.fillStyle = rim; ctx.fill()
      break
    }

    // -------------------------------- 09. CURSOR WIREFRAME (3D CAD Matrix)
    // Idle: glowing neon-cyan 3D wireframe coordinate rings, XYZ axes, vertex nodes & tick marks
    // Shoot: trailing ghost vector lattice & tumbling rings expanding outward
    // Hit: collapses inward to exact XYZ coordinate intersection + concentric target rings (amber-white)
    case 'cursor_wireframe': {
      const col = alt > 0.12 ? hitCol : p[2]
      const hi = alt > 0.12 ? hitGlow : p[4]
      const r = alt > 0.12 ? Math.max(7.5 * sc, gap * 0.78) : gap + 4 * sc
      // Outer CAD ring + elliptical tilted 3D meridian ring
      ctx.strokeStyle = col; ctx.lineWidth = (alt > 0.12 ? 1.8 : 1.2) * sc
      ctx.beginPath(); ctx.arc(0, 0, r, 0, TAU); ctx.stroke()
      ctx.save(); ctx.rotate(alt > 0.12 ? Math.PI * 0.25 : t * 0.8)
      ctx.beginPath(); ctx.ellipse(0, 0, r, r * (alt > 0.12 ? 0.52 : 0.42), 0, 0, TAU)
      ctx.strokeStyle = hi; ctx.globalAlpha = 0.65; ctx.lineWidth = 1 * sc; ctx.stroke()
      ctx.globalAlpha = 1; ctx.restore()
      // Cardinal tick marks + vertex nodes
      for (let i = 0; i < 4; i++) {
        ctx.save(); ctx.rotate((i * Math.PI) / 2)
        ctx.beginPath(); ctx.moveTo(0, -(r - 3 * sc)); ctx.lineTo(0, -(r + 5 * sc))
        ctx.strokeStyle = hi; ctx.lineWidth = 1.2 * sc; ctx.stroke()
        ctx.fillStyle = hi; ctx.fillRect(-1.2, -(r + 5 * sc) - 1.2, 2.4, 2.4)
        ctx.restore()
      }
      if (alt > 0.12) {
        // Inner collapsed target diamond
        ctx.beginPath()
        ctx.moveTo(0, -6 * sc); ctx.lineTo(6 * sc, 0); ctx.lineTo(0, 6 * sc); ctx.lineTo(-6 * sc, 0); ctx.closePath()
        ctx.strokeStyle = hi; ctx.lineWidth = 1.5 * sc; ctx.stroke()
      }
      ctx.beginPath(); ctx.moveTo(-3.5 * sc, 0); ctx.lineTo(3.5 * sc, 0); ctx.moveTo(0, -3.5 * sc); ctx.lineTo(0, 3.5 * sc)
      ctx.strokeStyle = hi; ctx.lineWidth = 1.2 * sc; ctx.stroke()
      break
    }

    // -------------------------------- 10. BLEEDING INK WASH (2.5D Watercolor / Sumi-e)
    // Idle: 4 soft watercolor brushstroke wedges blooming around a central wet ink dot
    // Shoot: sweeping brush arcs flare outward with wet pigment bleed
    // Hit: presses heavily down, blossoming inward into a vermilion hanko wet ink splash
    case 'bleeding_ink_wash': {
      if (alt > 0.12) {
        // Alternate Hit Form: blossoming feathered vermilion ink splash
        const rr = (12 + alt * 5) * sc
        for (let layer = 0; layer < 2; layer++) {
          ctx.beginPath()
          for (let i = 0; i <= 28; i++) {
            const a = (i / 28) * TAU
            const r = rr * (layer === 0 ? 1.12 : 0.72) * (0.76 + 0.3 * Math.sin(a * 4 + layer) + 0.14 * Math.cos(a * 9))
            i === 0 ? ctx.moveTo(Math.cos(a) * r, Math.sin(a) * r) : ctx.lineTo(Math.cos(a) * r, Math.sin(a) * r)
          }
          ctx.closePath()
          ctx.fillStyle = layer === 0 ? 'rgba(217,59,59,0.28)' : 'rgba(217,59,59,0.68)'
          ctx.fill()
        }
        ctx.beginPath(); ctx.arc(0, 0, 2.5 * sc, 0, TAU); ctx.fillStyle = hitGlow; ctx.fill()
      } else {
        // Idle / Shoot: 4 soft sumi-e brushstroke wedges around central wet ink dot (brightened wash halo for dark & light scenes)
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate((i * Math.PI) / 2)
          ctx.beginPath()
          ctx.moveTo(0, -gap)
          ctx.quadraticCurveTo(4.2 * sc, -(gap + 5.5 * sc), 2.1 * sc, -(gap + 10.5 * sc))
          ctx.lineTo(-2.1 * sc, -(gap + 10.5 * sc))
          ctx.quadraticCurveTo(-4.2 * sc, -(gap + 5.5 * sc), 0, -gap)
          ctx.closePath()
          ctx.fillStyle = 'rgba(158,180,214,0.78)'; ctx.fill()
          ctx.strokeStyle = p[3]; ctx.lineWidth = 1.6 * sc; ctx.stroke()
          ctx.strokeStyle = p[0]; ctx.lineWidth = 0.9 * sc; ctx.stroke()
          ctx.restore()
        }
        ctx.beginPath(); ctx.arc(0, 0, 2.5 * sc, 0, TAU); ctx.fillStyle = p[3]; ctx.fill()
        ctx.strokeStyle = p[0]; ctx.lineWidth = 1; ctx.stroke()
      }
      break
    }

    // -------------------------------- 11. GRAPHITE DUST (2D Hand-Sketched Crosshatch)
    // Idle: dense scratchy graphite crosshatched circle/lines + 4 targeting brackets
    // Shoot: brackets & sketch lines kick outward with graphite dust
    // Hit: rapid heavy crimson-graphite crosshatch X-jab striking tightly together
    case 'graphite_dust': {
      const col = alt > 0.12 ? hitCol : p[0]
      const halo = alt > 0.12 ? hitGlow : p[4]
      if (alt > 0.12) {
        // Alternate Hit Form: heavy double crosshatch crimson X-slash
        ctx.rotate(Math.PI * 0.25)
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate((i * Math.PI) / 2)
          ctx.beginPath(); ctx.moveTo(0, -3 * sc); ctx.lineTo(0, -(14 + alt * 4) * sc)
          ctx.strokeStyle = halo; ctx.lineWidth = 4 * sc; ctx.stroke()
          ctx.beginPath()
          ctx.moveTo(-1 * sc, -3 * sc); ctx.lineTo(0.8 * sc, -(14 + alt * 4) * sc)
          ctx.moveTo(1.2 * sc, -4 * sc); ctx.lineTo(-0.7 * sc, -(13 + alt * 4) * sc)
          ctx.strokeStyle = col; ctx.lineWidth = 1.6 * sc; ctx.stroke()
          ctx.restore()
        }
      } else {
        // Idle / Shoot: sketchy pencil ring + 4 hand-drawn targeting brackets
        const r = gap + 2 * sc
        ctx.beginPath(); ctx.arc(0, 0, r, 0, TAU)
        ctx.strokeStyle = halo; ctx.lineWidth = 2.6 * sc; ctx.stroke()
        ctx.strokeStyle = p[1]; ctx.lineWidth = 1.1 * sc; ctx.stroke()
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate((i * Math.PI) / 2)
          ctx.beginPath(); ctx.moveTo(0, -(r - 3 * sc)); ctx.lineTo(0, -(r + 6 * sc))
          ctx.strokeStyle = halo; ctx.lineWidth = 3 * sc; ctx.stroke()
          ctx.strokeStyle = col; ctx.lineWidth = 1.4 * sc; ctx.stroke()
          ctx.restore()
        }
      }
      ctx.beginPath(); ctx.arc(0, 0, 1.8 * sc, 0, TAU); ctx.fillStyle = col; ctx.fill()
      break
    }

    // -------------------------------- 12. LIVING PAINT DAB (2.5D Impasto Oil/Gouache)
    // Idle: thick dimensional circular impasto ring with swirling multicolored palette-knife peaks
    // Shoot: dabs smear gently outward
    // Hit: slaps down inward squeezing out wet textured paint ridges into radial impasto starburst!
    case 'living_paint_dab': {
      const cols = alt > 0.12 ? [hitGlow, hitCol, '#ff8f3f', '#fff0b3', '#e03e52', '#ffd04d'] : [p[2], '#3066b8', p[4], p[3]]
      if (alt > 0.12) {
        // Alternate Hit Form: radial palette-knife impasto starburst!
        const rays = 8
        for (let i = 0; i < rays; i++) {
          ctx.save(); ctx.rotate((i / rays) * TAU + 0.2)
          const len = (11 + alt * 7 + (i % 2) * 3) * sc
          ctx.beginPath()
          ctx.moveTo(0, -3 * sc); ctx.lineTo(2.6 * sc, -len * 0.72); ctx.lineTo(0, -len); ctx.lineTo(-2.6 * sc, -len * 0.72); ctx.closePath()
          ctx.fillStyle = cols[i % cols.length]; ctx.fill()
          ctx.strokeStyle = p[0]; ctx.lineWidth = 0.9 * sc; ctx.stroke()
          ctx.restore()
        }
      } else {
        // Idle / Shoot: 4 sculpted impasto arc dabs forming a painterly ring
        const r = gap + 3.5 * sc
        for (let i = 0; i < 4; i++) {
          const a0 = (i * Math.PI) / 2 + 0.22, a1 = ((i + 1) * Math.PI) / 2 - 0.22
          ctx.beginPath(); ctx.arc(0, 0, r, a0, a1)
          ctx.strokeStyle = p[0]; ctx.lineWidth = 6.2 * sc; ctx.stroke()
          ctx.strokeStyle = cols[i % cols.length]; ctx.lineWidth = 4.4 * sc; ctx.stroke()
          ctx.strokeStyle = 'rgba(255,245,220,0.72)'; ctx.lineWidth = 1.2 * sc; ctx.stroke()
        }
      }
      ctx.beginPath(); ctx.arc(0, 0, 2.3 * sc, 0, TAU); ctx.fillStyle = alt > 0.12 ? hitCol : p[4]; ctx.fill()
      break
    }

    // -------------------------------- 13. BRAIDED CORD (2.5D Woven Textile)
    // Idle: 4 braided yarn clover loops meeting around a knotted center ring
    // Shoot: yarn loops expand & flex outward
    // Hit: loops cinch and tighten inward into a crisp taut braided X-knot (gold-crimson flash)
    case 'braided_cord': {
      const col = alt > 0.12 ? hitCol : p[3]
      const twist = alt > 0.12 ? hitGlow : p[1]
      if (alt > 0.12) {
        // Alternate Hit Form: taut cinched braided X-knot
        ctx.rotate(Math.PI * 0.25)
        const arm = (13 + alt * 3) * sc
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate((i * Math.PI) / 2)
          ctx.beginPath(); ctx.moveTo(0, -3 * sc); ctx.lineTo(0, -arm)
          ctx.strokeStyle = p[0]; ctx.lineWidth = 4.6 * sc; ctx.stroke()
          ctx.strokeStyle = col; ctx.lineWidth = 2.6 * sc; ctx.stroke()
          ctx.strokeStyle = twist; ctx.lineWidth = 1 * sc
          for (let y = 5; y < arm - 2; y += 3.2) {
            ctx.beginPath(); ctx.moveTo(-1.8 * sc, -y * sc); ctx.lineTo(1.8 * sc, -(y + 1.6) * sc); ctx.stroke()
          }
          ctx.restore()
        }
      } else {
        // Idle / Shoot: 4 woven yarn clover loops expanding gently outward on fire
        const loopDist = gap + 1.5 * sc
        for (let i = 0; i < 4; i++) {
          ctx.save(); ctx.rotate((i * Math.PI) / 2)
          ctx.beginPath()
          ctx.ellipse(0, -(loopDist + 2 * sc), 3.4 * sc, (5.2 + expand * 2) * sc, 0, 0, TAU)
          ctx.strokeStyle = p[0]; ctx.lineWidth = 4.2 * sc; ctx.stroke()
          ctx.strokeStyle = col; ctx.lineWidth = 2.2 * sc; ctx.stroke()
          ctx.strokeStyle = twist; ctx.lineWidth = 0.85 * sc; ctx.setLineDash?.([2 * sc, 2 * sc]); ctx.stroke()
          ctx.setLineDash?.([])
          ctx.restore()
        }
      }
      // Central braided knot ring
      ctx.beginPath(); ctx.arc(0, 0, (3.2 + alt * 1.1) * sc, 0, TAU)
      ctx.fillStyle = col; ctx.fill(); ctx.strokeStyle = p[0]; ctx.lineWidth = 1.4 * sc; ctx.stroke()
      break
    }
  }

  ctx.restore()
}

// ---------------------------------------------------------------- DOM Overlay Controller (mounts inside #aim)
export function createMorphCrosshairOverlay({host, win = globalThis.window, doc = globalThis.document, style = 'cursor_wireframe', calm = () => false} = {}) {
  const state = createMorphCrosshairState({style})
  let disposed = false, raf = 0, last = 0
  const SIZE = 96

  if (!host || !doc?.createElement) {
    return {
      state,
      setStyle: s => state.setStyle(s),
      setLocked: on => state.setLocked(on),
      sway: (dx, dy) => state.sway(dx, dy),
      shoot: k => state.shoot(k),
      hit: opts => state.hit(opts),
      get style() { return state.style },
      dispose() { disposed = true },
    }
  }

  const canvas = doc.createElement('canvas')
  canvas.className = 'morph-crosshair-canvas'
  canvas.setAttribute('aria-hidden', 'true')
  const dpr = Math.min(2, win?.devicePixelRatio || 1)
  canvas.width = Math.round(SIZE * dpr)
  canvas.height = Math.round(SIZE * dpr)
  canvas.style.cssText = `width:${SIZE}px;height:${SIZE}px;display:block;pointer-events:none`
  host.classList.add('morph-aim')
  host.dataset.crosshairStyle = state.style.id
  host.replaceChildren(canvas)
  const ctx = canvas.getContext?.('2d')

  function drawNow() {
    if (!ctx || disposed) return
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, SIZE, SIZE)
    if (host.hidden) return
    paintMorphCrosshair(ctx, state, SIZE * 0.5, SIZE * 0.5, {calm: Boolean(calm?.())})
  }

  function onMouseMove(e) {
    if (disposed || host.hidden) return
    if (doc.pointerLockElement && (e.movementX || e.movementY)) {
      state.sway(e.movementX, e.movementY)
      wake()
    }
  }

  function tick(now) {
    raf = 0
    if (disposed) return
    const dt = last ? Math.min(0.05, Math.max(0.001, (now - last) / 1000)) : 1 / 60
    last = now
    const isCalm = Boolean(calm?.())
    state.step(dt, {calm: isCalm})
    host.dataset.crosshairState = state.alternateFormActive ? 'hit' : state.expand > 0.05 ? 'shoot' : state.locked ? 'lock' : 'idle'
    drawNow()
    const busy = state.expand > 0.003 || Math.abs(state.expandVel) > 0.01 || state.hitBlend > 0.003 || state.motionMag > 0.01 || Math.abs(state.lockBlend - (state.locked ? 1 : 0)) > 0.01
    if (!host.hidden && (!isCalm || busy)) {
      raf = win?.requestAnimationFrame?.(tick) ?? 0
    }
  }
  function wake() {
    if (!raf && !disposed && win?.requestAnimationFrame) {
      last = performance.now()
      raf = win.requestAnimationFrame(tick)
    } else if (!win?.requestAnimationFrame) {
      drawNow()
    }
  }

  win?.addEventListener?.('mousemove', onMouseMove, {passive: true})
  wake()
  return {
    state,
    canvas,
    setStyle(next) {
      const resolved = state.setStyle(next)
      host.dataset.crosshairStyle = resolved.id
      wake()
      return resolved
    },
    setLocked(on) {
      const next = Boolean(on)
      if (next !== state.locked) {
        state.setLocked(next)
        wake()
      }
    },
    sway(dx, dy) {
      state.sway(dx, dy)
      wake()
    },
    shoot(strength = 1) {
      state.shoot(strength)
      wake()
    },
    hit(opts = {}) {
      state.hit(opts)
      wake()
    },
    wake,
    get style() { return state.style },
    dispose() {
      disposed = true
      if (raf) win?.cancelAnimationFrame?.(raf)
      win?.removeEventListener?.('mousemove', onMouseMove)
      host.classList.remove('morph-aim')
      delete host.dataset.crosshairStyle
      delete host.dataset.crosshairState
      canvas.remove()
    },
  }
}
